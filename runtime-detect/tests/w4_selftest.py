#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w4_selftest.py — W4（行为效率 BHV-01~05）自检。

用法：
    C:\\python\\python.exe runtime-detect\\tests\\w4_selftest.py

写临时目录，不触碰仓库归档；任一 FAIL → exit 1。
覆盖：相似度算法（归一 / 指纹 / Jaccard / 截断不可比）/ 记录层加键 /
BHV-01~05 正负例 / 全部不可判场景 / 阈值可配 / 可复算与无副作用 / 规则表同源。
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
    BehaviorDetector,
    Config,
    RecordStore,
    Recorder,
    Tokenizer,
    fingerprint,
    instrument_call,
    load_config,
    normalize,
    similarity,
)
from rtdetect.gen_rules_md import main as gen_rules_main  # noqa: E402
from rtdetect.gen_rules_md import render as render_rules_md  # noqa: E402
from rtdetect.detectors.behavior import effective_progress  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
CONFIG_PATH = ROOT / "detect_config.yaml"

REQ = {"model": "gpt-4o", "messages": [{"role": "user", "content": "查一下今天的订单"}]}
SAME_TEXT = "今天的订单已经处理完毕，请查收。"
NEAR_TEXT = "今天的订单已经处理完毕，请查收！"
OTHER_TEXT = "天气预报显示明天有雨，出门记得带伞。"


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
    """可控上游：输出文本 / usage / error_code。"""

    def __init__(self, *, content=SAME_TEXT, prompt_tokens=10, completion_tokens=5,
                 error_code=None, status=200, omit_usage=False, tool_only=False) -> None:
        self.content = content
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.error_code = error_code
        self.status = status
        self.omit_usage = omit_usage
        self.tool_only = tool_only

    def __call__(self, body: dict) -> dict:
        message: dict = {"content": "" if self.tool_only else self.content}
        if self.tool_only:
            message["tool_calls"] = [{"function": {"name": "search", "arguments": '{"q": 1}'}}]
        response: dict = {"model": "gpt-4o-2024-08-06", "choices": [{"message": message}]}
        if not self.omit_usage:
            response["usage"] = {"prompt_tokens": self.prompt_tokens,
                                 "completion_tokens": self.completion_tokens,
                                 "total_tokens": self.prompt_tokens + self.completion_tokens}
        envelope = {"status": self.status, "body": response, "headers": {"content-type": "application/json"}}
        if self.error_code:
            envelope["error_code"] = self.error_code
        return envelope


def build_config(*, behavior=None, thresholds=None) -> Config:
    raw = copy.deepcopy(load_config(CONFIG_PATH).raw)
    if behavior is not None:
        raw["behavior"] = behavior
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
    detector = BehaviorDetector(config, store)
    return config, store, recorder, detector, tokenizer


def user_call(recorder, upstream, *, session_id, request_id, body=None, advance: float = 1.0):
    instrument_call(recorder, upstream, body=body or dict(REQ), session_id=session_id,
                    request_id=request_id, agent_id="agent-1", route="/v1/chat/completions",
                    upstream_provider="up-1")
    recorder.clock.advance(advance)
    return recorder.store.read_calls(session_id)[-1]


def markers_of(result) -> list[str]:
    return [item["marker"] for item in result.markers]


def rule_findings(result, rule_id: str) -> list:
    return [item for item in result.findings if item.rule_id == rule_id]


