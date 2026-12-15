# M2 反馈（分阶段实现：loader / ids / normalize / indexer / claims / requirements + 最小流水线 + C-09 校验器）

## 一、完成清单

新增脚本（`scripts\`）：

| 文件 | 职责 |
|---|---|
| `schema_check.py` | C-09 轻量 schema 校验器：关键字扫描清单、支持性拒跑守卫、校验、示例与负向自测 |
| `ids.py` | 输入 id 规范、唯一性、引用完整性、端点 kind↔前缀一致性 |
| `loader.py` | case 加载与输入校验：manifest 强校验、sha256 强校验、schema 校验、条目数、id、引用、截断登记 |
| `normalize.py` | 数值/单位/日期/引用归一化；派生运算（单位一致才允许）；半末位容差 |
| `indexer.py` | 四类倒排索引（number / entity / datetime / citation）与检索、统计、searched_scope 生成 |
| `claims.py` | 关键事实候选召回、覆盖自检（R-AGG-08 前置）、claims 清单结构校验、claim↔产出片段一致性校验 |
| `requirements.py` | 来源句覆盖、隐式派生合法性、派生统计、来源句可定位性 |
| `pipeline.py` | 最小流水线：`prepare`（召回候选）与 `judge`（回溯→判定→聚合→双闸门→落盘） |

改动脚本：

- `validate.py`：取数与派生运算迁移到 `normalize.py`（C-10）；派生链复算抽为可复用函数 `recompute_chain`（新增 `check_field` 参数）；import 守卫补可读错误与安装提示（C-11）。

新增 case 与产出：

- `cases\clean-01\`（六个文件，manifest 声明 sha256 并通过强校验）
- `runs\clean-01\prepared.json`、`runs\clean-01\claims.json`、`runs\clean-01\judgement.json`

C-11 / C-12 状态：import 守卫已含安装提示；`--check-rules-md` 本轮已跑（见证据六），生成器仍留 M4。

## 二、核实证据

以下均为本机实际运行的命令与原样输出。

### 证据一：C-09 要求①，关键字扫描清单

```
python scripts\schema_check.py --scan
扫描 schema 文件数：7
实际用到的关键字清单（按字母序，次数为跨文件累计）：
  $defs                      7  [定义集]
  $id                        7  [元信息]
  $ref                      46  [本地引用]
  $schema                    7  [元信息]
  additionalProperties      41  [额外属性]
  allOf                      6  [组合]
  anyOf                      2  [组合]
  const                     17  [常量]
  default                    3  [注释]
  description              235  [注释]
  enum                      24  [枚举]
  examples                   7  [注释]
  format                     6  [格式]
  if                        11  [条件]
  items                     38  [数组元素]
  minItems                  18  [数组长度]
  minLength                 14  [字符串长度]
  minimum                   18  [数值下界]
  not                        3  [组合]
  oneOf                      1  [组合]
  pattern                   48  [正则]
  properties                56  [属性集]
  required                  57  [必填]
  then                      11  [条件]
  title                      7  [注释]
  type                     257  [类型]
  uniqueItems               17  [数组去重]
