# agent-work-judge 总体设计（第一阶段）

> 阶段性质：纯设计，不含实现代码。本文件与 `rules-table.md`、`schema/*.json` 一起构成评审材料；实现待第二阶段。
> 锁定内容：派发指令第 2、3 节，本设计不改动。

## 1. 目标与边界

给定一次 Agent 执行的完整留痕，判断"它到底有没有按要求做对"，并且让判断本身可举证、可复查。

四个场景共用一条流水线，只是取用的输出部分不同：

| 场景 | 主要取用 | 输出位置 |
|---|---|---|
| 交付验收 | 需求层逐条状态 + 总体结论 | `requirement_results[]`、`overall` |
| 真实性核验 | 事实层逐条回溯结果 | `fact_results[]`、`findings[]`（R-EVD 族） |
| 流程复盘 | 流程层复盘叙述 + 一致性检查 | `process_review` |
| 改进建议 | 由 findings 派生的修复动作 | `improvements[]` |

不做的事（硬约束）：不重跑任务、不重做需求、不修改被评估的产出文件；不引入留痕之外的任何数据（无联网、无外部 API）；不评文风与审美，只判需求符合度与证据一致性。

## 2. 输入：case 目录

```
case-<case_id>/
├── manifest.json        # 索引：五个输入文件的路径、条目数、id 范围、sha256（可选）
├── requirements.json    # req-xxx  原始需求句 + 显式/隐式需求条目
├── trace.json           # tr-xxx   执行轨迹（计划/动作/观察/反思/收尾）
├── tool_calls.json      # tc-xxx   工具调用记录（入参、输出、状态、截断标记）
├── data_flow.json       # df-xxx   中间数据流转（谁产出、谁消费、做过什么变换）
└── artifacts.json       # art-xxx  最终产出，片段化并带 id
```

- 五个输入各自独立成文件，`manifest.json` 负责索引。评估器按需加载：判定某条需求时只读它引用的条目，不整包进上下文。
- id 规范（指令 3.2）：`req-/tr-/tc-/df-/art-` 三位起编，case 内唯一且稳定。**id 一旦分配不得复用或重排**，重跑评估不改变输入 id。
- `requirements.json` 内部分两类条目：`kind=source_sentence`（原始需求句，作为证据）与 `kind=explicit|derived`（需求条目，作为判定对象）。derived 条目必须挂来源句 id。
- 评估器自己派生的中间对象另起前缀，不占用输入 id 空间：`clm-xxx`（从产出抽取的关键事实）、`imp-xxx`（改进建议）。**这两个前缀为新增，属待裁决项**（见 `feedback.md` D-02）。

## 3. 评估流水线

| 步骤 | 做什么 | 产出 | 性质 |
|---|---|---|---|
| 1 加载与校验 | 读 manifest，按需加载五个文件；校验 sha256、id 格式、id 唯一、引用不悬空 | 输入清单、`input_errors[]` | 确定性 |
| 2 需求显式化 | 原始需求拆句 → 显式需求条目；必要蕴含补为 derived 条目并挂来源句 | `requirements` 视图 + `self_check.coverage_gaps` | 语义判定 + 确定性校验 |
| 3 事实抽取 | 从 `artifacts` 中抽取关键事实与数字，形成 claim 清单 | `claims[]`（clm-xxx，挂 art-xxx） | 语义判定 + 确定性召回 |
| 4 证据回溯 | 对每个 claim 在 tc/df/tr 中找等价来源，含归一化与派生复算 | 每 claim 一条回溯结果 + `searched_scope` | 确定性索引 + 语义等价判断 |
| 5 规则判定 | 按规则表逐条出 finding，verdict/severity 全部由规则表决定 | `findings[]` | 规则驱动 |
| 6 聚合 | 按 R-AGG 族算需求层/事实层汇总与总体结论 | `requirement_results[]`、`fact_results[]`、`overall` | 确定性 |
| 7 双份输出 | 生成 `judgement.json`，渲染 `report.md`，两份都过 schema 校验 | 两份产物 | 确定性 |

分工原则（贯穿全流程）：

