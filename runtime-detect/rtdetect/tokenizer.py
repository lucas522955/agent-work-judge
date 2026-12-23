#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tokenizer.py — 独立 token 估算（tiktoken 可选依赖 + 字符类别启发式）。

口径（对齐《W2 方案》§4 与核准单）：
  - OpenAI 族用 tiktoken 精确估算；tiktoken 缺失 → est_* 置 null + unavailable=true；
  - 非 OpenAI 族用字符类别启发式，结果一律标 approximate=true；
  - approximate 估算**不参与** MDL-04 判定（tokenizer.fallback.judge，默认 false），
    但仍落盘留痕，供人工 / 后续校准。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import socket
import tempfile
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .recorder import extract_output_text, extract_tool_calls

# 常见 OpenAI tiktoken 词表 URL（用于本地缓存探测，避免离线环境阻塞 25s 等待下载）
_TIKTOKEN_BLOB_URLS: dict[str, str] = {
    "o200k_base": "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken",
    "cl100k_base": "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
    "p50k_base": "https://openaipublic.blob.core.windows.net/encodings/p50k_base.tiktoken",
    "r50k_base": "https://openaipublic.blob.core.windows.net/encodings/r50k_base.tiktoken",
}
_SHARED_TIKTOKEN_CACHE: dict[str, object] = {}


def _is_tiktoken_cached(encoding_name: str) -> bool:
    """检查 tiktoken 本地磁盘缓存是否已有对应词表文件。"""
    blob_url = _TIKTOKEN_BLOB_URLS.get(encoding_name)
    if not blob_url:
        return False
    cache_key = hashlib.sha1(blob_url.encode("utf-8")).hexdigest()
    candidates = [
        os.environ.get("TIKTOKEN_CACHE_DIR"),
        os.environ.get("DATA_GYM_CACHE_DIR"),
        os.path.join(tempfile.gettempdir(), "data-gym-cache"),
    ]
    for root in candidates:
        if root and (Path(root) / cache_key).is_file():
            return True
    return False


def _can_reach_tiktoken_remote(timeout: float = 1.5) -> bool:
    """快速探测远端词表/代理是否可达，防止离线或不可达代理下 tiktoken 无超时挂死。"""
    if os.environ.get("RTDETECT_TIKTOKEN_OFFLINE", "").strip().lower() in {"1", "true", "yes"}:
        return False
    proxy = (
        os.environ.get("HTTPS_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("http_proxy")
    )
    host = "openaipublic.blob.core.windows.net"
    port = 443
    if proxy:
        parsed = urllib.parse.urlparse(proxy if "://" in proxy else f"http://{proxy}")
        if parsed.hostname:
            host = parsed.hostname
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@dataclass(frozen=True)
class Estimate:
    tokens: int | None
    approximate: bool
    provider: str          # tiktoken | char_class | unavailable
    unavailable: bool

    def to_dict(self) -> dict:
        return {
            "tokens": self.tokens,
            "approximate": self.approximate,
            "provider": self.provider,
            "unavailable": self.unavailable,
        }


def prompt_text(body) -> tuple[str, int]:
    """请求体的可估算文本 + 消息条数（用于 chat template 开销近似）。"""
    if not isinstance(body, dict):
        return "", 0
    parts: list[str] = []
    messages = body.get("messages") or []
    count = 0
    for message in messages:
        if not isinstance(message, dict):
            continue
        count += 1
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts.extend(str(item.get("text", "")) for item in content if isinstance(item, dict))
    for key in ("prompt", "input"):
        if isinstance(body.get(key), str):
            parts.append(body[key])
    if body.get("tools"):
        parts.append(json.dumps(body["tools"], ensure_ascii=False, sort_keys=True))
    return "\n".join(parts), count


def completion_text(body) -> str:
    """响应体的可估算文本（助手文本 + 工具调用参数）。"""
    parts = [extract_output_text(body)]
    for call in extract_tool_calls(body):
        parts.append(str(call.get("name") or ""))
        parts.append(str(call.get("arguments") or ""))
    return "\n".join(part for part in parts if part)


class Tokenizer:
    def __init__(self, config: Config, backend=None, disable_backend: bool = False) -> None:
        cfg = config.tokenizer
        openai = cfg.get("openai") or {}
        self.encodings = {str(k): str(v) for k, v in (openai.get("encodings") or {}).items()}
        self.message_overhead = int(cfg.get("message_overhead_tokens", 4))
        fallback = cfg.get("fallback") or {}
        self.ratios = {str(k): float(v) for k, v in (fallback.get("ratios") or {}).items()}
        if disable_backend:
            self._backend = None
        else:
            self._backend = backend if backend is not None else self._load_backend()
        self._cache: dict[str, object] = {}

    @staticmethod
    def _load_backend():
        try:  # 可选依赖：缺失不报错，走 unavailable 路径
            import tiktoken
        except Exception:
            return None
        return tiktoken

    @property
    def backend_available(self) -> bool:
        return self._backend is not None

    def _encoding(self, name: str):
        if self._backend is None:
            return None
        if name not in self._cache:
            is_real_tiktoken = getattr(self._backend, "__name__", "") == "tiktoken"
            if is_real_tiktoken and name in _SHARED_TIKTOKEN_CACHE:
                self._cache[name] = _SHARED_TIKTOKEN_CACHE[name]
            else:
                if is_real_tiktoken and not _is_tiktoken_cached(name) and not _can_reach_tiktoken_remote():
                    self._cache[name] = None
                    _SHARED_TIKTOKEN_CACHE[name] = None
                else:
                    try:
                        enc = self._backend.get_encoding(name)
                    except Exception:
                        enc = None
                    self._cache[name] = enc
                    if is_real_tiktoken:
                        _SHARED_TIKTOKEN_CACHE[name] = enc
        return self._cache[name]

    def estimate(self, text: str, family: str | None) -> Estimate:
        encoding_name = self.encodings.get(family or "")
        if encoding_name:
            encoding = self._encoding(encoding_name)
            if encoding is None:
                return Estimate(None, False, "unavailable", True)
            try:
                return Estimate(len(encoding.encode(text or "")), False, "tiktoken", False)
            except Exception:
                return Estimate(None, False, "unavailable", True)
        return self._heuristic(text)

    def _heuristic(self, text: str) -> Estimate:
        cjk = ascii_count = other = 0
        for char in text or "":
            code = ord(char)
            if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF:
                cjk += 1
            elif code < 128:
                ascii_count += 1
            else:
                other += 1
        tokens = math.ceil(
            cjk * self.ratios.get("cjk", 0.8)
            + ascii_count * self.ratios.get("ascii", 0.25)
            + other * self.ratios.get("other", 0.35)
        )
        return Estimate(tokens, True, "char_class", False)

    def estimate_prompt(self, body, family: str | None) -> Estimate:
        text, messages = prompt_text(body)
        base = self.estimate(text, family)
        if base.tokens is None:
            return base
        return Estimate(base.tokens + self.message_overhead * messages, base.approximate, base.provider, False)

    def estimate_completion(self, body, family: str | None) -> Estimate:
        return self.estimate(completion_text(body), family)
