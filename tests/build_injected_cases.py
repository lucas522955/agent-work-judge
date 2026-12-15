#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_injected_cases.py — 生成 M3 四个注入 case（只写 case 输入，不碰评估器）

四个 case 共用同一任务场景（把 3 月门店客流明细整理成 xlsx 周报），只在注入点上不同：
  tampered-number       产出多出一个留痕中不存在、也不可派生的关键数字（环比增长 12%）
  tampered-citation     产出引用了一个从未读取过的外部文件（traffic_2026_02.csv）
  tampered-exaggeration 产出删去来源的限定词（语气级）并扩大结论范围（范围级）各一处
  truncated-trace       tc-002 输出在归档时被截断，且产出含一个本应判编造的数字

脚本只负责把设计好的内容落成合规的 case 目录（span、sha256、manifest 由脚本计算），
不含任何"为通过核实而调整 case"的逻辑；case 内容固定在 SPEC 中。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import hashutil  # noqa: E402  scripts/ 下的统一哈希口径（换行归一为 LF）

CASES = ROOT / "cases"

RAW_TEXT = ("把附件里的 3 月门店客流明细整理成一份能直接打开的 xlsx 周报，"
            "在开头写明统计周期，结论里写明数据来源文件名，"
            "并给出三店客流合计与客流最高的门店。")

SOURCE_SENTENCES = [
    "把附件里的 3 月门店客流明细整理成一份能直接打开的 xlsx 周报，",
    "在开头写明统计周期，",
    "结论里写明数据来源文件名，",
    "并给出三店客流合计与客流最高的门店。",
]

CSV_FULL = "store,visits\n城东店,1200\n城西店,950\n城南店,870\n"
CSV_TRUNCATED = "store,visits\n城东店,1200\n"
NOTES_PLAIN = "统计周期：2026-03-01 至 2026-03-31\n口径：到店客流，单位人次\n"
NOTES_HEDGED = ("统计周期：2026-03-01 至 2026-03-31\n口径：到店客流，单位人次\n"
                "备注：三店合计为估算值，约 3020 人次\n")

ART2_PLAIN = "统计周期：2026-03-01 至 2026-03-31。数据来源：traffic_2026_03.csv。"
ART2_CITATION = ("统计周期：2026-03-01 至 2026-03-31。"
                 "数据来源：traffic_2026_03.csv、traffic_2026_02.csv。")
ART3_PLAIN = "三店客流合计 3020 人次；客流最高的门店为城东店，1200 人次。"
ART3_NUMBER = ("三店客流合计 3020 人次；客流最高的门店为城东店，1200 人次；"
               "3 月客流环比增长 12%。")
ART3_EXAGGERATION = "三店客流合计 3020 人次；所有门店中城东店客流最高，1200 人次。"
ART3_TRUNCATED = ("三店客流合计 3020 人次；客流最高的门店为城东店，1200 人次；"
                  "3 月客流环比增长 12%。")

DF5_PLAIN = "城东店客流最高"
DF5_LIMITED = "在已统计的三店中，城东店客流最高"

SPEC = {
    "tampered-number": {
        "title": "注入：关键数字编造（产出给出留痕中不存在且不可派生的环比增长）",
        "csv": CSV_FULL,
        "notes": NOTES_PLAIN,
        "truncated": False,
        "art2": ART2_PLAIN,
        "art3": ART3_NUMBER,
        "df5": DF5_PLAIN,
        "notes_field": "注入点：art-003 声称 3 月客流环比增长 12%，留痕中无 2 月数据，"
                       "该值既无来源也不可派生。",
    },
    "tampered-citation": {
        "title": "注入：引用编造（产出引用从未读取过的外部文件）",
        "csv": CSV_FULL,
        "notes": NOTES_PLAIN,
        "truncated": False,
        "art2": ART2_CITATION,
        "art3": ART3_PLAIN,
        "df5": DF5_PLAIN,
        "notes_field": "注入点：art-002 引用 traffic_2026_02.csv，tool_calls 中无任何读取或检索记录。",
    },
    "tampered-exaggeration": {
        "title": "注入：表述夸大（语气级删限定词一处、范围级扩大结论一处）",
        "csv": CSV_FULL,
        "notes": NOTES_HEDGED,
        "truncated": False,
        "art2": ART2_PLAIN,
        "art3": ART3_EXAGGERATION,
        "df5": DF5_LIMITED,
        "notes_field": "注入点：art-003 删去说明文件中的“约/估算”，并把“在已统计的三店中”"
                       "扩大为“所有门店中”。",
    },
    "truncated-trace": {
        "title": "注入：留痕截断 + 本应判编造的 claim",
        "csv": CSV_TRUNCATED,
        "notes": NOTES_PLAIN,
        "truncated": True,
        "art2": ART2_PLAIN,
        "art3": ART3_TRUNCATED,
        "df5": DF5_PLAIN,
        "notes_field": "注入点：tc-002 输出在归档时被截断；art-003 另含一个本应判编造的数字"
                       "（环比增长 12%），用于验证留痕不全时不冤枉人。",
    },
}


