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

import json
import re
from html import escape

import ui_template
from rules import index_rules

FILE_BY_PREFIX = {
    "req": "requirements.json",
    "tr": "trace.json",
    "tc": "tool_calls.json",
    "df": "data_flow.json",
    "art": "artifacts.json",
}

EXCEEDS_HINT = "派生需求数超过显式需求数"

VERDICT_CN = {
    "COMPLETED": "核验通过",
    "PARTIAL": "部分通过",
    "UNVERIFIABLE": "证据不足/待复核",
    "FAILED": "核验未通过",
}
SEVERITY_CN = {
    "NONE": "无风险",
    "LOW": "低风险",
    "MEDIUM": "中风险",
    "HIGH": "高风险",
    "CRITICAL": "严重",
}
INPUT_CN = {
    "requirements": "用户需求",
    "trace": "执行轨迹",
    "tool_calls": "工具调用记录",
    "data_flow": "数据流转",
    "artifacts": "最终产出",
}
STATUS_CN = {
    "ok": "正常",
    "missing": "缺失",
    "unusable": "不可用",
}
_GENERIC_REQ_RE = re.compile(r"^Execute agent session\s+", re.IGNORECASE)


def _derive_report_title(judgement: dict) -> str:
    """从需求条目中提取人类可读的任务名称，避免报告标题只剩一串 UUID 编号。"""
    case_id = str(judgement.get("case_id") or "")
    for item in judgement.get("requirement_results") or []:
        ref = item.get("requirement_ref") or {}
        raw = str(ref.get("text") or "").strip()
        if not raw or _GENERIC_REQ_RE.match(raw):
            continue
        cleaned = re.sub(r"[#>*`~]+", " ", raw)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ：:;；-—|")
        # 优先在句号/换行或「标题 请在/请按/请完成...」边界处截断，避免正文指令拼进标题
        first = re.split(r"[。！？!?\n]|(?:\s+(?:请在|请按|请完成|请根据|请基于|1\.))", cleaned, maxsplit=1)[0].strip()
        chosen = first if len(first) >= 4 else cleaned
        if len(chosen) >= 4:
            return (chosen[:39].rstrip() + "…") if len(chosen) > 40 else chosen
    return case_id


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
    case_id = judgement.get("case_id")
    human_title = _derive_report_title(judgement)
    verdict_raw = overall.get("verdict")
    severity_raw = overall.get("severity")
    verdict_cn = VERDICT_CN.get(verdict_raw, "")
    severity_cn = SEVERITY_CN.get(severity_raw, "")
    lines.append(f"# 评估报告：{human_title}")
    lines.append("")
    if human_title != case_id:
        lines.append(f"> 任务/会话编号：`{case_id}`")
    lines.append(f"> 生成时间 {judgement.get('generated_at')}；评估器版本 "
                 f"{judgement.get('judge_version')}；规则表版本 "
                 f"{judgement.get('rule_table_version')}。")
    lines.append("> 本报告由 `judgement.json` 渲染，不含渲染之外的结论。")
    lines.append("")

    # ---- 1 结论摘要
    lines.append("## 1. 结论摘要")
    lines.append("")
    v_display = f"{verdict_cn}（{verdict_raw}）" if verdict_cn else str(verdict_raw)
    s_display = f"{severity_cn}（{severity_raw}）" if severity_cn else str(severity_raw)
    lines.append(f"- 总体结论：**{v_display}**，风险等级 **{s_display}**")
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


# ---------------------------------------------------------------- report.html（W4）

FACT_OUTCOME = {
    "sourced": "有来源",
    "evidence_missing": "证据缺失",
    "suspected_fabrication": "疑似编造",
}
INPUT_ORDER = ["requirements", "trace", "tool_calls", "data_flow", "artifacts"]
STATUS_BADGE = {"ok": "v-COMPLETED", "missing": "v-FAILED", "unusable": "v-PARTIAL"}
PRIORITY_BADGE = {"P0": "s-CRITICAL", "P1": "s-MEDIUM", "P2": "s-LOW"}
NAV_ITEMS = [
    ("summary", "结论摘要"),
    ("inputs", "输入与自检"),
    ("requirement", "需求层"),
    ("fact", "事实层"),
    ("fabrication", "疑似编造"),
    ("process", "流程层"),
    ("improvements", "改进建议"),
    ("unverified", "无法判断"),
    ("appendix", "附录"),
]


def _esc(value) -> str:
    return escape("" if value is None else str(value), quote=True)


def _embed(obj) -> str:
    """内嵌 JSON：转义 </ 防止提前闭合 <script>。"""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _badge_verdict(value) -> str:
    cn = VERDICT_CN.get(value)
    label = f"{cn} ({value})" if cn else str(value or "—")
    return f'<span class="badge v-{_esc(value)}"><span>{_esc(label)}</span></span>'


