# M4 停线反馈

对象：M4 前置修正①~⑤ 与 M4 本体（`SKILL.md`、`references\`、yaml→md 生成器、五条验收标准全量复核）。
总验收报告：`design\acceptance-M4.md`（五条标准逐条验收与全部运行证据）。
结论：M4 前置与本体全部完成，五条验收标准均以可复查证据成立；第 3 节列 7 条偏离与 4 项待裁决。

---

## 1. 完成清单

**M4 前置修正（核验单第 4 节）**

1. **① claim_refs 交叉校验 + 规则表 1.2.0**：`scripts\rules.py` 需求层 `semantic_findings` 新增必填 `claim_refs[]`（缺失即拒跑、ref 必须在 claims 清单内）；新增 `fact_verdicts_by_claim` 与 `crosscheck_requirement_findings`（全部 COMPLETED → 允许 R-REQ-01；任一 FAILED → 按 criticality 降 R-REQ-02a/02b；无 FAILED 但有非 COMPLETED → 降 R-REQ-04）；`scripts\pipeline.py` 接线。`scripts\rules.yaml` 版本升 1.2.0，R-REQ-02a/02b 触发条件扩写为"或其关键支撑 claim 判 FAILED"。五个 `runs\<case>\claims.json` 按语义映射补齐 `claim_refs`。
2. **② claims_file 升 required**：`design\schema\judgement.schema.json` 的 `selfCheck.required` 加入 `claims_file`；`pipeline.py` 改为无条件要求并加载 claims 文件；`validate.py` 的 H12 由"声明时校验"升为必填校验；新建 `tests\m1-negative\case-min\claims.json`，12 份夹具机械补该字段，基线重跑结果与原先逐字一致。
3. **③ 对齐口径统一**：`scripts\indexer.py` 新增模块级 `dimension_compatible()`（双方相同或任一方为 `none` 即兼容），`search_near` 改用该口径；`rules._dimension_compatible` 改为委托同一实现（单一真源）。
4. **④ 有界两步派生探测**：`probe_derivation` 增加二级组合（第一步结果作第二步输入），二级命中必须经 `validate.recompute_chain` 独立复算通过且末步量纲匹配才接受；`build_auto_chain` 支持命中自带派生链；`judge_claim` 调用点同步。预算与降级口径不变（超预算仍降 R-EVD-02a）。
5. **⑤ 预期值变化清单**：见第 2.3 节。

**M4 本体**

1. `SKILL.md`（128 行）：使用说明与 cli 实测一致；依赖声明 Python 标准库 + PyYAML 6.0.4；如实写明"引擎承载与兜底，语义识别由 Agent 完成"；已知局限含三步以上未声明派生的残余漏检风险；只写 cli 命令。
2. `references\`：7 份 schema 副本 + `rules-table.md`，由生成器从 `scripts\rules.yaml` 同步。
3. yaml→md 生成器：`scripts\gen_rules_md.py`（`--references` 同步、`--check` 只校验），并挂为 `cli.py gen-md` 子命令；生成后 `rules-check` 仍 45/45。
4. 五条验收标准逐条全量复核 + report↔JSON 一致性 + 五 case 双份输出齐备：`design\acceptance-M4.md`。
5. 验收 case 冻结：`cases\` 下五个 case 目录本轮未作任何修改。

**本轮改动文件**

`SKILL.md`；`references\`（新建）；`scripts\gen_rules_md.py`（新建）、`scripts\cli.py`、`scripts\rules.py`、`scripts\rules.yaml`、`scripts\pipeline.py`、`scripts\indexer.py`、`scripts\validate.py`；`design\schema\judgement.schema.json`、`design\rules-table.md`（重新生成）、`design\acceptance-M4.md`（新建）、`design\feedback-M4.md`（本文件）；`tests\m1-negative\case-min\claims.json`（新建）、`tests\m1-negative\judgements\*.json`（12 份机械补字段）、`tests\probes\probe_m3.py`；`runs\<五个 case>\prepared.json / claims.json / judgement.json / report.md`（最终重跑）。

---

## 2. 核实证据

第 2.1、2.2 节为前置修正的直接证据；五条验收标准的全量证据在 `design\acceptance-M4.md` 第 1~8 节（原样输出），本节只给索引。

### 2.1 references 生成与同源校验

```
python scripts\cli.py gen-md --references
```

```
已写出 D:\ai agent work judge\design\rules-table.md
已同步 D:\ai agent work judge\references（7 份 schema + rules-table.md）
```

```
python scripts\cli.py gen-md --check --references
结果：一致
```

```
FullName                                                  Length
----                                                      ------
D:\ai agent work judge\references\artifact.schema.json      4289
D:\ai agent work judge\references\data-flow.schema.json     6090
D:\ai agent work judge\references\judgement.schema.json    38430
D:\ai agent work judge\references\manifest.schema.json      5749
D:\ai agent work judge\references\requirement.schema.json   6062
D:\ai agent work judge\references\rules-table.md           15825
D:\ai agent work judge\references\tool-call.schema.json     5276
D:\ai agent work judge\references\trace.schema.json         4760
```

规则表一致性（45/45、searched_scope 强制集 12 条）见 `design\acceptance-M4.md` 第 4 节；M1 负向基线 12 份（11 拒绝 + valid 通过）与双 loader 交叉 7 项见第 7 节。

### 2.2 机制探针 8 项（前置①③④ 的直接证据）

```
python tests\probes\probe_m3.py
```

```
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

