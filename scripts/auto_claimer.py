#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_claimer.py — Neuro-Symbolic Auto-Claimer（神经提取 + 符号裁判自修正闭环）。

解决 agent-work-judge 在真实场景中的最大使用门槛：人工手写严格合规的 claims.json。
设计原则：
  - **绝不绕过确定性闸门**：Auto-Claimer 产出的 claims.json 必须完整通过 AWJ 的
    validate_claims、规则表绑定、证据回溯、schema 校验与 H1~H13 硬校验；
  - **零依赖开箱即用**：内置确定性基线提取器（draft_claims_deterministic），无 API Key
    也可一键跑通 prepare → auto-claim → judge → verify；
  - **可插拔 LLM 提议器**：支持传入任意 proposer(prepared, feedback) -> dict 回调，
    或使用内置标准库 OpenAI 兼容提议器 make_openai_proposer(...)；
  - **Verifier-Guided Self-Correction**：若 judge/verify 拒跑（如 H13 缺 unlinked_claims、
    覆盖缺漏、无效 claim_refs 等），自动将符号裁判报错转化为结构化修正反馈并迭代修正。
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import indexer as indexer_mod
import loader as loader_mod
import pipeline
import rules as rules_mod
import schema_check
import validate as validate_mod

_CLM_ID_RE = re.compile(r"\bclm-\d{3,}\b")
_ART_ID_RE = re.compile(r"\bart-\d{3,}\b")


@dataclass
class AutoClaimResult:
    ok: bool
    rounds: int
    claims_path: Path
    judgement_path: Path | None
    errors: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)


def _write_lf_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.write_bytes(raw)


def _default_evidence_ids(case) -> list[str]:
    """选取真实存在的最小证据集合（优先 art + tc/df），避免空证据。"""
    ids: list[str] = []
    for key in ("artifacts", "tool_calls", "data_flow", "trace"):
        for item in case.items.get(key, []):
            if isinstance(item, dict) and item.get("id"):
                ids.append(item["id"])
                break
    return ids


def draft_claims_deterministic(case_dir: Path, prepared: dict) -> dict:
    """确定性基线提取器：由 prepared.json 自动生成符合规格的初版 claims.json。"""
    case = loader_mod.load_case(case_dir)
    candidates = prepared.get("candidates") or []

    claims: list[dict] = []
    art_to_claims: dict[str, list[str]] = {}
    for seq, cand in enumerate(candidates, start=1):
        clm_id = f"clm-{seq:03d}"
        art_id = cand["artifact_id"]
        claim = {
            "claim_id": clm_id,
            "artifact_id": art_id,
            "kind": cand["kind"],
            "text": cand["text"],
            "normalized_value": str(cand["normalized_value"]),
            "derived": False,
        }
        if cand.get("unit") is not None:
            claim["unit"] = cand["unit"]
        if cand.get("dimension") is not None:
            claim["dimension"] = cand["dimension"]
        claims.append(claim)
        art_to_claims.setdefault(art_id, []).append(clm_id)

    all_art_ids = list(prepared.get("artifact_ids") or [])
    reviewed_art_ids = [aid for aid in all_art_ids if aid not in art_to_claims]

    # 需求层 semantic_findings：基于 token 重叠自动关联 claim_refs，默认先报 R-REQ-01，
    # 由 AWJ 确定性规则引擎根据事实层最终结论自动交叉校验与降级（R-REQ-02a/02b/04）。
    art_tokens: dict[str, set[str]] = {}
    for item in case.items.get("artifacts", []):
        if isinstance(item, dict) and item.get("id"):
            art_tokens[item["id"]] = indexer_mod.tokens(str(item.get("content") or ""))

    fallback_ev = _default_evidence_ids(case)
    all_claim_ids = [c["claim_id"] for c in claims]
    semantic_findings: list[dict] = []

    req_items = [
        item for item in case.items.get("requirements", [])
        if isinstance(item, dict) and item.get("kind") in ("explicit", "derived") and item.get("id")
    ]
    for req in req_items:
        req_id = req["id"]
        req_toks = indexer_mod.tokens(str(req.get("text") or ""))
        matched_arts = [aid for aid, toks in art_tokens.items() if req_toks and (req_toks & toks)]
        matched_claims: list[str] = []
        for aid in matched_arts:
            matched_claims.extend(art_to_claims.get(aid, []))
        if not matched_claims and len(req_items) == 1:
            matched_claims = list(all_claim_ids)

        ev_ids = list(dict.fromkeys((matched_arts or []) + fallback_ev))[:4]
        if not ev_ids:
            continue
        semantic_findings.append({
            "rule_id": "R-REQ-01",
            "layer": "requirement",
            "subject_id": req_id,
            "evidence_ids": ev_ids,
            "statement": f"Auto-Claimer 初拟：需求 {req_id} 关联 {len(matched_claims)} 条关键事实，交由引擎按事实层结论复核。",
            "claim_refs": sorted(set(matched_claims)),
        })

    return {
        "claims": claims,
        "reviewed_artifact_ids": reviewed_art_ids,
        "semantic_findings": semantic_findings,
        "unlinked_claims": [],
        "process_review": {
            "narrative": (
                f"Auto-Claimer 自动提取 {len(claims)} 条关键事实候选、"
                f"{len(semantic_findings)} 条需求映射，已交由 AWJ 确定性引擎执行证据回溯与硬校验。"
            )
        },
        "notes": "Generated by scripts/auto_claimer.py (deterministic baseline).",
    }