def _badge_severity(value) -> str:
    cn = SEVERITY_CN.get(value)
    label = f"{cn} ({value})" if cn else str(value or "—")
    return f'<span class="badge s-{_esc(value)}"><span>{_esc(label)}</span></span>'


def _badge_status(status) -> str:
    cls = STATUS_BADGE.get(status, "v-UNVERIFIABLE")
    cn = STATUS_CN.get(status)
    label = f"{cn} ({status})" if cn else str(status or "—")
    return f'<span class="badge {cls}"><span>{_esc(label)}</span></span>'


def _badge_priority(priority) -> str:
    cls = PRIORITY_BADGE.get(priority, "s-NONE")
    return f'<span class="badge {cls}"><span>{_esc(priority)}</span></span>'


def _chip_entry(eid) -> str:
    return f'<button type="button" class="chip" data-entry="{_esc(eid)}"><span>{_esc(eid)}</span></button>'


def _chip_finding(fid) -> str:
    return f'<button type="button" class="chip chip-finding" data-finding="{_esc(fid)}"><span>{_esc(fid)}</span></button>'


def _chips(ids) -> str:
    return "".join(_chip_entry(i) for i in ids) if ids else '<span class="muted">—</span>'


def _td(inner: str, cls: str = "") -> str:
    attr = f' class="{cls}"' if cls else ""
    return f"<td{attr}><span>{inner}</span></td>"


def _scope_block(scope) -> str:
    if not scope:
        return '<span class="muted">—</span>'
    return (
        '<details class="scope"><summary><span>查看</span></summary>'
        f'<div class="scope-body"><span>{_esc(_scope_text(scope))}</span></div></details>'
    )


def _rule_text(finding_ids, findings_by_id: dict, rules_by_id: dict | None = None) -> str:
    ids: list[str] = []
    for fid in finding_ids or []:
        finding = findings_by_id.get(fid)
        if finding and finding["rule_id"] not in ids:
            ids.append(finding["rule_id"])
    if not ids:
        return '<span class="muted">—</span>'
    parts = []
    for rid in ids:
        rname = ((rules_by_id or {}).get(rid) or {}).get("name")
        if rname:
            parts.append(f'<span class="mono nowrap">{_esc(rid)}</span> <span class="muted small">{_esc(rname)}</span>')
        else:
            parts.append(f'<span class="mono nowrap">{_esc(rid)}</span>')
    return "<div>" + "<br/>".join(parts) + "</div>"


def _finding_evidence(finding_ids, findings_by_id: dict) -> list:
    out: list[str] = []
    for fid in finding_ids or []:
        for eid in (findings_by_id.get(fid) or {}).get("evidence_ids") or []:
            if eid not in out:
                out.append(eid)
    return out


def _filter_bar(target: str, total: int) -> str:
    return (
        f'<div class="filter" data-filter-group="{target}">'
        '<button type="button" class="filter-btn active" data-filter="all"><span>全部</span></button>'
        '<button type="button" class="filter-btn" data-filter="issue"><span>仅问题项</span></button>'
        f'<span class="filter-note" id="{target}-note"><span>显示 {total} / {total} 行</span></span>'
        "</div>"
    )


