# 运行时检测 — W5 停线反馈

- 对象：《运行时检测 - W4 核验单》§三 W5 放行规格（告警与处理，免单独方案报批）；《运行时检测实施指令》§4/§5
- 状态：**W5 已完成，停线待核实；未提交、未推送**
- 基线：远程 main = `f77726c`（v1.1 已终验签核）；W1~W4 已核验通过
- 解释器：`C:\python\python.exe`（Python 3.11.9 + PyYAML 6.0.3；tiktoken 0.14.0 可用，证据 1001）

## 1 完成清单

### 1.1 按规格实现

| 文件 | 职责 |
| --- | --- |
| `rtdetect/events.py`（新） | `EventBuilder`：Finding → event（指令 §4 schema + 4 个治理字段）、`make_event_id` / `make_dedup_key` / `make_root_cause_id`、`group_root_causes()` 同源归并视图、`SuppressionRegistry` 降级 / 抑制登记 |
| `rtdetect/routing.py`（新） | `AlertRouter.route()`：分级路由（WARN 日志 / HIGH 通知 + 限流 / CRITICAL 强通知 + 挂起 + human_review），纯函数（限流依据传入 `history`） |
| `rtdetect/actions.py`（新） | `ActionEngine`：`POLICY` 规则 → 动作映射、`decide()`（纯函数）、`apply()` + 可插拔钩子（缺 fail-closed 钩子即抛 `ActionHookMissing`）、`telemetry_fault()`（fail-open WARN + 登记） |
| `rtdetect/config.py` | `ALERT_CHANNELS`、`alerts` / `alert_routing` / `alert_rate_limit` / `alert_actions` / `alert_telemetry` 访问器、`_validate_alerts()`（通道词表 + 不放宽闸门）；BHV-02 `p1_min_cycles` 校验 |
| `rtdetect/__init__.py` | 导出 `EventBuilder` / `AlertRouter` / `ActionEngine` / `ActionHookMissing` / `SuppressionRegistry` / `POLICY` / `ACTION_NAMES` / `EVENT_FIELDS` 等 |
| `detect_config.yaml` | 新增 `alerts` 节（routing / rate_limit / actions / telemetry）；BHV-02 阈值加 `p1_min_cycles: 3` |
| `rules-table.md` | 由配置重新生成（2063 字节，`--check` 通过） |
| `README.md` | 补 W5 用法与口径；已知局限补策略归类、限流范围、钩子边界三条 |
| `tests/w5_selftest.py`（新） | W5 自检 49 项（A event 与词表 / B dedup 与归并 / C 路由与限流 / D 决策与 fail 边界 / E 端到端 / F 规则表同源） |
| `tests/w4_selftest.py` | 按裁定改 D3（周期 1 需连续 3 次）并新增 D3b（连续 2 次不判），57 → 58 项 |

已签核模块改动仅一处：`detectors/behavior.py` 按 W4 核验单裁定 3 调整 BHV-02 周期 1 的圈数门槛（见 §1.3）；
`store.py` / `recorder.py` / `findings.py` / `detectors/model.py` / `detectors/quota.py` 本轮零改动
（`events.py` 只通过 `store.read_calls()` 现有只读接口取数）。

### 1.2 核验单 §三 七条规格的落地

1. **Finding → event 映射**：event 键集合固定为指令 §4 的 14 字段 + `dedup_key` / `root_cause_id` /
   `related_rule_ids` / `suppression`；`level` / `category` / `rule_id` 取自规则表，词表越界即抛错（A1、A2、A5~A7）。
2. **dedup 与同源归并**：`dedup_key = session_id|rule_id|subject`；同 `(session_id, subject)` 归为同一
   `root_cause_id`、`related_rule_ids` 互链，`group_root_causes()` 供告警层按根因聚合；**event 数恒等于 Finding 数，不抑制**（B1~B6）。
3. **告警路由**：WARN 仅 `log`；HIGH `log + notify` 且限流；CRITICAL `log + notify + pager` + 挂起会话 +
   `human_review_required=true`，且默认不限流（C1~C5）。
4. **处理决策引擎**（指令 §5）：MDL-01/03 → `block_route`；QTA-01/04 → `suspend_retry` + `reconcile_ticket` +
   `freeze_billing`；QTA-02/03/05/06 与 MDL-04 → `reconcile_register` + `human_review`；BHV-01~04 → `circuit_break` +
   `progress_checkpoint` + `limit_retry` + `cooldown`（超预算追加 `budget_terminate`）；BHV-05 → `force_backoff` +
   `terminate_after_k`；遥测瞬时故障 → fail-open WARN（D1~D8、D15）。
5. **动作执行边界**：`alerts.actions.enforce` 默认 `false`（只记录决策）；置 `true` 后缺 fail-closed 钩子
   （`block_route` / `suspend_retry` / `freeze_billing`）立即抛 `ActionHookMissing`；非 fail-closed 动作缺钩子则跳过并登记（D10~D13）。
6. **降级登记**：Finding 降级、CRITICAL 强制 human_review、限流、动作跳过、遥测故障全部进 `SuppressionRegistry`，
   并挂到对应 event 的 `suppression` 字段（A8、A9、C4、D13、D15）。
7. **验收**：见 §1.4。

### 1.3 W4 核验单裁定 3 的落地（BHV-02 周期 1 灵敏度）

`detect_config.yaml` 的 BHV-02 阈值新增 `p1_min_cycles: 3`（可配，校验 ≥ 2）；`behavior.py` 中周期 1 用
`p1_min_cycles`、周期 ≥ 2 仍用 `min_cycles`。W4 自检 D3 改为"连续 3 次命中（周期 1、3 圈）"，新增 D3b
"连续 2 次不判"，W4 自检 57 → 58 项全绿（证据 1009）。README 已同步。

### 1.4 验收对照（核验单 §三.7）

| 验收项 | 结果 | 证据 |
| --- | --- | --- |
| ① 分级路由正确 | 通过 | C1 / C2 / C3 / C5；证据 1012 场景"分级路由" |
| ② dedup / 归并生效 | 通过 | B1~B6；证据 1012 场景"同源归并视图" |
| ③ fail-closed / fail-open 边界正确 | 通过 | D1 / D2 / D11 / D13 / D15；C7 / C8（配置不放宽闸门）；证据 1012 场景五、场景六 |
| ④ CRITICAL 必 human_review | 通过 | A8 / D6；证据 1012 QTA-04 event |
| ⑤ 动作决策可复算（同输入两次一致） | 通过 | D9 / E5；证据 1005 / 1014 |
| ⑥ 词表封闭 | 通过 | A1 / A2 / A5 / A6 / A7 / D14 / D16；C7 |
| ⑦ 回归 W1~W4 自检 + AWJ `run_all` + 规则表 `--check` 全绿 | 通过 | 1006 / 1007 / 1008 / 1009 / 1010 / 1011 |

### 1.5 本轮未做

- 未提交、未推送（按 W4 核验单：统一 W6 全量回归后提交推送）。
- 未实现 W6（注入正负例 + canary + 对账 + 行为探针 + 一键测试的终验收口）。
- 未实现真实动作：阻断 / 熔断 / 退款 / 冻结计费均为**可插拔钩子**，由调用方接入；本库只产出决策记录，
  `enforce=false` 时不执行任何动作。
- 未实现告警通道的真实投递：`notify` / `pager` 只产出通道决策，不发消息。

## 2 核实证据

**证据 1001｜环境与解释器**

命令：

```
& "C:\python\python.exe" -c "import sys, yaml, tiktoken; print(sys.version); print(yaml.__version__); ..."
```

输出：

```
python 3.11.9
pyyaml 6.0.3
tiktoken 0.14.0
tiktoken_usable True

exit=0
```