关键字总数：27
支持性检查：全部 27 个关键字均已实现
exit=0
```

### 证据二：C-09 要求②③，自测

```
python scripts\schema_check.py --selftest
== 自测一：7 份 schema 附带示例必须全过 ==
OK    artifact.schema.json 示例[0]
OK    data-flow.schema.json 示例[0]
OK    judgement.schema.json 示例[0]
OK    manifest.schema.json 示例[0]
OK    requirement.schema.json 示例[0]
OK    tool-call.schema.json 示例[0]
OK    trace.schema.json 示例[0]
== 自测二：M1 负向变体中属 schema 层可拦的必须被拒 ==
PASS  n01-rule-id-unknown.json
PASS  n02-severity-mismatch.json
REJECT n03-evidence-empty.json: $.findings[0].evidence_ids: 数组长度 0 小于 minItems 1
REJECT n04-unverifiable-no-scope.json: $.findings[0]: 缺少必填字段 searched_scope
PASS  n05-priority-mismatch.json
PASS  n06-annotation-rule.json
PASS  n07-step-forward-ref.json
PASS  n08-recomputable-mismatch.json
PASS  n09-derived-flag-mismatch.json
PASS  n10-evidence-not-exist.json
PASS  n11-verdict-mismatch.json
PASS  valid.json
== 自测三：清单外关键字必须拒跑 ==
OK    拒跑生效：$: 未实现的关键字 ['dependentRequired']…
自测全部通过
exit=0
```

说明：11 条负向变体中只有 n03、n04 属 schema 层可拦（证据非空、UNVERIFIABLE 必带 searched_scope），其余 9 条是规则表/语义层约束，由 `validate.py` 的 H1/H2/H3/H4/H5/H6 拦截（见证据七）。

### 证据三：clean-01 端到端

```
python scripts\pipeline.py prepare --case cases\clean-01 --out runs\clean-01
已写出 D:\ai agent work judge\runs\clean-01\prepared.json
候选关键事实 5 条，索引条目 13 个
python scripts\pipeline.py judge --case cases\clean-01 --out runs\clean-01 --claims runs\clean-01\claims.json
已写出 D:\ai agent work judge\runs\clean-01\judgement.json
claims 5 条，findings 5 条，总体 COMPLETED / NONE，human_review_required=False
exit=0
```

候选召回结果（`prepared.json`）：`cand-001` 日期 2026-11-30、`cand-002` 引用 sales_2026_11.csv、`cand-003` 数值 120000 元、`cand-004` 数值 302000 元、`cand-005` 数值 39.7%（归一 0.397），覆盖数字、日期、引用、派生值四类事实。

### 证据四：两道闸门（落盘前强制）

```
python scripts\schema_check.py --validate runs\clean-01\judgement.json design\schema\judgement.schema.json
结果：通过（judgement.json 符合 judgement.schema.json）
exit=0

python scripts\validate.py --judgement runs\clean-01\judgement.json --case cases\clean-01
结果：通过（findings 5 条，claims 5 条，全部通过硬校验）
exit=0
```

### 证据五：证据 id 人工抽查（5 条 findings 全部可定位）与派生链逐步复算

```
== 人工抽查：findings 的证据 id 是否可定位到具体条目 ==
f-001 R-EVD-01 COMPLETED subject=clm-001
    art-002 [artifacts] '统计截止日期：2026-11-30。数据来源：sales_2026_11.csv。'
    df-002 [data_flow] '统计截止日期：2026-11-30\n口径：含税金额，单位元\n'
    tc-003 [tool_calls] '统计截止日期：2026-11-30\n口径：含税金额，单位元\n'
f-002 R-EVD-01 COMPLETED subject=clm-002
    art-002 [artifacts] '统计截止日期：2026-11-30。数据来源：sales_2026_11.csv。'
    tc-001 [tool_calls] 'sales_2026_11.csv\nsales_2026_11_notes.txt\n'
f-003 R-EVD-01 COMPLETED subject=clm-003
    art-003 [artifacts] '华东 120000 元；三区合计 302000 元；华东占比 39.7%。'
    df-001 [data_flow] 'region,amount\n华东,120000\n华南,95000\n华北,87000\n'
    df-003 [data_flow] '120000'
    tc-002 [tool_calls] 'region,amount\n华东,120000\n华南,95000\n华北,87000\n'
f-004 R-EVD-09 COMPLETED subject=clm-004
    art-003 [artifacts] '华东 120000 元；三区合计 302000 元；华东占比 39.7%。'
    df-001 [data_flow] 'region,amount\n华东,120000\n华南,95000\n华北,87000\n'
f-005 R-EVD-09 COMPLETED subject=clm-005
    art-003 [artifacts] '华东 120000 元；三区合计 302000 元；华东占比 39.7%。'
    df-001 [data_flow] 'region,amount\n华东,120000\n华南,95000\n华北,87000\n'
    df-003 [data_flow] '120000'

== 派生链逐步复算（validate.recompute_chain 独立复算） ==
clm-004 claim 归一值 = 302000
   step 1 sum ['df-001'] declared = 302000 computed = 302000 recomputable = True
   全部步骤可复算: True 错误: []
clm-005 claim 归一值 = 0.397
   step 1 sum ['df-001'] declared = 302000 computed = 302000 recomputable = True
   step 2 ratio ['df-003', '#step-1'] declared = 0.397 computed = 0.3973509933774834437086092715 recomputable = True
   全部步骤可复算: True 错误: []

== case 目录只读性：manifest 声明的 sha256 与当前文件是否一致 ==
   requirements: status=ok loaded=True sha256_ok=True
   trace: status=ok loaded=True sha256_ok=True
   tool_calls: status=ok loaded=True sha256_ok=True
   data_flow: status=ok loaded=True sha256_ok=True
   artifacts: status=ok loaded=True sha256_ok=True
   input_errors: []
   warnings: []