# ---------------------------------------------------------------- A 相似度
def section_similarity() -> None:
    print("\n== A 相似度算法 ==")
    check("A1 归一化：换行 / 空白 / 大小写 / NFC",
          normalize("  Hello\r\nWorld  ") == normalize("hello\nworld")
          and normalize("a　b") == normalize("a b"), normalize("  Hello\r\nWorld  "))
    check("A2 归一后相同 → 1.0",
          similarity(fingerprint("Hello World"), fingerprint("hello  world")) == 1.0)

    near = similarity(fingerprint(SAME_TEXT), fingerprint(NEAR_TEXT))
    other = similarity(fingerprint(SAME_TEXT), fingerprint(OTHER_TEXT))
    check("A3 改一个字符 → 高相似但不为 1", 0.5 < near < 1.0, f"{near}")
    check("A4 不同主题 → 低相似", other < 0.2, f"{other}")

    payload = fingerprint(SAME_TEXT)
    check("A5 指纹载荷不含原文",
          SAME_TEXT not in json.dumps(payload, ensure_ascii=False)
          and payload["size"] > 0 and payload["norm_hash"], f"size={payload['size']}")

    empty = fingerprint("")
    check("A6 空文本 → 空指纹、不可比",
          empty["fingerprints"] == [] and similarity(empty, payload) is None, str(empty["size"]))

    long_a = "".join(chr(0x4E00 + index) for index in range(2000))
    long_b = long_a + "尾"
    truncated = fingerprint(long_a, max_shingles=64)
    truncated_b = fingerprint(long_b, max_shingles=64)
    check("A7 超限标 truncated", truncated["truncated"] is True and truncated["size"] == 64,
          f"size={truncated['size']}")
    check("A8 截断且哈希不等 → 不可比（防高估）",
          similarity(truncated, truncated_b) is None, str(similarity(truncated, truncated_b)))
    check("A9 截断但归一哈希相等 → 仍精确 1.0",
          similarity(truncated, fingerprint(long_a, max_shingles=64)) == 1.0)
    check("A10 缺载荷 → 不可比", similarity(None, payload) is None and similarity({}, payload) is None)


# ---------------------------------------------------------------- B 记录层
def section_records(tmp: Path) -> None:
    print("\n== B 记录层 W4 加键 ==")
    config, store, recorder, detector, _ = make_env(tmp, "b", backend=FakeBackend())
    row = user_call(recorder, FakeUpstream(content=SAME_TEXT), session_id="sess-b", request_id="rid-b1")
    shingles = row["evidence"].get("output_shingles")
    check("B1 evidence.output_shingles 落盘",
          isinstance(shingles, dict) and shingles["size"] > 0 and shingles["norm_hash"]
          and shingles["shingle_size"] == 3, json.dumps({k: shingles[k] for k in ("size", "truncated")}))

    user_call(recorder, FakeUpstream(content=OTHER_TEXT), session_id="sess-b", request_id="rid-b2")
    session = recorder.snapshot_session("sess-b").to_dict()
    check("B2 session output_similarity_max 按实计算（相邻对）",
          session["output_similarity_max"] is not None and session["output_similarity_max"] < 0.2,
          str(session["output_similarity_max"]))

    config2, store2, recorder2, _, _ = make_env(tmp, "b2", backend=FakeBackend())
    user_call(recorder2, FakeUpstream(), session_id="sess-b2", request_id="rid-b3")
    single = recorder2.snapshot_session("sess-b2").to_dict()
    check("B3 单调用会话无相邻对 → null", single["output_similarity_max"] is None,
          str(single["output_similarity_max"]))

    config3, store3, recorder3, _, _ = make_env(tmp, "b3", backend=FakeBackend())
    row3 = user_call(recorder3, FakeUpstream(tool_only=True), session_id="sess-b3", request_id="rid-b4")
    check("B4 仅工具调用（无文本）→ 空指纹",
          (row3["evidence"].get("output_shingles") or {}).get("fingerprints") == [],
          str((row3["evidence"].get("output_shingles") or {}).get("size")))


