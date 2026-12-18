#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""enforcement.py — 开箱即用的生产级运行时执行护栏（RuntimeGuard）。

为 W5 ActionEngine 提供全部 17 个 ACTION_NAMES 的线程安全默认实现，支持：
  - 会话隔离（quarantine_session）、路由阻断（block_route）、工具阻断（block_tool）
  - 带冷却窗口的熔断器（circuit_break / cooldown）
  - 令牌桶限流器（throttle）
  - 敏感凭据实时脱敏（redact_secret）
  - 重试挂起、计费冻结、预算终止与工单/人工复核落盘

一行接入：
    guard = RuntimeGuard(ticket_path="runs/tickets.jsonl")
    guard.install(action_engine)   # 注册全部 17 个动作钩子，可直接启用 enforce=True
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .actions import ACTION_NAMES, ActionEngine
from .security_scan import _SECRET_PATTERNS, _redact


@dataclass(frozen=True)
class GuardVerdict:
    allowed: bool
    reason: str | None = None
    retry_after_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "retry_after_ms": self.retry_after_ms,
        }


class TokenBucket:
    """线程安全令牌桶（支持注入 clock 以便确定性测试）。"""

    def __init__(
        self,
        *,
        capacity: float = 2.0,
        refill_per_sec: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = float(capacity)
        self.refill_per_sec = float(refill_per_sec)
        self.clock = clock
        self._tokens = float(capacity)
        self._last = clock()
        self._lock = threading.Lock()

    def allow(self, cost: float = 1.0) -> tuple[bool, int]:
        """返回 (是否放行, 若被限流建议等待的毫秒数)。"""
        with self._lock:
            now = self.clock()
            elapsed = max(0.0, now - self._last)
            self._last = now
            self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_per_sec)
            if self._tokens >= cost:
                self._tokens -= cost
                return True, 0
            deficit = cost - self._tokens
            wait_ms = int((deficit / self.refill_per_sec) * 1000) if self.refill_per_sec > 0 else 60000
            return False, max(1, wait_ms)


def redact_secrets_in_text(text: str) -> tuple[str, int]:
    """实时脱敏文本中的高置信度敏感凭据，返回 (脱敏文本, 替换次数)。"""
    if not text:
        return text, 0
    count = 0
    out = text
    for kind, pattern in _SECRET_PATTERNS:
        def _repl(match, k=kind) -> str:
            nonlocal count
            count += 1
            return f"[REDACTED:{k}:{_redact(match.group(0))}]"
        out = pattern.sub(_repl, out)
    return out, count


