#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rtdetect — 运行时检测（API 中转站 + Agent 运行时）。

W1：拦截与留痕（记录，不判定）。
W2：模型一致性（MDL-01~04，产出 Finding；event / 告警 / 动作在 W5）。
W3：额度计量（QTA-01~06，产出 Finding；费率复算与对账，event / 动作在 W5）。
W4：行为效率（BHV-01~05，产出 Finding）。
W5：告警与处理（Finding → event、分级路由与限流、处理决策引擎与可插拔动作钩子）。
"""
from __future__ import annotations

from .actions import ACTION_NAMES, POLICY, ActionEngine, ActionHookMissing
from .agent import AgentTracer
from .canary import CanaryRunner, ProbeResult, SuiteResult, probe_status, subject_key
from .config import CATEGORIES, LEVELS, Config, Rule, load_config
from .detectors import BehaviorDetector, ModelConsistencyDetector, QuotaDetector
from .events import (
    EVENT_FIELDS,
    EventBuilder,
    SuppressionRegistry,
    make_dedup_key,
    make_event_id,
    make_root_cause_id,
)
from .findings import DetectionResult, Finding, build_finding, make_finding_id
from .hashing import canonical_bytes, json_hash, sha256_bytes, sha256_file, text_hash
from .model_identity import ModelIdentity, ModelIdentityResolver
from .pricing import CostEstimate, PricingEngine
from .proxy import ASGIDetectMiddleware, instrument_call
from .records import PerCallRecord, PerSessionRecord
from .recorder import CallContext, Recorder, SessionAccumulator
from .routing import AlertRouter
from .similarity import fingerprint, normalize, similarity
from .store import RecordStore
from .tokenizer import Estimate, Tokenizer

__all__ = [
    "ACTION_NAMES",
    "ASGIDetectMiddleware",
    "ActionEngine",
    "ActionHookMissing",
    "AgentTracer",
    "AlertRouter",
    "BehaviorDetector",
    "CATEGORIES",
    "CallContext",
    "CanaryRunner",
    "Config",
    "CostEstimate",
    "DetectionResult",
    "EVENT_FIELDS",
    "Estimate",
    "EventBuilder",
    "Finding",
    "LEVELS",
    "ModelConsistencyDetector",
    "ModelIdentity",
    "ModelIdentityResolver",
    "POLICY",
    "PerCallRecord",
    "PerSessionRecord",
    "PricingEngine",
    "ProbeResult",
    "QuotaDetector",
    "RecordStore",
    "Recorder",
    "Rule",
    "SessionAccumulator",
    "SuiteResult",
    "SuppressionRegistry",
    "Tokenizer",
    "build_finding",
    "canonical_bytes",
    "fingerprint",
    "instrument_call",
    "json_hash",
    "load_config",
    "make_dedup_key",
    "make_event_id",
    "make_finding_id",
    "make_root_cause_id",
    "normalize",
    "probe_status",
    "sha256_bytes",
    "sha256_file",
    "similarity",
    "subject_key",
    "text_hash",
]