# ---------------------------------------------------------------- C BHV-01
def section_loop(tmp: Path) -> None:
    print("\n== C BHV-01 自循环 ==")
    config, store, recorder, detector, _ = make_env(tmp, "c", backend=FakeBackend())
    for index in range(3):
        user_call(recorder, FakeUpstream(content=SAME_TEXT), session_id="sess-c1",
                  request_id=f"rid-c1-{index}")
    result = detector.evaluate_session("sess-c1")
    finding = (rule_findings(result, "BHV-01") or [None])[0]
    check("C1 同 prompt+params 连续 3 次且输出相同 → BHV-01 HIGH",
          finding is not None and finding.level == "HIGH", str(result.rule_ids))
    check("C2 evidence 给游程长度与相似度",
          finding is not None and finding.evidence["run_length"] == 3
          and finding.evidence["independent"]["min_similarity"] == 1.0,
          json.dumps(finding.evidence["independent"], ensure_ascii=False) if finding else "-")

    config2, store2, recorder2, detector2, _ = make_env(tmp, "c2", backend=FakeBackend())
    for index, text in enumerate([SAME_TEXT, OTHER_TEXT, SAME_TEXT]):
        user_call(recorder2, FakeUpstream(content=text), session_id="sess-c2", request_id=f"rid-c2-{index}")
    result = detector2.evaluate_session("sess-c2")
    check("C3 同 prompt 但输出不同 → 不判", not rule_findings(result, "BHV-01"), str(result.rule_ids))

    config3, store3, recorder3, detector3, _ = make_env(tmp, "c3", backend=FakeBackend())
    for index, body in enumerate([REQ, {"model": "gpt-4o", "messages": [{"role": "user", "content": "另一句"}]},
                                  REQ]):
        user_call(recorder3, FakeUpstream(content=SAME_TEXT), session_id="sess-c3",
                  request_id=f"rid-c3-{index}", body=body)
    result = detector3.evaluate_session("sess-c3")
    check("C4 相似但不同 prompt → 游程被打断，不判",
          not rule_findings(result, "BHV-01"), str(result.rule_ids))

    config4, store4, recorder4, detector4, _ = make_env(tmp, "c4", backend=FakeBackend())
    for index in range(4):
        user_call(recorder4, FakeUpstream(tool_only=True), session_id="sess-c4",
                  request_id=f"rid-c4-{index}")
    result = detector4.evaluate_session("sess-c4")
    check("C5 输出不可比（仅工具调用）→ 不判且出 marker",
          not rule_findings(result, "BHV-01") and "output_similarity_unavailable" in markers_of(result),
          str(markers_of(result)))

    config5, store5, recorder5, detector5, _ = make_env(tmp, "c5", backend=FakeBackend())
    for index in range(3):
        user_call(recorder5, FakeUpstream(content=SAME_TEXT), session_id="sess-c5",
                  request_id=f"rid-c5-{index}")
    loose = build_config(thresholds={"BHV-01": {"min_repeat": 4, "min_similarity": 0.95}})
    check("C6 提高 min_repeat → 不再命中",
          not rule_findings(BehaviorDetector(loose, store5).evaluate_session("sess-c5"), "BHV-01"))

    near = similarity(fingerprint(SAME_TEXT), fingerprint(NEAR_TEXT))
    config6, store6, recorder6, detector6, _ = make_env(tmp, "c6", backend=FakeBackend())
    for index, text in enumerate([SAME_TEXT, NEAR_TEXT, SAME_TEXT]):
        user_call(recorder6, FakeUpstream(content=text), session_id="sess-c6", request_id=f"rid-c6-{index}")
    strict = build_config(thresholds={"BHV-01": {"min_repeat": 3, "min_similarity": 0.95}})
    relaxed = build_config(thresholds={"BHV-01": {"min_repeat": 3, "min_similarity": max(0.01, near - 0.01)}})
    check("C7 近重复在默认阈值下不判",
          not rule_findings(BehaviorDetector(strict, store6).evaluate_session("sess-c6"), "BHV-01"),
          f"near={near}")
    check("C8 放宽 min_similarity → 近重复命中",
          bool(rule_findings(BehaviorDetector(relaxed, store6).evaluate_session("sess-c6"), "BHV-01")))

    config7, store7, recorder7, detector7, _ = make_env(tmp, "c7", backend=FakeBackend())
    for index in range(3):                      # 请求体不可解析 → prompt_hash / params_hash 为 null
        user_call(recorder7, FakeUpstream(), session_id="sess-c7", request_id=f"rid-c7-{index}",
                  body="not-a-dict")
    result = detector7.evaluate_session("sess-c7")
    check("C9 重复键缺失（请求体不可解析）→ marker 不判",
          not rule_findings(result, "BHV-01")
          and "repeat_key_missing" in markers_of(result), str(markers_of(result)))


