#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_rules_md.py — 由 detect_config.yaml 生成规则表 md（单一真源）。

用法（在 runtime-detect/ 目录下）：
    python -m rtdetect.gen_rules_md              # 生成 rules-table.md
    python -m rtdetect.gen_rules_md --check      # 同源校验，不一致 → exit 1
    python -m rtdetect.gen_rules_md --output X   # 指定输出路径
"""
from __future__ import annotations

import sys
from pathlib import Path

from .config import CATEGORIES, DEFAULT_PATH, LEVELS, Config, load_config

DEFAULT_OUTPUT = DEFAULT_PATH.parent / "rules-table.md"


def _render_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _threshold_cell(threshold: dict) -> str:
    if not threshold:
        return "—"
    return ", ".join(f"{key}={_render_value(value)}" for key, value in threshold.items())


def render(config: Config) -> str:
    lines = [
        "# 运行时检测规则表",
        "",
        "> 本文件由 `detect_config.yaml` 生成，**勿手改**。",
        "> 生成：`python -m rtdetect.gen_rules_md`；同源校验：`python -m rtdetect.gen_rules_md --check`",
        "",
        f"- 配置版本：{config.raw.get('version')}",
        f"- 规则条数：{len(config.rules)}",
        f"- level 词表：{' / '.join(LEVELS)}",
        f"- category 词表：{' / '.join(CATEGORIES)}",
        "",
        "| rule_id | category | level | 阈值 | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rule in config.rules.values():
        lines.append(
            f"| {rule.rule_id} | {rule.category} | {rule.level} | {_threshold_cell(rule.threshold)} | {rule.desc} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in args
    output = DEFAULT_OUTPUT
    if "--output" in args:
        output = Path(args[args.index("--output") + 1])

    text = render(load_config())
    if check:
        if not output.is_file():
            print(f"[FAIL] 缺少规则表文件：{output}")
            return 1
        if output.read_text(encoding="utf-8") != text:
            print(f"[FAIL] 规则表与 detect_config.yaml 不同源：{output}")
            return 1
        print(f"[PASS] 规则表同源：{output}")
        return 0

    output.write_bytes(text.encode("utf-8"))
    print(f"已生成 {output}（{len(text.encode('utf-8'))} 字节）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