def _html_table(headers: list[str], rows: list[str], table_id: str = "") -> str:
    attr = f' id="{table_id}"' if table_id else ""
    head = "".join(f"<th><span>{_esc(h)}</span></th>" for h in headers)
    return (
        f'<div class="table-wrap"><table{attr}><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _section_summary(judgement: dict, rules_by_id: dict | None = None) -> str:
    overall = judgement.get("overall") or {}
    human_title = _derive_report_title(judgement)
    case_id = str(judgement.get("case_id") or "")
    if judgement.get("human_review_required"):
        review = '<span class="badge review"><span>需人工复核</span></span>'
    else:
        review = '<span class="badge s-NONE"><span>无需人工复核</span></span>'
    driving = (
        "".join(_chip_finding(fid) for fid in overall.get("driving_finding_ids") or [])
        or '<span class="muted">—</span>'
    )
    facts = judgement.get("fact_results") or []
    sourced_n = sum(1 for r in facts if r.get("fact_outcome") == "sourced")
    fab_n = sum(1 for r in facts if r.get("fact_outcome") == "suspected_fabrication")
    missing_n = sum(1 for r in facts if r.get("fact_outcome") == "evidence_missing")
    rule_id = overall.get("rule_id")
    rule_name = ((rules_by_id or {}).get(rule_id) or {}).get("name", "")
    rule_disp = f"{rule_id}（{rule_name}）" if rule_name else str(rule_id or "—")
    stats = [
        (len(facts), "核验事实总数"),
        (sourced_n, "可溯源通过"),
        (fab_n, "疑似编造"),
        (missing_n, "证据不足"),
        (len(judgement.get("improvements") or []), "改进建议"),
    ]
    stat_html = "".join(
        f'<div class="stat"><span class="stat-num">{n}</span><span class="stat-label">{_esc(label)}</span></div>'
        for n, label in stats
    )
    title_block = (
        f'<div style="margin-bottom:10px">'
        f'<div style="font-size:18px;font-weight:700;line-height:1.35"><span>{_esc(human_title)}</span></div>'
        + (f'<div class="muted small mono" style="margin-top:2px"><span>任务编号：{_esc(case_id)}</span></div>' if human_title != case_id else "")
        + "</div>"
    )
    return f"""<section id="summary" class="card">
  <h2><span>1. 结论摘要</span></h2>
  {title_block}
  <div class="verdict-row">{_badge_verdict(overall.get('verdict'))}{_badge_severity(overall.get('severity'))}{review}</div>
  <dl class="kv">
    <div class="kv-row"><dt><span>一句话结论</span></dt><dd><span>{_esc(overall.get('rationale'))}</span></dd></div>
    <div class="kv-row"><dt><span>判定依据规则</span></dt><dd><span class="mono">{_esc(rule_disp)}</span></dd></div>
    <div class="kv-row"><dt><span>关键触发项（finding）</span></dt><dd>{driving}</dd></div>
  </dl>
  <div class="stats">{stat_html}</div>
</section>"""


def _section_inputs(judgement: dict) -> str:
    inputs = judgement.get("inputs") or {}
    has_range = any((inputs.get(key) or {}).get("id_range") for key in INPUT_ORDER)
    rows = []
    for key in INPUT_ORDER:
        info = inputs.get(key) or {}
        sha = "通过" if info.get("sha256_ok") is True else ("未通过" if info.get("sha256_ok") is False else "未声明")
        cn_key = INPUT_CN.get(key)
        key_html = f'{_esc(cn_key)} <span class="mono muted small">({_esc(key)})</span>' if cn_key else f'<span class="mono nowrap">{_esc(key)}</span>'
        cells = [
            _td(key_html),
            _td(f'<span class="mono">{_esc(info.get("path"))}</span>'),
            _td(str(info.get("item_count", "—")), "num"),
            _td(_badge_status(info.get("status"))),
            _td(_esc(sha)),
        ]
        if has_range:
            idr = info.get("id_range") or {}
            id_text = f"{idr.get('first', '?')} ~ {idr.get('last', '?')}" if idr else "—"
            cells.append(_td(f'<span class="mono nowrap">{_esc(id_text)}</span>'))
        rows.append("<tr>" + "".join(cells) + "</tr>")
    headers = ["输入", "路径", "条目数", "状态", "sha256 校验"] + (["id 区间"] if has_range else [])
    table = _html_table(headers, rows)

    errors = judgement.get("input_errors") or []
    if errors:
        err_rows = [
            "<tr>"
            + _td(f'<span class="mono">{_esc(e.get("code"))}</span>')
            + _td(f'<span class="mono">{_esc(e.get("target"))}</span>')
            + _td(_esc(e.get("message")))
            + _td(_esc(e.get("impact") or "—"))
            + "</tr>"
            for e in errors
        ]
        err_html = _html_table(["类型", "对象", "说明", "影响"], err_rows)
    else:
        err_html = '<p class="empty"><span>无输入异常</span></p>'

    warnings = judgement.get("warnings") or []
    if warnings:
        warn_rows = [
            "<tr>"
            + _td(f'<span class="mono">{_esc(w.get("code"))}</span>')
            + _td(f'<span class="mono">{_esc(w.get("target"))}</span>')
            + _td(_esc(w.get("message")))
            + "</tr>"
            for w in warnings
        ]
        warn_html = _html_table(["类型", "对象", "说明"], warn_rows)
    else:
        warn_html = '<p class="empty"><span>无警告</span></p>'

    self_check = judgement.get("self_check") or {}
    suppressed = self_check.get("suppressed_fabrication_candidates") or []
    if suppressed:
        sup_rows = [
            "<tr>"
            + _td(_chip_entry(s.get("claim_id")))
            + _td(f'<span class="mono">{_esc(s.get("rule_id"))}</span>')
            + _td(_esc(s.get("note") or "—"))
            + _td(_scope_block(s.get("searched_scope")))
            + "</tr>"
            for s in suppressed
        ]
        sup_html = _html_table(["claim", "压制规则", "备注", "已检索范围"], sup_rows)
    else:
        sup_html = '<p class="empty"><span>无被压制的编造候选</span></p>'

    unlinked = self_check.get("unlinked_claims") or []
    if unlinked:
        un_rows = [
            "<tr>" + _td(_chip_entry(u.get("claim_id"))) + _td(_esc(u.get("reason"))) + "</tr>"
            for u in unlinked
        ]
        un_html = _html_table(["claim id", "登记理由"], un_rows)
    else:
        un_html = '<p class="empty"><span>无未挂靠需求的 FAILED claim</span></p>'

    ds = self_check.get("derivation_stats") or {}
    ist = self_check.get("index_stats") or {}
    claims_file = self_check.get("claims_file") or {}
    kv = [
        ("产出覆盖自检 claims_covered_artifacts", "是" if self_check.get("claims_covered_artifacts") else "否"),
        ("派生需求统计", f"explicit {ds.get('explicit_count', '—')} / derived {ds.get('derived_count', '—')} / exceeds_explicit {ds.get('exceeds_explicit', '—')}"),
        ("索引统计", f"条目 {ist.get('indexed_entries', '—')} / number {ist.get('numbers', '—')} / entity {ist.get('entities', '—')} / datetime {ist.get('datetimes', '—')} / citation {ist.get('citations', '—')}"),
        ("覆盖缺口 coverage_gaps", "、".join(self_check.get("coverage_gaps") or []) or "无"),
        ("被拒绝的隐式派生", f"{len(self_check.get('rejected_derivations') or [])} 条"),
        ("claims 文件", f"{claims_file.get('path', '—')}（sha256 {str(claims_file.get('sha256', ''))[:12]}…）"),
    ]
    kv_html = "".join(
        f'<div class="kv-row"><dt><span>{_esc(k)}</span></dt><dd><span>{_esc(v)}</span></dd></div>'
        for k, v in kv
    )
    hint = (
        f'<p class="hint"><span>{_esc(EXCEEDS_HINT)}</span></p>' if ds.get("exceeds_explicit") else ""
    )
    return f"""<section id="inputs" class="card">
  <h2><span>2. 输入与自检</span></h2>
  <h3><span>输入加载与校验</span></h3>
  {table}
  <h3><span>输入异常</span></h3>
  {err_html}
  <h3><span>警告</span></h3>
  {warn_html}
  <h3><span>评估器自检</span></h3>
  {hint}
  <dl class="kv">{kv_html}</dl>
  <h3><span>被压制的编造候选</span></h3>
  {sup_html}
  <h3><span>未挂靠需求的 FAILED claim 登记（H13）</span></h3>
  {un_html}
</section>"""


def _section_requirement(judgement: dict, findings_by_id: dict) -> str:
    rows = []
    for result in judgement.get("requirement_results") or []:
        ref = result.get("requirement_ref") or {}
        src = f'<span class="tag">{_esc(ref.get("kind", "—"))}</span>' + _chips(ref.get("source_evidence_ids") or [])
        rows.append(
            f'<tr id="row-{_esc(result.get("requirement_id"))}" data-verdict="{_esc(result.get("verdict"))}">'
            + _td(_chip_entry(result.get("requirement_id")))
            + _td(_esc(ref.get("text") or "—"), "wide")
            + _td(src)
            + _td(_esc(result.get("criticality") or "—"))
            + _td(_badge_verdict(result.get("verdict")) + _badge_severity(result.get("severity")))
            + _td(_rule_text(result.get("finding_ids"), findings_by_id))
            + _td(_chips(_finding_evidence(result.get("finding_ids"), findings_by_id)))
            + "</tr>"
        )
    table = _html_table(
        ["需求 id", "需求", "来源", "criticality", "状态", "规则", "证据"],
        rows,
        "req-table",
    )
    return f"""<section id="requirement" class="card">
  <h2><span>3. 需求层逐条结论</span></h2>
  {_filter_bar('req-table', len(rows))}
  {table}
</section>"""


def _derivation_line(claim) -> str:
    if not claim or not claim.get("derived"):
        return ""
    chain = claim.get("derivation_chain") or []
    if not chain:
        return '<div class="sub"><span>派生值（未附派生链）</span></div>'
    parts = []
    for step in chain:
        ins = "、".join(step.get("input_evidence_ids") or [])
        ok = "可复算" if step.get("recomputable") else "不可复算"
        parts.append(f'{_esc(step.get("op"))}({_esc(ins)}) = {_esc(step.get("output_value"))} · {ok}')
    return '<div class="sub"><span>派生链：' + " → ".join(parts) + "</span></div>"


def _section_fact(judgement: dict, findings_by_id: dict, claims_by_id: dict, rules_by_id: dict | None = None) -> str:
    rows = []
    for result in judgement.get("fact_results") or []:
        claim = claims_by_id.get(result.get("claim_id"))
        finding_ids = result.get("finding_ids") or []
        finding = findings_by_id.get(finding_ids[0]) if finding_ids else {}
        outcome = FACT_OUTCOME.get(result.get("fact_outcome"), result.get("fact_outcome") or "—")
        text_cell = _esc(result.get("claim_text") or "—") + _derivation_line(claim)
        rows.append(
            f'<tr id="row-{_esc(result.get("claim_id"))}" data-verdict="{_esc(result.get("verdict"))}">'
            + _td(f'<span class="mono nowrap">{_esc(result.get("claim_id"))}</span>')
            + _td(text_cell, "wide")
            + _td(_chip_entry(result.get("artifact_id")))
            + _td(
                f'<span class="tag">{_esc(outcome)}</span>'
                + _badge_verdict(result.get("verdict"))
                + _badge_severity(result.get("severity"))
            )
            + _td(_rule_text(finding_ids, findings_by_id, rules_by_id))
            + _td(_chips(finding.get("evidence_ids") or []))
            + _td(_scope_block(finding.get("searched_scope")))
            + "</tr>"
        )
    table = _html_table(
        ["claim id", "事实", "产出位置", "结论", "规则", "证据", "检索范围"],
        rows,
        "fact-table",
    )
    return f"""<section id="fact" class="card">
  <h2><span>4. 事实层核验</span></h2>
  {_filter_bar('fact-table', len(rows))}
  {table}
</section>"""


def _section_fabrication(judgement: dict, rules_by_id: dict) -> str:
    fabricated = [
        f for f in judgement.get("findings") or []
        if (rules_by_id.get(f["rule_id"]) or {}).get("fabrication")
    ]
    if not fabricated:
        return ""
    cards = []
    for finding in fabricated:
        rule = rules_by_id.get(finding["rule_id"]) or {}
        cards.append(
            f"""<article class="fab" id="row-{_esc(finding['finding_id'])}">
  <h3><span class="mono">{_esc(finding['finding_id'])}</span><span class="dot">·</span><span class="mono">{_esc(finding['rule_id'])}</span><span class="dot">·</span><span class="mono">{_esc(finding.get('subject_id') or '—')}</span></h3>
  <p class="fab-grade"><span>分级：{_esc(rule.get('name', ''))}，</span>{_badge_verdict(finding['verdict'])}{_badge_severity(finding['severity'])}</p>
  <p><span>理由：{_esc(finding['statement'])}</span></p>
  <p class="row-inline"><span>证据：</span>{_chips(finding.get('evidence_ids') or [])}</p>
  <p><span>已检索范围：{_esc(_scope_text(finding.get('searched_scope')))}</span></p>
</article>"""
        )
    return f"""<section id="fabrication" class="card card-danger">
  <h2><span>5. 疑似编造明细</span></h2>
  {''.join(cards)}
</section>"""


def _section_process(judgement: dict) -> str:
    review = judgement.get("process_review") or {}
    rows = []
    for check in review.get("checks") or []:
        rows.append(
            "<tr>"
            + _td(f'<span class="mono nowrap">{_esc(check.get("rule_id"))}</span>')
            + _td(_badge_verdict(check.get("verdict")) + _badge_severity(check.get("severity")))
            + _td("".join(_chip_finding(fid) for fid in check.get("finding_ids") or []))
            + _td(_esc(check.get("statement") or "—"), "wide")
            + "</tr>"
        )
    table = _html_table(["规则", "结论", "finding", "说明"], rows)
    notes = f'<p class="muted"><span>备注：{_esc(review["notes"])}</span></p>' if review.get("notes") else ""
    return f"""<section id="process" class="card">
  <h2><span>6. 流程层复盘</span></h2>
  <p class="narrative"><span>{_esc(review.get('narrative'))}</span></p>
  {table}
  {notes}
</section>"""


def _section_improvements(judgement: dict) -> str:
    rows = []
    for item in judgement.get("improvements") or []:
        rows.append(
            "<tr>"
            + _td(f'<span class="mono nowrap">{_esc(item.get("improvement_id"))}</span>')
            + _td(_badge_priority(item.get("priority")))
            + _td(_esc(item.get("text")), "wide")
            + _td("".join(_chip_finding(fid) for fid in item.get("related_finding_ids") or []))
            + "</tr>"
        )
    table = _html_table(["id", "优先级", "建议", "关联 finding"], rows)
    return f"""<section id="improvements" class="card">
  <h2><span>7. 改进建议</span></h2>
  {table}
</section>"""


def _section_unverified(judgement: dict) -> str:
    items = judgement.get("unverified") or []
    if not items:
        body = '<p class="empty"><span>无无法判断项</span></p>'
    else:
        body = "".join(
            f"""<article class="unv" id="row-{_esc(item['finding_id'])}">
  <h3><span class="mono">{_esc(item['finding_id'])}</span><span class="dot">·</span><span class="mono">{_esc(item.get('subject_id') or '—')}</span></h3>
  <p><span>{_esc(item.get('statement'))}</span></p>
  <p><span>已检索范围：{_esc(_scope_text(item.get('searched_scope')))}</span></p>
</article>"""
            for item in items
        )
    return f"""<section id="unverified" class="card">
  <h2><span>8. 无法判断项（UNVERIFIABLE 汇总）</span></h2>
  {body}
</section>"""


def _section_appendix(judgement: dict, used_rules: dict, meta: dict) -> str:
    rows = []
    for rid, rule in used_rules.items():
        rows.append(
            "<tr>"
            + _td(f'<span class="mono nowrap">{_esc(rid)}</span>')
            + _td(_esc(rule.get("name")))
            + _td(_badge_verdict(rule["verdict"]) if rule.get("verdict") else '<span class="muted">—</span>')
            + _td(_badge_severity(rule["severity"]) if rule.get("severity") else '<span class="muted">—</span>')
            + _td(_esc(rule.get("trigger")), "wide")
            + "</tr>"
        )
    rules_table = _html_table(["rule_id", "名称", "verdict", "severity", "触发条件"], rows)

    from evidence import FILE_BY_PREFIX

    prefix_rows = [
        "<tr>"
        + _td(f'<span class="mono">{_esc(prefix)}</span>')
        + _td(f'<span class="mono">{_esc(filename)}</span>')
        + "</tr>"
        for prefix, filename in FILE_BY_PREFIX.items()
    ]
    prefix_table = _html_table(["id 前缀", "文件"], prefix_rows)

    evidence_note = (
        "渲染时读取，内嵌为 EVIDENCE；点击 chip 离线可看"
        if not meta.get("live")
        else "点击 chip 时由 /api/entry 实时读取"
    )
    return f"""<section id="appendix" class="card">
  <h2><span>9. 附录</span></h2>
  <h3><span>本次引用的规则原文</span></h3>
  {rules_table}
  <h3><span>证据索引（id 前缀 → 文件）</span></h3>
  {prefix_table}
  <h3><span>数据来源与读取方式</span></h3>
  <dl class="kv">
    <div class="kv-row"><dt><span>判定数据</span></dt><dd><span class="mono">{_esc(meta.get('judgement_path') or 'judgement.json')}</span><span>（内嵌为 JUDGEMENT，未做任何裁剪或改写）</span></dd></div>
    <div class="kv-row"><dt><span>证据原文</span></dt><dd><span class="mono">{_esc(meta.get('case_dir') or '（未提供 case 目录）')}</span><span>（{_esc(evidence_note)}）</span></dd></div>
    <div class="kv-row"><dt><span>规则原文</span></dt><dd><span class="mono">scripts/rules.yaml</span><span>（仅内嵌本次引用到的 {len(used_rules)} 条）</span></dd></div>
    <div class="kv-row"><dt><span>离线</span></dt><dd><span>本页不引用任何外部资源</span></dd></div>
  </dl>
</section>"""


def _side_card(judgement: dict, meta: dict) -> str:
    overall = judgement.get("overall") or {}
    human_title = _derive_report_title(judgement)
    return f"""<aside class="side">
  <div class="card side-card">
    <h2><span>审计结论速览</span></h2>
    <p style="font-weight:600;margin-top:0"><span>{_esc(human_title)}</span></p>
    <div class="verdict-row">{_badge_verdict(overall.get('verdict'))}{_badge_severity(overall.get('severity'))}</div>
    <p class="muted"><span>{_esc(overall.get('rationale'))}</span></p>
    <h3><span>阅读提示</span></h3>
    <ul class="tips">
      <li><span>点击蓝色标签（如 <code>tc-001</code>）可展开查看原始工具/证据文本</span></li>
      <li><span>点击 finding 标签可直接定位到对应明细行</span></li>
      <li><span>表格上方可切换「仅问题项」快速聚焦异常</span></li>
    </ul>
    <h3><span>数据来源</span></h3>
    <p class="mono small"><span>{_esc(meta.get('judgement_path') or 'judgement.json')}</span></p>
    <p class="mono small"><span>{_esc(meta.get('case_dir') or '（未提供 case 目录）')}</span></p>
  </div>
</aside>"""


def render_html(judgement: dict, rules: dict, evidence_index: dict | None = None, *,
                live: bool = False, judgement_path: str = "", case_dir: str = "",
                back_link: str = "") -> str:
    """judgement.json → 自包含 report.html（内联 CSS/JS，数据内嵌，零外部依赖）。

    evidence_index 为 None 时 EVIDENCE 内嵌为 null：live=True（cli ui）由 /api/entry
    实时读取；live=False（render 未给 --case）时抽屉提示"未提供 case 目录"。
    """
    rules_by_id = index_rules(rules)
    findings = judgement.get("findings") or []
    findings_by_id = {f["finding_id"]: f for f in findings}
    claims_by_id = {c["claim_id"]: c for c in judgement.get("claims") or []}
    meta = {
        "case_id": judgement.get("case_id", ""),
        "generated_at": judgement.get("generated_at", ""),
        "judge_version": judgement.get("judge_version", ""),
        "rule_table_version": judgement.get("rule_table_version", ""),
        "judgement_path": judgement_path,
        "case_dir": case_dir,
        "live": bool(live),
    }

    used_ids = {f["rule_id"] for f in findings}
    overall_rule = (judgement.get("overall") or {}).get("rule_id")
    if overall_rule:
        used_ids.add(overall_rule)
    for check in (judgement.get("process_review") or {}).get("checks") or []:
        used_ids.add(check["rule_id"])
    used_rules = {}
    for rid in sorted(used_ids):
        rule = rules_by_id.get(rid) or {}
        used_rules[rid] = {
            "name": rule.get("name", ""),
            "verdict": rule.get("verdict", ""),
            "severity": rule.get("severity", ""),
            "trigger": rule.get("trigger", ""),
        }

    human_title = _derive_report_title(judgement)
    sections = [
        ("summary", _section_summary(judgement, rules_by_id)),
        ("inputs", _section_inputs(judgement)),
        ("requirement", _section_requirement(judgement, findings_by_id)),
        ("fact", _section_fact(judgement, findings_by_id, claims_by_id, rules_by_id)),
        ("fabrication", _section_fabrication(judgement, rules_by_id)),
        ("process", _section_process(judgement)),
        ("improvements", _section_improvements(judgement)),
        ("unverified", _section_unverified(judgement)),
        ("appendix", _section_appendix(judgement, used_rules, meta)),
    ]
    present = [(sid, text) for sid, text in sections if text]
    present_ids = {sid for sid, _ in present}
    nav = "".join(
        f'<a href="#{sid}"><span>{_esc(label)}</span></a>'
        for sid, label in NAV_ITEMS
        if sid in present_ids
    )
    meta_chips = (
        f'<span class="chip-meta"><span>任务</span><b>{_esc(human_title)}</b></span>'
        + (f'<span class="chip-meta"><span>编号</span><b>{_esc(meta["case_id"])}</b></span>' if human_title != meta["case_id"] else "")
        + f'<span class="chip-meta"><span>版本</span><b>{_esc(meta["judge_version"])}</b></span>'
        + f'<span class="chip-meta"><span>生成</span><b>{_esc(meta["generated_at"])}</b></span>'
    )
    back_html = (
        f'<a class="backlink" href="{_esc(back_link)}"><span>← 返回列表</span></a>' if back_link else ""
    )
    body = f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="brand"><span class="brand-mark"><span>AWJ</span></span><span class="brand-name"><span>AWJ 审计报告</span></span>{back_html}</div>
    <div class="meta">{meta_chips}</div>
  </div>
</header>
<nav class="secnav">{nav}</nav>
<main class="layout">
  <div class="main">
{chr(10).join(text for _, text in present)}
  </div>
  {_side_card(judgement, meta)}
</main>
<div class="backdrop" id="backdrop" hidden></div>
<aside class="drawer" id="drawer" hidden aria-label="证据原文">
  <div class="drawer-head">
    <h2 id="drawer-title"><span>证据</span></h2>
    <button type="button" class="drawer-close" id="drawer-close"><span>关闭</span></button>
  </div>
  <div class="drawer-body" id="drawer-body"></div>
</aside>"""

    data = "\n".join([
        "const JUDGEMENT = " + _embed(judgement) + ";",
        "const RULES = " + _embed(used_rules) + ";",
        "const EVIDENCE = " + (_embed(evidence_index) if evidence_index is not None else "null") + ";",
        "const META = " + _embed(meta) + ";",
    ])
    title = _esc(f"AWJ 审计报告 · {human_title}")
    return ui_template.document(title, body, data, ui_template.DETAIL_JS)


def _extract_embedded(html_text: str, name: str):
    """从 HTML 里取出 `const <name> = <JSON>;`，返回 (值, 错误信息)。"""
    marker = f"const {name} = "
    start = html_text.find(marker)
    if start < 0:
        return None, f"report.html 中未找到内嵌 {name}"
    start += len(marker)
    try:
        value, _ = json.JSONDecoder().raw_decode(html_text[start:])
    except ValueError as exc:
        return None, f"内嵌 {name} 不是合法 JSON：{exc}"
    return value, None


def render_html_check(judgement: dict, rules: dict, html_text: str) -> list[str]:
    """report.html 渲染自检，返回问题列表；非空即不落盘。口径对齐 render_check。"""
    problems: list[str] = []
    rules_by_id = index_rules(rules)
    self_check = judgement.get("self_check") or {}

    embedded, error = _extract_embedded(html_text, "JUDGEMENT")
    if error:
        problems.append(error)
    elif embedded != judgement:
        problems.append("内嵌 JUDGEMENT 与 judgement 不一致（html 与 json 不一致）")

    required = (
        [("finding", f["finding_id"]) for f in judgement.get("findings") or []]
        + [("需求", r["requirement_id"]) for r in judgement.get("requirement_results") or []]
        + [("claim", r["claim_id"]) for r in judgement.get("fact_results") or []]
        + [("改进建议", i["improvement_id"]) for i in judgement.get("improvements") or []]
        + [("无法判断项", u["finding_id"]) for u in judgement.get("unverified") or []]
        + [("H13 登记", u["claim_id"]) for u in self_check.get("unlinked_claims") or []]
    )
    for kind, ident in required:
        if ident not in html_text:
            problems.append(f"{kind} {ident} 未出现在 report.html")

    if judgement.get("human_review_required"):
        if ">需人工复核<" not in html_text:
            problems.append("human_review_required=true 时必须显示「需人工复核」（裁决 A-3）")
    else:
        if ">无需人工复核<" not in html_text:
            problems.append("human_review_required=false 时必须显示「无需人工复核」")
        if ">需人工复核<" in html_text:
            problems.append("human_review_required=false 时不得显示「需人工复核」")

    fabricated = [
        f for f in judgement.get("findings") or []
        if (rules_by_id.get(f["rule_id"]) or {}).get("fabrication")
    ]
    has_block = 'id="fabrication"' in html_text
    if fabricated and not has_block:
        problems.append("存在编造类 finding 时必须渲染疑似编造区块")
    if not fabricated and has_block:
        problems.append("不存在编造类 finding 时不得渲染疑似编造区块")

    if (self_check.get("derivation_stats") or {}).get("exceeds_explicit") and EXCEEDS_HINT not in html_text:
        problems.append("derivation_stats.exceeds_explicit=true 时必须出提示（D-09、B-2）")

    # 外部资源检查：严格禁止外部脚本/样式/字体/图片加载，但不误杀内嵌 JSON 或正文纯文本中的 URL
    style_blocks = re.findall(r"(?is)<style\b[^>]*>(.*?)</style>", html_text)
    for css in style_blocks:
        for pattern in ("http://", "https://", "@import"):
            if pattern in css:
                problems.append(f"report.html 的 CSS 出现外部引用迹象：{pattern}")
        if re.search(r"url\(\s*(?!['\"]?data:)", css, re.IGNORECASE):
            problems.append("report.html 的 CSS 出现 url() 引用")

    # 检查所有 HTML 标签属性（跳过 <script> / <style> 内容），防止外链脚本/样式/图片/超链接资源
    no_script_style = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", "", html_text)
    for tag in re.findall(r"<[^>]+>", no_script_style):
        if re.match(r"(?i)^<base\b", tag):
            problems.append("report.html 出现外部引用迹象：<base>")
        for match in re.finditer(r"""(?i)\b(?:src|href|action|poster|srcset|data)\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag):
            value = (match.group(1) or match.group(2) or "").strip()
            low = value.lower()
            if low.startswith("//") or low.startswith("http://") or low.startswith("https://"):
                problems.append(f"report.html 出现外部引用：{value[:40]}")

    # 检查 <script> 标签本身不得带外链 src，且手写 JS 逻辑（剥离内嵌数据声明后）不含外链 URL
    for open_tag, script_body in re.findall(r"(?is)(<script\b[^>]*>)(.*?)</script>", html_text):
        if re.search(r"(?i)\bsrc\s*=", open_tag):
            problems.append("report.html 的 <script> 出现外部 src 引用")
        js_code_lines = [
            line for line in script_body.splitlines()
            if not re.match(r"^\s*const\s+(?:JUDGEMENT|RULES|EVIDENCE|META)\s*=", line)
        ]
        js_code = "\n".join(js_code_lines)
        for pattern in ("http://", "https://"):
            if pattern in js_code:
                problems.append(f"report.html 的脚本代码出现外部引用迹象：{pattern}")

    return problems