# ---------------------------------------------------------------- D BHV-02
def section_cycle(tmp: Path) -> None:
    print("\n== D BHV-02 环检测 ==")
    config, store, recorder, detector, _ = make_env(tmp, "d", backend=FakeBackend())
    for name, args in [("search", {"q": "a"}), ("read", {"p": "b"}), ("search", {"q": "a"}), ("read", {"p": "b"})]:
        recorder.record_tool("sess-d1", name, args, {"ok": True})
    result = detector.evaluate_session("sess-d1")
    finding = (rule_findings(result, "BHV-02") or [None])[0]
    check("D1 A→B→A→B → BHV-02 HIGH（周期 2、2 圈）",
          finding is not None and finding.level == "HIGH"
          and finding.searched_scope["period"] == 2 and finding.searched_scope["cycles"] == 2,
          str(result.rule_ids))
    check("D2 evidence 给模式与工具序列",
          finding is not None and finding.evidence["declared"]["tools"] == ["search", "read", "search", "read"],
          json.dumps(finding.evidence["declared"]["pattern"], ensure_ascii=False) if finding else "-")

    config2, store2, recorder2, detector2, _ = make_env(tmp, "d2", backend=FakeBackend())
    for _ in range(3):
        recorder2.record_tool("sess-d2", "search", {"q": "a"}, {"ok": True})
    result = detector2.evaluate_session("sess-d2")
    finding2 = (rule_findings(result, "BHV-02") or [None])[0]
    check("D3 同一工具连续 3 次（周期 1、p1_min_cycles=3）→ 命中",
          finding2 is not None and finding2.searched_scope["period"] == 1
          and finding2.searched_scope["cycles"] == 3, str(result.rule_ids))

    config2b, store2b, recorder2b, detector2b, _ = make_env(tmp, "d2b", backend=FakeBackend())
    for _ in range(2):
        recorder2b.record_tool("sess-d2b", "search", {"q": "a"}, {"ok": True})
    result = detector2b.evaluate_session("sess-d2b")
    check("D3b 同一工具连续 2 次（周期 1 不足 p1_min_cycles）→ 不判",
          not rule_findings(result, "BHV-02"), str(result.rule_ids))

    config3, store3, recorder3, detector3, _ = make_env(tmp, "d3", backend=FakeBackend())
    for name, args in [("a", {"x": 1}), ("b", {"x": 2}), ("c", {"x": 3}), ("d", {"x": 4})]:
        recorder3.record_tool("sess-d3", name, args, {"ok": True})
    result = detector3.evaluate_session("sess-d3")
    check("D4 无环干净序列 → 不判", not rule_findings(result, "BHV-02"), str(result.rule_ids))

    config4, store4, recorder4, detector4, _ = make_env(tmp, "d4", backend=FakeBackend())
    user_call(recorder4, FakeUpstream(), session_id="sess-d4", request_id="rid-d4")
    result = detector4.evaluate_session("sess-d4")
    check("D5 无 tool 事件 → marker 不判",
          not rule_findings(result, "BHV-02") and "no_tool_events" in markers_of(result),
          str(markers_of(result)))

    config5, store5, recorder5, detector5, _ = make_env(tmp, "d5", backend=FakeBackend())
    pattern = [("t1", {"i": 1}), ("t2", {"i": 2}), ("t3", {"i": 3}), ("t4", {"i": 4})]
    for _ in range(2):
        for name, args in pattern:
            recorder5.record_tool("sess-d5", name, args, {"ok": True})
    result = detector5.evaluate_session("sess-d5")
    check("D6 周期 4 的环超 max_period=3 → 不判", not rule_findings(result, "BHV-02"), str(result.rule_ids))

    config6, store6, recorder6, detector6, _ = make_env(
        tmp, "d6", backend=FakeBackend(), behavior={"similarity": {"shingle_size": 3, "max_shingles": 1024,
                                                                  "casefold": True},
                                                  "cycle": {"state_key": "tool_args_result"},
                                                  "progress": {"kinds": [], "dedup": True}})
    recorder6.record_tool("sess-d6", "search", {"q": "a"}, {"ok": 1})
    recorder6.record_tool("sess-d6", "search", {"q": "a"}, {"ok": 2})
    result = detector6.evaluate_session("sess-d6")
    check("D7 state_key=tool_args_result（结果不同）→ 不判", not rule_findings(result, "BHV-02"),
          str(result.rule_ids))

    config7, store7, recorder7, detector7, _ = make_env(tmp, "d7", backend=FakeBackend())
    recorder7.record_tool("sess-d7", "search", {"q": "a"}, {"ok": True})
    result = detector7.evaluate_session("sess-d7")
    check("D8 序列过短（1 个事件 < period×min_cycles）→ 不判",
          not rule_findings(result, "BHV-02") and "no_tool_events" not in markers_of(result),
          str(result.rule_ids))


