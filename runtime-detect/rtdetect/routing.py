#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""routing.py — W5：分级告警路由与限流（指令 §4）。

分级口径（配置可改，但校验不放宽闸门）：
    WARN     仅日志
    HIGH     即时通知 + 限流
    CRITICAL 强通知 + 挂起 + human_review_required=true（不限流，必须送达）

可复算：`route()` 是纯函数——限流依据调用方传入的 history（已通知的 (dedup_key, ts) 列表），
不在对象内累积状态；同输入（events + history）两次结果逐键一致。
被限流的通知不丢弃：仍落日志通道，并在 SuppressionRegistry 显式登记理由（对齐 AWJ H13）。
"""
from __future__ import annotations

from datetime import datetime

from .config import LEVELS, Config
from .events import SuppressionRegistry

DEFAULT_ROUTING = {
    "INFO": ("log",),
    "WARN": ("log",),
    "HIGH": ("log", "notify"),
    "CRITICAL": ("log", "notify", "pager"),
}


def _ts_ms(text: str | None) -> int | None:
    if not text:
        return None
    try:
        return int(datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


class AlertRouter:
    def __init__(self, config: Config, registry: SuppressionRegistry | None = None) -> None:
        self.config = config
        self.registry = registry if registry is not None else SuppressionRegistry()
        routing = config.alert_routing or {}
        self.routing = {level: tuple(routing.get(level) or DEFAULT_ROUTING[level]) for level in LEVELS}
        rate = config.alert_rate_limit or {}
        self.rate_enabled = bool(rate.get("enabled", True))
        self.max_per_key = int(rate.get("max_per_key", 3))
        self.window_ms = int(rate.get("window_ms", 300000))
        self.exempt = {str(item) for item in (rate.get("exempt_levels") or ["CRITICAL"])}

    # ------------------------------------------------------------------ 路由
    def route(self, events: list[dict], history: list[tuple[str, int]] | None = None) -> dict:
        """返回 {"dispatched": [...], "suppressed": [...], "suspend_sessions": [...]}。

        history: 已通知记录 [(dedup_key, ts_ms)]，用于限流窗口判定（纯函数，可复算）。
        """
        seen = list(history or [])
        dispatched: list[dict] = []
        suppressed: list[dict] = []
        suspend: list[str] = []

        for event in events:
            level = event["level"]
            channels = list(self.routing[level])
            key = event["dedup_key"]
            ts_ms = _ts_ms(event.get("ts"))
            limited = False
            if self.rate_enabled and level not in self.exempt and "notify" in channels:
                limited = self._over_limit(key, ts_ms, seen)
            if limited:
                channels = [item for item in channels if item != "notify"]
                entry = self.registry.record(
                    kind="rate_limited", scope="alert", key=key,
                    reason=f"同 dedup_key 在 {self.window_ms}ms 内已通知 {self.max_per_key} 次，降为仅日志",
                    level=level, ts=event.get("ts"))
                event["suppression"] = list(event.get("suppression") or []) + [entry]
                suppressed.append({"event_id": event["event_id"], "dedup_key": key,
                                   "reason": entry["reason"]})
            else:
                if "notify" in channels and ts_ms is not None:
                    seen.append((key, ts_ms))
            if level == "CRITICAL":
                if event.get("session_id") and event["session_id"] not in suspend:
                    suspend.append(event["session_id"])
                event["human_review_required"] = True
            dispatched.append({
                "event_id": event["event_id"],
                "rule_id": event["rule_id"],
                "level": level,
                "dedup_key": key,
                "root_cause_id": event["root_cause_id"],
                "channels": channels,
                "rate_limited": limited,
                "human_review_required": bool(event["human_review_required"]),
                "suspend_session": event["session_id"] if level == "CRITICAL" else None,
            })
        return {"dispatched": dispatched, "suppressed": suppressed, "suspend_sessions": suspend}

    def _over_limit(self, key: str, ts_ms: int | None, seen: list[tuple[str, int]]) -> bool:
        if ts_ms is None:          # ts 不可解析 → 不限流（宁可多通知，不静默吞）
            return False
        hits = [item for item in seen
                if item[0] == key and 0 <= ts_ms - item[1] < self.window_ms]
        return len(hits) >= self.max_per_key
