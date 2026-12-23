#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w2_selftest.py — W2（模型一致性 MDL-01~04）自检。

用法：
    C:\\python\\python.exe runtime-detect\\tests\\w2_selftest.py

写临时目录，不触碰仓库归档；任一 FAIL → exit 1。
覆盖：三层归一 / tokenizer 三条路径 / MDL-01~04 正负例 / 降级 / 可复算 / 阈值可配 /
规则表 md 同源 / canary 会话隔离。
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
    RecordStore,
    Recorder,
    Tokenizer,
    instrument_call,
    load_config,
    subject_key,
)
from rtdetect.gen_rules_md import main as gen_rules_main  # noqa: E402
from rtdetect.gen_rules_md import render as render_rules_md  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
CONFIG_PATH = ROOT / "detect_config.yaml"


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
    """测试替身：1 字符 = 1 token（走与 tiktoken 相同的代码路径）。"""

    def encode(self, text: str) -> list:
        return list(text or "")


class FakeBackend:
    def get_encoding(self, name: str) -> FakeEncoding:
        return FakeEncoding()


class FakeUpstream:
    """可控上游：可切换 served_model、能力开关与 usage。"""

    def __init__(self, *, served_model="gpt-4o-2024-08-06", logprobs=True, fingerprint=True,
                 json_ok=True, tools=True, prompt_tokens=10, completion_tokens=5,
                 total_tokens=None, raise_error=False) -> None:
        self.served_model = served_model
        self.logprobs = logprobs
        self.fingerprint = fingerprint
        self.json_ok = json_ok
        self.tools = tools
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.total_tokens = total_tokens
        self.raise_error = raise_error
        self.calls = 0

    def __call__(self, body: dict) -> dict:
        self.calls += 1
        if self.raise_error:
            raise RuntimeError("upstream down")
        message: dict = {"content": "ok"}
        if body.get("response_format"):
            message["content"] = '{"ok": true}' if self.json_ok else "not json"
        if body.get("tools") and self.tools:
            message["tool_calls"] = [{"function": {"name": "canary_noop", "arguments": "{}"}}]
        choice = {
            "message": message,
            "logprobs": {"content": []} if (body.get("logprobs") and self.logprobs) else None,
        }
        usage = {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }
        usage["total_tokens"] = self.total_tokens if self.total_tokens is not None else (
            self.prompt_tokens + self.completion_tokens
        )
        response = {"model": self.served_model, "choices": [choice], "usage": usage}
        if self.fingerprint:
            response["system_fingerprint"] = "fp_test"
        return {"status": 200, "body": response, "headers": {"content-type": "application/json"}}


def make_env(tmp: Path, name: str, *, backend=None, disable_backend: bool = False):
    config = load_config(CONFIG_PATH)
    store = RecordStore(tmp / name, snapshot="hash")
    tokenizer = Tokenizer(config, backend=backend, disable_backend=disable_backend)
    recorder = Recorder(config, store=store, clock=FakeClock(), id_factory=lambda: "rid", tokenizer=tokenizer)
    detector = ModelConsistencyDetector(config, store)
    return config, store, recorder, detector, tokenizer


REQ = {"model": "gpt-4o", "messages": [{"role": "user", "content": "hello"}]}


def user_call(recorder, upstream, *, session_id, request_id, body=None, route="/v1/chat/completions",
              upstream_provider="up-1"):
    instrument_call(
        recorder, upstream, body=body or dict(REQ), session_id=session_id,
        request_id=request_id, agent_id="agent-1", route=route, upstream_provider=upstream_provider,
    )
    return recorder.store.read_calls(session_id)[-1]


