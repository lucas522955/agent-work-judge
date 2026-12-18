#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""proxy.py — 代理层拦截点（对齐指令 §2 "代理层 request/response 中间件"）。

两种形态：
  - instrument_call(...)：包装任意"上游调用函数"，框架无关；
  - ASGIDetectMiddleware：OpenAI 兼容代理的 ASGI 中间件，拦截配置的 POST 路径。

两者都只留痕、不判定：异常照常抛出（fail-closed 由调用方/宿主决定），
本层只保证"发生过就记下来"。
"""
from __future__ import annotations

import json
import time
from typing import Callable

from .hashing import sha256_bytes
from .recorder import CallContext, Recorder

_ENVELOPE_KEYS = (
    "status",
    "body",
    "headers",
    "ttft_ms",
    "actual_charged",
    "balance_before",
    "balance_after",
    "error_code",
    "canary",          # W2：canary 探针结果（写入 fingerprint.canary）
    "evidence_extra",  # 追加到 evidence 的键
)


def instrument_call(
    recorder: Recorder,
    call: Callable,
    *,
    body: dict,
    session_id: str,
    request_id: str | None = None,
    agent_id: str | None = None,
    headers: dict | None = None,
    route: str | None = None,
    upstream_provider: str | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> CallContext:
    """包装一次上游调用。

    call(body) 必须返回信封 dict：{"status": int, "body": dict, "headers": dict,
    "ttft_ms": int?, "actual_charged": float?, "balance_before": float?,
    "balance_after": float?, "error_code": str?, "canary": dict?, "evidence_extra": dict?}。
    """
    ctx = recorder.start_call(
        session_id=session_id,
        body=body,
        request_id=request_id,
        agent_id=agent_id,
        headers=headers,
        route=route,
        upstream_provider=upstream_provider,
    )
    started = clock()
    try:
        result = call(body)
    except Exception as exc:  # 留痕后照常抛出
        recorder.finish_call(
            ctx,
            latency_ms=int((clock() - started) * 1000),
            error_code=type(exc).__name__,
        )
        raise
    if not isinstance(result, dict) or "body" not in result:
        raise TypeError("call(body) 必须返回含 'body' 键的信封 dict（见 instrument_call 文档）")
    unknown = set(result) - set(_ENVELOPE_KEYS)
    if unknown:
        raise TypeError(f"信封含未知键：{sorted(unknown)}")
    recorder.finish_call(
        ctx,
        status=result.get("status"),
        response_body=result.get("body"),
        response_headers=result.get("headers"),
        latency_ms=int((clock() - started) * 1000),
        ttft_ms=result.get("ttft_ms"),
        actual_charged=result.get("actual_charged"),
        balance_before=result.get("balance_before"),
        balance_after=result.get("balance_after"),
        error_code=result.get("error_code"),
        evidence_extra=result.get("evidence_extra"),
        canary=result.get("canary"),
    )
    return ctx


def _parse_response(raw: bytes, headers: dict) -> tuple[dict, dict]:
    """响应体解析：JSON 直取；SSE 拼接 delta 文本、tool_calls、reasoning_content 并独立取 model/usage。"""
    if not raw:
        return {}, {"response_bytes": 0}
    extra: dict = {"response_bytes": len(raw)}
    content_type = str(headers.get("content-type", ""))

    if "text/event-stream" in content_type:
        chunks: list[dict] = []
        for line in raw.decode("utf-8", errors="replace").splitlines():
            text = line.strip()
            if not text.startswith("data:"):
                continue
            data = text[5:].strip()
            if data == "[DONE]":
                continue
            try:
                parsed = json.loads(data)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                chunks.append(parsed)
        body: dict = {"__stream__": True, "stream_chunks": len(chunks)}
        # 独立查找 model 与 usage（OpenAI include_usage=True 时末块常仅有 usage 无 model）
        for chunk in reversed(chunks):
            if "model" not in body and chunk.get("model"):
                body["model"] = chunk.get("model")
            if "usage" not in body and isinstance(chunk.get("usage"), dict):
                body["usage"] = chunk["usage"]
            if "model" in body and "usage" in body:
                break
        parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_index: dict[int, dict] = {}
        for chunk in chunks:
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if isinstance(delta.get("content"), str):
                    parts.append(delta["content"])
                rc = delta.get("reasoning_content")
                if not isinstance(rc, str):
                    rc = delta.get("reasoning")
                if isinstance(rc, str):
                    reasoning_parts.append(rc)
                for tc in delta.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    idx = int(tc.get("index", 0))
                    slot = tool_calls_by_index.setdefault(
                        idx,
                        {"id": None, "type": "function", "function": {"name": "", "arguments": ""}},
                    )
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    if tc.get("type"):
                        slot["type"] = tc["type"]
                    fn = tc.get("function") or {}
                    if isinstance(fn.get("name"), str):
                        slot["function"]["name"] += fn["name"]
                    if isinstance(fn.get("arguments"), str):
                        slot["function"]["arguments"] += fn["arguments"]
        message: dict = {}
        if parts:
            message["content"] = "".join(parts)
        if reasoning_parts:
            message["reasoning_content"] = "".join(reasoning_parts)
            extra["has_reasoning"] = True
        if tool_calls_by_index:
            message["tool_calls"] = [tool_calls_by_index[k] for k in sorted(tool_calls_by_index)]
        if message:
            body["choices"] = [{"message": message}]
        extra["stream"] = True
        return body, extra

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        extra["response_unparsed"] = True
        extra["response_sha256"] = sha256_bytes(raw)
        return {}, extra
    if not isinstance(parsed, dict):
        extra["response_unparsed"] = True
        extra["response_sha256"] = sha256_bytes(raw)
        return {}, extra
    return parsed, extra


class ASGIDetectMiddleware:
    """OpenAI 兼容代理的 ASGI 中间件。

    只拦截配置里的 POST 路径；其余请求原样透传。
    session_id / agent_id / request_id 取自 x-session-id / x-agent-id / x-request-id 头，
    缺省时 session_id 落到 default_session，request_id 自动生成。
    """

    def __init__(self, app, recorder: Recorder, default_session: str = "default", paths=None) -> None:
        self.app = app
        self.recorder = recorder
        self.default_session = default_session
        self.paths = tuple(paths) if paths is not None else recorder.config.intercept_paths

    def _match(self, path: str) -> bool:
        return any(path == item or path.startswith(item) for item in self.paths)

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http" or scope.get("method") != "POST" or not self._match(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message.get("type") == "http.request":
                chunks.append(message.get("body", b"") or b"")
                if not message.get("more_body"):
                    break
            else:  # http.disconnect 等：不猜测，直接收尾
                break
        raw = b"".join(chunks)

        unparsed = False
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
            if not isinstance(body, dict):
                body = {}
                unparsed = True
        except (ValueError, UnicodeDecodeError):
            body = {}
            unparsed = True

        headers: dict[str, str] = {}
        for key, value in scope.get("headers") or []:
            try:
                headers[key.decode("latin-1").lower()] = value.decode("latin-1")
            except (AttributeError, UnicodeDecodeError):
                continue

        ctx = self.recorder.start_call(
            session_id=headers.get("x-session-id") or self.default_session,
            body=body,
            request_id=headers.get("x-request-id") or None,
            agent_id=headers.get("x-agent-id"),
            headers=headers,
            route=scope.get("path"),
            request_unparsed=unparsed,
        )

        started = time.perf_counter()
        resp_chunks: list[bytes] = []
        resp_size = 0
        status: int | None = None
        resp_headers: dict[str, str] = {}
        ttft_ms: int | None = None
        max_bytes = self.recorder.config.max_snapshot_bytes

        async def wrapped_send(message) -> None:
            nonlocal status, resp_headers, ttft_ms, resp_size
            mtype = message.get("type")
            if mtype == "http.response.start":
                status = message.get("status")
                for key, value in message.get("headers") or []:
                    try:
                        resp_headers[key.decode("latin-1").lower()] = value.decode("latin-1")
                    except (AttributeError, UnicodeDecodeError):
                        continue
            elif mtype == "http.response.body":
                if ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - started) * 1000)
                chunk = message.get("body", b"") or b""
                if resp_size < max_bytes:
                    take = chunk[: max_bytes - resp_size]
                    resp_chunks.append(take)
                    resp_size += len(take)
            await send(message)

        replayed = False

        async def replay_receive() -> dict:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": raw, "more_body": False}
            return {"type": "http.disconnect"}

        try:
            await self.app(scope, replay_receive, wrapped_send)
        except Exception as exc:
            self.recorder.finish_call(
                ctx,
                status=status,
                response_headers=resp_headers,
                latency_ms=int((time.perf_counter() - started) * 1000),
                ttft_ms=ttft_ms,
                error_code=type(exc).__name__,
                evidence_extra={"response_bytes": resp_size},
            )
            raise

        response_body, extra = _parse_response(b"".join(resp_chunks), resp_headers)
        self.recorder.finish_call(
            ctx,
            status=status,
            response_body=response_body,
            response_headers=resp_headers,
            latency_ms=int((time.perf_counter() - started) * 1000),
            ttft_ms=ttft_ms,
            evidence_extra=extra,
        )
