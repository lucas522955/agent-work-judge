# M0 反馈：裁决落地（文档与 schema 更新）

里程碑：M0
交付根目录：`D:\ai agent work judge\design\`
状态：已完成，**停线等待总工核实**。未创建 `scripts\`、未落 `rules.yaml`、未写任何实现代码。

---

## 1. 完成清单

M0 交付项：按裁决书落点表更新 design 文档与 schema（A-1~A-4、B-1/B-2、D-05/D-08/D-09/D-14 全部落点）。逐条落点如下。

| 裁决 | 文件 | 修改位置 | 状态 |
|---|---|---|---|
| A-1 派生链 | `rules-table.md` | R-EVD-08、R-EVD-09 两行补链式口径 | 已落 |
| A-1 派生链 | `overall-design.md` | 5.4 归一化表新增"派生链"两行；5.5 防误报清单新增一行；4.2 事实层新增一条 | 已落 |
| B-1 derivation_chain | `schema\judgement.schema.json` | `$defs.claim.properties.derivation_chain`；新增 `$defs.derivationStep`（五字段必填、`op` 封闭枚举、`input_evidence_ids` 模式、`recomputable` 布尔）；示例 clm-001 补一条链 | 已落 |
| B-1 硬校验口径 | `overall-design.md` | 6 节 `validate.py` 清单第 5、8 项 | 已落 |
| A-2 压制候选留痕 | `schema\judgement.schema.json` | `$defs.selfCheck` 新增 `suppressed_fabrication_candidates[]`（必填 `claim_id`/`rule_id`/`searched_scope`，`rule_id` 封闭为 R-EVD-10/R-AGG-08），并入 `self_check` required | 已落 |
| A-2 压制候选留痕 | `rules-table.md` | R-EVD-10、R-AGG-08 两行补登记义务 | 已落 |
| A-2 压制候选留痕 | `overall-design.md` | 5.3 第 4 条后补留痕要求；5.5 清单同步 | 已落 |
| A-3 human_review_required | `schema\judgement.schema.json` | 顶层 required 与 properties 新增布尔字段；顶层 `allOf` 强制"压制候选非空 → true"；示例补字段 | 已落 |
| A-3 human_review_required | `overall-design.md` | 7.1 字段表新增一行；7.2 第 1 节补显示要求；6 节 `validate.py` 清单第 6 项 | 已落 |
| A-4 优先级硬校验 | `schema\judgement.schema.json` | `improvement.priority` 描述改为映射口径并注明硬校验 | 已落 |
| A-4 优先级硬校验 | `rules-table.md` | R-AGG-05 补 CRITICAL/HIGH→P0、MEDIUM→P1、LOW/NONE→P2 | 已落 |
| A-4 优先级硬校验 | `overall-design.md` | 6 节 `validate.py` 清单第 4 项 | 已落 |
| B-2 derivation_stats | `schema\judgement.schema.json` | `$defs.selfCheck.properties.derivation_stats`（`explicit_count`/`derived_count`/`exceeds_explicit`），并入 required；示例补 | 已落 |
| B-2 derivation_stats | `overall-design.md` | 7.1 字段表；7.2 第 2 节补提示要求；6 节清单第 7 项 | 已落 |
| D-05 | `rules-table.md` | R-REQ-00 补"标注结果必须挂来源句证据 id" | 已落 |
| D-08 | `overall-design.md` | 5.3 第 4 条澄清"未声明 sha256 不算校验失败"；8 节降级表新增"未声明 sha256 → warning"行 | 已落 |
| D-08 | `schema\manifest.schema.json` | `inputFile.sha256` 描述 | 已落 |
| D-08 | `schema\judgement.schema.json` | `inputStatus.sha256_ok` 描述 | 已落 |
| D-08 | `rules-table.md` | R-EVD-10 触发条件澄清 | 已落 |
| D-09 | `overall-design.md` | 7.2 第 2 节补派生数超显式数提示 | 已落 |
| D-14 | `rules-table.md` | 顶部约定二改为"由 `rules.yaml` 生成，不手工维护" | 已落 |
| D-14 | `overall-design.md` | 6 节约定同步 | 已落 |
| C-01 校验口径 | `overall-design.md` | 6 节 `validate.py` 清单第 5 项补"`#step-N` 的 N 必须小于本步 `step_index`、被引用步骤必须存在" | 已落（M0 补充） |
| C-02 derived 标记 | `schema\judgement.schema.json` | claim 新增必填布尔 `derived`；claim 的 `allOf` 强制 `derived=true → derivation_chain 必填`；示例两条 claim 同步 | 已落（M0 补充） |
| C-02 交叉校验口径 | `overall-design.md`、`rules-table.md` | 校验清单第 8 项；R-EVD-09 补"按本条判有来源的 claim 必须 `derived=true`" | 已落（M0 补充） |
| C-03 warnings[] | `schema\judgement.schema.json` | 顶层 required 与 properties 新增 `warnings[]`；新增 `$defs.warningItem`（`code` 封闭三类 / `target` / `message`）；示例补一条 | 已落（M0 补充） |
| C-03 渲染与校验口径 | `overall-design.md` | 7.1 字段表、7.2 第 2 节渲染、校验清单第 10 项 | 已落（M0 补充） |
| C-05 独立复算口径 | `overall-design.md`、`rules-table.md` | 校验清单第 9 项；R-EVD-08/09 注明"以 `validate.py` 独立复算为准，`recomputable` 仅作记录" | 已落（M0 补充） |

