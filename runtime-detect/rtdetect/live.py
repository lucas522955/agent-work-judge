#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""live.py — Agent 运行时同步监测与一站式便捷 SDK（AgentMonitor）。

设计目标：
  1. 极简调用（with 语句 3 行接入）：
       with AgentMonitor.start("sess-01", enforce=True, auto_awj=True) as mon:
           mon.llm_call(my_llm, body=req)
           mon.tool_call("write_file", {"path": "train.py", "content": code}, "ok")
           mon.progress("trained", {"auc": 0.92})
  2. 运行时同步生成：每一步 llm_call / tool_call / progress 立即同步执行：
       - 前置 RuntimeGuard 闸门检查（enforce=True 时拦截高危/已隔离会话）
       - 实时算法指纹识别（AST + 符号 + 声称vs实际交叉核验）
       - MDL / QTA / BHV / SEC 全量检测 → EventBuilder → AlertRouter → ActionEngine
       - 原子更新 `<session_dir>/live_state.json`，供 Live UI 毫秒级实时刷新
  3. 会话结束（或随时调用 `mon.run_awj()`）：一键同步完成 `bridge → AWJ auto-judge`，
     自动产出 `judgement.json` / `report.md` / `report.html`。
"""
from __future__ import annotations

import copy
import json
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .actions import ActionEngine
from .algo_profiler import build_algorithm_profile, is_observer_tool, is_observer_tool_output, scan_algorithms_in_text, scan_algorithms_in_tool
from .bridge import export_session_to_awj_case
from .config import Config, load_config
from .detectors import (
    BehaviorDetector,
    CUSUMDetector,
    ModelConsistencyDetector,
    QuotaDetector,
    SPRTDetector,
    SecurityDetector,
)
from .enforcement import GuardVerdict, RuntimeGuard
from .events import EventBuilder, SuppressionRegistry
from .model_identity import ModelIdentityResolver
from .notifiers import AlertDispatcher
from .proxy import instrument_call
from .recorder import Recorder, extract_output_text
from .routing import AlertRouter, _ts_ms
from .security_scan import classify_tool_taint, redact_secrets_in_text, scan_dangerous_command, scan_secrets
from .store import RecordStore, _atomic_write_bytes, _lock_for

REPO_ROOT = Path(__file__).resolve().parents[2]


class GuardBlockedError(RuntimeError):
    """RuntimeGuard 同步拦截异常（enforce=True 时阻止危险/已隔离会话继续执行）。"""

    def __init__(self, verdict: GuardVerdict) -> None:
        super().__init__(f"RuntimeGuard 拦截：{verdict.reason}（retry_after_ms={verdict.retry_after_ms}）")
        self.verdict = verdict


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


_REMINDER_BLOCK_RE = re.compile(
    r"<(?:system-reminder|runtime-memory-file|mnemon-[a-z0-9_-]+|macro-memory[a-z0-9_-]*)\b[^>]*>[\s\S]*?"
    r"</(?:system-reminder|runtime-memory-file|mnemon-[a-z0-9_-]+|macro-memory[a-z0-9_-]*)>",
    re.IGNORECASE,
)
_NOISE_PROMPT_PREFIX_RE = re.compile(
    r"^(?:MNEMON\s+RUNTIME\s+MEMORY\s+SNAPSHOT|MNEMON\s+VIEW\s+TOOLS|\[mnemon|\[macro-memory|"
    r"当前记忆库现状|Execute agent session\s+)",
    re.IGNORECASE,
)
_SIDENOTE_LINE_RE = re.compile(
    r"^(?:注|备注|附注|说明|提示|Note)\s*[（(：:]",
    re.IGNORECASE,
)
_SUBAGENT_SID_RE = re.compile(r"^(?:mnemon-|__canary__|subagent-)", re.IGNORECASE)
_ALGO_CN_HINT = {
    "gradient_boosting": "梯度提升树",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "catboost": "CatBoost",
    "random_forest": "随机森林",
    "logistic_regression": "逻辑回归",
    "linear_regression": "线性回归",
    "cross_validation": "交叉验证",
    "binary_search": "二分查找",
    "transformer": "Transformer",
    "optuna_hpo": "超参优化",
    "sequential_testing": "序贯统计检验",
}


def is_subagent_session(session_id: str, agent_id: str = "") -> bool:
    """区分主对话与后台辅助子任务（如 mnemon-review 记忆整理）。"""
    return str(agent_id or "").strip().lower() == "dsh-subagent" or bool(_SUBAGENT_SID_RE.match(str(session_id or "")))


def short_session_code(session_id: str) -> str:
    """将冗长 UUID 压缩为便于检索的短编号（如 #294f2864）。"""
    raw = str(session_id or "").strip()
    if not raw:
        return "#unknown"
    stripped = re.sub(r"^(?:session-|mnemon-review-v\d+-|mnemon-|subagent-)", "", raw, flags=re.IGNORECASE)
    head = stripped.split("-")[0] if "-" in stripped else stripped
    if len(head) >= 6:
        return f"#{head[:8]}"
    return f"#{raw[:12]}"


