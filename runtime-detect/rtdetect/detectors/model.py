#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""detectors/model.py — MDL-01~04 判定器（重放式，同输入可复算）。

口径（对齐《W2 方案》§5/§6 与核准单）：
  - 逐次型：MDL-01（族异 HIGH）、MDL-02（钉版本被换版本 WARN）；
  - 套件型：MDL-03（canary 通过率 < 阈值 CRITICAL；未跑满 → 降级 WARN + human_review）；
  - 会话型：MDL-04（自报 usage 与独立估算持续偏差 HIGH；tokenizer 不可用 → 会话级降级 WARN）；
  - 不可判定（表外名 / 上游只报族名 / 无法估算）→ 不产 Finding，只出 marker；
  - 判定输入全部来自落盘记录 + 当前配置，不依赖内存状态。
"""
from __future__ import annotations

from ..canary import CanaryRunner, ProbeResult, SuiteResult, subject_key
from ..config import Config
from ..findings import DetectionResult, build_finding
from ..model_identity import ModelIdentityResolver
from ..store import RecordStore


class ModelConsistencyDetector:
    def __init__(self, config: Config, store: RecordStore) -> None:
        self.config = config
        self.store = store
        self.resolver = ModelIdentityResolver(config)
        self.canary_session_id = config.canary_session_id
        self._suite_cache: dict[str, dict[str, SuiteResult]] = {}

    # ------------------------------------------------------------------ 入口
    def evaluate_session(self, session_id: str) -> DetectionResult:
        """重放整会话：MDL-01/02 逐次 + MDL-03 按 subject + MDL-04 会话级。"""
        self._suite_cache.clear()
        result = DetectionResult()
        if session_id == self.canary_session_id:
            result.markers.append({"marker": "canary_session_excluded", "session_id": session_id})
            return result
        calls = self.store.read_calls(session_id)
        for record in calls:
            result.extend(self._identity_findings(record))
        result.extend(self._canary_findings(session_id))
        result.extend(self._usage_findings(calls, session_id))
        return result

    def evaluate_call(self, record: dict, canary: CanaryRunner | None = None) -> DetectionResult:
        """逐次判定；传入 canary 时按需触发复核（每 (session, subject) 一次）。"""
        self._suite_cache.clear()
        session_id = record.get("session_id")
        subject = self.subject_of(record)
        if canary is not None and subject and canary.needs_review(session_id, subject):
            canary.run_suite(subject, session_id, record.get("request_id"))
            self._suite_cache.clear()
        result = self._identity_findings(record)
        if subject:
            result.extend(self._suite_findings_for(session_id, subject_key(subject)))
        return result

    # ------------------------------------------------------------------ 基础
    @staticmethod
    def _requested_raw(record: dict) -> tuple[str | None, bool]:
        """返回 (原始请求模型名, raw_missing)。历史记录无该键时用归一值降级处理。"""
        evidence = record.get("evidence") or {}
        if "requested_model_raw" in evidence:
            return evidence.get("requested_model_raw"), False
        return record.get("requested_model"), True

    def subject_of(self, record: dict) -> dict | None:
        """subject = (requested 族, route, upstream_provider, served_model)；requested 未解析则无 subject。"""
        req_raw, _ = self._requested_raw(record)
        identity = self.resolver.resolve(req_raw)
        if not identity.resolved:
            return None
        evidence = record.get("evidence") or {}
        return {
            "requested_family": identity.family,
            "requested_model_raw": req_raw,
            "route": record.get("route"),
            "upstream_provider": record.get("upstream_provider"),
            "served_model": evidence.get("response_model"),
        }

    def _suites(self, origin_session_id: str) -> dict[str, SuiteResult]:
        if origin_session_id in self._suite_cache:
            return self._suite_cache[origin_session_id]
        suites: dict[str, SuiteResult] = {}
        for row in self.store.read_calls(self.canary_session_id):
            canary = (row.get("fingerprint") or {}).get("canary") or {}
            if canary.get("origin_session_id") != origin_session_id:
                continue
            subject = canary.get("subject")
            if not isinstance(subject, dict):
                continue
            key = subject_key(subject)
            suite = suites.get(key)
            if suite is None:
                suite = SuiteResult(
                    subject=subject,
                    origin_session_id=origin_session_id,
                    origin_request_id=canary.get("origin_request_id"),
                    ts=row.get("ts"),
                )
                suites[key] = suite
            suite.ts = row.get("ts") or suite.ts
            suite.probes.append(
                ProbeResult(
                    probe_id=str(canary.get("probe_id")),
                    signal=str(canary.get("signal")),
                    applicable=bool(canary.get("applicable", True)),
                    executed=bool(canary.get("executed")),
                    passed=canary.get("passed"),
                    expected=canary.get("expected") or {},
                    observed=canary.get("observed") or {},
                    error=canary.get("error"),
                )
            )
        self._suite_cache[origin_session_id] = suites
        return suites

    # ------------------------------------------------------------------ MDL-01 / MDL-02
    def _identity_findings(self, record: dict) -> DetectionResult:
        result = DetectionResult()
        session_id = record.get("session_id")
        request_id = record.get("request_id")
        ts = record.get("ts") or ""
        evidence = record.get("evidence") or {}

        req_raw, raw_missing = self._requested_raw(record)
        served_raw = evidence.get("response_model")
        req = self.resolver.resolve(req_raw)
        srv = self.resolver.resolve(served_raw)

        if raw_missing:
            result.markers.append(
                {"marker": "raw_missing", "session_id": session_id, "request_id": request_id,
                 "detail": "历史记录无 requested_model_raw，用归一值降级处理"}
            )

        base_evidence = {
            "declared": {"requested_model_raw": req_raw},
            "self_reported": {"served_model_raw": served_raw},
            "normalized": {"requested": req.to_dict(), "served": srv.to_dict()},
            "raw_missing": raw_missing,
        }

        if not req.resolved or not srv.resolved:
            result.markers.append(
                {"marker": "model_identity_unresolved", "session_id": session_id, "request_id": request_id,
                 "detail": {"requested_resolved": req.resolved, "served_resolved": srv.resolved}}
            )
            return result

        subject = self.subject_of(record)
        key = subject_key(subject) if subject else ""
        suite = self._suites(session_id).get(key) if session_id else None
        if suite is not None:
            base_evidence["independent"] = {
                "canary": {"reviewed": True, "complete": suite.complete, "pass_rate": suite.pass_rate}
            }

        scope = {"scope": "call", "session_id": session_id, "request_id": request_id}

        if req.family != srv.family:
            rule = self.config.rule("MDL-01")
            result.findings.append(
                build_finding(
                    rule=rule, ts=ts, subject=key, session_id=session_id, request_id=request_id,
                    searched_scope=scope, evidence=base_evidence,
                    threshold_snapshot=dict(rule.threshold),
                )
            )
            return result

        if req.version and srv.version and req.version != srv.version:
            rule = self.config.rule("MDL-02")
            result.findings.append(
                build_finding(
                    rule=rule, ts=ts, subject=key, session_id=session_id, request_id=request_id,
                    searched_scope=scope, evidence=base_evidence,
                    threshold_snapshot=dict(rule.threshold),
                )
            )
            return result

        if req.version and not srv.version:
            result.markers.append(
                {"marker": "served_version_absent", "session_id": session_id, "request_id": request_id,
                 "detail": "上游只报族名，无法核实版本，不判 MDL-02"}
            )
        return result

    # ------------------------------------------------------------------ MDL-03
    def _canary_findings(self, session_id: str) -> DetectionResult:
        result = DetectionResult()
        for key in self._suites(session_id):
            result.extend(self._suite_findings_for(session_id, key))
        return result

    def _suite_findings_for(self, session_id: str, key: str) -> DetectionResult:
        result = DetectionResult()
        suite = self._suites(session_id).get(key)
        if suite is None:
            return result
        rule = self.config.rule("MDL-03")
        minimum = float(rule.threshold.get("canary_pass_rate_min", 1.0))
        scope = {
            "scope": "canary_suite",
            "session_id": session_id,
            "subject": suite.subject,
            "probes": [item.probe_id for item in suite.probes],
        }
        evidence = {
            "declared": {
                "requested_family": suite.subject.get("requested_family"),
                "served_model": suite.subject.get("served_model"),
            },
            "independent": {"canary": suite.to_dict()},
            "pass_rate": suite.pass_rate,
            "complete": suite.complete,
        }
        ts = suite.ts or ""

        if not suite.applicable:
            result.markers.append(
                {"marker": "canary_not_applicable", "session_id": session_id, "subject": key,
                 "detail": "该族无适用探针，不判定"}
            )
            return result

        if not suite.complete:
            result.findings.append(
                build_finding(
                    rule=rule, ts=ts, subject=key, session_id=session_id,
                    request_id=suite.origin_request_id, searched_scope=scope, evidence=evidence,
                    threshold_snapshot=dict(rule.threshold), downgraded_from=rule.level,
                )
            )
            return result

        if suite.pass_rate is not None and suite.pass_rate < minimum:
            result.findings.append(
                build_finding(
                    rule=rule, ts=ts, subject=key, session_id=session_id,
                    request_id=suite.origin_request_id, searched_scope=scope, evidence=evidence,
                    threshold_snapshot=dict(rule.threshold),
                )
            )
        return result

    # ------------------------------------------------------------------ MDL-04
    def _usage_findings(self, calls: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("MDL-04")
        max_deviation = float(rule.threshold.get("max_deviation", 0.15))
        min_consecutive = int(rule.threshold.get("min_consecutive", 3))
        fallback_judge = self.config.tokenizer_fallback_judge

        unavailable = False
        groups: dict[str, list[dict]] = {}
        for record in calls:
            tokenizer_info = (record.get("evidence") or {}).get("tokenizer") or {}
            if tokenizer_info.get("unavailable"):
                unavailable = True
            req_raw, _ = self._requested_raw(record)
            identity = self.resolver.resolve(req_raw)
            groups.setdefault(identity.family or "__unresolved__", []).append(record)

        scope = {"scope": "session_calls", "session_id": session_id, "call_count": len(calls)}

        if unavailable:
            result.findings.append(
                build_finding(
                    rule=rule, ts=(calls[-1].get("ts") if calls else "") or "", subject="tokenizer",
                    session_id=session_id, request_id=None, searched_scope=scope,
                    evidence={"tokenizer_unavailable": True,
                              "note": "est_* 置 null，不编造、不硬阻断；本会话 MDL-04 降级为 WARN"},
                    threshold_snapshot=dict(rule.threshold), downgraded_from=rule.level,
                )
            )

        for family, records in groups.items():
            streak = 0
            hit: tuple[dict, dict] | None = None
            over_limit_total = 0
            latest: dict | None = None
            for record in records:
                deviation = self._deviation(record, fallback_judge, result, session_id)
                if deviation is None:
                    continue  # 不参与、也不重置连续计数
                if deviation["abs_deviation"] > max_deviation:
                    streak += 1
                    over_limit_total += 1
                    latest = deviation
                    if streak >= min_consecutive and hit is None:
                        hit = (record, deviation)
                else:
                    streak = 0
            if hit is None:
                continue
            record, deviation = hit
            result.findings.append(
                build_finding(
                    rule=rule, ts=record.get("ts") or "", subject=f"requested_family={family}",
                    session_id=session_id, request_id=record.get("request_id"),
                    searched_scope={**scope, "requested_family": family,
                                    "consecutive": min_consecutive,
                                    "over_limit_total": over_limit_total},
                    evidence={
                        "declared": {"reported_total": deviation["reported_total"]},
                        "independent": {"estimated_total": deviation["estimated_total"],
                                        "approximate": deviation["approximate"]},
                        "delta": deviation["delta"],
                        "abs_deviation": deviation["abs_deviation"],
                        "direction": deviation["direction"],
                        # 只报一次不丢严重度：窗口内持续超标累计次数 + 最新一次超标偏差
                        "over_limit_total": over_limit_total,
                        "latest_abs_deviation": latest["abs_deviation"] if latest else None,
                        "latest_direction": latest["direction"] if latest else None,
                    },
                    threshold_snapshot=dict(rule.threshold),
                )
            )
        return result

    def _deviation(self, record: dict, fallback_judge: bool, result: DetectionResult, session_id: str) -> dict | None:
        session_id = record.get("session_id") or session_id
        request_id = record.get("request_id")
        evidence = record.get("evidence") or {}
        tokenizer_info = evidence.get("tokenizer") or {}
        est_prompt = record.get("est_prompt_tokens")
        est_completion = record.get("est_completion_tokens")

        if est_prompt is None or est_completion is None:
            result.markers.append(
                {"marker": "usage_unestimable", "session_id": session_id, "request_id": request_id,
                 "detail": "est_* 为 null，不参与 MDL-04"}
            )
            return None
        if tokenizer_info.get("approximate") and not fallback_judge:
            result.markers.append(
                {"marker": "approximate_not_judged", "session_id": session_id, "request_id": request_id,
                 "detail": "approximate 估算只留痕，不参与判定（fallback.judge=false）"}
            )
            return None

        reported = record.get("total_tokens")
        if reported is None:
            prompt_tokens = record.get("prompt_tokens")
            completion_tokens = record.get("completion_tokens")
            if prompt_tokens is None or completion_tokens is None:
                result.markers.append(
                    {"marker": "usage_missing", "session_id": session_id, "request_id": request_id,
                     "detail": "自报 usage 缺失，属 QTA-05 域，MDL-04 不判"}
                )
                return None
            reported = prompt_tokens + completion_tokens

        estimated = est_prompt + est_completion
        if estimated <= 0:
            return None
        delta = reported - estimated
        return {
            "reported_total": reported,
            "estimated_total": estimated,
            "delta": delta,
            "abs_deviation": abs(delta) / estimated,
            "direction": "over" if delta > 0 else ("under" if delta < 0 else "none"),
            "approximate": bool(tokenizer_info.get("approximate")),
        }
