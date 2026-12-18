#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cli.py — agent-work-judge 统一入口（M3）

子命令：
  prepare      加载校验 + 建索引 + 候选召回，写 runs/<case_id>/prepared.json
  judge        回溯 + 判定 + 聚合 + 双闸门 + 落盘 judgement.json、report.md、report.html
  render       由已有 judgement.json 重新渲染 report.md 与 report.html（含渲染自检）
  verify       对已落盘的 judgement.json 独立复核（schema 校验 + validate.py 硬校验）
  rules-check  比对 rules.yaml 与 rules-table.md，并核对 schema 的 searched_scope 强制集
  gen-md       由 rules.yaml 生成 rules-table.md（--references 同步 references/，--check 只校验）
  ui           本机起 HTTP 服务浏览 runs 归档（仪表盘 + 详情页 + 证据抽屉实时溯源）

用法示例：
  python scripts/cli.py prepare --case cases/clean-01 --out runs/clean-01
  python scripts/cli.py judge   --case cases/clean-01 --out runs/clean-01 \\
                                --claims runs/clean-01/claims.json
  python scripts/cli.py verify  --case cases/clean-01 --judgement runs/clean-01/judgement.json
  python scripts/cli.py render  --judgement runs/clean-01/judgement.json --case cases/clean-01
  python scripts/cli.py ui      --runs runs
  python scripts/cli.py gen-md  --references

退出码：0=通过；1=拒绝（存在违规）；2=环境、用法或前置条件错误。
依赖：Python 标准库 + PyYAML（唯一第三方依赖）。ui 子命令只用标准库 http.server。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import evidence as evidence_mod
import pipeline
import render as render_mod
import rules as rules_mod
import schema_check
import validate as validate_mod

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "scripts" / "rules.yaml"
JUDGEMENT_SCHEMA = ROOT / "design" / "schema" / "judgement.schema.json"
DEFAULT_MD = ROOT / "design" / "rules-table.md"


