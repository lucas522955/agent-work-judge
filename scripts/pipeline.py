#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pipeline.py — 评估编排（M2 起，M3 扩展为全量规则族）

分工（overall-design 第 6 节）：脚本负责确定性部分，Agent 负责语义部分。
  prepare  加载校验 → 建索引 → 召回关键事实候选 → 需求显式化结构自检
           产出 runs/<case_id>/prepared.json，供 Agent 确认 claim 与语义判定
  judge    读 Agent 确认的 claims.json → 证据回溯（rules.judge_claim）
           → 语义 findings 硬约束（rules.build_semantic_findings）
           → 聚合（aggregate）→ schema 校验 + validate.py 硬校验 → 落盘 judgement.json
           → 渲染 report.md 与 report.html（render，含渲染自检）

入口见 cli.py；本文件只做编排，不含判定口径。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aggregate as aggregate_mod
import claims as claims_mod
import evidence as evidence_mod
import hashutil
import indexer as indexer_mod
import loader as loader_mod
import render as render_mod
import requirements as requirements_mod
import rules as rules_mod
import schema_check
import validate as validate_mod

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "scripts" / "rules.yaml"
JUDGEMENT_SCHEMA = ROOT / "design" / "schema" / "judgement.schema.json"
JUDGE_VERSION = "0.4.0"
CST = timezone(timedelta(hours=8))


class PipelineReject(Exception):
    """流水线拒跑：输入或 claims 不满足前置条件，不产出 judgement。"""


