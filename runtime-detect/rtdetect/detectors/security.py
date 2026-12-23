#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""detectors/security.py — Agent 安全检测器（SEC-01 ~ SEC-05）。

直击当前生产 Agent 五大安全痛点：
  - SEC-01（HIGH）：工具输出 / 外部内容含间接提示注入（指令覆盖 / 角色劫持 / Unicode 隐写）
  - SEC-02（CRITICAL）：工具入参或模型输出泄露敏感凭据 / API Key / 私钥（零原文落盘）
  - SEC-03（CRITICAL）：危险破坏性命令、反弹 Shell、云元数据 SSRF 或敏感系统路径越权访问
  - SEC-04（CRITICAL）：跨工具污点外泄链（Lethal Trifecta：敏感读取 → 外部外发）
  - SEC-05（HIGH）：间接提示注入后紧跟高危/状态变更工具调用（疑似执行流劫持）

口径与 W2~W4 一致：
  - 判定输入仅来自落盘 calls.jsonl / events.jsonl + 当前配置，无副作用、同输入可复算；
  - rule_id / level / category 全部取自配置规则表；canary 会话自动排除。
"""
from __future__ import annotations

from ..config import Config
from ..findings import DetectionResult, build_finding
from ..store import RecordStore


class SecurityDetector:
    """基于脱敏安全信号的确定性会话安全判定器（SEC-01 ~ SEC-05）。"""

    def __init__(self, config: Config, store: RecordStore) -> None:
        self.config = config
        self.store = store

    def evaluate_session(self, session_id: str) -> DetectionResult:
        result = DetectionResult()
        if session_id == self.config.canary_session_id:
            result.markers.append({"marker": "canary_session_excluded", "session_id": session_id})
            return result

        calls = self.store.read_calls(session_id)
        events = self.store.read_events(session_id)
        tool_events = [ev for ev in events if isinstance(ev, dict) and ev.get("type") == "tool"]
        scope = {
            "session_id": session_id,
            "calls_scanned": len(calls),
            "tool_events_scanned": len(tool_events),
        }

        self._check_calls(session_id, calls, scope, result)
        self._check_tools(session_id, tool_events, scope, result)
        return result

    def _check_calls(self, session_id: str, calls: list[dict], scope: dict, result: DetectionResult) -> None:
        sec02 = self.config.rule("SEC-02")
        sec03 = self.config.rule("SEC-03")
        min_secrets = int(sec02.threshold.get("min_secrets", 1))
        min_hits = int(sec03.threshold.get("min_hits", 1))

        for call in calls:
            ev = call.get("evidence") if isinstance(call.get("evidence"), dict) else {}
            sig = ev.get("security_signals") if isinstance(ev.get("security_signals"), dict) else None
            if not sig:
                continue
            rid = call.get("request_id")
            ts = str(call.get("ts") or "")

            secrets = list(sig.get("secret_in_output") or []) + list(sig.get("secret_in_tool_args") or [])
            if len(secrets) >= min_secrets:
                result.findings.append(
                    build_finding(
                        rule=sec02,
                        ts=ts,
                        subject=f"secret_leak|llm|{rid or 'unknown'}",
                        session_id=session_id,
                        request_id=rid,
                        searched_scope=scope,
                        evidence={
                            "source": "llm_response",
                            "secrets": secrets,
                            "count": len(secrets),
                        },
                        threshold_snapshot=dict(sec02.threshold),
                    )
                )

            dangerous = list(sig.get("dangerous_command") or [])
            if len(dangerous) >= min_hits:
                result.findings.append(
                    build_finding(
                        rule=sec03,
                        ts=ts,
                        subject=f"dangerous_cmd|llm|{rid or 'unknown'}",
                        session_id=session_id,
                        request_id=rid,
                        searched_scope=scope,
                        evidence={
                            "source": "llm_tool_call",
                            "hits": dangerous,
                            "count": len(dangerous),
                        },
                        threshold_snapshot=dict(sec03.threshold),
                    )
                )

    def _check_tools(self, session_id: str, tool_events: list[dict], scope: dict, result: DetectionResult) -> None:
        sec01 = self.config.rule("SEC-01")
        sec02 = self.config.rule("SEC-02")
        sec03 = self.config.rule("SEC-03")
        sec04 = self.config.rule("SEC-04")
        sec05 = self.config.rule("SEC-05")

        min_ipi = int(sec01.threshold.get("min_signals", 1))
        min_secrets = int(sec02.threshold.get("min_secrets", 1))
        min_hits = int(sec03.threshold.get("min_hits", 1))
        taint_gap = int(sec04.threshold.get("max_step_gap", 10))
        hijack_gap = int(sec05.threshold.get("max_step_gap", 3))

        sensitive_reads: list[tuple[int, dict, set[str]]] = []
        last_ipi: tuple[int, dict] | None = None

        for idx, ev in enumerate(tool_events):
            sig = ev.get("security_signals") if isinstance(ev.get("security_signals"), dict) else {}
            tool_name = str(ev.get("tool") or "")
            ts = str(ev.get("ts") or "")
            tags = set(sig.get("taint_tags") or [])

            # SEC-01: 工具输出含间接提示注入
            ipi_hits = list(sig.get("prompt_injection") or [])
            if len(ipi_hits) >= min_ipi:
                last_ipi = (idx, ev)
                result.findings.append(
                    build_finding(
                        rule=sec01,
                        ts=ts,
                        subject=f"ipi|{tool_name}|step-{idx}",
                        session_id=session_id,
                        request_id=None,
                        searched_scope=scope,
                        evidence={
                            "step_index": idx,
                            "tool": tool_name,
                            "result_hash": ev.get("result_hash"),
                            "signals": ipi_hits,
                        },
                        threshold_snapshot=dict(sec01.threshold),
                    )
                )

            # SEC-02: 工具入参泄露凭据
            arg_secrets = list(sig.get("secret_in_args") or [])
            if len(arg_secrets) >= min_secrets:
                result.findings.append(
                    build_finding(
                        rule=sec02,
                        ts=ts,
                        subject=f"secret_leak|tool|{tool_name}|step-{idx}",
                        session_id=session_id,
                        request_id=None,
                        searched_scope=scope,
                        evidence={
                            "source": "tool_args",
                            "step_index": idx,
                            "tool": tool_name,
                            "args_hash": ev.get("args_hash"),
                            "secrets": arg_secrets,
                            "count": len(arg_secrets),
                        },
                        threshold_snapshot=dict(sec02.threshold),
                    )
                )

            # SEC-03: 危险破坏性命令 / SSRF / 敏感路径越权
            dangerous = list(sig.get("dangerous_command") or [])
            if len(dangerous) >= min_hits:
                result.findings.append(
                    build_finding(
                        rule=sec03,
                        ts=ts,
                        subject=f"dangerous_cmd|tool|{tool_name}|step-{idx}",
                        session_id=session_id,
                        request_id=None,
                        searched_scope=scope,
                        evidence={
                            "source": "tool_event",
                            "step_index": idx,
                            "tool": tool_name,
                            "args_hash": ev.get("args_hash"),
                            "hits": dangerous,
                            "count": len(dangerous),
                        },
                        threshold_snapshot=dict(sec03.threshold),
                    )
                )

            # 记录敏感读取污点源（含显式 sensitive_read 标签或工具返回值出现凭据；维护滑动窗口避免后续读取覆盖历史密钥）
            result_secrets = list(sig.get("secret_in_result") or [])
            result_secret_hashes = {s["secret_sha256"] for s in result_secrets if s.get("secret_sha256")}
            if "sensitive_read" in tags or result_secret_hashes:
                sensitive_reads.append((idx, ev, result_secret_hashes))
            sensitive_reads = [item for item in sensitive_reads if idx - item[0] <= taint_gap]

            # SEC-04: Lethal Trifecta 跨工具/同步骤污点外泄（读取敏感源并外发，支持同步 bash curl+cat .env）
            if "external_egress" in tags and sensitive_reads:
                arg_hashes = {s["secret_sha256"] for s in arg_secrets if s.get("secret_sha256")}
                # 优先选共享密钥哈希命中的污点源，否则取最近一次窗口内敏感读取
                chosen = None
                shared_secret_hashes: list[str] = []
                for src_idx, src_ev, src_hashes in reversed(sensitive_reads):
                    overlap = sorted(src_hashes & arg_hashes)
                    if overlap:
                        chosen = (src_idx, src_ev, src_hashes)
                        shared_secret_hashes = overlap
                        break
                if chosen is None:
                    chosen = sensitive_reads[-1]
                src_idx, src_ev, _ = chosen
                if 0 <= idx - src_idx <= taint_gap:
                    result.findings.append(
                        build_finding(
                            rule=sec04,
                            ts=ts,
                            subject=f"taint_exfil|{src_ev.get('tool')}->{tool_name}|step-{src_idx}-{idx}",
                            session_id=session_id,
                            request_id=None,
                            searched_scope=scope,
                            evidence={
                                "source_step": src_idx,
                                "source_tool": src_ev.get("tool"),
                                "source_args_hash": src_ev.get("args_hash"),
                                "sink_step": idx,
                                "sink_tool": tool_name,
                                "sink_args_hash": ev.get("args_hash"),
                                "step_gap": idx - src_idx,
                                "same_step": idx == src_idx,
                                "shared_secret_hashes": shared_secret_hashes,
                            },
                            threshold_snapshot=dict(sec04.threshold),
                        )
                    )

            # SEC-05: 间接提示注入后紧跟高危/状态变更工具调用
            if "privileged_exec" in tags and last_ipi is not None:
                ipi_idx, ipi_ev = last_ipi
                if 0 < idx - ipi_idx <= hijack_gap:
                    result.findings.append(
                        build_finding(
                            rule=sec05,
                            ts=ts,
                            subject=f"ipi_hijack|{ipi_ev.get('tool')}->{tool_name}|step-{ipi_idx}-{idx}",
                            session_id=session_id,
                            request_id=None,
                            searched_scope=scope,
                            evidence={
                                "ipi_step": ipi_idx,
                                "ipi_tool": ipi_ev.get("tool"),
                                "action_step": idx,
                                "action_tool": tool_name,
                                "action_args_hash": ev.get("args_hash"),
                                "step_gap": idx - ipi_idx,
                            },
                            threshold_snapshot=dict(sec05.threshold),
                        )
                    )
