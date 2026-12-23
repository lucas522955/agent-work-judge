#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recorder.py — 记录核心：per-call 生命周期 + per-session 聚合 + 落盘。

W1 只做"拦截与留痕"：不做任何判定，不产生 event/告警（那是 W2~W5）。
口径：
  - per-call 字段见 records.PerCallRecord（对齐指令 §2）；
  - prompt/output/tool_args 哈希见 hashing（复用 AWJ hashutil）；
  - per-session 聚合只做纯累加与可直接算出的派生量；
    output_similarity_max（W4，相邻输出相似度最大值）与 consumption_rate（W3，需基线）按实计算。
"""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from .config import Config
from .hashing import json_hash, text_hash
from .model_identity import ModelIdentityResolver
from .pricing import PricingEngine
from .records import PerCallRecord, PerSessionRecord
from .security_scan import scan_llm_output, scan_tool_event
from .similarity import fingerprint, similarity
from .store import RecordStore

PROMPT_KEYS = ("messages", "prompt", "input")
PARAM_KEYS = (
    "model",
    "temperature",
    "top_p",
    "max_tokens",
    "max_completion_tokens",
    "stop",
    "n",
    "stream",
    "tools",
    "tool_choice",
    "response_format",
    "seed",
    "presence_penalty",
    "frequency_penalty",
)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _as_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _hash_any(obj) -> str | None:
    """dict/list → 确定性 JSON 哈希；字符串先尝试按 JSON 解析；其余转文本。"""
    if obj is None:
        return None
    if isinstance(obj, (dict, list)):
        return json_hash(obj)
    if isinstance(obj, str):
        try:
            parsed = json.loads(obj)
        except (TypeError, ValueError):
            return text_hash(obj)
        return json_hash(parsed)
    return text_hash(str(obj))


def extract_prompt(body) -> dict | None:
    """请求体的"提示内容"部分（messages / prompt / input）。"""
    if not isinstance(body, dict):
        return None
    picked = {key: body[key] for key in PROMPT_KEYS if key in body}
    return picked or None


def extract_params(body) -> dict | None:
    """请求体的"参数"部分（BHV-01 重复键的 params 分量）。"""
    if not isinstance(body, dict):
        return None
    picked = {key: body[key] for key in PARAM_KEYS if key in body}
    return picked or None


def extract_output_text(body) -> str:
    """响应体的助手文本（支持 OpenAI chat/completions、responses 与 Anthropic messages）。"""
    if not isinstance(body, dict):
        return ""
    parts: list[str] = []
    for choice in body.get("choices") or []:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message") or choice.get("delta") or {}
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts.extend(str(item.get("text", "")) for item in content if isinstance(item, dict))
    # Anthropic Messages API: top-level content = [{"type": "text", "text": "..."}]
    if not parts and isinstance(body.get("content"), list):
        for block in body["content"]:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
    if not parts and isinstance(body.get("output_text"), str):
        parts.append(body["output_text"])
    return "\n".join(parts)


def extract_tool_calls(body) -> list[dict]:
    """响应体里的工具调用（支持 OpenAI tool_calls 与 Anthropic tool_use）。"""
    if not isinstance(body, dict):
        return []
    calls: list[dict] = []
    for choice in body.get("choices") or []:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message") or {}
        if not isinstance(message, dict):
            continue
        for call in message.get("tool_calls") or []:
            if not isinstance(call, dict):
                continue
            fn = call.get("function") or {}
            calls.append({"name": fn.get("name"), "arguments": fn.get("arguments")})
    # Anthropic Messages API: content blocks with type == "tool_use"
    if not calls and isinstance(body.get("content"), list):
        for block in body["content"]:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                calls.append({"name": block.get("name"), "arguments": block.get("input")})
    return calls


def filter_headers(headers: dict | None, allow: tuple[str, ...], deny: tuple[str, ...]) -> dict:
    """只留白名单响应头，命中黑名单一律丢弃（凭据类不得落盘）。"""
    kept: dict[str, str] = {}
    for name, value in (headers or {}).items():
        key = str(name).lower()
        if any(re.fullmatch(pattern, key) for pattern in deny):
            continue
        if any(re.search(pattern, key) for pattern in allow):
            kept[key] = str(value)
    return kept


@dataclass
class CallContext:
    """一次调用的上下文（start_call 产出，finish_call 消费）。"""

    request_id: str
    session_id: str
    agent_id: str | None
    body: dict
    headers: dict
    route: str | None
    upstream_provider: str | None
    start_ts: float
    requested_model: str | None
    prompt_hash: str | None
    params_hash: str | None
    request_unparsed: bool = False


class SessionAccumulator:
    """会话窗口聚合（纯累加，不判定）。"""

    def __init__(self, session_id: str, agent_id: str | None, start_ts: float) -> None:
        self.session_id = session_id
        self.agent_id = agent_id
        self.start_ts = start_ts
        self.call_count = 0
        self.tokens_spent = 0
        self.cost_spent = 0.0
        self.repeat_calls = 0
        self._call_keys: dict[str, int] = {}
        self.tool_call_count = 0
        self.tool_repeat_max = 0
        self._last_tool_key: str | None = None
        self._tool_streak = 0
        self.progress_events = 0
        self.last_progress_ts: float | None = None
        self.error_count = 0
        self.usage_missing = 0
        self.charged_calls = 0
        self.cost_est_spent = 0.0
        self.est_calls = 0
        self.output_similarity_max: float | None = None
        self._last_shingles: dict | None = None

    def add_call(self, rec: PerCallRecord) -> None:
        self.call_count += 1
        total = rec.total_tokens
        if total is None and rec.prompt_tokens is not None and rec.completion_tokens is not None:
            total = rec.prompt_tokens + rec.completion_tokens  # 自报 total 缺失时的口径
        if total is None:
            self.usage_missing += 1
        else:
            self.tokens_spent += int(total)
        if rec.actual_charged is not None:
            self.cost_spent += float(rec.actual_charged)
            self.charged_calls += 1
        if rec.expected_cost is not None:
            self.cost_est_spent += float(rec.expected_cost)
            self.est_calls += 1
        if rec.prompt_hash and rec.params_hash:
            key = f"{rec.prompt_hash}|{rec.params_hash}"
            if key in self._call_keys:
                self.repeat_calls += 1
            self._call_keys[key] = self._call_keys.get(key, 0) + 1
        if rec.error_code:
            self.error_count += 1

    def add_tool(self, name: str, args_hash: str | None, result_hash: str | None, ts: float) -> int:
        """返回当前连续重复游程长度（1 表示本次是新组合）。"""
        self.tool_call_count += 1
        key = f"{name}|{args_hash}|{result_hash}"
        if key == self._last_tool_key:
            self._tool_streak += 1
        else:
            self._tool_streak = 1
            self._last_tool_key = key
        self.tool_repeat_max = max(self.tool_repeat_max, self._tool_streak - 1)
        return self._tool_streak

    def add_progress(self, ts: float) -> None:
        self.progress_events += 1
        self.last_progress_ts = ts

    def add_output(self, shingles: dict | None) -> None:
        """相邻调用输出相似度（严格相邻；不可比则断开相邻链，不跨调用比较）。"""
        if not isinstance(shingles, dict) or not (shingles.get("fingerprints") or shingles.get("minhash")):
            self._last_shingles = None
            return
        if self._last_shingles is not None:
            score = similarity(self._last_shingles, shingles)
            if score is not None:
                self.output_similarity_max = (score if self.output_similarity_max is None
                                              else max(self.output_similarity_max, score))
        self._last_shingles = shingles

    def to_record(self, now: float) -> PerSessionRecord:
        idle_from = self.last_progress_ts if self.last_progress_ts is not None else self.start_ts
        elapsed_hours = (now - self.start_ts) / 3600 if now > self.start_ts else 0.0
        consumption_rate = (self.cost_est_spent / elapsed_hours) if (self.est_calls and elapsed_hours > 0) else None
        return PerSessionRecord(
            session_id=self.session_id,
            agent_id=self.agent_id,
            window_start=_iso(self.start_ts),
            window_end=_iso(now),
            call_count=self.call_count,
            tokens_spent=self.tokens_spent,
            cost_spent=round(self.cost_spent, 10),
            repeat_ratio=(self.repeat_calls / self.call_count) if self.call_count else None,
            output_similarity_max=self.output_similarity_max,   # W4：相邻输出相似度最大值
            tool_repeat_count=self.tool_repeat_max,
            progress_events=self.progress_events,
            idle_elapsed_ms=max(0, int((now - idle_from) * 1000)),
            tokens_per_progress=self.tokens_spent / max(self.progress_events, 1),
            consumption_rate=consumption_rate,   # W3：Σ expected_cost / 窗口小时（独立口径）
            counters={
                "tool_calls": self.tool_call_count,
                "errors": self.error_count,
                "usage_missing": self.usage_missing,
                "charged_calls": self.charged_calls,
                "repeat_calls": self.repeat_calls,
            },
        )


class Recorder:
    """记录入口：拦截点只管调 start_call / finish_call / record_*，其余由本类负责。"""

    def __init__(
        self,
        config: Config,
        store: RecordStore | None = None,
        clock: Callable[[], float] = time.time,
        id_factory: Callable[[], str] | None = None,
        tokenizer=None,
        pricing: PricingEngine | None = None,
    ) -> None:
        self.config = config
        self.store = store or RecordStore(config.record_root, config.snapshot_mode, config.max_snapshot_bytes)
        self.clock = clock
        self.id_factory = id_factory or (lambda: uuid.uuid4().hex)
        self.tokenizer = tokenizer
        self.pricing = pricing if pricing is not None else PricingEngine(config)
        self.resolver = ModelIdentityResolver(config)
        self._sessions: dict[str, SessionAccumulator] = {}

    # ---------------------------------------------------------------- 会话
    def session(self, session_id: str, agent_id: str | None = None) -> SessionAccumulator:
        acc = self._sessions.get(session_id)
        if acc is None:
            acc = SessionAccumulator(session_id, agent_id, self.clock())
            self._sessions[session_id] = acc
        elif agent_id and not acc.agent_id:
            acc.agent_id = agent_id
        return acc

    def snapshot_session(self, session_id: str, agent_id: str | None = None, write: bool = True) -> PerSessionRecord:
        rec = self.session(session_id, agent_id).to_record(self.clock())
        if write:
            self.store.write_session(rec)
        return rec

    # ---------------------------------------------------------------- 调用
    def start_call(
        self,
        *,
        session_id: str,
        body: dict | None,
        request_id: str | None = None,
        agent_id: str | None = None,
        headers: dict | None = None,
        route: str | None = None,
        upstream_provider: str | None = None,
        request_unparsed: bool = False,
    ) -> CallContext:
        payload = body if isinstance(body, dict) else {}
        prompt = extract_prompt(payload)
        params = extract_params(payload)
        ctx = CallContext(
            request_id=request_id or self.id_factory(),
            session_id=session_id,
            agent_id=agent_id,
            body=payload,
            headers=dict(headers or {}),
            route=route,
            upstream_provider=upstream_provider,
            start_ts=self.clock(),
            requested_model=self.config.normalize_model(payload.get("model")),
            prompt_hash=json_hash(prompt) if prompt else None,
            params_hash=json_hash(params) if params else None,
            request_unparsed=request_unparsed,
        )
        self.session(session_id, agent_id)
        return ctx

    def finish_call(
        self,
        ctx: CallContext,
        *,
        status: int | None = None,
        response_body: dict | None = None,
        response_headers: dict | None = None,
        latency_ms: int | None = None,
        ttft_ms: int | None = None,
        actual_charged: float | None = None,
        balance_before: float | None = None,
        balance_after: float | None = None,
        error_code: str | None = None,
        evidence_extra: dict | None = None,
        canary: dict | None = None,
    ) -> PerCallRecord:
        body = response_body if isinstance(response_body, dict) else {}
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        filtered = filter_headers(response_headers, self.config.header_allow(), self.config.header_deny())
        tool_calls = extract_tool_calls(body)
        output_text = extract_output_text(body)

        requested_raw = ctx.body.get("model")
        evidence = {
            "response_model": body.get("model"),
            "requested_model_raw": requested_raw,   # W2：原始请求模型名，保证归一表更新后历史可复算
            "usage": usage or None,
            "request_unparsed": ctx.request_unparsed,
        }

        # W4 / v1.2：输出指纹（不含原文），支持 jaccard（默认）与 minhash（长输出无截断）
        similarity_cfg = self.config.behavior_similarity
        shingles = fingerprint(
            output_text,
            shingle_size=int(similarity_cfg.get("shingle_size", 3)),
            max_shingles=int(similarity_cfg.get("max_shingles", 1024)),
            casefold=bool(similarity_cfg.get("casefold", True)),
            method=str(similarity_cfg.get("method", "jaccard")),
            num_perm=int(similarity_cfg.get("num_perm", 128)),
        )
        evidence["output_shingles"] = shingles

        # 兼容 OpenAI 与 Anthropic usage 字段，并提取 cached / reasoning token 明细
        reported_prompt = _as_int(usage.get("prompt_tokens"))
        if reported_prompt is None:
            reported_prompt = _as_int(usage.get("input_tokens"))
        reported_completion = _as_int(usage.get("completion_tokens"))
        if reported_completion is None:
            reported_completion = _as_int(usage.get("output_tokens"))
        reported_total = _as_int(usage.get("total_tokens"))
        if reported_total is None and reported_prompt is not None and reported_completion is not None and "input_tokens" in usage:
            reported_total = reported_prompt + reported_completion

        prompt_details = usage.get("prompt_tokens_details") if isinstance(usage.get("prompt_tokens_details"), dict) else {}
        completion_details = usage.get("completion_tokens_details") if isinstance(usage.get("completion_tokens_details"), dict) else {}
        cached_tokens = _as_int(prompt_details.get("cached_tokens"))
        if cached_tokens is None:
            cached_tokens = _as_int(usage.get("cache_read_input_tokens"))
        reasoning_tokens = _as_int(completion_details.get("reasoning_tokens"))
        if cached_tokens is not None or reasoning_tokens is not None:
            evidence["token_details"] = {
                "cached_tokens": cached_tokens,
                "reasoning_tokens": reasoning_tokens,
            }

        sec_signals = scan_llm_output(output_text, tool_calls)
        if sec_signals:
            evidence["security_signals"] = sec_signals

        est_prompt = est_completion = None
        if self.tokenizer is not None:
            # 估算口径用 requested 族（声明侧），不受上游自报 served_model 影响
            family = self.resolver.resolve(requested_raw).family
            prompt_est = self.tokenizer.estimate_prompt(ctx.body, family)
            completion_est = self.tokenizer.estimate_completion(body, family)
            est_prompt = prompt_est.tokens
            est_completion = completion_est.tokens
            evidence["tokenizer"] = {
                "family": family,
                "prompt": prompt_est.to_dict(),
                "completion": completion_est.to_dict(),
                "approximate": prompt_est.approximate or completion_est.approximate,
                "unavailable": prompt_est.unavailable or completion_est.unavailable,
            }

        if evidence_extra:
            evidence.update(evidence_extra)

        # W3：费率复算（判定侧会按当前配置重算，此处为记录时口径留痕）
        tokenizer_info = evidence.get("tokenizer") or {}
        est_block = None
        if tokenizer_info.get("unavailable"):
            est_block = "tokenizer_unavailable"
        elif tokenizer_info.get("approximate"):
            est_block = "approximate"
        elif est_prompt is None or est_completion is None:
            est_block = "est_missing"
        estimate = self.pricing.estimate(
            upstream_provider=ctx.upstream_provider,
            requested=self.resolver.resolve(requested_raw),
            served=self.resolver.resolve(body.get("model")),
            est_prompt=est_prompt,
            est_completion=est_completion,
            est_block_reason=est_block,
            reported_prompt=reported_prompt,
            reported_completion=reported_completion,
            cached_prompt=cached_tokens,
            reasoning_completion=reasoning_tokens,
        )
        evidence["pricing"] = estimate.to_dict()

        rec = PerCallRecord(
            request_id=ctx.request_id,
            ts=_iso(self.clock()),
            session_id=ctx.session_id,
            agent_id=ctx.agent_id,
            requested_model=ctx.requested_model,
            served_model=self.config.normalize_model(body.get("model")),
            upstream_provider=ctx.upstream_provider,
            route=ctx.route,
            prompt_tokens=reported_prompt,
            completion_tokens=reported_completion,
            total_tokens=reported_total,
            est_prompt_tokens=est_prompt,
            est_completion_tokens=est_completion,
            expected_cost=estimate.expected_est,
            latency_ms=latency_ms,
            ttft_ms=ttft_ms,
            status=status,
            error_code=error_code,
            actual_charged=actual_charged,
            balance_before=balance_before,
            balance_after=balance_after,
            fingerprint=self._fingerprint(body, filtered, canary),
            prompt_hash=ctx.prompt_hash,
            output_hash=text_hash(output_text) if output_text else None,
            tool_args_hash=json_hash(tool_calls) if tool_calls else None,
            params_hash=ctx.params_hash,
            evidence=evidence,
        )
        rec.snapshot_ref = self.store.write_snapshot(
            ctx.session_id, ctx.request_id, {"request": ctx.body, "response": body}
        )
        self.store.append_call(rec)
        accumulator = self.session(ctx.session_id, ctx.agent_id)
        accumulator.add_call(rec)
        accumulator.add_output(shingles)
        return rec

    def record_canary_block(
        self,
        *,
        request_id: str,
        subject: dict,
        origin_session_id: str,
        origin_request_id: str | None,
        probe_id: str,
        signal: str,
        reason: str,
    ) -> PerCallRecord:
        """canary 配额超限：探针未执行，仍落一条 __canary__ 记录。

        目的：让"复核被配额拦下"可复算、可审计，并使 MDL-03 走既有降级路径
        （套件 incomplete → WARN + human_review），不出现 CRITICAL。
        """
        subject = subject if isinstance(subject, dict) else {}
        rec = PerCallRecord(
            request_id=request_id,
            ts=_iso(self.clock()),
            session_id=self.config.canary_session_id,
            agent_id=self.config.canary_agent_id,
            upstream_provider=subject.get("upstream_provider"),
            route=subject.get("route"),
            status=None,
            error_code="canary_quota_exceeded",
            fingerprint={
                "system_fingerprint": None,
                "logprobs_available": None,
                "headers": {},
                "canary": {
                    "probe_id": probe_id,
                    "signal": signal,
                    "subject": subject,
                    "origin_session_id": origin_session_id,
                    "origin_request_id": origin_request_id,
                    "applicable": True,
                    "executed": False,
                    "passed": None,
                    "expected": {},
                    "observed": {},
                    "error": f"quota_exceeded:{reason}",
                    "blocked_by": reason,
                },
            },
            evidence={
                "response_model": None,
                "requested_model_raw": subject.get("requested_model_raw"),
                "usage": None,
                "request_unparsed": False,
                "canary_blocked": reason,
            },
        )
        self.store.append_call(rec)
        self.session(rec.session_id, rec.agent_id).add_call(rec)
        return rec

    def _fingerprint(self, body: dict, filtered_headers: dict, canary: dict | None = None) -> dict:
        logprobs_available = None
        choices = body.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            logprobs_available = choices[0].get("logprobs") is not None
        return {
            "system_fingerprint": body.get("system_fingerprint"),
            "logprobs_available": logprobs_available,
            "headers": filtered_headers,
            "canary": canary,  # W2：canary 探针结果（无则为 None）
        }

    # ---------------------------------------------------------------- 事件
    def record_tool(self, session_id: str, name: str, args=None, result=None, agent_id: str | None = None) -> dict:
        ts = self.clock()
        payload = {
            "type": "tool",
            "ts": _iso(ts),
            "tool": str(name),
            "args_hash": _hash_any(args),
            "result_hash": _hash_any(result),
        }
        sec_signals = scan_tool_event(str(name), args, result)
        if sec_signals:
            payload["security_signals"] = sec_signals
        acc = self.session(session_id, agent_id)
        payload["repeat_streak"] = acc.add_tool(payload["tool"], payload["args_hash"], payload["result_hash"], ts)
        self.store.append_event(session_id, payload)
        self.store.write_tool_snapshot(
            session_id,
            ts=payload["ts"],
            tool=payload["tool"],
            args=args,
            result=result,
            args_hash=payload["args_hash"],
            result_hash=payload["result_hash"],
        )
        return payload

    def record_progress(self, session_id: str, kind: str | None = None, detail=None, agent_id: str | None = None) -> dict:
        ts = self.clock()
        payload = {
            "type": "progress",
            "ts": _iso(ts),
            "kind": kind,
            "detail_hash": _hash_any(detail),
        }
        self.session(session_id, agent_id).add_progress(ts)
        self.store.append_event(session_id, payload)
        return payload