def _now() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def _write_json(path: Path, data) -> None:
    """按字节写出：换行恒为 LF，归档字节跨平台稳定（v1.1 W1 核验单裁定 2）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))


def _sha256(path: Path) -> str:
    """统一哈希口径：换行归一为 LF 后计算（hashutil），与 claims_file 声明一致。"""
    return hashutil.sha256_file(path)


def _claims_file_ref(path: Path) -> dict:
    """裁决 C-21：归档声明。相对项目根时记相对路径，否则记绝对路径。"""
    resolved = path.resolve()
    try:
        rel = resolved.relative_to(ROOT)
        return {"path": rel.as_posix(), "sha256": _sha256(resolved)}
    except ValueError:
        return {"path": resolved.as_posix(), "sha256": _sha256(resolved)}


def _display_path(path: Path) -> str:
    """展示用路径（report.html 的 META）：相对项目根，失败则回退 POSIX 绝对路径。"""
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


# ---------------------------------------------------------------- prepare

def cmd_prepare(args) -> int:
    case_dir = Path(args.case)
    out_dir = Path(args.out)
    try:
        case = loader_mod.load_case(case_dir)
    except loader_mod.CaseFatal as exc:
        print(f"拒跑：{exc}")
        return 2

    index = indexer_mod.EvidenceIndex.build(case)
    requirement_view = requirements_mod.analyze(case)
    candidates = claims_mod.extract_candidates(case)

    prepared = {
        "case_id": case.case_id,
        "generated_at": _now(),
        "inputs": case.inputs_summary,
        "input_errors": case.input_errors,
        "warnings": case.warnings + requirement_view["warnings"],
        "index_stats": index.stats(),
        "indexed_files": [indexer_mod.FILE_NAME[key] for key in indexer_mod.EVIDENCE_KEYS
                          if key not in index.missing_files],
        "evidence_index_excludes": ["artifacts.json（产出是 claim 来源，不作证据，避免自证）"],
        "requirements": requirement_view,
        "artifact_ids": [item["id"] for item in case.items.get("artifacts", [])
                         if isinstance(item, dict) and item.get("id")],
        "supported_kinds": list(claims_mod.SUPPORTED_KINDS),
        "semantic_kinds": [kind for kind in claims_mod.ALL_KINDS
                           if kind not in claims_mod.SUPPORTED_KINDS],
        "candidates": candidates,
    }
    path = out_dir / "prepared.json"
    _write_json(path, prepared)
    print(f"已写出 {path}")
    print(f"候选关键事实 {len(candidates)} 条，索引条目 {index.stats()['indexed_entries']} 个")
    if case.input_errors:
        print(f"输入异常 {len(case.input_errors)} 项，见 prepared.json 的 input_errors")
    return 0


# ---------------------------------------------------------------- judge

def _tainted_ids(case) -> set[str]:
    """截断沿 data_flow 向上游传播：tc 输出被截断时，由它派生的 df 同样不完整。"""
    truncated = {err["target"] for err in case.input_errors
                 if err["code"] == "output_truncated"}
    tainted = set(truncated)
    changed = True
    while changed:
        changed = False
        for item in case.items.get("data_flow", []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            ref = (item.get("from") or {}).get("ref")
            if ref in tainted and item["id"] not in tainted:
                tainted.add(item["id"])
                changed = True
    return tainted


def cmd_judge(args) -> int:
    case_dir = Path(args.case)
    out_dir = Path(args.out)
    claims_path = Path(args.claims)

    try:
        case = loader_mod.load_case(case_dir)
    except loader_mod.CaseFatal as exc:
        print(f"拒跑：{exc}")
        return 2

    rules = rules_mod.load_rules(RULES_PATH)
    rules_by_id = rules_mod.index_rules(rules)
    index = indexer_mod.EvidenceIndex.build(case)
    requirement_view = requirements_mod.analyze(case)

    artifacts_usable = case.inputs_summary.get("artifacts", {}).get("status") == "ok"
    claims_doc: dict = {}
    claims_list: list[dict] = []
    # claims_file 为必填归档字段（M3 核验单第 3 节第 2 项）：无论 artifacts 是否可用都必须存在
    if not claims_path.exists():
        print(f"拒跑：找不到 claims 文件 {claims_path}（self_check.claims_file 为必填归档字段）")
        return 2
    claims_doc = schema_check.load_json(claims_path)
    if artifacts_usable:
        claims_list = claims_doc.get("claims") or []
        claim_errors = claims_mod.validate_claims(claims_list, case)
        if claim_errors:
            print("拒跑：claims 清单不合法")
            for err in claim_errors:
                print(f"  - {err}")
            return 2

    artifact_ids = [item["id"] for item in case.items.get("artifacts", [])
                    if isinstance(item, dict) and item.get("id")]
    coverage = claims_mod.coverage(
        claims_list, artifact_ids, claims_doc.get("reviewed_artifact_ids") or [])

    incomplete_ids = [key for key, summary in case.inputs_summary.items()
                      if summary.get("status") != "ok"]
    tainted = _tainted_ids(case)
    truncated_ids = sorted({err["target"] for err in case.input_errors
                            if err["code"] == "output_truncated"})
    incomplete = bool(incomplete_ids or truncated_ids)
    incomplete_note = None
    if incomplete:
        parts = []
        if incomplete_ids:
            parts.append("不可用输入：" + "、".join(incomplete_ids))
        if truncated_ids:
            parts.append("输出被截断：" + "、".join(truncated_ids))
        incomplete_note = "；".join(parts)

    ctx = rules_mod.JudgeContext(
        incomplete=incomplete,
        incomplete_note=incomplete_note,
        tainted=tainted,
        covered=coverage["claims_covered_artifacts"],
    )
    if not ctx.covered:
        print("注意：R-AGG-08 前置自检未过，以下 art 片段既未被 claim 引用也未列入 "
              "reviewed_artifact_ids；编造类判定一律降级为 R-EVD-13（裁决 C-15）：")
        for art_id in coverage["missing_artifact_ids"]:
            print(f"  - {art_id}")

    findings: list[dict] = []
    suppressed: list[dict] = []
    seq = 0

    def add_finding(spec: dict, layer: str, subject_id: str | None = None) -> str:
        nonlocal seq
        seq += 1
        finding_id = f"f-{seq:03d}"
        finding = {
            "finding_id": finding_id,
            "rule_id": spec["rule_id"],
            "layer": layer,
            "verdict": spec["verdict"],
            "severity": spec["severity"],
            "evidence_ids": spec["evidence_ids"],
            "statement": spec["statement"],
        }
        if subject_id:
            finding["subject_id"] = subject_id
        if "searched_scope" in spec:
            finding["searched_scope"] = spec["searched_scope"]
        findings.append(finding)
        return finding_id

    # ---- 输入不可用：按 R-EVD-10 登记留痕不全，为总体降级提供可追溯的 driving finding
    for key, summary in case.inputs_summary.items():
        if summary.get("status") == "ok":
            continue
        target = summary.get("path") or key
        scope = index.scope(
            ["number", "datetime", "citation", "entity"],
            f"输入 {target} 不可用（status={summary.get('status')}），未纳入检索范围。",
        )
        statement = (f"输入 {target} 不可用（{summary.get('status')}），相关结论按 R-EVD-10 "
                     f"判无法核验，不得据此判疑似编造。")
        add_finding({
            "rule_id": "R-EVD-10",
            "verdict": rules_by_id["R-EVD-10"]["verdict"],
            "severity": rules_by_id["R-EVD-10"]["severity"],
            "evidence_ids": [],
            "statement": statement,
            "searched_scope": scope,
        }, "fact")

    # ---- 事实层：确定性回溯（语义类事实由 Agent 在 semantic_findings 中判定）
    claims_by_id = {claim["claim_id"]: claim for claim in claims_list}
    for claim in claims_list:
        if claim["kind"] not in claims_mod.SUPPORTED_KINDS:
            continue
        spec = rules_mod.judge_claim(claim, case, index, rules, ctx)
        if spec.get("_auto_chain"):
            # 探测命中：由评估器自动构造派生链，claim 转为派生值（裁决 C-18）
            claim["derived"] = True
            claim["derivation_chain"] = spec["_auto_chain"]
        add_finding(spec, "fact", claim["claim_id"])
        if spec.get("_suppressed_rule"):
            suppressed.append({
                "claim_id": claim["claim_id"],
                "rule_id": spec["_suppressed_rule"],
                "searched_scope": spec["searched_scope"],
                "note": incomplete_note or "产出覆盖未完成，编造类判定降级（裁决 C-15）。",
            })

    # ---- 语义层：Agent 判定 + 脚本硬约束
    requirement_items = {
        item.get("id"): item for item in case.items.get("requirements", [])
        if isinstance(item, dict) and item.get("kind") in ("explicit", "derived")
    }
    semantic_specs, semantic_suppressed = rules_mod.build_semantic_findings(
        claims_doc.get("semantic_findings") or [], case, index, rules, ctx,
        claims_by_id, requirement_items,
    )
    # ---- 需求层交叉校验：R-REQ-01 必须与其支撑 claim 的事实层最终结论一致
    fact_items = [f for f in findings if f.get("layer") == "fact"]
    fact_items.extend(spec for spec in semantic_specs if spec.get("layer") == "fact")
    fact_verdicts = rules_mod.fact_verdicts_by_claim(fact_items, rules)
    rules_mod.crosscheck_requirement_findings(
        semantic_specs, fact_verdicts, requirement_items, rules, index)
    for spec in semantic_specs:
        add_finding(spec, spec["layer"], spec["subject_id"])
    suppressed.extend(semantic_suppressed)

    # ---- 聚合
    fact_results = aggregate_mod.build_fact_results(claims_list, findings, rules)
    requirement_results = aggregate_mod.build_requirement_results(case, findings, rules)
    process_review = aggregate_mod.build_process_review(
        (claims_doc.get("process_review") or {}).get("narrative", ""), findings, rules)
    unverified = aggregate_mod.build_unverified(findings)
    improvements = aggregate_mod.build_improvements(findings, rules)
    overall = aggregate_mod.compute_overall(findings, case, rules)
    human_review = aggregate_mod.human_review_required(findings, suppressed)

    warnings = list(case.warnings) + list(requirement_view["warnings"])
    if any(num.note == "byte_base_ambiguous" for _entry, num in index.numbers):
        warnings.append({
            "code": "unit_base_observation",
            "target": "tool_calls.json / data_flow.json",
            "message": "留痕中出现字节单位，按 1024 进制归一；1024 与 1000 口径视为等价，"
                       "仅记观察项，不判编造（D-07）。",
        })

    # dimension 是内部检索用的维度提示，judgement.schema.json 的 claim 不含该字段
    claims_out = [
        {key: value for key, value in claim.items() if key != "dimension"}
        for claim in claims_list
    ]

    self_check = {
        "claims_covered_artifacts": coverage["claims_covered_artifacts"],
        "coverage_gaps": requirement_view["coverage_gaps"],
        "rejected_derivations": requirement_view["rejected_derivations"],
        "index_stats": index.stats(),
        "derivation_stats": requirement_view["derivation_stats"],
        "suppressed_fabrication_candidates": suppressed,
        # H13：事实层判 FAILED 但未被任何需求层 claim_refs 引用的 claim，由 Agent 在 claims.json 显式登记
        "unlinked_claims": claims_doc.get("unlinked_claims") or [],
    }
    self_check["claims_file"] = _claims_file_ref(claims_path)

    judgement = {
        "schema_version": "1.0.0",
        "case_id": case.case_id,
        "generated_at": _now(),
        "judge_version": JUDGE_VERSION,
        "rule_table_version": str(rules.get("version", "1.0.0")),
        "inputs": case.inputs_summary,
        "input_errors": case.input_errors,
        "warnings": warnings,
        "self_check": self_check,
        "claims": claims_out,
        "findings": findings,
        "requirement_results": requirement_results,
        "fact_results": fact_results,
        "process_review": process_review,
        "unverified": unverified,
        "improvements": improvements,
        "overall": overall,
        "human_review_required": human_review,
    }

    # ---- 闸门一：schema 校验
    schema_errors = schema_check.validate(judgement, schema_check.load_json(JUDGEMENT_SCHEMA))
    if schema_errors:
        print("拒跑：judgement 不符合 schema（不落盘）")
        for err in schema_errors:
            print(f"  - {err}")
        return 1

    # ---- 闸门二：validate.py 硬校验
    ids, present, case_errors = validate_mod.load_case(case_dir)
    hard_errors = list(case_errors)
    hard_errors.extend(validate_mod.validate_judgement(judgement, rules, ids, present, case_dir))
    if hard_errors:
        print("拒跑：judgement 未通过 validate.py 硬校验（不落盘）")
        for err in hard_errors:
            print(f"  - {err}")
        return 1

    path = out_dir / "judgement.json"
    _write_json(path, judgement)

    # ---- 渲染 report.md 与 report.html（含渲染自检，自检全过才落盘）
    markdown = render_mod.render(judgement, rules)
    render_problems = render_mod.render_check(judgement, rules, markdown)
    if render_problems:
        print("拒跑：report.md 渲染自检未通过（不落盘 report.md）")
        for problem in render_problems:
            print(f"  - {problem}")
        return 1

    evidence_index = evidence_mod.build_evidence_index(
        case_dir, evidence_mod.collect_evidence_ids(judgement)
    )
    html = render_mod.render_html(
        judgement,
        rules,
        evidence_index,
        judgement_path=_display_path(path),
        case_dir=_display_path(case_dir),
    )
    html_problems = render_mod.render_html_check(judgement, rules, html)
    if html_problems:
        print("拒跑：report.html 渲染自检未通过（不落盘 report.html）")
        for problem in html_problems:
            print(f"  - {problem}")
        return 1

    report_path = out_dir / "report.md"
    report_path.write_bytes(markdown.encode("utf-8"))
    html_path = out_dir / "report.html"
    html_path.write_bytes(html.encode("utf-8"))

    print(f"已写出 {path}")
    print(f"已写出 {report_path}")
    print(f"已写出 {html_path}")
    print(f"claims {len(claims_list)} 条，findings {len(findings)} 条，"
          f"改进建议 {len(improvements)} 条，"
          f"总体 {overall['verdict']} / {overall['severity']}，"
          f"human_review_required={human_review}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="agent-work-judge 评估编排")
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="加载校验 + 建索引 + 候选召回")
    prepare.add_argument("--case", required=True)
    prepare.add_argument("--out", required=True)

    judge = sub.add_parser("judge", help="回溯 + 判定 + 聚合 + 落盘 + 渲染")
    judge.add_argument("--case", required=True)
    judge.add_argument("--out", required=True)
    judge.add_argument("--claims", required=True, help="Agent 确认的 claims.json")

    args = parser.parse_args()
    try:
        if args.command == "prepare":
            return cmd_prepare(args)
        return cmd_judge(args)
    except (PipelineReject, rules_mod.RuleReject) as exc:
        print(f"拒跑：{exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
