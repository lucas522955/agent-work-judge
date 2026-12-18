#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""config.py — 读取并校验 detect_config.yaml。

校验三件事（对齐指令 §0.3 / §0.4）：
  1. 判定词表封闭：level ∈ INFO/WARN/HIGH/CRITICAL，category ∈ model/quota/behavior；
  2. rule_id 只能来自规则表，检测器不得自造（rule() 对未知 id 抛错）；
  3. 阈值集中在配置里，判定逻辑只读不改。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError as exc:  # pragma: no cover - 环境缺依赖
    raise SystemExit("缺少 PyYAML：请先 pip install -r requirements.txt（PyYAML>=6.0）") from exc

LEVELS = ("INFO", "WARN", "HIGH", "CRITICAL")
CATEGORIES = ("model", "quota", "behavior", "security")
SNAPSHOT_MODES = ("none", "hash", "full")
PRICING_MODES = ("per_token", "per_call")
PRICING_BASES = ("requested", "served")
CYCLE_STATE_KEYS = ("tool_args", "tool_args_result")
SIMILARITY_METHODS = ("char_shingle_jaccard", "jaccard", "minhash")
TOKEN_BASES = ("est", "reported")
ALERT_CHANNELS = ("log", "notify", "pager")
RULE_ID_RE = re.compile(r"^(MDL|QTA|BHV|SEC)-\d{2}$")

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "detect_config.yaml"


@dataclass
class Rule:
    rule_id: str
    category: str
    level: str
    threshold: dict = field(default_factory=dict)
    desc: str = ""


