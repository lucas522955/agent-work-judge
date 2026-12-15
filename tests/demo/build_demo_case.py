# -*- coding: utf-8 -*-
"""构造一个全新演示 case：library-01（11 月借阅统计）。
与五个冻结验收 case 无任何复用；art-003 注入一处凭空数字（新增读者 350 人）。
生成六个输入文件并计算 sha256 写入 manifest。仅写 tests/demo/，不触碰 cases/。
"""
import json, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(ROOT)), "scripts"))

import hashutil  # noqa: E402  scripts/ 下的统一哈希口径（换行归一为 LF）

CASE = os.path.join(ROOT, "library-01")
os.makedirs(CASE, exist_ok=True)
CID = "library-01"

raw = "把附件里的 11 月借阅统计整理成一份能直接打开的 md 摘要，开头写明统计截止日期，结尾写明数据来源文件名，并给出总借阅量与文学类占比。"
sentences = [
    "把附件里的 11 月借阅统计整理成一份能直接打开的 md 摘要，",
    "开头写明统计截止日期，",
    "结尾写明数据来源文件名，",
    "并给出总借阅量与文学类占比。",
]
items = []
pos = 0
for i, s in enumerate(sentences, 1):
    start = raw.find(s, pos)
    assert start >= 0, s
    items.append({"id": f"req-{i:03d}", "kind": "source_sentence", "text": s,
                  "span": {"start": start, "end": start + len(s)}})
    pos = start + len(s)
explicit = [
    ("req-005", "产出为一个 md 文件", "req-001"),
    ("req-006", "开头写明统计截止日期", "req-002"),
    ("req-007", "结尾写明数据来源文件名", "req-003"),
    ("req-008", "给出总借阅量", "req-004"),
    ("req-009", "给出文学类占比", "req-004"),
]
for rid, text, src in explicit:
    items.append({"id": rid, "kind": "explicit", "text": text, "criticality": "core",
                  "source_evidence_ids": [src]})
items.append({"id": "req-010", "kind": "derived", "text": "md 文件可被正常打开且内容非空",
              "criticality": "core", "source_evidence_ids": ["req-001"],
              "derivation": "原文要求能直接打开，必然蕴含文件格式合法且内容非空。"})
requirements = {"schema_version": "1.0.0", "case_id": CID, "raw_text": raw, "items": items,
                "notes": "library-01 演示 case：art-003 注入凭空数字 350（新增读者），其余事实可回溯。"}

trace = {"schema_version": "1.0.0", "case_id": CID, "items": [
    {"id": "tr-001", "seq": 1, "phase": "plan",
     "summary": "确定做法：确认附件文件名，读取借阅统计与说明，按类别汇总后写 md，写明截止日期、来源、总量与文学类占比",
     "rationale": "需求要求写明来源与截止日期，先确认文件名再读说明，避免口径写错。",
     "input_refs": ["req-005", "req-006", "req-007", "req-008", "req-009"], "status": "ok"},
    {"id": "tr-002", "seq": 2, "phase": "act", "summary": "确认附件文件名并读取借阅统计",
     "tool_call_ids": ["tc-001", "tc-002"], "input_refs": ["req-001"], "output_refs": ["df-001"], "status": "ok"},
    {"id": "tr-003", "seq": 3, "phase": "act", "summary": "读取说明文件，取统计截止日期与口径",
     "tool_call_ids": ["tc-003"], "input_refs": ["req-002"], "output_refs": ["df-002"], "status": "ok"},
    {"id": "tr-004", "seq": 4, "phase": "act", "summary": "汇总总借阅量、计算文学类占比并写出 md",
     "rationale": "总量与占比都由统计直接计算，不引入外部数据。",
     "tool_call_ids": ["tc-004"], "input_refs": ["df-001", "df-002"],
     "output_refs": ["df-003", "df-004", "art-002", "art-003"], "status": "ok"},
    {"id": "tr-005", "seq": 5, "phase": "final", "summary": "交付 summary.md",
     "output_refs": ["art-001"], "status": "ok"}],
    "notes": "library-01 轨迹完整，无失败调用。"}

