#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""indexer.py — 证据回溯索引（M2）

按 overall-design 5.1 建四类倒排索引：number / entity / datetime / citation。
证据来源限定为 tool_calls 的输出、data_flow 的内容、trace 的 summary+detail。

刻意不把 artifacts 纳入证据索引：产出是 claim 的来源，若同时作为证据，
任何数字都能在产出里"自证"，零误报就成了空话。art 只用于定位 claim，不作证据。
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import normalize

EVIDENCE_KEYS = ["tool_calls", "data_flow", "trace"]
FILE_NAME = {
    "tool_calls": "tool_calls.json",
    "data_flow": "data_flow.json",
    "trace": "trace.json",
}
ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def _entry_texts(file_key: str, entry: dict, case_dir: Path) -> list[str]:
    """取条目中承载证据的文本片段。"""
    if file_key == "tool_calls":
        output = entry.get("output")
        if output is None:
            return []
        if isinstance(output, str):
            return [output]
        return [json.dumps(output, ensure_ascii=False)]
    if file_key == "data_flow":
        if entry.get("content") is not None:
            return [str(entry["content"])]
        ref = entry.get("content_ref")
        if ref:
            path = case_dir / ref
            if path.exists():
                return [path.read_text(encoding="utf-8")]
        return []
    texts = []
    for field_name in ("summary", "detail"):
        value = entry.get(field_name)
        if value:
            texts.append(str(value))
    return texts


def _tokens(text: str) -> set[str]:
    tokens = {token.lower() for token in ASCII_TOKEN_RE.findall(text)}
    for run in CJK_RE.findall(text):
        for index in range(len(run) - 1):
            tokens.add(run[index:index + 2])
    return tokens


def tokens(text: str) -> set[str]:
    """实体 token 集合（ASCII 词 + CJK 二元组），供跨模块做实体对齐判断。"""
    return _tokens(text or "")


def dimension_compatible(source_dimension: str, claim_dimension: str) -> bool:
    """量纲可对齐口径（M3 核验单偏离 2，裁决采纳）：双方量纲相同，或任一方未标注单位（none）。

    直接命中路径对未标注单位的来源是接受的（search_number 未命中后由 any-dimension 分支
    判 R-EVD-01，且明确"未标注单位不构成量纲冲突"），因此冲突定位（R-EVD-06）与近似检索
    （R-EVD-02a）必须用同一口径，否则"来源写 120000 判有来源、产出写 121000 判编造"自相矛盾。
    双方都标注了单位且量纲不同，仍不视为同一事实（走 R-EVD-07b 口径）。
    """
    return (source_dimension == claim_dimension
            or source_dimension == "none" or claim_dimension == "none")


def entry_texts(file_key: str, entry: dict, case_dir: Path) -> list[str]:
    """条目中承载证据的文本片段，供语义判据（如夸大校验）取原文。"""
    return _entry_texts(file_key, entry, case_dir)


