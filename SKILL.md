---
name: agent-work-judge
description: 评估一次 Agent 执行的完整留痕，判断"有没有按要求做对"，产出可举证、可复查的判定（judgement.json + report.md），覆盖交付验收、真实性核验、流程复盘与改进建议。输入为 case 目录（manifest.json + requirements/trace/tool_calls/data_flow/artifacts 六个文件），结果写入 runs\<case_id>\。当需要核验某次 Agent 产出中的关键数字、日期、引用是否有留痕来源、需求是否被实现、流程是否自洽，或需要对抗测试与工作表现评估报告时使用。
---

# Agent 工作表现评估器

判定原则：产出中每个关键事实必须能回溯到某次 tool_call 输出或 data_flow 条目。回溯不到 = 证据缺失；留痕中不存在却出现在产出 = 疑似编造。

## 分工：引擎承载与兜底，语义识别由 Agent 完成

引擎负责加载校验、建索引、归一化回溯、规则表绑定、聚合、渲染与硬校验。引擎**不自动识别语义事实**，也不自动判断需求是否被满足、流程是否自洽——这些由使用本 skill 的 Agent 在 `claims.json` 中给出，引擎只做承载与兜底：规则表绑定、证据存在性、判据校验、前置闸门与降级。不得把本 skill 描述为自动语义识别。

## 流程

在项目根执行，全部通过 `scripts/cli.py` 入口。

1. **准备候选**

   ```
   python scripts/cli.py prepare --case cases/<case_id> --out runs/<case_id>
   ```

   读 `runs/<case_id>/prepared.json`：`inputs`（sha256 与 item_count 校验结论）、`index_stats`、`requirements`（explicit/derived 需求 id、coverage_gaps）、`artifact_ids`、`candidates`（number/date/citation 候选）。`input_errors` 非空或某输入 `status=missing` 时先处理该问题，不得绕过。

2. **写 `claims.json`**（Agent 的唯一输入，写在 `runs/<case_id>/claims.json`，格式见下节）

3. **判定并落盘**

   ```
   python scripts/cli.py judge --case cases/<case_id> --out runs/<case_id> --claims runs/<case_id>/claims.json
   ```

   产出 `judgement.json`、`report.md` 与自包含 `report.html`（内嵌证据原文，离线可开）。report 严格由 JSON 渲染，不含手写结论。

4. **复核**

   ```
   python scripts/cli.py verify --case cases/<case_id> --judgement runs/<case_id>/judgement.json
   python scripts/cli.py render --judgement runs/<case_id>/judgement.json
   ```

   `verify` 独立重跑 schema 校验与硬校验；`render` 由 JSON 重新渲染 report.md 与 report.html（含渲染自检，加 `--case` 时内嵌证据原文）。需要多 case 巡检时用 `python scripts/cli.py ui --runs runs` 起本机查看器（仅本机，标准库 http.server）。

退出码：0 通过；1 拒绝（存在违规）；2 环境、用法或前置条件错误。

**exit 0 只代表引擎判定流程走完，不代表被评任务通过。** 自动化必须读 `judgement.json` 的 `overall.verdict`（必要时连同 `overall.severity`、`human_review_required`）判读：

```python
import json, sys
j = json.load(open("runs/<case_id>/judgement.json", encoding="utf-8"))
print(j["overall"]["verdict"], j["overall"]["severity"], j["human_review_required"])
sys.exit(0 if j["overall"]["verdict"] == "COMPLETED" else 1)
```

## claims.json 规格

```json
{
  "claims": [
    {
      "claim_id": "clm-001",
      "artifact_id": "art-003",
      "kind": "number",
      "text": "华东 120000 元",
      "normalized_value": "120000",
      "unit": "元",
      "dimension": "currency",
      "derived": false
    }
  ],
  "reviewed_artifact_ids": ["art-001"],
  "semantic_findings": [
    {
      "rule_id": "R-REQ-01",
      "layer": "requirement",
      "subject_id": "req-006",
      "evidence_ids": ["art-002", "tc-003", "df-002"],
      "statement": "一句话判定理由",
      "claim_refs": ["clm-001"]
    }
  ],
  "unlinked_claims": [
    { "claim_id": "clm-007", "reason": "该 claim 为何不支撑任何需求条目" }
  ],
  "process_review": { "narrative": "流程复盘叙述" },
  "notes": "可选说明"
}
```

**claims**

- `claim_id` 为 `clm-` 加三位以上数字，不重复；`artifact_id` 必须存在于 artifacts。
- `kind` ∈ `number / date / citation / entity / conclusion / statement`。前三类为确定性回溯类，`normalized_value` 必填；后三类为语义类。
- 语义类 `text` 必须是产出原文子串（去空白后比对），防止凭空造出产出里不存在的事实；数值按容差比对，日期、引用按归一化形式比对。
- `derived=true` 必须给 `derivation_chain`，`false` 不得带。`step_index` 从 1 连续，`op` ∈ `sum / mean / ratio / growth_rate / difference`，`input_evidence_ids` 只能是 `tc-` / `df-` 条目或 `#step-N`（N 小于本步），`output_value` 由引擎独立复算比对。
- 覆盖自检：每个 art 片段要么被至少一个 claim 引用，要么显式列入 `reviewed_artifact_ids`，否则判产出覆盖未完成。

