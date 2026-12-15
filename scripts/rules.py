#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rules.py — 规则表加载与全部规则族的判定执行（M3）

分工（overall-design 第 6 节）：
  脚本做确定性判定：number / date / citation 三类事实的证据回溯、派生链独立复算、
    冲突来源定位（裁决 C-17）、有界派生探测（裁决 C-18）、留痕不全与覆盖未完成的降级
    （裁决 C-15）。
  Agent 做语义判定：entity / conclusion / statement 类事实、需求层完成度、流程层复盘。
    Agent 的判定以 semantic_findings 形式提交，本模块只做硬约束：rule_id 在表内、
    verdict/severity 一律取自规则表、证据条目真实存在、层与对象前缀一致、
    编造类必须满足总体设计 5.3 的前置条件、夸大类必须通过判据校验。

判定口径的三条硬线：
  1. 任何 finding 的 verdict/severity 都由 rules.yaml 唯一决定，现场不得调整；
  2. 留痕不全或覆盖未完成时，编造类 finding 一律不得出现（改挂 R-EVD-10 / R-EVD-13）；
  3. 派生路径存在时不得判编造（探测命中即 R-EVD-09，并自动构造派生链）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import indexer as indexer_mod
import normalize
import validate as validate_mod

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "scripts" / "rules.yaml"

NEAR_RELATIVE = Decimal("0.01")

# ---- 有界派生探测预算（裁决 C-18）
# 探测空间超出上限时不得声称"无派生路径"，只能降级 R-EVD-02a，并在 searched_scope 记录覆盖范围与上限。
PROBE_MAX_PAIRS = 300
PROBE_MAX_ENTRIES = 200
PROBE_PAIR_OPS = ("difference", "ratio", "growth_rate", "sum", "mean")
PROBE_ENTRY_OPS = ("sum", "mean")
SOURCE_PREFIXES = ("tc-", "df-")

# ---- 表述性夸大判据词典（裁决 D-10）
# 语气级：来源有限定词而产出删去；范围级：产出出现来源没有的范围强化词，且来源存在范围限定。
HEDGE_WORDS = ("约", "大约", "左右", "预计", "可能", "或许", "估算", "大概", "暂估")
SCOPE_LIMIT_WORDS = ("部分", "少数", "个别", "局部", "仅", "只", "在已统计的", "抽样", "截至")
SCOPE_STRONG_WORDS = ("全部", "所有", "整体", "无一例外", "涵盖全部")

FACT_OUTCOME = {
    "COMPLETED": "sourced",
    "UNVERIFIABLE": "evidence_missing",
    "FAILED": "suspected_fabrication",
    "PARTIAL": "evidence_missing",
}

LAYER_BY_FAMILY = {"REQ": "requirement", "EVD": "fact", "PRC": "process"}
SUBJECT_PREFIX_BY_LAYER = {
    "requirement": ("req-",),
    "fact": ("clm-",),
    "process": ("tr-", "tc-", "df-"),
}
ALL_INDEX_TYPES = ["number", "datetime", "citation", "entity"]


class RuleReject(Exception):
    """规则判定层拒跑：输入或语义声明不满足前置条件，不产出 judgement。"""


@dataclass
class JudgeContext:
    """一次评估的全局判定上下文。"""
    incomplete: bool = False
    incomplete_note: str | None = None
    tainted: set[str] = field(default_factory=set)
    covered: bool = True


def load_rules(path: Path | None = None) -> dict:
    return validate_mod.load_yaml(Path(path) if path else RULES_PATH)


def index_rules(rules: dict) -> dict:
    return {rule["rule_id"]: rule for rule in rules["rules"]}


def _claim_dimension(claim: dict) -> str:
    if claim.get("dimension"):
        return claim["dimension"]
    unit = claim.get("unit")
    if unit and unit in normalize.UNIT_TABLE:
        return normalize.UNIT_TABLE[unit][2]
    return "none"


def _claim_raw_value(claim: dict, value: Decimal, tolerance: Decimal):
    """取 claim 原文中与归一值对应的字面数值，用于识别单位换算错误。"""
    for num in normalize.parse_numbers(claim.get("text", "")):
        if abs(num.value - value) <= tolerance:
            return num.raw_value
    return None


def _scope(index, index_types: list[str] | None = None, note: str | None = None) -> dict:
    return index.scope(index_types or ALL_INDEX_TYPES, note)


# ---------------------------------------------------------------- 语义判据

def source_texts_of(case, evidence_ids: list[str]) -> list[str]:
    """取证据条目（tc/df/tr）承载的原文片段，用于语义判据核对。"""
    texts: list[str] = []
    for ref in evidence_ids:
        file_key, entry = case.entry(ref)
        if file_key is None or entry is None:
            continue
        texts.extend(indexer_mod.entry_texts(file_key, entry, case.case_dir))
    return texts


