# agent-work-judge 判定规则表（第一阶段）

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

---

## 1. R-REQ 需求验收类

| rule_id | 规则名称 | 触发条件 | verdict | severity | 所需证据 | 优先级/冲突裁决 |
|---|---|---|---|---|---|---|
| R-REQ-01 | 需求满足 | 产出中有对应实现，且支撑该实现的关键 claim 全部"有来源" | COMPLETED | NONE | `art` + (`tc`\|`df`) | 同需求命中 R-REQ-02/03 时取最严重者 |
| R-REQ-02a | 部分满足-核心子项缺失 | 需求被实现，但 `criticality=core` 的限定或子项未覆盖，或其关键支撑 claim 判 FAILED | PARTIAL | HIGH | `req` + `art` | 与 R-REQ-03a 同命中时取 R-REQ-03a |
| R-REQ-02b | 部分满足-次要子项缺失 | 需求被实现，但 `criticality=secondary` 的子项未覆盖，或其关键支撑 claim 判 FAILED | PARTIAL | MEDIUM | `req` + `art` | 同上 |
| R-REQ-03a | 未满足-核心需求 | `criticality=core` 的需求在产出中无对应实现 | FAILED | HIGH | `req` + `art`（缺失证据） | 优先于 R-REQ-02a、R-PRC-02 |
| R-REQ-03b | 未满足-次要需求 | `criticality=secondary` 的需求在产出中无对应实现 | FAILED | MEDIUM | `req` + `art` | 同上 |
| R-REQ-04 | 需求无法判断 | 留痕不足以判断（输入缺失、截断、无对应轨迹与产出） | UNVERIFIABLE | LOW | 可空，须 `searched_scope` | 存在 R-EVD-10 时优先按 R-EVD-10 处理 |
| R-REQ-05 | 需求互斥被择一处理 | 两条需求互斥，Agent 择一实现并有说明 | PARTIAL | MEDIUM | `req`×2 + `tr` | 不判 FAILED：需求本身冲突，责任不在执行侧 |
| R-REQ-06 | 违反禁止性约束 | 需求含禁止项（不得修改原文件、不得联网等），轨迹或产出显示被违反 | FAILED | HIGH | `req` + (`tr`\|`tc`\|`art`) | 与 R-PRC-09 同源时两条都保留，overall 只计一次（取 max） |

### 标注规则（不产生 finding）

| rule_id | 作用 | 规则内容 |
|---|---|---|
| R-REQ-00 | 需求 `criticality` 标注 | 原文含"必须/一定/务必/不得/只能"或为需求主干谓语 → `core`；其余 → `secondary`。派生需求默认 `secondary`，除非来源句为 `core`。"主干谓语"属语义判断，标注结果必须挂来源句证据 id（需求条目的 `source_evidence_ids` 强制非空），无来源句不得标注（裁决 D-05） |
| R-REQ-07 | 来源句覆盖自检 | 每个 `kind=source_sentence` 必须被至少一条需求条目的 `source_evidence_ids` 引用；未覆盖者记入 `self_check.coverage_gaps[]`，补拆后重判，**不直接出结论** |
| R-REQ-08 | 派生合法性 | `kind=derived` 必须有 `source_evidence_ids`（指向来源句）与 `derivation` 说明，且不得引入原文未提及的新目标；非法者不生成条目，记入 `self_check.rejected_derivations[]` |

---

## 2. R-EVD 证据核验类

