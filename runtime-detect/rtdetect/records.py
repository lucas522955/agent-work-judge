#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""records.py — per-call / per-session 记录结构（字段对齐指令 §2）。

约定：
  - 未知值一律为 None（显式 null），不编造、不省略字段——留痕不全由下游判定降级；
  - to_dict() 供落盘与复核使用，键集合固定（字段增删只在此处改）。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class PerCallRecord:
    """单次上游调用记录（代理层或 Agent 循环内的一次 LLM 调用）。"""

    request_id: str
    ts: str
    session_id: str
    agent_id: str | None = None
    requested_model: str | None = None      # 别名归一后
    served_model: str | None = None         # 别名归一后
    upstream_provider: str | None = None
    route: str | None = None
    prompt_tokens: int | None = None        # 自报
    completion_tokens: int | None = None    # 自报
    total_tokens: int | None = None         # 自报
    est_prompt_tokens: int | None = None    # 独立 tokenizer（W2）
    est_completion_tokens: int | None = None
    expected_cost: float | None = None      # 配置费率复算（W3）
    actual_charged: float | None = None
    balance_before: float | None = None
    balance_after: float | None = None
    latency_ms: int | None = None
    ttft_ms: int | None = None
    status: int | None = None
    error_code: str | None = None
    fingerprint: dict = field(default_factory=dict)
    prompt_hash: str | None = None
    output_hash: str | None = None
    tool_args_hash: str | None = None
    params_hash: str | None = None          # BHV-01 重复键的 params 分量
    evidence: dict = field(default_factory=dict)
    snapshot_ref: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PerSessionRecord:
    """会话窗口聚合记录。"""

    session_id: str
    agent_id: str | None
    window_start: str
    window_end: str
    call_count: int = 0
    tokens_spent: int = 0                   # 自报 usage 累加
    cost_spent: float = 0.0                 # actual_charged 累加
    repeat_ratio: float | None = None
    output_similarity_max: float | None = None   # W4
    tool_repeat_count: int = 0
    progress_events: int = 0
    idle_elapsed_ms: int | None = None
    tokens_per_progress: float | None = None
    consumption_rate: float | None = None        # W3/W4（需基线）
    counters: dict = field(default_factory=dict)  # 累加明细（tool_calls / errors / usage_missing / charged_calls）

    def to_dict(self) -> dict:
        return asdict(self)
