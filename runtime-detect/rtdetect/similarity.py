#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""similarity.py — 输出文本相似度（可复算、不落原文）。

口径（《W4 方案》§2）：
  - 归一化：Unicode NFC → 换行统一为 \\n → 连续空白折叠为单空格 → 去首尾空白 → 可选 casefold；
  - 指纹：字符 n-gram（默认 3）的 sha256 前 8 hex，去重后升序；
  - 相似度：归一文本哈希相等 → 1.0（快路径）；否则 Jaccard(|A∩B| / |A∪B|)；
  - 体积上限 max_shingles：超限只保留前 N 个指纹并标 truncated=True。
    **判定侧把 truncated 视为"不可比"**（截断后的集合既可能高估也可能低估相似度，
    只有"归一哈希相等 → 1.0"在截断下仍然精确），以此保证零误报优先。
"""
from __future__ import annotations

import re
import unicodedata

from .hashing import sha256_bytes

_WS = re.compile(r"\s+")

DEFAULT_SHINGLE_SIZE = 3
DEFAULT_MAX_SHINGLES = 1024


def normalize(text: str | None, *, casefold: bool = True) -> str:
    """归一化：NFC → 换行统一 → 空白折叠 → strip → 可选 casefold。"""
    if text is None:
        return ""
    out = unicodedata.normalize("NFC", str(text))
    out = out.replace("\r\n", "\n").replace("\r", "\n")
    out = _WS.sub(" ", out).strip()
    return out.casefold() if casefold else out


def fingerprint(text: str | None, *, shingle_size: int = DEFAULT_SHINGLE_SIZE,
                max_shingles: int = DEFAULT_MAX_SHINGLES, casefold: bool = True) -> dict:
    """生成可落盘的指纹载荷（不含原文）。空文本 → fingerprints 为空、size=0。"""
    normalized = normalize(text, casefold=casefold)
    payload = {
        "norm_hash": sha256_bytes(normalized.encode("utf-8")),
        "fingerprints": [],
        "size": 0,
        "truncated": False,
        "shingle_size": max(1, int(shingle_size)),
        "casefold": bool(casefold),
    }
    if not normalized:
        return payload
    size = max(1, int(shingle_size))
    grams = {normalized[i:i + size] for i in range(max(1, len(normalized) - size + 1))}
    prints = sorted(sha256_bytes(gram.encode("utf-8"))[:8] for gram in grams)
    limit = max(1, int(max_shingles))
    payload["truncated"] = len(prints) > limit
    payload["fingerprints"] = prints[:limit]
    payload["size"] = len(payload["fingerprints"])
    return payload


def similarity(left: dict | None, right: dict | None) -> float | None:
    """两个指纹载荷的相似度；不可比（缺失 / 空集 / 任一截断且哈希不等）→ None。"""
    if not isinstance(left, dict) or not isinstance(right, dict):
        return None
    left_hash, right_hash = left.get("norm_hash"), right.get("norm_hash")
    if left_hash and right_hash and left_hash == right_hash:
        return 1.0                      # 归一后完全相同，截断也不影响
    left_set = set(left.get("fingerprints") or [])
    right_set = set(right.get("fingerprints") or [])
    if not left_set or not right_set:
        return None
    if left.get("truncated") or right.get("truncated"):
        return None                     # 截断不可比：防高估误报
    union = len(left_set | right_set)
    return len(left_set & right_set) / union if union else None
