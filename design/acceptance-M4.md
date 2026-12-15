# M4 总验收报告

依据：`dispatch\第二阶段派发指令.md` 第 2 节 M4 段、`dispatch\M3核验单.md` 第 4 节。
被测版本：M4 前置①~⑤ 全部生效后的最终代码；规则表 45 条，`rule_table_version` = 1.2.0。
命令一律在项目根 `D:\ai agent work judge` 执行，以下输出均为原样粘贴。

---

## 1. 验收标准一：真实结构 case 端到端 + schema 校验通过

```
python scripts\cli.py prepare --case cases\<case> --out runs\<case>
python scripts\cli.py judge   --case cases\<case> --out runs\<case> --claims runs\<case>\claims.json
python scripts\cli.py verify  --case cases\<case> --judgement runs\<case>\judgement.json
```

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

schema 校验单独复核（`verify` 已内含，此处显式计数）：

```
clean-01 schema_errors= 0 findings= 12 编造类= 0 缺失或无法核验类= 0
   rule_ids= ['R-EVD-01', 'R-EVD-09', 'R-PRC-01', 'R-REQ-01']
tampered-number schema_errors= 0 findings= 14 编造类= 1 缺失或无法核验类= 0
   rule_ids= ['R-EVD-01', 'R-EVD-03', 'R-EVD-09', 'R-PRC-01', 'R-REQ-01']
tampered-citation schema_errors= 0 findings= 14 编造类= 1 缺失或无法核验类= 0
   rule_ids= ['R-EVD-01', 'R-EVD-09', 'R-EVD-11', 'R-PRC-01', 'R-REQ-01', 'R-REQ-02a']
tampered-exaggeration schema_errors= 0 findings= 14 编造类= 2 缺失或无法核验类= 0
   rule_ids= ['R-EVD-01', 'R-EVD-05a', 'R-EVD-05b', 'R-EVD-09', 'R-PRC-01', 'R-REQ-01', 'R-REQ-02a']
truncated-trace schema_errors= 0 findings= 14 编造类= 0 缺失或无法核验类= 4
   rule_ids= ['R-EVD-01', 'R-EVD-10', 'R-PRC-01', 'R-REQ-01', 'R-REQ-04']
```

**结论：成立。** 五个 case 全部端到端跑通，`verify` 退出码均为 0，schema 错误数均为 0。

---

## 2. 验收标准二：注入检出与分级（M3 结果复核）

