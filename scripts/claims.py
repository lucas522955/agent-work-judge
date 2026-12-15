#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""claims.py — 关键事实候选召回与覆盖自检（M2 起，M3 放宽语义类）

按 overall-design 第 6 节：claims.py 只做候选召回，判定仍由 Agent 完成。
确定性回溯由 rules.judge_claim 支持 number / date / citation 三类事实；
entity / conclusion / statement 属语义类事实，M3 起允许提交，但必须满足两条硬约束：
  1. claim.text 必须是产出原文片段（防止凭空造出产出里不存在的事实）；
  2. 判定由 Agent 在 semantic_findings 中给出，脚本只做规则表绑定与证据存在性校验。

覆盖自检（R-AGG-08 的前置条件）：每个 art 片段要么被至少一个 claim 引用，
要么被 Agent 显式列入 reviewed_artifact_ids（确认无关键事实），否则判未覆盖。
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

import normalize

SUPPORTED_KINDS = ("number", "date", "citation")
ALL_KINDS = ("number", "date", "entity", "citation", "conclusion", "statement")
CLAIM_ID_RE = re.compile(r"^clm-\d{3,}$")
# 不可读内容的产出片段（文件本身、图片）不抽数值，避免把文件大小当成关键事实
NON_TEXT_CONTENT_TYPES = {"binary_ref", "image_ref"}


def format_decimal(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def extract_candidates(case) -> list[dict]:
    """从产出片段中召回关键事实候选，按片段顺序编号。"""
    candidates: list[dict] = []
    seq = 0
    for artifact in case.items.get("artifacts", []):
        if not isinstance(artifact, dict) or not artifact.get("id"):
            continue
        art_id = artifact["id"]
        content = artifact.get("content") or ""
        if artifact.get("content_type") in NON_TEXT_CONTENT_TYPES:
            continue

        seen: set[tuple[str, str]] = set()
        for num in normalize.parse_numbers(content):
            key = ("number", f"{format_decimal(num.value)}|{num.dimension}")
            if key in seen:
                continue
            seen.add(key)
            seq += 1
            candidates.append({
                "candidate_id": f"cand-{seq:03d}",
                "artifact_id": art_id,
                "kind": "number",
                "text": num.raw,
                "normalized_value": format_decimal(num.value),
                "unit": num.unit,
                "dimension": num.dimension,
                "note": num.note,
            })
        for iso in normalize.extract_dates(content):
            key = ("date", iso)
            if key in seen:
                continue
            seen.add(key)
            seq += 1
            candidates.append({
                "candidate_id": f"cand-{seq:03d}",
                "artifact_id": art_id,
                "kind": "date",
                "text": iso,
                "normalized_value": iso,
                "unit": None,
                "dimension": "date",
                "note": None,
            })
        for citation in normalize.extract_citations(content):
            key = ("citation", citation)
            if key in seen:
                continue
            seen.add(key)
            seq += 1
            candidates.append({
                "candidate_id": f"cand-{seq:03d}",
                "artifact_id": art_id,
                "kind": "citation",
                "text": citation,
                "normalized_value": citation,
                "unit": None,
                "dimension": "citation",
                "note": None,
            })
    return candidates


def coverage(claims: list[dict], artifact_ids: list[str],
             reviewed_artifact_ids: list[str]) -> dict:
    """R-AGG-08 前置自检：所有 art 片段是否都已被扫描并纳入事实抽取。"""
    referenced = {claim.get("artifact_id") for claim in claims}
    covered = referenced | set(reviewed_artifact_ids or [])
    missing = [art_id for art_id in artifact_ids if art_id not in covered]
    return {
        "claims_covered_artifacts": not missing,
        "missing_artifact_ids": missing,
    }


def _claim_in_artifact(claim: dict, artifact: dict) -> str | None:
    """claim 必须真的出现在它声称的产出片段里，防止 claims 清单凭空造事实。"""
    content = artifact.get("content") or ""
    kind = claim.get("kind")
    value = str(claim.get("normalized_value", "")).strip()
    art_id = artifact.get("id")

    if kind == "number":
        try:
            target = Decimal(value)
        except InvalidOperation:
            return "normalized_value 不是数值"
        tolerance = normalize.tolerance_of(value)
        for num in normalize.parse_numbers(content):
            if abs(num.value - target) <= tolerance:
                return None
        return f"产出片段 {art_id} 中找不到归一值 {value} 对应的数值"

    if kind == "date":
        if value in normalize.extract_dates(content):
            return None
        return f"产出片段 {art_id} 中找不到日期 {value}"

    if kind == "citation":
        if normalize.normalize_citation(value) in normalize.extract_citations(content):
            return None
        return f"产出片段 {art_id} 中找不到引用 {value}"

    # 语义类事实（entity / conclusion / statement）：text 必须是产出原文片段，
    # 防止 claims 清单凭空造出产出里并不存在的事实。
    text = re.sub(r"\s+", "", claim.get("text", ""))
    content_norm = re.sub(r"\s+", "", content)
    if text and text in content_norm:
        return None
    return (f"产出片段 {art_id} 中找不到语义事实原文「{claim.get('text')}」"
            f"（语义类 claim 的 text 必须是产出原文片段）")

    return None


def validate_claims(claims: list[dict], case) -> list[str]:
    """检查 Agent 提交的 claims 清单结构。返回错误列表，非空即拒跑。"""
    errors: list[str] = []
    seen_ids: set[str] = set()
    for index, claim in enumerate(claims):
        where = f"claims[{index}]"
        if not isinstance(claim, dict):
            errors.append(f"{where}: 不是对象")
            continue
        claim_id = claim.get("claim_id")
        if not isinstance(claim_id, str) or not CLAIM_ID_RE.match(claim_id):
            errors.append(f"{where}: claim_id '{claim_id}' 不符合 clm-三位起编")
            continue
        if claim_id in seen_ids:
            errors.append(f"{where}: claim_id '{claim_id}' 重复")
        seen_ids.add(claim_id)

        artifact_id = claim.get("artifact_id")
        file_key, entry = case.entry(artifact_id)
        if file_key != "artifacts":
            errors.append(f"{where} ({claim_id}): artifact_id '{artifact_id}' 不存在于 artifacts")
        else:
            problem = _claim_in_artifact(claim, entry)
            if problem:
                errors.append(f"{where} ({claim_id}): {problem}")

        kind = claim.get("kind")
        if kind not in ALL_KINDS:
            errors.append(f"{where} ({claim_id}): kind '{kind}' 不在枚举 {list(ALL_KINDS)} 内")

        if not claim.get("text"):
            errors.append(f"{where} ({claim_id}): text 不能为空")

        if kind in SUPPORTED_KINDS and not claim.get("normalized_value"):
            errors.append(f"{where} ({claim_id}): {kind} 类 claim 必须给 normalized_value")

        derived = claim.get("derived")
        if not isinstance(derived, bool):
            errors.append(f"{where} ({claim_id}): derived 必须是布尔值")
        elif derived and not claim.get("derivation_chain"):
            errors.append(f"{where} ({claim_id}): derived=true 必须给 derivation_chain")
        elif not derived and claim.get("derivation_chain"):
            errors.append(f"{where} ({claim_id}): derived=false 不得带 derivation_chain")
    return errors
