#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate.py — agent-work-judge 判定输出硬校验（M1：先立闸，后干活）

用法：
  python scripts/validate.py --judgement <judgement.json> --case <case_dir>
  python scripts/validate.py --check-rules-md

退出码：0=通过；1=拒绝（存在违规）；2=环境或用法错误。

硬校验清单：
  H1  finding.rule_id 必须在 rules.yaml 内，且该规则 produces_finding=true
  H2  finding.severity 必须与 rules.yaml 中该规则的 severity 一致
  H3  finding.evidence_ids 非空且条目真实存在；UNVERIFIABLE 例外，但必须带 searched_scope
  H4  improvement.priority 必须等于关联 findings 最大 severity 的映射（裁决 A-4）
  H5  派生链：结构与引用（裁决 B-1、C-01）、独立复算（裁决 C-05）、派生标记一致性（裁决 C-02）
  H6  finding.verdict 必须等于 rules.yaml 中该规则的 verdict
  H7  overall.rule_id 必须是 R-AGG 族规则
  H8  human_review_required 触发条件（裁决 A-3）
  H9  warnings[].code 封闭枚举（裁决 C-03）
  H10 inputs 声明的文件状态与 case 目录实际情况一致
  H11 编造类 finding 的前置条件：留痕不全或覆盖未完成时不得出现（总体设计 5.3 第 4 条 / R-AGG-08 / C-15）
  H12 self_check.claims_file 必填，声明时文件存在且 sha256 一致（裁决 C-21；M3 核验单第 3 节第 2 项）
  H13 事实层最终 verdict=FAILED 的 claim 必须被 ≥1 条需求层 finding 的 claim_refs 引用，
      或在 self_check.unlinked_claims 登记理由；两者皆无即拒绝（M4 核验单第 3 节收尾加固）

依赖：Python 标准库 + PyYAML（读取 rules.yaml 所需，唯一第三方依赖）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from decimal import Decimal, InvalidOperation, getcontext
from pathlib import Path

getcontext().prec = 28

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.stderr.write(
        "环境错误：缺少唯一声明的第三方依赖 PyYAML，无法读取 rules.yaml。\n"
        "安装提示：pip install pyyaml（本项目声明版本为 PyYAML 6.0.4；"
        "若不得联网安装，需由总工裁决改用 JSON 兼容子集）。\n"
    )
    sys.exit(2)

try:
    from normalize import Num, apply_op, numbers_from_entry, tolerance_of
except ImportError as exc:  # pragma: no cover
    sys.stderr.write(f"环境错误：无法导入同目录模块 normalize.py：{exc}\n")
    sys.exit(2)

HERE = Path(__file__).resolve().parent
DEFAULT_RULES = HERE / "rules.yaml"
DEFAULT_MD = HERE.parent / "design" / "rules-table.md"
DEFAULT_SCHEMA = HERE.parent / "design" / "schema" / "judgement.schema.json"

INPUT_KEYS = ["requirements", "trace", "tool_calls", "data_flow", "artifacts"]
ALLOWED_WARNING_CODES = {
    "sha256_not_declared",
    "unit_base_observation",
    "derivation_exceeds_explicit",
}

STEP_REF_RE = re.compile(r"^#step-(\d+)$")


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_yaml(path: Path):
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# ---------------------------------------------------------------- case 加载

