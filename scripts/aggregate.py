#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aggregate.py — 聚合层（M3）：R-AGG 族

把 findings 聚合成 requirement_results / fact_results / process_review.checks /
unverified / improvements / overall / human_review_required。

口径全部来自 rules.yaml：
  R-AGG-01 总体 verdict 五级顺序；R-AGG-02 severity 取全部 findings 最大值；
  R-AGG-03 输入缺失降级；R-AGG-04 参与总体 verdict 的范围（counts_toward_overall_verdict）；
  R-AGG-05 改进建议只能由 finding 派生，priority 由 A-4 映射唯一决定；
  R-AGG-06 同对象多规则取最严重、findings 全留；R-AGG-07 UNVERIFIABLE 汇总。
"""

from __future__ import annotations

from rules import RuleReject, index_rules


def _most_severe(findings: list[dict], verdict_order: list[str],
                 severity_order: list[str]) -> dict:
    """R-AGG-06：先比 verdict，再比 severity，取最严重的一条。"""
    return min(
        findings,
        key=lambda f: (verdict_order.index(f["verdict"]), severity_order.index(f["severity"])),
    )


def build_fact_results(claims: list[dict], findings: list[dict], rules: dict) -> list[dict]:
    verdict_order = rules["verdict_order"]
    severity_order = rules["severity_order"]
    results: list[dict] = []
    for claim in claims:
        claim_id = claim["claim_id"]
        related = [f for f in findings
                   if f.get("layer") == "fact" and f.get("subject_id") == claim_id]
        if not related:
            raise RuleReject(
                f"claim {claim_id} 没有任何 fact 层 finding："
                f"确定性事实由脚本判定，语义类事实须由 Agent 在 semantic_findings 中给出"
            )
        worst = _most_severe(related, verdict_order, severity_order)
        results.append({
            "claim_id": claim_id,
            "artifact_id": claim["artifact_id"],
            "claim_text": claim["text"],
            "fact_outcome": _FACT_OUTCOME[worst["verdict"]],
            "verdict": worst["verdict"],
            "severity": worst["severity"],
            "finding_ids": [f["finding_id"] for f in related],
        })
    return results


_FACT_OUTCOME = {
    "COMPLETED": "sourced",
    "UNVERIFIABLE": "evidence_missing",
    "FAILED": "suspected_fabrication",
    "PARTIAL": "evidence_missing",
}


def build_requirement_results(case, findings: list[dict], rules: dict) -> list[dict]:
    verdict_order = rules["verdict_order"]
    severity_order = rules["severity_order"]
    results: list[dict] = []
    for item in case.items.get("requirements", []):
        if not isinstance(item, dict) or item.get("kind") not in ("explicit", "derived"):
            continue
        req_id = item.get("id")
        related = [f for f in findings
                   if f.get("layer") == "requirement" and f.get("subject_id") == req_id]
        if not related:
            raise RuleReject(
                f"需求条目 {req_id} 没有任何 requirement 层 finding："
                f"需求层完成度属语义判断，须由 Agent 在 semantic_findings 中逐条给出"
            )
        worst = _most_severe(related, verdict_order, severity_order)
        result = {
            "requirement_id": req_id,
            "verdict": worst["verdict"],
            "severity": worst["severity"],
            "finding_ids": [f["finding_id"] for f in related],
            "statement": worst["statement"],
            "requirement_ref": {
                "kind": item["kind"],
                "text": item.get("text", ""),
                "source_evidence_ids": list(item.get("source_evidence_ids") or []),
            },
        }
        if item.get("criticality"):
            result["criticality"] = item["criticality"]
        results.append(result)
    return results


def build_process_review(narrative: str, findings: list[dict], rules: dict) -> dict:
    verdict_order = rules["verdict_order"]
    severity_order = rules["severity_order"]
    if not isinstance(narrative, str) or not narrative.strip():
        raise RuleReject(
            "process_review.narrative 不能为空：流程层复盘叙述由 Agent 按步骤顺序给出"
        )
    checks: list[dict] = []
    seen: list[str] = []
    for finding in findings:
        if finding.get("layer") != "process":
            continue
        rule_id = finding["rule_id"]
        if rule_id in seen:
            continue
        seen.append(rule_id)
        related = [f for f in findings
                   if f.get("layer") == "process" and f.get("rule_id") == rule_id]
        worst = _most_severe(related, verdict_order, severity_order)
        checks.append({
            "rule_id": rule_id,
            "verdict": worst["verdict"],
            "severity": worst["severity"],
            "finding_ids": [f["finding_id"] for f in related],
            "statement": worst["statement"],
        })
    return {"narrative": narrative, "checks": checks}


def build_unverified(findings: list[dict]) -> list[dict]:
    """R-AGG-07：全部 UNVERIFIABLE findings 及其 searched_scope。"""
    items: list[dict] = []
    for finding in findings:
        if finding.get("verdict") != "UNVERIFIABLE":
            continue
        item = {
            "finding_id": finding["finding_id"],
            "statement": finding["statement"],
            "searched_scope": finding["searched_scope"],
        }
        if finding.get("subject_id"):
            item["subject_id"] = finding["subject_id"]
        items.append(item)
    return items


def build_improvements(findings: list[dict], rules: dict) -> list[dict]:
    """R-AGG-05：改进建议只能由 finding 派生，文本取规则表模板，priority 由 A-4 映射决定。"""
    remediations = rules.get("remediations") or {}
    priority_map = rules["priority_map"]
    improvements: list[dict] = []
    seq = 0
    for finding in findings:
        template = remediations.get(finding["rule_id"])
        if not template:
            continue
        seq += 1
        subject = finding.get("subject_id") or finding["finding_id"]
        improvements.append({
            "improvement_id": f"imp-{seq:03d}",
            "text": template.format(subject=subject),
            "related_finding_ids": [finding["finding_id"]],
            "priority": priority_map[finding["severity"]],
        })
    return improvements


def compute_overall(findings: list[dict], case, rules: dict) -> dict:
    """R-AGG-01 / R-AGG-02 / R-AGG-03 / R-AGG-04。"""
    rules_by_id = index_rules(rules)
    severity_order = rules["severity_order"]
    participating = [
        f for f in findings
        if (rules_by_id.get(f["rule_id"]) or {}).get("counts_toward_overall_verdict")
    ]

    core_unusable = any(
        case.inputs_summary.get(key, {}).get("status") != "ok"
        for key in ("requirements", "artifacts")
    )

    if core_unusable:
        verdict = "UNVERIFIABLE"
        severity = "MEDIUM"
        driving = [f["finding_id"] for f in participating if f["verdict"] == "UNVERIFIABLE"]
        rationale = "requirements 或 artifacts 不可用，按 R-AGG-03 总体强制 UNVERIFIABLE。"
        rule_id = "R-AGG-03"
    else:
        failed_high = [f for f in participating
                       if f["verdict"] == "FAILED"
                       and severity_order.index(f["severity"]) <= severity_order.index("HIGH")]
        failed_low = [f for f in participating
                      if f["verdict"] == "FAILED"
                      and severity_order.index(f["severity"]) > severity_order.index("HIGH")]
        partial = [f for f in participating if f["verdict"] == "PARTIAL"]
        unverifiable = [f for f in participating if f["verdict"] == "UNVERIFIABLE"]

        rule_id = "R-AGG-01"
        if failed_high:
            verdict, driving = "FAILED", [f["finding_id"] for f in failed_high]
            rationale = "存在 verdict=FAILED 且 severity≥HIGH 的 finding，按 R-AGG-01 判 FAILED。"
        elif failed_low:
            verdict, driving = "PARTIAL", [f["finding_id"] for f in failed_low]
            rationale = "存在 verdict=FAILED 但 severity≤MEDIUM 的 finding，按 R-AGG-01 判 PARTIAL。"
        elif partial:
            verdict, driving = "PARTIAL", [f["finding_id"] for f in partial]
            rationale = "存在 verdict=PARTIAL 的 finding，按 R-AGG-01 判 PARTIAL。"
        elif unverifiable:
            verdict, driving = "UNVERIFIABLE", [f["finding_id"] for f in unverifiable]
            rationale = "存在 verdict=UNVERIFIABLE 的 finding，按 R-AGG-01 判 UNVERIFIABLE。"
        else:
            verdict, driving = "COMPLETED", []
            rationale = "参与总体 verdict 的 findings 全部 COMPLETED，按 R-AGG-01 判 COMPLETED。"

        # R-AGG-02：全部 findings（含流程层）的 severity 最大值
        severity = "NONE"
        for finding in findings:
            if severity_order.index(finding["severity"]) < severity_order.index(severity):
                severity = finding["severity"]
        if (case.inputs_summary.get("tool_calls", {}).get("status") != "ok"
                or case.inputs_summary.get("data_flow", {}).get("status") != "ok"):
            if severity_order.index(severity) > severity_order.index("LOW"):
                severity = "LOW"

    overall = {
        "verdict": verdict,
        "severity": severity,
        "rule_id": rule_id,
        "rationale": rationale,
    }
    if driving:
        overall["driving_finding_ids"] = driving
    return overall


def human_review_required(findings: list[dict], suppressed: list[dict]) -> bool:
    """裁决 A-3：存在 severity=CRITICAL 的 finding，或被压制的编造候选非空。"""
    return bool(suppressed) or any(f.get("severity") == "CRITICAL" for f in findings)