自检：

- 规则计数仍为 44 条，未新增规则 id。A-3/B-1/B-2 以输出字段与校验口径落地，写在 R-AGG 族口径说明与 `overall-design.md` 中，避免与裁决书核验的 44 条冲突。
- 未改动派发指令第 2、3 节锁定内容；未引入外部服务或联网依赖。
- 未写实现代码。

## 2. 核实证据

**方向核实问题：裁决是否被完整、无歧义地落进设计？**

回答：是。10 项落点（A-1~A-4、B-1、B-2、D-05、D-08、D-09、D-14）全部有对应修改位置，见第 1 节清单；四个新增字段在 schema 中可查，约束与裁决口径逐项核对一致（见证据二，16 项全部 PASS）。

### 证据一：7 份 schema 重新过 JSON 语法校验

命令：

```
$files = Get-ChildItem -LiteralPath "D:\ai agent work judge\design\schema" -Filter *.json; foreach ($f in $files) { try { $null = Get-Content -LiteralPath $f.FullName -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop; "OK   $($f.Name)" } catch { "FAIL $($f.Name) :: $($_.Exception.Message)" } }
```

输出：

```
OK   artifact.schema.json
OK   data-flow.schema.json
OK   judgement.schema.json
OK   manifest.schema.json
OK   requirement.schema.json
OK   tool-call.schema.json
OK   trace.schema.json
```

### 证据二：新增字段可查且约束与裁决口径一致（16 项核对）

命令：读取 `judgement.schema.json`，逐项断言四个新增字段的存在性与约束（`human_review_required` 入顶层 required 且为 boolean、顶层 allOf 存在、`derivation_chain` 存在、`op` 枚举为五类、`derivationStep` 五字段必填、`input_evidence_ids` 模式含 tc/df 与 `#step-N`、`self_check` required 含两个新块、压制候选 `rule_id` 枚举为 R-EVD-10/R-AGG-08、压制候选三字段必填、`derivation_stats` 三字段、`priority` 描述含 A-4 映射与硬校验、示例已同步）。

输出：

```
PASS  顶层 required 含 human_review_required
PASS  human_review_required 为 boolean
PASS  顶层 allOf：压制候选非空→必须人工复核
PASS  claims 含 derivation_chain
PASS  derivationStep.op 枚举=sum,mean,ratio,growth_rate,difference
PASS  derivationStep 五字段必填
PASS  input_evidence_ids 模式含 tc/df 与 #step-N
PASS  self_check required 含 derivation_stats
PASS  self_check required 含 suppressed_fabrication_candidates
PASS  压制候选 rule_id 枚举=R-EVD-10,R-AGG-08
PASS  压制候选必填 claim_id/rule_id/searched_scope
PASS  derivation_stats 三字段
PASS  priority 描述含 A-4 映射与硬校验
PASS  示例含 human_review_required
PASS  示例 self_check 含两个新块
PASS  示例派生值 claim 含 derivation_chain
----
合计 16 项，失败 0 项
```

更正说明：该行原誊写为 `sun`，系我方命令标签笔误，schema 实际枚举为 `sum`。已按 M0 核验单更正为实际值；权威输出以证据五的重跑结果为准（23 项，标签已修正）。

### 证据三：规则计数仍为 44，裁决条款已在两份设计文档中落点

命令：正则统计 `rules-table.md` 规则行数，并检查两份文档是否含各裁决编号。

输出：

```
规则行数 = 44
rules-table.md   含 A-1 = True
rules-table.md   含 A-2 = True
rules-table.md   含 A-4 = True
rules-table.md   含 B-1 = True
rules-table.md   含 D-05 = True
rules-table.md   含 D-08 = True
rules-table.md   含 D-14 = True
overall-design.md 含 A-1 = True
overall-design.md 含 A-2 = True
overall-design.md 含 A-3 = True
overall-design.md 含 B-1 = True
overall-design.md 含 B-2 = True
overall-design.md 含 D-08 = True
overall-design.md 含 D-09 = True
overall-design.md 含 D-14 = True
```

### 证据四：D-08 口径已写入两份 schema

