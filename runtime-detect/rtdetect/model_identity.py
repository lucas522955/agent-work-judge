#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""model_identity.py — 模型名三层归一（别名表 → 写法归一 → 族/版本切分）。

口径（对齐《W2 方案》§2 与核准单）：
  - 变体后缀不合并：gpt-4o 与 gpt-4o-mini 是不同族；
  - latest / preview / exp / dev 视为浮动标记 → version=None（不钉版本）；
  - 只有落在 known_families 白名单里的族才算 resolved；表外名 resolved=False，
    供调用方"只打标、不判定"（保干净流量零误报）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import Config


@dataclass(frozen=True)
class ModelIdentity:
    raw: str | None
    canonical: str | None
    family: str | None
    version: str | None
    resolved: bool

    def to_dict(self) -> dict:
        return {
            "raw": self.raw,
            "canonical": self.canonical,
            "family": self.family,
            "version": self.version,
            "resolved": self.resolved,
        }


class ModelIdentityResolver:
    def __init__(self, config: Config) -> None:
        norm = config.model_normalization
        self.aliases = {str(k).lower(): str(v).lower() for k, v in (norm.get("aliases") or {}).items()}
        self.strip_prefixes = tuple(str(item).lower() for item in (norm.get("strip_prefixes") or ()))
        self.rewrites = tuple(
            (re.compile(str(item["pattern"])), str(item["replace"]))
            for item in (norm.get("rewrites") or [])
        )
        self.version_patterns = tuple(re.compile(str(item)) for item in (norm.get("version_patterns") or ()))
        self.floating_markers = tuple(str(item).lower() for item in (norm.get("floating_markers") or ()))
        self.known_families = {str(item) for item in (norm.get("known_families") or ())}

    # ------------------------------------------------------------------ 归一
    def _normalize(self, raw: str) -> str:
        text = raw.strip().lower().replace("_", "-")
        for _ in range(4):  # 别名可能多跳；限次防环
            mapped = self.aliases.get(text)
            if mapped is None or mapped == text:
                break
            text = mapped
        for prefix in self.strip_prefixes:
            if text.startswith(prefix):
                text = text[len(prefix):]
                break
        for pattern, replace in self.rewrites:
            text = pattern.sub(replace, text)
        return text.strip("-")

    def _split(self, text: str) -> tuple[str, str | None]:
        """返回 (族候选, 版本)；浮动标记存在时版本一律为 None。"""
        floating = False
        body = text
        for marker in self.floating_markers:
            suffix = f"-{marker}"
            if body.endswith(suffix):
                body = body[: -len(suffix)]
                floating = True
                break

        parts: list[str] = []
        changed = True
        while changed:
            changed = False
            for pattern in self.version_patterns:
                match = pattern.search(body)
                if match:
                    parts.append(match.group(0).lstrip("-@"))
                    body = (body[: match.start()] + body[match.end():]).strip("-")
                    changed = True
                    break
        version = None if floating else (".".join(reversed(parts)) or None)
        return body, version

    def resolve(self, name) -> ModelIdentity:
        if name is None:
            return ModelIdentity(None, None, None, None, False)
        raw = str(name)
        text = self._normalize(raw)
        if not text:
            return ModelIdentity(raw, None, None, None, False)

        # 完整名先查白名单：覆盖 o1-preview 这类"标记即族名一部分"的情况
        if text in self.known_families:
            return ModelIdentity(raw, text, text, None, True)

        family, version = self._split(text)
        if family in self.known_families:
            canonical = f"{family}-{version}" if version else family
            return ModelIdentity(raw, canonical, family, version, True)
        return ModelIdentity(raw, None, None, None, False)
