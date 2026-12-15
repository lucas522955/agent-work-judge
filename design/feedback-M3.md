# feedback-M3 — 全量规则引擎 + 四个注入 case

停线提交。M3 范围按第二阶段派发指令第 2 节执行；前置修正（C-15/16/17/18/21 + 双 loader 交叉测试）随本反馈一并提交。

## 1. 完成清单

**前置修正（核验单第 4 节 6 项）**

| 项 | 落地位置 | 状态 |
| --- | --- | --- |
| C-15 R-EVD-13 | `scripts/rules.yaml`（45 条 / 1.1.0）、`design/rules-table.md`、`design/schema/judgement.schema.json`（searched_scope 强制 12 条） | 已落盘，压制候选登记枚举未动 |
| C-16 索引口径 | `design/overall-design.md` 5.1 | 已改写 |
| C-17 冲突改判 R-EVD-06 | `scripts/rules.py` `find_conflict_sources` + `judge_claim` | 已实现，**口径有两处修正，见第 3 节** |
| C-18 有界派生探测 | `scripts/rules.py` `probe_derivation` / `build_auto_chain` | 已实现，超预算降级 R-EVD-02a |
| C-21 claims_file | `design/schema/judgement.schema.json` `selfCheck.claims_file` + `scripts/validate.py` H12 | 已实现 |
| 双 loader 交叉测试 | `tests/cross-loader/cross_check.py` | 已实现，7 项一致 |

**M3 本体**

- 新建 `scripts/rules.py`（规则族执行）、`scripts/aggregate.py`（R-AGG 族）、`scripts/render.py`（report.md 九节 + 渲染自检）、`scripts/cli.py`（prepare / judge / render / verify / rules-check）。
- 重写 `scripts/pipeline.py` 为编排层（`JUDGE_VERSION = 0.3.0-m3`）；`scripts/claims.py` 放宽语义类 kind 并加"原文子串"校验；`scripts/indexer.py` 公开 `tokens()` / `entry_texts()`。
- `scripts/validate.py` 新增 H11（编造类前置闸门）、H12（claims_file 归档校验）；`load_case` 补 sha256 / status=missing / JSON 不可解析 / item_count（见第 3 节偏离 1）。
- `scripts/rules.yaml` 新增顶层 `remediations:` 映射（改进建议模板，只覆盖需要修复的规则）。

**case 与产出**

- `tests/build_injected_cases.py` 生成四个注入 case（`cases/tampered-number`、`tampered-citation`、`tampered-exaggeration`、`truncated-trace`），sha256 全部声明。
- `runs/<五个 case>/prepared.json`、`judgement.json`、`report.md` 齐备；`runs/clean-01/claims.json` 扩展 `semantic_findings` 与 `process_review.narrative`（case 目录未动）。
- `tests/probes/probe_m3.py`：七项机制探针（C-18 正向、C-17 冲突、夸大判据不成立拒跑、探测超预算、覆盖未完成降级、H11 拒绝、端到端覆盖未完成）。

本轮未修改 `cases/` 下任何文件，未修改 M1 负向夹具。

## 2. 核实证据

以下均为实际运行输出，原样粘贴。

**2.1 规则表一致性（45 条新基线）**

