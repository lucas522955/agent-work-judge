#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""detectors/statistical.py — 序贯统计检验（SPRT / CUSUM）检测器。

用于捕捉固定连续阈值（如“连续 3 次超标”）难以检出的**概率性/隐蔽掺假**场景：
  - SPRT（Wald Sequential Probability Ratio Test）：
    针对中转站仅对 15%~25% 随机请求偷换小模型或虚报 token 的场景，
    在严格控制误报率 α（Type I）与漏报率 β（Type II）的前提下，
    用最少样本数做出统计显著判定（H1: 异常率 >= p1 vs H0: 正常基线率 <= p0）。
  - CUSUM（Page's Cumulative Sum）：
    针对 token 偏差或延迟的缓慢漂移（每次只虚报 8%~12%，低于单次硬阈值），
    累积正向漂移并在超过决策阈值 h 时触发变点告警。
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class SPRTResult:
    decision: str          # "accept_h1" | "accept_h0" | "continue"
    llr: float             # 对数似然比
    upper_bound: float     # log((1 - beta) / alpha)
    lower_bound: float     # log(beta / (1 - alpha))
    n_obs: int
    n_anomalies: int
    trigger_index: int | None  # 首次跨过 upper_bound 的 0-based 样本索引

    def to_dict(self) -> dict:
        return {
            "decision": self.decision,
            "llr": round(self.llr, 6),
            "upper_bound": round(self.upper_bound, 6),
            "lower_bound": round(self.lower_bound, 6),
            "n_obs": self.n_obs,
            "n_anomalies": self.n_anomalies,
            "trigger_index": self.trigger_index,
        }


class SPRTDetector:
    """伯努利观测序列的 Wald 序贯概率比检验（零外部依赖、纯函数可复算）。"""

    def __init__(
        self,
        *,
        p0: float = 0.02,
        p1: float = 0.15,
        alpha: float = 0.01,
        beta: float = 0.05,
    ) -> None:
        if not (0.0 < p0 < p1 < 1.0):
            raise ValueError(f"SPRT 要求 0 < p0 < p1 < 1，收到 p0={p0}, p1={p1}")
        if not (0.0 < alpha < 0.5 and 0.0 < beta < 0.5):
            raise ValueError(f"SPRT 要求 0 < alpha, beta < 0.5，收到 alpha={alpha}, beta={beta}")
        self.p0 = float(p0)
        self.p1 = float(p1)
        self.alpha = float(alpha)
        self.beta = float(beta)
        self.upper = math.log((1.0 - self.beta) / self.alpha)
        self.lower = math.log(self.beta / (1.0 - self.alpha))
        self._llr_hit = math.log(self.p1 / self.p0)
        self._llr_miss = math.log((1.0 - self.p1) / (1.0 - self.p0))

    def evaluate(self, anomalies: list[bool]) -> SPRTResult:
        """对布尔异常序列执行 SPRT；一旦跨过 upper_bound 即记录 trigger_index。"""
        llr = 0.0
        n_hit = 0
        trigger_index: int | None = None
        for idx, is_anom in enumerate(anomalies):
            if is_anom:
                n_hit += 1
                llr += self._llr_hit
            else:
                llr += self._llr_miss
            if trigger_index is None and llr >= self.upper:
                trigger_index = idx
        if trigger_index is not None:
            decision = "accept_h1"
        elif llr <= self.lower:
            decision = "accept_h0"
        else:
            decision = "continue"
        return SPRTResult(
            decision=decision,
            llr=llr,
            upper_bound=self.upper,
            lower_bound=self.lower,
            n_obs=len(anomalies),
            n_anomalies=n_hit,
            trigger_index=trigger_index,
        )


@dataclass(frozen=True)
class CUSUMResult:
    triggered: bool
    max_score: float
    threshold_h: float
    trigger_index: int | None
    n_obs: int

    def to_dict(self) -> dict:
        return {
            "triggered": self.triggered,
            "max_score": round(self.max_score, 6),
            "threshold_h": round(self.threshold_h, 6),
            "trigger_index": self.trigger_index,
            "n_obs": self.n_obs,
        }


class CUSUMDetector:
    """单边正向 CUSUM 漂移检测器（检测持续小幅虚报/慢漂移）。"""

    def __init__(self, *, target_mean: float = 0.0, allowance_k: float = 0.05, threshold_h: float = 0.5) -> None:
        if allowance_k < 0 or threshold_h <= 0:
            raise ValueError("CUSUM 要求 allowance_k >= 0 且 threshold_h > 0")
        self.target_mean = float(target_mean)
        self.allowance_k = float(allowance_k)
        self.threshold_h = float(threshold_h)

    def evaluate(self, values: list[float]) -> CUSUMResult:
        s = 0.0
        max_s = 0.0
        trigger_index: int | None = None
        for idx, x in enumerate(values):
            s = max(0.0, s + (float(x) - self.target_mean - self.allowance_k))
            if s > max_s:
                max_s = s
            if trigger_index is None and s >= self.threshold_h:
                trigger_index = idx
        return CUSUMResult(
            triggered=trigger_index is not None,
            max_score=max_s,
            threshold_h=self.threshold_h,
            trigger_index=trigger_index,
            n_obs=len(values),
        )
