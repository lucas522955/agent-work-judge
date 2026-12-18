#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w1_selftest.py — W1（拦截与留痕）自检。

用法：
    C:\\python\\python.exe runtime-detect\\tests\\w1_selftest.py

写临时目录，不触碰仓库归档；任一 FAIL → exit 1。
本自检只验证"留痕是否正确、是否可复现"，不做任何判定（判定在 W2~W5）。
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # runtime-detect/
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

from rtdetect import (  # noqa: E402
    ASGIDetectMiddleware,
    AgentTracer,
    Config,
    RecordStore,
    Recorder,
    instrument_call,
    json_hash,
    load_config,
    text_hash,
)
from rtdetect import hashing  # noqa: E402
from rtdetect.hashing import maybe_json_hash  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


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


def make_recorder(tmp: Path, *, snapshot: str = "hash", max_snapshot_bytes: int = 262144,
                  clock=None, id_factory=None) -> Recorder:
    config = load_config(ROOT / "detect_config.yaml")
    store = RecordStore(tmp, snapshot=snapshot, max_snapshot_bytes=max_snapshot_bytes)
    return Recorder(config, store=store, clock=clock or FakeClock(),
                    id_factory=id_factory or (lambda: "rid-fixed"))


REQ_BODY = {
    "model": "gpt-4o",
    "messages": [{"role": "user", "content": "你好\r\n世界"}],
    "temperature": 0.2,
    "max_tokens": 128,
}
RESP_BODY = {
    "model": "gpt-4o-2024-08-06",
    "system_fingerprint": "fp_abc",
    "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    "choices": [
        {
            "message": {
                "content": "hello\r\nworld",
                "tool_calls": [{"function": {"name": "search", "arguments": '{"q": 1}'}}],
            },
            "logprobs": None,
        }
    ],
}
RESP_HEADERS = {"content-type": "application/json", "x-request-id": "rid-1", "authorization": "Bearer sk-secret"}


# ---------------------------------------------------------------- A 配置与词表
def section_config() -> None:
    print("\n== A 配置与词表 ==")
    config = load_config(ROOT / "detect_config.yaml")
    ids = sorted(config.rules)
    expected = sorted([f"MDL-0{i}" for i in range(1, 5)] + [f"QTA-0{i}" for i in range(1, 7)]
                      + [f"BHV-0{i}" for i in range(1, 6)] + [f"SEC-0{i}" for i in range(1, 6)])
    check("A1 规则表 20 条且 rule_id 齐全", ids == expected, f"{len(ids)} 条")

    bad_level = {"rules": [{"rule_id": "MDL-01", "category": "model", "level": "MEDIUM"}]}
    try:
        Config(bad_level)
        check("A2 非法 level 被拒", False, "MEDIUM 未报错")
    except ValueError as exc:
        check("A2 非法 level 被拒（词表封闭）", True, str(exc))

    bad_category = {"rules": [{"rule_id": "QTA-01", "category": "billing", "level": "HIGH"}]}
    try:
        Config(bad_category)
        check("A3 非法 category 被拒", False, "billing 未报错")
    except ValueError as exc:
        check("A3 非法 category 被拒", True, str(exc))

    bad_id = {"rules": [{"rule_id": "XXX-99", "category": "model", "level": "HIGH"}]}
    try:
        Config(bad_id)
        check("A4 非法 rule_id 被拒", False, "XXX-99 未报错")
    except ValueError as exc:
        check("A4 非法 rule_id 被拒", True, str(exc))

    try:
        config.rule("MDL-99")
        check("A5 未知 rule_id 取规则报错", False, "MDL-99 未报错")
    except KeyError as exc:
        check("A5 检测器不得自造 rule_id", True, str(exc))

    try:
        Config({"record": {"snapshot": "partial"}})
        check("A6 非法 snapshot 模式被拒", False, "partial 未报错")
    except ValueError as exc:
        check("A6 非法 snapshot 模式被拒", True, str(exc))

    check("A7 别名归一（空表为恒等）", config.normalize_model(" gpt-4o ") == "gpt-4o")
    aliased = Config({"model_aliases": {"gpt-4o-latest": "gpt-4o"}})
    check("A8 别名归一（命中替换）", aliased.normalize_model("gpt-4o-latest") == "gpt-4o")