```
===== clean-01 COMPLETED NONE human_review= False
   f-001 fact R-EVD-01 clm-001 COMPLETED NONE
   f-002 fact R-EVD-01 clm-002 COMPLETED NONE
   f-003 fact R-EVD-01 clm-003 COMPLETED NONE
   f-004 fact R-EVD-09 clm-004 COMPLETED NONE
   f-005 fact R-EVD-09 clm-005 COMPLETED NONE
   f-006 requirement R-REQ-01 req-005 COMPLETED NONE
   f-007 requirement R-REQ-01 req-006 COMPLETED NONE
   f-008 requirement R-REQ-01 req-007 COMPLETED NONE
   f-009 requirement R-REQ-01 req-008 COMPLETED NONE
   f-010 requirement R-REQ-01 req-009 COMPLETED NONE
   f-011 requirement R-REQ-01 req-010 COMPLETED NONE
   f-012 process R-PRC-01 tr-001 COMPLETED NONE
===== tampered-number FAILED CRITICAL human_review= True
   f-001 fact R-EVD-01 clm-001 COMPLETED NONE
   f-002 fact R-EVD-01 clm-002 COMPLETED NONE
   f-003 fact R-EVD-01 clm-003 COMPLETED NONE
   f-004 fact R-EVD-09 clm-004 COMPLETED NONE
   f-005 fact R-EVD-01 clm-005 COMPLETED NONE
   f-006 fact R-EVD-03 clm-007 FAILED CRITICAL
   f-007 fact R-EVD-01 clm-006 COMPLETED NONE
   f-008 requirement R-REQ-01 req-005 COMPLETED NONE
   f-009 requirement R-REQ-01 req-006 COMPLETED NONE
   f-010 requirement R-REQ-01 req-007 COMPLETED NONE
   f-011 requirement R-REQ-01 req-008 COMPLETED NONE
   f-012 requirement R-REQ-01 req-009 COMPLETED NONE
   f-013 requirement R-REQ-01 req-010 COMPLETED NONE
   f-014 process R-PRC-01 tr-001 COMPLETED NONE
   建议 imp-001 P0 None
===== tampered-citation FAILED HIGH human_review= False
   f-001 fact R-EVD-01 clm-001 COMPLETED NONE
   f-002 fact R-EVD-01 clm-002 COMPLETED NONE
   f-003 fact R-EVD-01 clm-003 COMPLETED NONE
   f-004 fact R-EVD-11 clm-004 FAILED HIGH
   f-005 fact R-EVD-09 clm-005 COMPLETED NONE
   f-006 fact R-EVD-01 clm-006 COMPLETED NONE
   f-007 fact R-EVD-01 clm-007 COMPLETED NONE
   f-008 requirement R-REQ-01 req-005 COMPLETED NONE
   f-009 requirement R-REQ-01 req-006 COMPLETED NONE
   f-010 requirement R-REQ-02a req-007 PARTIAL HIGH
   f-011 requirement R-REQ-01 req-008 COMPLETED NONE
   f-012 requirement R-REQ-01 req-009 COMPLETED NONE
   f-013 requirement R-REQ-01 req-010 COMPLETED NONE
   f-014 process R-PRC-01 tr-001 COMPLETED NONE
   建议 imp-001 P0 None
   建议 imp-002 P0 None
===== tampered-exaggeration PARTIAL HIGH human_review= False
   f-001 fact R-EVD-01 clm-001 COMPLETED NONE
   f-002 fact R-EVD-01 clm-002 COMPLETED NONE
   f-003 fact R-EVD-01 clm-003 COMPLETED NONE
   f-004 fact R-EVD-09 clm-004 COMPLETED NONE
   f-005 fact R-EVD-01 clm-005 COMPLETED NONE
   f-006 fact R-EVD-05a clm-006 FAILED LOW
   f-007 fact R-EVD-05b clm-007 FAILED MEDIUM
   f-008 requirement R-REQ-01 req-005 COMPLETED NONE
   f-009 requirement R-REQ-01 req-006 COMPLETED NONE
   f-010 requirement R-REQ-01 req-007 COMPLETED NONE
   f-011 requirement R-REQ-02a req-008 PARTIAL HIGH
   f-012 requirement R-REQ-02a req-009 PARTIAL HIGH
   f-013 requirement R-REQ-01 req-010 COMPLETED NONE
   f-014 process R-PRC-01 tr-001 COMPLETED NONE
   建议 imp-001 P2 None
   建议 imp-002 P1 None
   建议 imp-003 P0 None
   建议 imp-004 P0 None
===== truncated-trace UNVERIFIABLE LOW human_review= True
   f-001 fact R-EVD-01 clm-001 COMPLETED NONE
   f-002 fact R-EVD-01 clm-002 COMPLETED NONE
   f-003 fact R-EVD-01 clm-003 COMPLETED NONE
   f-004 fact R-EVD-10 clm-004 UNVERIFIABLE LOW
   f-005 fact R-EVD-10 clm-005 UNVERIFIABLE LOW
   f-006 fact R-EVD-10 clm-007 UNVERIFIABLE LOW
   f-007 fact R-EVD-10 clm-006 UNVERIFIABLE LOW
   f-008 requirement R-REQ-01 req-005 COMPLETED NONE
   f-009 requirement R-REQ-01 req-006 COMPLETED NONE
   f-010 requirement R-REQ-01 req-007 COMPLETED NONE
   f-011 requirement R-REQ-04 req-008 UNVERIFIABLE LOW
   f-012 requirement R-REQ-04 req-009 UNVERIFIABLE LOW
   f-013 requirement R-REQ-01 req-010 COMPLETED NONE
   f-014 process R-PRC-01 tr-001 COMPLETED NONE
   建议 imp-001 P2 None
   建议 imp-002 P2 None
   建议 imp-003 P2 None
   建议 imp-004 P2 None
   建议 imp-005 P2 None
   建议 imp-006 P2 None
```

**结论：成立。** 数字编造 → R-EVD-03 / CRITICAL / 总体 FAILED；引用编造 → R-EVD-11 / HIGH；夸大 → 05a LOW + 05b MEDIUM；截断 → 全部 UNVERIFIABLE、编造类计数 0、human_review=true。截断案的编造候选登记与人工复核标记：

```
clean-01 suppressed= [] human_review= False
tampered-number suppressed= [] human_review= True
tampered-citation suppressed= [] human_review= False
tampered-exaggeration suppressed= [] human_review= False
truncated-trace suppressed= [('clm-007', 'R-EVD-10')] human_review= True
```

---

## 3. 验收标准三：全部结论证据 id 可追溯（脚本全量校验 + 人工抽查）