# ---------------------------------------------------------------- A 归一
def section_identity() -> None:
    print("\n== A 三层归一 ==")
    resolver = ModelIdentityResolver(load_config(CONFIG_PATH))

    got = resolver.resolve("gpt4o")
    check("A1 别名表命中", got.resolved and got.family == "gpt-4o" and got.version is None, str(got.to_dict()))

    got = resolver.resolve("gpt-4o-2024-08-06")
    check("A2 钉版本解析", got.resolved and got.family == "gpt-4o" and got.version == "2024-08-06", str(got.to_dict()))

    got = resolver.resolve("gpt-4o-latest")
    check("A3 浮动标记不钉版本", got.resolved and got.family == "gpt-4o" and got.version is None, str(got.to_dict()))

    got = resolver.resolve("gpt-4o-mini-2024-07-18")
    check("A4 变体后缀不合并", got.family == "gpt-4o-mini" and got.family != "gpt-4o", str(got.to_dict()))

    got = resolver.resolve("openai/gpt-4o")
    check("A5 去 provider 前缀", got.resolved and got.family == "gpt-4o", str(got.to_dict()))

    got = resolver.resolve("claude-3-5-sonnet-20241022")
    check("A6 Anthropic 写法归一", got.resolved and got.family == "claude-3.5-sonnet" and got.version == "20241022",
          str(got.to_dict()))

    got = resolver.resolve("anthropic.claude-3-5-sonnet-20241022-v1:0")
    check("A7 Bedrock 版本后缀", got.resolved and got.family == "claude-3.5-sonnet" and got.version == "20241022.v1:0",
          str(got.to_dict()))

    got = resolver.resolve("o1-preview")
    check("A8 o1-preview 独立族", got.resolved and got.family == "o1-preview", str(got.to_dict()))

    got = resolver.resolve("my-custom-model")
    check("A9 表外名不解析", not got.resolved and got.family is None, str(got.to_dict()))

    check("A10 None / 空串不解析", not resolver.resolve(None).resolved and not resolver.resolve("  ").resolved)


# ---------------------------------------------------------------- B tokenizer
def section_tokenizer() -> None:
    print("\n== B 独立 tokenizer ==")
    config = load_config(CONFIG_PATH)

    disabled = Tokenizer(config, disable_backend=True)
    est = disabled.estimate("hello", "gpt-4o")
    check("B1 tiktoken 缺失 → unavailable", est.unavailable and est.tokens is None, str(est.to_dict()))

    est = disabled.estimate("你好 world", "claude-3.5-sonnet")
    check("B2 非 OpenAI 族走启发式并标 approximate",
          est.approximate and not est.unavailable and est.tokens and est.tokens > 0, str(est.to_dict()))

    exact = Tokenizer(config, backend=FakeBackend())
    est = exact.estimate("hello", "gpt-4o")
    check("B3 注入 backend 走精确路径", not est.approximate and est.tokens == 5 and est.provider == "tiktoken",
          str(est.to_dict()))

    prompt_est = exact.estimate_prompt(REQ, "gpt-4o")
    check("B4 prompt 估算含消息开销", prompt_est.tokens == 5 + 4, str(prompt_est.to_dict()))

    completion_est = exact.estimate_completion({"choices": [{"message": {"content": "ok"}}]}, "gpt-4o")
    check("B5 completion 估算", completion_est.tokens == 2, str(completion_est.to_dict()))

    real = Tokenizer(config)
    if real.backend_available:
        est = real.estimate("hello world", "gpt-4o")
        if est.unavailable:
            print("[SKIP] B6 真实 tiktoken 路径（已安装 tiktoken，但当前离线且无本地词表缓存，验证优雅降级）")
            check("B6 离线无词表缓存时优雅降级为 unavailable", est.tokens is None and est.provider == "unavailable",
                  str(est.to_dict()))
        else:
            check("B6 真实 tiktoken 路径", est.tokens is not None and not est.approximate and est.provider == "tiktoken",
                  str(est.to_dict()))
    else:
        print("[SKIP] B6 真实 tiktoken 路径（本机未安装，缺失路径已由 B1 覆盖）")


