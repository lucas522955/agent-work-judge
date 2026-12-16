# 运行时检测 — W6 收尾反馈（终验申请）

- 对象：《运行时检测 - W5 核验单》§三 W6 放行规格 + §二裁定（QTA-06 改归"异常消耗止血"）
- 状态：**W6 已完成，已统一提交并推送**；申请终验签核 runtime-detect v1.0
- **验收基线（被验收对象）：`3612b7547296f450b97486324605477b7f11634d`**（远程 `main` 同号，证据 1110 / 1119）
- 父提交：`f77726c57375ec6ca6583cd9608589f7b9da8097`（v1.1 终验基线）；本轮 49 个文件、15063 行新增（证据 1108）
- 解释器：`C:\python\python.exe`（Python 3.11.9 + PyYAML 6.0.3；tiktoken 0.14.0 可用）

## 1 完成清单

### 1.1 核验单 §三 七条规格的落地

| 规格 | 落地 | 证据 |
| --- | --- | --- |
| ① QTA-06 策略归类修正 + 补正例自检 | `actions.POLICY["QTA-06"] = (throttle, suspend_retry, human_review)`；`throttle` 加入 `ACTION_NAMES`（13 → 14）与 `FAIL_CLOSED_ACTIONS`；W5 自检 D3 改为 QTA-02/03/05 与 MDL-04，新增 D3b（策略断言）与 E6（QTA-06 正例 → 止血动作），49 → 51 项 | 1101 / 1102 |
| ② `runtime-detect/tests/run_all.py` 一键测试 | 11 项：W1~W5 自检 + 规则表 `--check` + 端到端可复算 + 词表封闭 + 配置闸门 + LF 检出 + CRLF 强模拟副本；任一失败打印 PASS/FAIL 表并 exit≠0 | 1106 |
| ③ CI 增跑 | `.github/workflows/ci.yml` 新增 `runtime-detect` job，matrix 同 AWJ（ubuntu/windows × 3.11/3.13） | 1118 |
| ④ README 完整 | 补「配置说明」（`pricing.plans` / `quota.baselines` / `behavior` / `alerts` 各自启用哪些规则）、「动作钩子接入与 enforce 开关」、自检章节改为一键测试；已知局限的策略归类条目按裁定改写 | 1117 |
| ⑤ 统一提交推送 | `git add -A` 一次性提交（信息注明 v1.0 六阶段），`push origin main`，`ls-remote` 确认 | 1108 / 1109 / 1110 |
| ⑥ 真实克隆双检出复跑 | `core.autocrlf=false` 与 `=true` 各克隆一份，AWJ `run_all` 14/0/1 + runtime-detect `run_all` 11/0/0 全绿 | 1111~1116 |
| ⑦ 终验签核钉验收基线 | 验收基线 = `3612b75`（代码与文档提交）；本反馈文件为归档提交，不改变被验收对象 | 1119 |

### 1.2 QTA-06 修正细节

- 判定与路由零改动，只改 `actions.POLICY` 一处 + 动作名词表。
- `throttle` 归入 `FAIL_CLOSED_ACTIONS`：止血类动作在 `enforce=true` 下缺钩子即抛 `ActionHookMissing`，
  拒绝"静默不执行"（与 `block_route` / `suspend_retry` / `freeze_billing` 同口径）。**该归类为下属判断，请总工确认**（§3.1）。
- 正例自检 E6 走真实链路：配置费率 + 消耗率基线 → 3 笔调用 → QTA-06 HIGH → event → 决策
  `["throttle", "suspend_retry", "human_review"]` 且 `fail_mode="closed"`（证据 1102）。

### 1.3 一键测试 11 项

| 项 | 内容 |
| --- | --- |
| `w1-selftest` ~ `w5-selftest` | 子进程跑五个自检，任一 exit≠0 即 FAIL |
| `rules-table` | `python -m rtdetect.gen_rules_md --check` 同源校验 |
| `e2e-recompute` | 记录 → QTA-01 判定 → event → 路由 → 决策，两次重放逐键一致；落盘文件恒定 LF |
| `vocab-closed` | 自造 `rule_id` / 非法 `level` / `category` 与规则表不一致 → 抛错 |
| `config-gate` | WARN 加通道、HIGH 去 `notify`、CRITICAL 去 `pager`、`telemetry.fail_open=false` → 加载即报错 |
| `lf-checkout` | 工作区文本文件无 CRLF |
| `crlf-checkout` | 副本全量转 CRLF（含 `scripts/hashutil.py`，保持仓库形状）后重跑 W1~W5 自检 + 规则表 `--check` |

