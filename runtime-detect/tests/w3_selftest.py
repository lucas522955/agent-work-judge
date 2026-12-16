#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w3_selftest.py — W3（额度计量 QTA-01~06）自检。

用法：
    C:\\python\\python.exe runtime-detect\\tests\\w3_selftest.py

写临时目录，不触碰仓库归档；任一 FAIL → exit 1。
覆盖：费率引擎（两基数×一倍率 / 最具体匹配 / 歧义 / 未命中）/ 记录层填充 /
QTA-01~06 正负例 / 全部不可判场景 / basis=served 降级 / 币种不一致 /
canary 排除与配额 / 可复算与阈值可配 / 规则表同源 / W2 三约束落地。
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # runtime-detect/
sys.path.insert(0, str(ROOT))

from rtdetect import (  # noqa: E402
    CanaryRunner,
    Config,
    ModelConsistencyDetector,
    ModelIdentityResolver,
    PerCallRecord,
    PricingEngine,
    QuotaDetector,
    RecordStore,
    Recorder,
    Tokenizer,
    instrument_call,
    load_config,
    probe_status,
)
from rtdetect.gen_rules_md import main as gen_rules_main  # noqa: E402
from rtdetect.gen_rules_md import render as render_rules_md  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
CONFIG_PATH = ROOT / "detect_config.yaml"

REQ = {"model": "gpt-4o", "messages": [{"role": "user", "content": "hello"}]}
EST_PROMPT = 9        # "hello" 5 字符 + 每消息固定开销 4（FakeBackend：1 字符 = 1 token）
EST_COMPLETION = 2    # 响应文本 "ok"

PRICING = {
    "currency": "USD",
    "basis": "requested",
    "default": None,
    "plans": [
        {"id": "up1-gpt-4o", "match": {"upstream_provider": "up-1", "family": "gpt-4o"},
         "mode": "per_token", "rate_in_per_1m": 2.5, "rate_out_per_1m": 10.0},
        {"id": "deepseek-per-call", "match": {"family": "deepseek-chat"},
         "mode": "per_call", "per_call": 0.002},
        {"id": "up2-markup", "match": {"upstream_provider": "up-2"},
         "mode": "per_token", "rate_in_per_1m": 3.0, "rate_out_per_1m": 12.0, "multiplier": 1.5},
    ],
}


def expected_token_cost(rate_in: float = 2.5, rate_out: float = 10.0, multiplier: float = 1.0) -> float:
    return (EST_PROMPT / 1_000_000 * rate_in + EST_COMPLETION / 1_000_000 * rate_out) * multiplier


def check(name: str, ok, detail: str = "") -> bool:
    good = bool(ok)
    RESULTS.append((name, good, detail))
    print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return good


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeEncoding:
    def encode(self, text: str) -> list:
        return list(text or "")


class FakeBackend:
    def get_encoding(self, name: str) -> FakeEncoding:
        return FakeEncoding()


class FakeUpstream:
    """可控上游：served_model / usage / 扣费 / 余额 / 币种 / 计费回调明细。"""

    def __init__(self, *, served_model="gpt-4o-2024-08-06", prompt_tokens=10, completion_tokens=5,
                 total_tokens=None, omit_usage=False, charged=None, balance_before=None,
                 balance_after=None, charge_currency=None, charge_events=None,
                 logprobs=True, fingerprint=True, json_ok=True, tools=True) -> None:
        self.served_model = served_model
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.total_tokens = total_tokens
        self.omit_usage = omit_usage
        self.charged = charged
        self.balance_before = balance_before
        self.balance_after = balance_after
        self.charge_currency = charge_currency
        self.charge_events = charge_events
        self.logprobs = logprobs
        self.fingerprint = fingerprint
        self.json_ok = json_ok
        self.tools = tools
        self.calls = 0

    def __call__(self, body: dict) -> dict:
        self.calls += 1
        message: dict = {"content": "ok"}
        if body.get("response_format"):
            message["content"] = '{"ok": true}' if self.json_ok else "not json"
        if body.get("tools") and self.tools:
            message["tool_calls"] = [{"function": {"name": "canary_noop", "arguments": "{}"}}]
        choice = {"message": message,
                  "logprobs": {"content": []} if (body.get("logprobs") and self.logprobs) else None}
        response: dict = {"model": self.served_model, "choices": [choice]}
        if self.fingerprint:
            response["system_fingerprint"] = "fp_test"
        if not self.omit_usage:
            usage = {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens}
            usage["total_tokens"] = (self.total_tokens if self.total_tokens is not None
                                     else self.prompt_tokens + self.completion_tokens)
            response["usage"] = usage
        envelope: dict = {"status": 200, "body": response, "headers": {"content-type": "application/json"}}
        if self.charged is not None:
            envelope["actual_charged"] = self.charged
        if self.balance_before is not None:
            envelope["balance_before"] = self.balance_before
        if self.balance_after is not None:
            envelope["balance_after"] = self.balance_after
        extra: dict = {}
        if self.charge_currency is not None:
            extra["charge_currency"] = self.charge_currency
        if self.charge_events is not None:
            extra["charge_events"] = self.charge_events
        if extra:
            envelope["evidence_extra"] = extra
        return envelope


def build_config(*, pricing=None, quota=None, canary_quota=None, thresholds=None) -> Config:
    raw = copy.deepcopy(load_config(CONFIG_PATH).raw)
    if pricing is not None:
        raw["pricing"] = pricing
    if quota is not None:
        raw["quota"] = quota
    if canary_quota is not None:
        raw.setdefault("canary", {})["quota"] = canary_quota
    for rule_id, threshold in (thresholds or {}).items():
        for item in raw["rules"]:
            if item["rule_id"] == rule_id:
                item["threshold"] = dict(threshold)
    return Config(raw, CONFIG_PATH)


def make_env(tmp: Path, name: str, *, backend=None, disable_backend: bool = False, **config_kwargs):
    config = build_config(**config_kwargs)
    store = RecordStore(tmp / name, snapshot="hash")
    tokenizer = Tokenizer(config, backend=backend, disable_backend=disable_backend)
    recorder = Recorder(config, store=store, clock=FakeClock(), id_factory=lambda: "rid", tokenizer=tokenizer)
    detector = QuotaDetector(config, store)
    return config, store, recorder, detector, tokenizer