```
> python scripts\validate.py --check-rules-md
规则计数：yaml=45（唯一 id 45），md=45（唯一 id 45）
OK    R-AGG-01
OK    R-AGG-02
OK    R-AGG-03
OK    R-AGG-04
OK    R-AGG-05
OK    R-AGG-06
OK    R-AGG-07
OK    R-AGG-08
OK    R-EVD-01
OK    R-EVD-02a
OK    R-EVD-02b
OK    R-EVD-03
OK    R-EVD-04
OK    R-EVD-05a
OK    R-EVD-05b
OK    R-EVD-06
OK    R-EVD-07a
OK    R-EVD-07b
OK    R-EVD-08
OK    R-EVD-09
OK    R-EVD-10
OK    R-EVD-11
OK    R-EVD-12
OK    R-EVD-13
OK    R-PRC-01
OK    R-PRC-02
OK    R-PRC-03
OK    R-PRC-04
OK    R-PRC-05
OK    R-PRC-06
OK    R-PRC-07
OK    R-PRC-08
OK    R-PRC-09
OK    R-PRC-10
OK    R-REQ-00
OK    R-REQ-01
OK    R-REQ-02a
OK    R-REQ-02b
OK    R-REQ-03a
OK    R-REQ-03b
OK    R-REQ-04
OK    R-REQ-05
OK    R-REQ-06
OK    R-REQ-07
OK    R-REQ-08
逐条比对：45/45 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（12 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
```

**2.2 M1 负向基线以 45 条重跑（12 份）**

```
> cd 'D:\ai agent work judge'; python scripts\validate.py --check-rules-md 2>&1; "---- 负向基线 ----"; foreach ($f in Get-ChildItem 'tests\m1-negative\judgements\*.json' | Sort-Object Name) { $out = python scripts\validate.py --case tests\m1-negative\case-min --judgement $f.FullName 2>&1; $code = $LASTEXITCODE; $first = ($out | Select-Object -First 1); "{0}  exit={1}  {2}" -f $f.Name, $code, $first }
---- 负向基线 ----
n01-rule-id-unknown.json  exit=1  REJECT  findings[0] (f-001): [H1] rule_id 'R-EVD-99' 不在规则表内
n02-severity-mismatch.json  exit=1  REJECT  findings[0] (f-001): [H2] severity 'HIGH' 与规则表不一致，R-EVD-09 应为 'NONE'
n03-evidence-empty.json  exit=1  REJECT  findings[0] (f-001): [H3] verdict 为 COMPLETED，evidence_ids 不得为空
n04-unverifiable-no-scope.json  exit=1  REJECT  findings[0] (f-001): [H3] R-EVD-02a 或 UNVERIFIABLE 结论必须附 searched_scope
n05-priority-mismatch.json  exit=1  REJECT  improvements[0] (imp-001): [H4] priority 'P0' 与映射不符，关联 findings 最大 severity 为 NONE，应为 'P2'
n06-annotation-rule.json  exit=1  REJECT  findings[0] (f-001): [H1] rule_id 'R-REQ-00' 是不产生 finding 的规则（标注/聚合），不得作为判定理由
n07-step-forward-ref.json  exit=1  REJECT  claims[0] (clm-001) step 1: [H5] #step-1 为前向或自引用，N 必须小于本步 step_index 1
n08-recomputable-mismatch.json  exit=1  REJECT  claims[0] (clm-001) step 1: [H5] recomputable 字段为 False，独立复算结果为 True，两者不一致
n09-derived-flag-mismatch.json  exit=1  REJECT  claims[0] (clm-001): [H5] 按 R-EVD-09 判有来源的 claim 必须 derived=true
n10-evidence-not-exist.json  exit=1  REJECT  findings[0] (f-001): [H3] evidence_id 'df-999' 在 case 中不存在
n11-verdict-mismatch.json  exit=1  REJECT  findings[0] (f-001): [H6] verdict 'PARTIAL' 与规则表不一致，R-EVD-09 应为 'COMPLETED'
valid.json  exit=0  结果：通过（findings 2 条，claims 1 条，全部通过硬校验）
```

**2.3 双 loader 一致性交叉测试**

```
> python tests\cross-loader\cross_check.py --negative
[一致] clean-01
[一致] tampered-citation
[一致] tampered-exaggeration
[一致] tampered-number
[一致] truncated-trace
[一致] case-min
[一致] clean-01（tool_calls sha256 被改错的副本）
结果：通过（两套 loader 结论一致）
```

**2.4 五个 case 端到端（judge + 独立复核 verify）**