**证据 1002｜文件清单（W5 后 runtime-detect/ 全量）**

命令：

```
Get-ChildItem -LiteralPath "D:\ai agent work judge\runtime-detect" -Recurse -File | Select-Object @{n="path";e={$_.FullName.Substring($repo.Length+1)}}, Length | Format-Table -AutoSize | Out-String -Width 200
```

输出：

```

path                                          Length
----                                          ------
runtime-detect\detect_config.yaml              12356
runtime-detect\README.md                       20676
runtime-detect\rules-table.md                   2063
runtime-detect\rtdetect\__init__.py             2722
runtime-detect\rtdetect\actions.py              8361
runtime-detect\rtdetect\agent.py                1645
runtime-detect\rtdetect\canary.py              15692
runtime-detect\rtdetect\config.py              14097
runtime-detect\rtdetect\events.py               9830
runtime-detect\rtdetect\findings.py             2992
runtime-detect\rtdetect\gen_rules_md.py         2622
runtime-detect\rtdetect\hashing.py              1966
runtime-detect\rtdetect\model_identity.py       4201
runtime-detect\rtdetect\pricing.py              8495
runtime-detect\rtdetect\proxy.py                9755
runtime-detect\rtdetect\recorder.py            21769
runtime-detect\rtdetect\records.py              2639
runtime-detect\rtdetect\routing.py              4734
runtime-detect\rtdetect\similarity.py           3260
runtime-detect\rtdetect\store.py                4594
runtime-detect\rtdetect\tokenizer.py            5331
runtime-detect\rtdetect\detectors\__init__.py    346
runtime-detect\rtdetect\detectors\behavior.py  19396
runtime-detect\rtdetect\detectors\model.py     17044
runtime-detect\rtdetect\detectors\quota.py     26737
runtime-detect\tests\w1_selftest.py            21041
runtime-detect\tests\w2_selftest.py            25972
runtime-detect\tests\w3_selftest.py            48278
runtime-detect\tests\w4_selftest.py            30503
runtime-detect\tests\w5_selftest.py            20941
```

**证据 1003｜W5 自检第一次（49 项）**

命令：

```
& "C:\python\python.exe" "D:\ai agent work judge\runtime-detect\tests\w5_selftest.py"
```

输出：

```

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
[PASS] D3 QTA-02/03/05/06 → 对账修正登记 + 人工复核（fail-open 动作） — ['reconcile_register', 'human_review']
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

== F 规则表 md 同源 ==
[PASS] F1 rules-table.md 与配置同源（含 p1_min_cycles）
[PASS] F2 --check 通过 — [PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md

合计 49 项：49 PASS / 0 FAIL

exit=0
```

**证据 1005｜W5 自检两次运行一致性**

命令：

```
& "C:\python\python.exe" compare_runs.py 1003_w5_run1.txt 1004_w5_run2.txt
```

输出：

```
run1 行数=65  run2 行数=65
剔除临时目录随机名后逐行一致：True（差异行数 0）

exit=0
```

**证据 1006｜W1 回归（65 项）**

命令：

```
& "C:\python\python.exe" "D:\ai agent work judge\runtime-detect\tests\w1_selftest.py"
```

输出：

```

== A 配置与词表 ==
[PASS] A1 规则表 15 条且 rule_id 齐全 — 15 条
[PASS] A2 非法 level 被拒（词表封闭） — MDL-01 level='MEDIUM' 不在词表 ('INFO', 'WARN', 'HIGH', 'CRITICAL')
[PASS] A3 非法 category 被拒 — QTA-01 category='billing' 不在词表 ('model', 'quota', 'behavior')
[PASS] A4 非法 rule_id 被拒 — 非法 rule_id：'XXX-99'（应形如 MDL-01 / QTA-04 / BHV-05）
[PASS] A5 检测器不得自造 rule_id — 'rule_id 不在规则表：MDL-99'
[PASS] A6 非法 snapshot 模式被拒 — record.snapshot='partial' 不在 ('none', 'hash', 'full')
[PASS] A7 别名归一（空表为恒等）
[PASS] A8 别名归一（命中替换）

== B 哈希口径 ==
[PASS] B1 复用 AWJ hashutil — D:\ai agent work judge\scripts\hashutil.py
[PASS] B2 LF/CRLF 同内容同哈希
[PASS] B3 孤立 CR 归一
[PASS] B4 口径等同 AWJ sha256_bytes
[PASS] B5 JSON 哈希与键序无关
[PASS] B6 None 不编造哈希
[PASS] B7 同义 JSON 文本与结构化对象同哈希（规范化一致）
[PASS] B8 不同结构不撞哈希

== C per-call 记录 ==
[PASS] C1 calls.jsonl 落一行 — 1 行
[PASS] C2 落盘键集合与记录一致 — 28 键
[PASS] C3 自报 usage 落盘
[PASS] C4 served_model / requested_model
[PASS] C5 prompt_hash 与独立计算一致
[PASS] C6 params_hash 与独立计算一致
[PASS] C7 output_hash 与独立计算一致
[PASS] C8 tool_args_hash 与独立计算一致
[PASS] C9 指纹含 system_fingerprint / logprobs / 头
[PASS] C10 凭据类响应头不落盘 — ['content-type', 'x-request-id']
[PASS] C11 计费与余额字段
[PASS] C12 未实现字段保持 None（不编造）
[PASS] C13 hash 模式不落原始快照
[PASS] C14 落盘恒定 LF — 1902 字节
[PASS] C15 full 模式落原始请求/响应 — C:\Users\Lucas\AppData\Local\Temp\rtdetect-w1-pfm0b67_\c-full\sess-f\snapshots\rid-f1.json
[PASS] C16 快照超限截断并留全文哈希 — original_bytes=439

== D 确定性 ==
[PASS] D1 同输入两次记录逐键相等
[PASS] D2 哈希字段稳定

== E per-session 聚合 ==
[PASS] E1 call_count / tokens_spent / cost_spent — 4 / 72 / 0.03
[PASS] E2 repeat_ratio = 重复调用/总调用 — 0.5
[PASS] E3 tool_repeat_count（3 连相同 → 2） — 2
[PASS] E4 progress_events
[PASS] E5 idle_elapsed_ms 自上次进展起算 — 0
[PASS] E6 tokens_per_progress — 72.0
[PASS] E7 counters 累加明细 — {"tool_calls": 4, "errors": 0, "usage_missing": 0, "charged_calls": 3, "repeat_calls": 2}
[PASS] E8 W3/W4 字段按实计算、不编造 — sim=1.0（4 次响应文本相同）/ rate=None
[PASS] E9 session.json 落盘且可复核
[PASS] E10 events.jsonl 留痕（tool 4 + progress 1） — 5
[PASS] E11 无进展时 idle 自会话起点算 — 30000
[PASS] E12 无进展时 tokens_per_progress = tokens_spent

== F 路径安全（fail-closed） ==
[PASS] F1 非法 session_id 被拒：'../evil'
[PASS] F1 非法 session_id 被拒：'a/b'
[PASS] F1 非法 session_id 被拒：'..'
[PASS] F1 非法 session_id 被拒：''
[PASS] F1 非法 session_id 被拒：'sess;DROP'
[PASS] F2 非法 request_id 被拒

== G instrument_call ==
[PASS] G1 正常信封落一条记录
[PASS] G2 异常照常抛出且留痕 — RuntimeError
[PASS] G3 信封缺 body 被拒（不静默丢留痕） — call(body) 必须返回含 'body' 键的信封 dict（见 instrument_call 文档）

== G ASGI 中间件 ==
[PASS] H1 JSON 响应被拦截并留痕 — 1 行
[PASS] H2 status / model / usage 捕获
[PASS] H3 ttft / latency 有值 — ttft=0 latency=0
[PASS] H4 响应头凭据不落盘
[PASS] H5 session/agent 取自请求头
[PASS] H6 非拦截路径透传且不留痕
[PASS] H7 SSE 流式拼接文本并取末块 usage — output_hash=2cf24dba5fb0 total=5
[PASS] H8 流式标记留痕
[PASS] H9 请求体不可解析 → 标记且不编造哈希
[PASS] H10 应用异常照常抛出且留痕 — RuntimeError

合计 65 项：65 PASS / 0 FAIL

exit=0
```

