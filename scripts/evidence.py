#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evidence.py — 由 case 目录构建 evidence_id → 条目原文索引（W4）

UI 的证据抽屉要"点 evidence_id 看 case 条目原文"。两种形态共用本模块：

- 自包含 report.html：渲染时从 case 目录读五个输入文件，按 id 建索引后内嵌；
- cli ui：`/api/entry` 实时调用本模块读同一个 case 目录。

原文承载字段按前缀固定：req→text、tr→summary、tc→output、df→content、art→content；
其余字段进 fields，完整条目进 raw。文件缺失或条目不存在时跳过，不抛错。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

FILE_BY_PREFIX = {
    "req": "requirements.json",
    "tr": "trace.json",
    "tc": "tool_calls.json",
    "df": "data_flow.json",
    "art": "artifacts.json",
}
TEXT_FIELD = {"req": "text", "tr": "summary", "tc": "output", "df": "content", "art": "content"}
ID_RE = re.compile(r"^(req|tr|tc|df|art)-\d{3,}$")


def is_input_id(value) -> bool:
    """是否为输入条目 id（req-/tr-/tc-/df-/art- 加三位起编数字）。"""
    return bool(value) and bool(ID_RE.match(str(value)))


def load_items(case_dir: Path, filename: str) -> dict:
    """读一个输入文件的 items，返回 id → 条目；文件缺失或结构不符时返回空字典。"""
    path = case_dir / filename
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items") if isinstance(data, dict) else data
    return {
        item["id"]: item
        for item in items or []
        if isinstance(item, dict) and item.get("id")
    }


def build_evidence_index(case_dir: Path, ids) -> dict:
    """按 id 建索引。返回 {evidence_id: {file, id, kind, fields, text, raw}}。"""
    wanted = sorted({i for i in ids if is_input_id(i)})
    if not wanted:
        return {}
    files = {prefix: load_items(case_dir, name) for prefix, name in FILE_BY_PREFIX.items()}
    index: dict = {}
    for eid in wanted:
        prefix = eid.split("-", 1)[0]
        item = files.get(prefix, {}).get(eid)
        if item is None:
            continue
        text_field = TEXT_FIELD[prefix]
        index[eid] = {
            "file": FILE_BY_PREFIX[prefix],
            "id": eid,
            "kind": prefix,
            "fields": [[key, value] for key, value in item.items() if key not in ("id", text_field)],
            "text": item.get(text_field, ""),
            "raw": item,
        }
    return index


def collect_evidence_ids(judgement: dict) -> set:
    """汇总一份 judgement 里需要能溯源的全部输入条目 id。"""
    ids: set = set()
    for finding in judgement.get("findings") or []:
        ids.update(finding.get("evidence_ids") or [])
    for result in judgement.get("requirement_results") or []:
        ids.add(result.get("requirement_id"))
        ids.update((result.get("requirement_ref") or {}).get("source_evidence_ids") or [])
    for result in judgement.get("fact_results") or []:
        ids.add(result.get("artifact_id"))
    for claim in judgement.get("claims") or []:
        ids.add(claim.get("artifact_id"))
    for item in judgement.get("unverified") or []:
        ids.add(item.get("subject_id"))
    return {i for i in ids if is_input_id(i)}
