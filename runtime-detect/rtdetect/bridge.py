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
import re
from datetime import datetime, timezone
from pathlib import Path

from .algo_profiler import is_observer_tool, is_observer_tool_output
from .hashing import sha256_bytes
from .recorder import extract_output_text, extract_tool_calls
from .security_scan import redact_secrets_in_text
from .store import RecordStore

_SYSTEM_REMINDER_RE = re.compile(r"<system-reminder\b[^>]*>.*?</system-reminder>", re.IGNORECASE | re.DOTALL)
_MEMORY_TAG_RE = re.compile(
    r"<(?:runtime-memory-file|mnemon|macro-memory)[^>]*>.*?</(?:runtime-memory-file|mnemon|macro-memory)[^>]*>",
    re.IGNORECASE | re.DOTALL,
)
_INJECTED_META_HEAD_RE = re.compile(
    r"^(?:MNEMON\s+RUNTIME\s+MEMORY\s+SNAPSHOT|MNEMON\s+VIEW\s+TOOLS|"
    r"\[(?:mnemon|macro-memory)\b|<!--\s*macro-memory|当前记忆库现状|记忆库现状快照)",
    re.IGNORECASE,
)


def _strip_system_reminders(text: str) -> str:
    """剔除宿主/记忆插件注入的 <system-reminder> 与记忆快照块，还原真实用户需求文本。"""
    if not isinstance(text, str):
        return ""
    cleaned = _SYSTEM_REMINDER_RE.sub("", text)
    cleaned = _MEMORY_TAG_RE.sub("", cleaned).strip()
    if not cleaned or _INJECTED_META_HEAD_RE.match(cleaned):
        return ""
    return cleaned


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
                        cleaned = _strip_system_reminders(m["content"])
                        if cleaned:
                            first_prompt = cleaned
                            break
                if first_prompt is None and isinstance(req.get("prompt"), str):
                    cleaned = _strip_system_reminders(req["prompt"])
                    if cleaned:
                        first_prompt = cleaned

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
    #    - 严格按时间戳交错合并 LLM 调用与工具调用，还原真实执行时序；
    #    - 严禁把 LLM 最终产出本身写入 data_flow.json 作为 raw_tool_output（防止 AWJ 自我佐证漏洞）；
    #    - 优先从脱敏工具快照（snapshots/tools.jsonl）还原真实工具入参/输出作为独立事实证据。
    trace_items: list[dict] = []
    tc_items: list[dict] = []
    df_items: list[dict] = []

    tool_snapshots = store.read_tool_snapshots(session_id)
    snap_queues: dict[tuple[str, str | None, str | None], list[dict]] = {}
    for ts_row in tool_snapshots:
        key = (str(ts_row.get("tool") or ""), ts_row.get("args_hash"), ts_row.get("result_hash"))
        snap_queues.setdefault(key, []).append(ts_row)

    tool_events = [
        ev for ev in events
        if isinstance(ev, dict)
        and ev.get("type") == "tool"
        and not is_observer_tool(ev.get("tool"))
    ]
    merged_steps: list[tuple[str, int, int, str, dict]] = []
    for idx, call in enumerate(calls):
        merged_steps.append((str(call.get("ts") or ""), 0, idx, "llm", call))
    for idx, ev in enumerate(tool_events):
        merged_steps.append((str(ev.get("ts") or ""), 1, idx, "tool", ev))
    merged_steps.sort(key=lambda item: (item[0], item[1], item[2]))

    tr_seq = 0
    tc_seq = 0
    df_seq = 0
    seen_first_req_ref = False

    for _ts, _kind_ord, _orig_idx, step_kind, item in merged_steps:
        if step_kind == "llm":
            tr_seq += 1
            tr_id = f"tr-{tr_seq:03d}"
            rid = item.get("request_id")
            snap = snap_by_rid.get(rid or "")
            model = item.get("served_model") or item.get("requested_model") or "unknown"
            status_ok = not item.get("error_code") and (item.get("status") is None or int(item["status"]) < 400)
            tr_entry: dict = {
                "id": tr_id,
                "seq": tr_seq,
                "phase": "act",
                "summary": f"LLM 调用 {rid or tr_seq}（model={model}, tokens={item.get('total_tokens')}）",
                "input_refs": ["req-002"] if not seen_first_req_ref else [],
                "status": "ok" if status_ok else "error",
            }
            seen_first_req_ref = True
            if snap:
                resp = snap.get("response") or {}
                tcs = extract_tool_calls(resp)
                if tcs:
                    safe_detail, _ = redact_secrets_in_text(json.dumps(tcs, ensure_ascii=False))
                    tr_entry["detail"] = safe_detail
            trace_items.append(tr_entry)
            continue

        # step_kind == "tool"
        tname = str(item.get("tool") or "tool")
        q_key = (tname, item.get("args_hash"), item.get("result_hash"))
        t_snap = snap_queues.get(q_key).pop(0) if snap_queues.get(q_key) else None
        if t_snap and is_observer_tool_output(t_snap.get("result_preview")):
            continue

        tr_seq += 1
        tc_seq += 1
        df_seq += 1
        tr_id = f"tr-{tr_seq:03d}"
        tc_id = f"tc-{tc_seq:03d}"
        df_id = f"df-{df_seq:03d}"

        meta_summary = json.dumps(
            {
                "tool": tname,
                "args_hash": item.get("args_hash"),
                "result_hash": item.get("result_hash"),
                "security_signals": item.get("security_signals"),
            },
            ensure_ascii=False,
        )
        if t_snap and str(t_snap.get("result_preview") or "").strip():
            out_content, _ = redact_secrets_in_text(str(t_snap["result_preview"]))
            out_truncated = bool(t_snap.get("result_truncated", False))
        else:
            out_content = meta_summary
            out_truncated = False

        tc_args: dict = {"args_hash": item.get("args_hash")}
        if t_snap and str(t_snap.get("args_preview") or "").strip():
            safe_args_str, _ = redact_secrets_in_text(str(t_snap["args_preview"]))
            try:
                parsed_args = json.loads(safe_args_str)
                if isinstance(parsed_args, dict):
                    tc_args = parsed_args
                else:
                    tc_args = {"value": parsed_args, "args_hash": item.get("args_hash")}
            except ValueError:
                tc_args = {"raw": safe_args_str, "args_hash": item.get("args_hash")}

        trace_items.append({
            "id": tr_id,
            "seq": tr_seq,
            "phase": "act",
            "summary": f"工具调用 {tname}",
            "input_refs": ["req-002"] if not seen_first_req_ref else [],
            "tool_call_ids": [tc_id],
            "output_refs": [df_id],
            "status": "ok",
        })
        seen_first_req_ref = True
        tc_items.append({
            "id": tc_id,
            "seq": tc_seq,
            "tool_name": tname,
            "args": tc_args,
            "args_summary": f"runtime-detect tool event ({tname})",
            "output": out_content,
            "output_truncated": out_truncated,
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
            "content": out_content,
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

    # 4. artifacts.json（脱敏后落盘，确保导出的 case 同样零原文凭据）
    art_items = [
        {
            "id": f"art-{idx:03d}",
            "seq": idx,
            "kind": "paragraph",
            "content_type": "text",
            "content": redact_secrets_in_text(text)[0],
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