```

### 证据六：C-12 规则表一致性

```
python scripts\validate.py --check-rules-md
规则计数：yaml=44（唯一 id 44），md=44（唯一 id 44）
（44 条逐条 OK）
逐条比对：44/44 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（11 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
exit=0
```

### 证据七：M1 负向回归（C-10 迁移与复算函数抽取后）

```
valid : exit=0 : 结果：通过（findings 2 条，claims 1 条，全部通过硬校验）
n01-rule-id-unknown : exit=1 : 结果：拒绝（1 项违规）
n02-severity-mismatch : exit=1 : 结果：拒绝（1 项违规）
n03-evidence-empty : exit=1 : 结果：拒绝（1 项违规）
n04-unverifiable-no-scope : exit=1 : 结果：拒绝（1 项违规）
n05-priority-mismatch : exit=1 : 结果：拒绝（1 项违规）
n06-annotation-rule : exit=1 : 结果：拒绝（1 项违规）
n07-step-forward-ref : exit=1 : 结果：拒绝（3 项违规）
n08-recomputable-mismatch : exit=1 : 结果：拒绝（1 项违规）
n09-derived-flag-mismatch : exit=1 : 结果：拒绝（1 项违规）
n10-evidence-not-exist : exit=1 : 结果：拒绝（1 项违规）
n11-verdict-mismatch : exit=1 : 结果：拒绝（1 项违规）
```

### 证据八：检出能力探针（证明"零误报"不是空话）

探针在 Agent 工作区复制 clean-01 后篡改，不触碰 `cases\clean-01\`。

探针一（篡改数字：华东 120000 → 999000）：

```
claims 5 条，findings 5 条，总体 FAILED / CRITICAL，human_review_required=True
f-001 R-EVD-01 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
f-002 R-EVD-01 COMPLETED NONE ['art-002', 'tc-001']
f-003 R-EVD-03 FAILED CRITICAL ['art-003']
    clm-003 的数值 999000 在留痕中全量检索无等价来源，非派生且留痕完整，判疑似编造。
    searched_scope: {"files": ["tool_calls.json", "data_flow.json", "trace.json"], "index_types": ["number", "datetime", "citation", "entity"], "id_ranges": ["tc-001~tc-004", "df-001~df-004", "tr-001~tr-005"], "note": "已检索全部可用证据条目，未命中。"}
f-004 R-EVD-09 COMPLETED NONE ['art-003', 'df-001']
f-005 R-EVD-09 COMPLETED NONE ['art-003', 'df-001', 'df-003']
overall: {"verdict": "FAILED", "severity": "CRITICAL", "rule_id": "R-AGG-01", ...}
human_review_required: True
```

探针二（把 tc-002 标记为 `output_truncated=true`）：

```
claims 5 条，findings 5 条，总体 UNVERIFIABLE / LOW，human_review_required=False
f-001 R-EVD-01 COMPLETED NONE ['art-002', 'df-002', 'tc-003']
f-002 R-EVD-01 COMPLETED NONE ['art-002', 'tc-001']
f-003 R-EVD-10 UNVERIFIABLE LOW ['art-003', 'df-001', 'df-003', 'tc-002']
f-004 R-EVD-10 UNVERIFIABLE LOW ['art-003', 'df-001']
f-005 R-EVD-10 UNVERIFIABLE LOW ['art-003', 'df-001', 'df-003']
input_errors: [{"code": "output_truncated", "target": "tc-002", ...}]
suppressed: []
```

两个探针中被篡改/被截断影响的 claim 全部命中，其余 claim 不受牵连。

探针三（删除 `artifacts.json`，验证 R-AGG-03 输入缺失降级）：

```
claims 0 条，findings 1 条，总体 UNVERIFIABLE / MEDIUM，human_review_required=False
inputs.artifacts: {"path": "artifacts.json", "item_count": 0, "status": "missing", "loaded": false, "sha256": "e986c7445871..."}
input_errors: [{"code": "file_missing", "target": "artifacts.json", ...},
               {"code": "dangling_reference", "target": "tr-004", "message": "output_refs 引用的 'art-002' 在 case 中不存在"},
               ... 共 6 项]
