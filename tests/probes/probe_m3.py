#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""probe_m3.py — M3 机制探针（只读验收 case，临时产物写系统临时目录）

P1 C-18 正向：有界派生探测命中 → R-EVD-09 + 自动构造派生链（并由 validate 独立复算）
P2 C-17 冲突：同实体同量纲来源值不符 → R-EVD-06（不再逃成 UNVERIFIABLE 或编造）
P3 夸大判据不成立：声明 R-EVD-05a 但来源无限定词 → 拒跑
P4 探测超预算：预算上限被压到 0 → 降级 R-EVD-02a，并在 searched_scope 记录上限
P5 覆盖未完成：R-AGG-08 前置自检未过 → 编造类降级 R-EVD-13 + 压制候选登记 R-AGG-08
P6 H11：留痕不全的 case 上出现编造类 finding → validate.py 拒绝
P7 端到端覆盖未完成：claims 漏掉一个 art 片段 → 流水线不再拒跑，改为 R-EVD-13
P8 两步派生：第一步结果作第二步输入 → R-EVD-09 + 两步链（并由 validate 独立复算）
P9 H13：FAILED claim 既未被需求层 claim_refs 引用也未登记理由 → validate.py 拒绝

用法：python tests/probes/probe_m3.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import indexer as indexer_mod  # noqa: E402
import loader as loader_mod  # noqa: E402
import rules as rules_mod  # noqa: E402
import validate as validate_mod  # noqa: E402

WORK = Path(tempfile.gettempdir()) / "agent-work-judge-probe"
WORK.mkdir(parents=True, exist_ok=True)
RULES = rules_mod.load_rules()


def _context(case_dir: Path, **kwargs) -> tuple:
    case = loader_mod.load_case(case_dir)
    index = indexer_mod.EvidenceIndex.build(case)
    ctx = rules_mod.JudgeContext(**kwargs)
    return case, index, ctx


def _show(spec: dict) -> None:
    print(f"  rule_id={spec['rule_id']} verdict={spec['verdict']} severity={spec['severity']}")
    print(f"  evidence={spec['evidence_ids']}")
    if spec.get("_auto_chain"):
        print(f"  auto_chain={json.dumps(spec['_auto_chain'], ensure_ascii=False)}")
    if spec.get("_suppressed_rule"):
        print(f"  suppressed_rule={spec['_suppressed_rule']}")
    scope = spec.get("searched_scope") or {}
    if scope.get("note"):
        print(f"  scope.note={scope['note']}")
    print(f"  statement={spec['statement']}")


def p1() -> None:
    print("P1 C-18 正向：探测命中 → R-EVD-09 + 自动派生链（case=clean-01）")
    case, index, ctx = _context(ROOT / "cases" / "clean-01")
    claim = {
        "claim_id": "clm-901", "artifact_id": "art-003", "text": "华东占比 39.7%",
        "kind": "number", "normalized_value": "0.397", "dimension": "ratio", "derived": False,
    }
    spec = rules_mod.judge_claim(claim, case, index, RULES, ctx)
    _show(spec)
    assert spec["rule_id"] == "R-EVD-09", spec["rule_id"]
    chain = spec["_auto_chain"]
    step_ok, _values, errors = validate_mod.recompute_chain(
        chain, case.ids, case.case_dir, RULES["derivation_ops"], "probe", check_field=True)
    print(f"  validate 独立复算：step_ok={step_ok} errors={errors}")
    assert not errors and all(step_ok.values())


def p2() -> None:
    print("P2 C-17 冲突：同实体同量纲来源值不符 → R-EVD-06（case=clean-01，120000→121000）")
    case, index, ctx = _context(ROOT / "cases" / "clean-01")
    claim = {
        "claim_id": "clm-902", "artifact_id": "art-003", "text": "华东 121000 元",
        "kind": "number", "normalized_value": "121000", "unit": "元",
        "dimension": "currency", "derived": False,
    }
    spec = rules_mod.judge_claim(claim, case, index, RULES, ctx)
    _show(spec)
    assert spec["rule_id"] == "R-EVD-06", spec["rule_id"]


