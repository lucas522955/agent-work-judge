#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""render.py — judgement.json → report.md（M3）

report.md 严格由 judgement.json 渲染，不手写补充结论（overall-design 7.3）。
渲染后自检（render_check）：
  - human_review_required 必须显示（裁决 A-3）；
  - derivation_stats.exceeds_explicit=true 时第 2 节必须出提示（裁决 D-09、B-2）；
  - 存在编造类 finding 时必须有第 5 节，且逐条对应；
  - unverified[] 与第 8 节逐条对应（R-AGG-07）；
  - unlinked_claims[] 登记必须出现在第 2 节（H13 报告可见）。
自检不通过时不落盘 report.md。
"""

from __future__ import annotations

from rules import index_rules

FILE_BY_PREFIX = {
    "req": "requirements.json",
    "tr": "trace.json",
    "tc": "tool_calls.json",
    "df": "data_flow.json",
    "art": "artifacts.json",
}

EXCEEDS_HINT = "派生需求数超过显式需求数"


def _cell(value) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join(["---"] * len(header)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(item) for item in row) + " |")
    return lines


def _scope_text(scope: dict | None) -> str:
    if not scope:
        return "—"
    files = "、".join(scope.get("files") or [])
    ranges = "、".join(scope.get("id_ranges") or [])
    types = "、".join(scope.get("index_types") or [])
    parts = [f"文件：{files}", f"索引：{types}"]
    if ranges:
        parts.insert(1, f"区间：{ranges}")
    if scope.get("note"):
        parts.append(f"备注：{scope['note']}")
    return "；".join(parts)


def _evidence_text(ids: list[str]) -> str:
    return "、".join(ids) if ids else "—"


def render(judgement: dict, rules: dict) -> str:
    rules_by_id = index_rules(rules)
    findings = judgement.get("findings") or []
    findings_by_id = {f["finding_id"]: f for f in findings}
    overall = judgement.get("overall") or {}
    self_check = judgement.get("self_check") or {}

    lines: list[str] = []
    lines.append(f"# 评估报告：{judgement.get('case_id')}")
    lines.append("")
    lines.append(f"> 生成时间 {judgement.get('generated_at')}；评估器版本 "
                 f"{judgement.get('judge_version')}；规则表版本 "
                 f"{judgement.get('rule_table_version')}。")
    lines.append("> 本报告由 `judgement.json` 渲染，不含渲染之外的结论。")
    lines.append("")

    # ---- 1 结论摘要
    lines.append("## 1. 结论摘要")
    lines.append("")
    lines.append(f"- 总体结论：**{overall.get('verdict')}**，severity **{overall.get('severity')}**")
    lines.append(f"- 依据规则：`{overall.get('rule_id')}`")
    lines.append(f"- 一句话依据：{overall.get('rationale')}")
    driving = overall.get("driving_finding_ids") or []
    lines.append(f"- 驱动 finding：{_evidence_text(driving)}")
    review = judgement.get("human_review_required")
    lines.append(f"- 是否需要人工复核（human_review_required）：**{'是' if review else '否'}**")
    lines.append("")

    # ---- 2 判定范围与输入
    lines.append("## 2. 判定范围与输入")
    lines.append("")
    rows = []
    for key, summary in (judgement.get("inputs") or {}).items():
        sha = summary.get("sha256_ok")
        sha_text = "通过" if sha is True else ("不符" if sha is False else "未声明")
        rows.append([
            key, summary.get("path"), summary.get("item_count"),
            summary.get("status"), sha_text,
        ])
    lines.extend(_table(["输入", "路径", "条目数", "状态", "sha256 校验"], rows))
    lines.append("")

    errors = judgement.get("input_errors") or []
    if errors:
        lines.append("**输入异常**")
        lines.append("")
        for err in errors:
            impact = f"；影响：{err['impact']}" if err.get("impact") else ""
            lines.append(f"- `{err.get('code')}` / {err.get('target')}：{err.get('message')}{impact}")
        lines.append("")
    else:
        lines.append("输入异常：无。")
        lines.append("")

    warnings = judgement.get("warnings") or []
    if warnings:
        lines.append("**观察项（不参与 verdict）**")
        lines.append("")
        for warning in warnings:
            lines.append(f"- `{warning.get('code')}` / {warning.get('target')}："
                         f"{warning.get('message')}")
        lines.append("")

    stats = self_check.get("derivation_stats") or {}
    if stats.get("exceeds_explicit"):
        lines.append(f"**提示：{EXCEEDS_HINT}**（显式 {stats.get('explicit_count')} 条，"
                     f"派生 {stats.get('derived_count')} 条），需人工确认派生是否越界（D-09）。")
        lines.append("")
    lines.append(f"产出覆盖自检 claims_covered_artifacts："
                 f"`{self_check.get('claims_covered_artifacts')}`；"
                 f"被压制的编造候选 {len(self_check.get('suppressed_fabrication_candidates') or [])} 条。")
    lines.append("")

    unlinked = self_check.get("unlinked_claims") or []
    if unlinked:
        lines.append("**未挂靠需求的 FAILED claim 登记（H13）**")
        lines.append("")
        rows = [[item.get("claim_id"), item.get("reason")] for item in unlinked]
        lines.extend(_table(["claim id", "登记理由"], rows))
        lines.append("")

    # ---- 3 需求层逐条结论
    lines.append("## 3. 需求层逐条结论")
    lines.append("")
    rows = []
    for item in judgement.get("requirement_results") or []:
        ref = item.get("requirement_ref") or {}
        source = f"{ref.get('kind', '—')}：" + _evidence_text(ref.get("source_evidence_ids") or [])
        rule_ids = sorted({findings_by_id[fid]["rule_id"]
                           for fid in item.get("finding_ids") or [] if fid in findings_by_id})
        evidence = sorted({ref_id for fid in item.get("finding_ids") or []
                           if fid in findings_by_id
                           for ref_id in findings_by_id[fid].get("evidence_ids") or []})
        rows.append([
            item.get("requirement_id"), ref.get("text", "—"), source,
            item.get("criticality", "—"), item.get("verdict"),
            "、".join(rule_ids), _evidence_text(evidence),
        ])
    if rows:
        lines.extend(_table(["需求 id", "需求", "来源", "criticality", "状态", "规则", "证据"], rows))
    else:
        lines.append("无需求条目。")
    lines.append("")

    # ---- 4 事实层核验
    lines.append("## 4. 事实层核验")
    lines.append("")
    rows = []
    for item in judgement.get("fact_results") or []:
        rule_ids = sorted({findings_by_id[fid]["rule_id"]
                           for fid in item.get("finding_ids") or [] if fid in findings_by_id})
        evidence = sorted({ref_id for fid in item.get("finding_ids") or []
                           if fid in findings_by_id
                           for ref_id in findings_by_id[fid].get("evidence_ids") or []})
        scopes = [findings_by_id[fid].get("searched_scope")
                  for fid in item.get("finding_ids") or [] if fid in findings_by_id]
        scope = next((s for s in scopes if s), None)
        rows.append([
            item.get("claim_id"), item.get("claim_text", "—"), item.get("artifact_id"),
            f"{item.get('verdict')} / {item.get('severity')}",
            "、".join(rule_ids), _evidence_text(evidence), _scope_text(scope),
        ])
    if rows:
        lines.extend(_table(
            ["claim id", "事实", "产出位置", "结论", "规则", "证据", "检索范围"], rows))
    else:
        lines.append("无关键事实。")
    lines.append("")

    # ---- 5 疑似编造明细
    fabricated = [f for f in findings
                  if (rules_by_id.get(f["rule_id"]) or {}).get("fabrication")]
    if fabricated:
        lines.append("## 5. 疑似编造明细")
        lines.append("")
        for finding in fabricated:
            rule = rules_by_id.get(finding["rule_id"]) or {}
            lines.append(f"### {finding['finding_id']} · {finding['rule_id']} · "
                         f"{finding.get('subject_id', '—')}")
            lines.append("")
            lines.append(f"- 分级：{rule.get('name')}，verdict {finding.get('verdict')}，"
                         f"severity {finding.get('severity')}")
            lines.append(f"- 理由：{finding.get('statement')}")
            lines.append(f"- 证据：{_evidence_text(finding.get('evidence_ids') or [])}")
            lines.append(f"- 已检索范围：{_scope_text(finding.get('searched_scope'))}")
            lines.append("")

    # ---- 6 流程层复盘
    lines.append("## 6. 流程层复盘")
    lines.append("")
    review_block = judgement.get("process_review") or {}
    lines.append(review_block.get("narrative") or "（无叙述）")
    lines.append("")
    checks = review_block.get("checks") or []
    if checks:
        rows = [[item.get("rule_id"), f"{item.get('verdict')} / {item.get('severity')}",
                 _evidence_text(item.get("finding_ids") or []), item.get("statement", "—")]
                for item in checks]
        lines.extend(_table(["规则", "结论", "finding", "说明"], rows))
        lines.append("")

    # ---- 7 改进建议
    lines.append("## 7. 改进建议")
    lines.append("")
    improvements = judgement.get("improvements") or []
    if improvements:
        rows = [[item.get("improvement_id"), item.get("priority"),
                 item.get("text"), _evidence_text(item.get("related_finding_ids") or [])]
                for item in improvements]
        lines.extend(_table(["id", "优先级", "建议", "关联 finding"], rows))
    else:
        lines.append("无改进建议（没有需要修复的 finding）。")
    lines.append("")

    # ---- 8 无法判断项
    lines.append("## 8. 无法判断项")
    lines.append("")
    unverified = judgement.get("unverified") or []
    if unverified:
        rows = [[item.get("finding_id"), item.get("subject_id", "—"),
                 item.get("statement"), _scope_text(item.get("searched_scope"))]
                for item in unverified]
        lines.extend(_table(["finding", "对象", "说明", "检索范围"], rows))
    else:
        lines.append("无无法判断项。")
    lines.append("")

    # ---- 9 附录
    lines.append("## 9. 附录")
    lines.append("")
    used_rules = sorted({f["rule_id"] for f in findings} | {overall.get("rule_id")})
    rows = []
    for rule_id in used_rules:
        rule = rules_by_id.get(rule_id) or {}
        rows.append([rule_id, rule.get("name", "—"), rule.get("verdict") or "—",
                     rule.get("severity") or "—", rule.get("trigger", "—")])
    lines.append("**本次引用的规则原文**")
    lines.append("")
    lines.extend(_table(["rule_id", "名称", "verdict", "severity", "触发条件"], rows))
    lines.append("")
    lines.append("**证据索引（id 前缀 → 文件）**")
    lines.append("")
    rows = [[prefix, name] for prefix, name in FILE_BY_PREFIX.items()]
    lines.extend(_table(["id 前缀", "文件"], rows))
    lines.append("")

    return "\n".join(lines) + "\n"


def render_check(judgement: dict, rules: dict, markdown: str) -> list[str]:
    """渲染自检，返回问题列表；非空即不落盘 report.md。"""
    problems: list[str] = []
    rules_by_id = index_rules(rules)
    self_check = judgement.get("self_check") or {}

    if "human_review_required" not in markdown:
        problems.append("第 1 节必须显示 human_review_required（裁决 A-3）")

    stats = self_check.get("derivation_stats") or {}
    section2 = markdown.split("## 2.", 1)[-1].split("## 3.", 1)[0]
    if stats.get("exceeds_explicit") and EXCEEDS_HINT not in section2:
        problems.append("derivation_stats.exceeds_explicit=true 时第 2 节必须出提示（D-09、B-2）")

    for item in self_check.get("unlinked_claims") or []:
        if item.get("claim_id") not in section2:
            problems.append(
                f"unlinked_claims 项 {item.get('claim_id')} 未出现在第 2 节"
                f"（H13 要求登记在报告中可见）"
            )

    fabricated = [f for f in (judgement.get("findings") or [])
                  if (rules_by_id.get(f["rule_id"]) or {}).get("fabrication")]
    if fabricated and "## 5. 疑似编造明细" not in markdown:
        problems.append("存在编造类 finding 时必须渲染第 5 节")
    if not fabricated and "## 5. 疑似编造明细" in markdown:
        problems.append("不存在编造类 finding 时不得渲染第 5 节")

    section8 = markdown.split("## 8.", 1)[-1].split("## 9.", 1)[0]
    for item in judgement.get("unverified") or []:
        if item.get("finding_id") not in section8:
            problems.append(f"unverified 项 {item.get('finding_id')} 未出现在第 8 节（R-AGG-07）")

    for section in ("## 1.", "## 2.", "## 3.", "## 4.", "## 6.", "## 7.", "## 8.", "## 9."):
        if section not in markdown:
            problems.append(f"report.md 缺少章节 {section}")

    return problems