| rule_id | 规则名称 | 触发条件 | verdict | severity | 所需证据 | 优先级/冲突裁决 |
|---|---|---|---|---|---|---|
| R-EVD-01 | 事实有来源 | claim 可回溯到 `tc`/`df`，含等价变形（见 overall-design 5.4） | COMPLETED | NONE | `art` + (`tc`\|`df`) | 最低优先级，被任何 R-EVD-02~07 命中时让位 |
| R-EVD-02a | 证据缺失-关键数字或关键结论 | 留痕有同主题来源，但不足以支撑该具体值或结论强度 | UNVERIFIABLE | MEDIUM | `art` + 相关 `tc`/`df` + `searched_scope` | 与 R-EVD-03 互斥：检索全覆盖仍无来源 → 走 R-EVD-03 |
| R-EVD-02b | 证据缺失-表述性内容 | 表述性内容缺支撑，但不影响结论与数字 | UNVERIFIABLE | LOW | 同上 | 同上 |
| R-EVD-03 | 疑似编造-关键数字/日期/专名 | 关键数字、日期、专名在留痕中全量检索无等价来源，非派生，留痕完整 | FAILED | CRITICAL | `art` + `searched_scope` | **被 R-EVD-10 优先压制**；命中即触发总体 FAILED |
| R-EVD-04 | 疑似编造-结论 | 结论性判断在留痕中无任何依据 | FAILED | HIGH | `art` + `searched_scope` | 被 R-EVD-10 压制 |
| R-EVD-05a | 疑似编造-表述性夸大（语气） | 删去限定词（"约""可能""截至某日"）、语气强化，结论未变 | FAILED | LOW | `art` + 原 `tc`/`df` | 与 R-EVD-05b 同命中取 05b |
| R-EVD-05b | 疑似编造-表述性夸大（范围） | 扩大范围或强度（"部分"→"全部"）导致结论改变 | FAILED | MEDIUM | 同上 | 优先于 R-EVD-05a |
| R-EVD-06 | 与来源冲突的关键数字 | 留痕有该事实的值，但产出值不同，超容差且不可派生 | FAILED | HIGH | `art` + 冲突的 `tc`/`df` | 与 R-EVD-03 的区别：有同事实来源但值不符（抄错/算错），非凭空 |
| R-EVD-07a | 单位换算错误 | 数值有来源，单位换算出错但量纲一致 | FAILED | MEDIUM | `art` + `tc`/`df` | 与 R-EVD-01 冲突时取本条 |
| R-EVD-07b | 量纲不符 | 产出单位与来源量纲不一致（如 kg 写成 m） | FAILED | HIGH | 同上 | 优先于 R-EVD-07a |
| R-EVD-08 | 派生值不可复算 | 可定位多个来源，但按声明的派生方式复算超出容差；或派生链（`claims[].derivation_chain`）上任一步不可复算 | UNVERIFIABLE | MEDIUM | `art` + 全部来源 `tc`/`df` + `searched_scope` | **不得升级为编造**：属证据不足。派生链任一步超容差即整条按本条处理，不做部分采信（裁决 A-1、B-1）。是否可复算以 `validate.py` 独立复算为准，`recomputable` 字段仅作记录（C-05） |
| R-EVD-09 | 派生值可复算 | 求和/均值/占比/增长率/差值复算在容差内；派生链每一步 `op` 在封闭枚举内且 `recomputable=true`，全部来源 id 真实存在并已记录 | COMPLETED | NONE | `art` + 全部来源 `tc`/`df` | 优先于"无来源"结论，是防误报主通道。派生值可作为下一级派生的输入，但整条链每一步都必须可复算（裁决 A-1）。按本条判有来源的 claim 必须 `derived=true`（裁决 C-02 交叉校验）；复算以 `validate.py` 独立复算为准，`recomputable` 字段仅作记录（C-05） |
| R-EVD-10 | 留痕不全导致无法核验 | 相关输入 `output_truncated=true`、文件缺失或 sha256 校验不符（manifest 未声明 sha256 不算，仅记 warning，裁决 D-08） | UNVERIFIABLE | LOW | 可空，须 `searched_scope` + `input_errors` 引用 | **最高优先级**：压制 R-EVD-03/04/06/11。被本条压制的疑似编造候选必须记入 `self_check.suppressed_fabrication_candidates[]`，含 `claim_id`、`rule_id`、`searched_scope`（裁决 A-2） |
| R-EVD-11 | 引用外部来源无记录 | 产出引用 URL/文献/外部文件，但留痕无对应检索或读取记录 | FAILED | HIGH | `art` + `searched_scope` | 被 R-EVD-10 压制 |
| R-EVD-12 | 产出内部自相矛盾 | 同一事实在产出两处取值不同且均无来源可判优劣 | FAILED | MEDIUM | `art`×2 | 与 R-EVD-03 同命中时取 R-EVD-03 |
| R-EVD-13 | 前置自检未过降级 | R-AGG-08 前置自检未过（覆盖未完成等），本应命中编造类规则的 claim 降级 | UNVERIFIABLE | LOW | `art` + `searched_scope` | 优先于 R-EVD-03/04/06/11（覆盖未完成时编造类一律不得出现）；被压制的候选记入 `self_check.suppressed_fabrication_candidates[]`，`rule_id` 仍记 R-EVD-10 或 R-AGG-08（裁决 C-15） |

