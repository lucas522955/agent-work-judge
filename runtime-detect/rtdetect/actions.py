#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""actions.py — W5：处理决策引擎（指令 §5）+ 可插拔动作钩子。

策略映射（规则 → 动作，指令 §5）：
    MDL-01/03      模型不符        → block_route（fail-closed，拒绝静默替换）
    MDL-04         usage 偏差      → reconcile_register + human_review（先对账核实再升级）
    QTA-01/04      超额/重复扣费    → suspend_retry + reconcile_ticket + freeze_billing
    QTA-02/03/05   记账不符        → reconcile_register + human_review
    QTA-06         异常消耗止血     → throttle + suspend_retry + human_review（限流 + 挂起重试）
    BHV-01~04      自循环/空转      → circuit_break + progress_checkpoint + limit_retry
                                     + budget_terminate（超预算时）+ cooldown
    BHV-05         重试风暴        → force_backoff + terminate_after_k
    遥测瞬时故障    fail-open       → 仅 WARN + 登记，不阻断业务

边界：
  - `decide()` 是纯函数：只读 event 与配置，不触碰外部状态，同输入两次逐键一致；
  - `enforce=False`（默认）只记录决策、不执行；`enforce=True` 时逐个调用已注册钩子，
    **缺钩子即抛 ActionHookMissing（fail-closed）**，不允许静默不执行；
  - fail-closed 只针对"静默替换模型 / 计费异常 / 异常消耗止血"三类动作；遥测瞬时故障与检测自身开销
    （canary 配额超限）走 fail-open，不阻断业务。
