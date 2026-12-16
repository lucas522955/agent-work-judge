#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""events.py — W5：Finding → event 映射、dedup 与同源归并、降级/抑制登记。

event schema = 指令 §4 的 14 个字段
    event_id / ts / level / category / rule_id / session_id / request_id /
    requested_model / served_model / expected_cost / actual_charged / delta /
    tokens / evidence / threshold_snapshot / human_review_required / action_taken
  + W5 治理字段
    dedup_key（指令 §4：session_id + rule_id + subject）
    root_cause_id / related_rule_ids（同源归并，按 (session_id, subject)）
    suppression（降级 / 抑制显式登记，对齐 AWJ H13）

约定：
  - 词表封闭：level / category / rule_id 必须取自规则表，越界直接抛错（检测器不得自造）；
  - 未知值一律 null，不编造：call 记录缺失时模型 / 金额 / token 字段留 null；
  - CRITICAL 一律 human_review_required=true（即使上游 Finding 传 false）；
  - 映射是纯函数：同输入两次产出逐键一致（event_id 由内容派生，不用当前时间、不用随机数）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import CATEGORIES, LEVELS, Config
from .findings import Finding
from .hashing import sha256_bytes

LEVEL_ORDER = {level: index for index, level in enumerate(LEVELS)}

# 指令 §4 event schema 的固定键序（治理字段追加在后）
EVENT_FIELDS = (
    "event_id", "ts", "level", "category", "rule_id", "session_id", "request_id",
    "requested_model", "served_model", "expected_cost", "actual_charged", "delta",
    "tokens", "evidence", "threshold_snapshot", "human_review_required", "action_taken",
    "dedup_key", "root_cause_id", "related_rule_ids", "suppression",
)

TOKEN_FIELDS = ("prompt", "completion", "est_prompt", "est_completion")   # tokens 子结构键序（封闭）


def make_event_id(rule_id: str, session_id: str | None, request_id: str | None,
                  subject: str, ts: str) -> str:
    raw = f"{rule_id}|{session_id}|{request_id}|{subject}|{ts}"
    return "evt-" + sha256_bytes(raw.encode("utf-8"))[:16]


def make_dedup_key(session_id: str | None, rule_id: str, subject: str) -> str:
    return f"{session_id or '-'}|{rule_id}|{subject}"


def make_root_cause_id(session_id: str | None, subject: str) -> str:
    raw = f"{session_id or '-'}|{subject}"
    return "rc-" + sha256_bytes(raw.encode("utf-8"))[:12]


@dataclass
class SuppressionRegistry:
    """降级 / 抑制 / 遥测故障的显式登记（对齐 AWJ H13：异常不得被静默吞掉）。"""

    entries: list[dict] = field(default_factory=list)

    def record(self, *, kind: str, scope: str, key: str, reason: str,
               level: str | None = None, ts: str | None = None) -> dict:
        entry = {"kind": kind, "scope": scope, "key": key, "reason": reason,
                 "level": level, "ts": ts}
        self.entries.append(entry)
        return entry

    def for_key(self, key: str) -> list[dict]:
        return [item for item in self.entries if item["key"] == key]

    def to_list(self) -> list[dict]:
        return [dict(item) for item in self.entries]