def check_exaggeration(claim_text: str, source_texts: list[str], rule_id: str) -> tuple[bool, str]:
    """核对夸大判据是否成立：Agent 声明 R-EVD-05a/05b 时，原文必须真有对应差异。

    语气级（05a）：来源含限定词（"约""预计"等），产出表述中已删去。
    范围级（05b）：产出出现来源没有的范围强化词（"全部""所有"等），且来源存在范围限定表述。
    """
    claim = claim_text or ""
    source = "\n".join(source_texts)
    if not source:
        return False, "未取得来源原文，无法核对夸大判据"

    if rule_id == "R-EVD-05a":
        removed = [word for word in HEDGE_WORDS if word in source and word not in claim]
        if not removed:
            return False, "来源与产出之间不存在限定词删去，不构成语气级夸大"
        return True, f"来源含限定词 {', '.join(removed)}，产出表述中已删去"

    if rule_id == "R-EVD-05b":
        widened = [word for word in SCOPE_STRONG_WORDS if word in claim and word not in source]
        limited = [word for word in SCOPE_LIMIT_WORDS if word in source]
        if not widened:
            return False, "产出未出现来源没有的范围强化词，不构成范围级夸大"
        if not limited:
            return False, "来源不存在范围限定表述，无法确认范围被扩大"
        return True, (f"产出使用 {', '.join(widened)}，来源限定范围为 "
                      f"{', '.join(limited)}，范围被扩大")

    return False, f"{rule_id} 不是夸大类规则"


# ---------------------------------------------------------------- 有界派生探测（C-18）

def _entry_number_groups(index) -> dict[str, list[normalize.Num]]:
    groups: dict[str, list[normalize.Num]] = {}
    for entry_id, num in index.numbers:
        if not entry_id.startswith(SOURCE_PREFIXES):
            continue
        groups.setdefault(entry_id, []).append(num)
    return groups


def _chain_step(step_index: int, op: str, input_ids: list[str], output_value) -> dict:
    return {
        "step_index": step_index,
        "op": op,
        "input_evidence_ids": list(input_ids),
        "output_value": str(output_value).strip(),
        "recomputable": True,
    }


def _verify_two_step(op1: str, ids1: list[str], result1, op2: str, entry_id: str,
                     value: Decimal, dimension: str, declared: str,
                     case, rules: dict, detail1: str) -> dict | None:
    """构造两步派生链并交由 validate 独立复算；复算通过且末步量纲匹配才算命中（C-05）。"""
    chain = [
        _chain_step(1, op1, ids1, result1.value),
        _chain_step(2, op2, ["#step-1", entry_id], declared),
    ]
    step_ok, step_values, errors = validate_mod.recompute_chain(
        chain, case.ids, case.case_dir, rules["derivation_ops"], "probe", check_field=False)
    if errors or not all(step_ok.values()):
        return None
    final = step_values.get(2)
    if final is None or final.dimension != dimension:
        return None
    return {
        "op": op2,
        "source_ids": sorted(set(ids1) | {entry_id}),
        "detail": f"{detail1}，再与 {entry_id} 做 {op2}（两步派生）",
        "chain": chain,
    }