### 1.4 本轮未做

- 未实现任何真实动作：阻断 / 熔断 / 退款 / 限流仍为可插拔钩子，`enforce=false` 时只产决策记录。
- 未新增 runtime-detect 独立 `requirements.txt`（见 §3.3）。
- 未改动 W1~W4 已签核的判定逻辑；本轮只动 `actions.py`、W5 自检、README、CI 与新增一键测试。

## 2 核实证据

### 1101 QTA-06 策略归类修正后的实际值
$ C:\python\python.exe probe_policy_w6.py
QTA-06 = ['throttle', 'suspend_retry', 'human_review']
MDL-04 = ['reconcile_register', 'human_review']
ACTION_NAMES = 14 ['block_route', 'suspend_retry', 'reconcile_ticket', 'freeze_billing', 'reconcile_register', 'circuit_break', 'progress_checkpoint', 'limit_retry', 'budget_terminate', 'cooldown', 'force_backoff', 'terminate_after_k', 'throttle', 'human_review']
FAIL_CLOSED_ACTIONS = ['block_route', 'freeze_billing', 'suspend_retry', 'throttle']
POLICY 规则数 = 15
throttle ∈ ACTION_NAMES = True
throttle ∈ FAIL_CLOSED_ACTIONS = True
POLICY 动作 ⊆ ACTION_NAMES = True
exit=0

### 1102 W5 自检（W6 版）
$ C:\python\python.exe runtime-detect\tests\w5_selftest.py