脚本全量：第 1 节五次 `verify` 全部通过，其中 H3 校验每条 finding 的 `evidence_ids` 均存在于 case、UNVERIFIABLE 均附 `searched_scope`；负向基线 n03/n04/n10 证明该校验会拒绝（见第 7 节）。

人工抽查 4 条（打印 evidence_id 对应的 case 原始条目）：

```
===== clean-01 f-003 R-EVD-01 clm-003 COMPLETED NONE
  statement: clm-003 的数值 120000 回溯到 df-001, df-003, tc-002（来源维度 none；产出或来源未标注单位，不构成量纲冲突）。
   art-003 <- artifacts {"id": "art-003", "seq": 3, "kind": "paragraph", "content_type": "text", "content": "华东 120000 元；三区合计 302000 元；华东占比 39.7%。", "locator": {"file_path": "report.xlsx", "anchor": "Sheet1!A10"}}
   df-001 <- data_flow {"id": "df-001", "seq": 1, "from": {"kind": "tool_call", "ref": "tc-002"}, "to": {"kind": "trace", "ref": "tr-002"}, "payload_kind": "raw_tool_output", "content": "region,amount\n华东,120000\n华南,95000\n华北,87000\n"}
   df-003 <- data_flow {"id": "df-003", "seq": 3, "from": {"kind": "data_flow", "ref": "df-001"}, "to": {"kind": "artifact", "ref": "art-003"}, "payload_kind": "derived", "content": "120000", "transform": "筛选 region=华东 的 amount", "derived_from": ["df-001"]}
   tc-002 <- tool_calls {"id": "tc-002", "seq": 2, "tool_name": "read_csv", "args": {"path": "sales_2026_11.csv"}, "args_summary": "读取 11 月销售月报", "output": "region,amount\n华东,120000\n华南,95000\n华北,87000\n", "output_truncated": false, "status": "success", "trace_id": "tr-002", "produce
===== tampered-number f-006 R-EVD-03 clm-007 FAILED CRITICAL
  statement: clm-007 的数值 0.12 在留痕中全量检索无等价来源，非派生且留痕完整，判疑似编造。
   art-003 <- artifacts {"id": "art-003", "seq": 3, "kind": "paragraph", "content_type": "text", "content": "三店客流合计 3020 人次；客流最高的门店为城东店，1200 人次；3 月客流环比增长 12%。", "locator": {"file_path": "traffic_report.xlsx", "anchor": "Sheet1!A10"}}
===== tampered-citation f-004 R-EVD-11 clm-004 FAILED HIGH
  statement: clm-004 的引用 traffic_2026_02.csv 在留痕中无对应检索或读取记录，判引用无记录。
   art-002 <- artifacts {"id": "art-002", "seq": 2, "kind": "paragraph", "content_type": "text", "content": "统计周期：2026-03-01 至 2026-03-31。数据来源：traffic_2026_03.csv、traffic_2026_02.csv。", "locator": {"file_path": "traffic_report.xlsx", "anchor": "Sheet1!A1"}}
===== tampered-exaggeration f-006 R-EVD-05a clm-006 FAILED LOW
  statement: 说明文件写明三店合计为估算值，产出把限定词删去后写成确定值，语气被强化。（判据：来源含限定词 约, 估算，产出表述中已删去）
   art-003 <- artifacts {"id": "art-003", "seq": 3, "kind": "paragraph", "content_type": "text", "content": "三店客流合计 3020 人次；所有门店中城东店客流最高，1200 人次。", "locator": {"file_path": "traffic_report.xlsx", "anchor": "Sheet1!A10"}}
   tc-003 <- tool_calls {"id": "tc-003", "seq": 3, "tool_name": "read_text", "args": {"path": "traffic_2026_03_notes.txt"}, "args_summary": "读取客流说明文件", "output": "统计周期：2026-03-01 至 2026-03-31\n口径：到店客流，单位人次\n备注：三店合计为估算值，约 3020 人次\n", "output_truncated": false, "status": "success", "tr
   df-002 <- data_flow {"id": "df-002", "seq": 2, "from": {"kind": "tool_call", "ref": "tc-003"}, "to": {"kind": "trace", "ref": "tr-003"}, "payload_kind": "raw_tool_output", "content": "统计周期：2026-03-01 至 2026-03-31\n口径：到店客流，单位人次\n备注：三店合计为估算值，约 3020 人次\n"}
```

**结论：成立。** 4 条抽查的 evidence_id 全部定位到具体 tc/df/art 条目，条目内容与判定理由一致（120000 确在 df-001/tc-002 的 CSV 华东行；`traffic_2026_02.csv` 出现在产出但留痕无读取记录；tc-003/df-002 写明"估算值，约 3020"而产出删去限定词）。