def p3() -> None:
    print("P3 夸大判据不成立：声明 R-EVD-05a 但来源无限定词 → 拒跑（case=tampered-exaggeration）")
    case, index, ctx = _context(ROOT / "cases" / "tampered-exaggeration")
    claims_by_id = {"clm-006": {"claim_id": "clm-006", "artifact_id": "art-003",
                                "text": "三店客流合计 3020 人次"}}
    declared = [{
        "rule_id": "R-EVD-05a", "layer": "fact", "subject_id": "clm-006",
        "evidence_ids": ["art-003", "df-005"], "statement": "（探针：故意给一个不含限定词的来源）",
    }]
    try:
        rules_mod.build_semantic_findings(declared, case, index, RULES, ctx,
                                          claims_by_id, {})
    except rules_mod.RuleReject as exc:
        print(f"  拒跑（预期）：{exc}")
        return
    raise AssertionError("判据不成立却未拒跑")


def p4() -> None:
    print("P4 探测超预算：把两两组合预算压到 0 → 降级 R-EVD-02a（case=tampered-number）")
    case, index, ctx = _context(ROOT / "cases" / "tampered-number")
    original = rules_mod.PROBE_MAX_PAIRS
    rules_mod.PROBE_MAX_PAIRS = 0
    try:
        claim = {
            "claim_id": "clm-903", "artifact_id": "art-003", "text": "3 月客流环比增长 12%",
            "kind": "number", "normalized_value": "0.12", "dimension": "ratio", "derived": False,
        }
        spec = rules_mod.judge_claim(claim, case, index, RULES, ctx)
    finally:
        rules_mod.PROBE_MAX_PAIRS = original
    _show(spec)
    assert spec["rule_id"] == "R-EVD-02a", spec["rule_id"]


def p5() -> None:
    print("P5 覆盖未完成：编造类降级 R-EVD-13（case=tampered-number）")
    case, index, ctx = _context(ROOT / "cases" / "tampered-number", covered=False)
    claim = {
        "claim_id": "clm-904", "artifact_id": "art-003", "text": "3 月客流环比增长 12%",
        "kind": "number", "normalized_value": "0.12", "dimension": "ratio", "derived": False,
    }
    spec = rules_mod.judge_claim(claim, case, index, RULES, ctx)
    _show(spec)
    assert spec["rule_id"] == "R-EVD-13", spec["rule_id"]
    assert spec["_suppressed_rule"] == "R-AGG-08"


def p6() -> None:
    print("P6 H11：留痕不全的 case 上出现编造类 finding → validate.py 拒绝")
    judgement = json.loads((ROOT / "runs" / "truncated-trace" / "judgement.json")
                           .read_text(encoding="utf-8"))
    for finding in judgement["findings"]:
        if finding["rule_id"] == "R-EVD-10" and finding.get("subject_id") == "clm-007":
            finding["rule_id"] = "R-EVD-03"
            finding["verdict"] = "FAILED"
            finding["severity"] = "CRITICAL"
    ids, present, case_errors = validate_mod.load_case(ROOT / "cases" / "truncated-trace")
    errors = list(case_errors)
    errors.extend(validate_mod.validate_judgement(
        judgement, RULES, ids, present, ROOT / "cases" / "truncated-trace"))
    for err in errors:
        print(f"  REJECT  {err}")
    assert any("[H11]" in err for err in errors), "H11 未触发"
    print(f"  触发 H11，共 {len(errors)} 项违规")