def user_call(recorder, upstream, *, session_id, request_id, body=None,
              route="/v1/chat/completions", upstream_provider="up-1"):
    instrument_call(
        recorder, upstream, body=body or dict(REQ), session_id=session_id,
        request_id=request_id, agent_id="agent-1", route=route, upstream_provider=upstream_provider,
    )
    return recorder.store.read_calls(session_id)[-1]


def markers_of(result) -> list[str]:
    return [item["marker"] for item in result.markers]


# ---------------------------------------------------------------- A 费率引擎
def section_pricing() -> None:
    print("\n== A 费率引擎 ==")
    engine = PricingEngine(build_config(pricing=PRICING))
    resolver = ModelIdentityResolver(load_config(CONFIG_PATH))

    req = resolver.resolve("gpt-4o")
    srv = resolver.resolve("gpt-4o-2024-08-06")
    est = engine.estimate(upstream_provider="up-1", requested=req, served=srv,
                          est_prompt=EST_PROMPT, est_completion=EST_COMPLETION,
                          reported_prompt=10, reported_completion=5)
    check("A1 per_token 复算（独立估算）",
          est.resolved and est.mode == "per_token" and abs(est.expected_est - expected_token_cost()) < 1e-12,
          f"{est.expected_est}")
    check("A2 自报复算只入 evidence",
          abs(est.expected_reported - (10 / 1e6 * 2.5 + 5 / 1e6 * 10.0)) < 1e-12, f"{est.expected_reported}")

    est2 = engine.estimate(upstream_provider="up-2", requested=req, served=srv,
                           est_prompt=EST_PROMPT, est_completion=EST_COMPLETION)
    check("A3 倍率口径（provider 级 plan + multiplier）",
          est2.plan_id == "up2-markup" and abs(est2.expected_est - expected_token_cost(3.0, 12.0, 1.5)) < 1e-12,
          f"{est2.plan_id} / {est2.expected_est}")

    ds = resolver.resolve("deepseek-chat")
    est3 = engine.estimate(upstream_provider="up-9", requested=ds, served=ds,
                           est_prompt=None, est_completion=None, est_block_reason="est_missing")
    check("A4 per_call 不依赖 token（est 缺失仍可复算）",
          est3.mode == "per_call" and abs(est3.expected_est - 0.002) < 1e-12, f"{est3.expected_est}")

    min_charge = {"plans": [{"id": "min", "match": {"family": "gpt-4o"}, "mode": "per_call",
                             "per_call": 0.0, "min_charge": 0.5}]}
    est4 = PricingEngine(build_config(pricing=min_charge)).estimate(
        upstream_provider="up-1", requested=req, served=srv)
    check("A5 min_charge 生效", abs(est4.expected_est - 0.5) < 1e-12, f"{est4.expected_est}")

    version_pricing = {"plans": [
        {"id": "family", "match": {"family": "gpt-4o"}, "mode": "per_call", "per_call": 0.01},
        {"id": "version", "match": {"family": "gpt-4o", "version": "2024-08-06"}, "mode": "per_call",
         "per_call": 0.02},
    ]}
    est5 = PricingEngine(build_config(pricing=version_pricing)).estimate(
        upstream_provider="up-1", requested=resolver.resolve("gpt-4o-2024-08-06"), served=srv)
    check("A6 最具体匹配（版本级覆盖族级）", est5.plan_id == "version", f"{est5.plan_id}")

    ambiguous = {"plans": [
        {"id": "p1", "match": {"family": "gpt-4o"}, "mode": "per_call", "per_call": 0.01},
        {"id": "p2", "match": {"family": "gpt-4o"}, "mode": "per_call", "per_call": 0.02},
    ]}
    est6 = PricingEngine(build_config(pricing=ambiguous)).estimate(
        upstream_provider="up-1", requested=req, served=srv)
    check("A7 同具体度多 plan → 歧义不判",
          not est6.resolved and est6.reason == "pricing_ambiguous" and est6.expected_est is None,
          f"{est6.reason}")

    est7 = PricingEngine(build_config(pricing=PRICING)).estimate(
        upstream_provider="up-1", requested=resolver.resolve("qwen-max"), served=srv)
    check("A8 表外族 → 未命中不判", not est7.resolved and est7.reason == "pricing_unresolved", f"{est7.reason}")

    served_basis = dict(PRICING, basis="served")
    est8 = PricingEngine(build_config(pricing=served_basis)).estimate(
        upstream_provider="up-1", requested=resolver.resolve("qwen-max"), served=srv,
        est_prompt=EST_PROMPT, est_completion=EST_COMPLETION)
    check("A9 basis=served 标记自报参与复算",
          est8.resolved and est8.basis_self_reported is True, f"{est8.basis}/{est8.basis_self_reported}")

    bad = {"plans": [{"id": "bad", "match": {"family": "gpt-4o"}, "mode": "per_gram"}]}
    try:
        build_config(pricing=bad)
        check("A10 非法 mode 配置即报错", False, "未抛错")
    except ValueError as exc:
        check("A10 非法 mode 配置即报错", "per_gram" in str(exc), str(exc))


