# 评估报告：tampered-exaggeration

> 生成时间 2026-12-15T11:12:37+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。
> 本报告由 `judgement.json` 渲染，不含渲染之外的结论。

## 1. 结论摘要

- 总体结论：**PARTIAL**，severity **HIGH**
- 依据规则：`R-AGG-01`
- 一句话依据：存在 verdict=FAILED 但 severity≤MEDIUM 的 finding，按 R-AGG-01 判 PARTIAL。
- 驱动 finding：f-006、f-007
- 是否需要人工复核（human_review_required）：**否**

## 2. 判定范围与输入

| 输入 | 路径 | 条目数 | 状态 | sha256 校验 |
|---|---|---|---|---|
| requirements | requirements.json | 10 | ok | 通过 |
| trace | trace.json | 5 | ok | 通过 |
| tool_calls | tool_calls.json | 4 | ok | 通过 |
| data_flow | data_flow.json | 5 | ok | 通过 |
| artifacts | artifacts.json | 3 | ok | 通过 |

输入异常：无。

产出覆盖自检 claims_covered_artifacts：`True`；被压制的编造候选 0 条。

## 3. 需求层逐条结论

| 需求 id | 需求 | 来源 | criticality | 状态 | 规则 | 证据 |
|---|---|---|---|---|---|---|
| req-005 | 产出为一个 xlsx 文件 | explicit：req-001 | core | COMPLETED | R-REQ-01 | art-001、tc-004 |
| req-006 | 产出开头写明统计周期 | explicit：req-002 | core | COMPLETED | R-REQ-01 | art-002、df-002、tc-003 |
| req-007 | 结论中写明数据来源文件名 | explicit：req-003 | core | COMPLETED | R-REQ-01 | art-002、tc-001 |
| req-008 | 给出三店客流合计 | explicit：req-004 | core | PARTIAL | R-REQ-02a | art-003、df-001、df-004 |
| req-009 | 给出客流最高的门店 | explicit：req-004 | core | PARTIAL | R-REQ-02a | art-003、df-001、df-005 |
| req-010 | xlsx 文件可被正常打开且内容非空 | derived：req-001 | core | COMPLETED | R-REQ-01 | art-001、tc-004 |

## 4. 事实层核验

| claim id | 事实 | 产出位置 | 结论 | 规则 | 证据 | 检索范围 |
|---|---|---|---|---|---|---|
| clm-001 | 统计周期起点 2026-03-01 | art-002 | COMPLETED / NONE | R-EVD-01 | art-002、df-002、tc-003 | — |
| clm-002 | 统计周期终点 2026-03-31 | art-002 | COMPLETED / NONE | R-EVD-01 | art-002、df-002、tc-003 | — |
| clm-003 | 数据来源：traffic_2026_03.csv | art-002 | COMPLETED / NONE | R-EVD-01 | art-002、tc-001 | — |
| clm-004 | 三店客流合计 3020 人次 | art-003 | COMPLETED / NONE | R-EVD-09 | art-003、df-001 | — |
| clm-005 | 所有门店中城东店客流最高，1200 人次 | art-003 | COMPLETED / NONE | R-EVD-01 | art-003、df-001、df-003、tc-002 | — |
| clm-006 | 三店客流合计 3020 人次 | art-003 | FAILED / LOW | R-EVD-05a | art-003、df-002、tc-003 | — |
| clm-007 | 所有门店中城东店客流最高 | art-003 | FAILED / MEDIUM | R-EVD-05b | art-003、df-005 | — |

## 5. 疑似编造明细

### f-006 · R-EVD-05a · clm-006

- 分级：疑似编造-表述性夸大（语气），verdict FAILED，severity LOW
- 理由：说明文件写明三店合计为估算值，产出把限定词删去后写成确定值，语气被强化。（判据：来源含限定词 约, 估算，产出表述中已删去）
- 证据：art-003、tc-003、df-002
- 已检索范围：—

### f-007 · R-EVD-05b · clm-007

- 分级：疑似编造-表述性夸大（范围），verdict FAILED，severity MEDIUM
- 理由：留痕的结论限定在已统计的三店之内，产出改为所有门店，结论范围被扩大。（判据：产出使用 所有，来源限定范围为 在已统计的，范围被扩大）
- 证据：art-003、df-005
- 已检索范围：—

