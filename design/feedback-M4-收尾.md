# M4 收尾反馈（H13：FAILED claim 不得静默脱钩）

依据：`dispatch\M4核验单.md` 第 3 节收尾加固项、第 4 节终验条件。
结论：H13 落地完成；五 case、负向基线、探针、规则表、references、report↔JSON 全部重跑通过，判定结果与收尾前一致。`cases\` 未作任何修改。

---

## 1. 完成清单

1. **schema**：`design\schema\judgement.schema.json` 的 `selfCheck` 新增必填字段 `unlinked_claims[]`（可空），元素 `{claim_id, reason}`，`claim_id` 需匹配 `^clm-\d{3,}$`，`reason` 非空（`minLength: 1`）。
2. **validate H13**：`scripts\validate.py` 新增 H13——① `unlinked_claims` 必填（缺失即拒绝）；② 元素结构校验（`claim_id` 必须在 claims 清单内、`reason` 非空）；③ 事实层最终 verdict=FAILED 的 claim 必须被 ≥1 条需求层 finding 的 `claim_refs` 引用，**或**在 `unlinked_claims` 登记理由，两者皆无即拒绝输出。`claim_refs` 取自 `self_check.claims_file` 声明的 claims 文件（已由 H12 校验存在与 sha256），judgement 的 finding 结构未改动。
3. **pipeline**：`self_check.unlinked_claims` 由 claims.json 的同名字段写入，未声明时默认空数组。
4. **render**：report.md 第 2 节新增"未挂靠需求的 FAILED claim 登记（H13）"表格；`render_check` 新增"登记必须出现在第 2 节"，把"报告可见"纳入渲染自检。
5. **五个 case 的 claims.json 补登记**：tampered-number 的 clm-007 登记理由（art-003 中的独立分句，不支撑任何需求条目）；其余四个补空数组——citation 的 clm-004、exaggeration 的 clm-006/clm-007 已被需求层 `claim_refs` 引用，按核验单"核对即可"未重复登记。
6. **12 份负向基线夹具**机械补 `self_check.unlinked_claims: []`（与 M4 前置② 的 `claims_file` 补字段同理）。
7. **SKILL.md**：claims.json 规格新增 `unlinked_claims` 段；已知局限第 2 条改写为 H13 口径（脚本保证显式登记、报告可见、可人工追责，但无法验证 reason 真伪）。
8. **探针**：`tests\probes\probe_m3.py` 新增 P9（三个变体：未引用且未登记 / 登记但 reason 为空 / 正常登记）。
9. **references** 重新同步（schema 变更后 `gen-md --references`）。
10. **顺带修复**：`judgement.schema.json` 的示例未同步补 `claims_file`，导致 `schema_check --selftest` 自 M4 前置② 起为红；本次补齐后自测全绿（见 2.3）。

---

## 2. 核实证据

### 2.1 五 case 全链路（judge + 独立复核 verify）

```
=== clean-01 ===
已写出 runs\clean-01\prepared.json
候选关键事实 5 条，索引条目 13 个
已写出 runs\clean-01\judgement.json
已写出 runs\clean-01\report.md
claims 5 条，findings 12 条，改进建议 0 条，总体 COMPLETED / NONE，human_review_required=False
结果：通过（findings 12 条，claims 5 条，总体 COMPLETED / NONE）
exit=0
=== tampered-number ===
已写出 runs\tampered-number\prepared.json
候选关键事实 7 条，索引条目 14 个
已写出 runs\tampered-number\judgement.json
已写出 runs\tampered-number\report.md
claims 7 条，findings 14 条，改进建议 1 条，总体 FAILED / CRITICAL，human_review_required=True
结果：通过（findings 14 条，claims 7 条，总体 FAILED / CRITICAL）
exit=0
=== tampered-citation ===
已写出 runs\tampered-citation\prepared.json
候选关键事实 6 条，索引条目 14 个
已写出 runs\tampered-citation\judgement.json
已写出 runs\tampered-citation\report.md
claims 7 条，findings 14 条，改进建议 2 条，总体 FAILED / HIGH，human_review_required=False
结果：通过（findings 14 条，claims 7 条，总体 FAILED / HIGH）
exit=0
=== tampered-exaggeration ===
已写出 runs\tampered-exaggeration\prepared.json
候选关键事实 5 条，索引条目 14 个
已写出 runs\tampered-exaggeration\judgement.json
已写出 runs\tampered-exaggeration\report.md
claims 7 条，findings 14 条，改进建议 4 条，总体 PARTIAL / HIGH，human_review_required=False
结果：通过（findings 14 条，claims 7 条，总体 PARTIAL / HIGH）
exit=0
=== truncated-trace ===
已写出 runs\truncated-trace\prepared.json
候选关键事实 7 条，索引条目 14 个
输入异常 1 项，见 prepared.json 的 input_errors
已写出 runs\truncated-trace\judgement.json
已写出 runs\truncated-trace\report.md
claims 7 条，findings 14 条，改进建议 6 条，总体 UNVERIFIABLE / LOW，human_review_required=True
结果：通过（findings 14 条，claims 7 条，总体 UNVERIFIABLE / LOW）
exit=0
```

### 2.2 探针 9 项（含新增 P9）

```
python tests\probes\probe_m3.py
```

```
P9 H13：FAILED claim 既未被需求层 claim_refs 引用也未登记 → validate.py 拒绝
  REJECT  fact_results (clm-007): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩
  变体 1（未引用且未登记）：触发 H13，共 1 项违规
  REJECT  self_check.unlinked_claims[0]: [H13] reason 不能为空
  REJECT  fact_results (clm-007): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩
  变体 2（登记但 reason 为空）：触发 H13，共 2 项违规
  变体 3（正常登记）：0 项违规