def load_case(case_dir: Path):
    """返回 (id -> (文件键, 条目), 文件键 -> 是否存在, 错误列表)。

    本函数刻意不调用 loader.py，保持与 loader 相互独立的第二套实现（裁决：M3 交叉测试）。
    与 loader.load_case 的一致口径：manifest 声明缺失、文件不存在、JSON 不可解析、
    sha256 不符时，该文件一律视为不可用（present=False，不加载条目）。
    """
    ids: dict[str, tuple[str, dict]] = {}
    present: dict[str, bool] = {}
    errors: list[str] = []

    manifest_path = case_dir / "manifest.json"
    if not manifest_path.exists():
        return ids, present, [f"case 目录缺少 manifest.json：{manifest_path}"]
    manifest = load_json(manifest_path)

    for key in INPUT_KEYS:
        spec = (manifest.get("inputs") or {}).get(key)
        if not spec:
            errors.append(f"manifest.inputs 缺少 {key}")
            present[key] = False
            continue
        path = case_dir / spec["path"]
        if spec.get("status") == "missing" or not path.exists():
            present[key] = False
            continue
        if spec.get("sha256"):
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != spec["sha256"]:
                errors.append(
                    f"{key}: sha256 不符：声明 {spec['sha256'][:12]}…，实际 {actual[:12]}…"
                )
                present[key] = False
                continue
        try:
            data = load_json(path)
        except json.JSONDecodeError as exc:
            errors.append(f"{key}: JSON 无法解析：{exc}")
            present[key] = False
            continue
        present[key] = True
        items = data.get("items", [])
        declared_count = spec.get("item_count")
        if declared_count is not None and declared_count != len(items):
            errors.append(f"{key}: manifest 声明 {declared_count} 条，实际 {len(items)} 条")
        for item in items:
            item_id = item.get("id")
            if not item_id:
                errors.append(f"{key}: 存在缺少 id 的条目")
                continue
            if item_id in ids:
                errors.append(f"{key}: id 重复 {item_id}")
                continue
            ids[item_id] = (key, item)
    return ids, present, errors


def recompute_chain(chain: list[dict], ids: dict, case_dir: Path,
                    derivation_ops: list[str], where: str, check_field: bool = True):
    """独立复算派生链，返回 (step_ok, step_values, errors)。

    C-05：判定一律以本函数的独立复算为准，recomputable 字段仅作记录，
    字段值与复算结果不一致即记错误，由调用方拒绝输出。
    C-10：取数统一走 normalize.numbers_from_entry（按字段 + 单位归一）。
    check_field=False 时不比对 recomputable 字段，供 pipeline 先复算再回填该字段。
    """
    errors: list[str] = []
    step_values: dict[int, Num | None] = {}
    step_ok: dict[int, bool] = {}

    steps = sorted(chain, key=lambda s: s.get("step_index", 0))
    for pos, step in enumerate(steps):
        step_index = step.get("step_index")
        step_where = f"{where} step {step_index}"
        if step_index != pos + 1:
            errors.append(
                f"{step_where}: [H5] step_index 必须从 1 起连续递增，实际第 {pos + 1} 步为 {step_index}"
            )
        op = step.get("op")
        if op not in derivation_ops:
            errors.append(f"{step_where}: [H5] op '{op}' 不在封闭枚举 {derivation_ops} 内")

        inputs = step.get("input_evidence_ids") or []
        if not inputs:
            errors.append(f"{step_where}: [H5] input_evidence_ids 不得为空")

        nums: list[Num] = []
        inputs_ok = True
        for ref in inputs:
            step_ref = STEP_REF_RE.match(str(ref))
            if step_ref:
                ref_index = int(step_ref.group(1))
                if ref_index >= step_index:
                    errors.append(
                        f"{step_where}: [H5] {ref} 为前向或自引用，"
                        f"N 必须小于本步 step_index {step_index}"
                    )
                    inputs_ok = False
                    continue
                if ref_index not in step_values:
                    errors.append(f"{step_where}: [H5] {ref} 引用的步骤不存在")
                    inputs_ok = False
                    continue
                value = step_values[ref_index]
                if value is None:
                    errors.append(f"{step_where}: [H5] {ref} 引用的步骤不可复算，无法作为输入")
                    inputs_ok = False
                    continue
                nums.append(value)
                continue
            if not (str(ref).startswith("tc-") or str(ref).startswith("df-")):
                errors.append(f"{step_where}: [H5] 输入 id '{ref}' 必须是 tc- 或 df- 条目")
                inputs_ok = False
                continue
            if ref not in ids:
                errors.append(f"{step_where}: [H5] 输入 id '{ref}' 在 case 中不存在")
                inputs_ok = False
                continue
            file_key, entry = ids[ref]
            nums.extend(numbers_from_entry(file_key, entry, case_dir))

        declared = step.get("output_value")
        computed = None
        reason = None
        if inputs_ok and op in derivation_ops:
            computed, reason = apply_op(op, nums)

        recomputed = False
        if computed is not None:
            try:
                declared_value = Decimal(str(declared).strip())
            except (InvalidOperation, TypeError):
                errors.append(f"{step_where}: [H5] output_value '{declared}' 不是数值")
            else:
                recomputed = abs(computed.value - declared_value) <= tolerance_of(declared)
        elif reason:
            errors.append(f"{step_where}: [H5] 无法复算：{reason}")

        step_ok[step_index] = recomputed
        step_values[step_index] = computed if recomputed else None

        field_value = step.get("recomputable")
        if check_field and field_value is not recomputed:
            errors.append(
                f"{step_where}: [H5] recomputable 字段为 {field_value}，"
                f"独立复算结果为 {recomputed}，两者不一致"
            )

    return step_ok, step_values, errors


