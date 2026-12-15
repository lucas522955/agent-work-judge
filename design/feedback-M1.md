# M1 反馈：规则真源与硬校验

里程碑：M1
交付：`scripts\rules.yaml`、`scripts\validate.py`，负向测试夹具 `tests\m1-negative\`
状态：已完成，**停线等待总工核实**。未开始 M2（无 loader/normalize/indexer 等模块）。

---

## 1. 完成清单

| M1 交付项 | 状态 | 说明 |
|---|---|---|
| `scripts\rules.yaml`（44 条规则唯一真源） | 完成 | 44 条，含 verdict / severity / requires_searched_scope / counts_toward_overall_verdict / fabrication 等机器可读字段；另含 enums、verdict_order、severity_order、priority_map、derivation_ops、tolerance |
| 硬校验一：rule_id 白名单 | 完成 | H1；并收紧为"必须 produces_finding=true"，标注/聚合规则不得作为判定理由 |
| 硬校验二：severity 与规则表一致 | 完成 | H2 |
| 硬校验三：evidence_ids 存在性（UNVERIFIABLE 例外 + searched_scope 强制） | 完成 | H3；searched_scope 强制集合与 schema 的 11 条规则集一致（已脚本比对） |
| A-4 优先级映射校验 | 完成 | H4；映射表写在 `rules.yaml` 的 `priority_map` |
| B-1 派生链校验（含 C-01 两条） | 完成 | H5；`#step-N` 的 N 必须小于本步 `step_index`，被引用步骤必须存在 |
| C-05 独立复算 | 完成 | H5；逐步独立复算，`recomputable` 字段值与复算结果不一致即拒绝 |
| C-02 派生标记交叉校验 | 完成 | H5；按 R-EVD-09 判有来源的 claim 必须 `derived=true` |
| yaml↔md 一致性比对 | 完成 | `--check-rules-md`，44 条逐条比对 id / name / verdict / severity / produces_finding / trigger |
| ≥5 条负向测试全部被拒绝 | 完成 | 实际 11 条，全部拒绝并给出可读错误；另含 1 条基线合法件通过 |

附带实现（超出 M1 最低要求，已列入待裁决）：H6 verdict 与规则表绑定、H7 overall.rule_id 必须为 R-AGG 族、H8 human_review_required 触发条件、H9 warnings 枚举、H10 inputs 声明与实际文件一致性。

自检：未改动 design 文档与 schema；未引入外部服务或联网；`scripts\` 仅 `rules.yaml` 与 `validate.py` 两个文件。

## 2. 核实证据

**方向核实问题："判定必须来自规则表"这个核心承诺能否被机器强制？**

回答：能。11 条故意非法的 judgement 全部被拒绝（退出码 1），每条给出可读错误；同批基线合法件通过（退出码 0），说明闸门不是"一律拒绝"。规则真源与文档 44/44 逐条一致。

### 证据一：yaml↔md 一致性比对

命令：

```
python "D:\ai agent work judge\scripts\validate.py" --check-rules-md
```

输出：

```
规则计数：yaml=44（唯一 id 44），md=44（唯一 id 44）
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
逐条比对：44/44 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（11 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
```

### 证据二：基线合法件 + 11 条负向测试

负向变体由 `tests\m1-negative\judgements\valid.json` 经 PowerShell 逐条变异生成（每次从原文重新解析，只改一处），不是手写，避免手敲误差。夹具 case 为 `tests\m1-negative\case-min\`（含一条 sum 派生链，独立复算应通过）。

命令：

```
$base = "D:\ai agent work judge\tests\m1-negative\judgements"
$case = "D:\ai agent work judge\tests\m1-negative\case-min"
$names = @('valid','n01-rule-id-unknown','n02-severity-mismatch','n03-evidence-empty','n04-unverifiable-no-scope','n05-priority-mismatch','n06-annotation-rule','n07-step-forward-ref','n08-recomputable-mismatch','n09-derived-flag-mismatch','n10-evidence-not-exist','n11-verdict-mismatch')
foreach ($n in $names) {
  "===== $n ====="
  python "D:\ai agent work judge\scripts\validate.py" --judgement "$base\$n.json" --case $case
  "exit=$LASTEXITCODE"
}
```

输出：

```
===== valid =====
结果：通过（findings 2 条，claims 1 条，全部通过硬校验）
exit=0
===== n01-rule-id-unknown =====
REJECT  findings[0] (f-001): [H1] rule_id 'R-EVD-99' 不在规则表内
结果：拒绝（1 项违规）
exit=1
===== n02-severity-mismatch =====
REJECT  findings[0] (f-001): [H2] severity 'HIGH' 与规则表不一致，R-EVD-09 应为 'NONE'
结果：拒绝（1 项违规）
exit=1
===== n03-evidence-empty =====
REJECT  findings[0] (f-001): [H3] verdict 为 COMPLETED，evidence_ids 不得为空
结果：拒绝（1 项违规）
exit=1
===== n04-unverifiable-no-scope =====
REJECT  findings[0] (f-001): [H3] R-EVD-02a 或 UNVERIFIABLE 结论必须附 searched_scope
结果：拒绝（1 项违规）
exit=1
===== n05-priority-mismatch =====
REJECT  improvements[0] (imp-001): [H4] priority 'P0' 与映射不符，关联 findings 最大 severity 为 NONE，应为 'P2'
结果：拒绝（1 项违规）
exit=1
===== n06-annotation-rule =====
REJECT  findings[0] (f-001): [H1] rule_id 'R-REQ-00' 是不产生 finding 的规则（标注/聚合），不得作为判定理由
结果：拒绝（1 项违规）
exit=1
===== n07-step-forward-ref =====
REJECT  claims[0] (clm-001) step 1: [H5] #step-1 为前向或自引用，N 必须小于本步 step_index 1
REJECT  claims[0] (clm-001) step 1: [H5] recomputable 字段为 True，独立复算结果为 False，两者不一致
REJECT  claims[0] (clm-001): [H5] 派生链存在不可复算步骤，该 claim 的结论必须为 UNVERIFIABLE（应走 R-EVD-08），实际为 COMPLETED
结果：拒绝（3 项违规）
exit=1
===== n08-recomputable-mismatch =====
REJECT  claims[0] (clm-001) step 1: [H5] recomputable 字段为 False，独立复算结果为 True，两者不一致
结果：拒绝（1 项违规）
exit=1
===== n09-derived-flag-mismatch =====
REJECT  claims[0] (clm-001): [H5] 按 R-EVD-09 判有来源的 claim 必须 derived=true
结果：拒绝（1 项违规）
exit=1
===== n10-evidence-not-exist =====
REJECT  findings[0] (f-001): [H3] evidence_id 'df-999' 在 case 中不存在
结果：拒绝（1 项违规）
exit=1
===== n11-verdict-mismatch =====
REJECT  findings[0] (f-001): [H6] verdict 'PARTIAL' 与规则表不一致，R-EVD-09 应为 'COMPLETED'
结果：拒绝（1 项违规）
exit=1
```

负向测试与硬校验对应关系：

| 变体 | 针对的校验 | 裁决依据 |
|---|---|---|
| n01 | H1 rule_id 白名单 | 派发指令 M1 |
| n02 | H2 severity 一致 | 派发指令 M1 |
| n03 | H3 非 UNVERIFIABLE 证据非空 | 派发指令 M1 |
| n04 | H3 UNVERIFIABLE 须 searched_scope | 派发指令 M1 |
| n05 | H4 优先级映射 | A-4 |
| n06 | H1 标注/聚合规则不得作判定理由 | 规则表"标注规则不产生 finding" |
| n07 | H5 `#step-N` 前向/自引用 | C-01 |
| n08 | H5 字段与独立复算不一致 | C-05 |
| n09 | H5 derived 标记交叉校验 | C-02 |
| n10 | H3 证据 id 存在性 | 派发指令 M1 |
| n11 | H6 verdict 与规则表绑定 | 本阶段新增（见 C-06） |