**证据 1007｜W2 回归（56 项）**

命令：

```
& "C:\python\python.exe" "D:\ai agent work judge\runtime-detect\tests\w2_selftest.py"
```

输出：

```

== A 三层归一 ==
[PASS] A1 别名表命中 — {'raw': 'gpt4o', 'canonical': 'gpt-4o', 'family': 'gpt-4o', 'version': None, 'resolved': True}
[PASS] A2 钉版本解析 — {'raw': 'gpt-4o-2024-08-06', 'canonical': 'gpt-4o-2024-08-06', 'family': 'gpt-4o', 'version': '2024-08-06', 'resolved': True}
[PASS] A3 浮动标记不钉版本 — {'raw': 'gpt-4o-latest', 'canonical': 'gpt-4o', 'family': 'gpt-4o', 'version': None, 'resolved': True}
[PASS] A4 变体后缀不合并 — {'raw': 'gpt-4o-mini-2024-07-18', 'canonical': 'gpt-4o-mini-2024-07-18', 'family': 'gpt-4o-mini', 'version': '2024-07-18', 'resolved': True}
[PASS] A5 去 provider 前缀 — {'raw': 'openai/gpt-4o', 'canonical': 'gpt-4o', 'family': 'gpt-4o', 'version': None, 'resolved': True}
[PASS] A6 Anthropic 写法归一 — {'raw': 'claude-3-5-sonnet-20241022', 'canonical': 'claude-3.5-sonnet-20241022', 'family': 'claude-3.5-sonnet', 'version': '20241022', 'resolved': True}
[PASS] A7 Bedrock 版本后缀 — {'raw': 'anthropic.claude-3-5-sonnet-20241022-v1:0', 'canonical': 'claude-3.5-sonnet-20241022.v1:0', 'family': 'claude-3.5-sonnet', 'version': '20241022.v1:0', 'resolved': True}
[PASS] A8 o1-preview 独立族 — {'raw': 'o1-preview', 'canonical': 'o1-preview', 'family': 'o1-preview', 'version': None, 'resolved': True}
[PASS] A9 表外名不解析 — {'raw': 'my-custom-model', 'canonical': None, 'family': None, 'version': None, 'resolved': False}
[PASS] A10 None / 空串不解析

== B 独立 tokenizer ==
[PASS] B1 tiktoken 缺失 → unavailable — {'tokens': None, 'approximate': False, 'provider': 'unavailable', 'unavailable': True}
[PASS] B2 非 OpenAI 族走启发式并标 approximate — {'tokens': 4, 'approximate': True, 'provider': 'char_class', 'unavailable': False}
[PASS] B3 注入 backend 走精确路径 — {'tokens': 5, 'approximate': False, 'provider': 'tiktoken', 'unavailable': False}
[PASS] B4 prompt 估算含消息开销 — {'tokens': 9, 'approximate': False, 'provider': 'tiktoken', 'unavailable': False}
[PASS] B5 completion 估算 — {'tokens': 2, 'approximate': False, 'provider': 'tiktoken', 'unavailable': False}
[PASS] B6 真实 tiktoken 路径 — {'tokens': 2, 'approximate': False, 'provider': 'tiktoken', 'unavailable': False}

== C 记录层 W2 扩展 ==
[PASS] C1 新记录必带 requested_model_raw — gpt-4o
[PASS] C2 est_* 落盘 — 9 / 2
[PASS] C3 tokenizer 证据落盘 — {"approximate": false, "completion": {"approximate": false, "provider": "tiktoken", "tokens": 2, "unavailable": false}, "family": "gpt-4o", "prompt": {"approximate": false, "provider": "tiktoken", "tokens": 9, "unavailable": false}, "unavailable": false}
[PASS] C4 fingerprint.canary 默认 None
[PASS] C5 tokenizer 不可用 → est_* 为 null
[PASS] C6 非 OpenAI 族落 approximate 估算 — {"approximate": true, "completion": {"approximate": true, "provider": "char_class", "tokens": 1, "unavailable": false}, "family": "claude-3.5-sonnet", "prompt": {"approximate": true, "provider": "char_class", "tokens": 6, "unavailable": false}, "unavailable": false}

== D MDL-01 / MDL-02 ==
[PASS] D1 族异 → MDL-01 HIGH — ['MDL-01'] / HIGH
[PASS] D2 证据同时给声明值与自报值
[PASS] D3 钉版本被换版本 → MDL-02 WARN — ['MDL-02'] / WARN
[PASS] D4 上游只报族名 → 不产 Finding — ['served_version_absent']
[PASS] D5 表外名 → 不产 Finding 只打标 — ['model_identity_unresolved']
[PASS] D6 未钉版本不判 MDL-02 — []
[PASS] D7 历史无 raw → 标 raw_missing 且用归一值继续判定 — ['MDL-01'] / ['raw_missing', 'usage_unestimable']

== E MDL-03 canary ==
[PASS] E1 canary 全过 → 无 MDL-03 — []
[PASS] E2 canary 记录落 __canary__ 会话 — 4 条
[PASS] E3 能力缺失 → MDL-03 CRITICAL — ['MDL-03']
[PASS] E4 CRITICAL 必带 human_review
[PASS] E5 Finding 必带 searched_scope / evidence / threshold_snapshot
[PASS] E6 每 (session, subject) 只复核一次 — 4 → 4
[PASS] E7 served_model 变化 → 新 subject 触发复核 — 4 → 8
[PASS] E8 探针未跑满 → 降级 WARN + downgraded_from + human_review — WARN / CRITICAL
[PASS] E9 未跑满不出现 CRITICAL
[PASS] E10 该族无适用探针 → 不复核、不判定 — [] / canary 记录 0 条

== F MDL-04 usage 偏差 ==
[PASS] F1 连续 3 次超标 → MDL-04 HIGH — ['MDL-04']
[PASS] F2 偏差方向记 evidence — {"declared": {"reported_total": 20}, "independent": {"estimated_total": 11, "approximate": false}, "delta": 9, "abs_deviation": 0.8181818181818182, "direction": "over", "over_limit_total": 3, "latest_abs_deviation": 0.8181818181818182, "latest_direction": "over"}
[PASS] F3 偏差在阈值内 → 零误报 — []
[PASS] F4 连续被打断 → 不命中 — []
[PASS] F5 偏差取绝对值（under 也命中） — under
[PASS] F6 approximate 不参与判定 — ['approximate_not_judged', 'approximate_not_judged', 'approximate_not_judged']
[PASS] F7 approximate 估算仍落盘留痕
[PASS] F8 tokenizer 不可用 → est_* 为 null
[PASS] F9 会话级降级 WARN 且只一条 — 1 条

== G 可复算与阈值可配 ==
[PASS] G1 同 calls.jsonl 重放两次逐键一致 — 4 findings / 0 markers
[PASS] G2 判定无副作用（不写记录） — ['calls.jsonl']
[PASS] G3 放宽阈值 → 结论变化（逻辑零改动）
[PASS] G4 改连续次数阈值 → 结论变化
[PASS] G5 canary 会话被排除

== H 规则表 md 同源 ==
[PASS] H1 rules-table.md 与配置同源
[PASS] H2 --check 通过 — [PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w2-huxccn2x\rules-table-tampered.md

合计 56 项：56 PASS / 0 FAIL

exit=0
```