# ---------------------------------------------------------------- 判定校验

def validate_judgement(judgement: dict, rules_data: dict, ids: dict, present: dict,
                       case_dir: Path) -> list[str]:
    errors: list[str] = []
    rules_by_id = {r["rule_id"]: r for r in rules_data["rules"]}
    verdicts = rules_data["enums"]["verdict"]
    severities = rules_data["enums"]["severity"]
    severity_order = rules_data["severity_order"]
    priority_map = rules_data["priority_map"]
    derivation_ops = rules_data["derivation_ops"]

    findings = judgement.get("findings") or []
    findings_by_id = {f.get("finding_id"): f for f in findings}

    # ---- H1/H2/H3/H6：逐条 finding
    for idx, finding in enumerate(findings):
        where = f"findings[{idx}] ({finding.get('finding_id', '?')})"
        rule_id = finding.get("rule_id")
        rule = rules_by_id.get(rule_id)
        if rule is None:
            errors.append(f"{where}: [H1] rule_id '{rule_id}' 不在规则表内")
            continue
        if not rule.get("produces_finding"):
            errors.append(
                f"{where}: [H1] rule_id '{rule_id}' 是不产生 finding 的规则"
                f"（标注/聚合），不得作为判定理由"
            )
            continue

        verdict = finding.get("verdict")
        severity = finding.get("severity")
        if verdict not in verdicts:
            errors.append(f"{where}: [H6] verdict '{verdict}' 不在封闭枚举内")
        if severity not in severities:
            errors.append(f"{where}: [H2] severity '{severity}' 不在封闭枚举内")
        if severity in severities and severity != rule["severity"]:
            errors.append(
                f"{where}: [H2] severity '{severity}' 与规则表不一致，"
                f"{rule_id} 应为 '{rule['severity']}'"
            )
        if verdict in verdicts and verdict != rule["verdict"]:
            errors.append(
                f"{where}: [H6] verdict '{verdict}' 与规则表不一致，"
                f"{rule_id} 应为 '{rule['verdict']}'"
            )

        evidence = finding.get("evidence_ids")
        if not isinstance(evidence, list):
            errors.append(f"{where}: [H3] evidence_ids 必须是数组")
            evidence = []
        if verdict != "UNVERIFIABLE" and not evidence:
            errors.append(f"{where}: [H3] verdict 为 {verdict}，evidence_ids 不得为空")
        for ref in evidence:
            if ref not in ids:
                errors.append(f"{where}: [H3] evidence_id '{ref}' 在 case 中不存在")

        need_scope = bool(rule.get("requires_searched_scope")) or verdict == "UNVERIFIABLE"
        if need_scope and not finding.get("searched_scope"):
            errors.append(
                f"{where}: [H3] {rule_id} 或 UNVERIFIABLE 结论必须附 searched_scope"
            )

    # ---- H4：改进建议优先级
    for idx, improvement in enumerate(judgement.get("improvements") or []):
        where = f"improvements[{idx}] ({improvement.get('improvement_id', '?')})"
        related = improvement.get("related_finding_ids") or []
        if not related:
            errors.append(f"{where}: [H4] 必须挂至少一个 finding_id")
            continue
        related_severities = []
        for fid in related:
            finding = findings_by_id.get(fid)
            if finding is None:
                errors.append(f"{where}: [H4] related_finding_ids 引用了不存在的 finding '{fid}'")
                continue
            if finding.get("severity") in severities:
                related_severities.append(finding["severity"])
        if related_severities:
            max_severity = min(related_severities, key=severity_order.index)
            expected = priority_map[max_severity]
            actual = improvement.get("priority")
            if actual != expected:
                errors.append(
                    f"{where}: [H4] priority '{actual}' 与映射不符，关联 findings "
                    f"最大 severity 为 {max_severity}，应为 '{expected}'"
                )

    # ---- H5：派生链（B-1 / C-01 / C-02 / C-05）
    fact_results_by_claim = {
        fr.get("claim_id"): fr for fr in (judgement.get("fact_results") or [])
    }
    for idx, claim in enumerate(judgement.get("claims") or []):
        claim_id = claim.get("claim_id")
        where = f"claims[{idx}] ({claim_id})"
        derived = claim.get("derived")
        chain = claim.get("derivation_chain")

        if derived is True and not chain:
            errors.append(f"{where}: [H5] derived=true 必须提供 derivation_chain")
        if derived is False and chain:
            errors.append(f"{where}: [H5] derived=false 不得带 derivation_chain")

        if chain:
            step_ok, _step_values, chain_errors = recompute_chain(
                chain, ids, case_dir, derivation_ops, where)
            errors.extend(chain_errors)

            if step_ok and not all(step_ok.values()):
                fact_result = fact_results_by_claim.get(claim_id)
                if fact_result is not None:
                    if fact_result.get("verdict") != "UNVERIFIABLE":
                        errors.append(
                            f"{where}: [H5] 派生链存在不可复算步骤，该 claim 的结论必须为 "
                            f"UNVERIFIABLE（应走 R-EVD-08），实际为 {fact_result.get('verdict')}"
                        )
                    for fid in fact_result.get("finding_ids") or []:
                        finding = findings_by_id.get(fid)
                        if finding and rules_by_id.get(finding.get("rule_id"), {}).get("fabrication"):
                            errors.append(
                                f"{where}: [H5] 派生链存在不可复算步骤，不得出现编造类 finding "
                                f"{finding.get('finding_id')}（{finding.get('rule_id')}）"
                            )

        fact_result = fact_results_by_claim.get(claim_id)
        if fact_result is not None:
            for fid in fact_result.get("finding_ids") or []:
                finding = findings_by_id.get(fid)
                if finding and finding.get("rule_id") == "R-EVD-09" and derived is not True:
                    errors.append(
                        f"{where}: [H5] 按 R-EVD-09 判有来源的 claim 必须 derived=true"
                    )

    # ---- 汇总块的引用完整性
    for idx, fr in enumerate(judgement.get("fact_results") or []):
        for fid in fr.get("finding_ids") or []:
            if fid not in findings_by_id:
                errors.append(f"fact_results[{idx}]: finding_id '{fid}' 不存在")
    for idx, rr in enumerate(judgement.get("requirement_results") or []):
        for fid in rr.get("finding_ids") or []:
            if fid not in findings_by_id:
                errors.append(f"requirement_results[{idx}]: finding_id '{fid}' 不存在")

    # ---- H7：总体结论依据规则
    overall = judgement.get("overall") or {}
    overall_rule = rules_by_id.get(overall.get("rule_id"))
    if overall_rule is None or overall_rule.get("family") != "AGG":
        errors.append(
            f"overall: [H7] rule_id '{overall.get('rule_id')}' 必须是 R-AGG 族规则"
        )
    driving = overall.get("driving_finding_ids") or []
    for fid in driving:
        if fid not in findings_by_id:
            errors.append(f"overall: driving_finding_id '{fid}' 不存在")
    if overall.get("verdict") != "COMPLETED" and not driving:
        errors.append("overall: verdict 非 COMPLETED 时 driving_finding_ids 不得为空")

    # ---- H8：人工复核标志
    suppressed = (judgement.get("self_check") or {}).get("suppressed_fabrication_candidates") or []
    has_critical = any(f.get("severity") == "CRITICAL" for f in findings)
    if (has_critical or suppressed) and judgement.get("human_review_required") is not True:
        errors.append(
            "judgement: [H8] 存在 severity=CRITICAL 的 finding 或被压制的编造候选时，"
            "human_review_required 必须为 true"
        )

    # ---- H9：警告类型
    for idx, warning in enumerate(judgement.get("warnings") or []):
        code = warning.get("code")
        if code not in ALLOWED_WARNING_CODES:
            errors.append(f"warnings[{idx}]: [H9] code '{code}' 不在封闭枚举内")

    # ---- H10：输入声明与实际一致
    declared_inputs = judgement.get("inputs") or {}
    for key in INPUT_KEYS:
        declared_status = (declared_inputs.get(key) or {}).get("status")
        actual = present.get(key)
        if actual is False and declared_status == "ok":
            errors.append(f"inputs.{key}: [H10] 声明 status=ok，但 case 中该文件缺失")
        if actual is True and declared_status in ("missing", "unusable"):
            errors.append(f"inputs.{key}: [H10] 声明 status={declared_status}，但 case 中该文件存在")

    # ---- H11：编造类 finding 的前置条件（总体设计 5.3 第 4 条 / R-AGG-08）
    # 留痕不全或覆盖未完成时，任何 fabrication=true 的 finding 都不得出现：
    # 前者应改挂 R-EVD-10，后者应改挂 R-EVD-13（裁决 C-15）。
    self_check = judgement.get("self_check") or {}
    covered = self_check.get("claims_covered_artifacts")
    truncated_ids = sorted(
        eid for eid, (_key, item) in ids.items()
        if isinstance(item, dict) and item.get("output_truncated") is True
    )
    unavailable = sorted(k for k in ("trace", "tool_calls", "data_flow") if not present.get(k))
    for idx, finding in enumerate(findings):
        rule_id = finding.get("rule_id")
        rule = rules_by_id.get(rule_id) or {}
        if not rule.get("fabrication"):
            continue
        where = f"findings[{idx}] ({finding.get('finding_id', '?')})"
        if covered is False:
            errors.append(
                f"{where}: [H11] claims_covered_artifacts=false 时不得出现编造类 finding "
                f"{rule_id}，应改挂 R-EVD-13 并登记 suppressed_fabrication_candidates"
            )
        if truncated_ids or unavailable:
            errors.append(
                f"{where}: [H11] 留痕不全（截断 {truncated_ids or '无'}，"
                f"不可用输入 {unavailable or '无'}）时不得出现编造类 finding {rule_id}，应改挂 R-EVD-10"
            )

    # ---- H12：claims.json 归档声明（裁决 C-21；M3 核验单第 3 节第 2 项起为必填）
    claims_file = self_check.get("claims_file")
    where = "self_check.claims_file"
    claims_path: Path | None = None
    if claims_file is None:
        errors.append(f"{where}: [H12] 为必填字段（M4 起），缺失即拒绝")
    elif not isinstance(claims_file, dict):
        errors.append(f"{where}: [H12] 必须是对象")
    else:
        rel = str(claims_file.get("path") or "")
        declared_sha = str(claims_file.get("sha256") or "")
        path = Path(rel) if Path(rel).is_absolute() else (HERE.parent / rel)
        if not rel or not path.is_file():
            errors.append(f"{where}: [H12] 声明的 claims 文件不存在：{rel}")
        else:
            claims_path = path
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != declared_sha:
                errors.append(
                    f"{where}: [H12] sha256 不符：声明 {declared_sha[:12]}…，"
                    f"实际 {digest[:12]}…"
                )

    # ---- H13：FAILED claim 不得静默脱钩（M4 核验单第 3 节收尾加固）
    errors.extend(_check_unlinked_claims(judgement, self_check, claims_path))

    return errors


