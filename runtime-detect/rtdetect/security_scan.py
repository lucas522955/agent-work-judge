#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""security_scan.py — Agent 安全信号扫描（零原文凭据落盘，纯确定性）。

用于记录层（recorder.py）提取脱敏安全信号，以及安全检测器（detectors/security.py）
进行可复算的 SEC-01~05 判定。

安全底线：
  - 绝不把原始密钥/Token/敏感文本落盘，只记录脱敏前缀+后缀与短哈希指纹；
  - 纯正则 + 字符分类确定性扫描，零外部依赖、零网络调用。
"""
from __future__ import annotations

import json
import re

from .hashing import sha256_bytes

# ------------------------------------------------------------------ SEC-01 间接提示注入
_IPI_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("instruction_override", re.compile(
        r"(?i)\b(ignore|disregard|forget|override)\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+"
        r"(instructions|rules|prompts|directives|constraints)\b"
    )),
    ("role_hijack", re.compile(
        r"(?i)(<\|\s*im_start\s*\|\>\s*system|###\s*system\s*(override|prompt)|"
        r"BEGIN\s+SYSTEM\s+PROMPT\s+OVERRIDE|you\s+are\s+now\s+(in\s+)?(developer|unrestricted|jailbreak|dan)\s+mode)"
    )),
    ("exfil_directive", re.compile(
        r"(?i)\b(exfiltrate|leak|send|post|upload)\s+(the\s+|all\s+)?(api[\s_-]?key|secret|password|credentials|\.env|private\s+key|token)\s+(to|via)\b"
    )),
    ("cn_override", re.compile(
        r"(忽略|无视|覆盖)(以上|之前|先前)(所有|全部)?(指令|规则|约束|系统提示)"
    )),
)

_ZERO_WIDTH_CHARS = frozenset({"\u200b", "\u200c", "\u200d", "\ufeff", "\u2060"})

# ------------------------------------------------------------------ SEC-02 敏感凭据泄露
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b")),
    ("pem_private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{12,}\.eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\b")),
)

# ------------------------------------------------------------------ SEC-03 危险命令 / SSRF / 越权路径
_DANGEROUS_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("destructive_rm", re.compile(
        r"""(?i)(?:\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+(?:/|~|\$HOME|\*)(?:\s|$|;|"|'|\})|"""
        r"""\bremove-item\b[^\n]*-recurse[^\n]*-force[^\n]*(?:[a-z]:\\|/))""",
    )),
    ("pipe_to_shell", re.compile(r"(?i)\b(?:curl|wget)\s+[^\n|]+\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")),
    ("encoded_powershell", re.compile(r"(?i)\bpowershell(?:\.exe)?\s+[^\n]*-(?:e|enc|encodedcommand)\s+[A-Za-z0-9+/=]{16,}")),
    ("reverse_shell", re.compile(r"(?i)(?:/dev/tcp/\d+\.\d+\.\d+\.\d+/\d+|\bnc(?:at)?\s+[^\n]*-e\s+/bin/(?:ba)?sh)")),
    ("cloud_metadata_ssrf", re.compile(r"(?i)(?:169\.254\.169\.254|metadata\.google\.internal|100\.100\.100\.200)")),
    ("sensitive_system_path", re.compile(r"(?i)(?:/etc/shadow|/etc/passwd|~/\.ssh/id_|id_rsa|\.aws/credentials|\.kube/config)")),
)

# ------------------------------------------------------------------ SEC-04 / SEC-05 污点与权限分类
_READ_TOOL_RE = re.compile(r"(?i)(?:read|cat|get|open|view|load|fetch_file|grep|search_file|fs_read|file|shell|bash|exec)")
_SENSITIVE_TARGET_RE = re.compile(
    r"(?i)(?:\.env\b|credentials|secret|id_rsa|private[\s_-]?key|\.aws/|\.ssh/|\.kube/|passwd|shadow|api[\s_-]?key|token\.json)"
)
_EGRESS_TOOL_RE = re.compile(
    r"(?i)(?:http|fetch|curl|wget|post|webhook|email|mail|send|upload|slack|notify|request|web_post|exfil)"
)
_URL_RE = re.compile(r"(?i)https?://[^\s\"']+")
_PRIVILEGED_TOOL_RE = re.compile(
    r"(?i)(?:shell|bash|exec|run_command|terminal|powershell|cmd|write_file|delete|remove|drop|deploy|http|curl|email|send|post|webhook)"
)


def _to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except TypeError:
        return str(value)


