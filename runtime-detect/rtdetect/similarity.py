#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""similarity.py — 输出文本相似度（可复算、不落原文）。

口径（《W4 方案》§2 + v1.2 MinHash 升级）：
  - 归一化：Unicode NFC → 换行统一为 \\n → 连续空白折叠为单空格 → 去首尾空白 → 可选 casefold；
  - 默认模式（method="jaccard"）：字符 n-gram（默认 3）的 sha256 前 8 hex，去重后升序；
    超限标 truncated=True，判定侧把 truncated 视为不可比（零误报优先）。
  - 长输出无截断模式（method="minhash"）：128 维确定性 MinHash 签名（Mersenne 素数 2^61-1），
    任意长度输出均保持 O(1) 体积、零原文落盘、可复算近似 Jaccard，彻底消除长输出 BHV-01 退化。
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

from .hashing import sha256_bytes

_WS = re.compile(r"\s+")

DEFAULT_SHINGLE_SIZE = 3
DEFAULT_MAX_SHINGLES = 1024
DEFAULT_MINHASH_PERMS = 128

_MERSENNE_PRIME = (1 << 61) - 1


def _build_minhash_params(num_perm: int) -> tuple[tuple[int, int], ...]:
    """确定性生成 MinHash 线性同余参数 (a_i, b_i)，跨平台/跨版本完全一致。"""
    params: list[tuple[int, int]] = []
    for idx in range(num_perm):
        digest = hashlib.sha256(f"rtdetect-minhash-v1-{idx}".encode("ascii")).digest()
        a = (int.from_bytes(digest[:8], "big") % (_MERSENNE_PRIME - 1)) + 1
        b = int.from_bytes(digest[8:16], "big") % _MERSENNE_PRIME
        params.append((a, b))
    return tuple(params)


_MINHASH_CACHE: dict[int, tuple[tuple[int, int], ...]] = {
    DEFAULT_MINHASH_PERMS: _build_minhash_params(DEFAULT_MINHASH_PERMS)
}


def _minhash_params(num_perm: int) -> tuple[tuple[int, int], ...]:
    if num_perm not in _MINHASH_CACHE:
        _MINHASH_CACHE[num_perm] = _build_minhash_params(num_perm)
    return _MINHASH_CACHE[num_perm]


def normalize(text: str | None, *, casefold: bool = True) -> str:
    """归一化：NFC → 换行统一 → 空白折叠 → strip → 可选 casefold。"""
    if text is None:
        return ""
    out = unicodedata.normalize("NFC", str(text))
    out = out.replace("\r\n", "\n").replace("\r", "\n")
    out = _WS.sub(" ", out).strip()
    return out.casefold() if casefold else out


def minhash_fingerprint(
    text: str | None,
    *,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
    num_perm: int = DEFAULT_MINHASH_PERMS,
    casefold: bool = True,
) -> dict:
    """生成固定长度 MinHash 签名载荷（不含原文，任意长文本不截断）。"""
    normalized = normalize(text, casefold=casefold)
    k = max(16, int(num_perm))
    size = max(1, int(shingle_size))
    payload = {
        "method": "minhash",
        "norm_hash": sha256_bytes(normalized.encode("utf-8")),
        "minhash": [],
        "num_perm": k,
        "size": 0,
        "truncated": False,
        "shingle_size": size,
        "casefold": bool(casefold),
    }
    if not normalized:
        return payload
    grams = {normalized[i:i + size] for i in range(max(1, len(normalized) - size + 1))}
    hashes = [
        int.from_bytes(hashlib.blake2b(g.encode("utf-8"), digest_size=8).digest(), "big") % _MERSENNE_PRIME
        for g in grams
    ]
    params = _minhash_params(k)
    sig = [min((a * h + b) % _MERSENNE_PRIME for h in hashes) for a, b in params]
    payload["minhash"] = sig
    payload["size"] = len(grams)
    return payload


def minhash_similarity(left: dict | None, right: dict | None) -> float | None:
    """比较两个 MinHash 签名载荷，返回近似 Jaccard ∈ [0.0, 1.0]。"""
    if not isinstance(left, dict) or not isinstance(right, dict):
        return None
    left_hash, right_hash = left.get("norm_hash"), right.get("norm_hash")
    if left_hash and right_hash and left_hash == right_hash:
        return 1.0
    sig_l = left.get("minhash") or []
    sig_r = right.get("minhash") or []
    if not sig_l or not sig_r or len(sig_l) != len(sig_r):
        return None
    matches = sum(1 for a, b in zip(sig_l, sig_r) if a == b)
    return matches / len(sig_l)


def fingerprint(
    text: str | None,
    *,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
    max_shingles: int = DEFAULT_MAX_SHINGLES,
    casefold: bool = True,
    method: str = "jaccard",
    num_perm: int = DEFAULT_MINHASH_PERMS,
) -> dict:
    """生成可落盘的指纹载荷（不含原文）。空文本 → fingerprints 为空、size=0。"""
    if method == "minhash":
        return minhash_fingerprint(text, shingle_size=shingle_size, num_perm=num_perm, casefold=casefold)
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
    """两个指纹载荷的相似度；自动适配 MinHash 与精确 Jaccard。"""
    if not isinstance(left, dict) or not isinstance(right, dict):
        return None
    left_hash, right_hash = left.get("norm_hash"), right.get("norm_hash")
    if left_hash and right_hash and left_hash == right_hash:
        return 1.0                      # 归一后完全相同，截断也不影响
    if left.get("minhash") and right.get("minhash"):
        return minhash_similarity(left, right)
    left_set = set(left.get("fingerprints") or [])
    right_set = set(right.get("fingerprints") or [])
    if not left_set or not right_set:
        return None
    if left.get("truncated") or right.get("truncated"):
        return None                     # 截断不可比：防高估误报
    union = len(left_set | right_set)
    return len(left_set & right_set) / union if union else None
