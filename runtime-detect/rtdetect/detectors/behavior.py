#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""detectors/behavior.py — BHV-01~05 判定器（重放式，同输入可复算）。

口径（《W4 方案》与核准单）：
  - 输入只有 calls.jsonl / events.jsonl + 当前配置；不读 session.json、不用当前时间、不用内存状态；
  - 窗口末端取最后一条留痕的 ts；整会话重放（本轮不按 session.window_ms 切窗）；
  - 五条规则都需要序列或会话上下文，故只有 evaluate_session，没有逐次入口；
  - 不可判（留痕不全 / 未埋点 / 序列过短 / 间隔不可算）→ 不产 Finding，只出 marker；
  - 只产 Finding，不熔断、不注入 break、不限重试（W5 负责）。
"""
from __future__ import annotations

from datetime import datetime

from ..config import Config
from ..findings import DetectionResult, build_finding
from ..hashing import sha256_bytes
from ..similarity import similarity
from ..store import RecordStore


def _short_hash(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))[:8]


def effective_progress(events: list[dict], *, kinds: tuple[str, ...] = (), dedup: bool = True) -> list[dict]:
    """有效进展：kinds 白名单过滤 + 连续同 (kind, detail_hash) 去重（只计 1 次）。

    注意：BHV-03/04 要求 progress_events == 0，因此任意一条有效进展即可阻断判定；
    去重只保证计数口径不被重复打点抬高，防线是 kinds 白名单。
    """
    allowed = {str(item) for item in kinds}
    result: list[dict] = []
    last_key: tuple | None = None
    for item in events:
        if item.get("type") != "progress":
            continue
        if allowed and str(item.get("kind")) not in allowed:
            continue
        key = (item.get("kind"), item.get("detail_hash"))
        if dedup and key == last_key:
            continue
        last_key = key
        result.append(item)
    return result


def _epoch(ts: str | None) -> float | None:
    """ISO8601（…Z）→ 秒；不可解析 → None。"""
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class BehaviorDetector:
    def __init__(self, config: Config, store: RecordStore) -> None:
        self.config = config
        self.store = store
        self.canary_session_id = config.canary_session_id

    # ------------------------------------------------------------------ 入口
    def evaluate_session(self, session_id: str) -> DetectionResult:
        result = DetectionResult()
        if session_id == self.canary_session_id:
            result.markers.append({"marker": "canary_session_excluded", "session_id": session_id})
            return result
        calls = self.store.read_calls(session_id)
        events = self.store.read_events(session_id)
        result.extend(self._loop_findings(calls, session_id))
        result.extend(self._cycle_findings(events, session_id))
        result.extend(self._idle_findings(calls, events, session_id))
        result.extend(self._retry_findings(calls, session_id))
        return result

    # ------------------------------------------------------------------ BHV-01 自循环
    def _loop_findings(self, calls: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("BHV-01")
        min_repeat = int(rule.threshold.get("min_repeat", 3))
        min_similarity = float(rule.threshold.get("min_similarity", 0.95))
        scope = {"scope": "session_calls", "session_id": session_id, "call_count": len(calls)}

        runs: list[tuple[tuple[str, str], list[dict]]] = []
        current_key: tuple[str, str] | None = None
        current: list[dict] = []
        for record in calls:
            prompt_hash, params_hash = record.get("prompt_hash"), record.get("params_hash")
            if not prompt_hash or not params_hash:
                result.markers.append({
                    "marker": "repeat_key_missing", "session_id": session_id,
                    "request_id": record.get("request_id"),
                    "detail": "prompt_hash / params_hash 为 null，不参与也不打断游程",
                })
                continue
            key = (str(prompt_hash), str(params_hash))
            if key != current_key:
                if current_key is not None and current:
                    runs.append((current_key, current))
                current_key, current = key, []
            current.append(record)
        if current_key is not None and current:
            runs.append((current_key, current))

        for key, records in runs:
            comparable: list[dict] = []
            for record in records:
                shingles = (record.get("evidence") or {}).get("output_shingles")
                if isinstance(shingles, dict) and (shingles.get("fingerprints") or shingles.get("minhash")):
                    comparable.append(record)
                else:
                    result.markers.append({
                        "marker": "output_similarity_unavailable", "session_id": session_id,
                        "request_id": record.get("request_id"),
                        "detail": "无输出指纹（如仅工具调用 / 无文本），不参与也不打断游程",
                    })
            if len(comparable) < min_repeat:
                continue
            pair_scores: list[float] = []
            for left, right in zip(records, records[1:]):     # 严格相邻，不跨不可比调用
                score = similarity((left.get("evidence") or {}).get("output_shingles"),
                                   (right.get("evidence") or {}).get("output_shingles"))
                if score is not None:
                    pair_scores.append(score)
            if not pair_scores:
                result.markers.append({
                    "marker": "output_similarity_truncated", "session_id": session_id,
                    "detail": "指纹被截断或相邻对不可比，不判（防高估误报）",
                })
                continue
            lowest = min(pair_scores)
            if lowest < min_similarity:
                continue
            subject = f"prompt|{key[0]}|{key[1]}"
            result.findings.append(
                build_finding(
                    rule=rule, ts=comparable[-1].get("ts") or "", subject=subject,
                    session_id=session_id, request_id=comparable[-1].get("request_id"),
                    searched_scope={**scope, "run_length": len(records),
                                    "comparable_calls": len(comparable)},
                    evidence={
                        "declared": {"prompt_hash": key[0], "params_hash": key[1],
                                     "request_ids": [item.get("request_id") for item in records][:10]},
                        "independent": {"min_similarity": lowest, "max_similarity": max(pair_scores),
                                        "pairs": len(pair_scores), "method": "char_shingle_jaccard"},
                        "run_length": len(records),
                        "related_rules": ["BHV-02"],
                    },
                    threshold_snapshot=dict(rule.threshold),
                )
            )
        return result

    # ------------------------------------------------------------------ BHV-02 环检测
    def _cycle_findings(self, events: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("BHV-02")
        min_cycles = max(2, int(rule.threshold.get("min_cycles", 2)))
        p1_min_cycles = max(2, int(rule.threshold.get("p1_min_cycles", min_cycles)))
        max_period = max(1, int(rule.threshold.get("max_period", 3)))
        with_result = str((self.config.behavior.get("cycle") or {}).get("state_key") or "tool_args") == "tool_args_result"

        tools = [item for item in events if item.get("type") == "tool"]
        if not tools:
            result.markers.append({"marker": "no_tool_events", "session_id": session_id,
                                   "detail": "无工具事件，环检测不判"})
            return result

        def state_of(item: dict) -> str:
            base = f"{item.get('tool')}|{item.get('args_hash')}"
            return f"{base}|{item.get('result_hash')}" if with_result else base

        states = [state_of(item) for item in tools]
        scope = {"scope": "tool_events", "session_id": session_id, "event_count": len(states)}
        hits: dict[tuple[str, ...], dict] = {}
        for period in range(1, max_period + 1):
            cycles = p1_min_cycles if period == 1 else min_cycles   # 周期 1 单独门槛（降正常重试误报）
            span = period * cycles
            for start in range(0, len(states) - span + 1):
                pattern = tuple(states[start:start + period])
                if all(tuple(states[start + k * period:start + (k + 1) * period]) == pattern
                       for k in range(1, cycles)):
                    if pattern in hits:          # 同模式只留最小周期、最早起点
                        continue
                    hits[pattern] = {"period": period, "start": start, "cycles": cycles}

        for pattern, hit in sorted(hits.items(), key=lambda item: (item[1]["period"], item[1]["start"])):
            period, start = hit["period"], hit["start"]
            involved = tools[start:start + period * hit["cycles"]]
            digest = _short_hash("|".join(pattern))
            subject = f"cycle|p{period}|{digest}"
            result.findings.append(
                build_finding(
                    rule=rule, ts=involved[-1].get("ts") or "", subject=subject,
                    session_id=session_id, request_id=None,
                    searched_scope={**scope, "period": period, "start_index": start,
                                    "cycles": hit["cycles"]},
                    evidence={
                        "declared": {"pattern": list(pattern),
                                     "tools": [item.get("tool") for item in involved],
                                     "args_hashes": [item.get("args_hash") for item in involved],
                                     "result_hashes": [item.get("result_hash") for item in involved]},
                        "independent": {"state_key": "tool_args_result" if with_result else "tool_args",
                                        "cycles": hit["cycles"], "period": period},
                        "related_rules": ["BHV-01"],
                    },
                    threshold_snapshot=dict(rule.threshold),
                )
            )
        return result

    # ------------------------------------------------------------------ BHV-03 / BHV-04
    def _idle_findings(self, calls: list[dict], events: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        tools = [item for item in events if item.get("type") == "tool"]
        progress_events = [item for item in events if item.get("type") == "progress"]
        if not tools and not progress_events:
            result.markers.append({
                "marker": "progress_not_instrumented", "session_id": session_id,
                "detail": "会话无任何 tool / progress 事件，视为未接 AgentTracer，BHV-03/04 不判",
            })
            return result

        kinds = [str(item) for item in ((self.config.behavior.get("progress") or {}).get("kinds") or [])]
        dedup = bool((self.config.behavior.get("progress") or {}).get("dedup", True))
        effective = effective_progress(events, kinds=tuple(kinds), dedup=dedup)

        timestamps = [value for value in (_epoch(item.get("ts")) for item in calls) if value is not None]
        if not timestamps:
            result.markers.append({"marker": "call_ts_unavailable", "session_id": session_id,
                                   "detail": "调用 ts 不可解析，BHV-03 不判"})
            return result
        last_call_ts = max(timestamps)
        first_call_ts = min(timestamps)
        progress_ts = [value for value in (_epoch(item.get("ts")) for item in effective) if value is not None]
        idle_from = max(progress_ts) if progress_ts else first_call_ts
        idle_ms = max(0, int((last_call_ts - idle_from) * 1000))

        scope = {"scope": "session", "session_id": session_id, "call_count": len(calls),
                 "progress_events": len(effective), "idle_elapsed_ms": idle_ms}
        if effective:
            return result                      # 有有效进展 → BHV-03/04 都不成立

        rule3 = self.config.rule("BHV-03")
        idle_threshold = int(rule3.threshold.get("idle_ms", 120000))
        min_calls = int(rule3.threshold.get("min_calls", 5))
        if idle_ms >= idle_threshold and len(calls) >= min_calls:
            result.findings.append(
                build_finding(
                    rule=rule3, ts=calls[-1].get("ts") or "", subject=f"session|{session_id}",
                    session_id=session_id, request_id=None, searched_scope=scope,
                    evidence={
                        "declared": {"call_count": len(calls), "progress_events": 0,
                                     "raw_progress_events": len(progress_events)},
                        "independent": {"idle_elapsed_ms": idle_ms,
                                        "window": {"first_call_ts": calls[0].get("ts"),
                                                   "last_call_ts": calls[-1].get("ts")}},
                        "related_rules": ["BHV-04"],
                    },
                    threshold_snapshot=dict(rule3.threshold),
                )
            )

        rule4 = self.config.rule("BHV-04")
        min_tokens = int(rule4.threshold.get("min_tokens", 50000))
        basis = str(rule4.threshold.get("token_basis") or "est")
        est_total, est_calls = 0, 0
        reported_total, reported_calls = 0, 0
        for record in calls:
            est_prompt, est_completion = record.get("est_prompt_tokens"), record.get("est_completion_tokens")
            info = (record.get("evidence") or {}).get("tokenizer") or {}
            if (est_prompt is not None and est_completion is not None
                    and not info.get("approximate") and not info.get("unavailable")):
                est_total += int(est_prompt) + int(est_completion)
                est_calls += 1
            total = record.get("total_tokens")
            if total is None:
                prompt_tokens, completion_tokens = record.get("prompt_tokens"), record.get("completion_tokens")
                if prompt_tokens is not None and completion_tokens is not None:
                    total = int(prompt_tokens) + int(completion_tokens)
            if total is not None:
                reported_total += int(total)
                reported_calls += 1

        est_complete = est_calls == len(calls) and est_calls > 0
        use_est = basis == "est" and est_complete
        tokens = est_total if use_est else reported_total
        if tokens <= 0 and reported_calls == 0:
            result.markers.append({"marker": "tokens_unavailable", "session_id": session_id,
                                   "detail": "自报与独立估算 token 均不可用，BHV-04 不判"})
            return result
        if tokens < min_tokens:
            return result

        downgraded = None if use_est else rule4.level
        result.findings.append(
            build_finding(
                rule=rule4, ts=calls[-1].get("ts") or "", subject=f"session|{session_id}",
                session_id=session_id, request_id=None, searched_scope=scope,
                evidence={
                    "declared": {"reported_tokens": reported_total, "reported_calls": reported_calls},
                    "independent": {"estimated_tokens": est_total, "estimated_calls": est_calls,
                                    "token_basis": "est" if use_est else "reported",
                                    "basis_self_reported": not use_est},
                    "progress_events": 0,
                    "related_rules": ["BHV-03", "QTA-06"],
                },
                threshold_snapshot=dict(rule4.threshold), downgraded_from=downgraded,
            )
        )
        return result

    # ------------------------------------------------------------------ BHV-05 重试风暴
    def _retry_findings(self, calls: list[dict], session_id: str) -> DetectionResult:
        result = DetectionResult()
        rule = self.config.rule("BHV-05")
        min_repeat = int(rule.threshold.get("min_repeat", 5))
        min_spread = float(rule.threshold.get("min_backoff_spread", 2.0))
        scope = {"scope": "session_calls", "session_id": session_id, "call_count": len(calls)}

        runs: list[tuple[str, list[dict]]] = []
        current_code: str | None = None
        current: list[dict] = []
        for record in calls:
            code = record.get("error_code")
            if not code or code != current_code:
                if current_code is not None and current:
                    runs.append((current_code, current))
                current_code, current = (str(code) if code else None), []
            if code:
                current.append(record)
        if current_code is not None and current:
            runs.append((current_code, current))

        for code, records in runs:
            if len(records) < min_repeat:
                continue
            stamps = [_epoch(item.get("ts")) for item in records]
            if any(value is None for value in stamps):
                result.markers.append({"marker": "retry_interval_unavailable", "session_id": session_id,
                                       "detail": f"error_code={code} 的 ts 不可解析，不判"})
                continue
            intervals = [int((stamps[i + 1] - stamps[i]) * 1000) for i in range(len(stamps) - 1)]
            if min(intervals) <= 0:
                result.markers.append({"marker": "retry_interval_unavailable", "session_id": session_id,
                                       "detail": f"error_code={code} 存在同毫秒重试，间隔不可算，不判"})
                continue
            spread = max(intervals) / min(intervals)
            if spread >= min_spread:
                continue                     # 有退避 → 不判
            result.findings.append(
                build_finding(
                    rule=rule, ts=records[-1].get("ts") or "", subject=f"error|{code}",
                    session_id=session_id, request_id=records[-1].get("request_id"),
                    searched_scope={**scope, "error_code": code, "run_length": len(records)},
                    evidence={
                        "declared": {"error_code": code, "statuses": [item.get("status") for item in records][:10],
                                     "request_ids": [item.get("request_id") for item in records][:10]},
                        "independent": {"intervals_ms": intervals, "spread": spread,
                                        "backoff_detected": False},
                        "related_rules": ["BHV-01"],
                    },
                    threshold_snapshot=dict(rule.threshold),
                )
            )
        return result
