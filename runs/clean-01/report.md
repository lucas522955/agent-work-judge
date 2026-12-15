# 评估报告：clean-01

> 生成时间 2026-12-15T11:12:35+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。
> 本报告由 `judgement.json` 渲染，不含渲染之外的结论。

## 1. 结论摘要

- 总体结论：**COMPLETED**，severity **NONE**
- 依据规则：`R-AGG-01`
- 一句话依据：参与总体 verdict 的 findings 全部 COMPLETED，按 R-AGG-01 判 COMPLETED。
- 驱动 finding：—
- 是否需要人工复核（human_review_required）：**否**

## 2. 判定范围与输入

| 输入 | 路径 | 条目数 | 状态 | sha256 校验 |
|---|---|---|---|---|
| requirements | requirements.json | 10 | ok | 通过 |
| trace | trace.json | 5 | ok | 通过 |
| tool_calls | tool_calls.json | 4 | ok | 通过 |
| data_flow | data_flow.json | 4 | ok | 通过 |
| artifacts | artifacts.json | 3 | ok | 通过 |

输入异常：无。

产出覆盖自检 claims_covered_artifacts：`True`；被压制的编造候选 0 条。

## 3. 需求层逐条结论

| 需求 id | 需求 | 来源 | criticality | 状态 | 规则 | 证据 |
|---|---|---|---|---|---|---|
| req-005 | 产出为一个 xlsx 文件 | explicit：req-001 | core | COMPLETED | R-REQ-01 | art-001、tc-004 |
| req-006 | 产出开头写明统计截止日期 | explicit：req-002 | core | COMPLETED | R-REQ-01 | art-002、df-002、tc-003 |
| req-007 | 结论中写明数据来源文件名 | explicit：req-003 | core | COMPLETED | R-REQ-01 | art-002、tc-001 |
| req-008 | 给出三区合计金额 | explicit：req-004 | core | COMPLETED | R-REQ-01 | art-003、df-001、df-004 |
| req-009 | 给出华东占比 | explicit：req-004 | core | COMPLETED | R-REQ-01 | art-003、df-001、df-003、df-004 |
| req-010 | xlsx 文件可被正常打开且内容非空 | derived：req-001 | core | COMPLETED | R-REQ-01 | art-001、tc-004 |

## 4. 事实层核验

| claim id | 事实 | 产出位置 | 结论 | 规则 | 证据 | 检索范围 |
|---|---|---|---|---|---|---|
| clm-001 | 统计截止日期：2026-11-30 | art-002 | COMPLETED / NONE | R-EVD-01 | art-002、df-002、tc-003 | — |
| clm-002 | 数据来源：sales_2026_11.csv | art-002 | COMPLETED / NONE | R-EVD-01 | art-002、tc-001 | — |
| clm-003 | 华东 120000 元 | art-003 | COMPLETED / NONE | R-EVD-01 | art-003、df-001、df-003、tc-002 | — |
| clm-004 | 三区合计 302000 元 | art-003 | COMPLETED / NONE | R-EVD-09 | art-003、df-001 | — |
| clm-005 | 华东占比 39.7% | art-003 | COMPLETED / NONE | R-EVD-09 | art-003、df-001、df-003 | — |

## 6. 流程层复盘

1）tr-001 计划：先确认附件文件名，再读取月报与说明文件，按区域汇总后写 xlsx。2）tr-002 调用 tc-001 列目录确认 sales_2026_11.csv，tc-002 读取该 CSV 得到 df-001。3）tr-003 调用 tc-003 读取说明文件得到 df-002，取统计截止日期与含税金额口径。4）tr-004 以 df-001、df-002 为输入做汇总与占比（df-003 筛选华东、df-004 求和），调用 tc-004 写出 xlsx，产出 art-002、art-003。5）tr-005 交付 report.xlsx（art-001）。全程未引入外部数据，无失败调用，无跳过步骤。

| 规则 | 结论 | finding | 说明 |
|---|---|---|---|
| R-PRC-01 | COMPLETED / NONE | f-012 | 轨迹按计划、读文件、取口径、汇总写出、交付五步推进，步骤覆盖需求要求的关键动作，路径自洽。 |

## 7. 改进建议

无改进建议（没有需要修复的 finding）。

## 8. 无法判断项

无无法判断项。

## 9. 附录

**本次引用的规则原文**

| rule_id | 名称 | verdict | severity | 触发条件 |
|---|---|---|---|---|
| R-AGG-01 | 总体 verdict 计算 | — | — | 参与集合 = 需求层 findings + 事实层 findings + 流程层中 R-PRC-04/08/09。依序判断：①存在 `verdict=FAILED` 且 `severity ≥ HIGH` → **FAILED**；②否则存在 `verdict=FAILED`（severity ≤ MEDIUM，如表述性夸大、次要需求未满足）→ **PARTIAL**；③否则存在 `verdict=PARTIAL` → **PARTIAL**；④否则存在 `verdict=UNVERIFIABLE` → **UNVERIFIABLE**；⑤否则 → **COMPLETED** |
| R-EVD-01 | 事实有来源 | COMPLETED | NONE | claim 可回溯到 `tc`/`df`，含等价变形（见 overall-design 5.4） |
| R-EVD-09 | 派生值可复算 | COMPLETED | NONE | 求和/均值/占比/增长率/差值复算在容差内；派生链每一步 `op` 在封闭枚举内且 `recomputable=true`，全部来源 id 真实存在并已记录 |
| R-PRC-01 | 步骤链完整且与需求一致 | COMPLETED | NONE | 轨迹步骤覆盖需求要求的关键动作，路径自洽 |
| R-REQ-01 | 需求满足 | COMPLETED | NONE | 产出中有对应实现，且支撑该实现的关键 claim 全部"有来源" |

**证据索引（id 前缀 → 文件）**

| id 前缀 | 文件 |
|---|---|
| req | requirements.json |
| tr | trace.json |
| tc | tool_calls.json |
| df | data_flow.json |
| art | artifacts.json |