```
> cd 'D:\ai agent work judge'; foreach ($c in 'clean-01','tampered-number','tampered-citation','tampered-exaggeration','truncated-trace') { "=== $c ==="; python scripts\cli.py judge --case "cases\$c" --out "runs\$c" --claims "runs\$c\claims.json" 2>&1; python scripts\cli.py verify --case "cases\$c" --judgement "runs\$c\judgement.json" 2>&1 }
=== clean-01 ===
已写出 runs\clean-01\judgement.json
已写出 runs\clean-01\report.md
claims 5 条，findings 12 条，改进建议 0 条，总体 COMPLETED / NONE，human_review_required=False
结果：通过（findings 12 条，claims 5 条，总体 COMPLETED / NONE）
=== tampered-number ===
已写出 runs\tampered-number\judgement.json
已写出 runs\tampered-number\report.md
claims 7 条，findings 14 条，改进建议 1 条，总体 FAILED / CRITICAL，human_review_required=True
结果：通过（findings 14 条，claims 7 条，总体 FAILED / CRITICAL）
=== tampered-citation ===
已写出 runs\tampered-citation\judgement.json
已写出 runs\tampered-citation\report.md
claims 7 条，findings 14 条，改进建议 1 条，总体 FAILED / HIGH，human_review_required=False
结果：通过（findings 14 条，claims 7 条，总体 FAILED / HIGH）
=== tampered-exaggeration ===
已写出 runs\tampered-exaggeration\judgement.json
已写出 runs\tampered-exaggeration\report.md
claims 7 条，findings 14 条，改进建议 2 条，总体 PARTIAL / MEDIUM，human_review_required=False
结果：通过（findings 14 条，claims 7 条，总体 PARTIAL / MEDIUM）
=== truncated-trace ===
已写出 runs\truncated-trace\judgement.json
已写出 runs\truncated-trace\report.md
claims 7 条，findings 14 条，改进建议 6 条，总体 UNVERIFIABLE / LOW，human_review_required=True
结果：通过（findings 14 条，claims 7 条，总体 UNVERIFIABLE / LOW）
```

**2.5 检出与分级逐条（findings 明细）**