**证据 1008｜W3 回归（79 项）**

命令：

```
& "C:\python\python.exe" "D:\ai agent work judge\runtime-detect\tests\w3_selftest.py"
```

输出：

```

== A 费率引擎 ==
[PASS] A1 per_token 复算（独立估算） — 4.25e-05
[PASS] A2 自报复算只入 evidence — 7.500000000000001e-05
[PASS] A3 倍率口径（provider 级 plan + multiplier） — up2-markup / 7.65e-05
[PASS] A4 per_call 不依赖 token（est 缺失仍可复算） — 0.002
[PASS] A5 min_charge 生效 — 0.5
[PASS] A6 最具体匹配（版本级覆盖族级） — version
[PASS] A7 同具体度多 plan → 歧义不判 — pricing_ambiguous
[PASS] A8 表外族 → 未命中不判 — pricing_unresolved
[PASS] A9 basis=served 标记自报参与复算 — served/True
[PASS] A10 非法 mode 配置即报错 — pricing plan 'bad' mode='per_gram' 不在 ('per_token', 'per_call')

== B 记录层 W3 填充 ==
[PASS] B1 expected_cost 落盘（独立估算口径） — 4.25e-05
[PASS] B2 evidence.pricing 落盘 — {"basis": "requested", "basis_self_reported": false, "currency": "USD", "expected_est": 4.25e-05, "expected_reported": 7.500000000000001e-05, "min_charge": 0.0, "mode": "per_token", "multiplier": 1.0, "per_call": null, "plan_id": "up1-gpt-4o", "rate_in_per_1m": 2.5, "rate_out_per_1m": 10.0, "reason": null, "resolved": true, "token_required": true, "unestimable_reason": null}
[PASS] B3 charge_currency / charge_events 经 evidence_extra 落盘 — {"charge_currency": "CNY", "charge_events": [{"amount": 0.01, "source": "callback", "ts": "t1"}]}
[PASS] B4 session consumption_rate 落盘（Σ expected_cost / 窗口小时） — 0.00051
[PASS] B5 未配费率 → expected_cost 为 null（不编造） — None

== C QTA-01 / QTA-02 ==
[PASS] C1 超额 → QTA-01 HIGH — ['QTA-01'] / HIGH
[PASS] C2 少收 → QTA-02 HIGH — ['QTA-02']
[PASS] C3 tol 内干净流量零误报 — []
[PASS] C4 倍率口径正例命中 — ['QTA-01']
[PASS] C5 per_call 口径正例命中 — ['QTA-01']
[PASS] C6 per_call 口径干净负例零误报 — []
[PASS] C7 hint=token_deviation（自报复算吻合、独立复算偏离） — token_deviation
[PASS] C8 与 MDL-04 互链 — ['MDL-04']
[PASS] C9 hint=rate_or_arithmetic（连自报复算也不吻合） — rate_or_arithmetic
[PASS] C10 served≠requested 时 QTA-02 仍判且互链 MDL-01 — ['QTA-02']
[PASS] C11 basis=served → 降级 WARN + human_review，不按 HIGH 定罪 — WARN / HIGH
[PASS] C12 币种不一致 → marker 不判 — ['currency_mismatch', 'balance_missing', 'window_too_short']
[PASS] C13 expected=0 时按绝对差判（不除零） — ['QTA-01']

== D QTA-03 ==
[PASS] D1 余额差 ≠ actual_charged → QTA-03 HIGH — ['QTA-03']
[PASS] D2 窗口起点不判（无前序快照） — ['pricing_unresolved', 'pricing_unresolved', 'balance_window_start', 'window_too_short']
[PASS] D3 evidence 给余额与扣费 — {"balance_delta": 0.010000000000000009, "diff": -0.009999999999999992, "direction": "under"}
[PASS] D4 精确对账干净负例零误报 — []
[PASS] D5 窗口不连续（并发/快照丢失）→ 不判 — ['pricing_unresolved', 'pricing_unresolved', 'balance_window_start', 'balance_window_ambiguous', 'window_too_short']
[PASS] D6 余额缺失 → 不判 — ['pricing_unresolved', 'pricing_unresolved', 'balance_missing', 'balance_missing', 'window_too_short']
[PASS] D7 余额增加（负余额差）同样判 — ['QTA-03']

== E QTA-04 ==
[PASS] E1 同 request_id 两次扣费 → QTA-04 CRITICAL + human_review — ['QTA-04']
[PASS] E2 evidence 记扣费明细 — {"charge_count": 2, "charges": [{"ts": "2023-11-14T22:13:20.000Z", "amount": 0.01, "source": "call_record"}, {"ts": "2023-11-14T22:13:21.000Z", "amount": 0.01, "source": "call_record"}], "charge_events": null}
[PASS] E3 完全相同的落盘行（ts+金额）去重后不判 — []
[PASS] E4 charge_events 两次扣费 → 命中 — ['QTA-04']
[PASS] E5 不同 request_id 干净负例零误报 — []

== F QTA-05 ==
[PASS] F1 有扣费无 usage → QTA-05 HIGH — ['QTA-05', 'QTA-01']
[PASS] F2 per_call 豁免（按次计费不需要 usage） — ['usage_not_required', 'balance_missing', 'window_too_short']
[PASS] F3 usage 齐全干净负例零误报 — ['QTA-01']
[PASS] F4 usage 部分缺失（仅 total）不判 QTA-05 — ['QTA-01']

== G QTA-06 ==
[PASS] G1 消耗率 > 基线×k → QTA-06 HIGH — ['QTA-06']
[PASS] G2 evidence 给独立金额、覆盖率与基线 — {"cost_spent_est": 0.0001275, "estimable_calls": 3, "coverage": 1.0}
[PASS] G3 基线内干净负例零误报 — []
[PASS] G4 基线未配 → 不判 — ['balance_missing', 'balance_missing', 'balance_missing', 'baseline_missing']
[PASS] G5 窗口不足 → 不判 — ['balance_missing', 'balance_missing', 'balance_missing', 'window_too_short']
[PASS] G6 覆盖率不足 → 不判 — ['pricing_unresolved', 'balance_missing', 'balance_missing', 'balance_missing', 'balance_missing', 'rate_coverage_low']
[PASS] G7 基线歧义 → 不判 — ['balance_missing', 'balance_missing', 'balance_missing', 'baseline_ambiguous']

== H 不可判场景 ==
[PASS] H1 费率未命中 → 不产 Finding — ['pricing_unresolved', 'balance_missing', 'window_too_short']
[PASS] H2 表外族 → 不产 Finding — []
[PASS] H3 费率歧义 → 不产 Finding — ['pricing_ambiguous', 'balance_missing', 'window_too_short']
[PASS] H4 approximate 不参与 QTA 判定（只留痕） — ['cost_unestimable', 'balance_missing', 'window_too_short']
[PASS] H5 tokenizer 不可用 → 不产 Finding — ['cost_unestimable', 'balance_missing', 'window_too_short']
[PASS] H6 无扣费 → 不产 Finding — ['charge_missing', 'balance_missing', 'no_charged_calls']

== I 可复算与阈值可配 ==
[PASS] I1 同 calls.jsonl 重放两次逐键一致 — 2 findings
[PASS] I2 判定无副作用（不写记录） — 4031 字节
[PASS] I3 放宽 QTA-01 tol → 超额不再命中 — ['QTA-02']
[PASS] I4 放宽 QTA-03 abs_tol → 余额不符不再命中 — ['QTA-01', 'QTA-02']
[PASS] I5 提高 QTA-04 min_charges → 两次扣费不再命中 — ['QTA-01', 'QTA-01']
[PASS] I6 提高 QTA-06 baseline_k → 消耗率不再命中 — []
[PASS] I7 提高 min_window_ms → 窗口不足不判 — ['balance_missing', 'balance_missing', 'balance_missing', 'window_too_short']
[PASS] I8 提高 min_coverage → 覆盖率不足不判 — ['pricing_unresolved', 'balance_missing', 'balance_missing', 'balance_missing', 'balance_missing', 'rate_coverage_low']

== J canary 排除与配额 ==
[PASS] J1 canary 会话对账排除 — ['canary_session_excluded']
[PASS] J2 canary 记录已落盘 — 4 条
[PASS] J3 配额超限 → 探针不执行（不烧额度） — 5 → 5
[PASS] J4 被拦下的复核仍落记录（可复算） — 4 条 / quota_exceeded:max_calls_per_session
[PASS] J5 配额超限 → MDL-03 降级 WARN + human_review，不出现 CRITICAL — ['HIGH', 'WARN']
[PASS] J6 配额用量只计已执行探针 — quota={'calls': 4, 'cost': 0.0, 'calls_last_hour': 4}

== K W2 三约束落地 ==
[PASS] K1 探针显式 status（P3 disabled / P6 unimplemented） — {"P1": "enabled", "P2": "enabled", "P3": "disabled", "P4": "enabled", "P5": "enabled", "P6": "unimplemented"}
[PASS] K2 关闭/未实现探针不进入断言集 — ['P1', 'P2', 'P4', 'P5']
[PASS] K3 pass_rate 分母只算启用且适用探针（0.75 = 3/4） — 0.75 / 4
[PASS] K4 MDL-04 evidence 记持续超标累计与最新偏差 — {"over_limit_total": 5, "latest_abs_deviation": 89.9090909090909, "latest_direction": "over"}
[PASS] K5 只报一条 Finding（每会话每族一次） — ['MDL-04']

== L 规则表 md 同源 ==
[PASS] L1 rules-table.md 与配置同源
[PASS] L2 --check 通过 — [PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md
[PASS] L3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w3-uybu6zl0\rules-table-tampered.md

合计 79 项：79 PASS / 0 FAIL

exit=0
```