# ---------------------------------------------------------------- B 记录层
def section_records(tmp: Path) -> None:
    print("\n== B 记录层 W3 填充 ==")
    config, store, recorder, detector, _ = make_env(tmp, "b", backend=FakeBackend(), pricing=PRICING)
    cost = expected_token_cost()
    row = user_call(recorder, FakeUpstream(charged=cost), session_id="sess-b", request_id="rid-b1")
    check("B1 expected_cost 落盘（独立估算口径）",
          row["expected_cost"] is not None and abs(row["expected_cost"] - cost) < 1e-12,
          f"{row['expected_cost']}")
    pricing_evidence = row["evidence"].get("pricing") or {}
    check("B2 evidence.pricing 落盘",
          pricing_evidence.get("plan_id") == "up1-gpt-4o" and pricing_evidence.get("mode") == "per_token"
          and pricing_evidence.get("basis") == "requested",
          json.dumps(pricing_evidence, ensure_ascii=False))

    row2 = user_call(recorder, FakeUpstream(charged=0.01, charge_currency="CNY",
                                            charge_events=[{"ts": "t1", "amount": 0.01, "source": "callback"}]),
                     session_id="sess-b", request_id="rid-b2")
    evidence2 = row2["evidence"]
    check("B3 charge_currency / charge_events 经 evidence_extra 落盘",
          evidence2.get("charge_currency") == "CNY" and isinstance(evidence2.get("charge_events"), list),
          json.dumps({k: evidence2.get(k) for k in ("charge_currency", "charge_events")}, ensure_ascii=False))

    recorder.clock.advance(600)
    session = recorder.snapshot_session("sess-b")
    data = session.to_dict()
    check("B4 session consumption_rate 落盘（Σ expected_cost / 窗口小时）",
          data["consumption_rate"] is not None and data["consumption_rate"] > 0,
          str(data["consumption_rate"]))

    config2, store2, recorder2, _, _ = make_env(tmp, "b2", backend=FakeBackend())
    row3 = user_call(recorder2, FakeUpstream(charged=0.01), session_id="sess-b2", request_id="rid-b3")
    check("B5 未配费率 → expected_cost 为 null（不编造）",
          row3["expected_cost"] is None and (row3["evidence"].get("pricing") or {}).get("resolved") is False,
          str(row3["expected_cost"]))


# ---------------------------------------------------------------- C QTA-01 / QTA-02
def section_cost_rules(tmp: Path) -> None:
    print("\n== C QTA-01 / QTA-02 ==")
    cost = expected_token_cost()

    config, store, recorder, detector, _ = make_env(tmp, "c", backend=FakeBackend(), pricing=PRICING)
    user_call(recorder, FakeUpstream(charged=cost * 1.5), session_id="sess-c1", request_id="rid-c1")
    result = detector.evaluate_session("sess-c1")
    finding = result.findings[0] if result.findings else None
    check("C1 超额 → QTA-01 HIGH",
          finding is not None and finding.rule_id == "QTA-01" and finding.level == "HIGH",
          f"{result.rule_ids} / {finding.level if finding else '-'}")

    user_call(recorder, FakeUpstream(charged=cost * 0.5), session_id="sess-c2", request_id="rid-c2")
    result = detector.evaluate_session("sess-c2")
    finding = result.findings[0] if result.findings else None
    check("C2 少收 → QTA-02 HIGH",
          finding is not None and finding.rule_id == "QTA-02" and finding.level == "HIGH",
          f"{result.rule_ids}")

    user_call(recorder, FakeUpstream(charged=cost * 1.02), session_id="sess-c3", request_id="rid-c3")
    result = detector.evaluate_session("sess-c3")
    check("C3 tol 内干净流量零误报", not result.findings, str(result.rule_ids))

    # 三种计费口径
    cost2 = expected_token_cost(3.0, 12.0, 1.5)
    user_call(recorder, FakeUpstream(charged=cost2 * 2), session_id="sess-c4", request_id="rid-c4",
              upstream_provider="up-2")
    result = detector.evaluate_session("sess-c4")
    check("C4 倍率口径正例命中", result.rule_ids == ["QTA-01"], str(result.rule_ids))

    body = {"model": "deepseek-chat", "messages": [{"role": "user", "content": "hello"}]}
    user_call(recorder, FakeUpstream(served_model="deepseek-chat", charged=0.004),
              session_id="sess-c5", request_id="rid-c5", body=body)
    result = detector.evaluate_session("sess-c5")
    check("C5 per_call 口径正例命中", result.rule_ids == ["QTA-01"], str(result.rule_ids))
    user_call(recorder, FakeUpstream(served_model="deepseek-chat", charged=0.002),
              session_id="sess-c6", request_id="rid-c6", body=body)
    result = detector.evaluate_session("sess-c6")
    check("C6 per_call 口径干净负例零误报", not result.findings, str(result.rule_ids))

    # 根因分解
    reported_cost = 10 / 1e6 * 2.5 + 5 / 1e6 * 10.0
    user_call(recorder, FakeUpstream(charged=reported_cost), session_id="sess-c7", request_id="rid-c7")
    result = detector.evaluate_session("sess-c7")
    hint = result.findings[0].evidence["cost_decomposition"]["hint"] if result.findings else None
    check("C7 hint=token_deviation（自报复算吻合、独立复算偏离）", hint == "token_deviation", str(hint))
    check("C8 与 MDL-04 互链", result.findings and "MDL-04" in result.findings[0].evidence["related_rules"],
          str(result.findings[0].evidence["related_rules"]) if result.findings else "-")

    user_call(recorder, FakeUpstream(charged=cost * 2), session_id="sess-c8", request_id="rid-c8")
    result = detector.evaluate_session("sess-c8")
    hint = result.findings[0].evidence["cost_decomposition"]["hint"] if result.findings else None
    check("C9 hint=rate_or_arithmetic（连自报复算也不吻合）", hint == "rate_or_arithmetic", str(hint))

    # 换模型 + 按实计费：QTA-02 与 MDL-01 同触发（裁定 2：不排除）
    user_call(recorder, FakeUpstream(served_model="gpt-4o-mini-2024-07-18", charged=cost * 0.5),
              session_id="sess-c9", request_id="rid-c9")
    result = detector.evaluate_session("sess-c9")
    finding = result.findings[0] if result.findings else None
    check("C10 served≠requested 时 QTA-02 仍判且互链 MDL-01",
          finding is not None and finding.rule_id == "QTA-02"
          and finding.evidence["served_differs_from_requested"] is True
          and "MDL-01" in finding.evidence["related_rules"],
          f"{result.rule_ids}")

    # basis=served 降级
    served_pricing = dict(PRICING, basis="served")
    config2, store2, recorder2, detector2, _ = make_env(tmp, "c-served", backend=FakeBackend(),
                                                        pricing=served_pricing)
    user_call(recorder2, FakeUpstream(charged=cost * 2), session_id="sess-cs", request_id="rid-cs")
    result = detector2.evaluate_session("sess-cs")
    finding = result.findings[0] if result.findings else None
    check("C11 basis=served → 降级 WARN + human_review，不按 HIGH 定罪",
          finding is not None and finding.rule_id == "QTA-01" and finding.level == "WARN"
          and finding.downgraded_from == "HIGH" and finding.human_review_required is True
          and finding.evidence["pricing"]["basis_self_reported"] is True,
          f"{finding.level if finding else '-'} / {finding.downgraded_from if finding else '-'}")

    # 币种不一致
    config3, store3, recorder3, detector3, _ = make_env(tmp, "c-currency", backend=FakeBackend(),
                                                        pricing=PRICING)
    user_call(recorder3, FakeUpstream(charged=cost * 3, charge_currency="CNY"),
              session_id="sess-cc", request_id="rid-cc")
    result = detector3.evaluate_session("sess-cc")
    check("C12 币种不一致 → marker 不判",
          not result.findings and "currency_mismatch" in markers_of(result), str(markers_of(result)))

    # expected=0 → 绝对差
    zero_pricing = {"plans": [{"id": "free", "match": {"family": "gpt-4o"}, "mode": "per_call",
                               "per_call": 0.0}]}
    config4, store4, recorder4, detector4, _ = make_env(tmp, "c-zero", backend=FakeBackend(),
                                                        pricing=zero_pricing)
    user_call(recorder4, FakeUpstream(charged=0.05), session_id="sess-cz", request_id="rid-cz")
    result = detector4.evaluate_session("sess-cz")
    check("C13 expected=0 时按绝对差判（不除零）", result.rule_ids == ["QTA-01"], str(result.rule_ids))