# ---------------------------------------------------------------- E BHV-03 / BHV-04
def section_idle(tmp: Path) -> None:
    print("\n== E BHV-03 / BHV-04 ==")
    config, store, recorder, detector, _ = make_env(tmp, "e", backend=FakeBackend())
    for index in range(5):
        user_call(recorder, FakeUpstream(), session_id="sess-e1", request_id=f"rid-e1-{index}",
                  advance=60)
    recorder.record_tool("sess-e1", "search", {"q": "a"}, {"ok": True})
    result = detector.evaluate_session("sess-e1")
    finding = (rule_findings(result, "BHV-03") or [None])[0]
    check("E1 idle≥120s 且 calls≥5 且 progress=0 → BHV-03 HIGH",
          finding is not None and finding.level == "HIGH"
          and finding.evidence["independent"]["idle_elapsed_ms"] >= 120000,
          str(result.rule_ids))
    check("E2 BHV-03 evidence 给窗口与调用数",
          finding is not None and finding.evidence["declared"]["call_count"] == 5
          and finding.evidence["declared"]["progress_events"] == 0,
          json.dumps(finding.evidence["declared"], ensure_ascii=False) if finding else "-")

    long_body = {"model": "gpt-4o", "messages": [{"role": "user", "content": "订" * 60000}]}
    config2, store2, recorder2, detector2, _ = make_env(tmp, "e2", backend=FakeBackend())
    user_call(recorder2, FakeUpstream(), session_id="sess-e2", request_id="rid-e2", body=long_body)
    recorder2.record_tool("sess-e2", "search", {"q": "a"}, {"ok": True})
    result = detector2.evaluate_session("sess-e2")
    finding = (rule_findings(result, "BHV-04") or [None])[0]
    check("E3 独立估算 token≥50000 且 progress=0 → BHV-04 CRITICAL + human_review",
          finding is not None and finding.level == "CRITICAL" and finding.human_review_required is True
          and finding.evidence["independent"]["token_basis"] == "est",
          f"{result.rule_ids} / {finding.level if finding else '-'}")
    check("E4 BHV-04 evidence 给自报与独立两套 token",
          finding is not None and finding.evidence["declared"]["reported_tokens"] > 0
          and finding.evidence["independent"]["estimated_tokens"] >= 50000,
          json.dumps(finding.evidence["independent"], ensure_ascii=False) if finding else "-")

    config3, store3, recorder3, detector3, _ = make_env(tmp, "e3", backend=FakeBackend())
    for index in range(6):
        user_call(recorder3, FakeUpstream(), session_id="sess-e3", request_id=f"rid-e3-{index}",
                  advance=60)
    result = detector3.evaluate_session("sess-e3")
    check("E5 未埋点（无 tool / progress 事件）→ 不判",
          not rule_findings(result, "BHV-03") and not rule_findings(result, "BHV-04")
          and "progress_not_instrumented" in markers_of(result), str(markers_of(result)))

    config4, store4, recorder4, detector4, _ = make_env(tmp, "e4", backend=FakeBackend())
    for index in range(6):
        user_call(recorder4, FakeUpstream(), session_id="sess-e4", request_id=f"rid-e4-{index}",
                  advance=60)
    recorder4.record_progress("sess-e4", "step_done", {"step": 1})
    result = detector4.evaluate_session("sess-e4")
    check("E6 有有效进展 → BHV-03/04 都不判",
          not rule_findings(result, "BHV-03") and not rule_findings(result, "BHV-04"), str(result.rule_ids))

    config5, store5, recorder5, detector5, _ = make_env(tmp, "e5", backend=FakeBackend())
    for index in range(6):
        user_call(recorder5, FakeUpstream(), session_id="sess-e5", request_id=f"rid-e5-{index}",
                  advance=60)
    for _ in range(5):
        recorder5.record_progress("sess-e5", "step_done", {"step": 1})      # 同 detail 刷点
    result = detector5.evaluate_session("sess-e5")
    check("E7 任意一条有效进展即阻断（去重后仍 ≥1）→ 不判",
          not rule_findings(result, "BHV-03") and not rule_findings(result, "BHV-04"), str(result.rule_ids))
    repeated = [{"type": "progress", "kind": "step", "detail_hash": "h1"} for _ in range(5)]
    mixed = [{"type": "progress", "kind": "step", "detail_hash": f"h{index}"} for index in range(5)]
    check("E7b 连续重复打点只计 1 次（去重口径）",
          len(effective_progress(repeated)) == 1 and len(effective_progress(mixed)) == 5
          and len(effective_progress(repeated, dedup=False)) == 5, "5 → 1 / 5 → 5")
    check("E7c kinds 白名单过滤",
          len(effective_progress(mixed, kinds=("write",))) == 0, "0")

    config6, store6, recorder6, detector6, _ = make_env(
        tmp, "e6", backend=FakeBackend(),
        behavior={"similarity": {"shingle_size": 3, "max_shingles": 1024, "casefold": True},
                  "cycle": {"state_key": "tool_args"},
                  "progress": {"kinds": ["write"], "dedup": True}})
    for index in range(6):
        user_call(recorder6, FakeUpstream(), session_id="sess-e6", request_id=f"rid-e6-{index}",
                  advance=60)
    recorder6.record_progress("sess-e6", "step_done", {"step": 1})          # kind 不在白名单
    result = detector6.evaluate_session("sess-e6")
    check("E8 kinds 白名单外的 progress 不算进展 → 仍判",
          bool(rule_findings(result, "BHV-03")), str(result.rule_ids))

    config7, store7, recorder7, detector7, _ = make_env(tmp, "e7", disable_backend=True)
    user_call(recorder7, FakeUpstream(prompt_tokens=60000, completion_tokens=5),
              session_id="sess-e7", request_id="rid-e7", body=long_body)
    recorder7.record_tool("sess-e7", "search", {"q": "a"}, {"ok": True})
    result = detector7.evaluate_session("sess-e7")
    finding = (rule_findings(result, "BHV-04") or [None])[0]
    check("E9 est 不可用 → 用自报但降级 WARN + human_review，不出现 CRITICAL",
          finding is not None and finding.level == "WARN" and finding.downgraded_from == "CRITICAL"
          and finding.human_review_required is True
          and finding.evidence["independent"]["basis_self_reported"] is True
          and not [item for item in result.findings if item.level == "CRITICAL"],
          f"{finding.level if finding else '-'}")

    strict = build_config(thresholds={"BHV-03": {"idle_ms": 120000, "min_calls": 50}})
    check("E10 提高 min_calls → BHV-03 不再命中",
          not rule_findings(BehaviorDetector(strict, store).evaluate_session("sess-e1"), "BHV-03"))
    strict4 = build_config(thresholds={"BHV-04": {"min_tokens": 10_000_000, "token_basis": "est"}})
    check("E11 提高 min_tokens → BHV-04 不再命中",
          not rule_findings(BehaviorDetector(strict4, store2).evaluate_session("sess-e2"), "BHV-04"))


