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

import json
import math
from dataclasses import dataclass

from .config import Config
from .recorder import extract_output_text, extract_tool_calls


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
            try:
                self._cache[name] = self._backend.get_encoding(name)
            except Exception:
                self._cache[name] = None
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