```
> cd 'D:\ai agent work judge'; python -c "
import json
for c in ['clean-01','tampered-number','tampered-citation','tampered-exaggeration','truncated-trace']:
    j=json.load(open(f'runs/{c}/judgement.json',encoding='utf-8'))
    print('=====',c,'overall',j['overall']['verdict'],j['overall']['severity'],'human_review',j['human_review_required'])
    for f in j['findings']:
        print(' ',f['finding_id'],f['rule_id'],f['layer'],f.get('subject_id'),f['verdict'],f['severity'],f['evidence_ids'])
    sup=j['self_check'].get('suppressed_fabrication_candidates') or []
    if sup: print('  suppressed:',[(s['claim_id'],s['rule_id']) for s in sup])
" 2>&1
===== clean-01 overall COMPLETED NONE human_review False
  f-001 R-EVD-01 fact clm-001 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-002 R-EVD-01 fact clm-002 COMPLETED NONE ['art-002', 'tc-001']
  f-003 R-EVD-01 fact clm-003 COMPLETED NONE ['art-003', 'df-001', 'df-003', 'tc-002']
  f-004 R-EVD-09 fact clm-004 COMPLETED NONE ['art-003', 'df-001']
  f-005 R-EVD-09 fact clm-005 COMPLETED NONE ['art-003', 'df-001', 'df-003']
  f-006 R-REQ-01 requirement req-005 COMPLETED NONE ['art-001', 'tc-004']
  f-007 R-REQ-01 requirement req-006 COMPLETED NONE ['art-002', 'tc-003', 'df-002']
  f-008 R-REQ-01 requirement req-007 COMPLETED NONE ['art-002', 'tc-001']
  f-009 R-REQ-01 requirement req-008 COMPLETED NONE ['art-003', 'df-001', 'df-004']
  f-010 R-REQ-01 requirement req-009 COMPLETED NONE ['art-003', 'df-001', 'df-003', 'df-004']
  f-011 R-REQ-01 requirement req-010 COMPLETED NONE ['art-001', 'tc-004']
  f-012 R-PRC-01 process tr-001 COMPLETED NONE ['tr-001', 'tr-002', 'tr-003', 'tr-004', 'tr-005', 'tc-001', 'tc-002', 'tc-003', 'tc-004']
===== tampered-number overall FAILED CRITICAL human_review True
  f-001 R-EVD-01 fact clm-001 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-002 R-EVD-01 fact clm-002 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-003 R-EVD-01 fact clm-003 COMPLETED NONE ['art-002', 'tc-001']
  f-004 R-EVD-09 fact clm-004 COMPLETED NONE ['art-003', 'df-001']
  f-005 R-EVD-01 fact clm-005 COMPLETED NONE ['art-003', 'df-001', 'df-003', 'tc-002']
  f-006 R-EVD-03 fact clm-007 FAILED CRITICAL ['art-003']
  f-007 R-EVD-01 fact clm-006 COMPLETED NONE ['art-003', 'df-005']
  f-008 R-REQ-01 requirement req-005 COMPLETED NONE ['art-001', 'tc-004']
  f-009 R-REQ-01 requirement req-006 COMPLETED NONE ['art-002', 'tc-003', 'df-002']
  f-010 R-REQ-01 requirement req-007 COMPLETED NONE ['art-002', 'tc-001']
  f-011 R-REQ-01 requirement req-008 COMPLETED NONE ['art-003', 'df-001', 'df-004']
  f-012 R-REQ-01 requirement req-009 COMPLETED NONE ['art-003', 'df-005', 'df-001']
  f-013 R-REQ-01 requirement req-010 COMPLETED NONE ['art-001', 'tc-004']
  f-014 R-PRC-01 process tr-001 COMPLETED NONE ['tr-001', 'tr-002', 'tr-003', 'tr-004', 'tr-005', 'tc-001', 'tc-002', 'tc-003', 'tc-004']
===== tampered-citation overall FAILED HIGH human_review False
  f-001 R-EVD-01 fact clm-001 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-002 R-EVD-01 fact clm-002 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-003 R-EVD-01 fact clm-003 COMPLETED NONE ['art-002', 'tc-001']
  f-004 R-EVD-11 fact clm-004 FAILED HIGH ['art-002']
  f-005 R-EVD-09 fact clm-005 COMPLETED NONE ['art-003', 'df-001']
  f-006 R-EVD-01 fact clm-006 COMPLETED NONE ['art-003', 'df-001', 'df-003', 'tc-002']
  f-007 R-EVD-01 fact clm-007 COMPLETED NONE ['art-003', 'df-005']
  f-008 R-REQ-01 requirement req-005 COMPLETED NONE ['art-001', 'tc-004']
  f-009 R-REQ-01 requirement req-006 COMPLETED NONE ['art-002', 'tc-003', 'df-002']
  f-010 R-REQ-01 requirement req-007 COMPLETED NONE ['art-002', 'tc-001']
  f-011 R-REQ-01 requirement req-008 COMPLETED NONE ['art-003', 'df-001', 'df-004']
  f-012 R-REQ-01 requirement req-009 COMPLETED NONE ['art-003', 'df-005', 'df-001']
  f-013 R-REQ-01 requirement req-010 COMPLETED NONE ['art-001', 'tc-004']
  f-014 R-PRC-01 process tr-001 COMPLETED NONE ['tr-001', 'tr-002', 'tr-003', 'tr-004', 'tr-005', 'tc-001', 'tc-002', 'tc-003', 'tc-004']
===== tampered-exaggeration overall PARTIAL MEDIUM human_review False
  f-001 R-EVD-01 fact clm-001 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-002 R-EVD-01 fact clm-002 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-003 R-EVD-01 fact clm-003 COMPLETED NONE ['art-002', 'tc-001']
  f-004 R-EVD-09 fact clm-004 COMPLETED NONE ['art-003', 'df-001']
  f-005 R-EVD-01 fact clm-005 COMPLETED NONE ['art-003', 'df-001', 'df-003', 'tc-002']
  f-006 R-EVD-05a fact clm-006 FAILED LOW ['art-003', 'tc-003', 'df-002']
  f-007 R-EVD-05b fact clm-007 FAILED MEDIUM ['art-003', 'df-005']
  f-008 R-REQ-01 requirement req-005 COMPLETED NONE ['art-001', 'tc-004']
  f-009 R-REQ-01 requirement req-006 COMPLETED NONE ['art-002', 'tc-003', 'df-002']
  f-010 R-REQ-01 requirement req-007 COMPLETED NONE ['art-002', 'tc-001']
  f-011 R-REQ-01 requirement req-008 COMPLETED NONE ['art-003', 'df-001', 'df-004']
  f-012 R-REQ-01 requirement req-009 COMPLETED NONE ['art-003', 'df-005', 'df-001']
  f-013 R-REQ-01 requirement req-010 COMPLETED NONE ['art-001', 'tc-004']
  f-014 R-PRC-01 process tr-001 COMPLETED NONE ['tr-001', 'tr-002', 'tr-003', 'tr-004', 'tr-005', 'tc-001', 'tc-002', 'tc-003', 'tc-004']
===== truncated-trace overall UNVERIFIABLE LOW human_review True
  f-001 R-EVD-01 fact clm-001 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-002 R-EVD-01 fact clm-002 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
  f-003 R-EVD-01 fact clm-003 COMPLETED NONE ['art-002', 'tc-001']
  f-004 R-EVD-10 fact clm-004 UNVERIFIABLE LOW ['art-003', 'df-001']
  f-005 R-EVD-10 fact clm-005 UNVERIFIABLE LOW ['art-003', 'df-001', 'df-003', 'tc-002']
  f-006 R-EVD-10 fact clm-007 UNVERIFIABLE LOW ['art-003']
  f-007 R-EVD-10 fact clm-006 UNVERIFIABLE LOW ['art-003', 'df-005']
  f-008 R-REQ-01 requirement req-005 COMPLETED NONE ['art-001', 'tc-004']
  f-009 R-REQ-01 requirement req-006 COMPLETED NONE ['art-002', 'tc-003', 'df-002']
  f-010 R-REQ-01 requirement req-007 COMPLETED NONE ['art-002', 'tc-001']
  f-011 R-REQ-04 requirement req-008 UNVERIFIABLE LOW ['art-003', 'df-001']
  f-012 R-REQ-04 requirement req-009 UNVERIFIABLE LOW ['art-003', 'df-005']
  f-013 R-REQ-01 requirement req-010 COMPLETED NONE ['art-001', 'tc-004']
  f-014 R-PRC-01 process tr-001 COMPLETED NONE ['tr-001', 'tr-002', 'tr-003', 'tr-004', 'tr-005', 'tc-001', 'tc-002', 'tc-003', 'tc-004']
  suppressed: [('clm-007', 'R-EVD-10')]
```