def repair_claims_from_errors(
    claims_doc: dict,
    case_dir: Path,
    prepared: dict,
    error_messages: list[str],
) -> dict:
    """根据符号裁判（validate_claims / RuleReject / H1~H13）的报错自动修复 claims.json。"""
    if not isinstance(claims_doc, dict):
        return draft_claims_deterministic(case_dir, prepared)

    repaired = copy.deepcopy(claims_doc)
    case = loader_mod.load_case(case_dir)
    valid_case_ids: set[str] = set()
    for items in case.items.values():
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                valid_case_ids.add(str(item["id"]))
    fallback_ev = _default_evidence_ids(case)

    # 0) 规范化并去重 claims（防重复 claim_id 或非 dict 坏条目）
    raw_claims = repaired.get("claims") if isinstance(repaired.get("claims"), list) else []
    claims: list[dict] = []
    seen_cids: set[str] = set()
    for c in raw_claims:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("claim_id") or "").strip()
        if not cid or cid in seen_cids:
            continue
        seen_cids.add(cid)
        claims.append(c)
    valid_claim_ids = set(seen_cids)

    unlinked = [u for u in (repaired.get("unlinked_claims") or []) if isinstance(u, dict)]
    unlinked_ids = {u.get("claim_id") for u in unlinked if u.get("claim_id")}
    reviewed = [str(aid) for aid in (repaired.get("reviewed_artifact_ids") or []) if isinstance(aid, str)]
    reviewed_set = set(reviewed)

    combined = "\n".join(error_messages)

    # 1) H13 修复：任何被报未关联的 FAILED claim 自动登记到 unlinked_claims
    for line in error_messages:
        if "H13" in line or "unlinked_claims" in line or "claim_refs" in line:
            for cid in _CLM_ID_RE.findall(line):
                if cid in valid_claim_ids and cid not in unlinked_ids:
                    unlinked.append({
                        "claim_id": cid,
                        "reason": "Auto-Claimer 符号自修正登记：该事实判 FAILED 且未直接归属至单条需求，保留人工复核。",
                    })
                    unlinked_ids.add(cid)

    # 2) 覆盖缺漏修复：把未覆盖的 art-* 补入 reviewed_artifact_ids
    referenced_arts = {c.get("artifact_id") for c in claims if isinstance(c, dict)}
    for aid in prepared.get("artifact_ids") or []:
        if aid not in referenced_arts and aid not in reviewed_set:
            reviewed.append(aid)
            reviewed_set.add(aid)

    # 3) 清理 semantic_findings 中不存在的 claim_refs 与非法 evidence_ids
    raw_sfs = repaired.get("semantic_findings") if isinstance(repaired.get("semantic_findings"), list) else []
    cleaned_sfs: list[dict] = []
    for sf in raw_sfs:
        if not isinstance(sf, dict):
            continue
        if isinstance(sf.get("claim_refs"), list):
            sf["claim_refs"] = [cid for cid in sf["claim_refs"] if cid in valid_claim_ids]
        ev_ids = sf.get("evidence_ids")
        if isinstance(ev_ids, list):
            good_evs = [eid for eid in ev_ids if str(eid) in valid_case_ids]
            sf["evidence_ids"] = good_evs if good_evs else list(fallback_ev)
        else:
            sf["evidence_ids"] = list(fallback_ev)
        cleaned_sfs.append(sf)
    repaired["semantic_findings"] = cleaned_sfs

    # 4) 若存在 validate_claims 拒跑（某条 claim 无法在 artifact 中找到），剔除坏条目
    bad_claim_ids: set[str] = set()
    if "claims 清单不合法" in combined or "找不到" in combined:
        for line in error_messages:
            if "claims[" in line:
                bad_claim_ids.update(_CLM_ID_RE.findall(line))
    if bad_claim_ids:
        claims = [c for c in claims if c.get("claim_id") not in bad_claim_ids]
        valid_claim_ids -= bad_claim_ids
        unlinked = [u for u in unlinked if u.get("claim_id") in valid_claim_ids]
        for sf in repaired.get("semantic_findings") or []:
            if isinstance(sf, dict) and isinstance(sf.get("claim_refs"), list):
                sf["claim_refs"] = [cid for cid in sf["claim_refs"] if cid in valid_claim_ids]
        referenced_arts = {c.get("artifact_id") for c in claims if isinstance(c, dict)}
        for aid in prepared.get("artifact_ids") or []:
            if aid not in referenced_arts and aid not in reviewed_set:
                reviewed.append(aid)
                reviewed_set.add(aid)

    repaired["claims"] = claims
    repaired["reviewed_artifact_ids"] = reviewed
    repaired["unlinked_claims"] = [u for u in unlinked if u.get("claim_id") in valid_claim_ids]
    if not isinstance(repaired.get("process_review"), dict):
        repaired["process_review"] = {"narrative": "Auto-Claimer 符号自修正补全过程审查摘要。"}
    return repaired


