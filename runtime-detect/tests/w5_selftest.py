#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w5_selftest.py — W5（告警与处理）自检。

用法：
    C:\\python\\python.exe runtime-detect\\tests\\w5_selftest.py

写临时目录，不触碰仓库归档；任一 FAIL → exit 1。
覆盖：event schema 与词表封闭 / dedup 与同源归并 / 分级路由与限流 /
处理决策引擎与 fail-closed·fail-open 边界 / 端到端可复算与无副作用 / 规则表同源。
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # runtime-detect/
sys.path.insert(0, str(ROOT))

from rtdetect import (  # noqa: E402
    ACTION_NAMES,
    EVENT_FIELDS,
    POLICY,
    ActionEngine,
    ActionHookMissing,
    AlertRouter,
    BehaviorDetector,
    Config,
    EventBuilder,
    QuotaDetector,
    RecordStore,
    Recorder,
    SuppressionRegistry,
    Tokenizer,
    build_finding,
    instrument_call,
    load_config,
)
from rtdetect.gen_rules_md import main as gen_rules_main  # noqa: E402
from rtdetect.gen_rules_md import render as render_rules_md  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
CONFIG_PATH = ROOT / "detect_config.yaml"
REQ = {"model": "gpt-4o", "messages": [{"role": "user", "content": "查一下今天的订单"}]}


def check(name: str, ok, detail: str = "") -> bool:
    good = bool(ok)
    RESULTS.append((name, good, detail))
    print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return good


def build_config(**mutations) -> Config:
    raw = copy.deepcopy(load_config(CONFIG_PATH).raw)
    for path, value in mutations.items():
        node = raw
        keys = path.split("__")
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        node[keys[-1]] = value
    return Config(raw, CONFIG_PATH)


