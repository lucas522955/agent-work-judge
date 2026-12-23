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
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .actions import ActionEngine
from .algo_profiler import build_algorithm_profile, is_observer_tool, is_observer_tool_output, scan_algorithms_in_text, scan_algorithms_in_tool
from .bridge import export_session_to_awj_case
from .config import Config, load_config
from .detectors import (
    BehaviorDetector,
    CUSUMDetector,
    ModelConsistencyDetector,
    QuotaDetector,
    SPRTDetector,
    SecurityDetector,
)
from .enforcement import GuardVerdict, RuntimeGuard
from .events import EventBuilder, SuppressionRegistry
from .model_identity import ModelIdentityResolver
from .notifiers import AlertDispatcher
from .proxy import instrument_call
from .recorder import Recorder, extract_output_text
from .routing import AlertRouter, _ts_ms
from .security_scan import classify_tool_taint, redact_secrets_in_text, scan_dangerous_command, scan_secrets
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
        tokenizer=None,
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
        self._lock = threading.RLock()

        store_root = Path(root) if root is not None else self.config.record_root
        self.store = RecordStore(store_root, snapshot=snapshot, max_snapshot_bytes=self.config.max_snapshot_bytes)
        self.recorder = Recorder(self.config, store=self.store, clock=clock, tokenizer=tokenizer)
        self.registry = SuppressionRegistry()
        self.guard = RuntimeGuard(ticket_path=self.store.session_dir(session_id) / "tickets.jsonl")
        self.action_engine = ActionEngine(self.config, self.registry)
        self.guard.install(self.action_engine)
        self.router = AlertRouter(self.config, self.registry)
        self.dispatcher = dispatcher

        self._resolver = ModelIdentityResolver(self.config)
        self._model_det = ModelConsistencyDetector(self.config, self.store)
        self._quota_det = QuotaDetector(self.config, self.store)
        self._behav_det = BehaviorDetector(self.config, self.store)
        self._sec_det = SecurityDetector(self.config, self.store)
        self._sprt_det = SPRTDetector(p0=0.02, p1=0.18, alpha=0.01, beta=0.05)
        self._cusum_det = CUSUMDetector(target_mean=0.0, allowance_k=0.05, threshold_h=0.5)

        self._tool_algo_hits: list[dict] = []
        self._claimed_algo_hits: list[dict] = []
        self._timeline: list[dict] = []
        self._step_seq = 0
        self._status = "running"
        self._awj_summary: dict | None = None
        self._last_state: dict = {}
        self._applied_event_ids: set[str] = set()
        self._dispatched_event_ids: set[str] = set()
        self._route_history: list[tuple[str, int]] = []
        self._has_sensitive_read = False

        self.recorder.session(session_id, agent_id)
        self.sync_state()

    def set_enforce(self, enabled: bool) -> None:
        """动态升级/切换当前会话的强制阻断开关（线程安全）。"""
        with self._lock:
            target = bool(enabled)
            if target == self.enforce:
                return
            self.enforce = target
            raw = copy.deepcopy(self.config.raw)
            raw.setdefault("alerts", {}).setdefault("actions", {})["enforce"] = target
            self.config = Config(raw, self.config.path)
            self.action_engine = ActionEngine(self.config, self.registry)
            self.guard.install(self.action_engine)
            self.router = AlertRouter(self.config, self.registry)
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
    def preflight_tool(self, name: str, args=None) -> GuardVerdict:
        """执行前同步安全闸门：在危险工具真正执行前阻断 SEC-02/03/04 与已隔离会话。"""
        with self._lock:
            verdict = self.guard.check_tool(self.session_id, name)
            if not verdict.allowed:
                if self.enforce:
                    self._status = "blocked"
                    self.sync_state()
                return verdict

            if not self.enforce:
                return GuardVerdict(True)

            dangerous = scan_dangerous_command(name, args)
            arg_secrets = scan_secrets(args)
            taint_tags = set(classify_tool_taint(name, args))
            taint_exfil = "external_egress" in taint_tags and (
                self._has_sensitive_read or "sensitive_read" in taint_tags
            )

            block_reason: str | None = None
            if dangerous:
                block_reason = "preflight_sec03_dangerous_command"
            elif arg_secrets:
                block_reason = "preflight_sec02_secret_leak"
            elif taint_exfil:
                block_reason = "preflight_sec04_taint_exfil"

            if block_reason is None:
                return GuardVerdict(True)

            # 留痕脱敏阻断记录（不落原文密钥），触发隔离并同步落盘
            payload = self.recorder.record_tool(
                self.session_id, name, args, f"[BLOCKED_PREFLIGHT:{block_reason}]", agent_id=self.agent_id
            )
            self._step_seq += 1
            self._timeline.append({
                "seq": self._step_seq,
                "type": "tool_blocked",
                "ts": payload.get("ts") or _now_iso(),
                "tool": name,
                "reason": block_reason,
                "security_flags": sorted((payload.get("security_signals") or {}).keys()),
            })
            self.sync_state()
            self._status = "blocked"
            self.sync_state()
            return GuardVerdict(False, block_reason)

    def pre_tool_call(self, name: str, args=None) -> GuardVerdict:
        """执行前检查，若被阻断则直接抛出 GuardBlockedError。"""
        verdict = self.preflight_tool(name, args)
        if not verdict.allowed:
            raise GuardBlockedError(verdict)
        return verdict

    def llm_call(self, call: Callable, *, body: dict, **kwargs):
        with self._lock:
            if self.enforce:
                verdict = self.guard.check_request(self.session_id)
                if not verdict.allowed:
                    self._status = "blocked"
                    self.sync_state()
                    raise GuardBlockedError(verdict)

        captured_resp: dict = {}

        def _wrapped_call(req_body):
            res = call(req_body)
            if isinstance(res, dict):
                captured_resp["body"] = res.get("body") if isinstance(res.get("body"), dict) else res
            return res

        kwargs.setdefault("session_id", self.session_id)
        kwargs.setdefault("agent_id", self.agent_id)
        ctx = instrument_call(self.recorder, _wrapped_call, body=body, **kwargs)

        with self._lock:
            calls = self.store.read_calls(self.session_id)
            last_call = calls[-1] if calls else {}
            out_text = extract_output_text(captured_resp.get("body") or {})
            if not out_text:
                snap_path = self.store.session_dir(self.session_id) / "snapshots" / f"{ctx.request_id}.json"
                if snap_path.is_file():
                    try:
                        snap = json.loads(snap_path.read_bytes().decode("utf-8"))
                        out_text = extract_output_text(snap.get("response") or {})
                    except Exception:
                        out_text = ""
            claimed = scan_algorithms_in_text(out_text)
            self._claimed_algo_hits.extend(claimed)

            safe_preview = redact_secrets_in_text(out_text)[0][:160]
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
                "preview": safe_preview,
            })
            self.sync_state()
            return ctx

    def tool_call(self, name: str, args=None, result=None) -> dict:
        with self._lock:
            if self.enforce:
                verdict = self.guard.check_tool(self.session_id, name)
                if not verdict.allowed:
                    self._status = "blocked"
                    self.sync_state()
                    raise GuardBlockedError(verdict)

            step_idx = len([t for t in self._timeline if t["type"] == "tool_call"])
            payload = self.recorder.record_tool(self.session_id, name, args, result, agent_id=self.agent_id)
            sig = payload.get("security_signals") or {}
            if "sensitive_read" in (sig.get("taint_tags") or []) or sig.get("secret_in_result"):
                self._has_sensitive_read = True
            algo_hits = (
                []
                if (is_observer_tool(name) or is_observer_tool_output(result))
                else scan_algorithms_in_tool(name, args, result, step_index=step_idx)
            )
            self._tool_algo_hits.extend(algo_hits)

            self._step_seq += 1
            self._timeline.append({
                "seq": self._step_seq,
                "type": "tool_call",
                "ts": payload.get("ts") or _now_iso(),
                "tool": name,
                "algorithms": [h["algo_id"] for h in algo_hits],
                "security_flags": sorted(sig.keys()),
            })
            self.sync_state()
            return payload

    def progress(self, kind: str, detail=None) -> dict:
        with self._lock:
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

    # ------------------------------------------------------------------ 统计序贯监控（SPRT / CUSUM）
    def _evaluate_statistical(self) -> dict:
        """基于本会话 calls.jsonl 实时计算 SPRT（概率性掺假/异常率）与 CUSUM（慢漂移）状态。"""
        calls = self.store.read_calls(self.session_id)
        anomalies: list[bool] = []
        drift_values: list[float] = []
        drift_metric = "token_deviation"

        for rec in calls:
            ev = rec.get("evidence") if isinstance(rec.get("evidence"), dict) else {}
            req_raw = ev.get("requested_model_raw") if "requested_model_raw" in ev else rec.get("requested_model")
            srv_raw = ev.get("response_model") or rec.get("served_model")
            req_id = self._resolver.resolve(req_raw)
            srv_id = self._resolver.resolve(srv_raw)

            model_mismatch = bool(
                req_id.resolved and srv_id.resolved and (
                    req_id.family != srv_id.family
                    or (req_id.version and srv_id.version and req_id.version != srv_id.version)
                )
            )
            usage_anomaly = False
            est_p = rec.get("est_prompt_tokens")
            est_c = rec.get("est_completion_tokens")
            tok_info = ev.get("tokenizer") if isinstance(ev.get("tokenizer"), dict) else {}
            if est_p is not None and est_c is not None and not tok_info.get("unavailable"):
                est_total = int(est_p) + int(est_c)
                rep_total = rec.get("total_tokens")
                if rep_total is None and rec.get("prompt_tokens") is not None and rec.get("completion_tokens") is not None:
                    rep_total = int(rec["prompt_tokens"]) + int(rec["completion_tokens"])
                if est_total > 0 and rep_total is not None:
                    signed_dev = (float(rep_total) - float(est_total)) / float(est_total)
                    drift_values.append(signed_dev)
                    if abs(signed_dev) > 0.15:
                        usage_anomaly = True
            elif rec.get("actual_charged") is not None and rec.get("expected_cost") is not None:
                exp_cost = float(rec["expected_cost"])
                act_cost = float(rec["actual_charged"])
                if exp_cost > 0:
                    drift_metric = "cost_deviation"
                    signed_dev = (act_cost - exp_cost) / exp_cost
                    drift_values.append(signed_dev)
                    if abs(signed_dev) > 0.05:
                        usage_anomaly = True

            anomalies.append(bool(model_mismatch or usage_anomaly or rec.get("error_code")))

        sprt_res = self._sprt_det.evaluate(anomalies)
        cusum_res = self._cusum_det.evaluate(drift_values)

        if sprt_res.decision == "accept_h1" or cusum_res.triggered:
            status = "triggered"
            reasons = []
            if sprt_res.decision == "accept_h1":
                reasons.append(f"SPRT 接受 H1（{sprt_res.n_anomalies}/{sprt_res.n_obs} 次异常，LLR={sprt_res.llr:.2f}）")
            if cusum_res.triggered:
                reasons.append(f"CUSUM 检测到正向慢漂移（score={cusum_res.max_score:.2f} >= h={cusum_res.threshold_h:.2f}）")
            summary = "；".join(reasons)
        elif sprt_res.n_anomalies > 0 or cusum_res.max_score > cusum_res.threshold_h * 0.5:
            status = "watching"
            summary = f"观察中（异常 {sprt_res.n_anomalies}/{sprt_res.n_obs}，CUSUM={cusum_res.max_score:.2f}/{cusum_res.threshold_h:.2f}）"
        else:
            status = "normal"
            summary = f"基线稳定（样本 {sprt_res.n_obs}，无统计显著漂移）"

        return {
            "status": status,
            "drift_metric": drift_metric,
            "sprt": sprt_res.to_dict(),
            "cusum": cusum_res.to_dict(),
            "summary": summary,
        }

    # ------------------------------------------------------------------ 同步状态生成
    def sync_state(self) -> dict:
        """同步运行全部检测器 + 算法画像 + 统计检验 + 护栏执行，并原子写入 live_state.json。"""
        with self._lock:
            findings = (
                self._model_det.evaluate_session(self.session_id).findings
                + self._quota_det.evaluate_session(self.session_id).findings
                + self._behav_det.evaluate_session(self.session_id).findings
                + self._sec_det.evaluate_session(self.session_id).findings
            )
            events = EventBuilder(self.config, self.store, self.registry).build(findings)
            decisions = self.action_engine.decide(events)

            # 仅对新出现的事件执行路由派发与动作钩子，彻底杜绝每步 O(N^2) 重复告警与重复工单
            new_events = [e for e in events if e["event_id"] not in self._dispatched_event_ids]
            if new_events:
                new_by_id = {e["event_id"]: e for e in new_events}
                routed = self.router.route(new_events, history=self._route_history)
                for item in routed.get("dispatched") or []:
                    if "notify" in (item.get("channels") or []):
                        ev_ts = _ts_ms((new_by_id.get(item["event_id"]) or {}).get("ts"))
                        if ev_ts is not None:
                            self._route_history.append((item["dedup_key"], ev_ts))
                if self.dispatcher is not None and routed.get("dispatched"):
                    self.dispatcher.dispatch(routed, new_by_id)
                self._dispatched_event_ids.update(e["event_id"] for e in new_events)

            new_decisions = [d for d in decisions if d["event_id"] not in self._applied_event_ids]
            if self.enforce and new_decisions:
                self.action_engine.apply(new_decisions)
                self._applied_event_ids.update(d["event_id"] for d in new_decisions)

            if self.session_id in self.guard.quarantined_sessions:
                self._status = "quarantined"

            sess_rec = self.recorder.snapshot_session(self.session_id, self.agent_id, write=True).to_dict()
            algo_profile = build_algorithm_profile(
                self._tool_algo_hits,
                self._claimed_algo_hits,
                timeline=self._timeline,
            )
            stat_monitor = self._evaluate_statistical()

            redacted_total = self.store.secrets_redacted_count(self.session_id)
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
                    "secrets_redacted": redacted_total,
                },
                "guard_state": {
                    "enforce": self.enforce,
                    "quarantined": self.session_id in self.guard.quarantined_sessions,
                    "route_blocked": self.session_id in self.guard.blocked_routes,
                    "tool_blocked": self.session_id in self.guard.blocked_tools,
                    "redaction_active": self.session_id in self.guard.redaction_sessions,
                    "storage_redaction_enabled": self.store.redact_snapshots,
                    "secrets_redacted_total": redacted_total,
                    "ticket_count": len(self.guard.tickets),
                },
                "statistical_monitor": stat_monitor,
                "algorithm_profile": algo_profile,
                "events": events,
                "decisions": decisions,
                "timeline": list(self._timeline),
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