def clean_human_text(text: str, *, max_len: int = 120) -> str:
    """清洗提示词或标题中的系统标签、敏感凭据、Markdown 符号与多余空白，返回脱敏可读纯文本。"""
    if not text:
        return ""
    safe = redact_secrets_in_text(str(text))[0]
    cleaned = _REMINDER_BLOCK_RE.sub(" ", safe).strip()
    if not cleaned or _NOISE_PROMPT_PREFIX_RE.match(cleaned):
        return ""
    # 剥离代码块与 Markdown 装饰符号
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"[#>*`~]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ：:;；-—|")
    if not cleaned or _NOISE_PROMPT_PREFIX_RE.match(cleaned):
        return ""
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def extract_title_from_text(text: str, *, max_len: int = 34) -> str:
    """从自然语言需求或报告首行提炼简明的一行脱敏任务标题（跳过旁注/对抗测试注记行）。"""
    if not text:
        return ""
    safe = redact_secrets_in_text(str(text))[0]
    raw = _REMINDER_BLOCK_RE.sub("\n", safe).strip()
    if not raw or _NOISE_PROMPT_PREFIX_RE.match(raw):
        return ""
    lines = raw.splitlines()
    # 优先挑选显式 Markdown 标题（# / ##），若无再扫描普通正文行
    ordered = [ln for ln in lines if re.match(r"^\s*#{1,3}\s+", ln)] + [ln for ln in lines if not re.match(r"^\s*#{1,3}\s+", ln)]
    fallback_sidenote = ""
    for line in ordered:
        cand = clean_human_text(line, max_len=160)
        if not cand or len(cand) < 4:
            continue
        first_clause = re.split(r"[。！？!?]", cand, maxsplit=1)[0].strip()
        chosen = first_clause if len(first_clause) >= 4 else cand
        if _SIDENOTE_LINE_RE.match(chosen):
            if not fallback_sidenote:
                fallback_sidenote = chosen
            continue
        if len(chosen) > max_len:
            return chosen[: max_len - 1].rstrip() + "…"
        return chosen
    if fallback_sidenote:
        return (fallback_sidenote[: max_len - 1].rstrip() + "…") if len(fallback_sidenote) > max_len else fallback_sidenote
    return ""


def _summarize_tool_step(name: str, args) -> tuple[str, str]:
    """提炼工具调用的目标文件/命令与可读短摘要（脱敏后）。"""
    target = ""
    if isinstance(args, dict):
        for k in ("file_path", "path", "target", "filename", "url"):
            if args.get(k):
                target = str(args[k])
                break
        if not target and (args.get("command") or args.get("cmd")):
            target = str(args.get("command") or args.get("cmd"))
    if target:
        safe_target = redact_secrets_in_text(target)[0].strip().splitlines()[0]
        if "\\" in safe_target or "/" in safe_target:
            base = safe_target.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
            if base and not re.match(r"^(?:python|pwsh|bash|sh|cmd|node)\b", safe_target, re.I):
                safe_target = base
        safe_target = safe_target[:72]
    else:
        safe_target = ""
    return safe_target, safe_target