def _rel(path: Path) -> str:
    """展示用路径：相对当前目录，失败则回退为 POSIX 绝对路径。"""
    try:
        return path.resolve().relative_to(Path.cwd()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def cmd_render(args) -> int:
    judgement_path = Path(args.judgement)
    if not judgement_path.exists():
        sys.stderr.write(f"环境错误：找不到 judgement 文件 {judgement_path}\n")
        return 2
    case_dir = Path(args.case) if args.case else None
    if case_dir is not None and not case_dir.is_dir():
        sys.stderr.write(f"环境错误：case 目录不存在 {case_dir}\n")
        return 2

    judgement = schema_check.load_json(judgement_path)
    rules = rules_mod.load_rules(RULES_PATH)

    schema_errors = schema_check.validate(judgement, schema_check.load_json(JUDGEMENT_SCHEMA))
    if schema_errors:
        print("拒绝：judgement 不符合 schema，不渲染 report.md 与 report.html")
        for err in schema_errors:
            print(f"  - {err}")
        return 1

    markdown = render_mod.render(judgement, rules)
    problems = render_mod.render_check(judgement, rules, markdown)
    if problems:
        print("拒绝：渲染自检未通过，不落盘 report.md")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    evidence_index = (
        evidence_mod.build_evidence_index(case_dir, evidence_mod.collect_evidence_ids(judgement))
        if case_dir is not None
        else None
    )
    html = render_mod.render_html(
        judgement,
        rules,
        evidence_index,
        judgement_path=_rel(judgement_path),
        case_dir=_rel(case_dir) if case_dir is not None else "",
    )
    html_problems = render_mod.render_html_check(judgement, rules, html)
    if html_problems:
        print("拒绝：report.html 渲染自检未通过，不落盘 report.html")
        for problem in html_problems:
            print(f"  - {problem}")
        return 1

    out_path = Path(args.out) if args.out else judgement_path.parent / "report.md"
    html_path = out_path.parent / "report.html"
    out_path.write_bytes(markdown.encode("utf-8"))
    html_path.write_bytes(html.encode("utf-8"))
    print(f"已写出 {out_path}")
    print(f"已写出 {html_path}")
    return 0


def cmd_verify(args) -> int:
    case_dir = Path(args.case)
    judgement_path = Path(args.judgement)
    if not case_dir.is_dir():
        sys.stderr.write(f"环境错误：case 目录不存在 {case_dir}\n")
        return 2
    if not judgement_path.exists():
        sys.stderr.write(f"环境错误：找不到 judgement 文件 {judgement_path}\n")
        return 2

    judgement = schema_check.load_json(judgement_path)
    rules = rules_mod.load_rules(RULES_PATH)

    schema_errors = schema_check.validate(judgement, schema_check.load_json(JUDGEMENT_SCHEMA))
    ids, present, case_errors = validate_mod.load_case(case_dir)
    hard_errors = list(case_errors)
    hard_errors.extend(validate_mod.validate_judgement(judgement, rules, ids, present, case_dir))

    problems = [f"[schema] {err}" for err in schema_errors] + \
               [f"[validate] {err}" for err in hard_errors]
    if problems:
        for problem in problems:
            print(f"REJECT  {problem}")
        print(f"结果：拒绝（{len(problems)} 项违规）")
        return 1

    overall = judgement.get("overall") or {}
    print(f"结果：通过（findings {len(judgement.get('findings') or [])} 条，"
          f"claims {len(judgement.get('claims') or [])} 条，"
          f"总体 {overall.get('verdict')} / {overall.get('severity')}）")
    return 0


def cmd_rules_check(args) -> int:
    problems = validate_mod.check_rules_md(RULES_PATH, Path(args.md), JUDGEMENT_SCHEMA)
    if problems:
        print("----")
        for problem in problems:
            print(f"不一致  {problem}")
        print(f"结果：拒绝（{len(problems)} 项不一致）")
        return 1
    print("结果：通过（rules.yaml 与 rules-table.md 逐条一致）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="agent-work-judge 统一入口")
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="加载校验 + 建索引 + 候选召回")
    prepare.add_argument("--case", required=True)
    prepare.add_argument("--out", required=True)

    judge = sub.add_parser("judge", help="回溯 + 判定 + 聚合 + 落盘 + 渲染")
    judge.add_argument("--case", required=True)
    judge.add_argument("--out", required=True)
    judge.add_argument("--claims", required=True, help="Agent 确认的 claims.json")

    auto_judge = sub.add_parser(
        "auto-judge",
        help="Neuro-Symbolic 自动评估：prepare → auto-claim（自修正）→ judge → verify",
    )
    auto_judge.add_argument("--case", required=True)
    auto_judge.add_argument("--out", required=True)
    auto_judge.add_argument("--max-rounds", type=int, default=3, help="符号自修正最大轮数，默认 3")

    render_cmd = sub.add_parser("render", help="由 judgement.json 重新渲染 report.md 与 report.html")
    render_cmd.add_argument("--judgement", required=True)
    render_cmd.add_argument("--out", help="输出路径，默认与 judgement.json 同目录")
    render_cmd.add_argument("--case", help="case 目录；提供后 report.html 内嵌证据原文")

    verify = sub.add_parser("verify", help="独立复核已落盘的 judgement.json")
    verify.add_argument("--case", required=True)
    verify.add_argument("--judgement", required=True)

    rules_check = sub.add_parser("rules-check", help="比对规则真源与规则表")
    rules_check.add_argument("--md", default=str(DEFAULT_MD))

    gen_md = sub.add_parser("gen-md", help="由 rules.yaml 生成判定规则表（可同步 references/）")
    gen_md.add_argument("--references", action="store_true", help="同时同步 references/ 目录")
    gen_md.add_argument("--check", action="store_true", help="只校验，不写文件")

    ui_cmd = sub.add_parser("ui", help="本机起 HTTP 服务浏览 runs 归档（仅本机 + 标准库）")
    ui_cmd.add_argument("--runs", nargs="+", required=True,
                        help="runs 根目录，可给多个；扫描深度 ≤3，按 case_id 去重")
    ui_cmd.add_argument("--port", type=int, default=8765)
    ui_cmd.add_argument("--case-root", default="cases", help="case 根目录，默认 cases")
    ui_cmd.add_argument("--host", default="127.0.0.1")

    live_ui_cmd = sub.add_parser("live-ui", help="本机起实时监测 Studio UI（同步展示运行中 Agent、算法指纹与一键 AWJ 审计）")
    live_ui_cmd.add_argument("--rt-runs", default="runtime-detect/runs", help="runtime-detect 落盘根目录")
    live_ui_cmd.add_argument("--port", type=int, default=8780)
    live_ui_cmd.add_argument("--host", default="127.0.0.1")

    args = parser.parse_args()
    try:
        if args.command == "prepare":
            return pipeline.cmd_prepare(args)
        if args.command == "judge":
            return pipeline.cmd_judge(args)
        if args.command == "auto-judge":
            import auto_claimer
            return auto_claimer.cmd_auto_judge(args)
        if args.command == "render":
            return cmd_render(args)
        if args.command == "verify":
            return cmd_verify(args)
        if args.command == "ui":
            import ui
            return ui.cmd_ui(args)
        if args.command == "live-ui":
            rt_root = str(ROOT / "runtime-detect")
            if rt_root not in sys.path:
                sys.path.insert(0, rt_root)
            from rtdetect.live_ui import serve_live_ui
            return serve_live_ui(args.rt_runs, host=args.host, port=args.port)
        if args.command == "gen-md":
            import gen_rules_md
            return gen_rules_md.run(args.references, args.check)
        return cmd_rules_check(args)
    except (pipeline.PipelineReject, rules_mod.RuleReject) as exc:
        print(f"拒跑：{exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