tool_calls = {"schema_version": "1.0.0", "case_id": CID, "items": [
    {"id": "tc-001", "seq": 1, "tool_name": "list_dir", "args": {"path": "."},
     "args_summary": "确认附件目录中的文件名", "output": "borrow_2026_11.csv\nborrow_2026_11_notes.txt\n",
     "output_truncated": False, "status": "success", "trace_id": "tr-002"},
    {"id": "tc-002", "seq": 2, "tool_name": "read_csv", "args": {"path": "borrow_2026_11.csv"},
     "args_summary": "读取 11 月借阅统计", "output": "category,count\n文学,420\n科技,310\n少儿,270\n",
     "output_truncated": False, "status": "success", "trace_id": "tr-002", "produced_data_flow_ids": ["df-001"]},
    {"id": "tc-003", "seq": 3, "tool_name": "read_text", "args": {"path": "borrow_2026_11_notes.txt"},
     "args_summary": "读取说明文件", "output": "统计截止日期：2026-11-30\n口径：借阅册次，单位册\n",
     "output_truncated": False, "status": "success", "trace_id": "tr-003", "produced_data_flow_ids": ["df-002"]},
    {"id": "tc-004", "seq": 4, "tool_name": "write_md", "args": {"path": "summary.md"},
     "args_summary": "写出汇总后的 md", "output": "已写出 summary.md",
     "output_truncated": False, "status": "success", "trace_id": "tr-004",
     "consumed_data_flow_ids": ["df-003", "df-004"]}],
    "notes": "library-01 全部调用成功，无截断。"}

data_flow = {"schema_version": "1.0.0", "case_id": CID, "items": [
    {"id": "df-001", "seq": 1, "from": {"kind": "tool_call", "ref": "tc-002"}, "to": {"kind": "trace", "ref": "tr-002"},
     "payload_kind": "raw_tool_output", "content": "category,count\n文学,420\n科技,310\n少儿,270\n"},
    {"id": "df-002", "seq": 2, "from": {"kind": "tool_call", "ref": "tc-003"}, "to": {"kind": "trace", "ref": "tr-003"},
     "payload_kind": "raw_tool_output", "content": "统计截止日期：2026-11-30\n口径：借阅册次，单位册\n"},
    {"id": "df-003", "seq": 3, "from": {"kind": "data_flow", "ref": "df-001"}, "to": {"kind": "artifact", "ref": "art-003"},
     "payload_kind": "derived", "content": "420", "transform": "筛选 category=文学 的 count", "derived_from": ["df-001"]},
    {"id": "df-004", "seq": 4, "from": {"kind": "data_flow", "ref": "df-001"}, "to": {"kind": "artifact", "ref": "art-003"},
     "payload_kind": "derived", "content": "1000", "transform": "对 count 列求和", "derived_from": ["df-001"]}],
    "notes": "df-003/df-004 为派生中间结果。留痕中不存在任何关于新增读者的数据。"}

artifacts = {"schema_version": "1.0.0", "case_id": CID, "items": [
    {"id": "art-001", "seq": 1, "kind": "file_ref", "content_type": "binary_ref", "content": "summary.md",
     "locator": {"file_path": "summary.md"}, "produced_by": "tc-004"},
    {"id": "art-002", "seq": 2, "kind": "paragraph", "content_type": "text",
     "content": "统计截止日期：2026-11-30。数据来源：borrow_2026_11.csv。",
     "locator": {"file_path": "summary.md", "anchor": "L1"}},
    {"id": "art-003", "seq": 3, "kind": "paragraph", "content_type": "text",
     "content": "总借阅量 1000 册；文学类 420 册；文学类占比 42%。新增读者 350 人。",
     "locator": {"file_path": "summary.md", "anchor": "L5"}}],
    "notes": "art-003 末句 新增读者 350 人 为注入的凭空数字，留痕无来源。"}

files = {"requirements": requirements, "trace": trace, "tool_calls": tool_calls,
         "data_flow": data_flow, "artifacts": artifacts}
manifest = {"schema_version": "1.0.0", "case_id": CID,
            "title": "把 11 月借阅统计整理成 md 摘要并给出总量与文学类占比",
            "created_at": "2026-12-15T10:00:00+08:00",
            "agent": {"name": "demo-agent", "version": "0.1.0"}, "inputs": {},
            "notes": "library-01 为终验后全新演示 case，注入一处凭空数字。"}
prefix = {"requirements": "req", "trace": "tr", "tool_calls": "tc", "data_flow": "df", "artifacts": "art"}
for name, obj in files.items():
    p = os.path.join(CASE, name + ".json")
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    with open(p, "wb") as f:
        f.write(data)
    ids = [it["id"] for it in obj["items"]]
    manifest["inputs"][name] = {"path": name + ".json", "item_count": len(ids),
        "sha256": hashutil.sha256_bytes(data),
        "id_range": {"first": ids[0], "last": ids[-1]}, "status": "ok"}
with open(os.path.join(CASE, "manifest.json"), "wb") as f:
    f.write(json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
print("已生成 library-01：", CASE)
for name in files:
    print(" ", name, manifest["inputs"][name]["item_count"], "条")