#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bridge.py — runtime-detect → agent-work-judge (AWJ) 桥接导出器。

打通「在线捕获 → 离线深度取证」全链路：
  将 runtime-detect 落盘的 session（calls.jsonl + events.jsonl + 可选 snapshots）
  自动转换为符合 AWJ schema v1.0.0 的标准 6 文件 case 目录：
    - manifest.json（自动计算 LF 归一 sha256 与 id_range）
    - requirements.json
    - trace.json
    - tool_calls.json
    - data_flow.json
    - artifacts.json

产出可直接交给 `python awj.py prepare --case <out_dir> --out <runs_dir>` 执行。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .hashing import sha256_bytes
from .recorder import extract_output_text, extract_tool_calls
from .store import RecordStore


def _write_lf_json(path: Path, data: dict) -> tuple[str, int]:
    """按恒定 LF 写出 JSON，返回 (sha256, byte_len)。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return sha256_bytes(raw), len(raw)


def _id_range(items: list[dict]) -> dict | None:
    if not items:
        return None
    return {"first": items[0]["id"], "last": items[-1]["id"]}


def _load_snapshot(store: RecordStore, session_id: str, request_id: str | None) -> dict | None:
    if not request_id:
        return None
    snap_path = store.session_dir(session_id) / "snapshots" / f"{request_id}.json"
    if not snap_path.is_file():
        return None
    try:
        data = json.loads(snap_path.read_bytes().decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def export_session_to_awj_case(
    store: RecordStore,
    session_id: str,
    out_dir: str | Path,
    *,
    case_id: str | None = None,
    title: str | None = None,
    requirement_text: str | None = None,
    artifact_texts: list[str] | None = None,
    agent_name: str | None = None,
    agent_version: str = "1.0.0",
) -> Path:
    """将 runtime-detect 会话导出为 AWJ 6 文件 case 目录，返回 out_dir Path。"""
    calls = store.read_calls(session_id)
    events = store.read_events(session_id)
    cid = str(case_id or f"rt-{session_id}")
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)

    # 1. 从 snapshots 提取首个用户提示词与最终助手产出（若未显式传入）
    first_prompt = requirement_text
    extracted_artifacts: list[str] = list(artifact_texts or [])
    snap_by_rid: dict[str, dict] = {}
    for call in calls:
        rid = call.get("request_id")
        snap = _load_snapshot(store, session_id, rid)
        if snap and not snap.get("truncated"):
            snap_by_rid[rid] = snap
            if first_prompt is None:
                req = snap.get("request") or {}
                msgs = req.get("messages") or []
                for m in msgs:
                    if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
                        first_prompt = m["content"]
                        break
                if first_prompt is None and isinstance(req.get("prompt"), str):
                    first_prompt = req["prompt"]

    if not extracted_artifacts:
        for call in reversed(calls):
            snap = snap_by_rid.get(call.get("request_id") or "")
            if snap:
                out_text = extract_output_text(snap.get("response") or {})
                if out_text.strip():
                    extracted_artifacts.append(out_text)
                    break
        if not extracted_artifacts:
            extracted_artifacts.append(f"session {session_id} completed with {len(calls)} LLM calls.")

    raw_req = (first_prompt or f"Execute agent session {session_id}").strip()

    # 2. requirements.json
    req_items = [
        {
            "id": "req-001",
            "kind": "source_sentence",
            "text": raw_req,
            "span": {"start": 0, "end": len(raw_req)},
        },
        {
            "id": "req-002",
            "kind": "explicit",
            "text": raw_req,
            "criticality": "core",
            "source_evidence_ids": ["req-001"],
        },
    ]
    requirements_doc = {
        "schema_version": "1.0.0",
        "case_id": cid,
        "raw_text": raw_req,
        "items": req_items,
        "notes": f"由 runtime-detect 会话 {session_id} 自动导出。",
    }

    # 3. trace.json / tool_calls.json / data_flow.json
    trace_items: list[dict] = []
    tc_items: list[dict] = []
    df_items: list[dict] = []

    tr_seq = 0
    tc_seq = 0
    df_seq = 0

    for call in calls:
        tr_seq += 1
        tr_id = f"tr-{tr_seq:03d}"
        rid = call.get("request_id")
        snap = snap_by_rid.get(rid or "")
        model = call.get("served_model") or call.get("requested_model") or "unknown"
        status_ok = not call.get("error_code") and (call.get("status") is None or int(call["status"]) < 400)
        tr_entry: dict = {
            "id": tr_id,
            "seq": tr_seq,
            "phase": "act",
            "summary": f"LLM 调用 {rid or tr_seq}（model={model}, tokens={call.get('total_tokens')}）",
            "input_refs": ["req-002"] if tr_seq == 1 else [],
            "status": "ok" if status_ok else "error",
        }
        if snap:
            resp = snap.get("response") or {}
            out_text = extract_output_text(resp)
            if out_text:
                df_seq += 1
                df_id = f"df-{df_seq:03d}"
                df_items.append({
                    "id": df_id,
                    "seq": df_seq,
                    "from": {"kind": "trace", "ref": tr_id},
                    "to": {"kind": "artifact", "ref": "art-001"},
                    "payload_kind": "raw_tool_output",
                    "content": out_text,
                })
                tr_entry["output_refs"] = [df_id]
            # 同时把快照里模型发出的 tool_calls 记录进 trace 详情
            tcs = extract_tool_calls(resp)
            if tcs:
                tr_entry["detail"] = json.dumps(tcs, ensure_ascii=False)
        trace_items.append(tr_entry)

    tool_events = [ev for ev in events if isinstance(ev, dict) and ev.get("type") == "tool"]
    for ev in tool_events:
        tr_seq += 1
        tc_seq += 1
        df_seq += 1
        tr_id = f"tr-{tr_seq:03d}"
        tc_id = f"tc-{tc_seq:03d}"
        df_id = f"df-{df_seq:03d}"
        tname = str(ev.get("tool") or "tool")
        out_summary = json.dumps(
            {
                "tool": tname,
                "args_hash": ev.get("args_hash"),
                "result_hash": ev.get("result_hash"),
                "security_signals": ev.get("security_signals"),
            },
            ensure_ascii=False,
        )
        trace_items.append({
            "id": tr_id,
            "seq": tr_seq,
            "phase": "act",
            "summary": f"工具调用 {tname}",
            "tool_call_ids": [tc_id],
            "output_refs": [df_id],
            "status": "ok",
        })
        tc_items.append({
            "id": tc_id,
            "seq": tc_seq,
            "tool_name": tname,
            "args": {"args_hash": ev.get("args_hash")},
            "args_summary": f"runtime-detect tool event ({tname})",
            "output": out_summary,
            "output_truncated": False,
            "status": "success",
            "trace_id": tr_id,
            "produced_data_flow_ids": [df_id],
        })
        df_items.append({
            "id": df_id,
            "seq": df_seq,
            "from": {"kind": "tool_call", "ref": tc_id},
            "to": {"kind": "trace", "ref": tr_id},
            "payload_kind": "raw_tool_output",
            "content": out_summary,
        })

    # 若无任何 tool_events，仍保证 tool_calls/data_flow 结构合法（空 items 允许）
    if not trace_items:
        trace_items.append({
            "id": "tr-001",
            "seq": 1,
            "phase": "final",
            "summary": f"会话 {session_id} 结束（无调用记录）",
            "status": "ok",
        })

    # 4. artifacts.json
    art_items = [
        {
            "id": f"art-{idx:03d}",
            "seq": idx,
            "kind": "paragraph",
            "content_type": "text",
            "content": text,
            "locator": {"file_path": f"session:{session_id}", "anchor": f"output-{idx}"},
        }
        for idx, text in enumerate(extracted_artifacts, start=1)
    ]

    trace_doc = {"schema_version": "1.0.0", "case_id": cid, "items": trace_items}
    tc_doc = {"schema_version": "1.0.0", "case_id": cid, "items": tc_items}
    df_doc = {"schema_version": "1.0.0", "case_id": cid, "items": df_items}
    art_doc = {"schema_version": "1.0.0", "case_id": cid, "items": art_items}

    file_specs = (
        ("requirements", "requirements.json", requirements_doc, req_items),
        ("trace", "trace.json", trace_doc, trace_items),
        ("tool_calls", "tool_calls.json", tc_doc, tc_items),
        ("data_flow", "data_flow.json", df_doc, df_items),
        ("artifacts", "artifacts.json", art_doc, art_items),
    )

    inputs_meta: dict = {}
    for key, filename, doc, items in file_specs:
        digest, _ = _write_lf_json(dest / filename, doc)
        entry: dict = {
            "path": filename,
            "item_count": len(items),
            "sha256": digest,
            "status": "ok",
        }
        rng = _id_range(items)
        if rng is not None:
            entry["id_range"] = rng
        inputs_meta[key] = entry

    created_at = (
        calls[0].get("ts")
        if calls and calls[0].get("ts")
        else datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    resolved_agent = agent_name or (calls[0].get("agent_id") if calls else None) or "runtime-agent"
    manifest = {
        "schema_version": "1.0.0",
        "case_id": cid,
        "title": title or f"runtime-detect session {session_id}",
        "created_at": created_at,
        "agent": {"name": str(resolved_agent), "version": str(agent_version)},
        "inputs": inputs_meta,
        "notes": f"由 runtime-detect bridge 自动导出（source_session={session_id}）。",
    }
    _write_lf_json(dest / "manifest.json", manifest)
    return dest