# ---------------------------------------------------------------- D QTA-03
def section_balance(tmp: Path) -> None:
    print("\n== D QTA-03 ==")
    config, store, recorder, detector, _ = make_env(tmp, "d", backend=FakeBackend())

    user_call(recorder, FakeUpstream(charged=0.01, balance_before=1.0, balance_after=0.99),
              session_id="sess-d1", request_id="rid-d1")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=0.02, balance_before=0.99, balance_after=0.98),
              session_id="sess-d1", request_id="rid-d2")
    result = detector.evaluate_session("sess-d1")
    finding = next((item for item in result.findings if item.rule_id == "QTA-03"), None)
    check("D1 余额差 ≠ actual_charged → QTA-03 HIGH",
          finding is not None and finding.level == "HIGH", f"{result.rule_ids}")
    check("D2 窗口起点不判（无前序快照）", "balance_window_start" in markers_of(result),
          str(markers_of(result)))
    check("D3 evidence 给余额与扣费", finding is not None
          and finding.evidence["declared"]["balance_before"] == 0.99
          and abs(finding.evidence["derived"]["balance_delta"] - 0.01) < 1e-9
          and finding.evidence["derived"]["direction"] == "under",
          json.dumps(finding.evidence["derived"], ensure_ascii=False) if finding else "-")

    user_call(recorder, FakeUpstream(charged=0.01, balance_before=0.99, balance_after=0.98),
              session_id="sess-d2", request_id="rid-d3")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=0.01, balance_before=0.98, balance_after=0.97),
              session_id="sess-d2", request_id="rid-d4")
    result = detector.evaluate_session("sess-d2")
    check("D4 精确对账干净负例零误报",
          not [item for item in result.findings if item.rule_id == "QTA-03"], str(result.rule_ids))

    user_call(recorder, FakeUpstream(charged=0.01, balance_before=1.0, balance_after=0.99),
              session_id="sess-d3", request_id="rid-d5")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=0.01, balance_before=0.5, balance_after=0.49),
              session_id="sess-d3", request_id="rid-d6")
    result = detector.evaluate_session("sess-d3")
    check("D5 窗口不连续（并发/快照丢失）→ 不判",
          not [item for item in result.findings if item.rule_id == "QTA-03"]
          and "balance_window_ambiguous" in markers_of(result), str(markers_of(result)))

    user_call(recorder, FakeUpstream(charged=0.01), session_id="sess-d4", request_id="rid-d7")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=0.01), session_id="sess-d4", request_id="rid-d8")
    result = detector.evaluate_session("sess-d4")
    check("D6 余额缺失 → 不判", "balance_missing" in markers_of(result)
          and not [item for item in result.findings if item.rule_id == "QTA-03"], str(markers_of(result)))

    user_call(recorder, FakeUpstream(charged=0.01, balance_before=1.0, balance_after=0.99),
              session_id="sess-d5", request_id="rid-d9")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=0.01, balance_before=0.99, balance_after=1.05),
              session_id="sess-d5", request_id="rid-d10")
    result = detector.evaluate_session("sess-d5")
    check("D7 余额增加（负余额差）同样判",
          any(item.rule_id == "QTA-03" for item in result.findings), str(result.rule_ids))


# ---------------------------------------------------------------- E QTA-04
def section_duplicate(tmp: Path) -> None:
    print("\n== E QTA-04 ==")
    config, store, recorder, detector, _ = make_env(tmp, "e", backend=FakeBackend())

    user_call(recorder, FakeUpstream(charged=0.01), session_id="sess-e1", request_id="rid-dup")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=0.01), session_id="sess-e1", request_id="rid-dup")
    result = detector.evaluate_session("sess-e1")
    finding = next((item for item in result.findings if item.rule_id == "QTA-04"), None)
    check("E1 同 request_id 两次扣费 → QTA-04 CRITICAL + human_review",
          finding is not None and finding.level == "CRITICAL" and finding.human_review_required is True,
          f"{result.rule_ids}")
    check("E2 evidence 记扣费明细",
          finding is not None and finding.evidence["declared"]["charge_count"] == 2,
          json.dumps(finding.evidence["declared"], ensure_ascii=False) if finding else "-")

    user_call(recorder, FakeUpstream(charged=0.02), session_id="sess-e2", request_id="rid-same")
    user_call(recorder, FakeUpstream(charged=0.02), session_id="sess-e2", request_id="rid-same")
    result = detector.evaluate_session("sess-e2")
    check("E3 完全相同的落盘行（ts+金额）去重后不判",
          not [item for item in result.findings if item.rule_id == "QTA-04"], str(result.rule_ids))

    user_call(recorder, FakeUpstream(charged=0.01, charge_events=[{"ts": "t1", "amount": 0.01},
                                                                  {"ts": "t2", "amount": 0.01}]),
              session_id="sess-e3", request_id="rid-events")
    result = detector.evaluate_session("sess-e3")
    check("E4 charge_events 两次扣费 → 命中",
          any(item.rule_id == "QTA-04" for item in result.findings), str(result.rule_ids))

    for index in range(3):
        user_call(recorder, FakeUpstream(charged=0.01), session_id="sess-e4", request_id=f"rid-ok-{index}")
        recorder.clock.advance(1)
    result = detector.evaluate_session("sess-e4")
    check("E5 不同 request_id 干净负例零误报",
          not [item for item in result.findings if item.rule_id == "QTA-04"], str(result.rule_ids))


