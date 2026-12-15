#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hashutil.py — 统一的完整性哈希口径（换行无关）。

背景：冻结 case 的 manifest.sha256 曾绑定文件换行符（Windows 文本模式写出 CRLF，
Linux/LF 检出即 sha256_mismatch），导致"冻结验收 case"跨平台不可复现。

约定：所有 sha256 一律对**换行归一为 LF**后的字节计算（CRLF→LF、孤立 CR→LF）。
loader / validate / pipeline / gen_rules_md / 构建脚本共用本模块，保证：
  - 同一内容无论以 LF 还是 CRLF 检出，哈希一致；
  - manifest 声明值与运行时校验值口径相同。

注意：只归一改行符，不改其它字节（不 strip、不改编码），以免掩盖真实内容差异。
"""
from __future__ import annotations

import hashlib
from pathlib import Path


def canonical_bytes(data: bytes) -> bytes:
    """把 CRLF 与孤立 CR 统一为 LF，其余字节不动。"""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(canonical_bytes(data)).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())