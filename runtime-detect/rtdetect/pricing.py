#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pricing.py — 费率引擎：两基数 × 一倍率 + 最具体匹配 + 复算。

口径（对齐《W3 方案》§2 与核准单）：
  - 基数两种：per_token（input/output 分价，按 1M token）、per_call（按次）；
    multiplier（倍率）与 min_charge（最低消费）为修饰：expected = max(base × multiplier, min_charge)；
  - 匹配维度 upstream_provider / family / version 均可选，取"已指定维度最多者"（最具体）；
    同具体度多 plan 同时命中 → pricing_ambiguous；未命中且无 default → pricing_unresolved；
  - expected_est 用独立估算 token（判定用）；expected_reported 用自报 usage（仅入 evidence）；
  - est 不可用（approximate / tokenizer 不可用 / 缺失）→ per_token 的 expected_est 置 null；
    per_call 不依赖 token，仍可复算；
  - basis 默认 requested（声明侧）；显式 served 时 basis_self_reported=true（判定侧降级）。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .config import Config
from .model_identity import ModelIdentity

MODES = ("per_token", "per_call")
BASES = ("requested", "served")
MATCH_DIMS = ("upstream_provider", "family", "version")


def _num(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class CostEstimate:
    """一次调用的费率复算结果（判定与留痕共用）。"""

    resolved: bool
    reason: str | None            # None | pricing_unresolved | pricing_ambiguous
    plan_id: str | None
    mode: str | None
    basis: str
    basis_self_reported: bool
    currency: str | None
    token_required: bool
    rate_in_per_1m: float | None
    rate_out_per_1m: float | None
    per_call: float | None
    multiplier: float
    min_charge: float
    expected_est: float | None
    expected_reported: float | None
    unestimable_reason: str | None  # None | approximate | tokenizer_unavailable | est_missing

    def to_dict(self) -> dict:
        return asdict(self)


class PricingEngine:
    """费率表解析与复算（只读配置，不落盘、不判定）。"""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.pricing = config.pricing
        self.basis = str(self.pricing.get("basis") or "requested")
        self.currency = self.pricing.get("currency")
        self.plans = [plan for plan in (self.pricing.get("plans") or []) if isinstance(plan, dict)]
        default = self.pricing.get("default")
        self.default = default if isinstance(default, dict) else None

    # ------------------------------------------------------------------ 匹配
    def identity_for_basis(self, requested: ModelIdentity, served: ModelIdentity) -> ModelIdentity:
        return served if self.basis == "served" else requested

    @staticmethod
    def _matches(match: dict, upstream_provider: str | None, identity: ModelIdentity) -> bool:
        if match.get("upstream_provider") is not None:
            if str(match.get("upstream_provider")) != str(upstream_provider or ""):
                return False
        if match.get("family") is not None:
            if str(match.get("family")) != str(identity.family or ""):
                return False
        if match.get("version") is not None:
            if str(match.get("version")) != str(identity.version or ""):
                return False
        return True

    def match(self, *, upstream_provider: str | None, identity: ModelIdentity | None) -> tuple[dict | None, str | None]:
        """返回 (plan, reason)；reason 为 None 表示命中。"""
        if identity is None or not identity.resolved:
            return None, "pricing_unresolved"
        best: list[dict] = []
        best_spec = -1
        for plan in self.plans:
            match = plan.get("match") or {}
            if not self._matches(match, upstream_provider, identity):
                continue
            spec = sum(1 for dim in MATCH_DIMS if match.get(dim) is not None)
            if spec > best_spec:
                best, best_spec = [plan], spec
            elif spec == best_spec:
                best.append(plan)
        if len(best) > 1:
            return None, "pricing_ambiguous"
        if len(best) == 1:
            return best[0], None
        if self.default is not None:
            return self.default, None
        return None, "pricing_unresolved"

    # ------------------------------------------------------------------ 复算
    @staticmethod
    def _base(
        plan: dict,
        mode: str,
        prompt: int | None,
        completion: int | None,
        *,
        cached_prompt: int | None = None,
        reasoning_completion: int | None = None,
    ) -> float | None:
        if mode == "per_call":
            return _num(plan.get("per_call"))
        if prompt is None or completion is None:
            return None
        rate_in = _num(plan.get("rate_in_per_1m"))
        rate_out = _num(plan.get("rate_out_per_1m"))
        if rate_in is None or rate_out is None:
            return None
        rate_cached = _num(plan.get("cached_input_per_1m"))
        rate_reason = _num(plan.get("reasoning_per_1m"))
        if cached_prompt is not None and cached_prompt > 0 and rate_cached is not None:
            cached = min(max(0, int(cached_prompt)), max(0, int(prompt)))
            in_cost = (prompt - cached) / 1_000_000 * rate_in + cached / 1_000_000 * rate_cached
        else:
            in_cost = prompt / 1_000_000 * rate_in
        if reasoning_completion is not None and reasoning_completion > 0 and rate_reason is not None:
            reason = min(max(0, int(reasoning_completion)), max(0, int(completion)))
            out_cost = (completion - reason) / 1_000_000 * rate_out + reason / 1_000_000 * rate_reason
        else:
            out_cost = completion / 1_000_000 * rate_out
        return in_cost + out_cost

    @staticmethod
    def _finalize(plan: dict, base: float | None) -> float | None:
        if base is None:
            return None
        multiplier = _num(plan.get("multiplier"))
        if multiplier is None:
            multiplier = 1.0
        min_charge = _num(plan.get("min_charge"))
        if min_charge is None:
            min_charge = 0.0
        return max(base * multiplier, min_charge)

    def estimate(
        self,
        *,
        upstream_provider: str | None,
        requested: ModelIdentity | None,
        served: ModelIdentity | None,
        est_prompt: int | None = None,
        est_completion: int | None = None,
        est_block_reason: str | None = None,
        reported_prompt: int | None = None,
        reported_completion: int | None = None,
        cached_prompt: int | None = None,
        reasoning_completion: int | None = None,
    ) -> CostEstimate:
        """复算一次调用的 expected_cost。

        est_block_reason：独立估算不可用的原因（approximate / tokenizer_unavailable / est_missing）；
        per_token 模式下置 expected_est=null，per_call 不受影响。
        """
        basis_self_reported = self.basis == "served"
        identity = self.identity_for_basis(requested, served) if (requested or served) else None
        plan, reason = self.match(upstream_provider=upstream_provider, identity=identity)
        if plan is None:
            return CostEstimate(
                resolved=False, reason=reason, plan_id=None, mode=None, basis=self.basis,
                basis_self_reported=basis_self_reported, currency=self.currency, token_required=False,
                rate_in_per_1m=None, rate_out_per_1m=None, per_call=None, multiplier=1.0, min_charge=0.0,
                expected_est=None, expected_reported=None, unestimable_reason=None,
            )

        mode = str(plan.get("mode"))
        token_required = mode == "per_token"
        unestimable = None
        expected_est = None
        if token_required:
            if est_block_reason:
                unestimable = est_block_reason
            elif est_prompt is None or est_completion is None:
                unestimable = "est_missing"
            else:
                expected_est = self._finalize(
                    plan,
                    self._base(
                        plan, mode, est_prompt, est_completion,
                        cached_prompt=cached_prompt,
                        reasoning_completion=reasoning_completion,
                    ),
                )
        else:
            expected_est = self._finalize(plan, self._base(plan, mode, None, None))

        expected_reported = self._finalize(
            plan,
            self._base(
                plan, mode, reported_prompt, reported_completion,
                cached_prompt=cached_prompt,
                reasoning_completion=reasoning_completion,
            ),
        )

        return CostEstimate(
            resolved=True,
            reason=None,
            plan_id=str(plan.get("id")) if plan.get("id") is not None else None,
            mode=mode,
            basis=self.basis,
            basis_self_reported=basis_self_reported,
            currency=self.currency,
            token_required=token_required,
            rate_in_per_1m=_num(plan.get("rate_in_per_1m")),
            rate_out_per_1m=_num(plan.get("rate_out_per_1m")),
            per_call=_num(plan.get("per_call")),
            multiplier=_num(plan.get("multiplier")) if plan.get("multiplier") is not None else 1.0,
            min_charge=_num(plan.get("min_charge")) if plan.get("min_charge") is not None else 0.0,
            expected_est=expected_est,
            expected_reported=expected_reported,
            unestimable_reason=unestimable,
        )
