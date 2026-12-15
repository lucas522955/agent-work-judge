# 第一阶段反馈：agent-work-judge 设计三件套

汇报对象：总工程师
交付根目录：`D:\ai agent work judge\design\`
阶段：第一阶段（纯设计，未写任何实现代码）

---

## 1. 完成清单（对照派发指令第 4 节）

| 交付物 | 状态 | 说明 |
|---|---|---|
| `design\overall-design.md` | 完成 | 流水线七步、模块职责、三层判定、证据回溯与编造判定机制、scripts/ 预案、report.md 章节结构、错误与降级策略 |
| `design\rules-table.md` | 完成 | 4 族共 44 条（R-REQ 11 条：8 条判定规则 + 3 条标注规则；R-EVD 15 条；R-PRC 10 条；R-AGG 8 条），含编造分级标准与冲突裁决 |
| `design\schema\manifest.schema.json` | 完成 | case 目录索引，含最小合法示例 |
| `design\schema\requirement.schema.json` | 完成 | 含 source_sentence / explicit / derived 三类条目与派生合法性约束 |
| `design\schema\trace.schema.json` | 完成 | 执行轨迹 |
| `design\schema\tool-call.schema.json` | 完成 | 含 `output_truncated` 截断标记 |
| `design\schema\data-flow.schema.json` | 完成 | 含 from/to 端点、transform、derived_from |
| `design\schema\artifact.schema.json` | 完成 | 产出片段化，带 locator |
| `design\schema\judgement.schema.json` | 完成 | 含 findings、三层结果、unverified、improvements、overall、self_check、input_errors |
| `design\feedback.md` | 完成 | 本文件 |

自检结果：

- 7 个 schema 均为 draft 2020-12，字段带 description，id 引用关系在 description 中写明，各附最小合法示例；已通过 JSON 语法解析校验。
- 未使用外部服务依赖，未出现联网检索、外部 API。
- 未改动指令第 2、3 节锁定内容。
- 未产出任何 Python 脚本或规则引擎代码。

## 2. 第 5 节验收标准的支撑方式

| 验收标准 | 设计中的支撑 |
|---|---|
| 1 端到端跑通且符合 schema | 输入输出全部 schema 化；输出前强制 schema 校验，不通过不落盘 |
| 2 注入伪造数据必须检出并分级 | R-EVD-03/04/05a/05b/06/11 覆盖编造分级；分级依据是"留痕里有没有这件事"与"结论是否被改变"两个轴 |
| 3 每条结论附证据 id | finding 的 `evidence_ids` 强制非空（UNVERIFIABLE 除外，且须 `searched_scope`）；`clm → art → tc/df` 链路由 schema 约束 |
| 4 结论与规则表逐条对应 | `rule_id` 白名单校验 + `severity` 与规则表映射列一致性校验，不一致即拒绝输出 |
| 5 干净 case 无误报 | 三道闸：抽取范围限定、归一化与派生复算优先、R-EVD-10 截断/缺失压制编造结论；另有 R-AGG-08 输出前自检 |

## 3. 待裁决清单

以下为指令未覆盖或存在分歧的决策点，本阶段未擅自定案，均按"建议方案"写入设计，请裁决。

| 编号 | 分歧点 | 建议方案 | 理由 |
|---|---|---|---|
| D-01 | 事实层要求给"有来源/证据缺失/疑似编造"三态，但 verdict 只有四个枚举值 | 三态映射到 verdict（COMPLETED / UNVERIFIABLE / FAILED），另设冗余字段 `fact_outcome` 保留三态可读性 | 不破坏封闭枚举，同时不丢三态信息；若不采纳冗余字段，verdict 已足够区分 |
| D-02 | 关键事实与改进建议需要 id，指令 id 规范只覆盖输入条目与 finding | 新增 `clm-xxx`（关键事实）、`imp-xxx`（改进建议），属评估器派生对象，不占输入 id 空间 | 事实层判定对象必须有稳定标识，否则无法在 finding 中挂载 |
| D-03 | 总体结论聚合方式 | R-AGG-01：存在 FAILED 且 severity≥HIGH → FAILED；存在 FAILED（≤MEDIUM）→ PARTIAL；存在 PARTIAL → PARTIAL；存在 UNVERIFIABLE → UNVERIFIABLE；否则 COMPLETED。severity 取全部 findings 的最大值 | 兼顾"编造必判失败"与"低风险问题不把整体打穿"；用 max 不用求和，避免重复计权 |
| D-04 | 流程层是否影响总体 verdict | 仅 R-PRC-04/08/09（流程层不实、违背硬要求）纳入总体 verdict，其余流程层只贡献 severity 与改进建议 | 流程冗余、决策缺理由属可改进项，不应改变"有没有做对"的结论 |
| D-05 | 需求 `criticality`（core/secondary）如何标注 | R-REQ-00：原文含必须/一定/务必/不得/只能或为需求主干谓语记 core，其余 secondary；派生需求默认 secondary | 严重度不能拍脑袋，必须有可复述的标注规则 |
| D-06 | 数值比对容差与可复算运算集合 | 容差取产出给出末位单位的一半；允许求和、均值、占比、增长率、差值五类派生 | 需明确口径，否则"是否超容差"会变成主观判断 |
| D-07 | 1024 与 1000 两种进制口径 | 视为等价，记为观察项，不判编造 | 两种口径在实践中都常见，判编造会误报 |
| D-08 | manifest 的 sha256 是否必填 | 设计为可选：存在则强校验，不存在只记 warning | 手工构造的 case 成本低；但证据完整性保障会相应减弱，请裁决 |
| D-09 | 隐式需求派生是否设数量上限 | 不设硬上限，但要求每条派生有来源句与一句派生理由；当派生条数超过显式条数时在报告第 2 节提示 | 防过度派生，同时避免硬上限误伤合理派生 |
| D-10 | "表述性夸大"归入哪一类 | 归入疑似编造的低等级子类（R-EVD-05a 语气级 LOW、R-EVD-05b 范围级 MEDIUM） | 指令要求事实层只给三种结果；夸大确实超出留痕支撑范围。若总工希望单列第四态，需同步改 D-01 |
| D-11 | 留痕不全（截断/缺失/校验失败）时是否允许判编造 | 不允许，强制 UNVERIFIABLE（R-EVD-10，并压制 R-EVD-03/04/06/11） | 这是"干净 case 无误报"的关键闸门，代价是检出率下降；请确认是否接受该取舍 |
| D-12 | 改进建议是否可包含"补证据"类动作 | 允许写描述性建议（如"删除或补证该数字"），但不要求执行、也不代为执行 | 与"只评估不重做"不冲突，建议本身只是结论的修复方向 |
| D-13 | 是否需要人工复核标记 | 建议在 judgement 中增加 `human_review_required`（存在 CRITICAL 判定时为 true） | 涉及最高风险等级时留人工闸口；本阶段未写入 schema，待裁决后再加 |
| D-14 | 规则表机器可读副本的同步方式 | `scripts/rules.yaml` 为唯一真源，`rules-table.md` 由其生成 | 避免两处规则不一致导致 severity 校验失效 |

## 4. 偏离说明

无实质偏离。以下为对指令的细化补充，供确认：

1. `requirements.json` 的 items 中增加了 `kind=source_sentence` 条目，用于承载"原始需求中的来源句证据 id"。这是指令 3.1"derived 必须挂来源句证据 id"的落地方式，未改变需求条目的判定口径。
2. `data_flow` 增加 `payload_kind=user_provided` 与 `origin_evidence_ids`，用于标记留痕中记录的用户提供输入。约束是必须指向留痕内条目，不引入留痕之外的数据，与硬约束 2 不冲突。
3. `judgement.json` 增加 `self_check` 与 `input_errors` 两个顶层块，用于承载自检与降级记录，不参与 verdict 判定。

## 5. 第二阶段建议

- 规则表先落 `rules.yaml`，再实现 severity 与 rule_id 的硬校验，这是防止"规则外理由"最省力的一环。
- 验收用的两组 case 建议同时准备：一组干净 case（证据链完整），一组注入伪造 case（分别注入关键数字编造、引用编造、表述夸大、截断留痕四种），用于分别验证检出与不误报。