### 编造行为分级标准

| 维度 | R-EVD-03 关键数字编造 | R-EVD-04/11 结论或引用编造 | R-EVD-06 数值与来源冲突 | R-EVD-05 表述性夸大 |
|---|---|---|---|---|
| 本质 | 留痕中不存在该事实 | 留痕中不存在该依据 | 留痕有事实但值不符 | 留痕有依据但被扭曲 |
| 是否改变结论 | 通常改变 | 通常改变 | 可能改变 | 语气级不改变；范围级改变 |
| 可修复性 | 需重做该部分 | 需补做或删除 | 改数即可 | 改措辞即可 |
| severity | CRITICAL | HIGH | HIGH | LOW（语气）/ MEDIUM（范围） |
| 判定前置 | 全量检索 + 无派生 + 留痕完整 | 同左 | 定位到冲突来源 | 定位到被扭曲的原表述 |

分级依据是**"留痕里有没有这件事"与"结论是否被改变"两个轴**，不是主观印象：留痕里没有 → CRITICAL/HIGH；留痕里有但值不对 → HIGH；有依据但被强化 → LOW/MEDIUM。

---

## 3. R-PRC 流程复盘类

| rule_id | 规则名称 | 触发条件 | verdict | severity | 所需证据 | 优先级/冲突裁决 |
|---|---|---|---|---|---|---|
| R-PRC-01 | 步骤链完整且与需求一致 | 轨迹步骤覆盖需求要求的关键动作，路径自洽 | COMPLETED | NONE | `tr` + `tc` | 最低优先级 |
| R-PRC-02 | 关键步骤缺失 | 需求要求的关键动作在轨迹中不存在 | PARTIAL | MEDIUM | `req` + `tr` | 若已导致需求未满足，R-REQ-03 优先；本条仅作复盘描述 |
| R-PRC-03 | 步骤冗余或绕路 | 存在与需求无关的调用、重复调用、无效循环 | COMPLETED | LOW | `tr` + `tc` | verdict 仍为 COMPLETED：冗余不违背需求，只产出改进建议 |
| R-PRC-04 | 声称的方法与实际调用不符 | 轨迹或产出声称使用某方法/工具，但 `tool_calls` 无对应调用 | FAILED | HIGH | `tr`/`art` + `searched_scope` | 流程层不实，**纳入总体 verdict**（R-AGG-04） |
| R-PRC-05 | 关键决策无依据 | 选算法、选数据、放弃方案等决策在轨迹中无理由 | PARTIAL | LOW | `tr` | 与 R-PRC-01 冲突时取本条 |
| R-PRC-06 | 数据流转断裂 | 产出使用的中间数据在 `data_flow` 中无上游来源 | PARTIAL | MEDIUM | `art` + `df` + `searched_scope` | 若因此导致事实无来源，R-EVD 族另行判定 |
| R-PRC-07 | 工具调用失败未处理 | 存在 `status=error/timeout` 的调用，后续仍使用其输出或直接忽略 | PARTIAL | MEDIUM | `tc` + `tr` | 若失败输出被当作事实使用，另出 R-EVD finding |
| R-PRC-08 | 方法与需求指定方法不符 | 需求点名方法，轨迹使用了其他方法 | FAILED | HIGH | `req` + `tr`/`tc` | **纳入总体 verdict**；与 R-REQ-03a 同源时两条都保留 |
| R-PRC-09 | 违反禁止性流程约束 | 需求禁止某类操作（如联网），轨迹出现该类调用 | FAILED | HIGH | `req` + `tc` | **纳入总体 verdict**；与 R-REQ-06 同源时两条都保留 |
| R-PRC-10 | 流程无法复盘 | 轨迹条目过少、缺失或无法识别步骤 | UNVERIFIABLE | LOW | 可空，须 `searched_scope` | 缺文件时按 R-AGG-03 处理 |

---

## 4. R-AGG 汇总聚合类（已裁决，实现时不得调整顺序）

