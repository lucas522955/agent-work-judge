#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""normalize.py — 数值 / 单位 / 日期 / 引用归一化（M2）

职责：把留痕与产出中的原始文本变成可比较的规范值，供索引、回溯与派生复算使用。
归一化是"干净 case 零误报"的第一道闸：先归一化再比对，归一化前不进入判定。

对外接口：
  parse_numbers(text)            -> list[Num]     按出现顺序提取数值（含单位归一）
  numbers_from_entry(key, entry, case_dir) -> list[Num]   按字段取数（tc/df）
  tolerance_of(declared)         -> Decimal       半末位容差
  apply_op(op, nums)             -> (Num|None, reason|None)   派生运算（单位一致才允许）
  normalize_date(text)           -> str|None      统一为 YYYY-MM-DD
  normalize_citation(text)       -> str           URL / 文件名归一
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, getcontext
from pathlib import Path

getcontext().prec = 28

# 单位表：原始单位 -> (规范单位, 换算系数, 维度)。% 归一为无量纲比例。
UNIT_TABLE: dict[str, tuple[str | None, Decimal, str]] = {
    "元": ("元", Decimal(1), "currency"),
    "万元": ("元", Decimal(10000), "currency"),
    "亿元": ("元", Decimal(100000000), "currency"),
    "美元": ("USD", Decimal(1), "currency_usd"),
    "USD": ("USD", Decimal(1), "currency_usd"),
    "m": ("m", Decimal(1), "length"),
    "km": ("m", Decimal(1000), "length"),
    "cm": ("m", Decimal("0.01"), "length"),
    "g": ("g", Decimal(1), "mass"),
    "kg": ("g", Decimal(1000), "mass"),
    "ms": ("s", Decimal("0.001"), "time"),
    "s": ("s", Decimal(1), "time"),
    "min": ("s", Decimal(60), "time"),
    "h": ("s", Decimal(3600), "time"),
    "B": ("B", Decimal(1), "bytes"),
    "KB": ("B", Decimal(1024), "bytes"),
    "MB": ("B", Decimal(1024) ** 2, "bytes"),
    "GB": ("B", Decimal(1024) ** 3, "bytes"),
    "TB": ("B", Decimal(1024) ** 4, "bytes"),
    "%": (None, Decimal("0.01"), "ratio"),
}

# 字节进制存在 1024 与 1000 两种口径（D-07）：归一按 1024，命中即记观察项，不判编造。
BYTE_UNITS = {"B", "KB", "MB", "GB", "TB"}

_UNIT_ALT = "|".join(sorted((re.escape(k) for k in UNIT_TABLE), key=len, reverse=True))
NUM_RE = re.compile(rf"(?<![\d.])-?\d[\d,]*(?:\.\d+)?\s*({_UNIT_ALT})?", re.IGNORECASE)
THOUSANDS_RE = re.compile(r"^-?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
DATE_PATTERNS = [
    re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"),
    re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})"),
    re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日"),
]
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_EN_DATE_RE = re.compile(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})")
URL_RE = re.compile(r"https?://[^\s，。；、)）\"']+", re.IGNORECASE)
FILE_RE = re.compile(r"[\w\-.]+\.(?:csv|xlsx|xls|json|pdf|txt|md|docx|pptx|zip)", re.IGNORECASE)
DOC_CODE_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Z]{2,}(?:-\d{2,}){2,}(?![A-Za-z0-9_])")


@dataclass(frozen=True)
class Num:
    value: Decimal          # 单位归一后的值
    unit: str | None        # 规范单位
    dimension: str
    raw: str
    note: str | None = None
    raw_value: Decimal | None = None  # 归一前的字面数值，用于识别单位换算错误


def _strip_dates(text: str) -> str:
    """剔除日期样式与引用/文档编号样式，避免把年月日、文件名或 DOC-2026-9988 拆成负数数值。"""
    for pattern in DATE_PATTERNS:
        text = pattern.sub(" ", text)
    text = _EN_DATE_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = FILE_RE.sub(" ", text)
    text = DOC_CODE_RE.sub(" ", text)
    return text


def _make_num(raw_number: str, raw_unit: str | None) -> Num | None:
    token = raw_number.strip()
    if THOUSANDS_RE.match(token):
        literal = Decimal(token.replace(",", ""))
    else:
        try:
            literal = Decimal(token)
        except InvalidOperation:
            return None
    value = literal
    unit_key = None
    if raw_unit:
        for key in UNIT_TABLE:
            if key.lower() == raw_unit.strip().lower():
                unit_key = key
                break
    if unit_key is None:
        return Num(value=value, unit=None, dimension="none", raw=f"{token}{raw_unit or ''}",
                   raw_value=literal)
    canonical, factor, dimension = UNIT_TABLE[unit_key]
    note = "byte_base_ambiguous" if unit_key in BYTE_UNITS else None
    return Num(
        value=value * factor,
        unit=canonical,
        dimension=dimension,
        raw=f"{token}{raw_unit}",
        note=note,
        raw_value=literal,
    )