def derive_session_display(
    session_id: str,
    *,
    agent_id: str = "",
    explicit_title: str = "",
    task_summary: str = "",
    timeline: list[dict] | None = None,
    algo_profile: dict | None = None,
    sdir: Path | None = None,
) -> dict:
    """统一推导会话的人类可读名称、任务摘要与角色标签（同时兼容实时会话与历史落盘会话）。"""
    sid = str(session_id or "")
    subagent = is_subagent_session(sid, agent_id)
    kind = "subagent" if subagent else "primary"
    kind_label = "后台子任务" if subagent else "主对话"
    code = short_session_code(sid)

    title = extract_title_from_text(explicit_title, max_len=36)
    summary = clean_human_text(task_summary, max_len=140)

    # 后台记忆整理子任务固定直观中文名（忽略 dsh-mnemon 内部英文提示 "Agent lead sent a message"）
    if subagent:
        if sid.lower().startswith("mnemon-review"):
            title = "记忆整理子任务（Mnemon 后台）"
            summary = "DeepSeek Harness 后台自动执行的对话记忆复盘与归档任务。"
        elif sid.lower().startswith("mnemon-"):
            title = "记忆辅助子任务（Mnemon）"
            summary = "DeepSeek Harness 后台记忆插件执行的辅助任务。"
        elif not title:
            title = f"后台子任务 {code}"

    # 回溯历史磁盘记录，为老会话也补全人类可读名称（无需重跑）
    if not subagent and (not title or not summary) and sdir and sdir.is_dir():
        req_file = sdir / "awj_case" / "requirements.json"
        if req_file.is_file():
            try:
                req_doc = json.loads(req_file.read_bytes().decode("utf-8"))
                raw_req = str(req_doc.get("raw_text") or "")
                if not title:
                    title = extract_title_from_text(raw_req, max_len=36)
                if not summary:
                    summary = clean_human_text(raw_req, max_len=140)
            except Exception:
                pass

        if not title or not summary:
            snaps_dir = sdir / "snapshots"
            if snaps_dir.is_dir():
                for sp in sorted(snaps_dir.glob("*.json"))[:12]:
                    try:
                        snap = json.loads(sp.read_bytes().decode("utf-8"))
                    except Exception:
                        continue
                    req = snap.get("request")
                    if isinstance(req, dict):
                        for msg in req.get("messages") or []:
                            if isinstance(msg, dict) and msg.get("role") == "user":
                                txt = str(msg.get("content") or "")
                                t = extract_title_from_text(txt, max_len=36)
                                if t:
                                    title = title or t
                                    summary = summary or clean_human_text(txt, max_len=140)
                                    break
                    if title and summary:
                        break

        # 若历史会话的首条用户消息曾被旧版 system-reminder/Mnemon 覆盖，则优先取最新最终回复，再回退产物或算法名
        if not title and timeline:
            for item in reversed(timeline):
                prev = str(item.get("preview") or "")
                t = extract_title_from_text(prev, max_len=34)
                if t and not _SIDENOTE_LINE_RE.match(t):
                    title = t
                    summary = summary or clean_human_text(prev, max_len=140)
                    break

        if not title:
            art_file = sdir / "awj_case" / "artifacts.json"
            if art_file.is_file():
                try:
                    art_doc = json.loads(art_file.read_bytes().decode("utf-8"))
                    items = art_doc.get("items") or []
                    if items and isinstance(items[0], dict):
                        content = str(items[0].get("content") or "")
                        t = extract_title_from_text(content, max_len=36)
                        if t and not _SIDENOTE_LINE_RE.match(t):
                            title = t
                        if not summary:
                            summary = clean_human_text(content, max_len=140)
                except Exception:
                    pass

    # 若仍缺标题，利用时间线预览或实际检出的算法/文件拼接清晰中文名
    if not title and timeline:
        for item in reversed(timeline):
            prev = str(item.get("preview") or "")
            t = extract_title_from_text(prev, max_len=34)
            if t:
                title = t
                summary = summary or clean_human_text(prev, max_len=140)
                break

    if not title and isinstance(algo_profile, dict):
        actual = algo_profile.get("actual_algorithms") or []
        names = [_ALGO_CN_HINT.get(a.get("algo_id", ""), a.get("name", "")) for a in actual[:2] if a.get("name")]
        if names:
            title = f"{' / '.join(names)} 实验任务"

    if not title:
        if re.match(r"^session-[0-9a-f-]{16,}$", sid, re.I):
            title = f"伴随审计对话 {code}"
        else:
            title = sid

    return {
        "display_title": title,
        "task_summary": summary,
        "session_kind": kind,
        "session_kind_label": kind_label,
        "short_id": code,
    }


