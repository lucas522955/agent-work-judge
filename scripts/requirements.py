#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""requirements.py — 需求显式化的结构校验与派生统计（M2）

M2 只做确定性部分：来源句是否被引用、隐式派生是否合法、派生数是否超过显式数。
需求层的完成度判定（产出是否满足某条需求）需要语义判断，留到 M3 的 rules.py。
"""

from __future__ import annotations

import re


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def analyze(case) -> dict:
    items = [item for item in case.items.get("requirements", []) if isinstance(item, dict)]
    source = [item for item in items if item.get("kind") == "source_sentence"]
    explicit = [item for item in items if item.get("kind") == "explicit"]
    derived = [item for item in items if item.get("kind") == "derived"]

    referenced: set[str] = set()
    for item in explicit + derived:
        for ref in item.get("source_evidence_ids") or []:
            referenced.add(ref)

    coverage_gaps = [item["id"] for item in source if item.get("id") not in referenced]

    raw_text = (case.files.get("requirements") or {}).get("raw_text", "")
    normalized_raw = _normalize_ws(raw_text)
    unlocated = [
        item["id"] for item in source
        if item.get("id") and _normalize_ws(item.get("text", "")) not in normalized_raw
    ]

    rejected_derivations = []
    for item in derived:
        problems = []
        refs = item.get("source_evidence_ids") or []
        if not refs:
            problems.append("缺少 source_evidence_ids")
        if not item.get("derivation"):
            problems.append("缺少 derivation")
        for ref in refs:
            _key, target = case.entry(ref)
            if target is None:
                problems.append(f"source_evidence_ids 指向的 {ref} 不存在")
            elif target.get("kind") != "source_sentence":
                problems.append(f"source_evidence_ids 指向的 {ref} 不是来源句")
        if problems:
            rejected_derivations.append({
                "text": item.get("text", ""),
                "reason": "；".join(problems),
            })

    explicit_count = len(explicit)
    derived_count = len(derived)
    exceeds = derived_count > explicit_count

    warnings = []
    if exceeds:
        warnings.append({
            "code": "derivation_exceeds_explicit",
            "target": "requirements.json",
            "message": (
                f"隐式派生需求 {derived_count} 条超过显式需求 {explicit_count} 条，"
                f"需人工确认派生是否越界（D-09）。"
            ),
        })

    return {
        "source_sentence_ids": [item.get("id") for item in source],
        "explicit_ids": [item.get("id") for item in explicit],
        "derived_ids": [item.get("id") for item in derived],
        "coverage_gaps": coverage_gaps,
        "unlocated_source_sentences": unlocated,
        "rejected_derivations": rejected_derivations,
        "derivation_stats": {
            "explicit_count": explicit_count,
            "derived_count": derived_count,
            "exceeds_explicit": exceeds,
        },
        "warnings": warnings,
    }