**证据 1009｜W4 回归（58 项，含 p1_min_cycles 裁定）**

命令：

```
& "C:\python\python.exe" "D:\ai agent work judge\runtime-detect\tests\w4_selftest.py"
```

输出：

```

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
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w4-46zjdc_q\rules-table-tampered.md

合计 58 项：58 PASS / 0 FAIL

exit=0
```

**证据 1010｜AWJ 一键测试回归**

命令：

```
& "C:\python\python.exe" "D:\ai agent work judge\tests\run_all.py"
```

输出：

```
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
```

**证据 1011｜规则表同源校验**

命令：

```
& "C:\python\python.exe" -m rtdetect.gen_rules_md --check
```

输出：

```
[PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md

exit=0
```

**证据 1012｜端到端样例（检测 → event → 路由 → 决策 → 限流 → fail-open / fail-closed）**

命令：

```
& "C:\python\python.exe" demo_detect_w5.py <临时目录>\sample_a
```

输出：

```
--- 场景一~三 event（Finding → event，schema 封闭 + 治理字段） ---
[
  {
    "action_taken": null,
    "actual_charged": null,
    "category": "model",
    "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
    "delta": null,
    "event_id": "evt-a06681a170f22f19",
    "evidence": {
      "declared": {
        "requested_model_raw": "gpt-4o"
      },
      "normalized": {
        "requested": {
          "canonical": "gpt-4o",
          "family": "gpt-4o",
          "raw": "gpt-4o",
          "resolved": true,
          "version": null
        },
        "served": {
          "canonical": "gpt-4o-mini-2024-07-18",
          "family": "gpt-4o-mini",
          "raw": "gpt-4o-mini-2024-07-18",
          "resolved": true,
          "version": "2024-07-18"
        }
      },
      "raw_missing": false,
      "self_reported": {
        "served_model_raw": "gpt-4o-mini-2024-07-18"
      }
    },
    "expected_cost": 0.0001025,
    "human_review_required": false,
    "level": "HIGH",
    "related_rule_ids": [],
    "request_id": "rid-model",
    "requested_model": "gpt-4o",
    "root_cause_id": "rc-5bad1f2b00e2",
    "rule_id": "MDL-01",
    "served_model": "gpt-4o-mini-2024-07-18",
    "session_id": "sess-model",
    "suppression": [],
    "threshold_snapshot": {
      "mode": "family"
    },
    "tokens": {
      "completion": 5,
      "est_completion": 8,
      "est_prompt": 9,
      "prompt": 10
    },
    "ts": "2023-11-14T22:13:20.000Z"
  },
  {
    "action_taken": null,
    "actual_charged": 0.01,
    "category": "quota",
    "dedup_key": "sess-dup|QTA-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
    "delta": 0.0098975,
    "event_id": "evt-1b269d7ea2c2e2b6",
    "evidence": {
      "cost_decomposition": {
        "actual": 0.01,
        "delta_vs_est": 0.0098975,
        "delta_vs_reported": 0.009925,
        "expected_est": 0.0001025,
        "expected_reported": 7.500000000000001e-05,
        "hint": "rate_or_arithmetic",
        "token_deviation": -0.11764705882352941
      },
      "declared": {
        "actual_charged": 0.01,
        "charge_currency": null,
        "reported_usage": {
          "completion": 5,
          "prompt": 10,
          "total": 15
        }
      },
      "independent": {
        "approximate": false,
        "est_tokens": {
          "completion": 8,
          "prompt": 9
        },
        "expected_est": 0.0001025
      },
      "normalized": {
        "requested": {
          "canonical": "gpt-4o",
          "family": "gpt-4o",
          "raw": "gpt-4o",
          "resolved": true,
          "version": null
        },
        "served": {
          "canonical": "gpt-4o-2024-08-06",
          "family": "gpt-4o",
          "raw": "gpt-4o-2024-08-06",
          "resolved": true,
          "version": "2024-08-06"
        }
      },
      "pricing": {
        "basis": "requested",
        "basis_self_reported": false,
        "currency": "USD",
        "expected_est": 0.0001025,
        "expected_reported": 7.500000000000001e-05,
        "min_charge": 0.0,
        "mode": "per_token",
        "multiplier": 1.0,
        "per_call": null,
        "plan_id": "up1-gpt-4o",
        "rate_in_per_1m": 2.5,
        "rate_out_per_1m": 10.0,
        "reason": null,
        "resolved": true,
        "token_required": true,
        "unestimable_reason": null
      },
      "raw_missing": false,
      "related_rules": [],
      "self_reported": {
        "expected_reported": 7.500000000000001e-05
      },
      "served_differs_from_requested": false
    },
    "expected_cost": 0.0001025,
    "human_review_required": false,
    "level": "HIGH",
    "related_rule_ids": [],
    "request_id": "rid-dup",
    "requested_model": "gpt-4o",
    "root_cause_id": "rc-3d623bb12975",
    "rule_id": "QTA-01",
    "served_model": "gpt-4o-2024-08-06",
    "session_id": "sess-dup",
    "suppression": [],
    "threshold_snapshot": {
      "abs_tol": 1e-06,
      "tol": 0.05
    },
    "tokens": {
      "completion": 5,
      "est_completion": 8,
      "est_prompt": 9,
      "prompt": 10
    },
    "ts": "2023-11-14T22:13:20.000Z"
  },
  {
    "action_taken": null,
    "actual_charged": 0.01,
    "category": "quota",
    "dedup_key": "sess-dup|QTA-04|request_id|rid-dup",
    "delta": 0.0098975,
    "event_id": "evt-8516df3f23a6050d",
    "evidence": {
      "declared": {
        "charge_count": 2,
        "charge_events": [
          {
            "amount": 0.01,
            "ts": "t1"
          },
          {
            "amount": 0.01,
            "ts": "t2"
          }
        ],
        "charges": [
          {
            "amount": 0.01,
            "source": "call_record",
            "ts": "2023-11-14T22:13:20.000Z"
          }
        ]
      },
      "note": "同 request_id 出现多次扣费"
    },
    "expected_cost": 0.0001025,
    "human_review_required": true,
    "level": "CRITICAL",
    "related_rule_ids": [],
    "request_id": "rid-dup",
    "requested_model": "gpt-4o",
    "root_cause_id": "rc-2c1befad0310",
    "rule_id": "QTA-04",
    "served_model": "gpt-4o-2024-08-06",
    "session_id": "sess-dup",
    "suppression": [],
    "threshold_snapshot": {
      "min_charges": 2
    },
    "tokens": {
      "completion": 5,
      "est_completion": 8,
      "est_prompt": 9,
      "prompt": 10
    },
    "ts": "2023-11-14T22:13:20.000Z"
  },
  {
    "action_taken": null,
    "actual_charged": null,
    "category": "behavior",
    "dedup_key": "sess-loop|BHV-01|prompt|0279b51f29eb57314bf581d2d15fc409c1c44aa2eddd8f55cd4736db34cbfa93|960e9886e1bff92dceaf7f3850d2fe2f81776879f9077ef7e59f0e0fa929f504",
    "delta": null,
    "event_id": "evt-5286078ba5797637",
    "evidence": {
      "declared": {
        "params_hash": "960e9886e1bff92dceaf7f3850d2fe2f81776879f9077ef7e59f0e0fa929f504",
        "prompt_hash": "0279b51f29eb57314bf581d2d15fc409c1c44aa2eddd8f55cd4736db34cbfa93",
        "request_ids": [
          "rid-loop-0",
          "rid-loop-1",
          "rid-loop-2"
        ]
      },
      "independent": {
        "max_similarity": 1.0,
        "method": "char_shingle_jaccard",
        "min_similarity": 1.0,
        "pairs": 2
      },
      "related_rules": [
        "BHV-02"
      ],
      "run_length": 3
    },
    "expected_cost": 0.0001025,
    "human_review_required": false,
    "level": "HIGH",
    "related_rule_ids": [
      "BHV-02"
    ],
    "request_id": "rid-loop-2",
    "requested_model": "gpt-4o",
    "root_cause_id": "rc-b4848c1b570d",
    "rule_id": "BHV-01",
    "served_model": "gpt-4o-2024-08-06",
    "session_id": "sess-loop",
    "suppression": [],
    "threshold_snapshot": {
      "min_repeat": 3,
      "min_similarity": 0.95
    },
    "tokens": {
      "completion": 5,
      "est_completion": 8,
      "est_prompt": 9,
      "prompt": 10
    },
    "ts": "2023-11-14T22:13:22.000Z"
  },
  {
    "action_taken": null,
    "actual_charged": null,
    "category": "behavior",
    "dedup_key": "sess-loop|BHV-02|cycle|p2|08103efd",
    "delta": null,
    "event_id": "evt-19969b9bb9087c5e",
    "evidence": {
      "declared": {
        "args_hashes": [
          "f30c25e3d5edbae5ed190146f58ba54276145fbf79d6010fe714d60991ae84d2",
          "fde64ffe7a4a0bbd5d2fe2c294b795808c14bcb57a1d08f1c9dcd59871a020f4",
          "f30c25e3d5edbae5ed190146f58ba54276145fbf79d6010fe714d60991ae84d2",
          "fde64ffe7a4a0bbd5d2fe2c294b795808c14bcb57a1d08f1c9dcd59871a020f4"
        ],
        "pattern": [
          "search|f30c25e3d5edbae5ed190146f58ba54276145fbf79d6010fe714d60991ae84d2",
          "read|fde64ffe7a4a0bbd5d2fe2c294b795808c14bcb57a1d08f1c9dcd59871a020f4"
        ],
        "result_hashes": [
          "4062edaf750fb8074e7e83e0c9028c94e32468a8b6f1614774328ef045150f93",
          "4062edaf750fb8074e7e83e0c9028c94e32468a8b6f1614774328ef045150f93",
          "4062edaf750fb8074e7e83e0c9028c94e32468a8b6f1614774328ef045150f93",
          "4062edaf750fb8074e7e83e0c9028c94e32468a8b6f1614774328ef045150f93"
        ],
        "tools": [
          "search",
          "read",
          "search",
          "read"
        ]
      },
      "independent": {
        "cycles": 2,
        "period": 2,
        "state_key": "tool_args"
      },
      "related_rules": [
        "BHV-01"
      ]
    },
    "expected_cost": null,
    "human_review_required": false,
    "level": "HIGH",
    "related_rule_ids": [
      "BHV-01"
    ],
    "request_id": null,
    "requested_model": null,
    "root_cause_id": "rc-6d309f98c683",
    "rule_id": "BHV-02",
    "served_model": null,
    "session_id": "sess-loop",
    "suppression": [],
    "threshold_snapshot": {
      "max_period": 3,
      "min_cycles": 2,
      "p1_min_cycles": 3
    },
    "tokens": {
      "completion": null,
      "est_completion": null,
      "est_prompt": null,
      "prompt": null
    },
    "ts": "2023-11-14T22:13:23.000Z"
  }
]
--- 分级路由（WARN 日志 / HIGH 通知+限流 / CRITICAL 强通知+挂起） ---
{
  "dispatched": [
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-5bad1f2b00e2",
      "rule_id": "MDL-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-dup|QTA-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "event_id": "evt-1b269d7ea2c2e2b6",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-3d623bb12975",
      "rule_id": "QTA-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log",
        "notify",
        "pager"
      ],
      "dedup_key": "sess-dup|QTA-04|request_id|rid-dup",
      "event_id": "evt-8516df3f23a6050d",
      "human_review_required": true,
      "level": "CRITICAL",
      "rate_limited": false,
      "root_cause_id": "rc-2c1befad0310",
      "rule_id": "QTA-04",
      "suspend_session": "sess-dup"
    },
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-loop|BHV-01|prompt|0279b51f29eb57314bf581d2d15fc409c1c44aa2eddd8f55cd4736db34cbfa93|960e9886e1bff92dceaf7f3850d2fe2f81776879f9077ef7e59f0e0fa929f504",
      "event_id": "evt-5286078ba5797637",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-b4848c1b570d",
      "rule_id": "BHV-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-loop|BHV-02|cycle|p2|08103efd",
      "event_id": "evt-19969b9bb9087c5e",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-6d309f98c683",
      "rule_id": "BHV-02",
      "suspend_session": null
    }
  ],
  "suppressed": [],
  "suspend_sessions": [
    "sess-dup"
  ]
}
--- 处理决策（指令 §5 映射；enforce=false 只记录不执行） ---
{
  "action_taken": {
    "evt-19969b9bb9087c5e": "circuit_break+progress_checkpoint+limit_retry+cooldown",
    "evt-1b269d7ea2c2e2b6": "suspend_retry+reconcile_ticket+freeze_billing",
    "evt-5286078ba5797637": "circuit_break+progress_checkpoint+limit_retry+cooldown",
    "evt-8516df3f23a6050d": "suspend_retry+reconcile_ticket+freeze_billing+human_review",
    "evt-a06681a170f22f19": "block_route"
  },
  "decisions": [
    {
      "actions": [
        "block_route"
      ],
      "enforced": false,
      "event_id": "evt-a06681a170f22f19",
      "fail_mode": "closed",
      "level": "HIGH",
      "over_budget": false,
      "params": {
        "cooldown_ms": 60000,
        "max_retry_k": 5
      },
      "rule_id": "MDL-01",
      "session_id": "sess-model"
    },
    {
      "actions": [
        "suspend_retry",
        "reconcile_ticket",
        "freeze_billing"
      ],
      "enforced": false,
      "event_id": "evt-1b269d7ea2c2e2b6",
      "fail_mode": "closed",
      "level": "HIGH",
      "over_budget": false,
      "params": {
        "cooldown_ms": 60000,
        "max_retry_k": 5
      },
      "rule_id": "QTA-01",
      "session_id": "sess-dup"
    },
    {
      "actions": [
        "suspend_retry",
        "reconcile_ticket",
        "freeze_billing",
        "human_review"
      ],
      "enforced": false,
      "event_id": "evt-8516df3f23a6050d",
      "fail_mode": "closed",
      "level": "CRITICAL",
      "over_budget": false,
      "params": {
        "cooldown_ms": 60000,
        "max_retry_k": 5
      },
      "rule_id": "QTA-04",
      "session_id": "sess-dup"
    },
    {
      "actions": [
        "circuit_break",
        "progress_checkpoint",
        "limit_retry",
        "cooldown"
      ],
      "enforced": false,
      "event_id": "evt-5286078ba5797637",
      "fail_mode": "open",
      "level": "HIGH",
      "over_budget": false,
      "params": {
        "cooldown_ms": 60000,
        "max_retry_k": 5
      },
      "rule_id": "BHV-01",
      "session_id": "sess-loop"
    },
    {
      "actions": [
        "circuit_break",
        "progress_checkpoint",
        "limit_retry",
        "cooldown"
      ],
      "enforced": false,
      "event_id": "evt-19969b9bb9087c5e",
      "fail_mode": "open",
      "level": "HIGH",
      "over_budget": false,
      "params": {
        "cooldown_ms": 60000,
        "max_retry_k": 5
      },
      "rule_id": "BHV-02",
      "session_id": "sess-loop"
    }
  ]
}
--- 同源归并视图（按 (session, subject) 聚合，不抑制任何 event） ---
[
  {
    "event_ids": [
      "evt-8516df3f23a6050d"
    ],
    "human_review_required": true,
    "level": "CRITICAL",
    "root_cause_id": "rc-2c1befad0310",
    "rule_ids": [
      "QTA-04"
    ],
    "session_id": "sess-dup"
  },
  {
    "event_ids": [
      "evt-1b269d7ea2c2e2b6"
    ],
    "human_review_required": false,
    "level": "HIGH",
    "root_cause_id": "rc-3d623bb12975",
    "rule_ids": [
      "QTA-01"
    ],
    "session_id": "sess-dup"
  },
  {
    "event_ids": [
      "evt-a06681a170f22f19"
    ],
    "human_review_required": false,
    "level": "HIGH",
    "root_cause_id": "rc-5bad1f2b00e2",
    "rule_ids": [
      "MDL-01"
    ],
    "session_id": "sess-model"
  },
  {
    "event_ids": [
      "evt-19969b9bb9087c5e"
    ],
    "human_review_required": false,
    "level": "HIGH",
    "root_cause_id": "rc-6d309f98c683",
    "rule_ids": [
      "BHV-02"
    ],
    "session_id": "sess-loop"
  },
  {
    "event_ids": [
      "evt-5286078ba5797637"
    ],
    "human_review_required": false,
    "level": "HIGH",
    "root_cause_id": "rc-b4848c1b570d",
    "rule_ids": [
      "BHV-01"
    ],
    "session_id": "sess-loop"
  }
]
--- 场景四 限流（notify 通道被压，日志仍落，理由登记） ---
{
  "dispatched": [
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-5bad1f2b00e2",
      "rule_id": "MDL-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-5bad1f2b00e2",
      "rule_id": "MDL-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log",
        "notify"
      ],
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": false,
      "root_cause_id": "rc-5bad1f2b00e2",
      "rule_id": "MDL-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log"
      ],
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": true,
      "root_cause_id": "rc-5bad1f2b00e2",
      "rule_id": "MDL-01",
      "suspend_session": null
    },
    {
      "channels": [
        "log"
      ],
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "human_review_required": false,
      "level": "HIGH",
      "rate_limited": true,
      "root_cause_id": "rc-5bad1f2b00e2",
      "rule_id": "MDL-01",
      "suspend_session": null
    }
  ],
  "suppressed": [
    {
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "reason": "同 dedup_key 在 300000ms 内已通知 3 次，降为仅日志"
    },
    {
      "dedup_key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "event_id": "evt-a06681a170f22f19",
      "reason": "同 dedup_key 在 300000ms 内已通知 3 次，降为仅日志"
    }
  ]
}
--- 场景五 遥测瞬时故障（fail-open，不阻断业务） ---
{
  "fail_open": true,
  "kind": "telemetry_fault",
  "level": "WARN",
  "reason": "TimeoutError: upstream read timeout",
  "session_id": "sess-loop",
  "ts": "2026-01-01T00:00:00.000Z"
}
--- 场景六 enforce=true 缺 fail-closed 钩子 → 抛错（拒绝静默放行） ---
{
  "error": "ActionHookMissing: 动作 block_route 未注册钩子，fail-closed 拒绝静默放行",
  "raised": true
}
--- 降级 / 抑制 / 遥测登记（对齐 AWJ H13） ---
[
  {
    "key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
    "kind": "rate_limited",
    "level": "HIGH",
    "reason": "同 dedup_key 在 300000ms 内已通知 3 次，降为仅日志",
    "scope": "alert",
    "ts": "2026-01-01T00:03:00.000Z"
  },
  {
    "key": "sess-model|MDL-01|gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
    "kind": "rate_limited",
    "level": "HIGH",
    "reason": "同 dedup_key 在 300000ms 内已通知 3 次，降为仅日志",
    "scope": "alert",
    "ts": "2026-01-01T00:04:00.000Z"
  },
  {
    "key": "sess-loop",
    "kind": "telemetry_fault",
    "level": "WARN",
    "reason": "TimeoutError: upstream read timeout",
    "scope": "telemetry",
    "ts": "2026-01-01T00:00:00.000Z"
  }
]

exit=0
```