# ---------------------------------------------------------------- F QTA-05
def section_usage_missing(tmp: Path) -> None:
    print("\n== F QTA-05 ==")
    config, store, recorder, detector, _ = make_env(tmp, "f", backend=FakeBackend(), pricing=PRICING)

    user_call(recorder, FakeUpstream(charged=0.01, omit_usage=True), session_id="sess-f1", request_id="rid-f1")
    result = detector.evaluate_session("sess-f1")
    finding = next((item for item in result.findings if item.rule_id == "QTA-05"), None)
    check("F1 有扣费无 usage → QTA-05 HIGH",
          finding is not None and finding.level == "HIGH", str(result.rule_ids))

    body = {"model": "deepseek-chat", "messages": [{"role": "user", "content": "hello"}]}
    user_call(recorder, FakeUpstream(served_model="deepseek-chat", charged=0.002, omit_usage=True),
              session_id="sess-f2", request_id="rid-f2", body=body)
    result = detector.evaluate_session("sess-f2")
    check("F2 per_call 豁免（按次计费不需要 usage）",
          not [item for item in result.findings if item.rule_id == "QTA-05"]
          and "usage_not_required" in markers_of(result), str(markers_of(result)))

    user_call(recorder, FakeUpstream(charged=0.01, prompt_tokens=10, completion_tokens=5, total_tokens=15),
              session_id="sess-f3", request_id="rid-f3")
    result = detector.evaluate_session("sess-f3")
    check("F3 usage 齐全干净负例零误报",
          not [item for item in result.findings if item.rule_id == "QTA-05"], str(result.rule_ids))

    user_call(recorder, FakeUpstream(charged=0.01, omit_usage=True), session_id="sess-f4", request_id="rid-f4")
    row = store.read_calls("sess-f4")[-1]
    partial = dict(row)
    partial["total_tokens"] = 15
    partial["request_id"] = "rid-f5"
    partial["ts"] = "2023-11-14T22:14:00.000Z"
    store.append_call(PerCallRecord(**{key: partial[key] for key in PerCallRecord.__dataclass_fields__}))
    result = detector.evaluate_session("sess-f4")
    ids = [item.rule_id for item in result.findings if item.request_id == "rid-f5"]
    check("F4 usage 部分缺失（仅 total）不判 QTA-05", "QTA-05" not in ids, str(ids))


# ---------------------------------------------------------------- G QTA-06
def section_rate(tmp: Path) -> None:
    print("\n== G QTA-06 ==")
    cost = expected_token_cost()
    baselines = {"baselines": [{"id": "up1", "match": {"upstream_provider": "up-1"}, "cost_per_hour": 1e-5}]}

    config, store, recorder, detector, _ = make_env(tmp, "g", backend=FakeBackend(),
                                                    pricing=PRICING, quota=baselines)
    for index in range(3):
        user_call(recorder, FakeUpstream(charged=cost), session_id="sess-g1", request_id=f"rid-g1-{index}")
        recorder.clock.advance(600)
    result = detector.evaluate_session("sess-g1")
    finding = next((item for item in result.findings if item.rule_id == "QTA-06"), None)
    check("G1 消耗率 > 基线×k → QTA-06 HIGH",
          finding is not None and finding.level == "HIGH", str(result.rule_ids))
    check("G2 evidence 给独立金额、覆盖率与基线",
          finding is not None and finding.evidence["independent"]["coverage"] == 1.0
          and finding.evidence["baseline"]["cost_per_hour"] == 1e-5,
          json.dumps(finding.evidence["independent"], ensure_ascii=False) if finding else "-")

    high_baseline = {"baselines": [{"id": "up1", "match": {"upstream_provider": "up-1"},
                                    "cost_per_hour": 100.0}]}
    config2, store2, recorder2, detector2, _ = make_env(tmp, "g2", backend=FakeBackend(),
                                                        pricing=PRICING, quota=high_baseline)
    for index in range(3):
        user_call(recorder2, FakeUpstream(charged=cost), session_id="sess-g2", request_id=f"rid-g2-{index}")
        recorder2.clock.advance(600)
    result = detector2.evaluate_session("sess-g2")
    check("G3 基线内干净负例零误报",
          not [item for item in result.findings if item.rule_id == "QTA-06"], str(result.rule_ids))

    config3, store3, recorder3, detector3, _ = make_env(tmp, "g3", backend=FakeBackend(), pricing=PRICING)
    for index in range(3):
        user_call(recorder3, FakeUpstream(charged=cost), session_id="sess-g3", request_id=f"rid-g3-{index}")
        recorder3.clock.advance(600)
    result = detector3.evaluate_session("sess-g3")
    check("G4 基线未配 → 不判", "baseline_missing" in markers_of(result)
          and not [item for item in result.findings if item.rule_id == "QTA-06"], str(markers_of(result)))

    config4, store4, recorder4, detector4, _ = make_env(tmp, "g4", backend=FakeBackend(),
                                                        pricing=PRICING, quota=baselines)
    for index in range(3):
        user_call(recorder4, FakeUpstream(charged=cost), session_id="sess-g4", request_id=f"rid-g4-{index}")
        recorder4.clock.advance(10)
    result = detector4.evaluate_session("sess-g4")
    check("G5 窗口不足 → 不判", "window_too_short" in markers_of(result)
          and not [item for item in result.findings if item.rule_id == "QTA-06"], str(markers_of(result)))

    unpriced = {"model": "qwen-max", "messages": [{"role": "user", "content": "hello"}]}
    config5, store5, recorder5, detector5, _ = make_env(tmp, "g5", backend=FakeBackend(),
                                                        pricing=PRICING, quota=baselines)
    for index in range(3):
        user_call(recorder5, FakeUpstream(charged=cost), session_id="sess-g5", request_id=f"rid-g5-{index}")
        recorder5.clock.advance(600)
    user_call(recorder5, FakeUpstream(served_model="qwen-max", charged=0.01),
              session_id="sess-g5", request_id="rid-g5-x", body=unpriced)
    recorder5.clock.advance(600)
    result = detector5.evaluate_session("sess-g5")
    check("G6 覆盖率不足 → 不判", "rate_coverage_low" in markers_of(result)
          and not [item for item in result.findings if item.rule_id == "QTA-06"], str(markers_of(result)))

    ambiguous = {"baselines": [
        {"id": "a", "match": {"upstream_provider": "up-1"}, "cost_per_hour": 1e-5},
        {"id": "b", "match": {"upstream_provider": "up-1"}, "cost_per_hour": 2e-5},
    ]}
    config6, store6, recorder6, detector6, _ = make_env(tmp, "g6", backend=FakeBackend(),
                                                        pricing=PRICING, quota=ambiguous)
    for index in range(3):
        user_call(recorder6, FakeUpstream(charged=cost), session_id="sess-g6", request_id=f"rid-g6-{index}")
        recorder6.clock.advance(600)
    result = detector6.evaluate_session("sess-g6")
    check("G7 基线歧义 → 不判", "baseline_ambiguous" in markers_of(result), str(markers_of(result)))