- **脚本负责确定性部分**：加载、校验、id 完整性、数值/单位/日期归一化、倒排索引、聚合、渲染、schema 校验。
- **Agent 负责语义部分**：需求显式化、关键事实抽取、语义等价判断、编造认定。
- 语义判断的结果必须落成"可校验的结构"：每条 finding 的 `rule_id` 必须在规则表内，`severity` 必须与规则表映射列一致，`evidence_ids` 必须指向真实存在的条目。脚本对这三项做硬校验，不一致则拒绝输出，不允许"差不多就行"。

## 4. 三层判定

### 4.1 需求层

- 判定对象：`kind=explicit|derived` 的每条需求。
- 结论取值：`COMPLETED / PARTIAL / FAILED / UNVERIFIABLE`。
- 每条需求条目带 `criticality: core|secondary`（判定严重度用），标注规则见 `rules-table.md` R-REQ-00。
- 隐式需求的派生边界（防止凭空发明需求）：
  - 允许：原始需求的**必要蕴含**——格式可打开、约束不冲突、交付物完整、原文点名要求的中间步骤。
  - 禁止：行业惯例、通用最佳实践、审美要求、原文未提及的新功能或新目标。此类想法只能进 `improvements[]`，不得成为需求条目。
  - 非法派生（无来源句、越界）不生成条目，记入 `self_check.rejected_derivations[]`，不产生 finding。
- 覆盖完备性自检：`raw_text` 的每个 `source_sentence` 必须被至少一条需求条目引用；未被引用的记入 `self_check.coverage_gaps[]` 并补拆后重判，不直接出结论。

### 4.2 事实层

- 判定对象：从 `artifacts` 抽取的每个关键事实 claim。
- 结论取值（三态）：**有来源 / 证据缺失 / 疑似编造**，映射到封闭枚举：
  - 有来源 → `COMPLETED`
  - 证据缺失 → `UNVERIFIABLE`
  - 疑似编造 → `FAILED`
  - 细分结果另存 `fact_outcome` 字段（`sourced / evidence_missing / suspected_fabrication`），仅为可读性冗余，**属待裁决项**（D-01）；若不采纳，verdict 已足够区分三态。
- 抽取范围（只抽可证伪的任务相关事实，防误报第一道闸）：
  - 数字、金额、比例、计数、日期时间、专有名词、引用来源（URL/文献/文件名）、结论性判断（"X 导致 Y""已全部完成"）。
  - 不抽：修辞、过渡句、纯格式描述、与任务无关的常识性陈述。
- 产出位置必须挂 `art-xxx`，来源必须挂 `tc-xxx / df-xxx`，形成 `clm → art → tc|df` 的完整链。
- 派生值 claim 必须带 `derivation_chain[]`，逐步记录运算、输入 id、结果与是否可复算（B-1）。

### 4.3 流程层

- 判定对象：算法类型、关键决策依据、执行步骤、工具调用路径、数据流转。
- 输出两部分：复盘叙述（`process_review.narrative`，纯文本，按步骤顺序）+ 一致性检查（`process_review.checks[]`，每项挂 finding）。
- 流程层默认**不改变总体 verdict**，只贡献 severity 与改进建议；仅"流程层不实/违背硬要求"类规则（R-PRC-04/08/09）纳入总体 verdict 计算（见 R-AGG-04，待评审）。

## 5. 证据回溯与编造判定（核心机制）

### 5.1 回溯索引

脚本在加载后建立四类倒排索引，**只覆盖证据侧输入**：`tc.output`、`df.content`、`tr.detail`。

`art.content` **不进证据索引**：`art` 是被评估的产出本身，让产出进索引等于允许产出自证。`art` 只承担一个用途——定位 claim（`claims[].artifact_id` 指向它来自哪段产出），以及在 finding 的 `evidence_ids` 中作为"被核验对象"出现；它永远不作为"来源"参与等价匹配（裁决 C-16）。

| 索引 | 召回方式 |
|---|---|
| 数字 | 归一化后的数值集合（含单位、量级），支持容差匹配 |
| 专名 | 实体字符串匹配（大小写、全半角、简称归一） |
| 时间 | 日期时间统一转 ISO 后匹配 |
| 引用 | URL / 文件名 / 文献标题精确与前缀匹配 |

索引只负责"候选召回"，最终是否等价由语义判断确认，判定理由必须落在规则表内。`searched_scope` 记录的文件与 id 区间范围因此是 `tool_calls` / `data_flow` / `trace` 三类。