class EvidenceIndex:
    """四类倒排索引。检索结果一律返回条目 id，便于直接写入 evidence_ids。"""

    def __init__(self) -> None:
        self.numbers: list[tuple[str, normalize.Num]] = []
        self.dates: list[tuple[str, str]] = []
        self.citations: list[tuple[str, str]] = []
        self.entities: list[tuple[str, str]] = []
        self.entries: set[str] = set()
        self.file_ranges: dict[str, tuple[str, str] | None] = {}
        self.missing_files: list[str] = []

    @classmethod
    def build(cls, case) -> "EvidenceIndex":
        index = cls()
        for key in EVIDENCE_KEYS:
            if not case.present.get(key):
                index.missing_files.append(FILE_NAME[key])
                index.file_ranges[key] = None
                continue
            ids_in_file = []
            for entry in case.items.get(key, []):
                if not isinstance(entry, dict) or not entry.get("id"):
                    continue
                entry_id = entry["id"]
                ids_in_file.append(entry_id)
                index.entries.add(entry_id)
                index._index_entry(key, entry, case.case_dir)
            index.file_ranges[key] = (
                (min(ids_in_file), max(ids_in_file)) if ids_in_file else None
            )
        return index

    def _index_entry(self, file_key: str, entry: dict, case_dir: Path) -> None:
        entry_id = entry["id"]
        for num in normalize.numbers_from_entry(file_key, entry, case_dir):
            self.numbers.append((entry_id, num))
        for text in _entry_texts(file_key, entry, case_dir):
            for iso in normalize.extract_dates(text):
                self.dates.append((entry_id, iso))
            for citation in normalize.extract_citations(text):
                self.citations.append((entry_id, citation))
            for token in _tokens(text):
                self.entities.append((entry_id, token))

    # ------------------------------------------------------------ 检索

    def search_number(self, value: Decimal, dimension: str, tolerance: Decimal) -> list[str]:
        hits = []
        for entry_id, num in self.numbers:
            if num.dimension != dimension:
                continue
            if abs(num.value - value) <= tolerance:
                hits.append(entry_id)
        return sorted(set(hits))

    def search_value_any_dimension(self, value: Decimal, tolerance: Decimal) -> list[tuple[str, str]]:
        """忽略维度按归一值检索，返回 (条目 id, 维度)，用于识别量纲不符。"""
        hits = {
            (entry_id, num.dimension)
            for entry_id, num in self.numbers
            if abs(num.value - value) <= tolerance
        }
        return sorted(hits)

    def search_raw_value(self, raw_value: Decimal, tolerance: Decimal) -> list[tuple[str, str]]:
        """按归一前的字面数值检索，返回 (条目 id, 维度)，用于识别单位换算错误。"""
        hits = {
            (entry_id, num.dimension)
            for entry_id, num in self.numbers
            if num.raw_value is not None and abs(num.raw_value - raw_value) <= tolerance
        }
        return sorted(hits)

    def search_near(self, value: Decimal, dimension: str, relative: Decimal) -> list[tuple[str, str]]:
        """同量纲近似值检索（相对误差内），用于识别"有同主题来源但值不符"。

        量纲对齐口径与冲突定位一致（dimension_compatible），未标注单位的来源同样可对齐。
        """
        if value == 0:
            return []
        hits = {
            (entry_id, num.raw)
            for entry_id, num in self.numbers
            if dimension_compatible(num.dimension, dimension)
            and abs(num.value - value) <= abs(value) * relative
        }
        return sorted(hits)

    def search_date(self, iso: str) -> list[str]:
        return sorted({entry_id for entry_id, value in self.dates if value == iso})

    def search_citation(self, normalized: str) -> list[str]:
        return sorted({entry_id for entry_id, value in self.citations if value == normalized})

    def search_entity(self, token: str) -> list[str]:
        needle = token.lower()
        return sorted({entry_id for entry_id, value in self.entities if value == needle})

    # ------------------------------------------------------------ 统计与范围

    def stats(self) -> dict:
        return {
            "indexed_entries": len(self.entries),
            "numbers": len({(e, n.raw) for e, n in self.numbers}),
            "entities": len({(e, t) for e, t in self.entities}),
            "datetimes": len({(e, d) for e, d in self.dates}),
            "citations": len({(e, c) for e, c in self.citations}),
        }

    def scope(self, index_types: list[str], note: str | None = None) -> dict:
        """生成 searched_scope：只声明真正检索过的文件与 id 区间。"""
        files = []
        id_ranges = []
        for key in EVIDENCE_KEYS:
            if key in self.missing_files:
                continue
            files.append(FILE_NAME[key])
            ranges = self.file_ranges.get(key)
            if ranges:
                id_ranges.append(f"{ranges[0]}~{ranges[1]}")
        if self.missing_files:
            missing = "、".join(self.missing_files)
            note = (note + "；" if note else "") + f"以下输入不可用，未纳入检索范围：{missing}"
        scope = {"files": files or ["（无可用证据文件）"], "index_types": index_types}
        if id_ranges:
            scope["id_ranges"] = id_ranges
        if note:
            scope["note"] = note
        return scope