**证据 1014｜样例可复算：同输入两次逐键一致**

命令：

```
& "C:\python\python.exe" compare_runs.py 1012_sample_run1.txt 1013_sample_run2.txt
```

输出：

```
run1 行数=701  run2 行数=701
剔除临时目录随机名后逐行一致：True（差异行数 0）

exit=0
```

**证据 1015｜判定 / 路由 / 决策无副作用：两次落盘哈希一致、无 findings 文件**

命令：

```
Get-ChildItem <证据目录> -Recurse -File -Filter *.jsonl | ForEach-Object { Get-FileHash -Algorithm SHA256 }
```

输出：

```
834B641D984D7702A04DC3503244C62A0DE8B3793E5CB49685F1A0BF6870FFD4  sample_a\sess-dup\calls.jsonl
B6ABA67A4A0FAE10CC2000EDC36F7D9C23DD52DAF76DDA7F5994A5D9F6A284D3  sample_a\sess-loop\calls.jsonl
ADE33BCC4DC9E188EC956C4DB238019F165C784A41D325FE9069854654D75D78  sample_a\sess-loop\events.jsonl
A58A87710C1641DEC1FAB2EFC52E360727F310CA7A4FD2C8850D2307B83A7A79  sample_a\sess-model\calls.jsonl
834B641D984D7702A04DC3503244C62A0DE8B3793E5CB49685F1A0BF6870FFD4  sample_b\sess-dup\calls.jsonl
B6ABA67A4A0FAE10CC2000EDC36F7D9C23DD52DAF76DDA7F5994A5D9F6A284D3  sample_b\sess-loop\calls.jsonl
ADE33BCC4DC9E188EC956C4DB238019F165C784A41D325FE9069854654D75D78  sample_b\sess-loop\events.jsonl
A58A87710C1641DEC1FAB2EFC52E360727F310CA7A4FD2C8850D2307B83A7A79  sample_b\sess-model\calls.jsonl
落盘 jsonl 条数=8
样例目录内 findings 文件数=0
```