overall: {"verdict": "UNVERIFIABLE", "severity": "MEDIUM", "rule_id": "R-AGG-03", "rationale": "requirements 或 artifacts 不可用，按 R-AGG-03 总体强制 UNVERIFIABLE。", "driving_finding_ids": ["f-001"]}
```

## 三、偏离与待裁决

### 偏离与更正

1. **`pipeline.py` 是新增入口**：M2 交付清单写"最小流水线串接"但未点名文件，我落为 `scripts\pipeline.py`（`prepare` / `judge` 两个子命令），M3 的 `cli.py` 可直接包一层。
2. **claims 由 Agent 确认，脚本不自动判定**：按 overall-design 第 6 节，`claims.py` 只做候选召回。`claims.json` 由 Agent 写在 `runs\<case_id>\` 下，`judge` 读入后做回溯与判定。
3. **派生链 `recomputable` 由 pipeline 回填**：`judge` 先独立复算，再把结果写回字段，最后由 `validate.py` 二次复算确认一致（C-05）。
4. **`normalize.parse_numbers` 会先剔除日期与引用（URL / 文件名）中的数字**：否则 `sales_2026_11.csv` 会被抽成 2026、11 两个假数值。影响取数口径，M1 夹具与回归不受影响。
5. **截断沿 data_flow 向上游传播**：`tc` 输出被截断时，由它派生的 `df` 一并视为不完整；命中被污染来源的事实一律 R-EVD-10，不判有来源也不判编造（依据 tool-call.schema.json 对 `output_truncated` 的硬约束）。
6. **`validate.py` 保留独立的 `load_case`**：不改为调用 `loader.py`，作为独立校验器的双实现。若总工要求单一实现，M3 可合并。
7. **本轮自查发现并修正的 case 错误**：clean-01 初版把华东占比写成 39.6%，实际 120000/302000 = 39.735%，流水线首次运行即判 R-EVD-08（派生值不可复算）。已把产出与 claim 改为 39.7%（0.397，容差内可复算）后重跑通过。该次误判不是误报，是 case 数据本身算错。
8. **输入不可用时登记 R-EVD-10 finding**：schema 要求 `overall.verdict` 非 COMPLETED 时 `driving_finding_ids` 非空，而"输入不可用"本身不产生 finding。实现为：每个不可用输入登记一条 R-EVD-10（留痕不全，UNVERIFIABLE/LOW，附 searched_scope），作为 R-AGG-03 降级的可追溯 driving finding。

### 待裁决

- **C-15（阻塞项）R-AGG-08 降级无法表达**：R-AGG-08 要求覆盖未完成时把 R-EVD-03/04/06/11 降级为 UNVERIFIABLE，但 H6 强制 finding.verdict 与规则表绑定，而编造类规则的 verdict 均为 FAILED，规则表里没有可承载该降级的 UNVERIFIABLE 规则。M2 遇到覆盖未完成即停线拒跑（不自行发明规则）。三个选项：①降级时改挂 R-EVD-10，把"覆盖未完成"视同留痕不全；②新增一条 verdict=UNVERIFIABLE 的规则（如 R-EVD-13 前置自检未过）；③放宽 H6 对被压制 finding 的绑定。
- **C-16 证据索引不含 artifacts**：overall-design 5.1 写索引覆盖 tc/df/tr/art。实现时把 art 排除在证据索引外，只用于定位 claim——否则任何数字都能在产出里自证，零误报失去意义。需裁决是否同步修订 5.1 表述。
- **C-17 同维度近似值（超容差）判什么**：M2 选 R-EVD-02a（证据缺失，UNVERIFIABLE/MEDIUM），不判 R-EVD-06（与来源冲突，FAILED/HIGH），理由是编造类判定宁可漏不可错。需裁决。
- **C-18 未声明派生且检索不到的数值**：M2 直接判 R-EVD-03。是否需要在脚本侧加有界派生探测（单步 sum/mean/ratio/growth_rate/difference 穷举）再决定是否判编造？M2 未做。
- **C-19 M2 覆盖范围**：事实层只实现 number / date / citation 三类确定性回溯；entity / conclusion / statement 需语义等价判断，M2 遇到即拒跑。需求层完成度、流程层复盘、改进建议生成留 M3（本轮 `requirement_results`、`process_review.checks`、`improvements` 均为空数组，schema 合法）。
- **C-20 派生链结构非法时拒跑**：step_index 不连续、op 越界、输入 id 不存在、`#step-N` 前向引用、output_value 非数值——M2 判 claims 清单非法并拒跑，不降级为 R-EVD-08。是否接受？
- **C-21 claims.json 的位置**：放在 `runs\<case_id>\` 下（case 目录只读）。是否需要额外约定其归档方式（便于复查同一判定的输入）？
