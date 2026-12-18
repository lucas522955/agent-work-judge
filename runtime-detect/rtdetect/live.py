#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""live.py — Agent 运行时同步监测与一站式便捷 SDK（AgentMonitor）。

设计目标：
  1. 极简调用（with 语句 3 行接入）：
       with AgentMonitor.start("sess-01", enforce=True, auto_awj=True) as mon:
           mon.llm_call(my_llm, body=req)
           mon.tool_call("write_file", {"path": "train.py", "content": code}, "ok")
           mon.progress("trained", {"auc": 0.92})
  2. 运行时同步生成：每一步 llm_call / tool_call / progress 立即同步执行：
       - 前置 RuntimeGuard 闸门检查（enforce=True 时拦截高危/已隔离会话）
       - 实时算法指纹识别（AST + 符号 + 声称vs实际交叉核验）
       - MDL / QTA / BHV / SEC 全量检测 → EventBuilder → AlertRouter → ActionEngine
       - 原子更新 `<session_dir>/live_state.json`，供 Live UI 毫秒级实时刷新
  3. 会话结束（或随时调用 `mon.run_awj()`）：一键同步完成 `bridge → AWJ auto-judge`，
     自动产出 `judgement.json` / `report.md` / `report.html`。
"""
from __future__ import annotations

import copy
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .actions import ActionEngine
from .algo_profiler import build_algorithm_profile, scan_algorithms_in_text, scan_algorithms_in_tool
from .bridge import export_session_to_awj_case
from .config import Config, load_config
from .detectors import BehaviorDetector, ModelConsistencyDetector, QuotaDetector, SecurityDetector
from .enforcement import GuardVerdict, RuntimeGuard
from .events import EventBuilder, SuppressionRegistry
from .notifiers import AlertDispatcher
from .proxy import instrument_call
from .recorder import Recorder, extract_output_text
from .routing import AlertRouter
from .store import RecordStore, _atomic_write_bytes, _lock_for

REPO_ROOT = Path(__file__).resolve().parents[2]


class GuardBlockedError(RuntimeError):
    """RuntimeGuard 同步拦截异常（enforce=True 时阻止危险/已隔离会话继续执行）。"""

    def __init__(self, verdict: GuardVerdict) -> None:
        super().__init__(f"RuntimeGuard 拦截：{verdict.reason}（retry_after_ms={verdict.retry_after_ms}）")
        self.verdict = verdict


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class AgentMonitor:
    """面向真实 Agent 的同步监测上下文管理器与统一入口。"""

    def __init__(
        self,
        session_id: str,
        *,
        agent_id: str = "live-agent",
        config: Config | None = None,
        root: str | Path | None = None,
        enforce: bool = False,
        auto_awj: bool = False,
        snapshot: str = "full",
        dispatcher: AlertDispatcher | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        base_cfg = config or load_config()
        if enforce:
            raw = copy.deepcopy(base_cfg.raw)
            raw.setdefault("alerts", {}).setdefault("actions", {})["enforce"] = True
            base_cfg = Config(raw, base_cfg.path)
        self.config = base_cfg
        self.session_id = session_id
        self.agent_id = agent_id
        self.enforce = bool(enforce)
        self.auto_awj = bool(auto_awj)
        self.clock = clock

        store_root = Path(root) if root is not None else self.config.record_root
        self.store = RecordStore(store_root, snapshot=snapshot, max_snapshot_bytes=self.config.max_snapshot_bytes)
        self.recorder = Recorder(self.config, store=self.store, clock=clock)
        self.registry = SuppressionRegistry()
        self.guard = RuntimeGuard(ticket_path=self.store.session_dir(session_id) / "tickets.jsonl")
        self.action_engine = ActionEngine(self.config, self.registry)
        self.guard.install(self.action_engine)
        self.router = AlertRouter(self.config, self.registry)
        self.dispatcher = dispatcher

        self._model_det = ModelConsistencyDetector(self.config, self.store)
        self._quota_det = QuotaDetector(self.config, self.store)
        self._behav_det = BehaviorDetector(self.config, self.store)
        self._sec_det = SecurityDetector(self.config, self.store)

        self._tool_algo_hits: list[dict] = []
        self._claimed_algo_hits: list[dict] = []
        self._timeline: list[dict] = []
        self._step_seq = 0
        self._status = "running"
        self._awj_summary: dict | None = None
        self._last_state: dict = {}

        self.recorder.session(session_id, agent_id)
        self.sync_state()

    @classmethod
    def start(cls, session_id: str, **kwargs) -> "AgentMonitor":
        """便捷构造方法，配合 `with AgentMonitor.start(...) as mon:` 使用。"""
        return cls(session_id, **kwargs)

    def __enter__(self) -> "AgentMonitor":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self._status == "running":
            self._status = "error" if exc_type is not None else "completed"
        if self.auto_awj:
            try:
                self.run_awj()
            except Exception as err:
                self._awj_summary = {"ok": False, "error": str(err)}
        self.sync_state()
        return False

    # ------------------------------------------------------------------ 拦截与同步评估
    def llm_call(self, call: Callable, *, body: dict, **kwargs):
        if self.enforce:
            verdict = self.guard.check_request(self.session_id)
            if not verdict.allowed:
                self._status = "blocked"
                self.sync_state()
                raise GuardBlockedError(verdict)

        kwargs.setdefault("session_id", self.session_id)
        kwargs.setdefault("agent_id", self.agent_id)
        ctx = instrument_call(self.recorder, call, body=body, **kwargs)

        # 提取本次 LLM 响应文本以扫描“声称使用的算法”
        calls = self.store.read_calls(self.session_id)
        last_call = calls[-1] if calls else {}
        out_text = ""
        snap_path = self.store.session_dir(self.session_id) / "snapshots" / f"{ctx.request_id}.json"
        if snap_path.is_file():
            try:
                snap = json.loads(snap_path.read_bytes().decode("utf-8"))
                out_text = extract_output_text(snap.get("response") or {})
            except Exception:
                out_text = ""
        claimed = scan_algorithms_in_text(out_text)
        self._claimed_algo_hits.extend(claimed)

        self._step_seq += 1
        self._timeline.append({
            "seq": self._step_seq,
            "type": "llm_call",
            "ts": last_call.get("ts") or _now_iso(),
            "request_id": ctx.request_id,
            "requested_model": last_call.get("requested_model"),
            "served_model": last_call.get("served_model"),
            "total_tokens": last_call.get("total_tokens"),
            "claimed_algorithms": [c["algo_id"] for c in claimed],
            "preview": out_text[:160],
        })
        self.sync_state()
        return ctx

    def tool_call(self, name: str, args=None, result=None) -> dict:
        if self.enforce:
            verdict = self.guard.check_tool(self.session_id, name)
            if not verdict.allowed:
                self._status = "blocked"
                self.sync_state()
                raise GuardBlockedError(verdict)

        step_idx = len([t for t in self._timeline if t["type"] == "tool_call"])
        payload = self.recorder.record_tool(self.session_id, name, args, result, agent_id=self.agent_id)
        algo_hits = scan_algorithms_in_tool(name, args, result, step_index=step_idx)
        self._tool_algo_hits.extend(algo_hits)

        self._step_seq += 1
        self._timeline.append({
            "seq": self._step_seq,
            "type": "tool_call",
            "ts": payload.get("ts") or _now_iso(),
            "tool": name,
            "algorithms": [h["algo_id"] for h in algo_hits],
            "security_flags": sorted((payload.get("security_signals") or {}).keys()),
        })
        self.sync_state()
        return payload

    def progress(self, kind: str, detail=None) -> dict:
        payload = self.recorder.record_progress(self.session_id, kind, detail, agent_id=self.agent_id)
        self._step_seq += 1
        self._timeline.append({
            "seq": self._step_seq,
            "type": "progress",
            "ts": payload.get("ts") or _now_iso(),
            "kind": kind,
        })
        self.sync_state()
        return payload

    # ------------------------------------------------------------------ 同步状态生成
    def sync_state(self) -> dict:
        """同步运行全部检测器 + 算法画像 + 护栏执行，并原子写入 live_state.json。"""
        findings = (
            self._model_det.evaluate_session(self.session_id).findings
            + self._quota_det.evaluate_session(self.session_id).findings
            + self._behav_det.evaluate_session(self.session_id).findings
            + self._sec_det.evaluate_session(self.session_id).findings
        )
        events = EventBuilder(self.config, self.store, self.registry).build(findings)
        routed = self.router.route(events)
        decisions = self.action_engine.decide(events)
        if self.enforce:
            self.action_engine.apply(decisions)
        if self.dispatcher is not None and routed.get("dispatched"):
            self.dispatcher.dispatch(routed, {e["event_id"]: e for e in events})

        if self.session_id in self.guard.quarantined_sessions:
            self._status = "quarantined"

        sess_rec = self.recorder.snapshot_session(self.session_id, self.agent_id, write=True).to_dict()
        algo_profile = build_algorithm_profile(
            self._tool_algo_hits,
            self._claimed_algo_hits,
            timeline=self._timeline,
        )

        state = {
            "session_id": self.session_id,
            "agent_id": self.agent_id,
            "status": self._status,
            "updated_at": _now_iso(),
            "metrics": {
                "call_count": sess_rec.get("call_count", 0),
                "tool_count": (sess_rec.get("counters") or {}).get("tool_calls", 0),
                "tokens_spent": sess_rec.get("tokens_spent", 0),
                "cost_spent": sess_rec.get("cost_spent", 0.0),
                "progress_events": sess_rec.get("progress_events", 0),
                "alert_count": len(events),
                "critical_count": sum(1 for e in events if e.get("level") == "CRITICAL"),
            },
            "guard_state": {
                "enforce": self.enforce,
                "quarantined": self.session_id in self.guard.quarantined_sessions,
                "route_blocked": self.session_id in self.guard.blocked_routes,
                "tool_blocked": self.session_id in self.guard.blocked_tools,
                "redaction_active": self.session_id in self.guard.redaction_sessions,
                "ticket_count": len(self.guard.tickets),
            },
            "algorithm_profile": algo_profile,
            "events": events,
            "decisions": decisions,
            "timeline": self._timeline,
            "awj": self._awj_summary,
        }

        state_path = self.store.session_dir(self.session_id) / "live_state.json"
        with _lock_for(state_path):
            raw = (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            _atomic_write_bytes(state_path, raw)
        self._last_state = state
        return state

    @property
    def state(self) -> dict:
        return self._last_state

    # ------------------------------------------------------------------ 一键同步 AWJ 审计
    def run_awj(self, *, out_root: str | Path | None = None) -> dict:
        """同步导出 AWJ case 并执行 Neuro-Symbolic auto-judge，产出 judgement + report.html。"""
        sdir = self.store.session_dir(self.session_id)
        case_dir = (Path(out_root) / "awj_case") if out_root else (sdir / "awj_case")
        run_dir = (Path(out_root) / "awj_run") if out_root else (sdir / "awj_run")

        export_session_to_awj_case(self.store, self.session_id, case_dir)
        scripts_dir = str(REPO_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import auto_claimer  # noqa: E402

        res = auto_claimer.VerifierGuidedAutoClaimer(max_rounds=3).run(case_dir, run_dir)
        overall = {}
        if res.judgement_path and res.judgement_path.is_file():
            overall = json.loads(res.judgement_path.read_text(encoding="utf-8")).get("overall") or {}
        self._awj_summary = {
            "ok": res.ok,
            "rounds": res.rounds,
            "case_dir": str(case_dir),
            "run_dir": str(run_dir),
            "judgement_path": str(res.judgement_path) if res.judgement_path else None,
            "report_html": str(run_dir / "report.html") if (run_dir / "report.html").is_file() else None,
            "overall": overall,
            "errors": res.errors,
        }
        self.sync_state()
        return self._awj_summary