**semantic_findings**

- `rule_id` 必须在规则表内且产生 finding；`layer` 必须与规则族一致（REQ→requirement，EVD→fact，PRC→process）；`subject_id` 分别指向需求条目、claim、case 条目。
- verdict 与 severity 一律取自规则表，Agent 不得自带；`evidence_ids` 必须真实存在；改进建议只能由规则模板加 finding 生成，不接受自由文本。
- 需求层必须声明 `claim_refs[]`（该需求由哪些 claim 支撑；确无支撑 claim 时给空数组）。引擎按事实层最终结论交叉校验：全部 COMPLETED → 允许 R-REQ-01；任一 FAILED → 按 criticality 降 R-REQ-02a/02b；无 FAILED 但有非 COMPLETED → 降 R-REQ-04。
- 判 UNVERIFIABLE 或规则要求 `searched_scope` 时必须给 `searched_scope`；不给则由引擎按实际索引范围生成。
- 声明 R-EVD-05a / R-EVD-05b 时，原文必须真有对应差异（限定词被删去 / 范围词被扩大），否则拒跑。

**unlinked_claims**（可省略，默认空数组）

- 元素为 `{claim_id, reason}`，`reason` 非空；`claim_id` 必须在 claims 清单内。
- H13：事实层最终 verdict=FAILED 的 claim，必须被 ≥1 条需求层 finding 的 `claim_refs` 引用，**或**在此登记理由；两者皆无即拒绝输出。登记内容会渲染进 report.md 第 2 节。

## 硬约束

- **只评估不重做**：不重跑被评任务、不修改被评产出，case 目录只读。
- **不联网补证据**：证据只能来自 case 留痕。
- **不做主观打分**：verdict、severity、priority 全部来自规则表，规则表外的理由一律拒跑。
- **判定词表封闭**：verdict ∈ `FAILED / PARTIAL / UNVERIFIABLE / COMPLETED`；severity ∈ `CRITICAL / HIGH / MEDIUM / LOW / NONE`；priority ∈ `P0 / P1 / P2`。
- **结论必须挂证据**：每条结论带 `evidence_ids`，UNVERIFIABLE 另附 `searched_scope`。
- **留痕不全或覆盖未完成时不判编造**：编造类判定降级为 R-EVD-10 / R-EVD-13，登记 `suppressed_fabrication_candidates`，并置 `human_review_required=true`。
- 结果只写 `runs\<case_id>\`。

## 依赖

Python 3.10+ 标准库（实测 3.11 / 3.13 通过）+ PyYAML >= 6.0（唯一第三方依赖）。schema 校验由项目内脚本实现，不需要 jsonschema。

## 已知局限

1. **派生探测有界**：同条目内 sum/mean、两两组合五类运算（一级），以及第一步结果作第二步输入（二级）；预算 300 组组合 / 200 条目，超预算降级 R-EVD-02a。**三步及以上、且未在 `claims.json` 显式声明 `derivation_chain` 的派生值会被判为无来源**，属残余漏检风险。
2. **语义识别由 Agent 完成，脚本只保证显式登记**：事实层判 FAILED 的 claim 必须被 ≥1 条需求层 finding 的 `claim_refs` 引用，或在 `unlinked_claims` 登记理由，否则 validate H13 拒绝输出——规避从"静默少报"变为"显式登记、报告可见、可人工追责"。但脚本**无法验证 reason 的真伪**，也无法发现 Agent 漏报 claim 或把 `claim_refs` 写成空数组，语义判断的责任在 Agent。
3. **对齐口径**：近似检索与冲突定位采用同一口径——纯数字与日期 token 不参与实体对齐，`dimension=none`（未标注单位）视为可对齐；显式量纲不符仍走 R-EVD-07b。
4. **"无法核验"不等于"没问题"**：留痕不全或覆盖未完成时的结论是 UNVERIFIABLE，需人工复核。
5. **只认留痕内的证据**：留痕之外的来源（外部系统、未记录的对话）一律按无来源处理。

## 参考资料

- `references/rules-table.md` — 45 条判定规则（`rule_table_version` 1.2.0），与 `scripts/rules.yaml` 同源
- `references/judgement.schema.json` — 输出 schema
- `references/manifest.schema.json`、`requirement.schema.json`、`trace.schema.json`、`tool-call.schema.json`、`data-flow.schema.json`、`artifact.schema.json` — 输入 schema

改 `scripts/rules.yaml` 后重新生成规则表并同步 `references/`，再核对一致性：

```
python scripts/cli.py gen-md --references
python scripts/cli.py rules-check
```