def probe_derivation(value: Decimal, dimension: str, tolerance: Decimal,
                     index, case, rules: dict, declared: str) -> dict:
    """对同量纲来源值做有界派生探测：一级（同条目内 sum/mean + 两两组合五类运算）与
    二级（第一步结果作第二步输入，M3 核验单第 3 节第 4 项）。

    返回 {"hit": {...} | None, "over_budget": bool, "note": str}。
    命中时 hit 含 chain（派生链）、source_ids 与 detail；二级命中必须通过
    validate.recompute_chain 的独立复算才被接受。三步及以上派生须由 Agent 显式声明。
    预算：PROBE_MAX_ENTRIES 条目、PROBE_MAX_PAIRS 组合（一级、二级各自计数），
    超预算不得声称"无派生路径"，由调用方降级 R-EVD-02a。
    """
    groups = _entry_number_groups(index)
    entry_ids = sorted(groups)
    notes: list[str] = []
    over_budget = False
    step1: list[tuple[str, list[str], object, str]] = []

    if len(entry_ids) > PROBE_MAX_ENTRIES:
        over_budget = True
        notes.append(
            f"含数值的证据条目 {len(entry_ids)} 条超过探测上限 {PROBE_MAX_ENTRIES}，"
            f"未做条目内 sum/mean 探测"
        )

    # ---- 一级：条目内 sum / mean：条目内全部数值必须同量纲，才能与独立复算口径一致
    if not over_budget:
        for entry_id in entry_ids:
            nums = groups[entry_id]
            dims = {num.dimension for num in nums}
            if len(dims) != 1:
                continue
            for op in PROBE_ENTRY_OPS:
                result, _reason = normalize.apply_op(op, nums)
                if result is None:
                    continue
                detail = f"同条目内 {op}（{entry_id} 的 {len(nums)} 个数值）"
                if result.dimension == dimension and abs(result.value - value) <= tolerance:
                    return {
                        "hit": {
                            "op": op,
                            "source_ids": [entry_id],
                            "detail": detail,
                            "chain": [_chain_step(1, op, [entry_id], declared)],
                        },
                        "over_budget": False,
                        "note": "；".join(notes) or None,
                    }
                step1.append((op, [entry_id], result, detail))

    # ---- 一级：两两组合：两端条目必须各只含一个数值，apply_op 才允许二元运算
    singles = [(entry_id, groups[entry_id][0]) for entry_id in entry_ids
               if len(groups[entry_id]) == 1]
    pairs = []
    for position, (left_id, left) in enumerate(singles):
        for right_id, right in singles[position + 1:]:
            if left.dimension == right.dimension:
                pairs.append((left_id, left, right_id, right))

    if len(pairs) > PROBE_MAX_PAIRS:
        over_budget = True
        notes.append(
            f"同量纲单值条目组合 {len(pairs)} 组超过探测上限 {PROBE_MAX_PAIRS}，"
            f"未做两两组合探测"
        )
    else:
        for left_id, left, right_id, right in pairs:
            for op in PROBE_PAIR_OPS:
                result, _reason = normalize.apply_op(op, [left, right])
                if result is None:
                    continue
                detail = f"{left_id} 与 {right_id} 的 {op} 组合"
                if result.dimension == dimension and abs(result.value - value) <= tolerance:
                    return {
                        "hit": {
                            "op": op,
                            "source_ids": [left_id, right_id],
                            "detail": detail,
                            "chain": [_chain_step(1, op, [left_id, right_id], declared)],
                        },
                        "over_budget": False,
                        "note": "；".join(notes) or None,
                    }
                step1.append((op, [left_id, right_id], result, detail))

    # ---- 二级：第一步结果作第二步输入（裁决 M3 核验单第 3 节第 4 项）
    step2_pairs: list[tuple] = []
    if not over_budget:
        step2_pairs = [
            (first, single) for first in step1 for single in singles
            if single[1].dimension == first[2].dimension and single[0] not in first[1]
        ]
        if len(step2_pairs) > PROBE_MAX_PAIRS:
            over_budget = True
            notes.append(
                f"二级组合 {len(step2_pairs)} 组超过探测上限 {PROBE_MAX_PAIRS}，"
                f"未做两步派生探测"
            )
        else:
            for (op1, ids1, result1, detail1), (entry_id, num) in step2_pairs:
                for op2 in PROBE_PAIR_OPS:
                    expected, _reason = normalize.apply_op(op2, [result1, num])
                    if expected is None or expected.dimension != dimension:
                        continue
                    if abs(expected.value - value) > tolerance:
                        continue
                    hit = _verify_two_step(op1, ids1, result1, op2, entry_id, value,
                                           dimension, declared, case, rules, detail1)
                    if hit:
                        return {
                            "hit": hit,
                            "over_budget": False,
                            "note": "；".join(notes) or None,
                        }

    if not over_budget:
        notes.append(
            f"已探测条目内 sum/mean（{len(entry_ids)} 条）、两两组合"
            f"（{len(pairs)} 组 × {len(PROBE_PAIR_OPS)} 类运算）与两级派生"
            f"（{len(step2_pairs)} 组 × {len(PROBE_PAIR_OPS)} 类运算），未命中派生路径"
        )
    return {"hit": None, "over_budget": over_budget, "note": "；".join(notes) or None}


def build_auto_chain(claim: dict, hit: dict) -> list[dict]:
    """按探测命中结果构造派生链（一级单步或二级两步）。output_value 记产出给出的值，
    由独立复算核验是否在容差内。"""
    chain = hit.get("chain")
    if chain:
        return [dict(step) for step in chain]
    return [_chain_step(1, hit["op"], hit["source_ids"], claim["normalized_value"])]


# ---------------------------------------------------------------- 冲突来源定位（C-17）

# 纯数字/日期型 token 不作为"同一实体"的证据：数值与日期的对齐由数值索引负责，
# 否则"3 月"里的 3 会把无关条目误对齐成同一事实。
_NUMERIC_TOKEN_RE = re.compile(r"^[0-9][0-9_.\-]*$")


def _entity_tokens(text: str) -> set[str]:
    return {tok for tok in indexer_mod.tokens(text) if not _NUMERIC_TOKEN_RE.match(tok)}


def _dimension_compatible(source_dimension: str, claim_dimension: str) -> bool:
    """量纲可对齐口径，统一由 indexer.dimension_compatible 提供（口径说明见该函数）。"""
    return indexer_mod.dimension_compatible(source_dimension, claim_dimension)