"""
from __future__ import annotations

from .config import Config
from .events import SuppressionRegistry

ACTION_NAMES = (
    "block_route", "suspend_retry", "reconcile_ticket", "freeze_billing", "reconcile_register",
    "circuit_break", "progress_checkpoint", "limit_retry", "budget_terminate", "cooldown",
    "force_backoff", "terminate_after_k", "throttle", "human_review",
    "block_tool", "redact_secret", "quarantine_session",
)

# fail-closed 动作：模型身份、计费、止血与安全阻断类异常，缺钩子或钩子抛错都不得静默放行
FAIL_CLOSED_ACTIONS = frozenset({
    "block_route", "suspend_retry", "freeze_billing", "throttle",
    "block_tool", "redact_secret", "quarantine_session",
})

POLICY: dict[str, tuple[str, ...]] = {
    "MDL-01": ("block_route",),
    "MDL-02": (),                       # WARN 仅日志，不动作
    "MDL-03": ("block_route",),
    "MDL-04": ("reconcile_register", "human_review"),          # 记账不符：先对账核实再升级
    "QTA-01": ("suspend_retry", "reconcile_ticket", "freeze_billing"),
    "QTA-02": ("reconcile_register", "human_review"),
    "QTA-03": ("reconcile_register", "human_review"),
    "QTA-04": ("suspend_retry", "reconcile_ticket", "freeze_billing"),
    "QTA-05": ("reconcile_register", "human_review"),
    "QTA-06": ("throttle", "suspend_retry", "human_review"),   # 异常消耗止血：限流 + 挂起重试
    "BHV-01": ("circuit_break", "progress_checkpoint", "limit_retry", "cooldown"),
    "BHV-02": ("circuit_break", "progress_checkpoint", "limit_retry", "cooldown"),
    "BHV-03": ("circuit_break", "progress_checkpoint", "limit_retry", "cooldown"),
    "BHV-04": ("circuit_break", "progress_checkpoint", "limit_retry", "cooldown", "human_review"),
    "BHV-05": ("force_backoff", "terminate_after_k"),
    "SEC-01": ("quarantine_session", "human_review"),
    "SEC-02": ("redact_secret", "block_tool", "quarantine_session", "human_review"),
    "SEC-03": ("block_tool", "quarantine_session", "human_review"),
    "SEC-04": ("block_tool", "quarantine_session", "human_review"),
    "SEC-05": ("block_tool", "quarantine_session", "human_review"),
}


class ActionHookMissing(RuntimeError):
    """enforce=True 但动作没有注册钩子 → fail-closed 抛错，不静默不执行。"""


class ActionEngine:
    def __init__(self, config: Config, registry: SuppressionRegistry | None = None) -> None:
        self.config = config
        self.registry = registry if registry is not None else SuppressionRegistry()
        actions = config.alert_actions or {}
        self.enforce = bool(actions.get("enforce", False))
        self.budget_tokens = int(actions.get("budget_tokens", 200000))
        self.budget_cost = float(actions.get("budget_cost", 5.0))
        self.max_retry_k = int(actions.get("max_retry_k", 5))
        self.cooldown_ms = int(actions.get("cooldown_ms", 60000))
        self.hooks: dict[str, callable] = {}

    # ------------------------------------------------------------------ 钩子
    def register(self, name: str, hook) -> None:
        if name not in ACTION_NAMES:
            raise ValueError(f"未知动作名：{name}（词表 {ACTION_NAMES}）")
        self.hooks[name] = hook

    # ------------------------------------------------------------------ 决策
    @staticmethod
    def _token_total(event: dict) -> int:
        """预算判定用 token 合计：event.tokens 四项之和，与 evidence 里声明 / 独立的总量取较大者。"""
        tokens = event.get("tokens") or {}
        total = sum(int(value) for value in tokens.values() if isinstance(value, (int, float)))
        evidence = event.get("evidence") or {}
        for section in ("declared", "independent"):
            block = evidence.get(section)
            if not isinstance(block, dict):
                continue
            for key in ("estimated_tokens", "reported_tokens", "total_tokens", "tokens"):
                value = block.get(key)
                if isinstance(value, (int, float)):
                    total = max(total, int(value))
        return total

    def decide(self, events: list[dict]) -> list[dict]:
        decisions: list[dict] = []
        for event in events:
            rule_id = event["rule_id"]
            if rule_id not in POLICY:
                raise ValueError(f"规则 {rule_id} 未定义处理策略")
            actions = list(POLICY[rule_id])
            token_total = self._token_total(event)
            cost = max((value for value in (event.get("actual_charged"), event.get("expected_cost"))
                        if isinstance(value, (int, float))), default=0.0)
            over_budget = token_total >= self.budget_tokens or cost >= self.budget_cost
            if over_budget and rule_id.startswith("BHV") and "budget_terminate" not in actions:
                actions.append("budget_terminate")
            if event["level"] == "CRITICAL" and "human_review" not in actions:
                actions.append("human_review")
            if not actions:
                event["action_taken"] = "none"
            else:
                event["action_taken"] = "+".join(actions)
            decisions.append({
                "event_id": event["event_id"],
                "rule_id": rule_id,
                "level": event["level"],
                "session_id": event.get("session_id"),
                "actions": actions,
                "fail_mode": "closed" if any(item in FAIL_CLOSED_ACTIONS for item in actions) else "open",
                "enforced": self.enforce,
                "over_budget": over_budget,
                "params": {"max_retry_k": self.max_retry_k, "cooldown_ms": self.cooldown_ms},
            })
        return decisions

    # ------------------------------------------------------------------ 执行
    def apply(self, decisions: list[dict]) -> list[dict]:
        """enforce=True 时执行动作；缺钩子立即 fail-closed 抛错。"""
        results: list[dict] = []
        for decision in decisions:
            executed: list[str] = []
            for name in decision["actions"]:
                if not self.enforce:
                    continue
                hook = self.hooks.get(name)
                if hook is None:
                    if name in FAIL_CLOSED_ACTIONS:
                        raise ActionHookMissing(f"动作 {name} 未注册钩子，fail-closed 拒绝静默放行")
                    self.registry.record(kind="action_skipped", scope="action",
                                         key=decision["event_id"],
                                         reason=f"动作 {name} 未注册钩子（非 fail-closed 动作，跳过）",
                                         level=decision["level"])
                    continue
                hook(decision)
                executed.append(name)
            results.append({"event_id": decision["event_id"], "executed": executed})
        return results

    # ------------------------------------------------------------------ 遥测
    def telemetry_fault(self, error: BaseException, *, session_id: str | None = None,
                        ts: str | None = None) -> dict:
        """遥测瞬时故障：fail-open，仅 WARN + 显式登记，不阻断业务、不产规则 event。"""
        entry = self.registry.record(kind="telemetry_fault", scope="telemetry",
                                     key=str(session_id or "-"),
                                     reason=f"{type(error).__name__}: {error}", level="WARN", ts=ts)
        return {"kind": "telemetry_fault", "level": "WARN", "fail_open": True,
                "session_id": session_id, "ts": ts, "reason": entry["reason"]}