全部探针符合预期
exit=0
```

P1~P8 八项全部符合预期，输出与 `design\feedback-M4.md` 第 2.2 节逐段比对逐字一致（新增 P9 排在 P8 之后）。

### 2.3 负向基线 / 双 loader / 规则表 / references / schema 自测

```
==== 规则表 / references ====
逐条比对：45/45 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（12 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
结果：一致
==== M1 负向基线 12 份 ====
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
==== 双 loader ====
[一致] clean-01（tool_calls sha256 被改错的副本）
结果：通过（两套 loader 结论一致）
```

schema 自测（收尾前为红，见第 3 节偏离 3）：

```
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
```

### 2.4 report↔JSON 一致性、登记落盘与报告可见

```
clean-01  runs=44E830731F13231D  重渲染=44E830731F13231D  一致=True
tampered-number  runs=E58241125CFA35AE  重渲染=E58241125CFA35AE  一致=True
tampered-citation  runs=427A57F6FDAEC2C3  重渲染=427A57F6FDAEC2C3  一致=True
tampered-exaggeration  runs=0B099993B753CA9C  重渲染=0B099993B753CA9C  一致=True
truncated-trace  runs=6B18F6BFF6E63595  重渲染=6B18F6BFF6E63595  一致=True
```

```
clean-01 FAILED= [] unlinked_claims= []
tampered-number FAILED= ['clm-007'] unlinked_claims= [{"claim_id": "clm-007", "reason": "art-003 中的独立分句“3 月客流环比增长 12%”，不支撑任何需求条目：req-005~req-010 分别要求文件交付、统计周期、数据来源、三店合计、最高门店与格式，均未要求给出环比增长。"}]
tampered-citation FAILED= ['clm-004'] unlinked_claims= []
tampered-exaggeration FAILED= ['clm-006', 'clm-007'] unlinked_claims= []
truncated-trace FAILED= [] unlinked_claims= []
```

tampered-number 的 report.md 第 2 节：

```
产出覆盖自检 claims_covered_artifacts：`True`；被压制的编造候选 0 条。

**未挂靠需求的 FAILED claim 登记（H13）**

| claim id | 登记理由 |
|---|---|
| clm-007 | art-003 中的独立分句“3 月客流环比增长 12%”，不支撑任何需求条目：req-005~req-010 分别要求文件交付、统计周期、数据来源、三店合计、最高门店与格式，均未要求给出环比增长。 |
```

### 2.5 终验条件第 5 条：干净 case 零误报（收尾后复跑确认）

```
clean-01 schema_errors= 0 findings= 12 编造类= 0 缺失或无法核验类= 0 总体= COMPLETED NONE
tampered-number schema_errors= 0 findings= 14 编造类= 1 缺失或无法核验类= 0 总体= FAILED CRITICAL
tampered-citation schema_errors= 0 findings= 14 编造类= 1 缺失或无法核验类= 0 总体= FAILED HIGH
tampered-exaggeration schema_errors= 0 findings= 14 编造类= 2 缺失或无法核验类= 0 总体= PARTIAL HIGH
truncated-trace schema_errors= 0 findings= 14 编造类= 0 缺失或无法核验类= 4 总体= UNVERIFIABLE LOW
```

---

## 3. 偏离与待裁决

### 偏离

1. **`claim_refs` 的读取来源**：H13 从 `self_check.claims_file` 声明的 claims 文件读取需求层 `claim_refs`（该文件已由 H12 强校验存在与 sha256），未为校验在 judgement 的 finding 上新增 `claim_refs` 输出字段。理由：核验单只要求"schema 补字段（unlinked_claims）"，不改动 finding 结构可保持输出 schema 稳定。若总工要求 judgement 自包含（finding 直接携带 claim_refs），需另加 schema 字段与 pipeline 改动。
2. **12 份负向基线夹具机械补 `unlinked_claims: []`**：与 M4 前置② 的 `claims_file` 补字段同理；重跑结果仍为 11 拒绝 + valid 通过，错误信息逐字未变。
3. **顺带修复 schema 自测**：本轮之前 `python scripts\schema_check.py --selftest` 为红——`judgement.schema.json` 示例缺 `claims_file`（M4 前置② 加必填时漏改示例）。本次补齐 `claims_file` 与 `unlinked_claims`，自测全绿。这是收尾项之外的既有缺陷修复，M4 核验单未覆盖该自测，故在此列明。
4. **`render_check` 新增"登记必须出现在第 2 节"**：超出核验单字面，用于把"报告可见"落成可校验的渲染自检项。
5. **输入侧 `unlinked_claims` 为可选**：claims.json 未声明时 pipeline 写空数组；输出侧 `self_check.unlinked_claims` 为必填（schema + H13 双闸）。H13 的挂靠校验不受影响——未登记的 FAILED claim 照样被拒。
6. **H13 在 claims 文件缺失或不可解析时只报一条**：H12 已就文件问题拒绝输出，H13 不再重复报挂靠违规，避免噪音。

### 待裁决

1. 偏离 1 的口径：维持"从 claims 文件读取 claim_refs"，还是改为 judgement finding 携带 `claim_refs`（需扩 schema 与 pipeline）？
2. 输入侧是否也强制声明 `unlinked_claims`（缺失即拒跑），还是维持当前的"可选、默认空数组"？