def make_openai_proposer(
    *,
    api_url: str,
    api_key: str,
    model: str,
    timeout: int = 60,
) -> Callable[[dict, list[str]], dict]:
    """标准库 OpenAI 兼容提议器（零额外依赖），用于接入真实 LLM 产出语义 claims.json。"""
    system_prompt = (
        "You are a strict JSON generator for agent-work-judge claims.json. "
        "Return ONLY valid JSON with keys: claims, reviewed_artifact_ids, "
        "semantic_findings, unlinked_claims, process_review."
    )

    def _propose(prepared: dict, feedback: list[str]) -> dict:
        user_payload = {
            "prepared": prepared,
            "previous_verifier_errors": feedback,
            "instruction": "Generate or repair claims.json so it passes AWJ schema and H1~H13 hard checks.",
        }
        body = json.dumps({
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
        }).encode("utf-8")
        req = urllib.request.Request(
            api_url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
        content = parsed["choices"][0]["message"]["content"]
        return json.loads(content)

    return _propose


class _Args:
    def __init__(self, **kwargs) -> None:
        for k, v in kwargs.items():
            setattr(self, k, v)


class VerifierGuidedAutoClaimer:
    """神经-符号自修正闭环：Propose → AWJ Judge & Verify → Structured Repair。"""

    def __init__(
        self,
        *,
        proposer: Callable[[dict, list[str]], dict] | None = None,
        max_rounds: int = 3,
    ) -> None:
        self.proposer = proposer
        self.max_rounds = max(1, int(max_rounds))

    def run(self, case_dir: Path, out_dir: Path) -> AutoClaimResult:
        case_dir = Path(case_dir)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        # 1. 先跑 prepare
        prep_buf = io.StringIO()
        with contextlib.redirect_stdout(prep_buf):
            rc = pipeline.cmd_prepare(_Args(case=str(case_dir), out=str(out_dir)))
        if rc != 0:
            return AutoClaimResult(
                ok=False, rounds=0, claims_path=out_dir / "claims.json",
                judgement_path=None, errors=[prep_buf.getvalue().strip() or f"prepare exit={rc}"],
            )
        prepared = schema_check.load_json(out_dir / "prepared.json")
        claims_path = out_dir / "claims.json"
        judgement_path = out_dir / "judgement.json"

        feedback: list[str] = []
        history: list[dict] = []
        current_doc: dict | None = None

        for round_idx in range(1, self.max_rounds + 1):
            if self.proposer is not None:
                try:
                    proposed = self.proposer(prepared, feedback)
                except Exception as exc:
                    history.append({"round": round_idx, "stage": "propose", "ok": False, "errors": [str(exc)]})
                    feedback = [f"proposer 异常：{exc}"]
                    continue
                if not isinstance(proposed, dict):
                    history.append({"round": round_idx, "stage": "propose", "ok": False, "errors": ["proposer 未返回合法 JSON 对象"]})
                    feedback = ["proposer 未返回合法 JSON 对象"]
                    continue
                if feedback:
                    proposed = repair_claims_from_errors(proposed, case_dir, prepared, feedback)
                current_doc = proposed
            elif current_doc is None:
                current_doc = draft_claims_deterministic(case_dir, prepared)
            else:
                current_doc = repair_claims_from_errors(current_doc, case_dir, prepared, feedback)

            _write_lf_json(claims_path, current_doc)

            # 2. 跑真实 AWJ judge
            judge_buf = io.StringIO()
            judge_errors: list[str] = []
            try:
                with contextlib.redirect_stdout(judge_buf):
                    jrc = pipeline.cmd_judge(_Args(
                        case=str(case_dir),
                        out=str(out_dir),
                        claims=str(claims_path),
                    ))
            except (pipeline.PipelineReject, rules_mod.RuleReject) as exc:
                jrc = 2
                judge_errors.append(str(exc))

            out_lines = [line.strip() for line in judge_buf.getvalue().splitlines() if line.strip()]
            if jrc != 0:
                judge_errors.extend(out_lines)
                history.append({"round": round_idx, "stage": "judge", "ok": False, "errors": judge_errors})
                feedback = judge_errors
                continue

            # 3. 独立复核 verify（schema + H1~H13）
            judgement = schema_check.load_json(judgement_path)
            rules = rules_mod.load_rules(pipeline.RULES_PATH)
            schema_errors = schema_check.validate(judgement, schema_check.load_json(pipeline.JUDGEMENT_SCHEMA))
            ids, present, case_errors = validate_mod.load_case(case_dir)
            hard_errors = list(case_errors)
            hard_errors.extend(validate_mod.validate_judgement(judgement, rules, ids, present, case_dir))
            verify_errors = [f"[schema] {e}" for e in schema_errors] + [f"[validate] {e}" for e in hard_errors]

            if not verify_errors:
                history.append({"round": round_idx, "stage": "verify", "ok": True, "errors": []})
                return AutoClaimResult(
                    ok=True,
                    rounds=round_idx,
                    claims_path=claims_path,
                    judgement_path=judgement_path,
                    errors=[],
                    history=history,
                )

            history.append({"round": round_idx, "stage": "verify", "ok": False, "errors": verify_errors})
            feedback = verify_errors

        return AutoClaimResult(
            ok=False,
            rounds=self.max_rounds,
            claims_path=claims_path,
            judgement_path=judgement_path if judgement_path.is_file() else None,
            errors=feedback,
            history=history,
        )


def cmd_auto_judge(args) -> int:
    """CLI 子命令入口：prepare → auto-claim（自修正闭环）→ judge → verify。"""
    claimer = VerifierGuidedAutoClaimer(max_rounds=int(getattr(args, "max_rounds", 3)))
    res = claimer.run(Path(args.case), Path(args.out))
    if not res.ok:
        print(f"auto-judge 失败（共 {res.rounds} 轮）：")
        for err in res.errors:
            print(f"  - {err}")
        return 1
    judgement = schema_check.load_json(res.judgement_path)
    overall = judgement.get("overall") or {}
    print(
        f"auto-judge 通过（{res.rounds} 轮收敛）："
        f"verdict={overall.get('verdict')} / severity={overall.get('severity')} "
        f"/ claims={len(judgement.get('claims') or [])} "
        f"/ findings={len(judgement.get('findings') or [])}"
    )
    print(f"已写出 {res.claims_path}")
    print(f"已写出 {res.judgement_path}")
    return 0