class EventBuilder:
    """把 Finding 映射为 event；可选 store 用于按 request_id 补模型 / 金额 / token。"""

    def __init__(self, config: Config, store=None, registry: SuppressionRegistry | None = None) -> None:
        self.config = config
        self.store = store
        self.registry = registry if registry is not None else SuppressionRegistry()
        self._calls: dict[str, dict[str, dict]] = {}

    # ------------------------------------------------------------------ 内部
    def _call_for(self, session_id: str | None, request_id: str | None) -> dict | None:
        """按 (session_id, request_id) 取 per-call 记录；只读 store 现有接口，不改已签核模块。"""
        if self.store is None or not session_id or not request_id:
            return None
        if session_id not in self._calls:
            self._calls[session_id] = {
                str(row.get("request_id")): row for row in self.store.read_calls(session_id)
            }
        return self._calls[session_id].get(str(request_id))

    def _validate_vocabulary(self, finding: Finding) -> None:
        rule = self.config.rules.get(finding.rule_id)
        if rule is None:
            raise ValueError(f"rule_id 不在规则表：{finding.rule_id}（检测器不得自造）")
        if finding.level not in LEVELS:
            raise ValueError(f"level={finding.level!r} 不在词表 {LEVELS}")
        if finding.category not in CATEGORIES:
            raise ValueError(f"category={finding.category!r} 不在词表 {CATEGORIES}")
        if finding.category != rule.category:
            raise ValueError(f"{finding.rule_id} category={finding.category!r} 与规则表 {rule.category!r} 不一致")

    def _pick(self, call: dict | None, evidence: dict, *keys: str):
        for source in (call or {}, evidence):
            for key in keys:
                if key in source and source[key] is not None:
                    return source[key]
        declared = evidence.get("declared") if isinstance(evidence.get("declared"), dict) else {}
        for key in keys:
            if declared.get(key) is not None:
                return declared[key]
        return None

    # ------------------------------------------------------------------ 映射
    def build_one(self, finding: Finding) -> dict:
        self._validate_vocabulary(finding)
        call = self._call_for(finding.session_id, finding.request_id)
        evidence = dict(finding.evidence or {})

        expected = self._pick(call, evidence, "expected_cost")
        actual = self._pick(call, evidence, "actual_charged")
        delta = None
        if expected is not None and actual is not None:
            delta = round(float(actual) - float(expected), 12)

        tokens = {name: self._pick(call, evidence, f"{name}_tokens") for name in TOKEN_FIELDS}

        level = finding.level
        human_review = bool(finding.human_review_required) or level == "CRITICAL"
        dedup = make_dedup_key(finding.session_id, finding.rule_id, finding.subject)

        event = {
            "event_id": make_event_id(finding.rule_id, finding.session_id, finding.request_id,
                                      finding.subject, finding.ts),
            "ts": finding.ts,
            "level": level,
            "category": finding.category,
            "rule_id": finding.rule_id,
            "session_id": finding.session_id,
            "request_id": finding.request_id,
            "requested_model": self._pick(call, evidence, "requested_model"),
            "served_model": self._pick(call, evidence, "served_model"),
            "expected_cost": expected,
            "actual_charged": actual,
            "delta": delta,
            "tokens": tokens,
            "evidence": evidence,
            "threshold_snapshot": dict(finding.threshold_snapshot or {}),
            "human_review_required": human_review,
            "action_taken": None,
            "dedup_key": dedup,
            "root_cause_id": make_root_cause_id(finding.session_id, finding.subject),
            "related_rule_ids": sorted({str(item) for item in (evidence.get("related_rules") or [])}),
            "suppression": [],
        }
        if finding.downgraded_from:
            event["suppression"].append(self.registry.record(
                kind="downgrade", scope="finding", key=dedup,
                reason=f"证据不全，level 由 {finding.downgraded_from} 降为 {level}",
                level=level, ts=finding.ts))
        if level == "CRITICAL" and not finding.human_review_required:
            event["suppression"].append(self.registry.record(
                kind="forced_human_review", scope="finding", key=dedup,
                reason="CRITICAL 强制 human_review_required=true", level=level, ts=finding.ts))
        return event

    def build(self, findings: list[Finding]) -> list[dict]:
        events = [self.build_one(item) for item in findings]
        # 同源归并：同 (session_id, subject) 视为同一根因，related_rule_ids 互链汇总（只呈现，不抑制）
        groups: dict[str, set[str]] = {}
        for event in events:
            groups.setdefault(event["root_cause_id"], set()).add(event["rule_id"])
        for event in events:
            siblings = groups.get(event["root_cause_id"], set())
            event["related_rule_ids"] = sorted(set(event["related_rule_ids"]) | siblings - {event["rule_id"]})
        return events

    # ------------------------------------------------------------------ 归并视图
    @staticmethod
    def group_root_causes(events: list[dict]) -> list[dict]:
        """按 root_cause_id 汇总，供告警层按根因呈现（防刷屏），不丢任何 event。"""
        buckets: dict[str, dict] = {}
        for event in events:
            bucket = buckets.setdefault(event["root_cause_id"], {
                "root_cause_id": event["root_cause_id"],
                "session_id": event["session_id"],
                "rule_ids": [],
                "event_ids": [],
                "level": event["level"],
                "human_review_required": False,
            })
            bucket["rule_ids"].append(event["rule_id"])
            bucket["event_ids"].append(event["event_id"])
            bucket["human_review_required"] = bucket["human_review_required"] or event["human_review_required"]
            if LEVEL_ORDER[event["level"]] > LEVEL_ORDER[bucket["level"]]:
                bucket["level"] = event["level"]
        for bucket in buckets.values():
            bucket["rule_ids"] = sorted(set(bucket["rule_ids"]))
        return [buckets[key] for key in sorted(buckets)]