# ---------------------------------------------------------------- B 哈希口径
def section_hashing() -> None:
    print("\n== B 哈希口径 ==")
    check("B1 复用 AWJ hashutil", hashing._AWJ_HASHUTIL == REPO / "scripts" / "hashutil.py",
          str(hashing._AWJ_HASHUTIL))
    check("B2 LF/CRLF 同内容同哈希", text_hash("a\r\nb") == text_hash("a\nb"))
    check("B3 孤立 CR 归一", text_hash("a\rb") == text_hash("a\nb"))
    check("B4 口径等同 AWJ sha256_bytes",
          text_hash("你好\r\nworld") == hashing.sha256_bytes("你好\nworld".encode("utf-8")))
    check("B5 JSON 哈希与键序无关", json_hash({"b": 1, "a": 2}) == json_hash({"a": 2, "b": 1}))
    check("B6 None 不编造哈希", maybe_json_hash(None) is None)
    check("B7 同义 JSON 文本与结构化对象同哈希（规范化一致）",
          text_hash('{"a":1,"b":2}') == json_hash({"b": 2, "a": 1}))
    check("B8 不同结构不撞哈希", json_hash({"a": 1}) != json_hash(["a", 1]))


# ---------------------------------------------------------------- C per-call 记录
def section_call_record(tmp: Path) -> None:
    print("\n== C per-call 记录 ==")
    clock = FakeClock()
    rec = make_recorder(tmp / "c", clock=clock)
    ctx = rec.start_call(session_id="sess-c", body=REQ_BODY, request_id="rid-c1",
                         agent_id="agent-1", route="/v1/chat/completions", upstream_provider="up-1")
    record = rec.finish_call(ctx, status=200, response_body=RESP_BODY, response_headers=RESP_HEADERS,
                             latency_ms=120, ttft_ms=45, actual_charged=0.01,
                             balance_before=1.0, balance_after=0.99)
    rows = rec.store.read_calls("sess-c")
    check("C1 calls.jsonl 落一行", len(rows) == 1, f"{len(rows)} 行")

    expected_keys = set(record.to_dict())
    check("C2 落盘键集合与记录一致", set(rows[0]) == expected_keys, f"{len(expected_keys)} 键")

    check("C3 自报 usage 落盘",
          (rows[0]["prompt_tokens"], rows[0]["completion_tokens"], rows[0]["total_tokens"]) == (11, 7, 18))
    check("C4 served_model / requested_model",
          rows[0]["served_model"] == "gpt-4o-2024-08-06" and rows[0]["requested_model"] == "gpt-4o")
    check("C5 prompt_hash 与独立计算一致",
          rows[0]["prompt_hash"] == json_hash({"messages": REQ_BODY["messages"]}))
    check("C6 params_hash 与独立计算一致",
          rows[0]["params_hash"] == json_hash({"model": "gpt-4o", "temperature": 0.2, "max_tokens": 128}))
    check("C7 output_hash 与独立计算一致", rows[0]["output_hash"] == text_hash("hello\r\nworld"))
    check("C8 tool_args_hash 与独立计算一致",
          rows[0]["tool_args_hash"] == json_hash([{"name": "search", "arguments": '{"q": 1}'}]))
    check("C9 指纹含 system_fingerprint / logprobs / 头",
          rows[0]["fingerprint"]["system_fingerprint"] == "fp_abc"
          and rows[0]["fingerprint"]["logprobs_available"] is False
          and "x-request-id" in rows[0]["fingerprint"]["headers"])
    check("C10 凭据类响应头不落盘",
          "authorization" not in rows[0]["fingerprint"]["headers"], str(sorted(rows[0]["fingerprint"]["headers"])))
    check("C11 计费与余额字段", (rows[0]["actual_charged"], rows[0]["balance_before"], rows[0]["balance_after"])
          == (0.01, 1.0, 0.99))
    check("C12 未实现字段保持 None（不编造）",
          rows[0]["est_prompt_tokens"] is None and rows[0]["expected_cost"] is None
          and rows[0]["fingerprint"]["canary"] is None)
    check("C13 hash 模式不落原始快照", rows[0]["snapshot_ref"] is None)

    raw = (tmp / "c" / "sess-c" / "calls.jsonl").read_bytes()
    check("C14 落盘恒定 LF", b"\r\n" not in raw, f"{len(raw)} 字节")

    # full 模式
    rec_full = make_recorder(tmp / "c-full", snapshot="full")
    ctx = rec_full.start_call(session_id="sess-f", body=REQ_BODY, request_id="rid-f1")
    full = rec_full.finish_call(ctx, status=200, response_body=RESP_BODY, response_headers=RESP_HEADERS)
    snap = Path(full.snapshot_ref) if full.snapshot_ref else None
    ok = snap is not None and snap.is_file()
    payload = json.loads(snap.read_bytes().decode("utf-8")) if ok else {}
    check("C15 full 模式落原始请求/响应", ok and payload.get("request") == REQ_BODY and payload.get("response") == RESP_BODY,
          str(snap))

    # 超限截断
    rec_small = make_recorder(tmp / "c-small", snapshot="full", max_snapshot_bytes=64)
    ctx = rec_small.start_call(session_id="sess-s", body=REQ_BODY, request_id="rid-s1")
    small = rec_small.finish_call(ctx, status=200, response_body=RESP_BODY)
    snap = Path(small.snapshot_ref) if small.snapshot_ref else None
    payload = json.loads(snap.read_bytes().decode("utf-8")) if snap and snap.is_file() else {}
    check("C16 快照超限截断并留全文哈希",
          payload.get("truncated") is True and payload.get("original_bytes", 0) > 64 and len(payload.get("sha256", "")) == 64,
          f"original_bytes={payload.get('original_bytes')}")