class RuntimeGuard:
    """生产级动作执行护栏：维护会话熔断、限流、隔离、脱敏与工单落盘状态。"""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        throttle_capacity: float = 2.0,
        throttle_refill_per_sec: float = 0.5,
        ticket_path: str | Path | None = None,
    ) -> None:
        self.clock = clock
        self.throttle_capacity = float(throttle_capacity)
        self.throttle_refill_per_sec = float(throttle_refill_per_sec)
        self.ticket_path = Path(ticket_path) if ticket_path is not None else None
        self._lock = threading.Lock()

        self.quarantined_sessions: set[str] = set()
        self.blocked_routes: set[str] = set()
        self.blocked_tools: dict[str, set[str]] = {}          # session_id -> set[tool_name | "*"]
        self.circuit_open_until: dict[str, float] = {}        # session_id -> monotonic deadline
        self.throttlers: dict[str, TokenBucket] = {}          # session_id -> TokenBucket
        self.retry_suspended: set[str] = set()
        self.billing_frozen: set[str] = set()
        self.terminated_sessions: set[str] = set()
        self.redaction_sessions: set[str] = set()
        self.backoff_sessions: set[str] = set()
        self.tickets: list[dict] = []

    def install(self, engine: ActionEngine) -> None:
        """一键向 ActionEngine 注册全部 17 个动作钩子（满足 fail-closed 要求）。"""
        handlers = {
            "block_route": self._on_block_route,
            "suspend_retry": self._on_suspend_retry,
            "reconcile_ticket": self._on_ticket,
            "freeze_billing": self._on_freeze_billing,
            "reconcile_register": self._on_ticket,
            "circuit_break": self._on_circuit_break,
            "progress_checkpoint": self._on_ticket,
            "limit_retry": self._on_suspend_retry,
            "budget_terminate": self._on_terminate,
            "cooldown": self._on_circuit_break,
            "force_backoff": self._on_force_backoff,
            "terminate_after_k": self._on_terminate,
            "throttle": self._on_throttle,
            "human_review": self._on_ticket,
            "block_tool": self._on_block_tool,
            "redact_secret": self._on_redact_secret,
            "quarantine_session": self._on_quarantine_session,
        }
        for name in ACTION_NAMES:
            engine.register(name, handlers[name])

    # ------------------------------------------------------------------ 钩子实现
    @staticmethod
    def _sid(decision: dict) -> str:
        return str(decision.get("session_id") or "default")

    def _on_block_route(self, decision: dict) -> None:
        with self._lock:
            self.blocked_routes.add(self._sid(decision))

    def _on_quarantine_session(self, decision: dict) -> None:
        with self._lock:
            self.quarantined_sessions.add(self._sid(decision))

    def _on_block_tool(self, decision: dict) -> None:
        with self._lock:
            self.blocked_tools.setdefault(self._sid(decision), set()).add("*")

    def _on_circuit_break(self, decision: dict) -> None:
        cooldown_ms = int((decision.get("params") or {}).get("cooldown_ms", 60000))
        deadline = self.clock() + max(0, cooldown_ms) / 1000.0
        with self._lock:
            sid = self._sid(decision)
            self.circuit_open_until[sid] = max(self.circuit_open_until.get(sid, 0.0), deadline)

    def _on_throttle(self, decision: dict) -> None:
        with self._lock:
            sid = self._sid(decision)
            if sid not in self.throttlers:
                self.throttlers[sid] = TokenBucket(
                    capacity=self.throttle_capacity,
                    refill_per_sec=self.throttle_refill_per_sec,
                    clock=self.clock,
                )

    def _on_suspend_retry(self, decision: dict) -> None:
        with self._lock:
            self.retry_suspended.add(self._sid(decision))

    def _on_freeze_billing(self, decision: dict) -> None:
        with self._lock:
            self.billing_frozen.add(self._sid(decision))

    def _on_terminate(self, decision: dict) -> None:
        with self._lock:
            self.terminated_sessions.add(self._sid(decision))

    def _on_redact_secret(self, decision: dict) -> None:
        with self._lock:
            self.redaction_sessions.add(self._sid(decision))

    def _on_force_backoff(self, decision: dict) -> None:
        with self._lock:
            self.backoff_sessions.add(self._sid(decision))

    def _on_ticket(self, decision: dict) -> None:
        record = {
            "event_id": decision.get("event_id"),
            "rule_id": decision.get("rule_id"),
            "level": decision.get("level"),
            "session_id": decision.get("session_id"),
            "actions": list(decision.get("actions") or []),
        }
        with self._lock:
            self.tickets.append(record)
            if self.ticket_path is not None:
                self.ticket_path.parent.mkdir(parents=True, exist_ok=True)
                line = (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
                with self.ticket_path.open("ab") as fh:
                    fh.write(line)

    # ------------------------------------------------------------------ 运行时闸门查询
    def check_request(self, session_id: str) -> GuardVerdict:
        """放行检查：代理/Agent 发起 LLM 调用前调用。"""
        with self._lock:
            if session_id in self.quarantined_sessions:
                return GuardVerdict(False, "quarantine_session")
            if session_id in self.terminated_sessions:
                return GuardVerdict(False, "session_terminated")
            if session_id in self.blocked_routes:
                return GuardVerdict(False, "block_route")
            deadline = self.circuit_open_until.get(session_id)
            if deadline is not None:
                remaining = deadline - self.clock()
                if remaining > 0:
                    return GuardVerdict(False, "circuit_break", retry_after_ms=int(remaining * 1000) + 1)
                self.circuit_open_until.pop(session_id, None)
            bucket = self.throttlers.get(session_id)
        if bucket is not None:
            ok, wait_ms = bucket.allow(1.0)
            if not ok:
                return GuardVerdict(False, "throttled", retry_after_ms=wait_ms)
        return GuardVerdict(True)

    def check_tool(self, session_id: str, tool_name: str) -> GuardVerdict:
        """放行检查：Agent 执行工具调用前调用。"""
        with self._lock:
            if session_id in self.quarantined_sessions:
                return GuardVerdict(False, "quarantine_session")
            if session_id in self.terminated_sessions:
                return GuardVerdict(False, "session_terminated")
            blocked = self.blocked_tools.get(session_id)
            if blocked and ("*" in blocked or tool_name in blocked):
                return GuardVerdict(False, "block_tool")
            deadline = self.circuit_open_until.get(session_id)
            if deadline is not None and deadline > self.clock():
                return GuardVerdict(False, "circuit_break", retry_after_ms=int((deadline - self.clock()) * 1000) + 1)
        return GuardVerdict(True)

    def sanitize_text(self, session_id: str, text: str, *, force: bool = False) -> tuple[str, int]:
        """当会话开启 redact_secret（或 force=True）时实时脱敏文本中的凭据。"""
        with self._lock:
            active = force or (session_id in self.redaction_sessions)
        if not active:
            return text, 0
        return redact_secrets_in_text(text)
