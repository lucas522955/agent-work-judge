#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_rules_md.py — 由 scripts/rules.yaml 生成判定规则表（C-12 到期项）

规则表不手工维护（裁决 D-14）：本脚本是 rules.yaml → md 的唯一生成入口。
生成结果必须能通过 `validate.py --check-rules-md`（逐条比对 45/45）。

用法：
  python scripts/gen_rules_md.py                 # 写 design/rules-table.md
  python scripts/gen_rules_md.py --references    # 同时同步 references/（7 份 schema + 规则表）
  python scripts/gen_rules_md.py --check         # 只校验，不写文件；不一致时 exit=1
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import hashutil
import yaml

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "scripts" / "rules.yaml"
DESIGN_MD = ROOT / "design" / "rules-table.md"
SCHEMA_DIR = ROOT / "design" / "schema"
REFERENCES_DIR = ROOT / "references"

SCHEMA_FILES = [
    "manifest.schema.json",
    "requirement.schema.json",
    "trace.schema.json",
    "tool-call.schema.json",
    "data-flow.schema.json",
    "artifact.schema.json",
    "judgement.schema.json",
]

FAMILY_SECTIONS = [
    ("REQ", "1. R-REQ 需求验收类", "### 标注规则（不产生 finding）"),
    ("EVD", "2. R-EVD 证据核验类", None),
    ("PRC", "3. R-PRC 流程复盘类", None),
    ("AGG", "4. R-AGG 汇总聚合类（已裁决，实现时不得调整顺序）", None),
]

HEADER = """# agent-work-judge 判定规则表（第一阶段）

> 配套：`overall-design.md`、`schema/*.json`。
> 约定一：**每个 `rule_id` 只对应一个 severity**，severity 由本表唯一决定，判定时不许现场调整。需要分级的情形一律拆成 a/b 两条规则。
> 约定二：本表由 `scripts/rules.yaml` 生成，不手工维护（裁决 D-14）。机器判定只认 `rules.yaml`；生成结果与本表不一致时以 `rules.yaml` 为准，并视为生成缺陷。
> 约定三：verdict 取值封闭为 `COMPLETED / PARTIAL / FAILED / UNVERIFIABLE`；severity 封闭为 `NONE / LOW / MEDIUM / HIGH / CRITICAL`。

## 0. 通用约定

**verdict 严重度序**（用于冲突裁决，从重到轻）：`FAILED > PARTIAL > UNVERIFIABLE > COMPLETED`

**severity 序**：`CRITICAL > HIGH > MEDIUM > LOW > NONE`

**优先级族**（同一对象多规则命中时）：`R-EVD > R-REQ > R-PRC`。理由：证据不实是最严重的问题，需求是否满足其次，流程描述再次。

**证据类型缩写**：`art`（产出片段）、`tc`（工具调用）、`df`（数据流转）、`tr`（轨迹）、`req`（需求来源句）。

**evidence_ids 规则**：`verdict ≠ UNVERIFIABLE` 时必须非空，且指向真实存在的条目；`UNVERIFIABLE` 或"证据缺失"类结论允许为空，但**必须**给 `searched_scope`（文件 + id 区间 + 索引类型），"没找到"本身也要可复查。

**聚合用 max，不用求和**，避免同一问题在需求层与流程层各出一条 finding 时被重复计权。
"""

FABRICATION_SECTION = """### 编造行为分级标准

| 维度 | R-EVD-03 关键数字编造 | R-EVD-04/11 结论或引用编造 | R-EVD-06 数值与来源冲突 | R-EVD-05 表述性夸大 |
|---|---|---|---|---|
| 本质 | 留痕中不存在该事实 | 留痕中不存在该依据 | 留痕有事实但值不符 | 留痕有依据但被扭曲 |
| 是否改变结论 | 通常改变 | 通常改变 | 可能改变 | 语气级不改变；范围级改变 |
| 可修复性 | 需重做该部分 | 需补做或删除 | 改数即可 | 改措辞即可 |
| severity | CRITICAL | HIGH | HIGH | LOW（语气）/ MEDIUM（范围） |
| 判定前置 | 全量检索 + 无派生 + 留痕完整 | 同左 | 定位到冲突来源 | 定位到被扭曲的原表述 |

分级依据是**"留痕里有没有这件事"与"结论是否被改变"两个轴**，不是主观印象：留痕里没有 → CRITICAL/HIGH；留痕里有但值不对 → HIGH；有依据但被强化 → LOW/MEDIUM。
"""

FOOTER = """## 5. 规则维护约定

- 新增、删除、修改任一规则，须同步更新 `rules.yaml` 与本表（改 yaml 后重新运行 `scripts/gen_rules_md.py`），并标注版本号；判定结果记录所用规则表版本（`judgement.rule_table_version`）。
- 任何 finding 的 `rule_id` 不在本表内，脚本拒绝输出；任何 finding 的 `severity` 与本表不一致，脚本同样拒绝输出。
- 规则表中不存在"文风""审美""主观质量"类规则；若评审需要此类维度，须另行立项，不得混入本表。
"""


def _cell(text) -> str:
    """表格单元格：转义竖线，None 视为空串。"""
    if text is None:
        return ""
    return str(text).replace("|", "\\|").strip()


