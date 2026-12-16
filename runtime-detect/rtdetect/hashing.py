#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hashing.py — 记录层哈希口径。

口径（对齐指令 §2 "归一化后 sha256，复用 hashutil 口径"）：
  - 不重复实现哈希，直接加载 AWJ 的 scripts/hashutil.py：CRLF / 孤立 CR 归一为 LF
    后再算 sha256，因此同一内容无论 LF 还是 CRLF 检出，哈希一致；
  - 文本（prompt / output）按 UTF-8 编码后取哈希；
  - 结构化对象（tool args、请求消息、参数）先做确定性序列化
    （sort_keys=True、紧凑分隔符、ensure_ascii=False）再取哈希。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_AWJ_HASHUTIL = Path(__file__).resolve().parents[2] / "scripts" / "hashutil.py"


def _load_awj_hashutil():
    if not _AWJ_HASHUTIL.is_file():
        raise RuntimeError(f"找不到 AWJ hashutil：{_AWJ_HASHUTIL}（哈希口径必须与 AWJ 一致）")
    spec = importlib.util.spec_from_file_location("awj_hashutil", _AWJ_HASHUTIL)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise RuntimeError(f"无法加载 {_AWJ_HASHUTIL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_hashutil = _load_awj_hashutil()

canonical_bytes = _hashutil.canonical_bytes
sha256_bytes = _hashutil.sha256_bytes
sha256_file = _hashutil.sha256_file


def text_hash(text: str) -> str:
    """文本哈希：UTF-8 编码 + 换行归一（口径同 AWJ hashutil）。"""
    return sha256_bytes(str(text).encode("utf-8"))


def json_hash(obj) -> str:
    """结构化对象哈希：确定性序列化后取哈希。"""
    canonical = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return text_hash(canonical)


def maybe_json_hash(obj) -> str | None:
    """None → None（留痕不全时不得编造哈希）。"""
    if obj is None:
        return None
    return json_hash(obj)