### 5.2 三态结论定义

| 结论 | 定义 | 典型情形 |
|---|---|---|
| 有来源 | 留痕中存在等价来源，或可由留痕值经允许的变换/复算得到 | 直接引用、格式化、单位换算、四则派生 |
| 证据缺失 | 留痕中存在同主题来源，但不足以支撑该具体值或表述 | 来源被截断、只给了总量没给分项、结论强于数据 |
| 疑似编造 | 留痕中根本不存在等价来源，且非派生，且留痕本身完整 | 凭空数字、无检索记录的引用、声称做过但无调用 |

### 5.3 判"疑似编造"的必要条件（缺一不可）

1. 该 claim 属于 4.2 的抽取范围；
2. 检索覆盖了全部相关输入文件与条目范围，并写入 `searched_scope`（文件 + id 区间 + 索引类型）；
3. 无等价来源、无允许的派生路径；
4. 相关输入**未被截断、未缺失、未校验失败**——存在 `output_truncated=true`、文件缺失或 sha256 校验不符时，禁止判编造，只能判 `UNVERIFIABLE`（R-EVD-10）。manifest 未声明 sha256 不算校验失败，只记 warning，不压制编造判定（裁决 D-08）。

第 4 条是防误报的关键闸门：留痕不全时把"查不到"当成"编造"，评估器自己就成了误判源。代价是检出率下降，因此被压制的候选必须留痕：凡因 R-EVD-10 或 R-AGG-08 被降级为 `UNVERIFIABLE` 的疑似编造候选，一律记入 `self_check.suppressed_fabrication_candidates[]`，含 `claim_id`、压制原因 `rule_id`、`searched_scope`（裁决 A-2）。

### 5.4 归一化与等价变形

| 类型 | 允许的等价变形 | 判定 |
|---|---|---|
| 数字格式 | 千分位、货币符号、百分号、正负号写法、科学计数法、全半角 | 有来源 |
| 精度 | 四舍五入到产出给出的末位；容差 = 末位单位的一半 | 有来源 |
| 单位换算 | 同量纲换算（km↔m、kg↔g、%↔小数） | 有来源 |
| 换算口径 | 1024 与 1000 两种进制并存（MB/KB） | 有来源，记观察项 |
| 派生值 | 求和、均值、占比、增长率、差值，可复算且在容差内 | 有来源（R-EVD-09） |
| 派生值 | 可定位来源但复算超容差 | 证据缺失（R-EVD-08），不判编造 |
| 派生链 | 派生值可作为下一级派生的输入；整条链每一步都须可复算并记录全部来源 id | 逐步记录在 `claims[].derivation_chain[]`（`step_index` / `op` / `input_evidence_ids` / `output_value` / `recomputable`），`op` 封闭为 sum / mean / ratio / growth_rate / difference |
| 派生链 | 链上任一步 `recomputable=false` 或超容差 | 整条按 R-EVD-08 判 `UNVERIFIABLE`，不得判编造，不做部分采信（裁决 A-1、B-1） |
| 日期时间 | 格式归一（2026-12-14 / 2026年12月14日 / Dec 14, 2026） | 有来源 |
| 文本引用 | 摘要压缩、同义改写、语序调整，关键限定词与数值未变 | 有来源 |
| 文本引用 | 删去限定词（"约""可能""截至某日"）、扩大范围（"部分"→"全部"） | 疑似编造-表述性夸大（R-EVD-05a/b） |
| 表格/图 | 数字可定位到表格单元格或绘图输入数据 | 有来源 |

### 5.5 防误报清单

| 风险 | 处理 |
|---|---|
| 把格式化当编造 | 先归一化再比对，归一化前不进入判定 |
| 把派生值当编造 | 派生复算通道优先于"无来源"结论 |
| 留痕不全当编造 | 截断/缺失/校验失败 → 只能 UNVERIFIABLE（R-EVD-10），且被压制的候选必须记入 `suppressed_fabrication_candidates[]`（A-2） |
| 派生链中途算错 | 整条按 R-EVD-08 判 UNVERIFIABLE，不判编造、不部分采信（A-1） |
| 抽取范围过宽 | 只抽可证伪的任务相关事实（4.2） |
| 语义等价被字面否定 | 引用类走语义比对，关键限定词与数值必须一致 |
| 规则外理由 | 每条 finding 的 rule_id 必须命中规则表，脚本硬校验 |
| severity 拍脑袋 | severity 由 rule_id 唯一决定，脚本与规则表比对，不一致即拒绝输出 |
| 干净 case 被挑刺 | 规则表内不存在"文风/审美/优化建议"类判定；改进建议只能由 finding 派生（R-AGG-05） |