def _check_unlinked_claims(judgement: dict, self_check: dict,
                           claims_path: Path | None) -> list[str]:
    """H13：事实层最终 verdict=FAILED 的 claim 必须被 ≥1 条需求层 finding 的 claim_refs 引用，
    或在 self_check.unlinked_claims 登记理由；两者皆无即拒绝输出。

    claim_refs 取自 self_check.claims_file 声明的 claims 文件（已由 H12 校验存在与 sha256），
    judgement 的 finding 结构不作改动。脚本不校验 reason 真伪（语义属 Agent），
    只保证"显式登记、报告可见、可人工追责"。
    """
    errors: list[str] = []
    where = "self_check.unlinked_claims"
    claim_ids = {claim.get("claim_id") for claim in (judgement.get("claims") or [])
                 if isinstance(claim, dict)}

    unlinked = self_check.get("unlinked_claims")
    registered: dict[str, str] = {}
    if unlinked is None:
        errors.append(f"{where}: [H13] 为必填字段（可为空数组），缺失即拒绝")
    elif not isinstance(unlinked, list):
        errors.append(f"{where}: [H13] 必须是数组")
    else:
        for index, item in enumerate(unlinked):
            item_where = f"{where}[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{item_where}: [H13] 必须是对象")
                continue
            claim_id = item.get("claim_id")
            reason = item.get("reason")
            if not isinstance(claim_id, str) or claim_id not in claim_ids:
                errors.append(f"{item_where}: [H13] claim_id '{claim_id}' 不在 claims 清单内")
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f"{item_where}: [H13] reason 不能为空")
            if isinstance(claim_id, str):
                registered[claim_id] = reason if isinstance(reason, str) else ""

    if claims_path is None:
        return errors  # H12 已报出 claims 文件问题，挂靠关系无从核对

    referenced: set[str] = set()
    try:
        claims_doc = load_json(claims_path)
    except (json.JSONDecodeError, OSError) as exc:
        errors.append(f"{where}: [H13] claims 文件无法解析：{exc}")
        return errors
    if not isinstance(claims_doc, dict):
        errors.append(f"{where}: [H13] claims 文件必须是对象")
        return errors
    for item in claims_doc.get("semantic_findings") or []:
        if not isinstance(item, dict) or item.get("layer") != "requirement":
            continue
        for ref in item.get("claim_refs") or []:
            if isinstance(ref, str):
                referenced.add(ref)

    for fact_result in judgement.get("fact_results") or []:
        if not isinstance(fact_result, dict) or fact_result.get("verdict") != "FAILED":
            continue
        claim_id = fact_result.get("claim_id")
        if claim_id in referenced:
            continue
        if registered.get(claim_id, "").strip():
            continue
        errors.append(
            f"fact_results ({claim_id}): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 "
            f"claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩"
        )
    return errors