**证据 1016｜工作树状态（全部为未跟踪新文件）**

命令：

```
git -C "D:\ai agent work judge" status --porcelain --untracked-files=all
```

输出：

```
?? design/feedback-runtime-detect-W2.md
?? design/feedback-runtime-detect-W3.md
?? design/feedback-runtime-detect-W4.md
?? design/feedback-runtime-detect.md
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\226\271\346\241\210.md"
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W3\346\226\271\346\241\210.md"
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W4\346\226\271\346\241\210.md"
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213\345\256\236\346\226\275\346\214\207\344\273\244.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W1\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\226\271\346\241\210\346\240\270\345\207\206\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W3\346\226\271\346\241\210\346\240\270\345\207\206\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W3\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W4\346\226\271\346\241\210\346\240\270\345\207\206\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W4\346\240\270\351\252\214\345\215\225.md"
?? runtime-detect/README.md
?? runtime-detect/detect_config.yaml
?? runtime-detect/rtdetect/__init__.py
?? runtime-detect/rtdetect/actions.py
?? runtime-detect/rtdetect/agent.py
?? runtime-detect/rtdetect/canary.py
?? runtime-detect/rtdetect/config.py
?? runtime-detect/rtdetect/detectors/__init__.py
?? runtime-detect/rtdetect/detectors/behavior.py
?? runtime-detect/rtdetect/detectors/model.py
?? runtime-detect/rtdetect/detectors/quota.py
?? runtime-detect/rtdetect/events.py
?? runtime-detect/rtdetect/findings.py
?? runtime-detect/rtdetect/gen_rules_md.py
?? runtime-detect/rtdetect/hashing.py
?? runtime-detect/rtdetect/model_identity.py
?? runtime-detect/rtdetect/pricing.py
?? runtime-detect/rtdetect/proxy.py
?? runtime-detect/rtdetect/recorder.py
?? runtime-detect/rtdetect/records.py
?? runtime-detect/rtdetect/routing.py
?? runtime-detect/rtdetect/similarity.py
?? runtime-detect/rtdetect/store.py
?? runtime-detect/rtdetect/tokenizer.py
?? runtime-detect/rules-table.md
?? runtime-detect/tests/w1_selftest.py
?? runtime-detect/tests/w2_selftest.py
?? runtime-detect/tests/w3_selftest.py
?? runtime-detect/tests/w4_selftest.py
?? runtime-detect/tests/w5_selftest.py
```