# ---------------------------------------------------------------- F BHV-05
def section_retry(tmp: Path) -> None:
    print("\n== F BHV-05 重试风暴 ==")
    config, store, recorder, detector, _ = make_env(tmp, "f", backend=FakeBackend())
    for index in range(5):
        user_call(recorder, FakeUpstream(error_code="rate_limit", status=429),
                  session_id="sess-f1", request_id=f"rid-f1-{index}", advance=1)
    result = detector.evaluate_session("sess-f1")
    finding = (rule_findings(result, "BHV-05") or [None])[0]
    check("F1 同 error 5 次且间隔恒定 → BHV-05 HIGH",
          finding is not None and finding.level == "HIGH", str(result.rule_ids))
    check("F2 evidence 给间隔与 spread",
          finding is not None and finding.evidence["independent"]["spread"] == 1.0
          and len(finding.evidence["independent"]["intervals_ms"]) == 4,
          json.dumps(finding.evidence["independent"], ensure_ascii=False) if finding else "-")

    config2, store2, recorder2, detector2, _ = make_env(tmp, "f2", backend=FakeBackend())
    for index in range(5):
        user_call(recorder2, FakeUpstream(error_code="rate_limit", status=429),
                  session_id="sess-f2", request_id=f"rid-f2-{index}", advance=2 ** index)
    result = detector2.evaluate_session("sess-f2")
    check("F3 指数退避（spread≥2）→ 不判", not rule_findings(result, "BHV-05"), str(result.rule_ids))

    config3, store3, recorder3, detector3, _ = make_env(tmp, "f3", backend=FakeBackend())
    for index in range(4):
        user_call(recorder3, FakeUpstream(error_code="rate_limit", status=429),
                  session_id="sess-f3", request_id=f"rid-f3-{index}", advance=1)
    result = detector3.evaluate_session("sess-f3")
    check("F4 次数不足 → 不判", not rule_findings(result, "BHV-05"), str(result.rule_ids))

    config4, store4, recorder4, detector4, _ = make_env(tmp, "f4", backend=FakeBackend())
    for index in range(5):
        user_call(recorder4, FakeUpstream(error_code="rate_limit", status=429),
                  session_id="sess-f4", request_id=f"rid-f4-{index}", advance=1)
        if index == 2:
            user_call(recorder4, FakeUpstream(), session_id="sess-f4", request_id=f"rid-f4-ok", advance=1)
    result = detector4.evaluate_session("sess-f4")
    check("F5 中间成功调用打断游程 → 不判", not rule_findings(result, "BHV-05"), str(result.rule_ids))

    config5, store5, recorder5, detector5, _ = make_env(tmp, "f5", backend=FakeBackend())
    for index in range(5):
        user_call(recorder5, FakeUpstream(error_code="timeout"), session_id="sess-f5",
                  request_id=f"rid-f5-{index}", advance=0)
    result = detector5.evaluate_session("sess-f5")
    check("F6 同毫秒重试（间隔不可算）→ marker 不判",
          not rule_findings(result, "BHV-05") and "retry_interval_unavailable" in markers_of(result),
          str(markers_of(result)))

    strict = build_config(thresholds={"BHV-05": {"min_repeat": 5, "min_backoff_spread": 100.0}})
    check("F7 提高 min_backoff_spread → 退避序列也被判（阈值可配）",
          bool(rule_findings(BehaviorDetector(strict, store2).evaluate_session("sess-f2"), "BHV-05")))