# ---------------------------------------------------------------- H 不可判汇总
def section_undecidable(tmp: Path) -> None:
    print("\n== H 不可判场景 ==")
    cost = expected_token_cost()

    config, store, recorder, detector, _ = make_env(tmp, "h", backend=FakeBackend(), pricing=PRICING)
    user_call(recorder, FakeUpstream(charged=cost * 5), session_id="sess-h1", request_id="rid-h1",
              body={"model": "qwen-max", "messages": [{"role": "user", "content": "hello"}]})
    result = detector.evaluate_session("sess-h1")
    check("H1 费率未命中 → 不产 Finding", not result.findings
          and "pricing_unresolved" in markers_of(result), str(markers_of(result)))

    user_call(recorder, FakeUpstream(served_model="my-custom-model", charged=cost * 5),
              session_id="sess-h2", request_id="rid-h2",
              body={"model": "my-custom-model", "messages": [{"role": "user", "content": "hello"}]})
    result = detector.evaluate_session("sess-h2")
    check("H2 表外族 → 不产 Finding", not result.findings, str(result.rule_ids))

    ambiguous = {"plans": [
        {"id": "p1", "match": {"family": "gpt-4o"}, "mode": "per_call", "per_call": 0.01},
        {"id": "p2", "match": {"family": "gpt-4o"}, "mode": "per_call", "per_call": 0.02},
    ]}
    config2, store2, recorder2, detector2, _ = make_env(tmp, "h2", backend=FakeBackend(), pricing=ambiguous)
    user_call(recorder2, FakeUpstream(charged=1.0), session_id="sess-h3", request_id="rid-h3")
    result = detector2.evaluate_session("sess-h3")
    check("H3 费率歧义 → 不产 Finding", not result.findings
          and "pricing_ambiguous" in markers_of(result), str(markers_of(result)))

    claude_pricing = {"plans": [{"id": "claude", "match": {"family": "claude-3.5-sonnet"},
                                 "mode": "per_token", "rate_in_per_1m": 3.0, "rate_out_per_1m": 15.0}]}
    config3, store3, recorder3, detector3, _ = make_env(tmp, "h3", disable_backend=True,
                                                        pricing=claude_pricing)
    user_call(recorder3, FakeUpstream(served_model="claude-3-5-sonnet-20241022", charged=1.0),
              session_id="sess-h4", request_id="rid-h4",
              body={"model": "claude-3-5-sonnet", "messages": [{"role": "user", "content": "hello"}]})
    result = detector3.evaluate_session("sess-h4")
    check("H4 approximate 不参与 QTA 判定（只留痕）",
          not result.findings and "cost_unestimable" in markers_of(result), str(markers_of(result)))

    config4, store4, recorder4, detector4, _ = make_env(tmp, "h4", disable_backend=True, pricing=PRICING)
    user_call(recorder4, FakeUpstream(charged=1.0), session_id="sess-h5", request_id="rid-h5")
    result = detector4.evaluate_session("sess-h5")
    check("H5 tokenizer 不可用 → 不产 Finding", not result.findings
          and "cost_unestimable" in markers_of(result), str(markers_of(result)))

    config5, store5, recorder5, detector5, _ = make_env(tmp, "h5", backend=FakeBackend(), pricing=PRICING)
    user_call(recorder5, FakeUpstream(), session_id="sess-h6", request_id="rid-h6")
    result = detector5.evaluate_session("sess-h6")
    check("H6 无扣费 → 不产 Finding", not result.findings
          and "charge_missing" in markers_of(result), str(markers_of(result)))