# ---------------------------------------------------------------- D 确定性
def section_determinism(tmp: Path) -> None:
    print("\n== D 确定性 ==")
    records = []
    for name in ("d1", "d2"):
        rec = make_recorder(tmp / name, clock=FakeClock(), id_factory=lambda: "rid-fixed")
        ctx = rec.start_call(session_id="sess-d", body=REQ_BODY, request_id="rid-fixed")
        records.append(rec.finish_call(ctx, status=200, response_body=RESP_BODY,
                                       response_headers=RESP_HEADERS, latency_ms=10).to_dict())
    check("D1 同输入两次记录逐键相等", records[0] == records[1])
    check("D2 哈希字段稳定",
          records[0]["prompt_hash"] == records[1]["prompt_hash"]
          and records[0]["output_hash"] == records[1]["output_hash"])


# ---------------------------------------------------------------- E per-session 聚合
def section_session(tmp: Path) -> None:
    print("\n== E per-session 聚合 ==")
    clock = FakeClock()
    rec = make_recorder(tmp / "e", clock=clock, id_factory=lambda: "rid-x")
    tracer = AgentTracer(rec, "sess-e", agent_id="agent-e")

    for index in range(4):
        body = dict(REQ_BODY)
        if index == 3:  # 第四次换提示 → 不算重复
            body["messages"] = [{"role": "user", "content": "另一句"}]
        ctx = rec.start_call(session_id="sess-e", body=body, request_id=f"rid-{index}", agent_id="agent-e")
        rec.finish_call(ctx, status=200, response_body=RESP_BODY, response_headers=RESP_HEADERS,
                        actual_charged=0.01 if index < 3 else None)
        clock.advance(1)

    # 工具：3 次相同 → 连续重复 2 次
    for _ in range(3):
        tracer.tool_call("search", {"q": "x"}, {"hits": 0})
    tracer.tool_call("write", {"path": "a"}, "ok")
    clock.advance(5)
    tracer.progress("step_done", {"step": 1})

    session = tracer.snapshot()
    data = session.to_dict()
    check("E1 call_count / tokens_spent / cost_spent",
          (data["call_count"], data["tokens_spent"], round(data["cost_spent"], 6)) == (4, 72, 0.03),
          f"{data['call_count']} / {data['tokens_spent']} / {data['cost_spent']}")
    check("E2 repeat_ratio = 重复调用/总调用", abs(data["repeat_ratio"] - 0.5) < 1e-9, str(data["repeat_ratio"]))
    check("E3 tool_repeat_count（3 连相同 → 2）", data["tool_repeat_count"] == 2, str(data["tool_repeat_count"]))
    check("E4 progress_events", data["progress_events"] == 1)
    check("E5 idle_elapsed_ms 自上次进展起算", data["idle_elapsed_ms"] == 0, str(data["idle_elapsed_ms"]))
    check("E6 tokens_per_progress", data["tokens_per_progress"] == 72.0, str(data["tokens_per_progress"]))
    check("E7 counters 累加明细",
          data["counters"] == {"tool_calls": 4, "errors": 0, "usage_missing": 0, "charged_calls": 3, "repeat_calls": 2},
          json.dumps(data["counters"], ensure_ascii=False))
    check("E8 W3/W4 字段按实计算、不编造",
          data["output_similarity_max"] == 1.0 and data["consumption_rate"] is None,
          f"sim={data['output_similarity_max']}（4 次响应文本相同）/ rate={data['consumption_rate']}")
    check("E9 session.json 落盘且可复核",
          rec.store.read_session("sess-e") == data)
    check("E10 events.jsonl 留痕（tool 4 + progress 1）",
          len(rec.store.read_events("sess-e")) == 5, str(len(rec.store.read_events("sess-e"))))

    # 无进展会话：idle 自会话起点算
    clock2 = FakeClock()
    rec2 = make_recorder(tmp / "e2", clock=clock2)
    ctx = rec2.start_call(session_id="sess-idle", body=REQ_BODY)
    rec2.finish_call(ctx, status=200, response_body=RESP_BODY)
    clock2.advance(30)
    idle = rec2.snapshot_session("sess-idle").to_dict()
    check("E11 无进展时 idle 自会话起点算", idle["idle_elapsed_ms"] == 30000, str(idle["idle_elapsed_ms"]))
    check("E12 无进展时 tokens_per_progress = tokens_spent", idle["tokens_per_progress"] == 18.0)