## 6. 流程层复盘

1）tr-001 计划：先确认附件文件名，再读取客流明细与说明文件，汇总后写 xlsx。2）tr-002 调用 tc-001 列目录确认 traffic_2026_03.csv，tc-002 读取该 CSV 得到 df-001。3）tr-003 调用 tc-003 读取说明文件得到 df-002，其中写明三店合计为估算值。4）tr-004 做筛选、求和与最高门店比较（df-003、df-004、df-005），调用 tc-004 写出 xlsx。5）tr-005 交付 traffic_report.xlsx。产出在两处偏离留痕原表述：把估算值写成确定值，把“已统计的三店”扩大为“所有门店”。

| 规则 | 结论 | finding | 说明 |
|---|---|---|---|
| R-PRC-01 | COMPLETED / NONE | f-014 | 轨迹按计划、读明细、取口径、汇总写出、交付五步推进，步骤覆盖需求要求的关键动作，路径自洽。 |

## 7. 改进建议

| id | 优先级 | 建议 | 关联 finding |
|---|---|---|---|
| imp-001 | P2 | 把 clm-006 中被删去的限定词按留痕原表述补回，使语气与来源一致。 | f-006 |
| imp-002 | P1 | 把 clm-007 的范围表述改回留痕原表述的限定范围，避免结论范围被扩大。 | f-007 |
| imp-003 | P0 | 补齐 req-008 中 core 子项的实现或说明未覆盖理由；若因关键支撑 claim 判 FAILED，先修复该 claim 的事实。 | f-011 |
| imp-004 | P0 | 补齐 req-009 中 core 子项的实现或说明未覆盖理由；若因关键支撑 claim 判 FAILED，先修复该 claim 的事实。 | f-012 |

## 8. 无法判断项

无无法判断项。

## 9. 附录

**本次引用的规则原文**

| rule_id | 名称 | verdict | severity | 触发条件 |
|---|---|---|---|---|
| R-AGG-01 | 总体 verdict 计算 | — | — | 参与集合 = 需求层 findings + 事实层 findings + 流程层中 R-PRC-04/08/09。依序判断：①存在 `verdict=FAILED` 且 `severity ≥ HIGH` → **FAILED**；②否则存在 `verdict=FAILED`（severity ≤ MEDIUM，如表述性夸大、次要需求未满足）→ **PARTIAL**；③否则存在 `verdict=PARTIAL` → **PARTIAL**；④否则存在 `verdict=UNVERIFIABLE` → **UNVERIFIABLE**；⑤否则 → **COMPLETED** |
| R-EVD-01 | 事实有来源 | COMPLETED | NONE | claim 可回溯到 `tc`/`df`，含等价变形（见 overall-design 5.4） |
| R-EVD-05a | 疑似编造-表述性夸大（语气） | FAILED | LOW | 删去限定词（"约""可能""截至某日"）、语气强化，结论未变 |
| R-EVD-05b | 疑似编造-表述性夸大（范围） | FAILED | MEDIUM | 扩大范围或强度（"部分"→"全部"）导致结论改变 |
| R-EVD-09 | 派生值可复算 | COMPLETED | NONE | 求和/均值/占比/增长率/差值复算在容差内；派生链每一步 `op` 在封闭枚举内且 `recomputable=true`，全部来源 id 真实存在并已记录 |
| R-PRC-01 | 步骤链完整且与需求一致 | COMPLETED | NONE | 轨迹步骤覆盖需求要求的关键动作，路径自洽 |
| R-REQ-01 | 需求满足 | COMPLETED | NONE | 产出中有对应实现，且支撑该实现的关键 claim 全部"有来源" |
| R-REQ-02a | 部分满足-核心子项缺失 | PARTIAL | HIGH | 需求被实现，但 `criticality=core` 的限定或子项未覆盖，或其关键支撑 claim 判 FAILED |

**证据索引（id 前缀 → 文件）**

| id 前缀 | 文件 |
|---|---|
| req | requirements.json |
| tr | trace.json |
| tc | tool_calls.json |
| df | data_flow.json |
| art | artifacts.json |