def finding(config: Config, rule_id: str, *, ts="2026-01-01T00:00:00.000Z", subject="s",
            session_id="sess-1", request_id=None, evidence=None, downgraded_from=None,
            human_review_required=None):
    return build_finding(
        rule=config.rule(rule_id), ts=ts, subject=subject, session_id=session_id,
        request_id=request_id, searched_scope={"scope": "test"},
        evidence=evidence or {}, threshold_snapshot=dict(config.rule(rule_id).threshold),
        downgraded_from=downgraded_from, human_review_required=human_review_required,
    )


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeUpstream:
    def __init__(self, *, content="今天的订单已经处理完毕。", error_code=None, status=200,
                 charged=None) -> None:
        self.content = content
        self.error_code = error_code
        self.status = status
        self.charged = charged

    def __call__(self, body: dict) -> dict:
        envelope = {
            "status": self.status,
            "headers": {"content-type": "application/json"},
            "body": {
                "model": "gpt-4o-2024-08-06",
                "choices": [{"message": {"content": self.content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        }
        if self.error_code:
            envelope["error_code"] = self.error_code
        if self.charged is not None:
            envelope["actual_charged"] = self.charged
        return envelope


class FakeEncoding:
    """测试替身：1 字符 = 1 token（与 w2/w3/w4 自检同口径，不依赖 tiktoken）。"""

    def encode(self, text: str) -> list:
        return list(text or "")


class FakeBackend:
    def get_encoding(self, name: str) -> FakeEncoding:
        return FakeEncoding()


# ---------------------------------------------------------------- A event 映射
def section_events(tmp: Path) -> None:
    print("\n== A event 映射与词表封闭 ==")
    config = build_config()
    builder = EventBuilder(config)

    event = builder.build_one(finding(config, "MDL-01", request_id="rid-1"))
    check("A1 event 键集合与 schema 一致（封闭）", tuple(event) == EVENT_FIELDS, str(list(event)[:5]))
    check("A2 level / category / rule_id 取自规则表",
          event["level"] == "HIGH" and event["category"] == "model" and event["rule_id"] == "MDL-01")
    check("A3 未知值一律 null（无 store 时不编造）",
          event["requested_model"] is None and event["served_model"] is None
          and event["expected_cost"] is None and event["actual_charged"] is None
          and event["delta"] is None and event["tokens"]["prompt"] is None)
    check("A4 action_taken 初始为 null，留给决策引擎填", event["action_taken"] is None)

    bad_rule = finding(config, "MDL-01")
    bad_rule.rule_id = "MDL-99"
    try:
        EventBuilder(config).build_one(bad_rule)
        check("A5 自造 rule_id → 抛错", False, "未抛错")
    except ValueError as exc:
        check("A5 自造 rule_id → 抛错", "不在规则表" in str(exc), str(exc)[:40])

    bad_level = finding(config, "MDL-01")
    bad_level.level = "SEVERE"
    try:
        EventBuilder(config).build_one(bad_level)
        check("A6 非法 level → 抛错", False, "未抛错")
    except ValueError as exc:
        check("A6 非法 level → 抛错", "不在词表" in str(exc), str(exc)[:40])

    bad_category = finding(config, "MDL-01")
    bad_category.category = "quota"
    try:
        EventBuilder(config).build_one(bad_category)
        check("A7 category 与规则表不一致 → 抛错", False, "未抛错")
    except ValueError as exc:
        check("A7 category 与规则表不一致 → 抛错", "不一致" in str(exc), str(exc)[:40])

    registry = SuppressionRegistry()
    critical = EventBuilder(config, registry=registry).build_one(
        finding(config, "QTA-04", human_review_required=False))
    check("A8 CRITICAL 强制 human_review_required=true 并登记",
          critical["human_review_required"] is True
          and any(item["kind"] == "forced_human_review" for item in registry.entries),
          str([item["kind"] for item in registry.entries]))

    registry2 = SuppressionRegistry()
    downgraded = EventBuilder(config, registry=registry2).build_one(
        finding(config, "MDL-03", downgraded_from="CRITICAL"))
    check("A9 降级 Finding → 登记 downgrade 理由",
          downgraded["level"] == "WARN" and downgraded["human_review_required"] is True
          and any(item["kind"] == "downgrade" for item in registry2.entries),
          str([item["reason"] for item in registry2.entries]))

    twice = [EventBuilder(config).build_one(finding(config, "BHV-01")) for _ in range(2)]
    check("A10 event_id 由内容派生，同输入两次一致", twice[0] == twice[1], twice[0]["event_id"])


# ---------------------------------------------------------------- B dedup 与归并
def section_dedup(tmp: Path) -> None:
    print("\n== B dedup 与同源归并 ==")
    config = build_config()
    builder = EventBuilder(config)
    findings = [
        finding(config, "MDL-04", subject="usage|gpt-4o", evidence={"related_rules": ["QTA-01"]}),
        finding(config, "QTA-01", subject="usage|gpt-4o", evidence={"related_rules": ["MDL-04"]}),
        finding(config, "BHV-01", subject="prompt|abc|def", evidence={"related_rules": ["BHV-02"]}),
    ]
    events = builder.build(findings)
    check("B1 归并不抑制：event 数 = finding 数", len(events) == 3, str(len(events)))
    check("B2 dedup_key = session|rule|subject",
          events[0]["dedup_key"] == "sess-1|MDL-04|usage|gpt-4o", events[0]["dedup_key"])
    check("B3 同 (session, subject) → 同 root_cause_id",
          events[0]["root_cause_id"] == events[1]["root_cause_id"]
          and events[0]["root_cause_id"] != events[2]["root_cause_id"])
    check("B4 related_rule_ids 互链汇总",
          events[0]["related_rule_ids"] == ["QTA-01"] and events[1]["related_rule_ids"] == ["MDL-04"],
          str([item["related_rule_ids"] for item in events]))

    groups = EventBuilder.group_root_causes(events)
    by_id = {item["root_cause_id"]: item for item in groups}
    merged = by_id[events[0]["root_cause_id"]]
    check("B5 根因视图汇总 rule_ids / level / event_ids",
          merged["rule_ids"] == ["MDL-04", "QTA-01"] and merged["level"] == "HIGH"
          and len(merged["event_ids"]) == 2, json.dumps(merged["rule_ids"]))

    mixed = builder.build([
        finding(config, "MDL-02", subject="x"),
        finding(config, "QTA-04", subject="x"),
    ])
    group = EventBuilder.group_root_causes(mixed)[0]
    check("B6 根因 level 取最高档（CRITICAL > WARN）", group["level"] == "CRITICAL", group["level"])


# ---------------------------------------------------------------- C 路由
def section_routing(tmp: Path) -> None:
    print("\n== C 分级路由与限流 ==")
    config = build_config()
    registry = SuppressionRegistry()
    router = AlertRouter(config, registry)
    builder = EventBuilder(config, registry)

    warn = builder.build_one(finding(config, "MDL-02"))
    high = builder.build_one(finding(config, "MDL-01"))
    critical = builder.build_one(finding(config, "QTA-04"))
    result = router.route([warn, high, critical])
    channels = {item["rule_id"]: item["channels"] for item in result["dispatched"]}
    check("C1 WARN 仅日志", channels["MDL-02"] == ["log"], str(channels["MDL-02"]))
    check("C2 HIGH 即时通知", channels["MDL-01"] == ["log", "notify"], str(channels["MDL-01"]))
    check("C3 CRITICAL 强通知 + 挂起 + human_review",
          channels["QTA-04"] == ["log", "notify", "pager"]
          and result["suspend_sessions"] == ["sess-1"]
          and all(item["human_review_required"] for item in result["dispatched"]
                  if item["level"] == "CRITICAL"), str(channels["QTA-04"]))

    repeats = [builder.build_one(finding(config, "MDL-01", ts=f"2026-01-01T00:0{index}:00.000Z"))
               for index in range(5)]
    limited = router.route(repeats)
    notified = [item for item in limited["dispatched"] if "notify" in item["channels"]]
    check("C4 HIGH 限流：窗口内超 max_per_key 降为仅日志并登记",
          len(notified) == 3 and len(limited["suppressed"]) == 2
          and any(item["kind"] == "rate_limited" for item in registry.entries),
          f"通知 {len(notified)} / 抑制 {len(limited['suppressed'])}")

    crit_repeats = [builder.build_one(finding(config, "QTA-04", ts=f"2026-01-01T00:0{index}:00.000Z"))
                    for index in range(5)]
    crit_result = router.route(crit_repeats)
    check("C5 CRITICAL 不限流（强通知必须送达）",
          all("pager" in item["channels"] for item in crit_result["dispatched"])
          and not crit_result["suppressed"], str(len(crit_result["dispatched"])))

    fresh = [EventBuilder(config).build_one(finding(config, "MDL-01")) for _ in range(2)]
    first = AlertRouter(config).route(fresh, history=[("sess-1|MDL-01|s", 0)])
    second = AlertRouter(config).route(copy.deepcopy(fresh), history=[("sess-1|MDL-01|s", 0)])
    check("C6 路由可复算（同 events + history 两次一致）", first == second)

    for name, mutation in (
        ("WARN 加 notify", {"alerts__routing": {"INFO": ["log"], "WARN": ["log", "notify"],
                                                "HIGH": ["log", "notify"],
                                                "CRITICAL": ["log", "notify", "pager"]}}),
        ("HIGH 去掉 notify", {"alerts__routing": {"INFO": ["log"], "WARN": ["log"],
                                                  "HIGH": ["log"],
                                                  "CRITICAL": ["log", "notify", "pager"]}}),
        ("CRITICAL 去掉 pager", {"alerts__routing": {"INFO": ["log"], "WARN": ["log"],
                                                     "HIGH": ["log", "notify"],
                                                     "CRITICAL": ["log", "notify"]}}),
    ):
        try:
            build_config(**mutation)
            check(f"C7 配置不放宽闸门：{name} → 抛错", False, "未抛错")
        except ValueError as exc:
            check(f"C7 配置不放宽闸门：{name} → 抛错", True, str(exc)[:48])

    try:
        build_config(alerts__telemetry={"fail_open": False})
        check("C8 遥测 fail_open=false → 抛错", False, "未抛错")
    except ValueError as exc:
        check("C8 遥测 fail_open=false → 抛错", True, str(exc)[:48])


# ---------------------------------------------------------------- D 决策引擎
def section_actions(tmp: Path) -> None:
    print("\n== D 处理决策引擎与 fail-closed / fail-open ==")
    config = build_config()
    builder = EventBuilder(config)
    engine = ActionEngine(config)

    def decide(rule_id: str, **kwargs):
        event = builder.build_one(finding(config, rule_id, **kwargs))
        return event, engine.decide([event])[0]

    _, mdl01 = decide("MDL-01")
    check("D1 MDL-01 → block_route（fail-closed）",
          mdl01["actions"] == ["block_route"] and mdl01["fail_mode"] == "closed", str(mdl01["actions"]))
    _, qta01 = decide("QTA-01")
    check("D2 QTA-01 → 挂起重试 + 对账工单 + 冻结计费",
          qta01["actions"] == ["suspend_retry", "reconcile_ticket", "freeze_billing"]
          and qta01["fail_mode"] == "closed", str(qta01["actions"]))
    _, qta02 = decide("QTA-02")
    check("D3 QTA-02/03/05 与 MDL-04 → 对账修正登记 + 人工复核（fail-open 动作）",
          qta02["actions"] == ["reconcile_register", "human_review"]
          and qta02["fail_mode"] == "open", str(qta02["actions"]))
    _, qta06 = decide("QTA-06")
    check("D3b QTA-06 → 异常消耗止血：限流 + 挂起重试 + 人工复核（fail-closed）",
          qta06["actions"] == ["throttle", "suspend_retry", "human_review"]
          and qta06["fail_mode"] == "closed", str(qta06["actions"]))
    _, bhv01 = decide("BHV-01")
    check("D4 BHV-01~04 → 熔断 + 进展检查点 + 限重试 + 冷却",
          bhv01["actions"] == ["circuit_break", "progress_checkpoint", "limit_retry", "cooldown"],
          str(bhv01["actions"]))
    _, bhv05 = decide("BHV-05")
    check("D5 BHV-05 → 强制指数退避 + 超 K 终止",
          bhv05["actions"] == ["force_backoff", "terminate_after_k"]
          and bhv05["params"]["max_retry_k"] == 5, str(bhv05["actions"]))

    event, bhv04 = decide("BHV-04", evidence={"declared": {"tokens": 60000}})
    check("D6 CRITICAL 追加 human_review",
          "human_review" in bhv04["actions"] and event["human_review_required"] is True,
          str(bhv04["actions"]))

    over = builder.build_one(finding(config, "BHV-03", evidence={"declared": {"tokens": 900000}}))
    decision = engine.decide([over])[0]
    check("D7 超预算追加 budget_terminate",
          "budget_terminate" in decision["actions"] and decision["over_budget"] is True,
          str(decision["actions"]))

    event, mdl02 = decide("MDL-02")
    check("D8 WARN 级（MDL-02）无动作，action_taken=none",
          mdl02["actions"] == [] and event["action_taken"] == "none", event["action_taken"])

    events = [builder.build_one(finding(config, "QTA-01")) for _ in range(2)]
    check("D9 决策可复算（同输入两次逐键一致）",
          engine.decide(copy.deepcopy(events)) == engine.decide(copy.deepcopy(events)))

    executed = engine.apply(engine.decide([builder.build_one(finding(config, "MDL-01"))]))
    check("D10 enforce=false → 只记录决策不执行", executed[0]["executed"] == [])

    enforcing = ActionEngine(build_config(alerts__actions={"enforce": True}))
    try:
        enforcing.apply(enforcing.decide([builder.build_one(finding(config, "MDL-01"))]))
        check("D11 enforce=true 缺 fail-closed 钩子 → 抛错", False, "未抛错")
    except ActionHookMissing as exc:
        check("D11 enforce=true 缺 fail-closed 钩子 → 抛错", "block_route" in str(exc), str(exc)[:40])

    calls: list[str] = []
    enforcing.register("block_route", lambda decision: calls.append(decision["rule_id"]))
    enforcing.apply(enforcing.decide([builder.build_one(finding(config, "MDL-01"))]))
    check("D12 注册钩子后动作被执行", calls == ["MDL-01"], str(calls))

    registry = SuppressionRegistry()
    skipping = ActionEngine(build_config(alerts__actions={"enforce": True}), registry)
    skipping.apply(skipping.decide([builder.build_one(finding(config, "BHV-01"))]))
    check("D13 非 fail-closed 动作缺钩子 → 跳过并登记",
          any(item["kind"] == "action_skipped" for item in registry.entries),
          str([item["reason"] for item in registry.entries][:1]))

    try:
        engine.register("rm_rf", lambda decision: None)
        check("D14 未知动作名 → 抛错", False, "未抛错")
    except ValueError as exc:
        check("D14 未知动作名 → 抛错", "未知动作名" in str(exc), str(exc)[:40])

    registry2 = SuppressionRegistry()
    fault = ActionEngine(config, registry2).telemetry_fault(TimeoutError("read timeout"),
                                                           session_id="sess-1")
    check("D15 遥测瞬时故障 → fail-open WARN + 登记，不产规则 event",
          fault["level"] == "WARN" and fault["fail_open"] is True and "rule_id" not in fault
          and any(item["kind"] == "telemetry_fault" for item in registry2.entries), fault["reason"])

    check("D16 动作词表封闭且策略覆盖全部规则",
          set(ACTION_NAMES) >= {name for actions in POLICY.values() for name in actions}
          and set(POLICY) == set(config.rules), str(len(config.rules)))


# ---------------------------------------------------------------- E 端到端
def section_end_to_end(tmp: Path) -> None:
    print("\n== E 端到端（检测 → event → 路由 → 决策）==")
    config = build_config()
    store = RecordStore(tmp / "e2e", snapshot="hash")
    recorder = Recorder(config, store=store, clock=FakeClock(), id_factory=lambda: "rid")
    for index in range(3):
        instrument_call(recorder, FakeUpstream(), body=REQ, session_id="sess-e2e",
                        request_id=f"rid-e2e-{index}", agent_id="agent-1",
                        route="/v1/chat/completions", upstream_provider="up-1")
        recorder.clock.advance(1)
    for name, args in [("search", {"q": "a"}), ("read", {"p": "b"}),
                       ("search", {"q": "a"}), ("read", {"p": "b"})]:
        recorder.record_tool("sess-e2e", name, args, {"ok": True})

    findings = (BehaviorDetector(config, store).evaluate_session("sess-e2e").findings
                + QuotaDetector(config, store).evaluate_session("sess-e2e").findings)
    before = {path: path.read_bytes() for path in sorted((tmp / "e2e").rglob("*")) if path.is_file()}

    registry = SuppressionRegistry()
    events = EventBuilder(config, store, registry).build(findings)
    routed = AlertRouter(config, registry).route(events)
    decisions = ActionEngine(config, registry).decide(events)

    check("E1 端到端产出 event（规则命中 → event）", len(events) == len(findings) and events,
          str([item["rule_id"] for item in events]))
    check("E2 event 补齐 per-call 模型与 token（有 store 时不编造）",
          any(item["requested_model"] == "gpt-4o" for item in events)
          and any(item["tokens"]["prompt"] == 10 for item in events),
          str(events[0]["tokens"]))
    check("E3 路由与决策均产出", routed["dispatched"] and decisions,
          f"{len(routed['dispatched'])} 路由 / {len(decisions)} 决策")

    after = {path: path.read_bytes() for path in sorted((tmp / "e2e").rglob("*")) if path.is_file()}
    check("E4 判定 / 路由 / 决策无副作用（不写记录）", before == after, f"{len(after)} 个文件")

    events2 = EventBuilder(config, store, SuppressionRegistry()).build(findings)
    routed2 = AlertRouter(config, SuppressionRegistry()).route(events2)
    decisions2 = ActionEngine(config, SuppressionRegistry()).decide(events2)
    check("E5 全链路可复算（两次逐键一致）",
          events == events2 and routed == routed2 and decisions == decisions2)

    # QTA-06 正例（消耗率超基线）→ 异常消耗止血动作
    raw = copy.deepcopy(load_config(CONFIG_PATH).raw)
    raw["pricing"] = {"currency": "USD", "basis": "requested", "default": None,
                      "plans": [{"id": "up1-gpt-4o",
                                 "match": {"upstream_provider": "up-1", "family": "gpt-4o"},
                                 "mode": "per_token", "rate_in_per_1m": 2.5,
                                 "rate_out_per_1m": 10.0}]}
    raw["quota"] = {"baselines": [{"id": "up1", "match": {"upstream_provider": "up-1"},
                                   "cost_per_hour": 1e-5}]}
    rate_config = Config(raw, CONFIG_PATH)
    rate_store = RecordStore(tmp / "rate", snapshot="hash")
    rate_recorder = Recorder(rate_config, store=rate_store, clock=FakeClock(),
                             id_factory=lambda: "rid",
                             tokenizer=Tokenizer(rate_config, backend=FakeBackend()))
    instrument_call(rate_recorder, FakeUpstream(), body=REQ, session_id="sess-probe",
                    request_id="rid-probe", agent_id="agent-1",
                    route="/v1/chat/completions", upstream_provider="up-1")
    cost = rate_store.read_calls("sess-probe")[-1]["expected_cost"]
    for index in range(3):
        instrument_call(rate_recorder, FakeUpstream(charged=cost), body=REQ,
                        session_id="sess-rate", request_id=f"rid-rate-{index}", agent_id="agent-1",
                        route="/v1/chat/completions", upstream_provider="up-1")
        rate_recorder.clock.advance(600)
    rate_findings = [item for item in QuotaDetector(rate_config, rate_store)
                     .evaluate_session("sess-rate").findings if item.rule_id == "QTA-06"]
    rate_events = EventBuilder(rate_config, rate_store, SuppressionRegistry()).build(rate_findings)
    rate_decisions = ActionEngine(rate_config, SuppressionRegistry()).decide(rate_events)
    check("E6 QTA-06 正例 → 止血动作（throttle + suspend_retry + human_review）",
          bool(rate_findings) and rate_decisions[0]["actions"] == ["throttle", "suspend_retry",
                                                                  "human_review"]
          and rate_decisions[0]["fail_mode"] == "closed",
          str(rate_decisions[0]["actions"] if rate_decisions else rate_findings))


# ---------------------------------------------------------------- F 规则表同源
def section_rules_table(tmp: Path) -> None:
    print("\n== F 规则表 md 同源 ==")
    target = ROOT / "rules-table.md"
    text = render_rules_md(load_config(CONFIG_PATH))
    check("F1 rules-table.md 与配置同源（含 p1_min_cycles）",
          target.is_file() and target.read_text(encoding="utf-8") == text
          and "p1_min_cycles" in text)
    import contextlib
    import io
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = gen_rules_main(["--check"])
    check("F2 --check 通过", code == 0, buffer.getvalue().strip())


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="rtdetect-w5-") as name:
        tmp = Path(name)
        section_events(tmp)
        section_dedup(tmp)
        section_routing(tmp)
        section_actions(tmp)
        section_end_to_end(tmp)
        section_rules_table(tmp)
    failed = [item for item in RESULTS if not item[1]]
    print(f"\n合计 {len(RESULTS)} 项：{len(RESULTS) - len(failed)} PASS / {len(failed)} FAIL")
    if failed:
        print("FAIL 清单：")
        for item in failed:
            print(f"  - {item[0]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