# ---------------------------------------------------------------- C 记录层扩展
def section_records(tmp: Path) -> None:
    print("\n== C 记录层 W2 扩展 ==")
    config, store, recorder, detector, tokenizer = make_env(tmp, "c", backend=FakeBackend())
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06", prompt_tokens=5, completion_tokens=2)
    row = user_call(recorder, upstream, session_id="sess-c", request_id="rid-c1")

    check("C1 新记录必带 requested_model_raw", row["evidence"].get("requested_model_raw") == "gpt-4o",
          str(row["evidence"].get("requested_model_raw")))
    check("C2 est_* 落盘", row["est_prompt_tokens"] == 9 and row["est_completion_tokens"] == 2,
          f"{row['est_prompt_tokens']} / {row['est_completion_tokens']}")
    check("C3 tokenizer 证据落盘",
          row["evidence"]["tokenizer"]["approximate"] is False
          and row["evidence"]["tokenizer"]["family"] == "gpt-4o",
          json.dumps(row["evidence"]["tokenizer"], ensure_ascii=False))
    check("C4 fingerprint.canary 默认 None", row["fingerprint"]["canary"] is None)

    config2, store2, recorder2, _, _ = make_env(tmp, "c2", disable_backend=True)
    row2 = user_call(recorder2, FakeUpstream(), session_id="sess-c2", request_id="rid-c2")
    check("C5 tokenizer 不可用 → est_* 为 null",
          row2["est_prompt_tokens"] is None and row2["evidence"]["tokenizer"]["unavailable"] is True)

    config3, store3, recorder3, _, _ = make_env(tmp, "c3", disable_backend=True)
    body = {"model": "claude-3-5-sonnet", "messages": [{"role": "user", "content": "你好"}]}
    row3 = user_call(recorder3, FakeUpstream(served_model="claude-3-5-sonnet-20241022"),
                     session_id="sess-c3", request_id="rid-c3", body=body)
    check("C6 非 OpenAI 族落 approximate 估算",
          row3["est_prompt_tokens"] is not None and row3["evidence"]["tokenizer"]["approximate"] is True,
          json.dumps(row3["evidence"]["tokenizer"], ensure_ascii=False))


# ---------------------------------------------------------------- D MDL-01 / MDL-02
def section_identity_rules(tmp: Path) -> None:
    print("\n== D MDL-01 / MDL-02 ==")
    config, store, recorder, detector, _ = make_env(tmp, "d", backend=FakeBackend())

    user_call(recorder, FakeUpstream(served_model="gpt-4o-mini-2024-07-18"),
              session_id="sess-d1", request_id="rid-d1")
    result = detector.evaluate_session("sess-d1")
    finding = result.findings[0] if result.findings else None
    check("D1 族异 → MDL-01 HIGH",
          finding is not None and finding.rule_id == "MDL-01" and finding.level == "HIGH",
          f"{result.rule_ids} / {finding.level if finding else '-'}")
    check("D2 证据同时给声明值与自报值",
          finding is not None and finding.evidence["declared"]["requested_model_raw"] == "gpt-4o"
          and finding.evidence["self_reported"]["served_model_raw"] == "gpt-4o-mini-2024-07-18")

    user_call(recorder, FakeUpstream(served_model="gpt-4o-2024-05-13"),
              session_id="sess-d2", request_id="rid-d2",
              body={"model": "gpt-4o-2024-08-06", "messages": [{"role": "user", "content": "hello"}]})
    result = detector.evaluate_session("sess-d2")
    finding = result.findings[0] if result.findings else None
    check("D3 钉版本被换版本 → MDL-02 WARN",
          finding is not None and finding.rule_id == "MDL-02" and finding.level == "WARN",
          f"{result.rule_ids} / {finding.level if finding else '-'}")

    user_call(recorder, FakeUpstream(served_model="gpt-4o"),
              session_id="sess-d3", request_id="rid-d3",
              body={"model": "gpt-4o-2024-08-06", "messages": [{"role": "user", "content": "hello"}]})
    result = detector.evaluate_session("sess-d3")
    markers = [item["marker"] for item in result.markers]
    check("D4 上游只报族名 → 不产 Finding",
          not result.findings and "served_version_absent" in markers, str(markers))

    user_call(recorder, FakeUpstream(served_model="my-custom-model"),
              session_id="sess-d4", request_id="rid-d4")
    result = detector.evaluate_session("sess-d4")
    markers = [item["marker"] for item in result.markers]
    check("D5 表外名 → 不产 Finding 只打标",
          not result.findings and "model_identity_unresolved" in markers, str(markers))

    user_call(recorder, FakeUpstream(served_model="gpt-4o-2024-05-13"),
              session_id="sess-d5", request_id="rid-d5")
    result = detector.evaluate_session("sess-d5")
    check("D6 未钉版本不判 MDL-02", not result.findings, str(result.rule_ids))

    # 历史记录：无 requested_model_raw
    historical = PerCallRecord(
        request_id="rid-d6",
        ts="2023-11-14T22:13:20.000Z",
        session_id="sess-d6",
        requested_model="gpt-4o",
        served_model="gpt-4o-mini",
        evidence={"response_model": "gpt-4o-mini-2024-07-18"},
    )
    store.append_call(historical)
    result = detector.evaluate_session("sess-d6")
    markers = [item["marker"] for item in result.markers]
    check("D7 历史无 raw → 标 raw_missing 且用归一值继续判定",
          "raw_missing" in markers and result.rule_ids == ["MDL-01"],
          f"{result.rule_ids} / {markers}")


