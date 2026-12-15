#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ids.py — 输入条目 id 规范、唯一性与引用完整性（M2）

id 规范：req-/tr-/tc-/df-/art- 加三位起编数字，case 内唯一且稳定。
本模块只做结构层检查，发现问题一律返回 (code, target, message)，
由 loader 记入 input_errors，不做静默修复。
"""

from __future__ import annotations

import re

ID_RE = re.compile(r"^(req|tr|tc|df|art|clm|imp|f)-(\d{3,})$")
INPUT_ID_RE = re.compile(r"^(req|tr|tc|df|art)-(\d{3,})$")

PREFIX_BY_FILE = {
    "requirements": "req",
    "trace": "tr",
    "tool_calls": "tc",
    "data_flow": "df",
    "artifacts": "art",
}

ENDPOINT_PREFIX = {
    "tool_call": "tc",
    "trace": "tr",
    "data_flow": "df",
    "artifact": "art",
    "user_provided": None,  # 任意输入 id
}

# 各文件中需要做引用完整性检查的字段：字段名 -> 允许的 id 前缀集合
REFERENCE_FIELDS = {
    "requirements": [("source_evidence_ids", {"req"})],
    "trace": [
        ("tool_call_ids", {"tc"}),
        ("input_refs", {"req", "tr", "tc", "df", "art"}),
        ("output_refs", {"tr", "tc", "df", "art"}),
    ],
    "tool_calls": [
        ("trace_id", {"tr"}),
        ("consumed_data_flow_ids", {"df"}),
        ("produced_data_flow_ids", {"df"}),
    ],
    "data_flow": [
        ("derived_from", {"req", "tr", "tc", "df", "art"}),
        ("origin_evidence_ids", {"req", "tr", "tc", "df", "art"}),
    ],
    "artifacts": [("produced_by", {"req", "tr", "tc", "df"})],
}


def is_valid_input_id(value) -> bool:
    return isinstance(value, str) and bool(INPUT_ID_RE.match(value))


def prefix_of(value) -> str | None:
    match = ID_RE.match(value) if isinstance(value, str) else None
    return match.group(1) if match else None


def check_items(file_key: str, items: list) -> list[tuple[str, str, str]]:
    """检查 id 格式、前缀与唯一性。返回 (code, target, message)。"""
    problems: list[tuple[str, str, str]] = []
    expected = PREFIX_BY_FILE[file_key]
    seen: dict[str, int] = {}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(("schema_invalid", f"{file_key}[{index}]", "条目不是对象"))
            continue
        item_id = item.get("id")
        if not is_valid_input_id(item_id):
            problems.append((
                "id_invalid", f"{file_key}[{index}]",
                f"id '{item_id}' 不符合 req-/tr-/tc-/df-/art- 加三位起编数字的规范",
            ))
            continue
        if prefix_of(item_id) != expected:
            problems.append((
                "id_invalid", item_id,
                f"{file_key} 中的条目 id 前缀应为 {expected}-，实际为 {item_id}",
            ))
        if item_id in seen:
            problems.append((
                "id_duplicate", item_id,
                f"id 在 case 内重复：{file_key}[{seen[item_id]}] 与 {file_key}[{index}]",
            ))
        else:
            seen[item_id] = index
    return problems


def check_references(file_key: str, items: list, known_ids: dict) -> list[tuple[str, str, str]]:
    """检查引用字段是否指向存在的条目，且前缀落在允许集合内。"""
    problems: list[tuple[str, str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id", "<无 id>")
        for field, allowed in REFERENCE_FIELDS.get(file_key, []):
            value = item.get(field)
            if value is None:
                continue
            refs = value if isinstance(value, list) else [value]
            for ref in refs:
                if not is_valid_input_id(ref):
                    problems.append((
                        "id_invalid", item_id,
                        f"{field} 中的 '{ref}' 不是合法输入 id",
                    ))
                    continue
                if prefix_of(ref) not in allowed:
                    problems.append((
                        "schema_invalid", item_id,
                        f"{field} 中的 '{ref}' 前缀不在允许集合 {sorted(allowed)} 内",
                    ))
                    continue
                if ref not in known_ids:
                    problems.append((
                        "dangling_reference", item_id,
                        f"{field} 引用的 '{ref}' 在 case 中不存在",
                    ))

        if file_key == "data_flow":
            for side in ("from", "to"):
                endpoint = item.get(side)
                if not isinstance(endpoint, dict):
                    continue
                kind = endpoint.get("kind")
                ref = endpoint.get("ref")
                if kind not in ENDPOINT_PREFIX:
                    problems.append(("schema_invalid", item_id, f"{side}.kind '{kind}' 不在枚举内"))
                    continue
                expected = ENDPOINT_PREFIX[kind]
                if expected and prefix_of(ref) != expected:
                    problems.append((
                        "schema_invalid", item_id,
                        f"{side}.kind={kind} 时 ref 前缀应为 {expected}-，实际为 '{ref}'",
                    ))
                if not is_valid_input_id(ref):
                    problems.append(("id_invalid", item_id, f"{side}.ref '{ref}' 不是合法输入 id"))
                elif ref not in known_ids:
                    problems.append((
                        "dangling_reference", item_id, f"{side}.ref '{ref}' 在 case 中不存在",
                    ))
                if kind == "user_provided" and side == "to":
                    problems.append(("schema_invalid", item_id, "user_provided 只允许出现在 from 端"))

        if file_key == "requirements":
            refs = item.get("source_evidence_ids") or []
            for ref in refs:
                target = known_ids.get(ref)
                if target and target[0] == "requirements":
                    if target[1].get("kind") != "source_sentence":
                        problems.append((
                            "schema_invalid", item_id,
                            f"source_evidence_ids 指向的 '{ref}' 不是 kind=source_sentence 条目",
                        ))
    return problems
