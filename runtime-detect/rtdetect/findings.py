#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""findings.py — Finding 结构与降级规则（W2 产出，W5 转 event）。

约定：
  - rule_id / category / level 只能取自规则表（detect_config.yaml），检测器不得自造；
  - finding_id 由 (rule_id, session_id, request_id, subject, ts) 派生，保证重放两次逐键一致；
  - ts 取触发记录的 ts，不取当前时间（同输入可复算）；
  - 降级（证据不全）时 level 降为 WARN、downgraded_from 记原 level、human_review_required 置 true；
  - CRITICAL 一律 human_review_required=true。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .config import Rule
from .hashing import sha256_bytes


def make_finding_id(rule_id: str, session_id: str | None, request_id: str | None, subject: str, ts: str) -> str:
    raw = f"{rule_id}|{session_id}|{request_id}|{subject}|{ts}"
    return sha256_bytes(raw.encode("utf-8"))[:16]


@dataclass
class Finding:
    finding_id: str
    ts: str
    rule_id: str
    category: str
    level: str
    downgraded_from: str | None
    subject: str
    session_id: str | None
    request_id: str | None
    searched_scope: dict
    evidence: dict
    threshold_snapshot: dict
    human_review_required: bool

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DetectionResult:
    """判定结果：findings 是规则命中；markers 是不构成判定、仅供审计与补表的标记。"""

    findings: list[Finding] = field(default_factory=list)
    markers: list[dict] = field(default_factory=list)

    def extend(self, other: "DetectionResult") -> None:
        self.findings.extend(other.findings)
        self.markers.extend(other.markers)

    @property
    def rule_ids(self) -> list[str]:
        return [item.rule_id for item in self.findings]

    def to_dict(self) -> dict:
        return {"findings": [item.to_dict() for item in self.findings], "markers": list(self.markers)}


def build_finding(
    *,
    rule: Rule,
    ts: str,
    subject: str,
    session_id: str | None,
    request_id: str | None,
    searched_scope: dict,
    evidence: dict,
    threshold_snapshot: dict,
    downgraded_from: str | None = None,
    human_review_required: bool | None = None,
) -> Finding:
    level = "WARN" if downgraded_from else rule.level
    if human_review_required is None:
        human_review_required = rule.level == "CRITICAL" or bool(downgraded_from)
    return Finding(
        finding_id=make_finding_id(rule.rule_id, session_id, request_id, subject, ts),
        ts=ts,
        rule_id=rule.rule_id,
        category=rule.category,
        level=level,
        downgraded_from=downgraded_from,
        subject=subject,
        session_id=session_id,
        request_id=request_id,
        searched_scope=searched_scope,
        evidence=evidence,
        threshold_snapshot=threshold_snapshot,
        human_review_required=human_review_required,
    )