# ---------------------------------------------------------------- F 路径安全
def section_path_safety(tmp: Path) -> None:
    print("\n== F 路径安全（fail-closed） ==")
    rec = make_recorder(tmp / "f")
    for bad in ("../evil", "a/b", "..", "", "sess;DROP"):
        try:
            rec.store.session_dir(bad)
            check(f"F1 非法 session_id 被拒：{bad!r}", False, "未报错")
        except ValueError:
            check(f"F1 非法 session_id 被拒：{bad!r}", True)
    rec_full = make_recorder(tmp / "f2", snapshot="full")
    try:
        rec_full.store.write_snapshot("sess-ok", "../evil", {"a": 1})
        check("F2 非法 request_id 被拒", False, "未报错")
    except ValueError:
        check("F2 非法 request_id 被拒", True)


# ---------------------------------------------------------------- G 拦截点
def section_instrument(tmp: Path) -> None:
    print("\n== G instrument_call ==")
    rec = make_recorder(tmp / "g")

    def ok_call(body):
        return {"status": 200, "body": RESP_BODY, "headers": RESP_HEADERS, "ttft_ms": 12, "actual_charged": 0.02}

    instrument_call(rec, ok_call, body=REQ_BODY, session_id="sess-g", request_id="rid-g1")
    rows = rec.store.read_calls("sess-g")
    check("G1 正常信封落一条记录", len(rows) == 1 and rows[0]["status"] == 200 and rows[0]["ttft_ms"] == 12)

    def boom(body):
        raise RuntimeError("upstream down")

    try:
        instrument_call(rec, boom, body=REQ_BODY, session_id="sess-g", request_id="rid-g2")
        check("G2 异常照常抛出", False, "未抛出")
    except RuntimeError:
        rows = rec.store.read_calls("sess-g")
        check("G2 异常照常抛出且留痕", len(rows) == 2 and rows[1]["error_code"] == "RuntimeError",
              rows[1]["error_code"] if len(rows) > 1 else "无记录")

    try:
        instrument_call(rec, lambda body: {"status": 200}, body=REQ_BODY, session_id="sess-g")
        check("G3 信封缺 body 被拒", False, "未报错")
    except TypeError as exc:
        check("G3 信封缺 body 被拒（不静默丢留痕）", True, str(exc))


def _scope(path: str, method: str = "POST", headers=()) -> dict:
    return {"type": "http", "method": method, "path": path, "headers": list(headers)}


async def _drive(middleware, scope: dict, body: bytes) -> list:
    sent: list = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    await middleware(scope, receive, send)
    return sent


async def json_app(scope, receive, send) -> None:
    while True:
        message = await receive()
        if message.get("type") != "http.request":
            return
        if not message.get("more_body"):
            break
    payload = json.dumps(RESP_BODY).encode("utf-8")
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"application/json"), (b"x-request-id", b"rid-1"),
                            (b"authorization", b"Bearer sk-secret")]})
    await send({"type": "http.response.body", "body": payload})