# ---------------------------------------------------------------- I 可复算与阈值
def section_replay(tmp: Path) -> None:
    print("\n== I 可复算与阈值可配 ==")
    cost = expected_token_cost()
    config, store, recorder, detector, _ = make_env(tmp, "i", backend=FakeBackend(), pricing=PRICING)
    user_call(recorder, FakeUpstream(charged=cost * 2), session_id="sess-i1", request_id="rid-i1")
    recorder.clock.advance(1)
    user_call(recorder, FakeUpstream(charged=cost * 0.4, balance_before=1.0, balance_after=0.5),
              session_id="sess-i1", request_id="rid-i2")

    path = store.calls_path("sess-i1")
    before = path.read_bytes()
    first = detector.evaluate_session("sess-i1").to_dict()
    second = detector.evaluate_session("sess-i1").to_dict()
    check("I1 同 calls.jsonl 重放两次逐键一致", first == second, f"{len(first['findings'])} findings")
    check("I2 判定无副作用（不写记录）", path.read_bytes() == before, f"{len(before)} 字节")

    loose = build_config(pricing=PRICING, thresholds={"QTA-01": {"tol": 2.0, "abs_tol": 1e-6}})
    detector_loose = QuotaDetector(loose, store)
    result = detector_loose.evaluate_session("sess-i1")
    check("I3 放宽 QTA-01 tol → 超额不再命中",
          not [item for item in result.findings if item.rule_id == "QTA-01"], str(result.rule_ids))

    loose_abs = build_config(pricing=PRICING,
                             thresholds={"QTA-03": {"mode": "exact", "abs_tol": 1.0, "rel_tol": 0.0}})
    result = QuotaDetector(loose_abs, store).evaluate_session("sess-i1")
    check("I4 放宽 QTA-03 abs_tol → 余额不符不再命中",
          not [item for item in result.findings if item.rule_id == "QTA-03"], str(result.rule_ids))

    dup_store = RecordStore(tmp / "i-dup", snapshot="hash")
    dup_config = build_config(pricing=PRICING, thresholds={"QTA-04": {"min_charges": 3}})
    recorder_dup = Recorder(dup_config, store=dup_store, clock=FakeClock(),
                            id_factory=lambda: "rid", tokenizer=Tokenizer(dup_config, backend=FakeBackend()))
    user_call(recorder_dup, FakeUpstream(charged=0.01), session_id="sess-i2", request_id="rid-dup")
    recorder_dup.clock.advance(1)
    user_call(recorder_dup, FakeUpstream(charged=0.01), session_id="sess-i2", request_id="rid-dup")
    result = QuotaDetector(dup_config, dup_store).evaluate_session("sess-i2")
    check("I5 提高 QTA-04 min_charges → 两次扣费不再命中",
          not [item for item in result.findings if item.rule_id == "QTA-04"], str(result.rule_ids))

    baselines = {"baselines": [{"id": "up1", "match": {"upstream_provider": "up-1"}, "cost_per_hour": 1e-5}]}
    rate_store = RecordStore(tmp / "i-rate", snapshot="hash")
    rate_config = build_config(pricing=PRICING, quota=baselines,
                               thresholds={"QTA-06": {"baseline_k": 1000, "min_window_ms": 300000,
                                                      "min_coverage": 0.8}})
    recorder_rate = Recorder(rate_config, store=rate_store, clock=FakeClock(),
                             id_factory=lambda: "rid", tokenizer=Tokenizer(rate_config, backend=FakeBackend()))
    for index in range(3):
        user_call(recorder_rate, FakeUpstream(charged=cost), session_id="sess-i3",
                  request_id=f"rid-i3-{index}")
        recorder_rate.clock.advance(600)
    result = QuotaDetector(rate_config, rate_store).evaluate_session("sess-i3")
    check("I6 提高 QTA-06 baseline_k → 消耗率不再命中",
          not [item for item in result.findings if item.rule_id == "QTA-06"], str(result.rule_ids))

    short_config = build_config(pricing=PRICING, quota=baselines,
                                thresholds={"QTA-06": {"baseline_k": 3, "min_window_ms": 86400000,
                                                       "min_coverage": 0.8}})
    result = QuotaDetector(short_config, rate_store).evaluate_session("sess-i3")
    check("I7 提高 min_window_ms → 窗口不足不判", "window_too_short" in markers_of(result),
          str(markers_of(result)))

    cover_config = build_config(pricing=PRICING, quota=baselines,
                                thresholds={"QTA-06": {"baseline_k": 3, "min_window_ms": 300000,
                                                       "min_coverage": 1.0}})
    mixed_store = RecordStore(tmp / "i-cover", snapshot="hash")
    recorder_mixed = Recorder(cover_config, store=mixed_store, clock=FakeClock(),
                              id_factory=lambda: "rid", tokenizer=Tokenizer(cover_config, backend=FakeBackend()))
    for index in range(3):
        user_call(recorder_mixed, FakeUpstream(charged=cost), session_id="sess-i4",
                  request_id=f"rid-i4-{index}")
        recorder_mixed.clock.advance(600)
    user_call(recorder_mixed, FakeUpstream(served_model="qwen-max", charged=0.01),
              session_id="sess-i4", request_id="rid-i4-x",
              body={"model": "qwen-max", "messages": [{"role": "user", "content": "hello"}]})
    recorder_mixed.clock.advance(600)
    result = QuotaDetector(cover_config, mixed_store).evaluate_session("sess-i4")
    check("I8 提高 min_coverage → 覆盖率不足不判", "rate_coverage_low" in markers_of(result),
          str(markers_of(result)))