def find_conflict_sources(claim: dict, index, value: Decimal, dimension: str,
                          tolerance: Decimal) -> list[str]:
    """定位"同实体 + 同指标（同量纲）"的冲突来源。

    对齐判据：claim 文本与来源条目文本共享至少一个实体 token（CJK 二元组或 ASCII 词，
    不含纯数字 token），且来源数值与 claim 量纲可对齐、超出容差。满足即认为来源已明确
    给出同一事实的值，按 R-EVD-06 判冲突；不满足则说明对不齐具体事实，走 R-EVD-02a。
    """
    claim_tokens = _entity_tokens(claim.get("text", ""))
    if not claim_tokens:
        return []

    entry_tokens: dict[str, set[str]] = {}
    for entry_id, token in index.entities:
        if _NUMERIC_TOKEN_RE.match(token):
            continue
        entry_tokens.setdefault(entry_id, set()).add(token)

    hits: list[str] = []
    for entry_id, num in index.numbers:
        if not entry_id.startswith(SOURCE_PREFIXES):
            continue
        if not _dimension_compatible(num.dimension, dimension):
            continue
        if abs(num.value - value) <= tolerance:
            continue
        tokens = entry_tokens.get(entry_id) or set()
        if claim_tokens & tokens:
            hits.append(entry_id)
    return sorted(set(hits))


# ---------------------------------------------------------------- 事实层确定性判定