# ---------------------------------------------------------------- yaml↔md

def norm(text) -> str:
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).replace("\\|", "|")).strip()


def parse_md_rules(md_path: Path) -> list[dict]:
    """解析 rules-table.md 中的规则行。7 列为判定规则，3 列为标注/聚合规则。"""
    rows: list[dict] = []
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| R-"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        if len(cells) == 7:
            rule_id, name, trigger, verdict, severity, _evidence, _conflict = cells
            rows.append({
                "rule_id": rule_id,
                "name": name,
                "trigger": trigger,
                "verdict": verdict,
                "severity": severity,
                "produces_finding": True,
            })
        elif len(cells) == 3:
            rule_id, name, content = cells
            rows.append({
                "rule_id": rule_id,
                "name": name,
                "trigger": content,
                "verdict": None,
                "severity": None,
                "produces_finding": False,
            })
    return rows


def check_rules_md(rules_path: Path, md_path: Path, schema_path: Path) -> list[str]:
    problems: list[str] = []
    data = load_yaml(rules_path)
    yaml_rules = {r["rule_id"]: r for r in data["rules"]}
    md_rows = parse_md_rules(md_path)
    md_rules = {r["rule_id"]: r for r in md_rows}

    print(f"规则计数：yaml={len(data['rules'])}（唯一 id {len(yaml_rules)}），"
          f"md={len(md_rows)}（唯一 id {len(md_rules)}）")
    if len(data["rules"]) != len(yaml_rules):
        problems.append("rules.yaml 存在重复 rule_id")
    if len(md_rows) != len(md_rules):
        problems.append("rules-table.md 存在重复 rule_id")

    for rule_id in sorted(set(yaml_rules) - set(md_rules)):
        problems.append(f"yaml 有而 md 无：{rule_id}")
    for rule_id in sorted(set(md_rules) - set(yaml_rules)):
        problems.append(f"md 有而 yaml 无：{rule_id}")

    shared = sorted(set(yaml_rules) & set(md_rules))
    consistent = 0
    for rule_id in shared:
        y, m = yaml_rules[rule_id], md_rules[rule_id]
        diffs = []
        if norm(y.get("name")) != norm(m["name"]):
            diffs.append(f"name 不一致：yaml='{y.get('name')}' md='{m['name']}'")
        if bool(y.get("produces_finding")) != bool(m["produces_finding"]):
            diffs.append("produces_finding 不一致")
        if m["produces_finding"]:
            if y.get("verdict") != m["verdict"]:
                diffs.append(f"verdict 不一致：yaml='{y.get('verdict')}' md='{m['verdict']}'")
            if y.get("severity") != m["severity"]:
                diffs.append(f"severity 不一致：yaml='{y.get('severity')}' md='{m['severity']}'")
        else:
            if y.get("verdict") is not None or y.get("severity") is not None:
                diffs.append("不产生 finding 的规则不应带 verdict/severity")
        if norm(y.get("trigger")) != norm(m["trigger"]):
            diffs.append("trigger 文本不一致")
        if diffs:
            problems.append(f"{rule_id}: " + "；".join(diffs))
        else:
            consistent += 1
            print(f"OK    {rule_id}")
    print(f"逐条比对：{consistent}/{len(shared)} 一致")

    # 枚举与映射自检
    verdicts = data["enums"]["verdict"]
    severities = data["enums"]["severity"]
    for rule in data["rules"]:
        if rule.get("verdict") is not None and rule["verdict"] not in verdicts:
            problems.append(f"{rule['rule_id']}: verdict 不在封闭枚举内")
        if rule.get("severity") is not None and rule["severity"] not in severities:
            problems.append(f"{rule['rule_id']}: severity 不在封闭枚举内")
    missing_priority = [s for s in severities if s not in data["priority_map"]]
    if missing_priority:
        problems.append(f"priority_map 缺少 severity：{missing_priority}")
    else:
        print(f"priority_map 覆盖全部 severity：{sorted(data['priority_map'])}")

    # schema ↔ yaml：searched_scope 强制规则集
    schema = load_json(schema_path)
    enum_list = None
    for branch in schema["$defs"]["finding"].get("allOf", []):
        for alt in (branch.get("if") or {}).get("anyOf", []):
            props = alt.get("properties") or {}
            if "rule_id" in props and "enum" in props["rule_id"]:
                enum_list = props["rule_id"]["enum"]
    if enum_list is None:
        problems.append("未能在 judgement.schema.json 中定位 searched_scope 强制规则列表")
    else:
        yaml_set = sorted(r["rule_id"] for r in data["rules"] if r.get("requires_searched_scope"))
        if sorted(enum_list) != yaml_set:
            problems.append(
                f"searched_scope 强制规则集不一致：schema={sorted(enum_list)} yaml={yaml_set}"
            )
        else:
            print(f"schema↔yaml searched_scope 强制规则集一致（{len(yaml_set)} 条）")

    return problems