== A event 映射与词表封闭 ==
[PASS] A1 event 键集合与 schema 一致（封闭） — ['event_id', 'ts', 'level', 'category', 'rule_id']
[PASS] A2 level / category / rule_id 取自规则表
[PASS] A3 未知值一律 null（无 store 时不编造）
[PASS] A4 action_taken 初始为 null，留给决策引擎填
[PASS] A5 自造 rule_id → 抛错 — rule_id 不在规则表：MDL-99（检测器不得自造）
[PASS] A6 非法 level → 抛错 — level='SEVERE' 不在词表 ('INFO', 'WARN', 'HI
[PASS] A7 category 与规则表不一致 → 抛错 — MDL-01 category='quota' 与规则表 'model' 不一致
[PASS] A8 CRITICAL 强制 human_review_required=true 并登记 — ['forced_human_review']
[PASS] A9 降级 Finding → 登记 downgrade 理由 — ['证据不全，level 由 CRITICAL 降为 WARN']
[PASS] A10 event_id 由内容派生，同输入两次一致 — evt-4578b2855b8e732c

== B dedup 与同源归并 ==
[PASS] B1 归并不抑制：event 数 = finding 数 — 3
[PASS] B2 dedup_key = session|rule|subject — sess-1|MDL-04|usage|gpt-4o
[PASS] B3 同 (session, subject) → 同 root_cause_id
[PASS] B4 related_rule_ids 互链汇总 — [['QTA-01'], ['MDL-04'], ['BHV-02']]
[PASS] B5 根因视图汇总 rule_ids / level / event_ids — ["MDL-04", "QTA-01"]
[PASS] B6 根因 level 取最高档（CRITICAL > WARN） — CRITICAL

== C 分级路由与限流 ==
[PASS] C1 WARN 仅日志 — ['log']
[PASS] C2 HIGH 即时通知 — ['log', 'notify']
[PASS] C3 CRITICAL 强通知 + 挂起 + human_review — ['log', 'notify', 'pager']
[PASS] C4 HIGH 限流：窗口内超 max_per_key 降为仅日志并登记 — 通知 3 / 抑制 2
[PASS] C5 CRITICAL 不限流（强通知必须送达） — 5
[PASS] C6 路由可复算（同 events + history 两次一致）
[PASS] C7 配置不放宽闸门：WARN 加 notify → 抛错 — alerts.routing.WARN 只允许日志通道
[PASS] C7 配置不放宽闸门：HIGH 去掉 notify → 抛错 — alerts.routing.HIGH 不得放宽：必须包含 'notify'
[PASS] C7 配置不放宽闸门：CRITICAL 去掉 pager → 抛错 — alerts.routing.CRITICAL 不得放宽：必须包含 'pager'
[PASS] C8 遥测 fail_open=false → 抛错 — alerts.telemetry.fail_open 只能为 true（遥测瞬时故障不得阻断业务

== D 处理决策引擎与 fail-closed / fail-open ==
[PASS] D1 MDL-01 → block_route（fail-closed） — ['block_route']
[PASS] D2 QTA-01 → 挂起重试 + 对账工单 + 冻结计费 — ['suspend_retry', 'reconcile_ticket', 'freeze_billing']
[PASS] D3 QTA-02/03/05 与 MDL-04 → 对账修正登记 + 人工复核（fail-open 动作） — ['reconcile_register', 'human_review']
[PASS] D3b QTA-06 → 异常消耗止血：限流 + 挂起重试 + 人工复核（fail-closed） — ['throttle', 'suspend_retry', 'human_review']
[PASS] D4 BHV-01~04 → 熔断 + 进展检查点 + 限重试 + 冷却 — ['circuit_break', 'progress_checkpoint', 'limit_retry', 'cooldown']
[PASS] D5 BHV-05 → 强制指数退避 + 超 K 终止 — ['force_backoff', 'terminate_after_k']
[PASS] D6 CRITICAL 追加 human_review — ['circuit_break', 'progress_checkpoint', 'limit_retry', 'cooldown', 'human_review']
[PASS] D7 超预算追加 budget_terminate — ['circuit_break', 'progress_checkpoint', 'limit_retry', 'cooldown', 'budget_terminate']
[PASS] D8 WARN 级（MDL-02）无动作，action_taken=none — none
[PASS] D9 决策可复算（同输入两次逐键一致）
[PASS] D10 enforce=false → 只记录决策不执行
[PASS] D11 enforce=true 缺 fail-closed 钩子 → 抛错 — 动作 block_route 未注册钩子，fail-closed 拒绝静默放行
[PASS] D12 注册钩子后动作被执行 — ['MDL-01']
[PASS] D13 非 fail-closed 动作缺钩子 → 跳过并登记 — ['动作 circuit_break 未注册钩子（非 fail-closed 动作，跳过）']
[PASS] D14 未知动作名 → 抛错 — 未知动作名：rm_rf（词表 ('block_route', 'suspend_
[PASS] D15 遥测瞬时故障 → fail-open WARN + 登记，不产规则 event — TimeoutError: read timeout
[PASS] D16 动作词表封闭且策略覆盖全部规则 — 15

== E 端到端（检测 → event → 路由 → 决策）==
[PASS] E1 端到端产出 event（规则命中 → event） — ['BHV-01', 'BHV-02']
[PASS] E2 event 补齐 per-call 模型与 token（有 store 时不编造） — {'prompt': 10, 'completion': 5, 'est_prompt': None, 'est_completion': None}
[PASS] E3 路由与决策均产出 — 2 路由 / 2 决策
[PASS] E4 判定 / 路由 / 决策无副作用（不写记录） — 2 个文件
[PASS] E5 全链路可复算（两次逐键一致）
[PASS] E6 QTA-06 正例 → 止血动作（throttle + suspend_retry + human_review） — ['throttle', 'suspend_retry', 'human_review']

== F 规则表 md 同源 ==
[PASS] F1 rules-table.md 与配置同源（含 p1_min_cycles）
[PASS] F2 --check 通过 — [PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md

合计 51 项：51 PASS / 0 FAIL
exit=0

### 1103 W4 自检回归
$ C:\python\python.exe runtime-detect\tests\w4_selftest.py

== A 相似度算法 ==
[PASS] A1 归一化：换行 / 空白 / 大小写 / NFC — hello world
[PASS] A2 归一后相同 → 1.0
[PASS] A3 改一个字符 → 高相似但不为 1 — 0.8666666666666667
[PASS] A4 不同主题 → 低相似 — 0.0
[PASS] A5 指纹载荷不含原文 — size=14
[PASS] A6 空文本 → 空指纹、不可比 — 0
[PASS] A7 超限标 truncated — size=64
[PASS] A8 截断且哈希不等 → 不可比（防高估） — None
[PASS] A9 截断但归一哈希相等 → 仍精确 1.0
[PASS] A10 缺载荷 → 不可比

== B 记录层 W4 加键 ==
[PASS] B1 evidence.output_shingles 落盘 — {"size": 14, "truncated": false}
[PASS] B2 session output_similarity_max 按实计算（相邻对） — 0.0
[PASS] B3 单调用会话无相邻对 → null — None
[PASS] B4 仅工具调用（无文本）→ 空指纹 — 0

== C BHV-01 自循环 ==
[PASS] C1 同 prompt+params 连续 3 次且输出相同 → BHV-01 HIGH — ['BHV-01']
[PASS] C2 evidence 给游程长度与相似度 — {"min_similarity": 1.0, "max_similarity": 1.0, "pairs": 2, "method": "char_shingle_jaccard"}
[PASS] C3 同 prompt 但输出不同 → 不判 — []
[PASS] C4 相似但不同 prompt → 游程被打断，不判 — []
[PASS] C5 输出不可比（仅工具调用）→ 不判且出 marker — ['output_similarity_unavailable', 'output_similarity_unavailable', 'output_similarity_unavailable', 'output_similarity_unavailable', 'no_tool_events', 'progress_not_instrumented']
[PASS] C6 提高 min_repeat → 不再命中
[PASS] C7 近重复在默认阈值下不判 — near=0.8666666666666667
[PASS] C8 放宽 min_similarity → 近重复命中
[PASS] C9 重复键缺失（请求体不可解析）→ marker 不判 — ['repeat_key_missing', 'repeat_key_missing', 'repeat_key_missing', 'no_tool_events', 'progress_not_instrumented']

== D BHV-02 环检测 ==
[PASS] D1 A→B→A→B → BHV-02 HIGH（周期 2、2 圈） — ['BHV-02']
[PASS] D2 evidence 给模式与工具序列 — ["search|29a9829b3c03948275ca3be1cb7b633c0207849d2c0bd3215060f2ac05abce64", "read|42dbad4b8e869bdd1b6bcb1ff98030299124fb0ca9b140372d6cb11e529ced04"]
[PASS] D3 同一工具连续 3 次（周期 1、p1_min_cycles=3）→ 命中 — ['BHV-02']
[PASS] D3b 同一工具连续 2 次（周期 1 不足 p1_min_cycles）→ 不判 — []
[PASS] D4 无环干净序列 → 不判 — []
[PASS] D5 无 tool 事件 → marker 不判 — ['no_tool_events', 'progress_not_instrumented']
[PASS] D6 周期 4 的环超 max_period=3 → 不判 — []
[PASS] D7 state_key=tool_args_result（结果不同）→ 不判 — []
[PASS] D8 序列过短（1 个事件 < period×min_cycles）→ 不判 — []

== E BHV-03 / BHV-04 ==
[PASS] E1 idle≥120s 且 calls≥5 且 progress=0 → BHV-03 HIGH — ['BHV-01', 'BHV-03']
[PASS] E2 BHV-03 evidence 给窗口与调用数 — {"call_count": 5, "progress_events": 0, "raw_progress_events": 0}
[PASS] E3 独立估算 token≥50000 且 progress=0 → BHV-04 CRITICAL + human_review — ['BHV-04'] / CRITICAL
[PASS] E4 BHV-04 evidence 给自报与独立两套 token — {"estimated_tokens": 60020, "estimated_calls": 1, "token_basis": "est", "basis_self_reported": false}
[PASS] E5 未埋点（无 tool / progress 事件）→ 不判 — ['no_tool_events', 'progress_not_instrumented']
[PASS] E6 有有效进展 → BHV-03/04 都不判 — ['BHV-01']
[PASS] E7 任意一条有效进展即阻断（去重后仍 ≥1）→ 不判 — ['BHV-01']
[PASS] E7b 连续重复打点只计 1 次（去重口径） — 5 → 1 / 5 → 5
[PASS] E7c kinds 白名单过滤 — 0
[PASS] E8 kinds 白名单外的 progress 不算进展 → 仍判 — ['BHV-01', 'BHV-03']
[PASS] E9 est 不可用 → 用自报但降级 WARN + human_review，不出现 CRITICAL — WARN
[PASS] E10 提高 min_calls → BHV-03 不再命中
[PASS] E11 提高 min_tokens → BHV-04 不再命中

== F BHV-05 重试风暴 ==
[PASS] F1 同 error 5 次且间隔恒定 → BHV-05 HIGH — ['BHV-01', 'BHV-05']
[PASS] F2 evidence 给间隔与 spread — {"intervals_ms": [1000, 1000, 1000, 1000], "spread": 1.0, "backoff_detected": false}
[PASS] F3 指数退避（spread≥2）→ 不判 — ['BHV-01']
[PASS] F4 次数不足 → 不判 — ['BHV-01']
[PASS] F5 中间成功调用打断游程 → 不判 — ['BHV-01']
[PASS] F6 同毫秒重试（间隔不可算）→ marker 不判 — ['no_tool_events', 'progress_not_instrumented', 'retry_interval_unavailable']
[PASS] F7 提高 min_backoff_spread → 退避序列也被判（阈值可配）

== G 可复算与无副作用 ==
[PASS] G1 同输入重放两次逐键一致 — 1 findings
[PASS] G2 判定无副作用（不写记录） — 6429 字节
[PASS] G3 canary 会话排除 — ['canary_session_excluded']

== H 规则表 md 同源 ==
[PASS] H1 rules-table.md 与配置同源
[PASS] H2 --check 通过 — [PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w4-01e41mf0\rules-table-tampered.md

合计 58 项：58 PASS / 0 FAIL
exit=0

### 1104 W1 / W2 / W3 自检回归
$ C:\python\python.exe w1|w2|w3_selftest.py（各取合计行）
--- w1 ---
== F 路径安全（fail-closed） ==
合计 65 项：65 PASS / 0 FAIL

exit=0
--- w2 ---
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w2-xxiwh19w\rules-table-tampered.md
合计 56 项：56 PASS / 0 FAIL

exit=0
--- w3 ---
[PASS] L3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w3-n8w3ynqd\rules-table-tampered.md
合计 79 项：79 PASS / 0 FAIL

exit=0
exit=0

### 1105 规则表 md 同源 --check
$ C:\python\python.exe -m rtdetect.gen_rules_md --check
[PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md
exit=0

### 1106 runtime-detect 一键测试（11 项）
$ C:\python\python.exe runtime-detect\tests\run_all.py
runtime-detect 一键测试；Python 3.11.9；根 D:\ai agent work judge\runtime-detect
[PASS] w1-selftest
[PASS] w2-selftest
[PASS] w3-selftest
[PASS] w4-selftest
[PASS] w5-selftest
[PASS] rules-table
[PASS] e2e-recompute
[PASS] vocab-closed
[PASS] config-gate
[PASS] lf-checkout
[PASS] crlf-checkout

== 汇总 ==
PASS  w1-selftest    
PASS  w2-selftest    
PASS  w3-selftest    
PASS  w4-selftest    
PASS  w5-selftest    
PASS  rules-table    
PASS  e2e-recompute  
PASS  vocab-closed   
PASS  config-gate    
PASS  lf-checkout    
PASS  crlf-checkout  

结果：11 通过 / 0 失败 / 0 跳过（Python 3.11.9）
exit=0

### 1107 AWJ 一键测试回归
$ C:\python\python.exe tests\run_all.py
检出换行口径：LF；Python 3.11.9
[PASS] rules-check
[PASS] schema-selftest
[PASS] cross-loader
[PASS] probe-m3
[PASS] pipeline clean-01
[PASS] pipeline tampered-number
[PASS] pipeline tampered-citation
[PASS] pipeline tampered-exaggeration
[PASS] pipeline truncated-trace
[PASS] pipeline library-01
[PASS] crlf-checkout
[PASS] build-determinism
[PASS] archives
[PASS] report-html
[SKIP] vs-head · 未启用（--vs-head）

== 汇总 ==
PASS  rules-check                     
PASS  schema-selftest                 
PASS  cross-loader                    
PASS  probe-m3                        
PASS  pipeline clean-01               
PASS  pipeline tampered-number        
PASS  pipeline tampered-citation      
PASS  pipeline tampered-exaggeration  
PASS  pipeline truncated-trace        
PASS  pipeline library-01             
PASS  crlf-checkout                   
PASS  build-determinism               
PASS  archives                        
PASS  report-html                     
SKIP  vs-head                         未启用（--vs-head）

结果：14 通过 / 0 失败 / 1 跳过（检出换行口径：LF；Python 3.11.9）
exit=0

### 1108 提交内容与父提交（验收基线）
$ git show --stat HEAD | tail; git log --oneline -2; git rev-parse HEAD
 runtime-detect/tests/w1_selftest.py                |  457 ++++++
 runtime-detect/tests/w2_selftest.py                |  530 +++++++
 runtime-detect/tests/w3_selftest.py                |  874 +++++++++++
 runtime-detect/tests/w4_selftest.py                |  573 +++++++
 runtime-detect/tests/w5_selftest.py                |  495 ++++++
 49 files changed, 15063 insertions(+)
3612b75 runtime-detect v1.0：W1 拦截留痕 / W2 模型一致性 / W3 额度计量 / W4 行为效率 / W5 告警处理 / W6 一键测试与 CI
f77726c docs：签核单改为钉验收基线并说明归档口径
HEAD=3612b7547296f450b97486324605477b7f11634d
HEAD~1=f77726c57375ec6ca6583cd9608589f7b9da8097
diff --stat（工作区）:
exit=0

### 1109 push origin main
$ git push origin main
Everything up-to-date
exit=0

### 1110 远程 main 指向（ls-remote）
$ git ls-remote origin main
3612b7547296f450b97486324605477b7f11634d	refs/heads/main
exit=0

### 1111 克隆 A（core.autocrlf=false）检出与换行抽样
$ git -c core.autocrlf=false clone …; git config --local core.autocrlf; 抽样 CR 计数
local core.autocrlf = false
HEAD = 3612b7547296f450b97486324605477b7f11634d
3612b75 runtime-detect v1.0：W1 拦截留痕 / W2 模型一致性 / W3 额度计量 / W4 行为效率 / W5 告警处理 / W6 一键测试与 CI
detect_config.yaml CR 数 = 0
actions.py CR 数 = 0
exit=0

### 1112 克隆 A：AWJ 一键测试
$ C:\python\python.exe tests\run_all.py（克隆 A）
检出换行口径：LF；Python 3.11.9
[PASS] rules-check
[PASS] schema-selftest
[PASS] cross-loader
[PASS] probe-m3
[PASS] pipeline clean-01
[PASS] pipeline tampered-number
[PASS] pipeline tampered-citation
[PASS] pipeline tampered-exaggeration
[PASS] pipeline truncated-trace
[PASS] pipeline library-01
[PASS] crlf-checkout
[PASS] build-determinism
[PASS] archives
[PASS] report-html
[SKIP] vs-head · 未启用（--vs-head）

== 汇总 ==
PASS  rules-check                     
PASS  schema-selftest                 
PASS  cross-loader                    
PASS  probe-m3                        
PASS  pipeline clean-01               
PASS  pipeline tampered-number        
PASS  pipeline tampered-citation      
PASS  pipeline tampered-exaggeration  
PASS  pipeline truncated-trace        
PASS  pipeline library-01             
PASS  crlf-checkout                   
PASS  build-determinism               
PASS  archives                        
PASS  report-html                     
SKIP  vs-head                         未启用（--vs-head）

结果：14 通过 / 0 失败 / 1 跳过（检出换行口径：LF；Python 3.11.9）
exit=0

### 1113 克隆 A：runtime-detect 一键测试
$ C:\python\python.exe runtime-detect\tests\run_all.py（克隆 A）
runtime-detect 一键测试；Python 3.11.9；根 C:\Users\Lucas\AppData\Local\Temp\rtw6clone\lf\runtime-detect
[PASS] w1-selftest
[PASS] w2-selftest
[PASS] w3-selftest
[PASS] w4-selftest
[PASS] w5-selftest
[PASS] rules-table
[PASS] e2e-recompute
[PASS] vocab-closed
[PASS] config-gate
[PASS] lf-checkout
[PASS] crlf-checkout

== 汇总 ==
PASS  w1-selftest    
PASS  w2-selftest    
PASS  w3-selftest    
PASS  w4-selftest    
PASS  w5-selftest    
PASS  rules-table    
PASS  e2e-recompute  
PASS  vocab-closed   
PASS  config-gate    
PASS  lf-checkout    
PASS  crlf-checkout  

结果：11 通过 / 0 失败 / 0 跳过（Python 3.11.9）
exit=0

### 1114 克隆 B（core.autocrlf=true）检出与换行抽样
$ git -c core.autocrlf=true clone …; git config --local core.autocrlf; 抽样 CR 计数; .gitattributes
local core.autocrlf = true
HEAD = 3612b7547296f450b97486324605477b7f11634d
3612b75 runtime-detect v1.0：W1 拦截留痕 / W2 模型一致性 / W3 额度计量 / W4 行为效率 / W5 告警处理 / W6 一键测试与 CI
detect_config.yaml CR 数 = 0
actions.py CR 数 = 0
--- .gitattributes 前 4 行 ---
# 仓库内容统一 LF：提交与检出都不做换行转换，
# 使 manifest/claims 的 sha256 在 Windows 与 Linux 检出下完全一致。
* text=auto eol=lf
exit=0

### 1115 克隆 B：AWJ 一键测试
$ C:\python\python.exe tests\run_all.py（克隆 B）
检出换行口径：LF；Python 3.11.9
[PASS] rules-check
[PASS] schema-selftest
[PASS] cross-loader
[PASS] probe-m3
[PASS] pipeline clean-01
[PASS] pipeline tampered-number
[PASS] pipeline tampered-citation
[PASS] pipeline tampered-exaggeration
[PASS] pipeline truncated-trace
[PASS] pipeline library-01
[PASS] crlf-checkout
[PASS] build-determinism
[PASS] archives
[PASS] report-html
[SKIP] vs-head · 未启用（--vs-head）

== 汇总 ==
PASS  rules-check                     
PASS  schema-selftest                 
PASS  cross-loader                    
PASS  probe-m3                        
PASS  pipeline clean-01               
PASS  pipeline tampered-number        
PASS  pipeline tampered-citation      
PASS  pipeline tampered-exaggeration  
PASS  pipeline truncated-trace        
PASS  pipeline library-01             
PASS  crlf-checkout                   
PASS  build-determinism               
PASS  archives                        
PASS  report-html                     
SKIP  vs-head                         未启用（--vs-head）

结果：14 通过 / 0 失败 / 1 跳过（检出换行口径：LF；Python 3.11.9）
exit=0

### 1116 克隆 B：runtime-detect 一键测试
$ C:\python\python.exe runtime-detect\tests\run_all.py（克隆 B）
runtime-detect 一键测试；Python 3.11.9；根 C:\Users\Lucas\AppData\Local\Temp\rtw6clone\crlf\runtime-detect
[PASS] w1-selftest
[PASS] w2-selftest
[PASS] w3-selftest
[PASS] w4-selftest
[PASS] w5-selftest
[PASS] rules-table
[PASS] e2e-recompute
[PASS] vocab-closed
[PASS] config-gate
[PASS] lf-checkout
[PASS] crlf-checkout

== 汇总 ==
PASS  w1-selftest    
PASS  w2-selftest    
PASS  w3-selftest    
PASS  w4-selftest    
PASS  w5-selftest    
PASS  rules-table    
PASS  e2e-recompute  
PASS  vocab-closed   
PASS  config-gate    
PASS  lf-checkout    
PASS  crlf-checkout  

结果：11 通过 / 0 失败 / 0 跳过（Python 3.11.9）
exit=0

### 1117 README：QTA-06 归类 / 配置说明 / 动作钩子 / 自检
$ Select-String README.md
4: 依据：`design/运行时检测实施指令.md`。进度：**W1（拦截与留痕）、W2（模型一致性 MDL-01~04）、W3（额度计量 QTA-01~06）、W4（行为效率 BHV-01~05）、W5（告警与处理）、W6（一键测试 + CI + 文档收口）已完成**。
46: └── run_all.py         一键测试（串联 W1~W5 自检 + 端到端可复算 + 规则表同源 + 词表封闭 + 配置闸门）
205: QTA-06（消耗率 > 基线 × `baseline_k`，金额用 Σ `expected_est` 并要求覆盖率 ≥ `min_coverage`）。
225: **周期 1（同一 `(tool, args_hash)` 连续重复）单独用 `p1_min_cycles`（默认 3）**，降低正常重试 / 分页误报；
238: - BHV 之间及与 MDL-04 / QTA-06 同源场景不做抑制，evidence 互链、W5 按 (session, subject) 归并。
258: QTA-06 → `throttle` + `suspend_retry` + `human_review`（异常消耗止血，限流 + 挂起自动重试）；
262: **缺 fail-closed 钩子（`block_route` / `suspend_retry` / `freeze_billing` / `throttle`）立即抛 `ActionHookMissing`**，
269: ## 配置说明
278: | `quota.baselines` | QTA-06 消耗率基线（`cost_per_hour`） | **QTA-06 不判**（`baseline_missing`） |
289: ## 动作钩子接入与 enforce 开关
294: - **fail-closed 动作**（`block_route` / `suspend_retry` / `freeze_billing` / `throttle`）缺钩子 → 立即抛 `ActionHookMissing`，
304: engine.register("throttle", lambda d: limiter.throttle(d["session_id"], d["params"]))
330: - 指令 §5 的处理策略表未列 MDL-04 与 QTA-06，本实现按裁定分别归类：MDL-04 归"记账不符"
331: （`reconcile_register` + `human_review`，usage 偏差先对账核实再升级）；QTA-06 归"异常消耗止血"
332: （`throttle` + `suspend_retry` + `human_review`，消耗率超基线时额度正在被浪费，须限流 + 挂起自动重试）。
337: ## 自检
349: 一键测试（串联 W1~W5 自检 + 端到端可复算 + 规则表同源 + 词表封闭 + 配置闸门 + LF/CRLF 双检出）：
exit=0

### 1118 CI 增跑 runtime-detect
$ Get-Content .github\workflows\ci.yml
name: ci

on:
  push:
  pull_request:

jobs:
  run-all:
    name: run_all (${{ matrix.os }} / py${{ matrix.python-version }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
        python-version: ["3.11", "3.13"]
    steps:
      - uses: actions/checkout@v4
      - name: 固定换行口径
        run: git config core.autocrlf false
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - name: 安装依赖
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt
      - name: 一键测试
        run: python tests/run_all.py

  runtime-detect:
    name: runtime-detect (${{ matrix.os }} / py${{ matrix.python-version }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
        python-version: ["3.11", "3.13"]
    steps:
      - uses: actions/checkout@v4
      - name: 固定换行口径
        run: git config core.autocrlf false
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - name: 安装依赖
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt
      - name: 一键测试
        run: python runtime-detect/tests/run_all.py
exit=0

### 1119 验收基线钉住（远程 = 本地 HEAD）
$ git rev-parse HEAD; git ls-remote origin main
本地 HEAD = 3612b7547296f450b97486324605477b7f11634d
远程 main = 3612b7547296f450b97486324605477b7f11634d
exit=0

### 1120 runtime-detect 目录清单（提交后工作区）
$ Get-ChildItem runtime-detect -Recurse -File
detect_config.yaml  12356 字节
README.md  24791 字节
rules-table.md  2063 字节
rtdetect\__init__.py  2722 字节
rtdetect\actions.py  8738 字节
rtdetect\agent.py  1645 字节
rtdetect\canary.py  15692 字节
rtdetect\config.py  14097 字节
rtdetect\events.py  9830 字节
rtdetect\findings.py  2992 字节
rtdetect\gen_rules_md.py  2622 字节
rtdetect\hashing.py  1966 字节
rtdetect\model_identity.py  4201 字节
rtdetect\pricing.py  8495 字节
rtdetect\proxy.py  9755 字节
rtdetect\recorder.py  21769 字节
rtdetect\records.py  2639 字节
rtdetect\routing.py  4734 字节
rtdetect\similarity.py  3260 字节
rtdetect\store.py  4594 字节
rtdetect\tokenizer.py  5331 字节
rtdetect\detectors\__init__.py  346 字节
rtdetect\detectors\behavior.py  19396 字节
rtdetect\detectors\model.py  17044 字节
rtdetect\detectors\quota.py  26737 字节
tests\run_all.py  14917 字节
tests\w1_selftest.py  21041 字节
tests\w2_selftest.py  25972 字节
tests\w3_selftest.py  48278 字节
tests\w4_selftest.py  30503 字节
tests\w5_selftest.py  24048 字节
exit=0

## 3 偏离与待裁决

### 3.1 `throttle` 归入 fail-closed（请确认）

核验单只裁定 QTA-06 归"异常消耗止血"（`throttle` + `suspend_retry` + `human_review`），未明示 `throttle`
是否属 fail-closed。下属按"止血动作缺钩子等于静默放行"归入 `FAIL_CLOSED_ACTIONS`：
`enforce=true` 且未注册 `throttle` 钩子时抛 `ActionHookMissing`。若总工认为限流可降级为"跳过并登记"，
改 `FAIL_CLOSED_ACTIONS` 一处即可，判定 / 路由 / 决策不受影响。

### 3.2 双检出口径（说明，非偏离）

仓库 `.gitattributes` 为 `* text=auto eol=lf`，`eol=lf` 优先于 `core.autocrlf`，因此
`autocrlf=false` 与 `=true` 两次真实克隆的工作区**都是 LF**（证据 1111 / 1114 抽样 CR 计数为 0）。
CRLF 检出的覆盖由一键测试第 11 项 `crlf-checkout` 承担：副本全量转 CRLF（含 `scripts/hashutil.py`）后
重跑 W1~W5 自检与规则表 `--check`，全绿（证据 1106 / 1113 / 1116）。
若总工要求"真实 CRLF 工作区"复跑，需要临时摘掉 `eol=lf` 另做一次检出——请指示是否补做。

### 3.3 runtime-detect 依赖声明（请确认）

runtime-detect 未单独提供 `requirements.txt`，硬依赖 PyYAML（根 `requirements.txt` 已有 `PyYAML>=6.0`），
tiktoken 为可选依赖（缺失时 W2 的 B6 用例 `[SKIP]`，缺失路径由 B1 覆盖）。CI 两个 job 都只装根 `requirements.txt`。
若需独立声明，建议 `runtime-detect/requirements.txt` 写 `PyYAML>=6.0` + 注释说明 tiktoken 可选——请指示是否补。

### 3.4 归档提交口径

验收基线钉 `3612b75`（代码 + 文档）。本反馈文件 `design/feedback-runtime-detect-W6.md` 在基线之后另行归档提交，
不改变被验收对象；`ls-remote` 确认的远程 `main` 以基线号为准（证据 1119），归档提交后远程会前进一个提交。