# ---------------------------------------------------------------- E MDL-03
def section_canary(tmp: Path) -> None:
    print("\n== E MDL-03 canary ==")
    # 全过 → 无 MDL-03
    config, store, recorder, detector, _ = make_env(tmp, "e1", disable_backend=True)
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06")
    runner = CanaryRunner(config, recorder, upstream)
    row = user_call(recorder, upstream, session_id="sess-e1", request_id="rid-e1")
    result = detector.evaluate_call(row, canary=runner)
    check("E1 canary 全过 → 无 MDL-03", "MDL-03" not in result.rule_ids, str(result.rule_ids))
    check("E2 canary 记录落 __canary__ 会话",
          len(store.read_calls(config.canary_session_id)) > 0,
          f"{len(store.read_calls(config.canary_session_id))} 条")

    # 能力缺失 → CRITICAL
    config, store, recorder, detector, _ = make_env(tmp, "e2", disable_backend=True)
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06", logprobs=False)
    runner = CanaryRunner(config, recorder, upstream)
    row = user_call(recorder, upstream, session_id="sess-e2", request_id="rid-e2")
    result = detector.evaluate_call(row, canary=runner)
    finding = next((item for item in result.findings if item.rule_id == "MDL-03"), None)
    check("E3 能力缺失 → MDL-03 CRITICAL",
          finding is not None and finding.level == "CRITICAL", str(result.rule_ids))
    check("E4 CRITICAL 必带 human_review",
          finding is not None and finding.human_review_required is True)
    check("E5 Finding 必带 searched_scope / evidence / threshold_snapshot",
          finding is not None and finding.searched_scope and finding.evidence and finding.threshold_snapshot)

    # 复核频次：同 subject 不重复跑
    before = len(store.read_calls(config.canary_session_id))
    detector.evaluate_call(row, canary=runner)
    after = len(store.read_calls(config.canary_session_id))
    check("E6 每 (session, subject) 只复核一次", before == after, f"{before} → {after}")

    # subject 变化 → 新 subject 触发复核
    upstream.served_model = "gpt-4o-2024-05-13"
    row2 = user_call(recorder, upstream, session_id="sess-e2", request_id="rid-e2b")
    detector.evaluate_call(row2, canary=runner)
    check("E7 served_model 变化 → 新 subject 触发复核",
          len(store.read_calls(config.canary_session_id)) > after,
          f"{after} → {len(store.read_calls(config.canary_session_id))}")

    # 探针执行失败 → 降级 WARN
    config, store, recorder, detector, _ = make_env(tmp, "e3", disable_backend=True)
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06", raise_error=True)
    runner = CanaryRunner(config, recorder, upstream)
    row = user_call(recorder, FakeUpstream(served_model="gpt-4o-2024-08-06"),
                    session_id="sess-e3", request_id="rid-e3")
    result = detector.evaluate_call(row, canary=runner)
    finding = next((item for item in result.findings if item.rule_id == "MDL-03"), None)
    check("E8 探针未跑满 → 降级 WARN + downgraded_from + human_review",
          finding is not None and finding.level == "WARN" and finding.downgraded_from == "CRITICAL"
          and finding.human_review_required is True,
          f"{finding.level if finding else '-'} / {finding.downgraded_from if finding else '-'}")
    check("E9 未跑满不出现 CRITICAL",
          all(item.level != "CRITICAL" for item in result.findings))

    # 无适用探针
    config, store, recorder, detector, _ = make_env(tmp, "e4", disable_backend=True)
    upstream = FakeUpstream(served_model="o1-preview")
    runner = CanaryRunner(config, recorder, upstream)
    row = user_call(recorder, upstream, session_id="sess-e4", request_id="rid-e4",
                    body={"model": "o1-preview", "messages": [{"role": "user", "content": "hello"}]})
    result = detector.evaluate_call(row, canary=runner)
    check("E10 该族无适用探针 → 不复核、不判定",
          "MDL-03" not in result.rule_ids and len(store.read_calls(config.canary_session_id)) == 0,
          f"{result.rule_ids} / canary 记录 {len(store.read_calls(config.canary_session_id))} 条")


