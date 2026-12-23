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
from .algo_profiler import (
    ALGORITHM_CATALOG,
    analyze_python_ast,
    build_algorithm_profile,
    infer_agent_paradigms,
    load_algo_kb,
    scan_algorithms_in_text,
    scan_algorithms_in_tool,
)
from .bridge import export_session_to_awj_case
from .canary import CanaryRunner, ProbeResult, SuiteResult, probe_status, subject_key
from .config import CATEGORIES, LEVELS, Config, Rule, load_config
from .detectors import (
    BehaviorDetector,
    CUSUMDetector,
    CUSUMResult,
    ModelConsistencyDetector,
    QuotaDetector,
    SPRTDetector,
    SPRTResult,
    SecurityDetector,
)
from .enforcement import GuardVerdict, RuntimeGuard, TokenBucket, redact_secrets_in_text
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
from .live import AgentMonitor, GuardBlockedError
from .live_ui import create_live_server, serve_live_ui
from .model_identity import ModelIdentity, ModelIdentityResolver
from .notifiers import (
    AlertDispatcher,
    CallbackNotifier,
    DeliveryResult,
    JsonlLogNotifier,
    WebhookNotifier,
    format_webhook_payload,
)
from .pricing import CostEstimate, PricingEngine
from .proxy import ASGIDetectMiddleware, instrument_call
from .records import PerCallRecord, PerSessionRecord
from .recorder import CallContext, Recorder, SessionAccumulator
from .routing import AlertRouter
from .security_scan import (
    classify_tool_taint,
    redact_secrets_in_obj,
    scan_dangerous_command,
    scan_llm_output,
    scan_prompt_injection,
    scan_secrets,
    scan_tool_event,
)
from .similarity import fingerprint, minhash_fingerprint, minhash_similarity, normalize, similarity
from .store import RecordStore
from .tokenizer import Estimate, Tokenizer

__all__ = [
    "ACTION_NAMES",
    "ALGORITHM_CATALOG",
    "ASGIDetectMiddleware",
    "ActionEngine",
    "ActionHookMissing",
    "AgentMonitor",
    "AgentTracer",
    "AlertDispatcher",
    "AlertRouter",
    "BehaviorDetector",
    "CATEGORIES",
    "CUSUMDetector",
    "CUSUMResult",
    "CallContext",
    "CallbackNotifier",
    "CanaryRunner",
    "Config",
    "CostEstimate",
    "DeliveryResult",
    "DetectionResult",
    "EVENT_FIELDS",
    "Estimate",
    "EventBuilder",
    "Finding",
    "GuardBlockedError",
    "GuardVerdict",
    "JsonlLogNotifier",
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
    "RuntimeGuard",
    "SPRTDetector",
    "SPRTResult",
    "SecurityDetector",
    "SessionAccumulator",
    "SuiteResult",
    "SuppressionRegistry",
    "TokenBucket",
    "Tokenizer",
    "WebhookNotifier",
    "analyze_python_ast",
    "build_algorithm_profile",
    "build_finding",
    "canonical_bytes",
    "classify_tool_taint",
    "create_live_server",
    "export_session_to_awj_case",
    "fingerprint",
    "format_webhook_payload",
    "infer_agent_paradigms",
    "instrument_call",
    "json_hash",
    "load_algo_kb",
    "load_config",
    "make_dedup_key",
    "make_event_id",
    "make_finding_id",
    "make_root_cause_id",
    "minhash_fingerprint",
    "minhash_similarity",
    "normalize",
    "probe_status",
    "redact_secrets_in_obj",
    "redact_secrets_in_text",
    "scan_algorithms_in_text",
    "scan_algorithms_in_tool",
    "scan_dangerous_command",
    "scan_llm_output",
    "scan_prompt_injection",
    "scan_secrets",
    "scan_tool_event",
    "serve_live_ui",
    "sha256_bytes",
    "sha256_file",
    "similarity",
    "subject_key",
    "text_hash",
]