async def sse_app(scope, receive, send) -> None:
    await receive()
    chunks = [
        'data: {"model":"gpt-4o","choices":[{"delta":{"content":"he"}}]}\n\n',
        'data: {"model":"gpt-4o","choices":[{"delta":{"content":"llo"}}],'
        '"usage":{"prompt_tokens":3,"completion_tokens":2,"total_tokens":5}}\n\n',
        "data: [DONE]\n\n",
    ]
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/event-stream")]})
    for chunk in chunks:
        await send({"type": "http.response.body", "body": chunk.encode("utf-8"), "more_body": True})
    await send({"type": "http.response.body", "body": b"", "more_body": False})


async def boom_app(scope, receive, send) -> None:
    await receive()
    raise RuntimeError("app exploded")


def section_asgi(tmp: Path) -> None:
    print("\n== G ASGI 中间件 ==")
    rec = make_recorder(tmp / "asgi")
    mw = ASGIDetectMiddleware(json_app, rec)

    body = json.dumps(REQ_BODY).encode("utf-8")
    asyncio.run(_drive(mw, _scope("/v1/chat/completions",
                                   headers=[(b"x-session-id", b"sess-asgi"), (b"x-agent-id", b"agent-a")]), body))
    rows = rec.store.read_calls("sess-asgi")
    check("H1 JSON 响应被拦截并留痕", len(rows) == 1, f"{len(rows)} 行")
    if rows:
        row = rows[0]
        check("H2 status / model / usage 捕获",
              row["status"] == 200 and row["served_model"] == "gpt-4o-2024-08-06" and row["total_tokens"] == 18)
        check("H3 ttft / latency 有值", row["ttft_ms"] is not None and row["latency_ms"] is not None,
              f"ttft={row['ttft_ms']} latency={row['latency_ms']}")
        check("H4 响应头凭据不落盘", "authorization" not in row["fingerprint"]["headers"])
        check("H5 session/agent 取自请求头", row["session_id"] == "sess-asgi" and row["agent_id"] == "agent-a")

    asyncio.run(_drive(mw, _scope("/v1/models", method="GET"), b""))
    check("H6 非拦截路径透传且不留痕", len(rec.store.read_calls("sess-asgi")) == 1)

    rec_sse = make_recorder(tmp / "asgi-sse")
    mw_sse = ASGIDetectMiddleware(sse_app, rec_sse)
    asyncio.run(_drive(mw_sse, _scope("/v1/chat/completions"), body))
    rows = rec_sse.store.read_calls("default")
    ok = len(rows) == 1 and rows[0]["output_hash"] == text_hash("hello") and rows[0]["total_tokens"] == 5
    check("H7 SSE 流式拼接文本并取末块 usage", ok,
          f"output_hash={rows[0]['output_hash'][:12] if rows else '-'} total={rows[0]['total_tokens'] if rows else '-'}")
    check("H8 流式标记留痕", bool(rows) and rows[0]["evidence"].get("stream") is True)

    rec_bad = make_recorder(tmp / "asgi-bad")
    mw_bad = ASGIDetectMiddleware(json_app, rec_bad)
    asyncio.run(_drive(mw_bad, _scope("/v1/chat/completions"), b"{not json"))
    rows = rec_bad.store.read_calls("default")
    ok = len(rows) == 1 and rows[0]["prompt_hash"] is None and rows[0]["evidence"].get("request_unparsed") is True
    check("H9 请求体不可解析 → 标记且不编造哈希", ok)

    rec_err = make_recorder(tmp / "asgi-err")
    mw_err = ASGIDetectMiddleware(boom_app, rec_err)
    try:
        asyncio.run(_drive(mw_err, _scope("/v1/chat/completions"), body))
        check("H10 应用异常照常抛出", False, "未抛出")
    except RuntimeError:
        rows = rec_err.store.read_calls("default")
        check("H10 应用异常照常抛出且留痕",
              len(rows) == 1 and rows[0]["error_code"] == "RuntimeError",
              rows[0]["error_code"] if rows else "无记录")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="rtdetect-w1-") as tmpdir:
        tmp = Path(tmpdir)
        section_config()
        section_hashing()
        section_call_record(tmp)
        section_determinism(tmp)
        section_session(tmp)
        section_path_safety(tmp)
        section_instrument(tmp)
        section_asgi(tmp)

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