# ---------------------------------------------------------------- G 可复算
def section_replay(tmp: Path) -> None:
    print("\n== G 可复算与无副作用 ==")
    config, store, recorder, detector, _ = make_env(tmp, "g", backend=FakeBackend())
    for index in range(3):
        user_call(recorder, FakeUpstream(content=SAME_TEXT), session_id="sess-g1",
                  request_id=f"rid-g1-{index}")
    recorder.record_tool("sess-g1", "search", {"q": "a"}, {"ok": True})
    recorder.record_tool("sess-g1", "search", {"q": "a"}, {"ok": True})

    calls_path = store.calls_path("sess-g1")
    events_path = store.events_path("sess-g1")
    before = (calls_path.read_bytes(), events_path.read_bytes())
    first = detector.evaluate_session("sess-g1").to_dict()
    second = detector.evaluate_session("sess-g1").to_dict()
    check("G1 同输入重放两次逐键一致", first == second, f"{len(first['findings'])} findings")
    check("G2 判定无副作用（不写记录）",
          (calls_path.read_bytes(), events_path.read_bytes()) == before, f"{len(before[0])} 字节")

    canary = detector.evaluate_session(config.canary_session_id)
    check("G3 canary 会话排除", not canary.findings
          and "canary_session_excluded" in markers_of(canary), str(markers_of(canary)))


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
    with tempfile.TemporaryDirectory(prefix="rtdetect-w4-") as tmpdir:
        tmp = Path(tmpdir)
        section_similarity()
        section_records(tmp)
        section_loop(tmp)
        section_cycle(tmp)
        section_idle(tmp)
        section_retry(tmp)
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