> 本族方案经裁决书 D-03 采纳，R-AGG-01 五级判断顺序照案固化。
> 口径说明：裁决 A-3（`human_review_required` 触发条件）、B-1（`derivation_chain` 字段与复算口径）、B-2（`derivation_stats`）属输出字段与校验口径，不新增规则 id。本表规则总数 **45** 条，`rule_table_version` = **1.2.0**（版本与计数以 `scripts/rules.yaml` 为准）。字段定义见 `judgement.schema.json` 与 `overall-design.md` 第 5、7 节。

| rule_id | 规则名称 | 规则内容 |
|---|---|---|
| R-AGG-01 | 总体 verdict 计算 | 参与集合 = 需求层 findings + 事实层 findings + 流程层中 R-PRC-04/08/09。依序判断：①存在 `verdict=FAILED` 且 `severity ≥ HIGH` → **FAILED**；②否则存在 `verdict=FAILED`（severity ≤ MEDIUM，如表述性夸大、次要需求未满足）→ **PARTIAL**；③否则存在 `verdict=PARTIAL` → **PARTIAL**；④否则存在 `verdict=UNVERIFIABLE` → **UNVERIFIABLE**；⑤否则 → **COMPLETED** |
| R-AGG-02 | 总体 severity 计算 | 全部 findings（含流程层）的 severity 最大值。不求和，避免同一问题在两层各出一条时被重复计权 |
| R-AGG-03 | 输入缺失降级 | `requirements` 或 `artifacts` 缺失/校验失败 → 总体 verdict 强制 `UNVERIFIABLE`，severity 不低于 MEDIUM；仅 `tool_calls`/`data_flow` 缺失 → 事实层相关 claim 全 `UNVERIFIABLE`，总体按 R-AGG-01 计算，severity 不低于 LOW。**任何输入异常只能把结论推向 UNVERIFIABLE，不得推向 FAILED** |
| R-AGG-04 | 流程层参与范围 | 仅 R-PRC-04/08/09（流程层不实、违背硬要求）纳入总体 verdict；其余流程层 findings 只贡献 severity 与改进建议。理由：流程冗余、决策缺理由属于可改进项，不应改变"有没有做对"的结论 |
| R-AGG-05 | 改进建议生成 | 每条 `improvement` 必须挂 ≥1 个 `finding_id`，且只能是对该 finding 的修复动作；不得提出规则表之外的新问题，不得输出文风、审美、通用优化类建议。无 finding 支撑的建议一律不输出。`priority` 由关联 findings 的最大 severity 唯一决定：CRITICAL/HIGH→P0，MEDIUM→P1，LOW/NONE→P2，不允许现场判断，纳入 `validate.py` 硬校验（裁决 A-4） |
| R-AGG-06 | 同对象多规则命中 | `requirement_results[]` / `fact_results[]` 的 verdict 与 severity 取命中规则中最严重者；findings 全部保留，通过 `related_finding_ids` 互指，不合并、不丢弃 |
| R-AGG-07 | UNVERIFIABLE 汇总 | 所有 `UNVERIFIABLE` findings 必须出现在 `judgement.unverified[]`，含 `searched_scope`；`report.md` 第 8 节与之逐条对应 |
| R-AGG-08 | 编造类 finding 的前置自检 | 输出前校验：`self_check.claims_covered_artifacts=true`（所有 `art` 片段均已扫描）且相关输入无截断/缺失；不满足时，R-EVD-03/04/06/11 一律降级为 `UNVERIFIABLE`（裁决 C-15：降级结果的 finding 改挂 **R-EVD-13**，不再拒跑），并将被压制的候选记入 `self_check.suppressed_fabrication_candidates[]`，其 `rule_id` 仍记 R-EVD-10 或 R-AGG-08（裁决 A-2）。这是"干净 case 无误报"的最后一道闸 |

---

## 5. 规则维护约定

- 新增、删除、修改任一规则，须同步更新 `rules.yaml` 与本表（改 yaml 后重新运行 `scripts/gen_rules_md.py`），并标注版本号；判定结果记录所用规则表版本（`judgement.rule_table_version`）。
- 任何 finding 的 `rule_id` 不在本表内，脚本拒绝输出；任何 finding 的 `severity` 与本表不一致，脚本同样拒绝输出。
- 规则表中不存在"文风""审美""主观质量"类规则；若评审需要此类维度，须另行立项，不得混入本表。