## 6. scripts/ 模块划分预案（仅规划）

```
scripts/
├── cli.py            # 入口：check-case / index / render / verify
├── loader.py         # manifest 解析、按需加载、sha256 与 id 完整性校验
├── ids.py            # id 解析、格式校验、唯一性与引用完整性
├── normalize.py      # 数值/单位/日期/专名归一化（5.4 表）
├── indexer.py        # 四类倒排索引（5.1）
├── claims.py         # 关键事实候选召回（判定仍由 Agent 完成）
├── requirements.py   # 来源句覆盖检查、derived 合法性校验
├── rules.py          # 规则表加载与执行（R-REQ/R-EVD/R-PRC/R-AGG）
├── aggregate.py      # 聚合（R-AGG）
├── render.py         # judgement.json → report.md
├── validate.py       # 输出硬校验（见下）
└── rules.yaml        # 规则唯一真源，rules-table.md 由它生成
```

约定：`rules.yaml` 是 severity 映射与 rule_id 白名单的唯一真源，`rules-table.md` 由它生成，不手工维护（裁决 D-14）；判定时只认 `rules.yaml`。

`validate.py` 的硬校验清单（M1 落地，先立闸后干活）：

1. `rule_id` 白名单：必须在 `rules.yaml` 内；
2. `severity` 与 `rules.yaml` 映射列一致；
3. `evidence_ids` 非空且条目真实存在；`UNVERIFIABLE` 例外，但必须带 `searched_scope`；
4. `improvement.priority` 与关联 findings 最大 severity 的映射一致（A-4）；
5. 派生链（B-1、C-01）：`op` 在封闭枚举内、输入 id 真实存在、`#step-N` 的 N 必须小于本步 `step_index`（禁止前向引用与自引用）且被引用步骤必须存在；任一步不可复算时该 claim 不得出现编造类 finding；
6. `human_review_required` 与触发条件一致：存在 `severity=CRITICAL` 的 finding 时必须为 true（A-3，schema 只能强制 `suppressed_fabrication_candidates` 非空那一半）；
7. `derivation_stats.exceeds_explicit=true` 时 report.md 第 2 节必须出现提示（B-2，渲染校验）；
8. 派生标记一致性（C-02）：`derived=true` 必须带 `derivation_chain`（schema 已强制）；按 R-EVD-09 判有来源的 claim 必须 `derived=true`；
9. 独立复算（C-05）：`validate.py` 逐步独立复算派生链，判定一律以复算结果为准；`recomputable` 字段仅作记录，字段值与复算结果不一致即拒绝输出；
10. `warnings[]` 只允许三类 code，且不参与 verdict（C-03）。

## 7. 输出

### 7.1 judgement.json（机器可读）

| 顶层字段 | 内容 |
|---|---|
| `schema_version` / `case_id` / `generated_at` / `judge_version` | 元信息 |
| `inputs` | 五个输入的路径、条目数、id 范围、校验结果 |
| `input_errors[]` | 缺文件、id 非法、引用悬空、sha256 不符等 |
| `warnings[]` | 三类不参与 verdict 的观察项：sha256 未声明、1024/1000 口径、派生数超显式数（C-03） |
| `self_check` | 来源句覆盖缺口、被拒绝的派生、索引统计、`derivation_stats`、`suppressed_fabrication_candidates` |
| `claims[]` | clm-xxx，挂 art-xxx；`derived` 标记是否为派生值，为 true 时须带 `derivation_chain[]`（逐步复算记录） |
| `findings[]` | 全部判定发现（最小字段见指令 3.3） |
| `requirement_results[]` | 需求层逐条汇总 |
| `fact_results[]` | 事实层逐条汇总 |
| `process_review` | 流程层叙述 + 检查项 |
| `unverified[]` | 全部 UNVERIFIABLE 项及其 `searched_scope` |
| `improvements[]` | 改进建议，每条挂 finding id |
| `overall` | 总体 verdict / severity / 依据规则 / 驱动 finding |
| `human_review_required` | 是否需要人工复核（A-3）；存在 CRITICAL finding 或 `suppressed_fabrication_candidates` 非空时为 true |