n07 报 3 项违规是预期行为：前向引用导致该步无法复算，继而触发 C-05 字段不一致与"派生链不可复算则结论必须 UNVERIFIABLE"两条连锁校验。

## 3. 偏离与待裁决

**偏离：** 无与第二阶段派发指令或裁决书不一致之处。以下为指令未覆盖的决策点，均已按建议方案实现并在此列明，未擅自扩大规则表。

| 编号 | 决策点 | 建议方案（已实现） | 理由 / 影响 |
|---|---|---|---|
| C-06 | finding.verdict 是否必须等于规则表该 rule_id 的 verdict | 实现为硬校验 H6 | 每条规则只有一个判定结论；M3 要求截断 case"不得出现任何编造类 finding"，降级走 R-EVD-10/R-AGG-08 并把候选记入 `suppressed_fabrication_candidates`，不保留编造类 finding，故 verdict 绑定与降级机制不冲突。若总工认为不需绑定，M1 核实前可删 |
| C-07 | 标注规则与 R-AGG 族能否作为 finding 的 rule_id | 实现为拒绝（`produces_finding=false`） | 依据规则表"标注规则（不产生 finding）"与 R-AGG 为聚合规则。若总工认为只做"是否在表内"的白名单，可放宽 |
| C-08 | `rules.yaml` 新增 `fabrication: true`（6 条编造类规则） | 用于"派生链不可复算时不得出现编造类 finding"的校验 | md 无对应列，md 生成器需能渲染或忽略该字段 |
| C-09 | 完整 JSON Schema 校验如何实现 | M1 未实现，`validate.py` 只做硬校验 | 验收标准 1 要求"产出符合 schema"。本机无 jsonschema 且不得联网安装。建议 M2 前裁决：实现覆盖本项目 schema 关键字子集（type/required/enum/pattern/if-then/allOf）的轻量校验器，或批准 jsonschema 依赖 |
| C-10 | 派生取数口径 | M1 从条目文本按出现顺序提取数值；`ratio`/`growth_rate`/`difference` 要求恰好 2 个数值，否则判不可复算；千分位与逗号分隔多值按"逗号后各组是否恰为 3 位"区分 | 真正的按字段/列取数与单位归一化属 M2 `normalize.py` 职责。M1 的简化只影响夹具，不影响闸门正确性 |
| C-11 | 第三方依赖 | 使用 PyYAML 6.0.4（本机已安装，未联网安装） | `rules.yaml` 必须是 YAML，标准库无 YAML 解析器。若要求零第三方依赖，建议改为"JSON 兼容子集（YAML 1.2 合法）+ stdlib json 解析" |
| C-12 | `rules.yaml` 的落地方式 | 手工转写裁决后规则表，再用 `--check-rules-md` 逐条比对验证（44/44 一致） | 派发指令要求"由裁决后的规则表生成"。反向生成器（yaml → md）尚未实现，建议 M4 成包时补，或按指示提前 |
| C-13 | 负向测试夹具位置 | `tests\m1-negative\`（含 `case-min\` 与 12 个 judgement），非验收 case | 若需换位置请指示 |
| C-14 | 下游派生步骤的输入取值 | `#step-N` 使用该步骤的**独立复算值**，而非声明的 `output_value` | 更严格：上游算错会向下游传导并暴露 |

以上均不阻塞 M2 开工；若总工在 M2 核实前给出裁决，我按裁决调整后再继续。
