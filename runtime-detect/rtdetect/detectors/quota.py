#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""detectors/quota.py — QTA-01~06 判定器（重放式，同输入可复算）。

口径（对齐《W3 方案》§3 与核准单）：
  - 逐次型：QTA-01（超额 HIGH）、QTA-02（少收/记账异常 HIGH）、QTA-05（有扣费无 usage HIGH）；
  - 窗口型：QTA-03（余额差 ≠ actual_charged HIGH；须余额窗口连续，窗口起点与断点不判）；
  - 去重型：QTA-04（同 request_id 扣费 ≥ min_charges 次 CRITICAL）；
  - 会话型：QTA-06（消耗率 > 基线×k HIGH；须配置基线 + 窗口时长 + 覆盖率门槛）；
  - 不可判定（费率未命中/歧义/表外族/估算不可用/余额缺失/窗口不连续/基线未配/窗口不足/
    覆盖率不足/币种不一致）→ 不产 Finding，只出 marker；
  - basis=served 时 QTA-01/02 降级 WARN + human_review（自报参与复算，独立性受损）；
  - 判定输入全部来自落盘记录 + 当前配置，不依赖内存状态；判定无副作用（不写记录）。
"""
from __future__ import annotations

from datetime import datetime

from ..canary import subject_key
from ..config import Config
from ..findings import DetectionResult, build_finding
from ..model_identity import ModelIdentityResolver
from ..pricing import CostEstimate, PricingEngine
from ..store import RecordStore

BASELINE_DIMS = ("agent_id", "upstream_provider", "family")


def _ts_ms(value) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() * 1000
    except ValueError:
        return None


def _single(values: list) -> str | None:
    """所有值相同才返回该值，否则 None（维度在会话内不唯一时不可用于基线匹配）。"""
    uniq = {str(item) for item in values if item is not None}
    return uniq.pop() if len(uniq) == 1 else None


class QuotaDetector:
    def __init__(self, config: Config, store: RecordStore) -> None:
        self.config = config
        self.store = store
        self.resolver = ModelIdentityResolver(config)
        self.pricing = PricingEngine(config)
        self.canary_session_id = config.canary_session_id

    # ------------------------------------------------------------------ 入口
    def evaluate_session(self, session_id: str) -> DetectionResult:
        """重放整会话：QTA-01/02/05 逐次 + QTA-03 窗口 + QTA-04 去重 + QTA-06 会话级。"""
        result = DetectionResult()
        if session_id == self.canary_session_id:
            result.markers.append({"marker": "canary_session_excluded", "session_id": session_id})
            return result
        calls = self.store.read_calls(session_id)
        for record in calls:
            result.extend(self._call_findings(record))
        result.extend(self._balance_findings(calls, session_id))
        result.extend(self._duplicate_findings(calls, session_id))
        result.extend(self._rate_findings(calls, session_id))
        return result

    def evaluate_call(self, record: dict) -> DetectionResult:
        """逐次判定（QTA-01/02/05）；QTA-03/04/06 需窗口或去重上下文，只在 evaluate_session 产出。"""
        return self._call_findings(record)

    # ------------------------------------------------------------------ 基础
    @staticmethod
    def _requested_raw(record: dict) -> tuple[str | None, bool]:
        evidence = record.get("evidence") or {}
        if "requested_model_raw" in evidence:
            return evidence.get("requested_model_raw"), False
        return record.get("requested_model"), True

    def _estimate(self, record: dict) -> CostEstimate:
        evidence = record.get("evidence") or {}
        tokenizer = evidence.get("tokenizer") or {}
        req_raw, _ = self._requested_raw(record)
        requested = self.resolver.resolve(req_raw)
        served = self.resolver.resolve(evidence.get("response_model"))
        est_prompt = record.get("est_prompt_tokens")
        est_completion = record.get("est_completion_tokens")
        block = None
        if tokenizer.get("unavailable"):
            block = "tokenizer_unavailable"
        elif tokenizer.get("approximate"):
            block = "approximate"
        elif est_prompt is None or est_completion is None:
            block = "est_missing"
        return self.pricing.estimate(
            upstream_provider=record.get("upstream_provider"),
            requested=requested,
            served=served,
            est_prompt=est_prompt,
            est_completion=est_completion,
            est_block_reason=block,
            reported_prompt=record.get("prompt_tokens"),
            reported_completion=record.get("completion_tokens"),
        )

    def _subject_of(self, record: dict) -> str:
        """QTA-01/02/05 的 subject 与 W2 同口径（便于 W5 dedup 与归并）。"""
        evidence = record.get("evidence") or {}
        req_raw, _ = self._requested_raw(record)
        identity = self.resolver.resolve(req_raw)
        return subject_key(
            {
                "requested_family": identity.family,
                "route": record.get("route"),
                "upstream_provider": record.get("upstream_provider"),
                "served_model": evidence.get("response_model"),
            }
        )

    # ------------------------------------------------------------------ QTA-01 / 02 / 05
    def _call_findings(self, record: dict) -> DetectionResult:
        result = DetectionResult()
        session_id = record.get("session_id")
        request_id = record.get("request_id")
        ts = record.get("ts") or ""
        evidence = record.get("evidence") or {}
        actual = record.get("actual_charged")
        estimate = self._estimate(record)

        if not estimate.resolved:
            result.markers.append(
                {"marker": estimate.reason or "pricing_unresolved", "session_id": session_id,
                 "request_id": request_id, "detail": "费率未命中或歧义，QTA-01/02/05 不判"}
            )
            return result

        if actual is None:
            result.markers.append(
                {"marker": "charge_missing", "session_id": session_id, "request_id": request_id,
                 "detail": "actual_charged 为 null，无扣费可比对"}
            )
            return result

        charge_currency = evidence.get("charge_currency")
        if charge_currency is not None and estimate.currency is not None and str(charge_currency) != str(estimate.currency):
            result.markers.append(
                {"marker": "currency_mismatch", "session_id": session_id, "request_id": request_id,
                 "detail": {"charge_currency": charge_currency, "pricing_currency": estimate.currency}}
            )
            return result

        result.extend(self._usage_missing_finding(record, estimate, actual, ts))

        expected = estimate.expected_est
        if expected is None:
            result.markers.append(
                {"marker": "cost_unestimable", "session_id": session_id, "request_id": request_id,
                 "detail": {"reason": estimate.unestimable_reason, "mode": estimate.mode}}
            )
            return result

        over_rule = self.config.rule("QTA-01")
        under_rule = self.config.rule("QTA-02")
        tol_over = float(over_rule.threshold.get("tol", 0.05))
        abs_over = float(over_rule.threshold.get("abs_tol", 1e-6))
        tol_under = float(under_rule.threshold.get("tol", tol_over))
        abs_under = float(under_rule.threshold.get("abs_tol", abs_over))

        if expected > 0:
            deviation = (actual - expected) / expected
            is_over = deviation > tol_over
            is_under = deviation < -tol_under
        else:  # expected=0：改用绝对差，避免除零
            is_over = actual > abs_over
            is_under = actual < -abs_under

        if not (is_over or is_under):
            return result

        subject = self._subject_of(record)
        scope = {"scope": "call", "session_id": session_id, "request_id": request_id}
        cost_evidence = self._cost_evidence(record, estimate, actual, expected, tol_over, abs_over)
        downgraded = estimate.basis_self_reported

        if is_over:
            result.findings.append(
                build_finding(
                    rule=over_rule, ts=ts, subject=subject, session_id=session_id, request_id=request_id,
                    searched_scope=scope, evidence=cost_evidence,
                    threshold_snapshot={"tol": tol_over, "abs_tol": abs_over},
                    downgraded_from=over_rule.level if downgraded else None,
                )
            )
        if is_under:
            result.findings.append(
                build_finding(
                    rule=under_rule, ts=ts, subject=subject, session_id=session_id, request_id=request_id,
                    searched_scope=scope, evidence=cost_evidence,
                    threshold_snapshot={"tol": tol_under, "abs_tol": abs_under},
                    downgraded_from=under_rule.level if downgraded else None,
                )
            )
        return result

    def _usage_missing_finding(self, record: dict, estimate: CostEstimate, actual, ts: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("QTA-05")
        if not bool(rule.threshold.get("require_usage", True)):
            return result
        exempt = [str(item) for item in (rule.threshold.get("exempt_modes") or [])]
        session_id = record.get("session_id")
        request_id = record.get("request_id")
        if estimate.mode in exempt:
            result.markers.append(
                {"marker": "usage_not_required", "session_id": session_id, "request_id": request_id,
                 "detail": f"mode={estimate.mode} 按次计费不需要 usage，不判 QTA-05"}
            )
            return result
        if not (actual > 0):
            return result
        if any(record.get(key) is not None for key in ("prompt_tokens", "completion_tokens", "total_tokens")):
            return result  # usage 存在（部分缺失不判，缺失次数由记录层 counters.usage_missing 留痕）

        result.findings.append(
            build_finding(
                rule=rule, ts=ts, subject=self._subject_of(record), session_id=session_id,
                request_id=request_id,
                searched_scope={"scope": "call", "session_id": session_id, "request_id": request_id},
                evidence={
                    "declared": {"actual_charged": actual,
                                 "usage": {"prompt": None, "completion": None, "total": None}},
                    "independent": {"mode": estimate.mode, "plan_id": estimate.plan_id},
                    "note": "有扣费但自报 usage 三项全缺，无法计量",
                },
                threshold_snapshot=dict(rule.threshold),
            )
        )
        return result

    def _cost_evidence(self, record: dict, estimate: CostEstimate, actual, expected, tol: float, abs_tol: float) -> dict:
        evidence = record.get("evidence") or {}
        req_raw, raw_missing = self._requested_raw(record)
        requested = self.resolver.resolve(req_raw)
        served = self.resolver.resolve(evidence.get("response_model"))

        est_prompt = record.get("est_prompt_tokens")
        est_completion = record.get("est_completion_tokens")
        est_total = (est_prompt + est_completion) if (est_prompt is not None and est_completion is not None) else None
        reported_prompt = record.get("prompt_tokens")
        reported_completion = record.get("completion_tokens")
        reported_total = record.get("total_tokens")
        if reported_total is None and reported_prompt is not None and reported_completion is not None:
            reported_total = reported_prompt + reported_completion
        token_deviation = None
        if est_total and reported_total is not None:
            token_deviation = (reported_total - est_total) / est_total

        expected_reported = estimate.expected_reported
        hint = self._hint(actual, expected, expected_reported, tol, abs_tol)
        served_differs = bool(requested.resolved and served.resolved and requested.family != served.family)
        related = []
        if served_differs:
            related.append("MDL-01")
        if hint == "token_deviation":
            related.append("MDL-04")

        return {
            "declared": {
                "actual_charged": actual,
                "charge_currency": evidence.get("charge_currency"),
                "reported_usage": {"prompt": reported_prompt, "completion": reported_completion,
                                   "total": reported_total},
            },
            "self_reported": {"expected_reported": expected_reported},
            "independent": {
                "expected_est": expected,
                "est_tokens": {"prompt": est_prompt, "completion": est_completion},
                "approximate": bool((evidence.get("tokenizer") or {}).get("approximate")),
            },
            "normalized": {"requested": requested.to_dict(), "served": served.to_dict()},
            "pricing": estimate.to_dict(),
            "cost_decomposition": {
                "expected_est": expected,
                "expected_reported": expected_reported,
                "actual": actual,
                "delta_vs_est": actual - expected,
                "delta_vs_reported": (actual - expected_reported) if expected_reported is not None else None,
                "token_deviation": token_deviation,
                "hint": hint,
            },
            "served_differs_from_requested": served_differs,
            "related_rules": related,
            "raw_missing": raw_missing,
        }

    @staticmethod
    def _close(left, right, tol: float, abs_tol: float) -> bool:
        if left is None or right is None:
            return False
        return abs(left - right) <= abs_tol + tol * abs(right)

    def _hint(self, actual, expected_est, expected_reported, tol: float, abs_tol: float) -> str:
        """根因线索：计费是否与"自报 usage × 配置费率"吻合。

        - 吻合 → 偏差来自 token 数量（自报 usage 与独立估算不符）→ token_deviation；
        - 不吻合 → 连自报复算都对不上，指向费率或计费算术 → rate_or_arithmetic；
        - 自报 usage 缺失、无法复算 → unknown。
        （独立复算吻合时不会命中 QTA-01/02，故不存在"独立吻合"分支。）
        """
        if expected_reported is None:
            return "unknown"
        if self._close(actual, expected_reported, tol, abs_tol):
            return "token_deviation"
        return "rate_or_arithmetic"

    # ------------------------------------------------------------------ QTA-03
    def _balance_findings(self, calls: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("QTA-03")
        abs_tol = float(rule.threshold.get("abs_tol", 1e-6))
        rel_tol = float(rule.threshold.get("rel_tol", 0.0))

        groups: dict[str, list[dict]] = {}
        for record in calls:
            groups.setdefault(str(record.get("upstream_provider") or "__unknown__"), []).append(record)

        for provider, records in groups.items():
            ordered = sorted(records, key=lambda item: str(item.get("ts") or ""))
            prev_after = None
            for record in ordered:
                request_id = record.get("request_id")
                before = record.get("balance_before")
                after = record.get("balance_after")
                actual = record.get("actual_charged")
                if before is None or after is None or actual is None:
                    result.markers.append(
                        {"marker": "balance_missing", "session_id": session_id, "request_id": request_id,
                         "detail": "余额或扣费字段缺失，不判 QTA-03"}
                    )
                    prev_after = after
                    continue
                if prev_after is None:
                    result.markers.append(
                        {"marker": "balance_window_start", "session_id": session_id, "request_id": request_id,
                         "detail": "窗口起点无前序快照可核对连续性，不判 QTA-03"}
                    )
                    prev_after = after
                    continue
                if abs(before - prev_after) > abs_tol:
                    result.markers.append(
                        {"marker": "balance_window_ambiguous", "session_id": session_id, "request_id": request_id,
                         "detail": {"balance_before": before, "previous_balance_after": prev_after,
                                    "note": "窗口不连续（并发调用或快照丢失），不判 QTA-03"}}
                    )
                    prev_after = after
                    continue

                delta = before - after
                diff = delta - actual
                tolerance = abs_tol + rel_tol * abs(actual)
                prev_after = after
                if abs(diff) <= tolerance:
                    continue

                result.findings.append(
                    build_finding(
                        rule=rule, ts=record.get("ts") or "", subject=f"balance|{provider}",
                        session_id=session_id, request_id=request_id,
                        searched_scope={"scope": "balance_window", "session_id": session_id,
                                        "upstream_provider": record.get("upstream_provider"),
                                        "request_id": request_id},
                        evidence={
                            "declared": {"balance_before": before, "balance_after": after,
                                         "actual_charged": actual},
                            "derived": {"balance_delta": delta, "diff": diff,
                                        "direction": "over" if diff > 0 else "under"},
                            "tolerance": {"abs_tol": abs_tol, "rel_tol": rel_tol, "effective": tolerance},
                        },
                        threshold_snapshot={"mode": rule.threshold.get("mode"), "abs_tol": abs_tol,
                                            "rel_tol": rel_tol},
                    )
                )
        return result

    # ------------------------------------------------------------------ QTA-04
    def _duplicate_findings(self, calls: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("QTA-04")
        min_charges = int(rule.threshold.get("min_charges", 2))

        groups: dict[str, list[dict]] = {}
        for record in calls:
            request_id = record.get("request_id")
            if not request_id:
                continue
            groups.setdefault(str(request_id), []).append(record)

        for request_id, rows in groups.items():
            charges: list[dict] = []
            seen: set[tuple] = set()
            events: list[dict] = []
            for row in rows:
                ts = row.get("ts")
                amount = row.get("actual_charged")
                if amount is not None:
                    key = (ts, amount)   # 完全相同的落盘行视为重复，只计一次
                    if key not in seen:
                        seen.add(key)
                        charges.append({"ts": ts, "amount": amount, "source": "call_record"})
                raw_events = (row.get("evidence") or {}).get("charge_events")
                if isinstance(raw_events, list):
                    for event in raw_events:
                        if isinstance(event, dict) and event.get("amount") is not None:
                            events.append(event)
            count = max(len(charges), len(events))
            if count < min_charges:
                continue

            result.findings.append(
                build_finding(
                    rule=rule, ts=(rows[-1].get("ts") or ""), subject=f"request_id|{request_id}",
                    session_id=session_id, request_id=request_id,
                    searched_scope={"scope": "request_id_group", "session_id": session_id,
                                    "request_id": request_id, "rows": len(rows)},
                    evidence={
                        "declared": {"charge_count": count, "charges": charges,
                                     "charge_events": events or None},
                        "note": "同 request_id 出现多次扣费",
                    },
                    threshold_snapshot=dict(rule.threshold),
                )
            )
        return result

    # ------------------------------------------------------------------ QTA-06
    def _match_baseline(self, agent_id, upstream_provider, family) -> tuple[dict | None, str | None]:
        plans = [plan for plan in (self.config.quota.get("baselines") or []) if isinstance(plan, dict)]
        values = {"agent_id": agent_id, "upstream_provider": upstream_provider, "family": family}
        best: list[dict] = []
        best_spec = -1
        for plan in plans:
            match = plan.get("match") or {}
            if any(match.get(dim) is not None and str(match.get(dim)) != str(values[dim] or "")
                   for dim in BASELINE_DIMS):
                continue
            spec = sum(1 for dim in BASELINE_DIMS if match.get(dim) is not None)
            if spec > best_spec:
                best, best_spec = [plan], spec
            elif spec == best_spec:
                best.append(plan)
        if len(best) > 1:
            return None, "baseline_ambiguous"
        if len(best) == 1:
            return best[0], None
        return None, "baseline_missing"

    def _rate_findings(self, calls: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("QTA-06")
        baseline_k = float(rule.threshold.get("baseline_k", 3))
        min_window_ms = float(rule.threshold.get("min_window_ms", 300000))
        min_coverage = float(rule.threshold.get("min_coverage", 0.8))

        charged = [record for record in calls if record.get("actual_charged") is not None]
        if not charged:
            result.markers.append({"marker": "no_charged_calls", "session_id": session_id,
                                   "detail": "窗口内无扣费调用，不判 QTA-06"})
            return result

        stamps = [value for value in (_ts_ms(record.get("ts")) for record in calls) if value is not None]
        if len(stamps) < 2:
            result.markers.append({"marker": "window_too_short", "session_id": session_id,
                                   "detail": "有效时间戳不足 2 个，无法计算消耗率"})
            return result
        elapsed_ms = max(stamps) - min(stamps)
        if elapsed_ms < min_window_ms:
            result.markers.append({"marker": "window_too_short", "session_id": session_id,
                                   "detail": {"elapsed_ms": elapsed_ms, "min_window_ms": min_window_ms}})
            return result

        total_est = 0.0
        estimable = 0
        for record in charged:
            estimate = self._estimate(record)
            if estimate.resolved and estimate.expected_est is not None:
                total_est += estimate.expected_est
                estimable += 1
        coverage = estimable / len(charged)
        if coverage < min_coverage:
            result.markers.append({"marker": "rate_coverage_low", "session_id": session_id,
                                   "detail": {"coverage": coverage, "min_coverage": min_coverage,
                                              "estimable_calls": estimable, "charged_calls": len(charged)}})
            return result

        agent_id = _single([record.get("agent_id") for record in charged])
        provider = _single([record.get("upstream_provider") for record in charged])
        family = _single([self.resolver.resolve(self._requested_raw(record)[0]).family for record in charged])
        plan, reason = self._match_baseline(agent_id, provider, family)
        if plan is None:
            result.markers.append({"marker": reason or "baseline_missing", "session_id": session_id,
                                   "detail": {"agent_id": agent_id, "upstream_provider": provider,
                                              "family": family}})
            return result

        baseline_cost = plan.get("cost_per_hour")
        try:
            baseline_cost = float(baseline_cost)
        except (TypeError, ValueError):
            result.markers.append({"marker": "baseline_invalid", "session_id": session_id,
                                   "detail": {"plan_id": plan.get("id"), "cost_per_hour": plan.get("cost_per_hour")}})
            return result

        rate = total_est / (elapsed_ms / 3_600_000)
        if rate <= baseline_cost * baseline_k:
            return result

        reported_cost = sum(float(record.get("actual_charged") or 0.0) for record in charged)
        result.findings.append(
            build_finding(
                rule=rule, ts=(calls[-1].get("ts") or ""), subject=f"session|{session_id}",
                session_id=session_id, request_id=None,
                searched_scope={"scope": "session_window", "session_id": session_id,
                                "call_count": len(calls), "charged_calls": len(charged),
                                "elapsed_ms": elapsed_ms},
                evidence={
                    "declared": {"cost_spent_reported": reported_cost, "charged_calls": len(charged)},
                    "independent": {"cost_spent_est": total_est, "estimable_calls": estimable,
                                    "coverage": coverage},
                    "window": {"elapsed_ms": elapsed_ms, "consumption_rate": rate},
                    "baseline": {"plan_id": plan.get("id"), "cost_per_hour": baseline_cost,
                                 "match": {"agent_id": agent_id, "upstream_provider": provider,
                                           "family": family}},
                },
                threshold_snapshot={"baseline_k": baseline_k, "min_window_ms": min_window_ms,
                                    "min_coverage": min_coverage,
                                    "baseline_cost_per_hour": baseline_cost,
                                    "baseline_plan_id": plan.get("id")},
            )
        )
        return result