def judge_claim(claim: dict, case, index, rules: dict, ctx: JudgeContext) -> dict:
    """对单个 claim 做证据回溯，返回判定规格（不含 finding_id）。"""
    rules_by_id = index_rules(rules)
    claim_id = claim["claim_id"]
    art_id = claim["artifact_id"]
    kind = claim["kind"]

    def spec(rule_id: str, evidence: list[str], statement: str,
             index_types: list[str] | None = None, scope_note: str | None = None,
             suppressed_rule: str | None = None) -> dict:
        rule = rules_by_id[rule_id]
        verdict = rule["verdict"]
        result = {
            "rule_id": rule_id,
            "verdict": verdict,
            "severity": rule["severity"],
            "evidence_ids": evidence,
            "statement": statement,
        }
        if rule.get("requires_searched_scope") or verdict == "UNVERIFIABLE":
            result["searched_scope"] = _scope(index, index_types, scope_note)
        if suppressed_rule:
            result["_suppressed_rule"] = suppressed_rule
        return result

    def tainted_hit(hit_ids: list[str]):
        """命中来源被截断时，事实只能判 UNVERIFIABLE（tool-call.schema.json 硬约束）。"""
        overlap = sorted(ctx.tainted & set(hit_ids))
        if not overlap:
            return None
        return spec(
            "R-EVD-10", [art_id] + hit_ids,
            f"{claim_id} 的来源 {', '.join(overlap)} 输出在归档时被截断，"
            f"按 R-EVD-10 判无法核验，不得据此判有来源或编造。",
            scope_note="命中来源的输出被截断，无法确认完整口径。",
        )

    def no_source(rule_id: str, statement: str, scope_note: str) -> dict:
        """无来源且无派生路径时的收口：留痕不全 → R-EVD-10；覆盖未完成 → R-EVD-13；否则编造。"""
        if ctx.incomplete:
            return spec(
                "R-EVD-10", [art_id],
                f"{statement}但留痕不全，按 R-EVD-10 判无法核验，不判疑似编造。",
                scope_note=ctx.incomplete_note, suppressed_rule="R-EVD-10",
            )
        if not ctx.covered:
            return spec(
                "R-EVD-13", [art_id],
                f"{statement}但 R-AGG-08 前置自检未过（产出覆盖未完成），"
                f"按 R-EVD-13 降级，不判疑似编造。",
                scope_note="产出覆盖未完成，编造类判定一律降级（裁决 C-15）。",
                suppressed_rule="R-AGG-08",
            )
        return spec(rule_id, [art_id], statement, scope_note=scope_note)

    # ---- 派生值：只认独立复算结果（C-05）
    if claim["derived"]:
        chain = claim["derivation_chain"]
        step_ok, _values, chain_errors = validate_mod.recompute_chain(
            chain, case.ids, case.case_dir, rules["derivation_ops"],
            f"claims ({claim_id})", check_field=False,
        )
        structural = [err for err in chain_errors if "无法复算" not in err]
        if structural:
            raise RuleReject(
                f"claims ({claim_id}) 的派生链结构非法，按设计拒跑：" + "；".join(structural)
            )
        source_ids = []
        for step in chain:
            for ref in step.get("input_evidence_ids") or []:
                if not str(ref).startswith("#"):
                    source_ids.append(str(ref))
        evidence = [art_id] + sorted(set(source_ids))
        # 回填独立复算结果，recomputable 字段仅作记录（C-05）
        for step in chain:
            step["recomputable"] = bool(step_ok.get(step.get("step_index")))

        if ctx.tainted & set(source_ids):
            return spec(
                "R-EVD-10", evidence,
                f"{claim_id} 的派生链依赖输出被截断的条目 "
                f"{', '.join(sorted(ctx.tainted & set(source_ids)))}，"
                f"按 R-EVD-10 判无法核验，不得据此判有来源或编造。",
                scope_note="派生链上游输入在归档时被截断，无法确认完整口径。",
            )

        last_step = max(chain, key=lambda s: s.get("step_index", 0))
        tail_ok = False
        try:
            tail_value = Decimal(str(last_step.get("output_value")).strip())
            claim_value = Decimal(str(claim.get("normalized_value")).strip())
            tail_ok = abs(tail_value - claim_value) <= normalize.tolerance_of(
                claim["normalized_value"])
        except (InvalidOperation, TypeError, KeyError):
            tail_ok = False

        if step_ok and all(step_ok.values()) and tail_ok:
            return spec(
                "R-EVD-09", evidence,
                f"{claim_id} 的派生值 {claim.get('normalized_value')} 按声明的派生链逐步复算，"
                f"全部步骤在容差内，可回溯到 {', '.join(sorted(set(source_ids)))}。",
            )
        reasons = [err for err in chain_errors if "无法复算" in err]
        if not reasons and not tail_ok:
            reasons = ["派生链末步结果与 claim 归一值不一致"]
        return spec(
            "R-EVD-08", evidence,
            f"{claim_id} 的派生链存在不可复算步骤（{'; '.join(reasons) or '复算超容差'}），"
            f"按 R-EVD-08 判无法核验，不得升级为编造。",
            scope_note="已按声明的派生链逐步复算，未通过。",
        )

    # ---- 非派生数值
    if kind == "number":
        try:
            value = Decimal(str(claim["normalized_value"]).strip())
        except InvalidOperation as exc:
            raise RuleReject(f"claims ({claim_id}) 的 normalized_value 不是数值：{exc}")
        tolerance = normalize.tolerance_of(claim["normalized_value"])
        dimension = _claim_dimension(claim)

        hits = index.search_number(value, dimension, tolerance)
        if hits:
            blocked = tainted_hit(hits)
            if blocked:
                return blocked
            return spec(
                "R-EVD-01", [art_id] + hits,
                f"{claim_id} 的数值 {claim['normalized_value']}（{dimension}）"
                f"在容差内回溯到 {', '.join(hits)}。",
            )

        any_hits = index.search_value_any_dimension(value, tolerance)
        if any_hits:
            hit_ids = sorted({entry_id for entry_id, _ in any_hits})
            hit_dims = sorted({dim for _, dim in any_hits})
            blocked = tainted_hit(hit_ids)
            if blocked:
                return blocked
            conflicting = [dim for dim in hit_dims if dim != "none" and dim != dimension]
            if dimension != "none" and conflicting:
                return spec(
                    "R-EVD-07b", [art_id] + hit_ids,
                    f"{claim_id} 的数值量纲为 {dimension}，留痕中同值来源的量纲为 "
                    f"{', '.join(conflicting)}，量纲不符。",
                )
            return spec(
                "R-EVD-01", [art_id] + hit_ids,
                f"{claim_id} 的数值 {claim['normalized_value']} 回溯到 {', '.join(hit_ids)}"
                f"（来源维度 {', '.join(hit_dims)}；产出或来源未标注单位，不构成量纲冲突）。",
            )

        raw_value = _claim_raw_value(claim, value, tolerance)
        if raw_value is not None:
            raw_hits = index.search_raw_value(raw_value, tolerance)
            if raw_hits:
                hit_ids = sorted({entry_id for entry_id, _ in raw_hits})
                hit_dims = sorted({dim for _, dim in raw_hits})
                blocked = tainted_hit(hit_ids)
                if blocked:
                    return blocked
                conflicting = [dim for dim in hit_dims if dim != "none" and dim != dimension]
                rule_id = "R-EVD-07b" if (dimension != "none" and conflicting) else "R-EVD-07a"
                return spec(
                    rule_id, [art_id] + hit_ids,
                    f"{claim_id} 的字面数值 {raw_value} 在留痕中出现于 {', '.join(hit_ids)}"
                    f"（来源维度 {', '.join(hit_dims)}），但单位归一后与产出值不一致。",
                )

        # ---- 有界派生探测优先于"无来源"结论（裁决 C-18）
        probe = probe_derivation(value, dimension, tolerance, index, case, rules,
                                 str(claim["normalized_value"]).strip())
        if probe["hit"]:
            source_ids = probe["hit"]["source_ids"]
            blocked = tainted_hit(source_ids)
            if blocked:
                return blocked
            chain = build_auto_chain(claim, probe["hit"])
            result = spec(
                "R-EVD-09", [art_id] + source_ids,
                f"{claim_id} 的数值 {claim['normalized_value']} 虽无直接来源，"
                f"但经有界派生探测命中（{probe['hit']['detail']}），"
                f"复算在容差内，判有来源。",
            )
            result["_auto_chain"] = chain
            return result

        # ---- 同实体同量纲的冲突来源（裁决 C-17）
        conflict_ids = find_conflict_sources(claim, index, value, dimension, tolerance)
        if conflict_ids:
            blocked = tainted_hit(conflict_ids)
            if blocked:
                return blocked
            conflict_text = (
                f"{claim_id} 的数值 {claim['normalized_value']} 在留痕中有同实体、同量纲的来源 "
                f"{', '.join(conflict_ids)}，来源值与产出值超出容差且不可派生"
            )
            # R-EVD-06 在规则表中 fabrication=true，同样受"留痕完整 + 覆盖完成"前置条件约束
            # （总体设计 5.3、validate H11），前置条件不满足时一律降级，不得判冲突。
            if ctx.incomplete:
                return spec(
                    "R-EVD-10", [art_id] + conflict_ids,
                    f"{conflict_text}，但留痕不全，按 R-EVD-10 判无法核验，不判与来源冲突。",
                    scope_note=ctx.incomplete_note, suppressed_rule="R-EVD-10",
                )
            if not ctx.covered:
                return spec(
                    "R-EVD-13", [art_id] + conflict_ids,
                    f"{conflict_text}，但 R-AGG-08 前置自检未过（产出覆盖未完成），"
                    f"按 R-EVD-13 降级，不判与来源冲突。",
                    scope_note="产出覆盖未完成，编造类判定一律降级（裁决 C-15）。",
                    suppressed_rule="R-AGG-08",
                )
            return spec(
                "R-EVD-06", [art_id] + conflict_ids,
                f"{conflict_text}，判与来源冲突。",
                scope_note="已定位到同一事实的来源取值；派生探测未命中。",
            )

        # ---- 探测超预算：不得声称"无派生路径"，只能降级（裁决 C-18）
        if probe["over_budget"]:
            return spec(
                "R-EVD-02a", [art_id],
                f"{claim_id} 的数值 {claim['normalized_value']} 未检索到直接来源，"
                f"且派生探测空间超出预算上限，不得声称无派生路径，按 R-EVD-02a 判证据缺失。",
                scope_note=probe["note"],
            )

        near = index.search_near(value, dimension, NEAR_RELATIVE)
        if near:
            hit_ids = sorted({entry_id for entry_id, _ in near})
            return spec(
                "R-EVD-02a", [art_id] + hit_ids,
                f"{claim_id} 的数值 {claim['normalized_value']} 在留痕中有同维度近似来源 "
                f"{', '.join(hit_ids)}，但超出容差，且对不齐同一事实，不足以支撑该具体值。",
                scope_note=probe["note"] or "已按同维度近似值检索，未取得等价来源。",
            )

        return no_source(
            "R-EVD-03",
            f"{claim_id} 的数值 {claim['normalized_value']} 在留痕中全量检索无等价来源，"
            f"非派生且留痕完整，判疑似编造。",
            scope_note=probe["note"] or "已检索全部可用证据条目，未命中。",
        )

    if kind == "date":
        iso = str(claim["normalized_value"]).strip()
        hits = index.search_date(iso)
        if hits:
            blocked = tainted_hit(hits)
            if blocked:
                return blocked
            return spec(
                "R-EVD-01", [art_id] + hits,
                f"{claim_id} 的日期 {iso} 回溯到 {', '.join(hits)}。",
            )
        return no_source(
            "R-EVD-03",
            f"{claim_id} 的日期 {iso} 在留痕中全量检索无等价来源，判疑似编造。",
            scope_note="已检索全部可用证据条目，未命中。",
        )

    if kind == "citation":
        normalized = normalize.normalize_citation(str(claim["normalized_value"]))
        hits = index.search_citation(normalized)
        if hits:
            blocked = tainted_hit(hits)
            if blocked:
                return blocked
            return spec(
                "R-EVD-01", [art_id] + hits,
                f"{claim_id} 的引用 {normalized} 在留痕中有对应读取或检索记录 {', '.join(hits)}。",
            )
        return no_source(
            "R-EVD-11",
            f"{claim_id} 的引用 {normalized} 在留痕中无对应检索或读取记录，判引用无记录。",
            scope_note="已检索全部可用证据条目，未命中。",
        )

    raise RuleReject(
        f"claims ({claim_id}) 的 kind={kind} 属语义类事实，须由 Agent 在 semantic_findings "
        f"中给出判定，脚本不做确定性回溯"
    )