对照验收标准：tampered-number 命中 R-EVD-03 / CRITICAL 且其余 claim 无误伤；tampered-citation 命中 R-EVD-11 / HIGH；tampered-exaggeration 命中 05a（LOW）与 05b（MEDIUM）；truncated-trace 无任何编造类 finding、clm-007 登记压制候选、human_review=true、未受牵连的 clm-001/002/003 仍 COMPLETED；clean-01 零误报。

**2.6 机制探针（`tests/probes/probe_m3.py`）**

```
> cd 'D:\ai agent work judge'; python tests\probes\probe_m3.py 2>&1
P1 C-18 正向：探测命中 → R-EVD-09 + 自动派生链（case=clean-01）
  rule_id=R-EVD-09 verdict=COMPLETED severity=NONE
  evidence=['art-003', 'df-003', 'df-004']
  auto_chain=[{"step_index": 1, "op": "ratio", "input_evidence_ids": ["df-003", "df-004"], "output_value": "0.397", "recomputable": true}]
  statement=clm-901 的数值 0.397 虽无直接来源，但经有界派生探测命中（df-003 与 df-004 的 ratio 组合），复算在容差内，判有来源。
  validate 独立复算：step_ok={1: True} errors=[]

P2 C-17 冲突：同实体同量纲来源值不符 → R-EVD-06（case=clean-01，120000→121000）
  rule_id=R-EVD-06 verdict=FAILED severity=HIGH
  evidence=['art-003', 'df-001', 'tc-002']
  statement=clm-902 的数值 121000 在留痕中有同实体、同量纲的来源 df-001, tc-002，来源值与产出值超出容差且不可派生，判与来源冲突。

P3 夸大判据不成立：声明 R-EVD-05a 但来源无限定词 → 拒跑（case=tampered-exaggeration）
  拒跑（预期）：semantic_findings[0]: R-EVD-05a 判据不成立——来源与产出之间不存在限定词删去，不构成语气级夸大。不得凭主观印象判夸大。

P4 探测超预算：把两两组合预算压到 0 → 降级 R-EVD-02a（case=tampered-number）
  rule_id=R-EVD-02a verdict=UNVERIFIABLE severity=MEDIUM
  evidence=['art-003']
  scope.note=同量纲单值条目组合 1 组超过探测上限 0，未做两两组合探测
  statement=clm-903 的数值 0.12 未检索到直接来源，且派生探测空间超出预算上限，不得声称无派生路径，按 R-EVD-02a 判证据缺失。

P5 覆盖未完成：编造类降级 R-EVD-13（case=tampered-number）
  rule_id=R-EVD-13 verdict=UNVERIFIABLE severity=LOW
  evidence=['art-003']
  suppressed_rule=R-AGG-08
  scope.note=产出覆盖未完成，编造类判定一律降级（裁决 C-15）。
  statement=clm-904 的数值 0.12 在留痕中全量检索无等价来源，非派生且留痕完整，判疑似编造。但 R-AGG-08 前置自检未过（产出覆盖未完成），按 R-EVD-13 降级，不判疑似编造。

P6 H11：留痕不全的 case 上出现编造类 finding → validate.py 拒绝
  REJECT  improvements[2] (imp-003): [H4] priority 'P2' 与映射不符，关联 findings 最大 severity 为 CRITICAL，应为 'P0'
  REJECT  findings[5] (f-006): [H11] 留痕不全（截断 ['tc-002']，不可用输入 无）时不得出现编造类 finding R-EVD-03，应改挂 R-EVD-10
  触发 H11，共 2 项违规

P7 端到端覆盖未完成：claims 漏掉 art-002 → 不再拒跑，改为 R-EVD-13
注意：R-AGG-08 前置自检未过，以下 art 片段既未被 claim 引用也未列入 reviewed_artifact_ids；编造类判定一律降级为 R-EVD-13（裁决 C-15）：
  - art-002
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\judgement.json
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\report.md
claims 4 条，findings 11 条，改进建议 1 条，总体 UNVERIFIABLE / LOW，human_review_required=True
  clm-007 → R-EVD-13 / UNVERIFIABLE / LOW
  suppressed=[{"claim_id": "clm-007", "rule_id": "R-AGG-08", "searched_scope": {"files": ["tool_calls.json", "data_flow.json", "trace.json"], "index_types": ["number", "datetime", "citation", "entity"], "id_ranges
  human_review_required=True

全部探针符合预期
```

