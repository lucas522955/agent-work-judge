#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent.py — Agent 运行时拦截点（对齐指令 §2 "Agent 运行时 tool-call 循环"）。

AgentTracer 只做埋点：LLM 调用走代理层同一条记录口径，工具调用与进展事件写入
events.jsonl，并汇入 per-session 聚合。不做任何判定与熔断（那是 W4/W5）。
"""
from __future__ import annotations

from typing import Callable

from .proxy import instrument_call
from .records import PerSessionRecord
from .recorder import Recorder


class AgentTracer:
    def __init__(self, recorder: Recorder, session_id: str, agent_id: str | None = None) -> None:
        self.recorder = recorder
        self.session_id = session_id
        self.agent_id = agent_id
        self.recorder.session(session_id, agent_id)

    def llm_call(self, call: Callable, *, body: dict, **kwargs):
        """包装一次 LLM 调用（口径同代理层）。kwargs 透传给 instrument_call。"""
        kwargs.setdefault("session_id", self.session_id)
        kwargs.setdefault("agent_id", self.agent_id)
        return instrument_call(self.recorder, call, body=body, **kwargs)

    def tool_call(self, name: str, args=None, result=None) -> dict:
        return self.recorder.record_tool(self.session_id, name, args, result, agent_id=self.agent_id)

    def progress(self, kind: str | None = None, detail=None) -> dict:
        return self.recorder.record_progress(self.session_id, kind, detail, agent_id=self.agent_id)

    def snapshot(self, write: bool = True) -> PerSessionRecord:
        return self.recorder.snapshot_session(self.session_id, self.agent_id, write=write)