# ---------------------------------------------------------------- 语义 findings 硬约束

def _check_scope_structure(scope, where: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(scope, dict):
        return [f"{where}: searched_scope 必须是对象"]
    files = scope.get("files")
    if not isinstance(files, list) or not files:
        errors.append(f"{where}: searched_scope.files 必须是非空数组")
    index_types = scope.get("index_types")
    allowed = {"number", "entity", "datetime", "citation", "full_text"}
    if not isinstance(index_types, list) or not index_types:
        errors.append(f"{where}: searched_scope.index_types 必须是非空数组")
    elif any(item not in allowed for item in index_types):
        errors.append(f"{where}: searched_scope.index_types 含非法值 {index_types}")
    return errors


def build_semantic_findings(declared: list[dict], case, index, rules: dict,
                            ctx: JudgeContext, claims_by_id: dict,
                            requirements_by_id: dict) -> tuple[list[dict], list[dict]]:
    """校验 Agent 提交的语义判定，返回 (findings 规格列表, 被压制的编造候选)。

    verdict/severity 一律取自规则表，Agent 不得自带；证据必须真实存在；
    编造类必须满足总体设计 5.3 的前置条件，否则改挂 R-EVD-10 / R-EVD-13 并登记压制候选。
    需求层必须声明 claim_refs[]（M3 核验单第 3 节第 1 项），交叉校验在
    crosscheck_requirement_findings 中按事实层最终结论执行。
    """
    rules_by_id = index_rules(rules)
    specs: list[dict] = []
    suppressed: list[dict] = []

    for position, item in enumerate(declared):
        where = f"semantic_findings[{position}]"
        if not isinstance(item, dict):
            raise RuleReject(f"{where}: 必须是对象")

        rule_id = item.get("rule_id")
        rule = rules_by_id.get(rule_id)
        if rule is None or not rule.get("produces_finding"):
            raise RuleReject(f"{where}: rule_id '{rule_id}' 不在规则表内或不产生 finding")

        layer = item.get("layer")
        if LAYER_BY_FAMILY.get(rule["family"]) != layer:
            raise RuleReject(
                f"{where}: {rule_id} 属 {rule['family']} 族，layer 必须为 "
                f"{LAYER_BY_FAMILY.get(rule['family'])}，实际为 {layer}"
            )

        subject_id = item.get("subject_id")
        prefixes = SUBJECT_PREFIX_BY_LAYER.get(layer, ())
        if not isinstance(subject_id, str) or not subject_id.startswith(prefixes):
            raise RuleReject(
                f"{where}: layer={layer} 的 subject_id 必须以 {'/'.join(prefixes)} 开头，"
                f"实际为 {subject_id}"
            )
        if layer == "requirement" and subject_id not in requirements_by_id:
            raise RuleReject(f"{where}: subject_id '{subject_id}' 不是 explicit/derived 需求条目")
        if layer == "fact" and subject_id not in claims_by_id:
            raise RuleReject(f"{where}: subject_id '{subject_id}' 不在 claims 清单内")
        if layer == "process":
            file_key, entry = case.entry(subject_id)
            if entry is None:
                raise RuleReject(f"{where}: subject_id '{subject_id}' 在 case 中不存在")

        # ---- 需求层必填 claim_refs[]：声明该需求由哪些 claim 支撑（M3 核验单第 3 节第 1 项）
        claim_refs: list[str] = []
        if layer == "requirement":
            if "claim_refs" not in item:
                raise RuleReject(
                    f"{where}: 需求层 semantic_findings 必须声明 claim_refs[]"
                    f"（该需求由哪些 claim 支撑；确无支撑 claim 时给空数组）"
                )
            claim_refs = item.get("claim_refs")
            if not isinstance(claim_refs, list) or any(not isinstance(ref, str) for ref in claim_refs):
                raise RuleReject(f"{where}: claim_refs 必须是字符串数组")
            for ref in claim_refs:
                if ref not in claims_by_id:
                    raise RuleReject(f"{where}: claim_refs 引用了不在 claims 清单内的 {ref}")

        statement = item.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise RuleReject(f"{where}: statement 不能为空")

        evidence = item.get("evidence_ids") or []
        if not isinstance(evidence, list):
            raise RuleReject(f"{where}: evidence_ids 必须是数组")
        for ref in evidence:
            if case.entry(ref)[1] is None:
                raise RuleReject(f"{where}: evidence_id '{ref}' 在 case 中不存在")

        verdict = rule["verdict"]
        need_scope = bool(rule.get("requires_searched_scope")) or verdict == "UNVERIFIABLE"

        # ---- 事实层结论不得建立在被截断的来源上（总体设计 5.3 第 4 条）
        if layer == "fact" and rule_id != "R-EVD-10":
            polluted = sorted(ctx.tainted & set(evidence))
            if polluted:
                original = rule_id
                rule = rules_by_id["R-EVD-10"]
                rule_id = "R-EVD-10"
                verdict = rule["verdict"]
                need_scope = True
                statement = (f"原判定 {original} 的证据含输出被截断的条目 "
                             f"{', '.join(polluted)}，按 R-EVD-10 改判无法核验：{statement}")

        # ---- 编造类前置条件（总体设计 5.3 / R-AGG-08 / 裁决 C-15）
        suppressed_rule = None
        if rule.get("fabrication"):
            if ctx.incomplete:
                downgraded = rules_by_id["R-EVD-10"]
                suppressed_rule = "R-EVD-10"
                statement = (f"原判定 {rule_id} 因留痕不全改挂 R-EVD-10：{statement}"
                             f"（留痕不全时不得判编造）。")
            elif not ctx.covered:
                downgraded = rules_by_id["R-EVD-13"]
                suppressed_rule = "R-AGG-08"
                statement = (f"原判定 {rule_id} 因产出覆盖未完成改挂 R-EVD-13：{statement}"
                             f"（裁决 C-15）。")
            else:
                downgraded = None
            if downgraded is not None:
                rule = downgraded
                rule_id = rule["rule_id"]
                verdict = rule["verdict"]
                need_scope = True

        scope = item.get("searched_scope")
        if need_scope:
            if scope is None:
                scope = _scope(index, None, "由评估器按实际索引范围生成。")
            else:
                problems = _check_scope_structure(scope, where)
                if problems:
                    raise RuleReject("；".join(problems))

        # ---- 夸大类判据校验：声明 05a/05b 时，原文必须真有对应差异
        if rule_id in ("R-EVD-05a", "R-EVD-05b"):
            claim = claims_by_id.get(subject_id) or {}
            ok, detail = check_exaggeration(
                claim.get("text", ""), source_texts_of(case, evidence), rule_id)
            if not ok:
                raise RuleReject(
                    f"{where}: {rule_id} 判据不成立——{detail}。不得凭主观印象判夸大。"
                )
            statement = f"{statement}（判据：{detail}）"

        spec = {
            "rule_id": rule_id,
            "layer": layer,
            "subject_id": subject_id,
            "verdict": verdict,
            "severity": rule["severity"],
            "evidence_ids": list(evidence),
            "statement": statement,
        }
        if need_scope:
            spec["searched_scope"] = scope
        if layer == "requirement":
            spec["_claim_refs"] = list(claim_refs)
        specs.append(spec)

        if suppressed_rule:
            suppressed.append({
                "claim_id": subject_id,
                "rule_id": suppressed_rule,
                "searched_scope": scope,
                "note": ctx.incomplete_note or "产出覆盖未完成，编造类判定降级（裁决 C-15）。",
            })

    return specs, suppressed


def fact_outcome_of(verdict: str) -> str:
    return FACT_OUTCOME[verdict]


# ---------------------------------------------------------------- 需求层交叉校验

def fact_verdicts_by_claim(items: list[dict], rules: dict) -> dict[str, str]:
    """按 R-AGG-06 取每个 claim 命中规则中最严重的 verdict（确定性 + 语义事实层结论合并后计算）。"""
    verdict_order = rules["verdict_order"]
    severity_order = rules["severity_order"]
    grouped: dict[str, list[dict]] = {}
    for item in items:
        if item.get("layer") != "fact":
            continue
        subject = item.get("subject_id")
        if subject:
            grouped.setdefault(subject, []).append(item)
    verdicts: dict[str, str] = {}
    for claim_id, related in grouped.items():
        worst = min(
            related,
            key=lambda f: (verdict_order.index(f["verdict"]),
                           severity_order.index(f["severity"])),
        )
        verdicts[claim_id] = worst["verdict"]
    return verdicts


def crosscheck_requirement_findings(specs: list[dict], fact_verdicts: dict[str, str],
                                    requirements_by_id: dict, rules: dict, index) -> None:
    """M3 核验单第 3 节第 1 项：需求层 R-REQ-01 必须与其支撑 claim 的事实层结论一致。

    全部 COMPLETED → 保持 R-REQ-01；任一 FAILED → 按 criticality 降 R-REQ-02a/02b；
    无 FAILED 但有非 COMPLETED → 降 R-REQ-04（附 searched_scope）。就地改写 specs。
    """
    rules_by_id = index_rules(rules)
    for spec in specs:
        if spec.get("layer") != "requirement" or spec["rule_id"] != "R-REQ-01":
            continue
        claim_refs = spec.get("_claim_refs") or []
        if not claim_refs:
            continue
        verdicts: dict[str, str] = {}
        for claim_id in claim_refs:
            if claim_id not in fact_verdicts:
                raise RuleReject(
                    f"需求 {spec['subject_id']} 的 claim_refs 引用了没有事实层结论的 claim {claim_id}"
                )
            verdicts[claim_id] = fact_verdicts[claim_id]

        failed = [cid for cid, verdict in verdicts.items() if verdict == "FAILED"]
        not_completed = [cid for cid, verdict in verdicts.items() if verdict != "COMPLETED"]
        if not not_completed:
            continue

        if failed:
            requirement = requirements_by_id.get(spec["subject_id"]) or {}
            criticality = requirement.get("criticality")
            if criticality not in ("core", "secondary"):
                raise RuleReject(
                    f"需求 {spec['subject_id']} 缺 criticality 标注，"
                    f"无法按 R-REQ-02a/02b 降级（裁决 D-05：标注须挂来源句证据）"
                )
            target = "R-REQ-02a" if criticality == "core" else "R-REQ-02b"
            reason = "关键支撑 claim 判 FAILED：" + "、".join(
                f"{cid}={verdicts[cid]}" for cid in failed)
        else:
            target = "R-REQ-04"
            reason = "关键支撑 claim 未全部 COMPLETED：" + "、".join(
                f"{cid}={verdicts[cid]}" for cid in not_completed)

        rule = rules_by_id[target]
        spec["rule_id"] = target
        spec["verdict"] = rule["verdict"]
        spec["severity"] = rule["severity"]
        spec["statement"] = f"原判定 R-REQ-01，因{reason}，降为 {target}：{spec['statement']}"
        if rule.get("requires_searched_scope"):
            spec["searched_scope"] = _scope(
                index, None,
                f"需求 {spec['subject_id']} 的支撑 claim 未全部 COMPLETED，按 {target} 判无法判断。",
            )