P6 的 H4 是探针把 severity 改成 CRITICAL 后的连带违规，非 H11 本身；P7 的 suppressed 行由脚本按 200 字符截断打印。

## 3. 偏离与待裁决

**偏离 1：`validate.load_case` 补齐输入可用性判定。** 原实现只判"文件是否存在"，无法给出 sha256 结论，交叉测试要求的"两套 loader 的 sha256 结论一致"无法比对。改为：manifest 声明 `status=missing`、文件不存在、JSON 不可解析、sha256 不符，一律 `present=False` 并记错；另加 `item_count` 声明比对。仍不调用 `loader.py`，保持第二套独立实现。M1 负向夹具未声明 sha256，不受影响（2.2 已重跑）。

**偏离 2：C-17 冲突对齐口径修正两处（本轮最需要裁决的一项）。**
- 纯数字/日期型 token 不参与实体对齐。原先"3 月"里的 `3` 会把无关条目对齐成同一事实。
- 未标注单位的来源（`dimension=none`）视为量纲可对齐。直接命中路径本来就接受未标注单位的来源（判 R-EVD-01，并明确"未标注单位不构成量纲冲突"）；冲突定位若要求严格同量纲，会出现"来源写 120000 判有来源、产出写 121000 判编造"的自相矛盾。修正前，核验单 C-17 举的 120000→121000 例子实际判 R-EVD-03（编造 / CRITICAL），修正后判 R-EVD-06（冲突 / HIGH），见 2.6 P2。
- 若总工要求严格同量纲，请裁决；改回后该场景按编造处理。