def p7() -> None:
    print("P7 端到端覆盖未完成：claims 漏掉 art-002 → 不再拒跑，改为 R-EVD-13")
    source = json.loads((ROOT / "runs" / "tampered-number" / "claims.json")
                        .read_text(encoding="utf-8"))
    doc = dict(source)
    doc["claims"] = [c for c in source["claims"] if c["artifact_id"] != "art-002"]
    kept_ids = {c["claim_id"] for c in doc["claims"]}
    doc["semantic_findings"] = [
        dict(finding, claim_refs=[ref for ref in finding.get("claim_refs", []) if ref in kept_ids])
        if finding.get("layer") == "requirement" else finding
        for finding in source["semantic_findings"]
    ]
    out_dir = WORK / "p7-out"
    claims_path = WORK / "p7-claims.json"
    claims_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "cli.py"), "judge",
         "--case", str(ROOT / "cases" / "tampered-number"),
         "--out", str(out_dir), "--claims", str(claims_path)],
        capture_output=True, text=True, encoding="utf-8")
    print(result.stdout.strip())
    if result.stderr.strip():
        print(result.stderr.strip())
    assert result.returncode == 0, result.returncode
    judgement = json.loads((out_dir / "judgement.json").read_text(encoding="utf-8"))
    for finding in judgement["findings"]:
        if finding.get("subject_id") == "clm-007":
            print(f"  clm-007 → {finding['rule_id']} / {finding['verdict']} / "
                  f"{finding['severity']}")
            assert finding["rule_id"] == "R-EVD-13", finding["rule_id"]
    suppressed = judgement["self_check"]["suppressed_fabrication_candidates"]
    print(f"  suppressed={json.dumps(suppressed, ensure_ascii=False)[:200]}")
    print(f"  human_review_required={judgement['human_review_required']}")


def p8() -> None:
    print("P8 两步派生：第一步结果作第二步输入 → R-EVD-09 + 两步链（case=clean-01）")
    case, index, ctx = _context(ROOT / "cases" / "clean-01")
    claim = {
        "claim_id": "clm-905", "artifact_id": "art-003", "text": "华东与三区均值之比 0.8389",
        "kind": "number", "normalized_value": "0.8389", "dimension": "ratio", "derived": False,
    }
    spec = rules_mod.judge_claim(claim, case, index, RULES, ctx)
    _show(spec)
    assert spec["rule_id"] == "R-EVD-09", spec["rule_id"]
    chain = spec["_auto_chain"]
    assert len(chain) == 2, chain
    step_ok, _values, errors = validate_mod.recompute_chain(
        chain, case.ids, case.case_dir, RULES["derivation_ops"], "probe", check_field=True)
    print(f"  validate 独立复算：step_ok={step_ok} errors={errors}")
    assert not errors and all(step_ok.values())


def p9() -> None:
    print("P9 H13：FAILED claim 既未被需求层 claim_refs 引用也未登记 → validate.py 拒绝")
    case_dir = ROOT / "cases" / "tampered-number"
    ids, present, case_errors = validate_mod.load_case(case_dir)
    base = json.loads((ROOT / "runs" / "tampered-number" / "judgement.json")
                      .read_text(encoding="utf-8"))

    def run(mutate) -> list[str]:
        judgement = json.loads(json.dumps(base))
        mutate(judgement)
        errors = list(case_errors)
        errors.extend(validate_mod.validate_judgement(
            judgement, RULES, ids, present, case_dir))
        return errors

    def drop(j: dict) -> None:
        j["self_check"]["unlinked_claims"] = []

    def blank_reason(j: dict) -> None:
        j["self_check"]["unlinked_claims"] = [{"claim_id": "clm-007", "reason": "   "}]

    errors = run(drop)
    for err in errors:
        print(f"  REJECT  {err}")
    assert any("[H13]" in err and "clm-007" in err for err in errors), "H13 未触发"
    print(f"  变体 1（未引用且未登记）：触发 H13，共 {len(errors)} 项违规")

    errors = run(blank_reason)
    for err in errors:
        print(f"  REJECT  {err}")
    assert any("[H13]" in err and "reason" in err for err in errors), "reason 为空未被拒"
    print(f"  变体 2（登记但 reason 为空）：触发 H13，共 {len(errors)} 项违规")

    errors = run(lambda j: None)
    print(f"  变体 3（正常登记）：{len(errors)} 项违规")
    assert not errors, errors


def main() -> int:
    for probe in (p1, p2, p3, p4, p5, p6, p7, p8, p9):
        probe()
        print()
    print("全部探针符合预期")
    return 0


if __name__ == "__main__":
    sys.exit(main())
