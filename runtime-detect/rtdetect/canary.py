#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""canary.py — 能力 canary 探针（只用公开可观测信号，不逆向蒸馏）。

口径（对齐《W2 方案》§3 与核准单）：
  - 断言集按 requested 族选取；通过率 = 通过数 / 适用探针数；
  - 探针走 W1 的 instrument_call，落独立会话 __canary__，不混入用户聚合；
  - 每 (origin_session_id, subject) 至多复核一次；subject = (requested 族, route, upstream, served_model)；
  - 探针"断言失败"是有效证据（拉低通过率）；"执行失败"是证据不全（套件 incomplete）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from .config import Config
from .proxy import instrument_call
from .recorder import Recorder


@dataclass
class ProbeResult:
    probe_id: str
    signal: str
    applicable: bool
    executed: bool
    passed: bool | None
    expected: dict
    observed: dict
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "probe_id": self.probe_id,
            "signal": self.signal,
            "applicable": self.applicable,
            "executed": self.executed,
            "passed": self.passed,
            "expected": self.expected,
            "observed": self.observed,
            "error": self.error,
        }


@dataclass
class SuiteResult:
    subject: dict
    origin_session_id: str
    origin_request_id: str | None
    probes: list[ProbeResult] = field(default_factory=list)
    ts: str | None = None

    @property
    def applicable(self) -> list[ProbeResult]:
        return [item for item in self.probes if item.applicable]

    @property
    def executed(self) -> list[ProbeResult]:
        return [item for item in self.applicable if item.executed]

    @property
    def complete(self) -> bool:
        applicable = self.applicable
        return bool(applicable) and len(self.executed) == len(applicable)

    @property
    def pass_rate(self) -> float | None:
        applicable = self.applicable
        if not applicable:
            return None
        return sum(1 for item in applicable if item.passed is True) / len(applicable)

    def to_dict(self) -> dict:
        return {
            "subject": self.subject,
            "origin_session_id": self.origin_session_id,
            "origin_request_id": self.origin_request_id,
            "ts": self.ts,
            "probes": [item.to_dict() for item in self.probes],
            "complete": self.complete,
            "pass_rate": self.pass_rate,
        }


def subject_key(subject: dict) -> str:
    """subject 身份键（核准裁定：四个分量任一变化即新 subject）。"""
    return "|".join(
        [
            str(subject.get("requested_family") or ""),
            str(subject.get("route") or ""),
            str(subject.get("upstream_provider") or ""),
            str(subject.get("served_model") or ""),
        ]
    )


PROBE_STATUSES = ("enabled", "disabled", "unimplemented")


def probe_status(probe: dict) -> str:
    """探针状态：显式 status 优先；缺省回落到 enabled 布尔位（兼容历史配置）。"""
    status = probe.get("status")
    if status in PROBE_STATUSES:
        return str(status)
    return "enabled" if probe.get("enabled", True) else "disabled"