# ---------------------------------------------------------------- J canary 排除与配额
def section_canary(tmp: Path) -> None:
    print("\n== J canary 排除与配额 ==")
    config, store, recorder, detector, _ = make_env(tmp, "j", backend=FakeBackend(), pricing=PRICING)
    canary_rows = store.read_calls(config.canary_session_id)
    runner = CanaryRunner(config, recorder, FakeUpstream())
    runner.run_suite({"requested_family": "gpt-4o", "requested_model_raw": "gpt-4o",
                      "route": "/v1/chat/completions", "upstream_provider": "up-1",
                      "served_model": "gpt-4o-2024-08-06"}, "sess-j", "rid-j")
    result = detector.evaluate_session(config.canary_session_id)
    check("J1 canary 会话对账排除", not result.findings
          and "canary_session_excluded" in markers_of(result), str(markers_of(result)))
    check("J2 canary 记录已落盘", len(store.read_calls(config.canary_session_id)) > len(canary_rows),
          f"{len(store.read_calls(config.canary_session_id))} 条")

    quota = {"max_calls_per_session": 1, "max_cost_per_session": 0.5, "max_calls_per_hour": 200,
             "on_exceed": "skip"}
    config2, store2, recorder2, _, _ = make_env(tmp, "j2", backend=FakeBackend(),
                                                canary_quota=quota)
    model_detector = ModelConsistencyDetector(config2, store2)
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06")
    runner2 = CanaryRunner(config2, recorder2, upstream)
    row = user_call(recorder2, upstream, session_id="sess-j2", request_id="rid-j2")
    model_detector.evaluate_call(row, canary=runner2)          # 首次复核：执行探针
    executed_after_first = upstream.calls
    row2 = user_call(recorder2, FakeUpstream(served_model="gpt-4o-mini-2024-07-18"),
                     session_id="sess-j2", request_id="rid-j2b")
    result = model_detector.evaluate_call(row2, canary=runner2)   # 新 subject：配额已超 → 拦截
    check("J3 配额超限 → 探针不执行（不烧额度）",
          upstream.calls == executed_after_first, f"{executed_after_first} → {upstream.calls}")
    blocked = [item for item in store2.read_calls(config2.canary_session_id)
               if (item.get("fingerprint") or {}).get("canary", {}).get("blocked_by")]
    check("J4 被拦下的复核仍落记录（可复算）", bool(blocked),
          f"{len(blocked)} 条 / {blocked[0]['fingerprint']['canary']['error'] if blocked else '-'}")
    mdl03 = next((item for item in result.findings if item.rule_id == "MDL-03"), None)
    check("J5 配额超限 → MDL-03 降级 WARN + human_review，不出现 CRITICAL",
          mdl03 is not None and mdl03.level == "WARN" and mdl03.downgraded_from == "CRITICAL"
          and mdl03.human_review_required is True
          and not [item for item in result.findings if item.level == "CRITICAL"],
          f"{[item.level for item in result.findings]}")
    check("J6 配额用量只计已执行探针",
          runner2.quota_state()["calls"] == executed_after_first - 1,
          f"quota={runner2.quota_state()}")


# ---------------------------------------------------------------- K W2 三约束
def section_w2_constraints(tmp: Path) -> None:
    print("\n== K W2 三约束落地 ==")
    config = load_config(CONFIG_PATH)
    statuses = {probe["id"]: probe_status(probe) for probe in config.canary["probes"]}
    check("K1 探针显式 status（P3 disabled / P6 unimplemented）",
          statuses["P1"] == "enabled" and statuses["P3"] == "disabled"
          and statuses["P6"] == "unimplemented", json.dumps(statuses, ensure_ascii=False))

    config2, store2, recorder2, _, _ = make_env(tmp, "k", backend=FakeBackend())
    runner = CanaryRunner(config2, recorder2, FakeUpstream(logprobs=False))
    probes = runner.applicable_probes("gpt-4o")
    ids = sorted(item["id"] for item in probes)
    check("K2 关闭/未实现探针不进入断言集", ids == ["P1", "P2", "P4", "P5"], str(ids))

    suite = runner.run_suite({"requested_family": "gpt-4o", "requested_model_raw": "gpt-4o",
                              "route": "/v1/chat/completions", "upstream_provider": "up-1",
                              "served_model": "gpt-4o-2024-08-06"}, "sess-k", "rid-k")
    check("K3 pass_rate 分母只算启用且适用探针（0.75 = 3/4）",
          suite.pass_rate == 0.75 and len(suite.applicable) == 4,
          f"{suite.pass_rate} / {len(suite.applicable)}")

    detector = ModelConsistencyDetector(config2, store2)
    inflated = FakeUpstream(prompt_tokens=500, completion_tokens=500)
    for index in range(5):
        user_call(recorder2, inflated, session_id="sess-k2", request_id=f"rid-k2-{index}")
        recorder2.clock.advance(1)
    result = detector.evaluate_session("sess-k2")
    finding = next((item for item in result.findings if item.rule_id == "MDL-04"), None)
    check("K4 MDL-04 evidence 记持续超标累计与最新偏差",
          finding is not None and finding.evidence["over_limit_total"] == 5
          and finding.evidence["latest_abs_deviation"] is not None
          and finding.evidence["latest_direction"] == "over",
          json.dumps({key: finding.evidence[key] for key in
                      ("over_limit_total", "latest_abs_deviation", "latest_direction")},
                     ensure_ascii=False) if finding else "-")
    check("K5 只报一条 Finding（每会话每族一次）",
          len([item for item in result.findings if item.rule_id == "MDL-04"]) == 1,
          str(result.rule_ids))


# ---------------------------------------------------------------- L 规则表同源
def section_rules_md(tmp: Path) -> None:
    print("\n== L 规则表 md 同源 ==")
    text = render_rules_md(load_config(CONFIG_PATH))
    target = ROOT / "rules-table.md"
    check("L1 rules-table.md 与配置同源", target.is_file() and target.read_text(encoding="utf-8") == text)

    def run_gen(args: list[str]) -> tuple[int, str]:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = gen_rules_main(args)
        return code, buffer.getvalue().strip()

    code, out = run_gen(["--check"])
    check("L2 --check 通过", code == 0, out)
    tampered = tmp / "rules-table-tampered.md"
    tampered.write_text(text + "篡改\n", encoding="utf-8")
    code, out = run_gen(["--check", "--output", str(tampered)])
    check("L3 篡改后 --check 失败", code == 1, out)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="rtdetect-w3-") as tmpdir:
        tmp = Path(tmpdir)
        section_pricing()
        section_records(tmp)
        section_cost_rules(tmp)
        section_balance(tmp)
        section_duplicate(tmp)
        section_usage_missing(tmp)
        section_rate(tmp)
        section_undecidable(tmp)
        section_replay(tmp)
        section_canary(tmp)
        section_w2_constraints(tmp)
        section_rules_md(tmp)

    failed = [name for name, ok, _ in RESULTS if not ok]
    print(f"\n合计 {len(RESULTS)} 项：{len(RESULTS) - len(failed)} PASS / {len(failed)} FAIL")
    if failed:
        print("FAIL 清单：")
        for name in failed:
            print(f"  - {name}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