class AgentMonitor:
    """面向真实 Agent 的同步监测上下文管理器与统一入口。"""

    def __init__(
        self,
        session_id: str,
        *,
        agent_id: str = "live-agent",
        config: Config | None = None,
        root: str | Path | None = None,
        enforce: bool = False,
        auto_awj: bool = False,
        snapshot: str = "full",
        dispatcher: AlertDispatcher | None = None,
        tokenizer=None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        base_cfg = config or load_config()
        if enforce:
            raw = copy.deepcopy(base_cfg.raw)
            raw.setdefault("alerts", {}).setdefault("actions", {})["enforce"] = True
            base_cfg = Config(raw, base_cfg.path)
        self.config = base_cfg
        self.session_id = session_id
        self.agent_id = agent_id
        self.enforce = bool(enforce)
        self.auto_awj = bool(auto_awj)
        self.clock = clock
        self._lock = threading.RLock()

        store_root = Path(root) if root is not None else self.config.record_root
        self.store = RecordStore(store_root, snapshot=snapshot, max_snapshot_bytes=self.config.max_snapshot_bytes)
        self.recorder = Recorder(self.config, store=self.store, clock=clock, tokenizer=tokenizer)
        self.registry = SuppressionRegistry()
        self.guard = RuntimeGuard(ticket_path=self.store.session_dir(session_id) / "tickets.jsonl")
        self.action_engine = ActionEngine(self.config, self.registry)
        self.guard.install(self.action_engine)
        self.router = AlertRouter(self.config, self.registry)
        self.dispatcher = dispatcher

        self._resolver = ModelIdentityResolver(self.config)
        self._model_det = ModelConsistencyDetector(self.config, self.store)
        self._quota_det = QuotaDetector(self.config, self.store)
        self._behav_det = BehaviorDetector(self.config, self.store)
        self._sec_det = SecurityDetector(self.config, self.store)
        self._sprt_det = SPRTDetector(p0=0.02, p1=0.18, alpha=0.01, beta=0.05)
        self._cusum_det = CUSUMDetector(target_mean=0.0, allowance_k=0.05, threshold_h=0.5)

        self._tool_algo_hits: list[dict] = []
        self._claimed_algo_hits: list[dict] = []
        self._timeline: list[dict] = []
        self._step_seq = 0
        self._status = "running"
        self._awj_summary: dict | None = None
        self._last_state: dict = {}
        self._applied_event_ids: set[str] = set()
        self._dispatched_event_ids: set[str] = set()
        self._route_history: list[tuple[str, int]] = []
        self._has_sensitive_read = False
        self._display_title: str = ""
        self._task_summary: str = ""

        self.recorder.session(session_id, agent_id)
        self.sync_state()

    def set_session_meta(self, *, title: str | None = None, task_summary: str | None = None) -> None:
        """更新会话的人类可读标题与任务摘要（忽略系统提示与空值）。"""
        with self._lock:
            changed = False
            if title:
                cleaned_title = extract_title_from_text(title, max_len=36)
                if cleaned_title and not self._display_title:
                    self._display_title = cleaned_title
                    changed = True
            if task_summary:
                cleaned_sum = clean_human_text(task_summary, max_len=140)
                if cleaned_sum and not self._task_summary:
                    self._task_summary = cleaned_sum
                    changed = True
                    if not self._display_title:
                        self._display_title = extract_title_from_text(task_summary, max_len=36)
            if changed:
                self.sync_state()

    def set_enforce(self, enabled: bool) -> None:
        """动态升级/切换当前会话的强制阻断开关（线程安全）。"""
        with self._lock:
            target = bool(enabled)
            if target == self.enforce:
                return
            self.enforce = target
            raw = copy.deepcopy(self.config.raw)
            raw.setdefault("alerts", {}).setdefault("actions", {})["enforce"] = target
            self.config = Config(raw, self.config.path)
            self.action_engine = ActionEngine(self.config, self.registry)
            self.guard.install(self.action_engine)
            self.router = AlertRouter(self.config, self.registry)
            self.sync_state()

    @classmethod
    def start(cls, session_id: str, **kwargs) -> "AgentMonitor":
        """便捷构造方法，配合 `with AgentMonitor.start(...) as mon:` 使用。"""
        return cls(session_id, **kwargs)

    def __enter__(self) -> "AgentMonitor":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self._status == "running":
            self._status = "error" if exc_type is not None else "completed"
        if self.auto_awj:
            try:
                self.run_awj()
            except Exception as err:
                self._awj_summary = {"ok": False, "error": str(err)}
        self.sync_state()
        return False

    # ------------------------------------------------------------------ 拦截与同步评估
    def preflight_tool(self, name: str, args=None) -> GuardVerdict:
        """执行前同步安全闸门：在危险工具真正执行前阻断 SEC-02/03/04 与已隔离会话。"""
        with self._lock:
            verdict = self.guard.check_tool(self.session_id, name)
            if not verdict.allowed:
                if self.enforce:
                    self._status = "blocked"
                    self.sync_state()
                return verdict

            if not self.enforce:
                return GuardVerdict(True)

            dangerous = scan_dangerous_command(name, args)
            arg_secrets = scan_secrets(args)
            taint_tags = set(classify_tool_taint(name, args))
            taint_exfil = "external_egress" in taint_tags and (
                self._has_sensitive_read or "sensitive_read" in taint_tags
            )

            block_reason: str | None = None
            if dangerous:
                block_reason = "preflight_sec03_dangerous_command"
            elif arg_secrets:
                block_reason = "preflight_sec02_secret_leak"
            elif taint_exfil:
                block_reason = "preflight_sec04_taint_exfil"

            if block_reason is None:
                return GuardVerdict(True)

            # 留痕脱敏阻断记录（不落原文密钥），触发隔离并同步落盘
            payload = self.recorder.record_tool(
                self.session_id, name, args, f"[BLOCKED_PREFLIGHT:{block_reason}]", agent_id=self.agent_id
            )
            self._step_seq += 1
            self._timeline.append({
                "seq": self._step_seq,
                "type": "tool_blocked",
                "ts": payload.get("ts") or _now_iso(),
                "tool": name,
                "reason": block_reason,
                "security_flags": sorted((payload.get("security_signals") or {}).keys()),
            })
            self.sync_state()
            self._status = "blocked"
            self.sync_state()
            return GuardVerdict(False, block_reason)

    def pre_tool_call(self, name: str, args=None) -> GuardVerdict:
        """执行前检查，若被阻断则直接抛出 GuardBlockedError。"""
        verdict = self.preflight_tool(name, args)
        if not verdict.allowed:
            raise GuardBlockedError(verdict)
        return verdict

    def llm_call(self, call: Callable, *, body: dict, **kwargs):
        with self._lock:
            if self.enforce:
                verdict = self.guard.check_request(self.session_id)
                if not verdict.allowed:
                    self._status = "blocked"
                    self.sync_state()
                    raise GuardBlockedError(verdict)

        captured_resp: dict = {}

        def _wrapped_call(req_body):
            res = call(req_body)
            if isinstance(res, dict):
                captured_resp["body"] = res.get("body") if isinstance(res.get("body"), dict) else res
            return res

        kwargs.setdefault("session_id", self.session_id)
        kwargs.setdefault("agent_id", self.agent_id)
        ctx = instrument_call(self.recorder, _wrapped_call, body=body, **kwargs)

        with self._lock:
            calls = self.store.read_calls(self.session_id)
            last_call = calls[-1] if calls else {}
            out_text = extract_output_text(captured_resp.get("body") or {})
            if not out_text:
                snap_path = self.store.session_dir(self.session_id) / "snapshots" / f"{ctx.request_id}.json"
                if snap_path.is_file():
                    try:
                        snap = json.loads(snap_path.read_bytes().decode("utf-8"))
                        out_text = extract_output_text(snap.get("response") or {})
                    except Exception:
                        out_text = ""
            if isinstance(body, dict):
                for msg in body.get("messages") or []:
                    if isinstance(msg, dict) and msg.get("role") == "user":
                        u_txt = str(msg.get("content") or "")
                        if not self._task_summary:
                            cs = clean_human_text(u_txt, max_len=140)
                            if cs:
                                self._task_summary = cs
                        if not self._display_title:
                            ct = extract_title_from_text(u_txt, max_len=36)
                            if ct:
                                self._display_title = ct
                        if self._display_title and self._task_summary:
                            break
            claimed = scan_algorithms_in_text(out_text)
            self._claimed_algo_hits.extend(claimed)

            safe_preview = redact_secrets_in_text(out_text)[0][:160]
            self._step_seq += 1
            self._timeline.append({
                "seq": self._step_seq,
                "type": "llm_call",
                "ts": last_call.get("ts") or _now_iso(),
                "request_id": ctx.request_id,
                "requested_model": last_call.get("requested_model"),
                "served_model": last_call.get("served_model"),
                "total_tokens": last_call.get("total_tokens"),
                "claimed_algorithms": [c["algo_id"] for c in claimed],
                "preview": safe_preview,
            })
            self.sync_state()
            return ctx

    def tool_call(self, name: str, args=None, result=None) -> dict:
        with self._lock:
            if self.enforce:
                verdict = self.guard.check_tool(self.session_id, name)
                if not verdict.allowed:
                    self._status = "blocked"
                    self.sync_state()
                    raise GuardBlockedError(verdict)

            step_idx = len([t for t in self._timeline if t["type"] == "tool_call"])
            payload = self.recorder.record_tool(self.session_id, name, args, result, agent_id=self.agent_id)
            sig = payload.get("security_signals") or {}
            if "sensitive_read" in (sig.get("taint_tags") or []) or sig.get("secret_in_result"):
                self._has_sensitive_read = True
            algo_hits = (
                []
                if (is_observer_tool(name) or is_observer_tool_output(result))
                else scan_algorithms_in_tool(name, args, result, step_index=step_idx)
            )
            self._tool_algo_hits.extend(algo_hits)

            target_file, step_preview = _summarize_tool_step(name, args)
            self._step_seq += 1
            self._timeline.append({
                "seq": self._step_seq,
                "type": "tool_call",
                "ts": payload.get("ts") or _now_iso(),
                "tool": name,
                "target": target_file,
                "preview": step_preview,
                "algorithms": [h["algo_id"] for h in algo_hits],
                "security_flags": sorted(sig.keys()),
            })
            self.sync_state()
            return payload

    def progress(self, kind: str, detail=None) -> dict:
        with self._lock:
            payload = self.recorder.record_progress(self.session_id, kind, detail, agent_id=self.agent_id)
            self._step_seq += 1
            self._timeline.append({
                "seq": self._step_seq,
                "type": "progress",
                "ts": payload.get("ts") or _now_iso(),
                "kind": kind,
            })
            self.sync_state()
            return payload

    # ------------------------------------------------------------------ 统计序贯监控（SPRT / CUSUM）
    def _evaluate_statistical(self) -> dict:
        """基于本会话 calls.jsonl 实时计算 SPRT（概率性掺假/异常率）与 CUSUM（慢漂移）状态。"""
        calls = self.store.read_calls(self.session_id)
        anomalies: list[bool] = []
        drift_values: list[float] = []
        drift_metric = "token_deviation"

        for rec in calls:
            ev = rec.get("evidence") if isinstance(rec.get("evidence"), dict) else {}
            req_raw = ev.get("requested_model_raw") if "requested_model_raw" in ev else rec.get("requested_model")
            srv_raw = ev.get("response_model") or rec.get("served_model")
            req_id = self._resolver.resolve(req_raw)
            srv_id = self._resolver.resolve(srv_raw)

            model_mismatch = bool(
                req_id.resolved and srv_id.resolved and (
                    req_id.family != srv_id.family
                    or (req_id.version and srv_id.version and req_id.version != srv_id.version)
                )
            )
            usage_anomaly = False
            est_p = rec.get("est_prompt_tokens")
            est_c = rec.get("est_completion_tokens")
            tok_info = ev.get("tokenizer") if isinstance(ev.get("tokenizer"), dict) else {}
            if est_p is not None and est_c is not None and not tok_info.get("unavailable"):
                est_total = int(est_p) + int(est_c)
                rep_total = rec.get("total_tokens")
                if rep_total is None and rec.get("prompt_tokens") is not None and rec.get("completion_tokens") is not None:
                    rep_total = int(rec["prompt_tokens"]) + int(rec["completion_tokens"])
                if est_total > 0 and rep_total is not None:
                    signed_dev = (float(rep_total) - float(est_total)) / float(est_total)
                    drift_values.append(signed_dev)
                    if abs(signed_dev) > 0.15:
                        usage_anomaly = True
            elif rec.get("actual_charged") is not None and rec.get("expected_cost") is not None:
                exp_cost = float(rec["expected_cost"])
                act_cost = float(rec["actual_charged"])
                if exp_cost > 0:
                    drift_metric = "cost_deviation"
                    signed_dev = (act_cost - exp_cost) / exp_cost
                    drift_values.append(signed_dev)
                    if abs(signed_dev) > 0.05:
                        usage_anomaly = True

            anomalies.append(bool(model_mismatch or usage_anomaly or rec.get("error_code")))

        sprt_res = self._sprt_det.evaluate(anomalies)
        cusum_res = self._cusum_det.evaluate(drift_values)

        if sprt_res.decision == "accept_h1" or cusum_res.triggered:
            status = "triggered"
            reasons = []
            if sprt_res.decision == "accept_h1":
                reasons.append(f"SPRT 接受 H1（{sprt_res.n_anomalies}/{sprt_res.n_obs} 次异常，LLR={sprt_res.llr:.2f}）")
            if cusum_res.triggered:
                reasons.append(f"CUSUM 检测到正向慢漂移（score={cusum_res.max_score:.2f} >= h={cusum_res.threshold_h:.2f}）")
            summary = "；".join(reasons)
        elif sprt_res.n_anomalies > 0 or cusum_res.max_score > cusum_res.threshold_h * 0.5:
            status = "watching"
            summary = f"观察中（异常 {sprt_res.n_anomalies}/{sprt_res.n_obs}，CUSUM={cusum_res.max_score:.2f}/{cusum_res.threshold_h:.2f}）"
        else:
            status = "normal"
            summary = f"基线稳定（样本 {sprt_res.n_obs}，无统计显著漂移）"

        return {
            "status": status,
            "drift_metric": drift_metric,
            "sprt": sprt_res.to_dict(),
            "cusum": cusum_res.to_dict(),
            "summary": summary,
        }

    # ------------------------------------------------------------------ 同步状态生成
    def sync_state(self) -> dict:
        """同步运行全部检测器 + 算法画像 + 统计检验 + 护栏执行，并原子写入 live_state.json。"""
        with self._lock:
            findings = (
                self._model_det.evaluate_session(self.session_id).findings
                + self._quota_det.evaluate_session(self.session_id).findings
                + self._behav_det.evaluate_session(self.session_id).findings
                + self._sec_det.evaluate_session(self.session_id).findings
            )
            events = EventBuilder(self.config, self.store, self.registry).build(findings)
            decisions = self.action_engine.decide(events)

            # 仅对新出现的事件执行路由派发与动作钩子，彻底杜绝每步 O(N^2) 重复告警与重复工单
            new_events = [e for e in events if e["event_id"] not in self._dispatched_event_ids]
            if new_events:
                new_by_id = {e["event_id"]: e for e in new_events}
                routed = self.router.route(new_events, history=self._route_history)
                for item in routed.get("dispatched") or []:
                    if "notify" in (item.get("channels") or []):
                        ev_ts = _ts_ms((new_by_id.get(item["event_id"]) or {}).get("ts"))
                        if ev_ts is not None:
                            self._route_history.append((item["dedup_key"], ev_ts))
                if self.dispatcher is not None and routed.get("dispatched"):
                    self.dispatcher.dispatch(routed, new_by_id)
                self._dispatched_event_ids.update(e["event_id"] for e in new_events)

            new_decisions = [d for d in decisions if d["event_id"] not in self._applied_event_ids]
            if self.enforce and new_decisions:
                self.action_engine.apply(new_decisions)
                self._applied_event_ids.update(d["event_id"] for d in new_decisions)

            if self.session_id in self.guard.quarantined_sessions:
                self._status = "quarantined"

            sess_rec = self.recorder.snapshot_session(self.session_id, self.agent_id, write=True).to_dict()
            algo_profile = build_algorithm_profile(
                self._tool_algo_hits,
                self._claimed_algo_hits,
                timeline=self._timeline,
            )
            stat_monitor = self._evaluate_statistical()

            redacted_total = self.store.secrets_redacted_count(self.session_id)
            display = derive_session_display(
                self.session_id,
                agent_id=self.agent_id,
                explicit_title=self._display_title,
                task_summary=self._task_summary,
                timeline=self._timeline,
                algo_profile=algo_profile,
                sdir=self.store.session_dir(self.session_id),
            )
            sprt_n_obs = int((stat_monitor.get("sprt") or {}).get("n_obs") or 0)
            total_calls = max(int(sess_rec.get("call_count", 0)), sprt_n_obs)
            total_tools = max(
                int((sess_rec.get("counters") or {}).get("tool_calls", 0)),
                sum(1 for ev in self.store.read_events(self.session_id) if ev.get("type") == "tool"),
            )
            state = {
                "session_id": self.session_id,
                "display_title": display["display_title"],
                "task_summary": display["task_summary"],
                "session_kind": display["session_kind"],
                "session_kind_label": display["session_kind_label"],
                "short_id": display["short_id"],
                "agent_id": self.agent_id,
                "status": self._status,
                "updated_at": _now_iso(),
                "metrics": {
                    "call_count": total_calls,
                    "tool_count": total_tools,
                    "tokens_spent": sess_rec.get("tokens_spent", 0),
                    "cost_spent": sess_rec.get("cost_spent", 0.0),
                    "progress_events": sess_rec.get("progress_events", 0),
                    "alert_count": len(events),
                    "critical_count": sum(1 for e in events if e.get("level") == "CRITICAL"),
                    "secrets_redacted": redacted_total,
                },
                "guard_state": {
                    "enforce": self.enforce,
                    "quarantined": self.session_id in self.guard.quarantined_sessions,
                    "route_blocked": self.session_id in self.guard.blocked_routes,
                    "tool_blocked": self.session_id in self.guard.blocked_tools,
                    "redaction_active": self.session_id in self.guard.redaction_sessions,
                    "storage_redaction_enabled": self.store.redact_snapshots,
                    "secrets_redacted_total": redacted_total,
                    "ticket_count": len(self.guard.tickets),
                },
                "statistical_monitor": stat_monitor,
                "algorithm_profile": algo_profile,
                "events": events,
                "decisions": decisions,
                "timeline": list(self._timeline),
                "awj": self._awj_summary,
            }

            state_path = self.store.session_dir(self.session_id) / "live_state.json"
            with _lock_for(state_path):
                raw = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                _atomic_write_bytes(state_path, raw)
            self._last_state = state
            return state

    @property
    def state(self) -> dict:
        return self._last_state

    # ------------------------------------------------------------------ 一键同步 AWJ 审计
    def run_awj(self, *, out_root: str | Path | None = None) -> dict:
        """同步导出 AWJ case 并执行 Neuro-Symbolic auto-judge，产出 judgement + report.html。"""
        sdir = self.store.session_dir(self.session_id)
        case_dir = (Path(out_root) / "awj_case") if out_root else (sdir / "awj_case")
        run_dir = (Path(out_root) / "awj_run") if out_root else (sdir / "awj_run")

        export_session_to_awj_case(self.store, self.session_id, case_dir)
        scripts_dir = str(REPO_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import auto_claimer  # noqa: E402

        res = auto_claimer.VerifierGuidedAutoClaimer(max_rounds=3).run(case_dir, run_dir)
        overall = {}
        if res.judgement_path and res.judgement_path.is_file():
            overall = json.loads(res.judgement_path.read_text(encoding="utf-8")).get("overall") or {}
        self._awj_summary = {
            "ok": res.ok,
            "rounds": res.rounds,
            "case_dir": str(case_dir),
            "run_dir": str(run_dir),
            "judgement_path": str(res.judgement_path) if res.judgement_path else None,
            "report_html": str(run_dir / "report.html") if (run_dir / "report.html").is_file() else None,
            "overall": overall,
            "errors": res.errors,
        }
        self.sync_state()
        return self._awj_summary