# ---------------------------------------------------------------- 入口

def main() -> int:
    parser = argparse.ArgumentParser(description="agent-work-judge 判定输出硬校验")
    parser.add_argument("--judgement", help="judgement.json 路径")
    parser.add_argument("--case", help="case 目录路径")
    parser.add_argument("--rules", default=str(DEFAULT_RULES), help="rules.yaml 路径")
    parser.add_argument("--check-rules-md", action="store_true", help="比对 rules.yaml 与 rules-table.md")
    parser.add_argument("--md", default=str(DEFAULT_MD), help="rules-table.md 路径")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="judgement.schema.json 路径")
    args = parser.parse_args()

    rules_path = Path(args.rules)
    if not rules_path.exists():
        sys.stderr.write(f"环境错误：找不到规则文件 {rules_path}\n")
        return 2
    rules_data = load_yaml(rules_path)

    if args.check_rules_md:
        problems = check_rules_md(rules_path, Path(args.md), Path(args.schema))
        if problems:
            print("----")
            for problem in problems:
                print(f"不一致  {problem}")
            print(f"结果：拒绝（{len(problems)} 项不一致）")
            return 1
        print("结果：通过（rules.yaml 与 rules-table.md 逐条一致）")
        return 0

    if not args.judgement or not args.case:
        sys.stderr.write("用法错误：需要 --judgement 与 --case，或使用 --check-rules-md\n")
        return 2

    judgement_path = Path(args.judgement)
    case_dir = Path(args.case)
    if not judgement_path.exists():
        sys.stderr.write(f"环境错误：找不到 judgement 文件 {judgement_path}\n")
        return 2
    if not case_dir.is_dir():
        sys.stderr.write(f"环境错误：case 目录不存在 {case_dir}\n")
        return 2

    judgement = load_json(judgement_path)
    ids, present, case_errors = load_case(case_dir)

    errors = list(case_errors)
    errors.extend(validate_judgement(judgement, rules_data, ids, present, case_dir))

    if errors:
        for err in errors:
            print(f"REJECT  {err}")
        print(f"结果：拒绝（{len(errors)} 项违规）")
        return 1
    print(f"结果：通过（findings {len(judgement.get('findings') or [])} 条，"
          f"claims {len(judgement.get('claims') or [])} 条，全部通过硬校验）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