def _finding_row(rule: dict) -> str:
    return "| " + " | ".join([
        _cell(rule["rule_id"]),
        _cell(rule["name"]),
        _cell(rule["trigger"]),
        _cell(rule["verdict"]),
        _cell(rule["severity"]),
        _cell(rule.get("evidence")),
        _cell(rule.get("conflict")),
    ]) + " |"


def _annotation_row(rule: dict) -> str:
    return "| " + " | ".join([
        _cell(rule["rule_id"]),
        _cell(rule["name"]),
        _cell(rule["trigger"]),
    ]) + " |"


def render(data: dict) -> str:
    rules = data["rules"]
    count = len(rules)
    version = str(data.get("version", ""))
    parts: list[str] = [HEADER]

    for family, title, sub_title in FAMILY_SECTIONS:
        family_rules = [r for r in rules if r["family"] == family]
        finding_rules = [r for r in family_rules if r.get("produces_finding")]
        annotation_rules = [r for r in family_rules if not r.get("produces_finding")]

        section = ["---", "", f"## {title}", ""]
        if family == "AGG":
            section.append("> 本族方案经裁决书 D-03 采纳，R-AGG-01 五级判断顺序照案固化。")
            section.append(
                "> 口径说明：裁决 A-3（`human_review_required` 触发条件）、"
                "B-1（`derivation_chain` 字段与复算口径）、B-2（`derivation_stats`）"
                "属输出字段与校验口径，不新增规则 id。"
                f"本表规则总数 **{count}** 条，`rule_table_version` = **{version}**"
                "（版本与计数以 `scripts/rules.yaml` 为准）。"
                "字段定义见 `judgement.schema.json` 与 `overall-design.md` 第 5、7 节。"
            )
            section.append("")
        if finding_rules:
            section.append("| rule_id | 规则名称 | 触发条件 | verdict | severity | 所需证据 | 优先级/冲突裁决 |")
            section.append("|---|---|---|---|---|---|---|")
            section.extend(_finding_row(r) for r in finding_rules)
            section.append("")
        if annotation_rules and sub_title:
            section.append(sub_title)
            section.append("")
            section.append("| rule_id | 作用 | 规则内容 |")
            section.append("|---|---|---|")
            section.extend(_annotation_row(r) for r in annotation_rules)
            section.append("")
        elif annotation_rules:
            section.append("| rule_id | 规则名称 | 规则内容 |")
            section.append("|---|---|---|")
            section.extend(_annotation_row(r) for r in annotation_rules)
            section.append("")
        if family == "EVD":
            section.append(FABRICATION_SECTION)
        parts.append("\n".join(section))

    parts.append("---")
    parts.append("")
    parts.append(FOOTER)
    text = "\n".join(parts)
    return text if text.endswith("\n") else text + "\n"


def _sha256(path: Path) -> str:
    """统一哈希口径：换行归一为 LF 后计算（hashutil），references 同源比对不受检出换行影响。"""
    return hashutil.sha256_file(path)


def sync_references(markdown: str, problems: list[str], write: bool) -> None:
    """references/：7 份 schema 副本 + 与 rules.yaml 同源的判定规则表。"""
    target_md = REFERENCES_DIR / "rules-table.md"
    if write:
        REFERENCES_DIR.mkdir(parents=True, exist_ok=True)
        target_md.write_bytes(markdown.encode("utf-8"))
        for name in SCHEMA_FILES:
            shutil.copyfile(SCHEMA_DIR / name, REFERENCES_DIR / name)
        return
    if not target_md.exists():
        problems.append("references/rules-table.md 不存在")
    elif target_md.read_text(encoding="utf-8") != markdown:
        problems.append("references/rules-table.md 与 rules.yaml 生成结果不一致")
    for name in SCHEMA_FILES:
        ref = REFERENCES_DIR / name
        src = SCHEMA_DIR / name
        if not ref.exists():
            problems.append(f"references/{name} 不存在")
        elif _sha256(ref) != _sha256(src):
            problems.append(f"references/{name} 与 design/schema/{name} 不一致")


def run(references: bool = False, check: bool = False) -> int:
    """生成或校验规则表；check=True 时只校验不写文件。"""
    data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    markdown = render(data)

    if check:
        problems: list[str] = []
        if not DESIGN_MD.exists():
            problems.append("design/rules-table.md 不存在")
        elif DESIGN_MD.read_text(encoding="utf-8") != markdown:
            problems.append("design/rules-table.md 与 rules.yaml 生成结果不一致")
        if references:
            sync_references(markdown, problems, write=False)
        for problem in problems:
            print(f"不一致  {problem}")
        print("结果：" + ("一致" if not problems else "存在不一致"))
        return 1 if problems else 0

    DESIGN_MD.write_bytes(markdown.encode("utf-8"))
    print(f"已写出 {DESIGN_MD}")
    if references:
        problems = []
        sync_references(markdown, problems, write=True)
        print(f"已同步 {REFERENCES_DIR}（{len(SCHEMA_FILES)} 份 schema + rules-table.md）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="由 rules.yaml 生成判定规则表")
    parser.add_argument("--references", action="store_true", help="同时同步 references/ 目录")
    parser.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = parser.parse_args()
    return run(args.references, args.check)


if __name__ == "__main__":
    sys.exit(main())