# ---------------------------------------------------------------- F MDL-04
def section_usage(tmp: Path) -> None:
    print("\n== F MDL-04 usage 偏差 ==")
    # est_total = prompt 5 + 开销 4 + completion 2 = 11
    config, store, recorder, detector, _ = make_env(tmp, "f1", backend=FakeBackend())
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06", prompt_tokens=10, completion_tokens=10)
    for index in range(3):
        user_call(recorder, upstream, session_id="sess-f1", request_id=f"rid-f1-{index}")
    result = detector.evaluate_session("sess-f1")
    finding = next((item for item in result.findings if item.rule_id == "MDL-04"), None)
    check("F1 连续 3 次超标 → MDL-04 HIGH",
          finding is not None and finding.level == "HIGH", str(result.rule_ids))
    check("F2 偏差方向记 evidence",
          finding is not None and finding.evidence["direction"] == "over"
          and finding.evidence["abs_deviation"] > 0.15,
          json.dumps(finding.evidence, ensure_ascii=False) if finding else "-")

    config, store, recorder, detector, _ = make_env(tmp, "f2", backend=FakeBackend())
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06", prompt_tokens=9, completion_tokens=2)
    for index in range(3):
        user_call(recorder, upstream, session_id="sess-f2", request_id=f"rid-f2-{index}")
    result = detector.evaluate_session("sess-f2")
    check("F3 偏差在阈值内 → 零误报", "MDL-04" not in result.rule_ids, str(result.rule_ids))

    config, store, recorder, detector, _ = make_env(tmp, "f3", backend=FakeBackend())
    over = FakeUpstream(served_model="gpt-4o-2024-08-06", prompt_tokens=10, completion_tokens=10)
    normal = FakeUpstream(served_model="gpt-4o-2024-08-06", prompt_tokens=9, completion_tokens=2)
    for index in range(5):
        upstream = over if index in (0, 1, 3, 4) else normal
        user_call(recorder, upstream, session_id="sess-f3", request_id=f"rid-f3-{index}")
    result = detector.evaluate_session("sess-f3")
    check("F4 连续被打断 → 不命中", "MDL-04" not in result.rule_ids, str(result.rule_ids))

    config, store, recorder, detector, _ = make_env(tmp, "f4", backend=FakeBackend())
    under = FakeUpstream(served_model="gpt-4o-2024-08-06", prompt_tokens=2, completion_tokens=1)
    for index in range(3):
        user_call(recorder, under, session_id="sess-f4", request_id=f"rid-f4-{index}")
    result = detector.evaluate_session("sess-f4")
    finding = next((item for item in result.findings if item.rule_id == "MDL-04"), None)
    check("F5 偏差取绝对值（under 也命中）",
          finding is not None and finding.evidence["direction"] == "under",
          finding.evidence["direction"] if finding else "-")

    # approximate 不参与判定，但留痕
    config, store, recorder, detector, _ = make_env(tmp, "f5", disable_backend=True)
    body = {"model": "claude-3-5-sonnet", "messages": [{"role": "user", "content": "hello"}]}
    upstream = FakeUpstream(served_model="claude-3-5-sonnet-20241022", prompt_tokens=100, completion_tokens=100)
    for index in range(3):
        user_call(recorder, upstream, session_id="sess-f5", request_id=f"rid-f5-{index}", body=body)
    result = detector.evaluate_session("sess-f5")
    rows = store.read_calls("sess-f5")
    markers = [item["marker"] for item in result.markers]
    check("F6 approximate 不参与判定",
          "MDL-04" not in result.rule_ids and "approximate_not_judged" in markers, str(markers))
    check("F7 approximate 估算仍落盘留痕",
          all(row["est_prompt_tokens"] is not None and row["evidence"]["tokenizer"]["approximate"] is True
              for row in rows))

    # tokenizer 不可用 → 会话级降级 WARN（一次）
    config, store, recorder, detector, _ = make_env(tmp, "f6", disable_backend=True)
    upstream = FakeUpstream(served_model="gpt-4o-2024-08-06")
    for index in range(3):
        user_call(recorder, upstream, session_id="sess-f6", request_id=f"rid-f6-{index}")
    result = detector.evaluate_session("sess-f6")
    findings = [item for item in result.findings if item.rule_id == "MDL-04"]
    rows = store.read_calls("sess-f6")
    check("F8 tokenizer 不可用 → est_* 为 null",
          all(row["est_prompt_tokens"] is None for row in rows))
    check("F9 会话级降级 WARN 且只一条",
          len(findings) == 1 and findings[0].level == "WARN"
          and findings[0].downgraded_from == "HIGH" and findings[0].human_review_required is True,
          f"{len(findings)} 条")