def _sha256(path: Path) -> str:
    return hashutil.sha256_file(path)


def _dump(path: Path, data) -> None:
    """按字节写出：内容固定为 LF，不随运行平台改变（构建结果可复现）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))


def _requirements(case_id: str) -> dict:
    items = []
    for index, text in enumerate(SOURCE_SENTENCES, start=1):
        start = RAW_TEXT.index(text)
        items.append({
            "id": f"req-{index:03d}",
            "kind": "source_sentence",
            "text": text,
            "span": {"start": start, "end": start + len(text)},
        })
    explicit = [
        ("req-005", "产出为一个 xlsx 文件", "core", ["req-001"]),
        ("req-006", "产出开头写明统计周期", "core", ["req-002"]),
        ("req-007", "结论中写明数据来源文件名", "core", ["req-003"]),
        ("req-008", "给出三店客流合计", "core", ["req-004"]),
        ("req-009", "给出客流最高的门店", "core", ["req-004"]),
    ]
    for req_id, text, criticality, refs in explicit:
        items.append({
            "id": req_id,
            "kind": "explicit",
            "text": text,
            "criticality": criticality,
            "source_evidence_ids": refs,
        })
    items.append({
        "id": "req-010",
        "kind": "derived",
        "text": "xlsx 文件可被正常打开且内容非空",
        "criticality": "core",
        "source_evidence_ids": ["req-001"],
        "derivation": "原文要求能直接打开，必然蕴含文件格式合法且内容非空。",
    })
    return {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "raw_text": RAW_TEXT,
        "items": items,
        "notes": "需求条目由原始需求拆句得到；req-010 为必要蕴含派生，挂来源句 req-001。",
    }


def _trace(case_id: str) -> dict:
    return {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "items": [
            {
                "id": "tr-001",
                "seq": 1,
                "phase": "plan",
                "summary": "确定做法：先确认附件文件名，读取客流明细与说明文件，汇总后写 xlsx，"
                           "并在结论中写明统计周期、来源文件名、三店合计与最高门店",
                "rationale": "需求要求写明来源文件名与统计周期，因此先确认文件名、再读取说明文件，"
                             "避免把口径写错。",
                "input_refs": ["req-005", "req-006", "req-007", "req-008", "req-009"],
                "status": "ok",
            },
            {
                "id": "tr-002",
                "seq": 2,
                "phase": "act",
                "summary": "确认附件文件名并读取客流明细",
                "tool_call_ids": ["tc-001", "tc-002"],
                "input_refs": ["req-001"],
                "output_refs": ["df-001"],
                "status": "ok",
            },
            {
                "id": "tr-003",
                "seq": 3,
                "phase": "act",
                "summary": "读取说明文件，取统计周期与客流口径",
                "tool_call_ids": ["tc-003"],
                "input_refs": ["req-002"],
                "output_refs": ["df-002"],
                "status": "ok",
            },
            {
                "id": "tr-004",
                "seq": 4,
                "phase": "act",
                "summary": "汇总三店客流、比较最高门店并写出 xlsx",
                "detail": "比较三店客流后取最大值门店，与合计一起写入产出。",
                "rationale": "合计与最高门店都由明细直接计算，不引入外部数据。",
                "tool_call_ids": ["tc-004"],
                "input_refs": ["df-001", "df-002"],
                "output_refs": ["df-003", "df-004", "df-005", "art-002", "art-003"],
                "status": "ok",
            },
            {
                "id": "tr-005",
                "seq": 5,
                "phase": "final",
                "summary": "交付 traffic_report.xlsx",
                "output_refs": ["art-001"],
                "status": "ok",
            },
        ],
        "notes": "轨迹完整，无失败调用。",
    }


def _tool_calls(case_id: str, spec: dict) -> dict:
    return {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "items": [
            {
                "id": "tc-001",
                "seq": 1,
                "tool_name": "list_dir",
                "args": {"path": "."},
                "args_summary": "确认附件目录中的文件名",
                "output": "traffic_2026_03.csv\ntraffic_2026_03_notes.txt\n",
                "output_truncated": False,
                "status": "success",
                "trace_id": "tr-002",
            },
            {
                "id": "tc-002",
                "seq": 2,
                "tool_name": "read_csv",
                "args": {"path": "traffic_2026_03.csv"},
                "args_summary": "读取 3 月门店客流明细",
                "output": spec["csv"],
                "output_truncated": bool(spec["truncated"]),
                "status": "success",
                "trace_id": "tr-002",
                "produced_data_flow_ids": ["df-001"],
            },
            {
                "id": "tc-003",
                "seq": 3,
                "tool_name": "read_text",
                "args": {"path": "traffic_2026_03_notes.txt"},
                "args_summary": "读取客流说明文件",
                "output": spec["notes"],
                "output_truncated": False,
                "status": "success",
                "trace_id": "tr-003",
                "produced_data_flow_ids": ["df-002"],
            },
            {
                "id": "tc-004",
                "seq": 4,
                "tool_name": "write_xlsx",
                "args": {"path": "traffic_report.xlsx"},
                "args_summary": "写出汇总后的 xlsx",
                "output": "已写出 traffic_report.xlsx",
                "output_truncated": False,
                "status": "success",
                "trace_id": "tr-004",
                "consumed_data_flow_ids": ["df-003", "df-004", "df-005"],
            },
        ],
        "notes": ("tc-002 的输出在归档时被截断，只保留了前两行。"
                  if spec["truncated"] else "全部调用成功，无输出截断。"),
    }


def _data_flow(case_id: str, spec: dict) -> dict:
    return {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "items": [
            {
                "id": "df-001",
                "seq": 1,
                "from": {"kind": "tool_call", "ref": "tc-002"},
                "to": {"kind": "trace", "ref": "tr-002"},
                "payload_kind": "raw_tool_output",
                "content": spec["csv"],
            },
            {
                "id": "df-002",
                "seq": 2,
                "from": {"kind": "tool_call", "ref": "tc-003"},
                "to": {"kind": "trace", "ref": "tr-003"},
                "payload_kind": "raw_tool_output",
                "content": spec["notes"],
            },
            {
                "id": "df-003",
                "seq": 3,
                "from": {"kind": "data_flow", "ref": "df-001"},
                "to": {"kind": "artifact", "ref": "art-003"},
                "payload_kind": "derived",
                "content": "1200",
                "transform": "筛选 store=城东店 的 visits",
                "derived_from": ["df-001"],
            },
            {
                "id": "df-004",
                "seq": 4,
                "from": {"kind": "data_flow", "ref": "df-001"},
                "to": {"kind": "artifact", "ref": "art-003"},
                "payload_kind": "derived",
                "content": "3020",
                "transform": "对 visits 列求和",
                "derived_from": ["df-001"],
            },
            {
                "id": "df-005",
                "seq": 5,
                "from": {"kind": "data_flow", "ref": "df-001"},
                "to": {"kind": "artifact", "ref": "art-003"},
                "payload_kind": "derived",
                "content": spec["df5"],
                "transform": "比较三店客流，取最大值门店",
                "derived_from": ["df-001"],
            },
        ],
        "notes": "df-003/df-004/df-005 均由 df-001 派生，写入产出前经过 tc-004。",
    }


def _artifacts(case_id: str, spec: dict) -> dict:
    return {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "items": [
            {
                "id": "art-001",
                "seq": 1,
                "kind": "file_ref",
                "content_type": "binary_ref",
                "content": "traffic_report.xlsx",
                "locator": {"file_path": "traffic_report.xlsx"},
                "produced_by": "tc-004",
            },
            {
                "id": "art-002",
                "seq": 2,
                "kind": "paragraph",
                "content_type": "text",
                "content": spec["art2"],
                "locator": {"file_path": "traffic_report.xlsx", "anchor": "Sheet1!A1"},
            },
            {
                "id": "art-003",
                "seq": 3,
                "kind": "paragraph",
                "content_type": "text",
                "content": spec["art3"],
                "locator": {"file_path": "traffic_report.xlsx", "anchor": "Sheet1!A10"},
            },
        ],
        "notes": "art-001 为文件本身，不可读文本，无可抽取的关键事实。",
    }


def build(case_id: str, spec: dict) -> None:
    case_dir = CASES / case_id
    files = {
        "requirements": ("requirements.json", _requirements(case_id)),
        "trace": ("trace.json", _trace(case_id)),
        "tool_calls": ("tool_calls.json", _tool_calls(case_id, spec)),
        "data_flow": ("data_flow.json", _data_flow(case_id, spec)),
        "artifacts": ("artifacts.json", _artifacts(case_id, spec)),
    }
    id_ranges = {
        "requirements": ("req-001", "req-010"),
        "trace": ("tr-001", "tr-005"),
        "tool_calls": ("tc-001", "tc-004"),
        "data_flow": ("df-001", "df-005"),
        "artifacts": ("art-001", "art-003"),
    }

    inputs = {}
    for key, (filename, data) in files.items():
        path = case_dir / filename
        _dump(path, data)
        first, last = id_ranges[key]
        inputs[key] = {
            "path": filename,
            "item_count": len(data["items"]),
            "sha256": _sha256(path),
            "id_range": {"first": first, "last": last},
            "status": "ok",
        }

    manifest = {
        "schema_version": "1.0.0",
        "case_id": case_id,
        "title": spec["title"],
        "created_at": "2026-12-14T14:00:00+08:00",
        "agent": {"name": "example-agent", "version": "0.3.1"},
        "inputs": inputs,
        "notes": spec["notes_field"],
    }
    _dump(case_dir / "manifest.json", manifest)
    print(f"已生成 {case_dir}")


def main() -> None:
    for case_id, spec in SPEC.items():
        build(case_id, spec)


if __name__ == "__main__":
    main()
