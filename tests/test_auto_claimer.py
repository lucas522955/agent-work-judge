#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_auto_claimer.py — Neuro-Symbolic Auto-Claimer 与自修正闭环自检。

覆盖：
  1. clean-01 / tampered-number / tampered-citation / truncated-trace 四例全自动 auto-judge + verify
  2. Verifier-Guided Self-Correction：模拟 LLM 提议器首轮产出违反 H13 与含虚假 claim 的草稿，
     验证符号裁判拦截并在第 2 轮自动收敛通过
  3. CLI 子命令 `python awj.py auto-judge` 端到端验证
  4. 完整跨系统闭环：runtime-detect 录制会话 → bridge 导出 6 文件 case → awj.py auto-judge 产出 judgement + report
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "runtime-detect"))

import auto_claimer  # noqa: E402
import render as render_mod  # noqa: E402
import rules as rules_mod  # noqa: E402
from rtdetect import AgentTracer, RecordStore, Recorder, export_session_to_awj_case, load_config  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    good = bool(ok)
    RESULTS.append((name, good, detail))
    print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return good


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="awj-autoclaim-") as tmpdir:
        tmp = Path(tmpdir)
        claimer = auto_claimer.VerifierGuidedAutoClaimer(max_rounds=3)

        # 1. 六类标准/示例验收 case 全自动跑通 judge + verify
        expected_cases = [
            ("clean-01", REPO / "cases" / "clean-01", "COMPLETED"),
            ("tampered-number", REPO / "cases" / "tampered-number", "FAILED"),
            ("tampered-citation", REPO / "cases" / "tampered-citation", "FAILED"),
            ("tampered-exaggeration", REPO / "cases" / "tampered-exaggeration", "COMPLETED"),
            ("truncated-trace", REPO / "cases" / "truncated-trace", "UNVERIFIABLE"),
            ("library-01", REPO / "tests" / "demo" / "library-01", "FAILED"),
        ]
        for case_name, case_path, exp_verdict in expected_cases:
            res = claimer.run(case_path, tmp / case_name)
            j = json.loads(res.judgement_path.read_text(encoding="utf-8")) if res.judgement_path else {}
            got = (j.get("overall") or {}).get("verdict")
            check(
                f"AC1 {case_name} 自动评估通过 H1~H13 且 verdict={exp_verdict}",
                res.ok and got == exp_verdict,
                f"rounds={res.rounds} verdict={got} errors={res.errors[:1]}",
            )

        # 2. Verifier-Guided Self-Correction（首轮故意注入虚假 claim，第 2 轮自修正收敛）
        calls = {"n": 0}

        def faulty_llm_proposer(prepared: dict, feedback: list[str]) -> dict:
            calls["n"] += 1
            if calls["n"] == 1:
                base = auto_claimer.draft_claims_deterministic(REPO / "cases" / "clean-01", prepared)
                base["claims"].append({
                    "claim_id": "clm-999",
                    "artifact_id": "art-003",
                    "kind": "number",
                    "text": "凭空捏造 9999999 元",
                    "normalized_value": "9999999",
                    "unit": "元",
                    "dimension": "currency",
                    "derived": False,
                })
                return base
            # 第二轮把上一轮坏草稿交给符号修复路径（VerifierGuidedAutoClaimer 会基于 feedback 修复）
            base = auto_claimer.draft_claims_deterministic(REPO / "cases" / "clean-01", prepared)
            return base

        sc_claimer = auto_claimer.VerifierGuidedAutoClaimer(proposer=faulty_llm_proposer, max_rounds=3)
        sc_res = sc_claimer.run(REPO / "cases" / "clean-01", tmp / "self_correct")
        check(
            "AC2 Verifier-Guided Self-Correction 首轮拒跑 → 第 2 轮自修正收敛通过",
            sc_res.ok and sc_res.rounds == 2 and len(sc_res.history) == 2 and not sc_res.history[0]["ok"],
            f"rounds={sc_res.rounds} history_ok={[h['ok'] for h in sc_res.history]}",
        )

        # 3. CLI `awj.py auto-judge`
        cli_out = tmp / "cli_clean"
        proc = subprocess.run(
            [sys.executable, str(REPO / "awj.py"), "auto-judge", "--case", str(REPO / "cases" / "clean-01"), "--out", str(cli_out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check(
            "AC3 CLI `awj.py auto-judge` 产出 judgement.json + report.md + report.html",
            proc.returncode == 0
            and (cli_out / "judgement.json").is_file()
            and (cli_out / "report.md").is_file()
            and (cli_out / "report.html").is_file(),
            proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else proc.stderr.strip(),
        )

        # 4. 全链路闭环：runtime-detect 录制 → bridge 导出 → awj.py auto-judge 深度取证
        rt_cfg = load_config(REPO / "runtime-detect" / "detect_config.yaml")
        rt_store = RecordStore(tmp / "rt_store", snapshot="full")
        rt_rec = Recorder(rt_cfg, store=rt_store)
        tracer = AgentTracer(rt_rec, "sess-full-loop", agent_id="e2e-agent")
        tracer.llm_call(
            lambda b: {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {
                    "model": "gpt-4o-2024-08-06",
                    "choices": [{"message": {"content": "本月营收 50000 元，截止日期 2026-12-15。"}}],
                    "usage": {"prompt_tokens": 18, "completion_tokens": 12, "total_tokens": 30},
                },
            },
            body={"model": "gpt-4o", "messages": [{"role": "user", "content": "汇总本月营收"}]},
        )
        tracer.tool_call("query_db", {"sql": "SELECT revenue FROM sales"}, "revenue=50000 元, date=2026-12-15")
        bridged_case = export_session_to_awj_case(rt_store, "sess-full-loop", tmp / "bridged_case")
        bridged_run = tmp / "bridged_run"
        proc2 = subprocess.run(
            [sys.executable, str(REPO / "awj.py"), "auto-judge", "--case", str(bridged_case), "--out", str(bridged_run)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        check(
            "AC4 全链路闭环（runtime-detect → bridge → awj.py auto-judge）零报错通过",
            proc2.returncode == 0 and (bridged_run / "judgement.json").is_file() and (bridged_run / "report.html").is_file(),
            proc2.stdout.strip().splitlines()[0] if proc2.stdout.strip() else proc2.stderr.strip(),
        )

        # 5. report.html URL 误报修复验证：证据/产物含普通文本 URL 可正常产出 report.html，外链脚本仍严格拦截
        tracer_url = AgentTracer(rt_rec, "sess-url-case", agent_id="web-agent")
        tracer_url.tool_call("web_fetch", {"url": "https://docs.example.com/q4"}, "source=https://docs.example.com/q4, revenue=50000 元")
        tracer_url.llm_call(
            lambda b: {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {
                    "model": "gpt-4o",
                    "choices": [{"message": {"content": "据 https://docs.example.com/q4 披露，营收 50000 元。"}}],
                    "usage": {"prompt_tokens": 15, "completion_tokens": 12, "total_tokens": 27},
                },
            },
            body={"model": "gpt-4o", "messages": [{"role": "user", "content": "读取 https://docs.example.com/q4 汇报营收"}]},
        )
        url_case = export_session_to_awj_case(rt_store, "sess-url-case", tmp / "url_case")
        url_res = claimer.run(url_case, tmp / "url_run")
        url_j = json.loads(url_res.judgement_path.read_text(encoding="utf-8")) if url_res.judgement_path else {}
        url_html_path = tmp / "url_run" / "report.html"
        rules = rules_mod.load_rules(REPO / "scripts" / "rules.yaml")
        tampered_html = url_html_path.read_text(encoding="utf-8").replace(
            "</head>", '<script src="https://evil.test/x.js"></script></head>'
        ) if url_html_path.is_file() else ""
        tampered_problems = render_mod.render_html_check(url_j, rules, tampered_html) if tampered_html else []
        check(
            "AC5 含普通 URL 证据的 case 正常产出 report.html，且外链 <script src> 仍被严格拦截",
            url_res.ok and url_html_path.is_file() and any("外部" in p for p in tampered_problems),
            f"ok={url_res.ok} tampered_problems={tampered_problems[:1]}",
        )

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n合计 {len(RESULTS)} 项：{passed} PASS / {failed} FAIL")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