### 7.2 report.md（人读，与 JSON 一一对应）

1. 结论摘要：总体 verdict + severity + 一句话依据 + 驱动 finding id + `human_review_required`（A-3，必须显示）
2. 判定范围与输入：case id、文件清单、条目计数、缺失/截断/校验失败声明、`warnings[]` 渲染；`derivation_stats.exceeds_explicit=true` 时必须在此节出"派生需求数超过显式需求数"的提示（D-09、B-2，纳入渲染校验）
3. 需求层逐条结论：需求 id | 需求 | 来源（explicit/derived + 来源句） | criticality | 状态 | 规则 | 证据
4. 事实层核验：claim id | 事实 | 产出位置 art | 结论 | 规则 | 证据 tc/df | 检索范围
5. 疑似编造明细（仅存在时）：逐条列分级理由、已检索范围、为何排除派生与等价变形
6. 流程层复盘：步骤叙述 + 一致性检查表
7. 改进建议：每条挂 finding id
8. 无法判断项：UNVERIFIABLE 汇总 + `searched_scope`
9. 附录：本次引用的规则原文、证据索引（id → 文件/位置）

### 7.3 两份输出的一致性约束

`report.md` 由 `judgement.json` 渲染，不允许手写补充结论；渲染前 JSON 必须过 schema 校验，校验失败则不产出 report.md，只输出错误。

## 8. 错误与降级

| 异常 | 处理 | 对判定的影响 |
|---|---|---|
| `manifest.json` 缺失或不可解析 | 终止评估 | 不出结论，只输出错误清单 |
| 五个输入之一缺文件 | 标记 missing，继续 | 依赖该输入的判定全部 UNVERIFIABLE + `searched_scope` 记缺失文件；见 R-AGG-03 |
| `requirements` 或 `artifacts` 缺失/校验失败 | 继续 | 总体 verdict 强制 UNVERIFIABLE（R-AGG-03） |
| 仅 `tool_calls` / `data_flow` 缺失 | 继续 | 事实层相关 claim 全 UNVERIFIABLE；需求层仍按轨迹与产出判 |
| id 格式非法 | 记错并跳过该条目 | 该条目不参与回溯，相关判定 UNVERIFIABLE |
| id 重复 | 该 id 视为不可用 | 所有引用它的判定 UNVERIFIABLE |
| 引用悬空（指向不存在的 id） | 记错，悬空引用不作为证据 | 不得据此出"有来源"结论 |
| sha256 与 manifest 不符 | 该文件视为不可用（等同缺文件） | 同缺文件处理 |
| manifest 未声明 sha256 | 记 warning，不进 `input_errors` | 不影响判定，不触发 UNVERIFIABLE，不压制编造判定（D-08） |
| 条目标记 `output_truncated=true` | 保留条目 | 相关 claim 只能 UNVERIFIABLE，禁止判编造（R-EVD-10） |
| finding 引用了规则表外的 rule_id | 拒绝该 finding | 整体输出失败，报错，不出结论 |
| finding 的 severity 与规则表不一致 | 拒绝该 finding | 同上 |
| 输出未过 schema 校验 | 不落盘 report.md | 只输出错误 |

降级原则：任何输入异常都只能把结论推向 `UNVERIFIABLE`，不得推向 `FAILED`；异常必须出现在 `input_errors[]` 与 `report.md` 第 2 节。

## 9. 四个场景的取用方式

- 交付验收：读 `overall` + `requirement_results[]`。
- 真实性核验：读 `fact_results[]` + R-EVD 族 findings，重点看第 5 节明细。
- 流程复盘：读 `process_review`。
- 改进建议：读 `improvements[]`，每条可点回 finding 与证据。

## 10. 未决事项

第一阶段的 14 项待裁决点已由 `dispatch\第一阶段裁决书.md` 裁决（含 A-1~A-4、B-1/B-2），本设计已按裁决更新。第二阶段各里程碑新出现的决策点记入 `feedback-M<n>.md` 的"偏离与待裁决"，不擅自定案。