命令：打印 `manifest.schema.json` 的 `inputFile.sha256.description` 与 `judgement.schema.json` 的 `inputStatus.sha256_ok.description`。

输出：

```
manifest.sha256.description   : 文件内容的 sha256（可选）。存在时评估器必须强校验，不一致时该文件视为不可用，等同缺失；未声明时只记 warning，不触发 UNVERIFIABLE，也不压制编造判定（裁决 D-08）。
judgement.sha256_ok.description: sha256 校验是否通过；manifest 未声明 sha256 时省略，此时只记 warning，不触发 UNVERIFIABLE，也不压制编造判定（D-08）。
```

### 证据五（M0 补充，重跑）：schema 语法校验 + 新增字段断言（含 C-02/C-03）

命令一：与证据一同一命令，补充项完成后重跑。

输出：

```
OK   artifact.schema.json
OK   data-flow.schema.json
OK   judgement.schema.json
OK   manifest.schema.json
OK   requirement.schema.json
OK   tool-call.schema.json
OK   trace.schema.json
```

命令二：在证据二 16 项基础上追加 C-02/C-03 相关 7 项断言，标签中的 `op` 枚举已更正为 `sum`。

输出：

```
PASS  顶层 required 含 human_review_required
PASS  human_review_required 为 boolean
PASS  顶层 allOf：压制候选非空→必须人工复核
PASS  claims 含 derivation_chain
PASS  derivationStep.op 枚举=sum,mean,ratio,growth_rate,difference
PASS  derivationStep 五字段必填
PASS  input_evidence_ids 模式含 tc/df 与 #step-N
PASS  self_check required 含 derivation_stats
PASS  self_check required 含 suppressed_fabrication_candidates
PASS  压制候选 rule_id 枚举=R-EVD-10,R-AGG-08
PASS  压制候选必填 claim_id/rule_id/searched_scope
PASS  derivation_stats 三字段
PASS  priority 描述含 A-4 映射与硬校验
PASS  示例含 human_review_required
PASS  示例 self_check 含两个新块
PASS  示例派生值 claim 含 derivation_chain
PASS  C-02 claim.required 含 derived
PASS  C-02 claim.allOf：derived=true→derivation_chain 必填
PASS  C-03 顶层 required 含 warnings
PASS  C-03 warningItem.code 枚举三类
PASS  C-03 warningItem 必填 code/target/message
PASS  C-02 示例 claims 已同步 derived
PASS  C-03 示例含 warnings
----
合计 23 项，失败 0 项
```

## 3. 偏离与待裁决

**偏离：无。** 本里程碑未出现与第二阶段派发指令或裁决书不一致之处。

**证据誊写笔误已更正**：证据二原有一行誊写为 `op 枚举=sun,...`，系我方命令标签笔误，schema 实际枚举为 `sum`。已更正该行，并以证据五的重跑输出（23 项，标签已修正）为准。M1 起所有负向测试输出一律复制粘贴，不手敲。

**待裁决（均为裁决书未覆盖的细化点，本阶段未擅自定案，已按建议方案落地或仅记录）**

| 编号 | 决策点 | 建议方案 | 影响面 |
|---|---|---|---|
| C-01 | B-1 `input_evidence_ids` 引用"前序步骤结果"的写法 | 采用 `#step-N`（N 为本链前序步骤的 `step_index`，须小于本步序号），已写入 schema 模式与 description | 若改写法，只需改 pattern 与 description，不影响其他落点 |
| C-02 | "仅派生值 claim 必填 derivation_chain"如何机器判定 | 当前只在 description 写明并列入 `validate.py` 清单第 8 项；若需 schema 层可判定，建议给 claim 增加显式 `derived` 布尔标记 | 属新增字段，未擅自添加 |
| C-03 | D-08"缺失只记 warning"的结构化落点 | 当前约定 warning 只写入 `report.md` 第 2 节、不进 `input_errors`；如需结构化，建议新增顶层 `warnings[]` 块 | 属新增字段，未擅自添加 |
| C-04 | `human_review_required` 是否单列规则 id | 当前不新增规则 id（保持 44 条），触发条件写在 schema description、`rules-table.md` R-AGG 族口径说明与 `overall-design.md` | 若单列规则 id，计数变为 45，需同步 M1 的 yaml↔md 一致性基线 |
| C-05 | `recomputable`"禁止 Agent 手填"的强制方式 | schema 无法约束填写者，已写入 description 与规则表，实际强制依赖 M1/M2 的脚本职责（复算脚本填写，校验脚本复核） | 属实现期约束，不影响本阶段文档 |

C-01~C-05 已由 `dispatch\M0核验单.md` 裁决，补充项已完成并复核，本表关闭。M1 新出现的决策点记入 `feedback-M1.md`。
