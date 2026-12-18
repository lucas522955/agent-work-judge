#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""notifiers.py — 开箱即用的告警投递通道（AlertDispatcher）。

把 W5 AlertRouter.route(events) 的通道决策（log / notify / pager）接到真实投递：
  - JsonlLogNotifier：线程安全、恒定 LF 的结构化日志落盘
  - WebhookNotifier：支持 generic / slack / feishu / dingtalk 载荷格式（仅标准库 urllib.request）
  - CallbackNotifier：自定义 Python 回调
  - AlertDispatcher：按通道分发，单通道异常 fail-open 记录 DeliveryResult，绝不阻断业务主流程
"""
from __future__ import annotations

import json
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class DeliveryResult:
    channel: str
    event_id: str
    ok: bool
    status_code: int | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "channel": self.channel,
            "event_id": self.event_id,
            "ok": self.ok,
            "status_code": self.status_code,
            "error": self.error,
        }


def format_webhook_payload(event: dict, fmt: str = "generic") -> dict:
    """将告警 event 格式化为常见 IM / Webhook 载荷。"""
    rule_id = event.get("rule_id")
    level = event.get("level")
    sid = event.get("session_id")
    eid = event.get("event_id")
    summary = f"[{level}] {rule_id} | session={sid} | event={eid}"

    if fmt == "slack":
        return {"text": summary, "attachments": [{"color": "#d32f2f" if level == "CRITICAL" else "#f57c00", "text": json.dumps(event, ensure_ascii=False)}]}
    if fmt == "feishu":
        return {"msg_type": "text", "content": {"text": summary}}
    if fmt == "dingtalk":
        return {"msgtype": "text", "text": {"content": summary}}
    return {"summary": summary, "event": event}


class JsonlLogNotifier:
    """结构化 JSONL 日志投递器（恒定 LF，线程安全）。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def send(self, event: dict, channel: str = "log") -> DeliveryResult:
        try:
            line = (json.dumps({"channel": channel, "event": event}, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("ab") as fh:
                    fh.write(line)
            return DeliveryResult(channel=channel, event_id=str(event.get("event_id") or ""), ok=True, status_code=200)
        except Exception as exc:
            return DeliveryResult(channel=channel, event_id=str(event.get("event_id") or ""), ok=False, error=str(exc))


class WebhookNotifier:
    """HTTP JSON Webhook 投递器（标准库 urllib.request，支持注入 transport 离线单测）。"""

    def __init__(
        self,
        url: str,
        *,
        fmt: str = "generic",
        timeout: float = 5.0,
        headers: dict[str, str] | None = None,
        transport: Callable[[str, bytes, dict[str, str]], int] | None = None,
    ) -> None:
        if fmt not in ("generic", "slack", "feishu", "dingtalk"):
            raise ValueError(f"不支持的 Webhook 格式：{fmt!r}")
        self.url = str(url)
        self.fmt = fmt
        self.timeout = float(timeout)
        self.headers = {"Content-Type": "application/json", **dict(headers or {})}
        self._transport = transport

    def send(self, event: dict, channel: str = "notify") -> DeliveryResult:
        eid = str(event.get("event_id") or "")
        payload = json.dumps(format_webhook_payload(event, self.fmt), ensure_ascii=False).encode("utf-8")
        try:
            if self._transport is not None:
                code = int(self._transport(self.url, payload, dict(self.headers)))
            else:
                req = urllib.request.Request(self.url, data=payload, headers=self.headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    code = int(getattr(resp, "status", 200))
            return DeliveryResult(channel=channel, event_id=eid, ok=200 <= code < 300, status_code=code)
        except Exception as exc:
            return DeliveryResult(channel=channel, event_id=eid, ok=False, error=f"{type(exc).__name__}: {exc}")


class CallbackNotifier:
    """自定义 Python 回调投递器。"""

    def __init__(self, callback: Callable[[dict, str], None]) -> None:
        self.callback = callback

    def send(self, event: dict, channel: str = "notify") -> DeliveryResult:
        eid = str(event.get("event_id") or "")
        try:
            self.callback(event, channel)
            return DeliveryResult(channel=channel, event_id=eid, ok=True, status_code=200)
        except Exception as exc:
            return DeliveryResult(channel=channel, event_id=eid, ok=False, error=f"{type(exc).__name__}: {exc}")


class AlertDispatcher:
    """按路由通道分发 AlertRouter.route() 产出的告警，fail-open 记录每条投递结果。"""

    def __init__(self) -> None:
        self._channels: dict[str, list] = {}

    def register(self, channel: str, notifier) -> None:
        self._channels.setdefault(str(channel), []).append(notifier)

    def dispatch(self, routed: dict, events_by_id: dict[str, dict] | None = None) -> list[DeliveryResult]:
        results: list[DeliveryResult] = []
        lookup = events_by_id or {}
        for item in routed.get("dispatched") or []:
            eid = str(item.get("event_id") or "")
            event = lookup.get(eid) or item
            for channel in item.get("channels") or []:
                for notifier in self._channels.get(channel) or []:
                    results.append(notifier.send(event, channel=channel))
        return results