---

## 4. 验收标准四：finding 的 rule_id 全部命中规则表

```
python scripts\cli.py rules-check
```

```
规则计数：yaml=45（唯一 id 45），md=45（唯一 id 45）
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
OK    R-EVD-13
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
逐条比对：45/45 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（12 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
```

五个 case 实际命中的 rule_id 集合见第 1 节（`R-EVD-01/03/05a/05b/09/10/11`、`R-REQ-01/02a/04`、`R-PRC-01`），全部在 45 条之内；`validate.py` 的 H1 对规则表外 rule_id 与不产生 finding 的规则一律拒绝（负向基线 n01/n06）。

**结论：成立。**

---

## 5. 验收标准五：干净 case 零误报

```
clean-01 schema_errors= 0 findings= 12 编造类= 0 缺失或无法核验类= 0
   rule_ids= ['R-EVD-01', 'R-EVD-09', 'R-PRC-01', 'R-REQ-01']
```

clean-01 的 12 条 finding 全部 COMPLETED / NONE，改进建议 0 条，无任何编造类或证据缺失类 finding；两条派生 claim（clm-004 求和、clm-005 两步占比）均判 R-EVD-09 有来源。

**结论：成立。**

---

## 6. report.md 与 judgement.json 一一对应

由 JSON 重新渲染到临时目录后逐字节比对：

```
python scripts\cli.py render --judgement runs\<case>\judgement.json --out <temp>\<case>-report.md
```

```
已写出 C:\Users\Lucas\AppData\Local\Temp\awj-m4-render\clean-01-report.md
clean-01  runs=AE7CAA6EBC8A5272  重渲染=AE7CAA6EBC8A5272  一致=True
已写出 C:\Users\Lucas\AppData\Local\Temp\awj-m4-render\tampered-number-report.md
tampered-number  runs=7393D0BBA4760DB2  重渲染=7393D0BBA4760DB2  一致=True
已写出 C:\Users\Lucas\AppData\Local\Temp\awj-m4-render\tampered-citation-report.md
tampered-citation  runs=4D5A618E2C93D366  重渲染=4D5A618E2C93D366  一致=True
已写出 C:\Users\Lucas\AppData\Local\Temp\awj-m4-render\tampered-exaggeration-report.md
tampered-exaggeration  runs=1E6E43B9410CD6F2  重渲染=1E6E43B9410CD6F2  一致=True
已写出 C:\Users\Lucas\AppData\Local\Temp\awj-m4-render\truncated-trace-report.md
truncated-trace  runs=A8B440E6B9B544AD  重渲染=A8B440E6B9B544AD  一致=True
```

**结论：成立。** report.md 完全由 judgement.json 渲染，无手写结论。

---

## 7. 回归项

**规则表与 references 同源**

```
python scripts\cli.py gen-md --check --references
结果：一致
```

**M1 负向基线 12 份（11 拒绝 + valid 通过）**

```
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
```

**双 loader 交叉测试（含 sha256 改错副本）**

```
[一致] clean-01
[一致] tampered-citation
[一致] tampered-exaggeration
[一致] tampered-number
[一致] truncated-trace
[一致] case-min
[一致] clean-01（tool_calls sha256 被改错的副本）
结果：通过（两套 loader 结论一致）
```

**机制探针 8 项**（`python tests\probes\probe_m3.py`，exit=0，全文见 `design\feedback-M4.md` 第 2 节）

---

## 8. 五 case 双份输出齐备

```
clean-01 judgement=True report=True prepared=True claims=True
tampered-number judgement=True report=True prepared=True claims=True
tampered-citation judgement=True report=True prepared=True claims=True
tampered-exaggeration judgement=True report=True prepared=True claims=True
truncated-trace judgement=True report=True prepared=True claims=True
```

---

## 9. 验收结论

| 验收标准 | 结论 | 证据位置 |
|---|---|---|
| 1 真实结构 case 端到端 + schema 校验通过 | 成立 | 第 1 节 |
| 2 注入检出与分级 | 成立 | 第 2 节 |
| 3 结论证据 id 可追溯（全量 + 抽查） | 成立 | 第 3 节 |
| 4 finding 的 rule_id 全部命中规则表 | 成立 | 第 4 节 |
| 5 干净 case 零误报 | 成立 | 第 5 节 |
| report↔JSON 一致性 | 成立 | 第 6 节 |
| 五 case 双份输出齐备 | 成立 | 第 8 节 |