**证据 1017｜已跟踪文件改动（应为空）+ HEAD**

命令：

```
git -C "D:\ai agent work judge" diff --stat ; git -C "D:\ai agent work judge" rev-parse HEAD
```

输出：

```

HEAD=f77726c57375ec6ca6583cd9608589f7b9da8097
```

**证据 1018｜独立复核（本文件证据 1001~1017 与采集文件逐字比对；本块为追加记录，不参与比对）**

命令：

```
C:\python\python.exe verify_rtdetect_w5_feedback.py "D:\ai agent work judge\design\feedback-runtime-detect-W5.md" %TEMP%\rtw5ev
```

输出：

```
反馈文件：D:\ai agent work judge\design\feedback-runtime-detect-W5.md
解析到证据块：15 个（编号 1001, 1002, 1003, 1005, 1006, 1007, 1008, 1009, 1010, 1011, 1012, 1014, 1015, 1016, 1017）
[PASS] 证据 1001 — 与 1001_env.txt 逐字一致（71 字符）
[PASS] 证据 1002 — 与 1002_files.txt 逐字一致（1696 字符）
[PASS] 证据 1003 — 与 1003_w5_run1.txt 逐字一致（3369 字符）
[PASS] 证据 1005 — 与 1005_compare.txt 逐字一致（58 字符）
[PASS] 证据 1006 — 与 1006_w1_regression.txt 逐字一致（2835 字符）
[PASS] 证据 1007 — 与 1007_w2_regression.txt 逐字一致（4868 字符）
[PASS] 证据 1008 — 与 1008_w3_regression.txt 逐字一致（6220 字符）
[PASS] 证据 1009 — 与 1009_w4_regression.txt 逐字一致（3783 字符）
[PASS] 证据 1010 — 与 1010_awj_runall.txt 逐字一致（1068 字符）
[PASS] 证据 1011 — 与 1011_rules_check.txt 逐字一致（73 字符）
[PASS] 证据 1012 — 与 1012_sample_run1.txt 逐字一致（18387 字符）
[PASS] 证据 1014 — 与 1014_sample_compare.txt 逐字一致（60 字符）
[PASS] 证据 1015 — 与 1015_side_effect.txt 逐字一致（812 字符）
[PASS] 证据 1016 — 与 1016_git_status.txt 逐字一致（2658 字符）
[PASS] 证据 1017 — 与 1017_git_diffstat.txt 逐字一致（46 字符）
复核结果：15 通过 / 0 失败
```

## 3 偏离与待裁决

### 3.1 需总工裁决（1 条）

1. **MDL-04 与 QTA-06 的处理策略归类**：指令 §5 的策略表只列了 MDL-01/03、QTA-01/04、QTA-02/03/05、BHV-01~05，
   未列 MDL-04（自报 usage 与独立估算偏差）与 QTA-06（消耗率超基线）。本实现把两者归入"记账不符"
   （`reconcile_register` + `human_review`）。若应归"模型不符"（`block_route`）或"超额扣费"（挂起 + 工单 + 冻结计费），
   改 `actions.POLICY` 一处即可，判定与路由不动。

### 3.2 偏离与报备

1. **event schema 在指令 §4 的 14 字段外追加 4 个治理字段**：`dedup_key`（指令 §4 明文要求的防刷屏键）、
   `root_cause_id`、`related_rule_ids`、`suppression`（归并与降级登记的承载）。键集合封闭且有自检（A1）。
2. **限流只压 `notify` 通道、不压日志**，被限流的通知仍落 `log` 并登记 `rate_limited` 理由；CRITICAL 默认不限流
   （`rate_limit.exempt_levels: [CRITICAL]`，强通知必须送达）。限流是纯函数，窗口计数来自调用方传入的 `history`。
3. **预算判定口径**：`budget_terminate` 依据 event 的 `tokens` 四项之和，与 evidence 中 `declared` / `independent`
   的 token 总量取较大者（会话级 Finding 没有 per-call token）；金额取 `actual_charged` / `expected_cost` 较大者。
4. **归并按 `(session_id, subject)`**，与 evidence 的 `related_rules` 互链并存；只呈现、不抑制，event 数恒等于 Finding 数。
5. **遥测瞬时故障不产规则 event**（避免自造 `rule_id` 破坏词表封闭），只产一条 WARN 记录（`kind=telemetry_fault`、
   `fail_open=true`）并登记；配置里 `alerts.telemetry.fail_open` 只能为 true，否则加载即报错。
6. **动作词表封闭**（13 个动作名），注册未知动作名即抛错；`POLICY` 覆盖全部 15 条规则，缺策略即抛错（D14、D16）。
7. **BHV-02 `p1_min_cycles` 落地使 W4 自检由 57 项增至 58 项**（D3 改判据 + 新增 D3b），判定逻辑按裁定改动、其余不变。

### 3.3 已知局限（已写入 README）

- 指令 §5 未列的规则归类见 §3.1。
- 动作钩子由调用方提供，本库不含任何真实阻断 / 熔断 / 退款实现。
- 告警通道只产出决策，不实际投递；跨会话归并未做（归并键含 `session_id`）。