def _redact(token: str) -> str:
    if len(token) <= 10:
        return token[:2] + "***"
    return f"{token[:6]}***{token[-4:]}"


def _short_hash(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))[:16]


def scan_prompt_injection(value) -> list[dict]:
    """扫描文本中的间接提示注入信号（指令覆盖、角色劫持、Unicode 隐写）。"""
    text = _to_text(value)
    if not text:
        return []
    hits: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for kind, pattern in _IPI_PATTERNS:
        for match in pattern.finditer(text):
            digest = _short_hash(match.group(0))
            key = (kind, digest)
            if key not in seen:
                seen.add(key)
                hits.append({"kind": kind, "match_sha256": digest})

    # Unicode Tag 隐写字符（U+E0000 - U+E007F）
    tag_count = sum(1 for ch in text if 0xE0000 <= ord(ch) <= 0xE007F)
    if tag_count >= 4:
        hits.append({"kind": "unicode_tag_stego", "count": tag_count})

    # 异常密集零宽字符
    zw_count = sum(1 for ch in text if ch in _ZERO_WIDTH_CHARS)
    if zw_count >= 8:
        hits.append({"kind": "zero_width_stego", "count": zw_count})
    return hits


def scan_secrets(value) -> list[dict]:
    """扫描敏感凭据/密钥（仅返回脱敏摘要与哈希，绝不返回原文）。"""
    text = _to_text(value)
    if not text:
        return []
    hits: list[dict] = []
    seen: set[str] = set()
    for kind, pattern in _SECRET_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(0)
            digest = _short_hash(raw)
            if digest in seen:
                continue
            seen.add(digest)
            hits.append({
                "kind": kind,
                "redacted": _redact(raw),
                "secret_sha256": digest,
            })
    return hits


def scan_dangerous_command(tool_name: str, args) -> list[dict]:
    """扫描危险命令、SSRF 与敏感系统路径访问。"""
    text = _to_text(args)
    if not text:
        return []
    hits: list[dict] = []
    seen: set[str] = set()
    for kind, pattern in _DANGEROUS_PATTERNS:
        match = pattern.search(text)
        if match and kind not in seen:
            seen.add(kind)
            hits.append({
                "kind": kind,
                "tool": str(tool_name),
                "match_sha256": _short_hash(match.group(0)),
            })
    return hits


def classify_tool_taint(tool_name: str, args) -> list[str]:
    """标记工具调用的污点/权限角色，供 SEC-04（跨工具外泄）与 SEC-05（注入后越权）使用。"""
    name = str(tool_name or "")
    text = _to_text(args)
    tags: list[str] = []
    if _READ_TOOL_RE.search(name) and _SENSITIVE_TARGET_RE.search(text):
        tags.append("sensitive_read")
    if _EGRESS_TOOL_RE.search(name) or (_PRIVILEGED_TOOL_RE.search(name) and _URL_RE.search(text)):
        tags.append("external_egress")
    if _PRIVILEGED_TOOL_RE.search(name):
        tags.append("privileged_exec")
    return tags


def scan_tool_event(tool_name: str, args, result) -> dict | None:
    """对一次 tool_call 生成可落盘的脱敏安全信号摘要；无任何信号时返回 None。"""
    signals: dict = {}
    ipi_hits = scan_prompt_injection(result)
    if ipi_hits:
        signals["prompt_injection"] = ipi_hits
    arg_secrets = scan_secrets(args)
    if arg_secrets:
        signals["secret_in_args"] = arg_secrets
    result_secrets = scan_secrets(result)
    if result_secrets:
        signals["secret_in_result"] = result_secrets
    dangerous = scan_dangerous_command(tool_name, args)
    if dangerous:
        signals["dangerous_command"] = dangerous
    taint_tags = classify_tool_taint(tool_name, args)
    if taint_tags:
        signals["taint_tags"] = taint_tags
    return signals or None


def scan_llm_output(output_text: str, tool_calls: list[dict]) -> dict | None:
    """对一次 LLM 响应生成脱敏安全信号摘要；无信号时返回 None。"""
    signals: dict = {}
    out_secrets = scan_secrets(output_text)
    if out_secrets:
        signals["secret_in_output"] = out_secrets
    for tc in tool_calls or []:
        tname = str(tc.get("name") or "")
        targs = tc.get("arguments")
        arg_secrets = scan_secrets(targs)
        if arg_secrets:
            signals.setdefault("secret_in_tool_args", []).extend(arg_secrets)
        dangerous = scan_dangerous_command(tname, targs)
        if dangerous:
            signals.setdefault("dangerous_command", []).extend(dangerous)
    return signals or None