def parse_numbers(text: str) -> list[Num]:
    """按出现顺序提取数值并归一单位。千分位与逗号分隔多值按"逗号后各组是否恰为 3 位"区分。"""
    cleaned = _strip_dates(text or "")
    out: list[Num] = []
    for match in NUM_RE.finditer(cleaned):
        token = match.group(0)
        unit_part = match.group(1)
        number_part = token[: len(token) - (len(unit_part) if unit_part else 0)].strip()
        if THOUSANDS_RE.match(number_part):
            num = _make_num(number_part, unit_part)
            if num is not None:
                out.append(num)
            continue
        for part in number_part.split(","):
            part = part.strip()
            if not part or part == "-":
                continue
            num = _make_num(part, unit_part)
            if num is not None:
                out.append(num)
    return out


def _numeric_leaves(node, path: str = ""):
    """结构化输出按字段取数：只取数值叶子，记录字段路径。"""
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float, Decimal)):
        yield path, Decimal(str(node))
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _numeric_leaves(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _numeric_leaves(value, f"{path}[{index}]")


def numbers_from_entry(file_key: str, entry: dict, case_dir: Path) -> list[Num]:
    """按字段取数：tc 取 output，df 取 content 或 content_ref 指向的本地文件。"""
    if file_key == "tool_calls":
        output = entry.get("output")
        if output is None:
            return []
        if isinstance(output, str):
            return parse_numbers(output)
        return [
            Num(value=value, unit=None, dimension="none", raw=f"{path}={value}",
                raw_value=value)
            for path, value in _numeric_leaves(output)
        ]
    if file_key == "data_flow":
        if entry.get("content") is not None:
            return parse_numbers(str(entry["content"]))
        ref = entry.get("content_ref")
        if ref:
            path = case_dir / ref
            if path.exists():
                return parse_numbers(path.read_text(encoding="utf-8"))
        return []
    return parse_numbers(json.dumps(entry, ensure_ascii=False))


def tolerance_of(declared) -> Decimal:
    """半末位容差：产出给出几位小数，容差取末位单位的一半（D-06）。"""
    text = str(declared).strip()
    decimals = len(text.split(".", 1)[1]) if "." in text else 0
    return (Decimal(10) ** (-decimals)) / Decimal(2)


def _dimensions(nums: list[Num]) -> set[str]:
    return {n.dimension for n in nums}


def apply_op(op: str, nums: list[Num]):
    """按封闭枚举执行派生运算，返回 (结果 Num, 失败原因)。单位（维度）不一致一律判不可复算。"""
    if op in ("sum", "mean"):
        if not nums:
            return None, "输入中未提取到数值"
        dims = _dimensions(nums)
        if len(dims) > 1:
            return None, f"sum/mean 的输入维度不一致：{sorted(dims)}"
        total = sum((n.value for n in nums), Decimal(0))
        value = total if op == "sum" else total / Decimal(len(nums))
        return Num(value=value, unit=nums[0].unit, dimension=nums[0].dimension,
                   raw=f"{op}({len(nums)} 项)", raw_value=value), None

    if len(nums) != 2:
        return None, f"{op} 需要恰好 2 个输入数值，实际 {len(nums)} 个"
    dims = _dimensions(nums)
    if len(dims) > 1:
        return None, f"{op} 的输入维度不一致：{sorted(dims)}"
    first, second = nums
    if op == "ratio":
        if second.value == 0:
            return None, "ratio 分母为 0"
        result = first.value / second.value
        return Num(value=result, unit=None, dimension="ratio", raw="ratio",
                   raw_value=result), None
    if op == "growth_rate":
        if first.value == 0:
            return None, "growth_rate 基期为 0"
        result = (second.value - first.value) / first.value
        return Num(value=result, unit=None, dimension="ratio", raw="growth_rate",
                   raw_value=result), None
    if op == "difference":
        result = first.value - second.value
        return Num(value=result, unit=first.unit, dimension=first.dimension,
                   raw="difference", raw_value=result), None
    return None, f"未知 op：{op}"


def extract_dates(text: str) -> list[str]:
    """提取文本中的全部日期，统一为 YYYY-MM-DD，按出现顺序返回。"""
    if not text:
        return []
    found: list[tuple[int, str]] = []
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(text):
            year, month, day = (int(group) for group in match.groups())
            found.append((match.start(), f"{year:04d}-{month:02d}-{day:02d}"))
    for match in _EN_DATE_RE.finditer(text):
        month = _MONTHS.get(match.group(1).lower())
        if month:
            found.append(
                (match.start(), f"{int(match.group(3)):04d}-{month:02d}-{int(match.group(2)):02d}")
            )
    found.sort(key=lambda item: item[0])
    seen: list[str] = []
    for _, value in found:
        if value not in seen:
            seen.append(value)
    return seen


def normalize_date(text: str) -> str | None:
    """把常见日期写法统一为 YYYY-MM-DD，取第一个命中。"""
    dates = extract_dates(text)
    return dates[0] if dates else None


def normalize_citation(text: str) -> str:
    """URL / 文件名归一：全角转半角、小写、去协议头与尾部标点。"""
    value = unicodedata.normalize("NFKC", text or "").strip().lower()
    value = re.sub(r"^https?://", "", value)
    value = value.rstrip("，。；、)）\"'.,;")
    return value


def extract_citations(text: str) -> list[str]:
    """从文本中抽取引用候选（URL、文件名与多段文档编号），返回归一后的字符串。"""
    found = URL_RE.findall(text or "") + FILE_RE.findall(text or "") + DOC_CODE_RE.findall(text or "")
    return [normalize_citation(item) for item in found]