# ---------------------------------------------------------------- G 可复算与阈值
def section_replay(tmp: Path) -> None:
    print("\n== G 可复算与阈值可配 ==")
    config, store, recorder, detector, _ = make_env(tmp, "g1", backend=FakeBackend())
    upstream = FakeUpstream(served_model="gpt-4o-mini-2024-07-18", prompt_tokens=10, completion_tokens=10)
    for index in range(3):
        user_call(recorder, upstream, session_id="sess-g1", request_id=f"rid-g1-{index}")

    first = detector.evaluate_session("sess-g1").to_dict()
    second = detector.evaluate_session("sess-g1").to_dict()
    check("G1 同 calls.jsonl 重放两次逐键一致", first == second,
          f"{len(first['findings'])} findings / {len(first['markers'])} markers")

    files_before = sorted(item.name for item in (tmp / "g1" / "sess-g1").iterdir())
    detector.evaluate_session("sess-g1")
    files_after = sorted(item.name for item in (tmp / "g1" / "sess-g1").iterdir())
    check("G2 判定无副作用（不写记录）", files_before == files_after, str(files_after))

    raw = copy.deepcopy(config.raw)
    for item in raw["rules"]:
        if item["rule_id"] == "MDL-04":
            item["threshold"]["max_deviation"] = 5.0
    relaxed = ModelConsistencyDetector(Config(raw, config.path), store)
    check("G3 放宽阈值 → 结论变化（逻辑零改动）",
          "MDL-04" in detector.evaluate_session("sess-g1").rule_ids
          and "MDL-04" not in relaxed.evaluate_session("sess-g1").rule_ids)

    raw2 = copy.deepcopy(config.raw)
    for item in raw2["rules"]:
        if item["rule_id"] == "MDL-04":
            item["threshold"]["min_consecutive"] = 10
    stricter = ModelConsistencyDetector(Config(raw2, config.path), store)
    check("G4 改连续次数阈值 → 结论变化",
          "MDL-04" not in stricter.evaluate_session("sess-g1").rule_ids)

    check("G5 canary 会话被排除",
          not detector.evaluate_session(config.canary_session_id).findings
          and any(item["marker"] == "canary_session_excluded"
                  for item in detector.evaluate_session(config.canary_session_id).markers))


# ---------------------------------------------------------------- H 规则表同源
def section_rules_md(tmp: Path) -> None:
    print("\n== H 规则表 md 同源 ==")
    text = render_rules_md(load_config(CONFIG_PATH))
    target = ROOT / "rules-table.md"
    check("H1 rules-table.md 与配置同源", target.is_file() and target.read_text(encoding="utf-8") == text)

    def run_gen(args: list[str]) -> tuple[int, str]:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = gen_rules_main(args)
        return code, buffer.getvalue().strip()

    code, out = run_gen(["--check"])
    check("H2 --check 通过", code == 0, out)
    tampered = tmp / "rules-table-tampered.md"
    tampered.write_text(text + "篡改\n", encoding="utf-8")
    code, out = run_gen(["--check", "--output", str(tampered)])
    check("H3 篡改后 --check 失败", code == 1, out)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="rtdetect-w2-") as tmpdir:
        tmp = Path(tmpdir)
        section_identity()
        section_tokenizer()
        section_records(tmp)
        section_identity_rules(tmp)
        section_canary(tmp)
        section_usage(tmp)
        section_replay(tmp)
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