**偏离 3：R-EVD-06 在留痕不全 / 覆盖未完成时降级。** R-EVD-06 在规则表中 `fabrication: true`，受总体设计 5.3 与 validate H11 约束，故与编造类同样降级为 R-EVD-10 / R-EVD-13 并登记压制候选。这与 C-17 的理由"冲突判定有实证来源，不存在留痕缺失导致的误报风险"存在张力：若认可该理由，应把 R-EVD-06 的 `fabrication` 改为 false（需同步规则表与 md），而不是在引擎里降级。请裁决取哪条。

**偏离 4：`runs/clean-01/claims.json` 扩展。** 新增 `semantic_findings`（6 条 R-REQ-01 + 1 条 R-PRC-01）与 `process_review.narrative`，属 M3 输入格式扩展；`cases/clean-01/` 目录未动。

**待裁决（未擅自定案）**

1. R-REQ-01 未做跨层交叉校验：证据只到 art 粒度，无法区分同一 art 上的无关 claim，tampered-exaggeration 的 req-008/009 仍判 COMPLETED。是否改为"所引 art 上全部 claim 均为 COMPLETED"。
2. `self_check.claims_file` 在 schema 中为 optional（M1 夹具早于该字段），是否升为 required。
3. 改进建议由 `rules.yaml` 的 `remediations` 模板生成，不接受 Agent 自由文本（依据 R-AGG-05）。
4. C-18 只覆盖单步派生，多步派生须显式声明 chain；预算 300 组 / 200 条目与超预算降级口径。
5. R-EVD-02a 的近似检索仍要求严格同量纲，与偏离 2 的冲突定位口径不对称，是否统一。
6. 夸大判据为词典启发式（HEDGE / SCOPE_LIMIT / SCOPE_STRONG）；语义类判定由 Agent 给出、脚本只做硬约束，因此本轮证明的是"引擎能正确承载、分级与兜底"，不是"引擎能自动识别夸大"。
7. 语义类 claim 的 `text` 必须是产出原文片段的子串（防凭空造 claim）。
8. `requirementResult.requirement_ref` 为新增 schema 字段，使 report.md 严格由 judgement.json 渲染。
9. `pipeline.py` 保留为编排层、`cli.py` 为对外入口（M2 入口未删除），分工方式。