class Config:
    """detect_config.yaml 的只读视图。"""

    def __init__(self, raw: dict, path: Path | None = None) -> None:
        self.raw = raw or {}
        self.path = path
        self.record = dict(self.raw.get("record") or {})
        self.session = dict(self.raw.get("session") or {})
        self.model_aliases = {str(k): str(v) for k, v in (self.raw.get("model_aliases") or {}).items()}
        # W2：别名表主位置在 model_normalization.aliases；legacy model_aliases 仍兼容
        for key, value in (self.model_normalization.get("aliases") or {}).items():
            self.model_aliases[str(key)] = str(value)

        self.rules: dict[str, Rule] = {}
        for item in self.raw.get("rules") or []:
            rule = Rule(
                rule_id=str(item.get("rule_id", "")),
                category=str(item.get("category", "")),
                level=str(item.get("level", "")),
                threshold=dict(item.get("threshold") or {}),
                desc=str(item.get("desc", "")),
            )
            if rule.rule_id in self.rules:
                raise ValueError(f"规则表重复 rule_id：{rule.rule_id}")
            self.rules[rule.rule_id] = rule
        self._validate()

    # ---------------------------------------------------------------- 校验
    def _validate(self) -> None:
        for rule in self.rules.values():
            if not RULE_ID_RE.match(rule.rule_id):
                raise ValueError(f"非法 rule_id：{rule.rule_id!r}（应形如 MDL-01 / QTA-04 / BHV-05）")
            if rule.level not in LEVELS:
                raise ValueError(f"{rule.rule_id} level={rule.level!r} 不在词表 {LEVELS}")
            if rule.category not in CATEGORIES:
                raise ValueError(f"{rule.rule_id} category={rule.category!r} 不在词表 {CATEGORIES}")
        mode = self.record.get("snapshot", "hash")
        if mode not in SNAPSHOT_MODES:
            raise ValueError(f"record.snapshot={mode!r} 不在 {SNAPSHOT_MODES}")
        self._validate_pricing()
        self._validate_behavior()
        self._validate_alerts()

    def _validate_behavior(self) -> None:
        """行为检测配置结构校验（配置错误立刻暴露，不留到判定期）。"""
        behavior = self.raw.get("behavior") or {}
        if not isinstance(behavior, dict):
            raise ValueError("behavior 应为对象")
        similarity = behavior.get("similarity") or {}
        if not isinstance(similarity, dict):
            raise ValueError("behavior.similarity 应为对象")
        if int(similarity.get("shingle_size", 3)) < 1:
            raise ValueError("behavior.similarity.shingle_size 须 >= 1")
        if int(similarity.get("max_shingles", 1024)) < 1:
            raise ValueError("behavior.similarity.max_shingles 须 >= 1")
        sim_method = str(similarity.get("method", "jaccard"))
        if sim_method not in SIMILARITY_METHODS:
            raise ValueError(f"behavior.similarity.method={sim_method!r} 不在 {SIMILARITY_METHODS}")
        cycle = behavior.get("cycle") or {}
        state_key = str(cycle.get("state_key") or "tool_args")
        if state_key not in CYCLE_STATE_KEYS:
            raise ValueError(f"behavior.cycle.state_key={state_key!r} 不在 {CYCLE_STATE_KEYS}")
        progress = behavior.get("progress") or {}
        if not isinstance(progress.get("kinds") or [], list):
            raise ValueError("behavior.progress.kinds 应为列表")
        for rule_id, key, minimum in (("BHV-02", "max_period", 1), ("BHV-02", "p1_min_cycles", 2),
                                      ("BHV-02", "min_cycles", 2), ("BHV-05", "min_backoff_spread", 1.0)):
            rule = self.rules.get(rule_id)
            if rule is None or key not in rule.threshold:
                continue
            if float(rule.threshold[key]) < minimum:
                raise ValueError(f"{rule_id}.{key}={rule.threshold[key]!r} 须 >= {minimum}")
        rule = self.rules.get("BHV-04")
        if rule is not None and "token_basis" in rule.threshold:
            basis = str(rule.threshold["token_basis"])
            if basis not in TOKEN_BASES:
                raise ValueError(f"BHV-04.token_basis={basis!r} 不在 {TOKEN_BASES}")

    def _validate_alerts(self) -> None:
        """告警与处理配置校验（W5）：通道词表封闭，且不得放宽闸门。

        不放宽闸门的三条硬约束：
          - WARN 只能落日志；
          - HIGH 必须即时通知；
          - CRITICAL 必须强通知（notify + pager），且强制 human_review。
        """
        alerts = self.raw.get("alerts") or {}
        if not isinstance(alerts, dict):
            raise ValueError("alerts 应为对象")
        routing = alerts.get("routing") or {}
        if not isinstance(routing, dict):
            raise ValueError("alerts.routing 应为对象")
        for level, channels in routing.items():
            if level not in LEVELS:
                raise ValueError(f"alerts.routing 未知 level：{level!r}（词表 {LEVELS}）")
            if not isinstance(channels, list) or not channels:
                raise ValueError(f"alerts.routing.{level} 应为非空列表")
            for channel in channels:
                if channel not in ALERT_CHANNELS:
                    raise ValueError(f"alerts.routing.{level} 通道 {channel!r} 不在 {ALERT_CHANNELS}")
        required = {"WARN": ("log",), "HIGH": ("notify",), "CRITICAL": ("notify", "pager")}
        for level, must in required.items():
            channels = routing.get(level)
            if channels is None:
                continue                      # 未配置该档时按默认路由（router 内置同口径）
            for channel in must:
                if channel not in channels:
                    raise ValueError(f"alerts.routing.{level} 不得放宽：必须包含 {channel!r}")
        if "log" in (routing.get("WARN") or []) and len(routing.get("WARN") or []) > 1:
            raise ValueError("alerts.routing.WARN 只允许日志通道")
        rate = alerts.get("rate_limit") or {}
        if not isinstance(rate, dict):
            raise ValueError("alerts.rate_limit 应为对象")
        if int(rate.get("max_per_key", 3)) < 1:
            raise ValueError("alerts.rate_limit.max_per_key 须 >= 1")
        if int(rate.get("window_ms", 300000)) < 0:
            raise ValueError("alerts.rate_limit.window_ms 须 >= 0")
        for level in rate.get("exempt_levels") or []:
            if level not in LEVELS:
                raise ValueError(f"alerts.rate_limit.exempt_levels 含未知 level：{level!r}")
        actions = alerts.get("actions") or {}
        if not isinstance(actions, dict):
            raise ValueError("alerts.actions 应为对象")
        if not isinstance(actions.get("enforce", False), bool):
            raise ValueError("alerts.actions.enforce 应为布尔")
        if int(actions.get("max_retry_k", 5)) < 1:
            raise ValueError("alerts.actions.max_retry_k 须 >= 1")
        if int(actions.get("cooldown_ms", 60000)) < 0:
            raise ValueError("alerts.actions.cooldown_ms 须 >= 0")
        telemetry = alerts.get("telemetry") or {}
        if not isinstance(telemetry, dict):
            raise ValueError("alerts.telemetry 应为对象")
        if telemetry.get("fail_open", True) is not True:
            raise ValueError("alerts.telemetry.fail_open 只能为 true（遥测瞬时故障不得阻断业务）")

    def _validate_pricing(self) -> None:
        """费率表结构校验（配置错误立刻暴露，不留到判定期）。"""
        pricing = self.raw.get("pricing") or {}
        if not isinstance(pricing, dict):
            raise ValueError("pricing 应为对象")
        basis = str(pricing.get("basis") or "requested")
        if basis not in PRICING_BASES:
            raise ValueError(f"pricing.basis={basis!r} 不在 {PRICING_BASES}")
        plans = list(pricing.get("plans") or [])
        default = pricing.get("default")
        if default is not None:
            if not isinstance(default, dict):
                raise ValueError("pricing.default 应为对象或 null")
            plans.append(default)
        for plan in plans:
            if not isinstance(plan, dict):
                raise ValueError(f"pricing plan 应为对象：{plan!r}")
            label = plan.get("id") or "<无 id>"
            mode = str(plan.get("mode") or "")
            if mode not in PRICING_MODES:
                raise ValueError(f"pricing plan {label!r} mode={mode!r} 不在 {PRICING_MODES}")
            if mode == "per_token" and (plan.get("rate_in_per_1m") is None or plan.get("rate_out_per_1m") is None):
                raise ValueError(f"pricing plan {label!r} 为 per_token，须给 rate_in_per_1m 与 rate_out_per_1m")
            if mode == "per_call" and plan.get("per_call") is None:
                raise ValueError(f"pricing plan {label!r} 为 per_call，须给 per_call")

    # ---------------------------------------------------------------- 访问
    def rule(self, rule_id: str) -> Rule:
        """取规则；未知 rule_id 直接报错——检测器不得自造。"""
        try:
            return self.rules[rule_id]
        except KeyError:
            raise KeyError(f"rule_id 不在规则表：{rule_id}") from None

    @property
    def snapshot_mode(self) -> str:
        return str(self.record.get("snapshot", "hash"))

    @property
    def max_snapshot_bytes(self) -> int:
        return int(self.record.get("max_snapshot_bytes", 262144))

    @property
    def record_root(self) -> Path:
        base = self.path.parent if self.path else DEFAULT_PATH.parent
        return (base / str(self.record.get("root", "runs"))).resolve()

    @property
    def intercept_paths(self) -> tuple[str, ...]:
        return tuple(self.record.get("intercept_paths") or ())

    def header_allow(self) -> tuple[str, ...]:
        return tuple(self.record.get("header_allow") or ())

    def header_deny(self) -> tuple[str, ...]:
        return tuple(self.record.get("header_deny") or ())

    # ---------------------------------------------------------------- W2 增量
    @property
    def model_normalization(self) -> dict:
        return dict(self.raw.get("model_normalization") or {})

    @property
    def canary(self) -> dict:
        return dict(self.raw.get("canary") or {})

    @property
    def tokenizer(self) -> dict:
        return dict(self.raw.get("tokenizer") or {})

    # ---------------------------------------------------------------- W3 增量
    @property
    def pricing(self) -> dict:
        return dict(self.raw.get("pricing") or {})

    @property
    def quota(self) -> dict:
        return dict(self.raw.get("quota") or {})

    # ---------------------------------------------------------------- W4 增量
    @property
    def behavior(self) -> dict:
        return dict(self.raw.get("behavior") or {})

    @property
    def behavior_similarity(self) -> dict:
        return dict(self.behavior.get("similarity") or {})

    # ---------------------------------------------------------------- W5 增量
    @property
    def alerts(self) -> dict:
        return dict(self.raw.get("alerts") or {})

    @property
    def alert_routing(self) -> dict:
        return dict(self.alerts.get("routing") or {})

    @property
    def alert_rate_limit(self) -> dict:
        return dict(self.alerts.get("rate_limit") or {})

    @property
    def alert_actions(self) -> dict:
        return dict(self.alerts.get("actions") or {})

    @property
    def alert_telemetry(self) -> dict:
        return dict(self.alerts.get("telemetry") or {})

    @property
    def canary_session_id(self) -> str:
        return str(self.canary.get("session_id", "__canary__"))

    @property
    def canary_agent_id(self) -> str:
        return str(self.canary.get("agent_id", "__canary__"))

    @property
    def canary_sample_rate(self) -> float:
        return float(self.canary.get("sample_rate", 0.0))

    @property
    def tokenizer_fallback_judge(self) -> bool:
        """approximate 估算是否参与 MDL-04 判定（核准裁定：默认 false）。"""
        return bool((self.tokenizer.get("fallback") or {}).get("judge", False))

    def normalize_model(self, name: str | None) -> str | None:
        """别名归一：命中 model_aliases 则替换，否则原样（去首尾空白）。"""
        if name is None:
            return None
        text = str(name).strip()
        return self.model_aliases.get(text, text)


def load_config(path: str | Path | None = None) -> Config:
    target = Path(path) if path else DEFAULT_PATH
    if not target.is_file():
        raise FileNotFoundError(f"找不到配置文件：{target}")
    raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"配置文件顶层应为对象：{target}")
    return Config(raw, target)