P8 两步派生：第一步结果作第二步输入 → R-EVD-09 + 两步链（case=clean-01）
  rule_id=R-EVD-09 verdict=COMPLETED severity=NONE
  evidence=['art-003', 'df-001', 'df-003']
  auto_chain=[{"step_index": 1, "op": "mean", "input_evidence_ids": ["df-001"], "output_value": "100666.6666666666666666666667", "recomputable": true}, {"step_index": 2, "op": "ratio", "input_evidence_ids": ["#step-1", "df-003"], "output_value": "0.8389", "recomputable": true}]
  statement=clm-905 的数值 0.8389 虽无直接来源，但经有界派生探测命中（同条目内 mean（df-001 的 3 个数值），再与 df-003 做 ratio（两步派生）），复算在容差内，判有来源。
  validate 独立复算：step_ok={1: True, 2: True} errors=[]

全部探针符合预期
exit=0
```

P8 为新增探针（前置④），P3/P7 因参数形态与 `claim_refs` 校验而同步更新。

### 2.3 预期值变化清单（前置⑤）

M3 列为 `design\feedback-M3.md` 第 2.4 节的原样输出，M4 列为本轮最终重跑输出（见 `design\acceptance-M4.md` 第 1 节）。

| case | M3 | M4 | 变化 |
|---|---|---|---|
| clean-01 | 12 findings / 0 建议 / COMPLETED·NONE | 12 / 0 / COMPLETED·NONE | 无 |
| tampered-number | 14 / 1 / FAILED·CRITICAL | 14 / 1 / FAILED·CRITICAL | 无（req-009 未降级，见偏离 1） |
| tampered-citation | 14 / 1 / FAILED·HIGH | 14 / 2 / FAILED·HIGH | req-007 由 R-REQ-01 降 R-REQ-02a（PARTIAL·HIGH），建议 1→2 |
| tampered-exaggeration | 14 / 2 / PARTIAL·MEDIUM | 14 / 4 / PARTIAL·HIGH | req-008、req-009 由 R-REQ-01 降 R-REQ-02a，建议 2→4，severity MEDIUM→HIGH |
| truncated-trace | 14 / 6 / UNVERIFIABLE·LOW | 14 / 6 / UNVERIFIABLE·LOW | 无 |

核验单预测"tampered-exaggeration 的 req-008/009 降 PARTIAL、总体 verdict 不变、severity 按 max 重算"——实测一致（PARTIAL 保持，severity MEDIUM→HIGH）。

### 2.4 五条验收标准证据索引

| 验收标准 | 结论 | 证据 |
|---|---|---|
| 1 端到端 + schema 校验 | 成立 | `design\acceptance-M4.md` 第 1 节 |
| 2 注入检出与分级 | 成立 | 第 2 节 |
| 3 证据 id 可追溯（全量 + 抽查 4 条） | 成立 | 第 3 节 |
| 4 rule_id 全命中规则表 | 成立 | 第 4 节 |
| 5 干净 case 零误报 | 成立 | 第 5 节 |
| report↔JSON 一致性（重渲染逐字节比对） | 成立 | 第 6 节 |
| 负向基线 12 份 / 双 loader 7 项 | 通过 | 第 7 节 |
| 五 case 双份输出齐备 | 成立 | 第 8 节 |

---

## 3. 偏离与待裁决

### 偏离

1. **tampered-number 的 req-009 未降级**（核验单第 3 节第 1 项预测"同理应降 PARTIAL"）。理由：该案唯一 FAILED 的 clm-007（"3 月客流环比增长 12%"）在语义上不支撑任何需求条目——它在 art-003 中是独立分句，而 req-009 是"给出客流最高的门店"。若总工要求"同一 art 片段上的全部 claim 均视为该需求的支撑"，则 req-008/req-009 都应降级，但那正是核验单第 3 节第 1 项明确不采用的口径。请裁决。
2. **tampered-citation 的 req-007 降级为 R-REQ-02a**（核验单未预测）。原因：其支撑 claim clm-004（引用 `traffic_2026_02.csv` 无读取记录）判 FAILED，按 criticality=core 降级；总体 verdict 仍 FAILED、severity 仍 HIGH。请确认是否符合预期。
3. **`rules.yaml` 两条 `remediations` 模板补充**（超出裁决字面）：R-REQ-02a/02b 的模板补"若因关键支撑 claim 判 FAILED，先修复该 claim 的事实"，使模板与扩写后的触发条件一致；`remediations` 为 yaml 机器字段，md 生成器忽略。
4. **`validate.py` 的 H12 升为必填校验**（超出裁决字面）：裁决只要求 `claims_file` 入 schema required；为使两道闸口径一致，H12 由"声明时校验"改为"缺失即拒绝"，docstring 同步。
5. **M1 夹具机械补字段**（裁决要求列明）：12 份 `tests\m1-negative\judgements\*.json` 的 `self_check.claims_file` 统一指向新建的 `tests\m1-negative\case-min\claims.json`（sha256 `275aaf990e2a6668cbcdf06ad1a9adba50381a9e88ccdb3f593dd023329ef2fc`）。该文件为占位归档（1 条派生 claim、1 条带 `claim_refs` 的 R-REQ-01 语义 finding、process_review.narrative、notes 说明）。12 份基线重跑结果与原先逐字一致。
6. **`cli.py` 新增 `gen-md` 子命令**：为同时满足"cli 为对外唯一入口"与"SKILL.md 只写 cli 命令"，把生成器挂为子命令（`gen-md [--references] [--check]`），SKILL.md 中不出现任何非 cli 命令。
7. **探针文件同步更新**：`tests\probes\probe_m3.py` 的 P3 改为传入 `requirements_by_id` 字典（旧 `set()` 形态）、P7 在删除 art-002 的 claim 后同步过滤 `claim_refs`，并新增 P8（两步派生）。探针为测试资产，不属冻结的 case 目录。

### 待裁决

1. **`claim_refs` 允许为空数组**：真空满足（该需求确无支撑 claim）时不触发交叉校验，因此 Agent 少报支撑 claim 仍可能规避降级。此为"Agent 声明 + 脚本交叉校验"机制的固有边界，已写入 `SKILL.md` 已知局限。是否需要额外约束（如要求需求层 finding 至少引用一个 claim，除非需求条目本身为文件交付类）？
2. **两步探测的预算解释**：一级两两组合与二级组合各自受 `PROBE_MAX_PAIRS=300` 约束、同一常量但不共享计数器；二级输入顺序只取 `["#step-1", entry_id]` 一种；一级命中维持现状不做额外复算核验（仅二级强制独立复算）。请确认。
3. **交叉校验的作用范围**：目前只作用于声明为 R-REQ-01 的需求层 finding；声明为 R-REQ-04 等其他规则的需求层 finding 不做升级或降级。此为对裁决字面的直接实现，请确认。
4. **偏离 1 的口径**（tampered-number req-009）：维持当前实现，还是改为按 art 片段归属判定支撑关系？