def _ts_seconds(value) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class CanaryRunner:
    def __init__(self, config: Config, recorder: Recorder, call: Callable) -> None:
        self.config = config
        self.recorder = recorder
        self.call = call
        self.session_id = config.canary_session_id
        self.agent_id = config.canary_agent_id
        self.max_tokens = int(config.canary.get("max_tokens", 16))
        self.probes = list(config.canary.get("probes") or [])
        self._seq = len(self.recorder.store.read_calls(self.session_id))

    # ------------------------------------------------------------------ 选择
    def applicable_probes(self, family: str | None) -> list[dict]:
        return [
            probe
            for probe in self.probes
            if probe_status(probe) == "enabled" and family in (probe.get("families") or [])
        ]

    def reviewed_keys(self, origin_session_id: str) -> set[str]:
        """从 __canary__ 会话记录读出已复核的 subject（重放可复算）。"""
        keys: set[str] = set()
        for row in self.recorder.store.read_calls(self.session_id):
            canary = (row.get("fingerprint") or {}).get("canary") or {}
            if canary.get("origin_session_id") != origin_session_id:
                continue
            subject = canary.get("subject")
            if isinstance(subject, dict):
                keys.add(subject_key(subject))
        return keys

    def needs_review(self, origin_session_id: str, subject: dict) -> bool:
        return subject_key(subject) not in self.reviewed_keys(origin_session_id)

    # ------------------------------------------------------------------ 配额
    def quota_limits(self) -> dict:
        limits = self.config.canary.get("quota") or {}
        return dict(limits) if isinstance(limits, dict) else {}

    def quota_state(self) -> dict:
        """从 __canary__ 落盘记录重放配额用量（可复算，不依赖内存）。"""
        now = self.recorder.clock()
        calls = 0
        calls_last_hour = 0
        cost = 0.0
        for row in self.recorder.store.read_calls(self.session_id):
            canary = (row.get("fingerprint") or {}).get("canary") or {}
            if not canary.get("executed"):
                continue  # 被配额拦下的记录不计入用量
            calls += 1
            amount = row.get("actual_charged")
            if amount is None:
                amount = row.get("expected_cost")
            if amount is not None:
                cost += float(amount)
            stamp = _ts_seconds(row.get("ts"))
            if stamp is not None and now - stamp <= 3600:
                calls_last_hour += 1
        return {"calls": calls, "cost": cost, "calls_last_hour": calls_last_hour}

    def quota_exceeded(self) -> str | None:
        """返回超限的限额键名；未超限返回 None。"""
        limits = self.quota_limits()
        if not limits:
            return None
        state = self.quota_state()
        for key, field_name in (
            ("max_calls_per_session", "calls"),
            ("max_cost_per_session", "cost"),
            ("max_calls_per_hour", "calls_last_hour"),
        ):
            limit = limits.get(key)
            if limit is None:
                continue
            if state[field_name] >= float(limit):
                return key
        return None

    # ------------------------------------------------------------------ 执行
    def run_suite(
        self,
        subject: dict,
        origin_session_id: str,
        origin_request_id: str | None = None,
    ) -> SuiteResult:
        exceeded = self.quota_exceeded()
        if exceeded is not None:
            return self._blocked_suite(subject, origin_session_id, origin_request_id, exceeded)
        result = SuiteResult(subject=subject, origin_session_id=origin_session_id, origin_request_id=origin_request_id)
        for probe in self.applicable_probes(subject.get("requested_family")):
            result.probes.append(self._run_probe(probe, subject, origin_session_id, origin_request_id))
        return result

    def _blocked_suite(
        self,
        subject: dict,
        origin_session_id: str,
        origin_request_id: str | None,
        reason: str,
    ) -> SuiteResult:
        """配额超限：探针不执行（不烧额度、不阻断用户流量），但仍落记录供 MDL-03 降级。"""
        result = SuiteResult(subject=subject, origin_session_id=origin_session_id, origin_request_id=origin_request_id)
        for probe in self.applicable_probes(subject.get("requested_family")):
            probe_id = str(probe.get("id"))
            signal = str(probe.get("signal"))
            self._seq += 1
            self.recorder.record_canary_block(
                request_id=f"canary-{probe_id}-{self._seq}",
                subject=subject,
                origin_session_id=origin_session_id,
                origin_request_id=origin_request_id,
                probe_id=probe_id,
                signal=signal,
                reason=reason,
            )
            result.probes.append(
                ProbeResult(probe_id, signal, True, False, None, {}, {}, f"quota_exceeded:{reason}")
            )
        return result

    def _run_probe(self, probe: dict, subject: dict, origin_session_id: str, origin_request_id: str | None) -> ProbeResult:
        probe_id = str(probe.get("id"))
        body = self._build_body(probe, subject)
        self._seq += 1
        captured: dict = {}

        def wrapped(payload: dict) -> dict:
            error: str | None = None
            try:
                envelope = self.call(payload)
            except Exception as exc:  # 探针执行失败 → 证据不全，不吞掉原因
                envelope = {"status": None, "body": {}, "error_code": type(exc).__name__}
                error = f"{type(exc).__name__}: {exc}"
            result = self._evaluate(probe, envelope, error, subject)
            captured["result"] = result
            enriched = dict(envelope)
            enriched["canary"] = {
                "probe_id": probe_id,
                "signal": probe.get("signal"),
                "subject": subject,
                "origin_session_id": origin_session_id,
                "origin_request_id": origin_request_id,
                "applicable": True,
                "executed": result.executed,
                "passed": result.passed,
                "expected": result.expected,
                "observed": result.observed,
                "error": result.error,
            }
            return enriched

        try:
            instrument_call(
                self.recorder,
                wrapped,
                body=body,
                session_id=self.session_id,
                agent_id=self.agent_id,
                request_id=f"canary-{probe_id}-{self._seq}",
                route=subject.get("route"),
                upstream_provider=subject.get("upstream_provider"),
            )
        except Exception as exc:  # 探针链路异常 → 证据不全，交由上层降级
            return ProbeResult(probe_id, str(probe.get("signal")), True, False, None, {}, {},
                               f"{type(exc).__name__}: {exc}")
        result = captured.get("result")
        if result is None:
            return ProbeResult(probe_id, str(probe.get("signal")), True, False, None, {}, {}, "no_result")
        return result

    def _build_body(self, probe: dict, subject: dict) -> dict:
        signal = str(probe.get("signal"))
        body = {
            "model": subject.get("requested_model_raw") or subject.get("requested_family"),
            "messages": [{"role": "user", "content": str(probe.get("text") or "ping")}],
            "max_tokens": self.max_tokens,
        }
        if signal == "logprobs":
            body["logprobs"] = True
        elif signal == "json_object":
            body["response_format"] = {"type": "json_object"}
            body["messages"] = [{"role": "user", "content": '只返回 JSON：{"ok": true}'}]
        elif signal == "tool_call":
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": "canary_noop",
                        "description": "canary 探针，无副作用",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            ]
            body["tool_choice"] = "auto"
            body["messages"] = [{"role": "user", "content": "调用 canary_noop 工具"}]
        elif signal == "context_limit":
            body["messages"] = [{"role": "user", "content": "x" * 1000}]
        return body

    # ------------------------------------------------------------------ 评估
    def _evaluate(self, probe: dict, envelope, error: str | None, subject: dict) -> ProbeResult:
        probe_id = str(probe.get("id"))
        signal = str(probe.get("signal"))
        envelope = envelope if isinstance(envelope, dict) else {}
        body = envelope.get("body") if isinstance(envelope.get("body"), dict) else {}
        status = envelope.get("status")

        if signal == "context_limit":  # W2 未实现：声明保留、默认关闭
            return ProbeResult(probe_id, signal, True, False, None, {"context_limit": "declared"}, {}, "not_implemented")

        if error or not (isinstance(status, int) and 200 <= status < 300):
            return ProbeResult(
                probe_id, signal, True, False, None,
                {"status": "2xx"}, {"status": status},
                error or f"status={status}",
            )

        choices = body.get("choices") or []
        first = choices[0] if choices and isinstance(choices[0], dict) else {}
        message = first.get("message") if isinstance(first.get("message"), dict) else {}

        if signal == "logprobs":
            observed = {"logprobs_available": first.get("logprobs") is not None}
            return ProbeResult(probe_id, signal, True, True, observed["logprobs_available"],
                               {"logprobs": "available"}, observed)

        if signal == "system_fingerprint":
            value = body.get("system_fingerprint")
            return ProbeResult(probe_id, signal, True, True, value is not None,
                               {"system_fingerprint": "present"}, {"system_fingerprint": value})

        if signal == "token_fingerprint":
            family = subject.get("requested_family")
            expect = (probe.get("expect") or {}).get(family) or {}
            usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
            observed = {"prompt_tokens": usage.get("prompt_tokens")}
            if not expect:
                return ProbeResult(probe_id, signal, True, False, None, {"expect": "未配置"}, observed,
                                   "expect_missing")
            tokens = expect.get("tokens")
            tol = expect.get("tol", 0)
            passed = isinstance(observed["prompt_tokens"], int) and abs(observed["prompt_tokens"] - tokens) <= tol
            return ProbeResult(probe_id, signal, True, True, passed,
                               {"tokens": tokens, "tol": tol}, observed)

        if signal == "json_object":
            content = message.get("content")
            valid = False
            if isinstance(content, str):
                try:
                    json.loads(content)
                    valid = True
                except ValueError:
                    valid = False
            return ProbeResult(probe_id, signal, True, True, valid, {"json": True},
                               {"content": content, "json_valid": valid})

        if signal == "tool_call":
            calls = message.get("tool_calls") or []
            return ProbeResult(probe_id, signal, True, True, bool(calls), {"tool_calls": "present"},
                               {"tool_calls": len(calls) if isinstance(calls, list) else 0})

        return ProbeResult(probe_id, signal, True, False, None, {"signal": signal}, {}, "unknown_signal")
