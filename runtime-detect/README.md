# runtime-detect — 运行时检测

对象：API 中转站（OpenAI 兼容代理）+ Agent 运行时。
依据：`design/运行时检测实施指令.md`。进度：**W1（拦截与留痕）、W2（模型一致性 MDL-01~04）、W3（额度计量 QTA-01~06）、W4（行为效率 BHV-01~05）、W5（告警与处理）、W6（一键测试 + CI + 文档收口）已完成**。

## 定位

- W1 只留痕、不判定；W2/W3/W4 只产 `Finding`；W5 把 `Finding` 转成 event 并做分级路由与处理决策
  （动作默认只记录、不强制执行）；W6 收口验证与回归。
- 证据口径与 AWJ 一致：哈希直接复用 `scripts/hashutil.py`（换行归一为 LF 后 sha256）。
- 判定输入全部来自落盘记录 + 当前配置，不依赖内存状态 → 同输入重放结论一致。

## 目录

```
runtime-detect/
├── detect_config.yaml     阈值、规则表、归一表、探针清单、费率表、基线（唯一真源）
├── rules-table.md         由 detect_config.yaml 生成，勿手改
├── rtdetect/
│   ├── config.py          读取并校验配置（词表封闭、rule_id 白名单、费率表结构）
│   ├── hashing.py         复用 AWJ hashutil 的哈希口径
│   ├── records.py         PerCallRecord / PerSessionRecord
│   ├── store.py           落盘（恒定 LF、路径白名单、快照分级）
│   ├── recorder.py        记录核心：调用生命周期 + 会话聚合 + est_* / canary / expected_cost 落盘
│   ├── proxy.py           代理层拦截点（instrument_call / ASGIDetectMiddleware）
│   ├── agent.py           Agent 运行时拦截点（AgentTracer）
│   ├── model_identity.py  三层归一：别名表 → 写法归一 → 族/版本切分
│   ├── tokenizer.py       独立 token 估算（tiktoken 可选 + 字符类别启发式）
│   ├── canary.py          能力 canary 探针（公开可观测信号 + 配额）
│   ├── pricing.py         费率引擎：两基数 × 一倍率 + 最具体匹配 + 复算
│   ├── similarity.py      输出相似度：归一化 + n-gram 指纹 + Jaccard（不落原文）
│   ├── findings.py        Finding / DetectionResult 与降级规则
│   ├── detectors/model.py MDL-01~04 判定器
│   ├── detectors/quota.py QTA-01~06 判定器
│   ├── detectors/behavior.py BHV-01~05 判定器
│   ├── events.py          Finding → event 映射、dedup_key、同源归并、降级/抑制登记
│   ├── routing.py         分级告警路由（WARN 日志 / HIGH 通知+限流 / CRITICAL 强通知+挂起）
│   ├── actions.py         处理决策引擎（指令 §5）+ 可插拔动作钩子 + fail-closed/open 边界
│   └── gen_rules_md.py    规则表 md 同源生成与 --check
└── tests/
    ├── w1_selftest.py     W1 自检（65 项）
    ├── w2_selftest.py     W2 自检（56 项）
    ├── w3_selftest.py     W3 自检（79 项）
    ├── w4_selftest.py     W4 自检（58 项）
    ├── w5_selftest.py     W5 自检（51 项）
    └── run_all.py         一键测试（串联 W1~W5 自检 + 端到端可复算 + 规则表同源 + 词表封闭 + 配置闸门）
```

## 用法

代理层（ASGI 中间件，拦截配置里的 POST 路径）：

```python
from rtdetect import Recorder, load_config, ASGIDetectMiddleware

recorder = Recorder(load_config())
app = ASGIDetectMiddleware(app, recorder)   # session/agent/request_id 取自
                                            # x-session-id / x-agent-id / x-request-id 头
```

框架无关包装（`call(body)` 必须返回信封 dict）：

```python
from rtdetect import instrument_call

instrument_call(
    recorder, call,
    body=request_body, session_id="sess-1", agent_id="agent-1",
    route="/v1/chat/completions", upstream_provider="up-1",
)
# 信封：{"status": 200, "body": {...}, "headers": {...}, "ttft_ms": 12,
#        "actual_charged": 0.02, "balance_before": 1.0, "balance_after": 0.98,
#        "canary": {...}?, "evidence_extra": {...}?}
```

Agent 运行时：

```python
from rtdetect import AgentTracer

tracer = AgentTracer(recorder, "sess-1", agent_id="agent-1")
tracer.llm_call(call, body=request_body)
tracer.tool_call("search", {"q": "x"}, result)
tracer.progress("step_done", {"step": 1})
session = tracer.snapshot()
```

模型一致性判定（W2）：

```python
from rtdetect import CanaryRunner, ModelConsistencyDetector, Tokenizer

tokenizer = Tokenizer(config)                       # tiktoken 缺失则该族 est_* 置 null
recorder = Recorder(config, store=store, tokenizer=tokenizer)
detector = ModelConsistencyDetector(config, store)
runner = CanaryRunner(config, recorder, call)       # canary 走同一上游调用口径

result = detector.evaluate_call(record, canary=runner)   # 逐次：MDL-01/02 + 按需 canary 复核
result = detector.evaluate_session("sess-1")            # 重放：MDL-01/02/03/04
# result.findings → 交 W5 转 event；result.markers → 不构成判定，仅供审计与补表
```

额度计量判定（W3）：

```python
from rtdetect import PricingEngine, QuotaDetector

detector = QuotaDetector(config, store)
result = detector.evaluate_call(record)      # 逐次：QTA-01/02/05
result = detector.evaluate_session("sess-1") # 重放：QTA-01~06（03/04/06 需窗口或去重上下文）
```

行为效率判定（W4，五条规则都需序列或会话上下文，故只有会话入口）：

```python
from rtdetect import BehaviorDetector

result = BehaviorDetector(config, store).evaluate_session("sess-1")   # 重放：BHV-01~05
```

告警与处理（W5）：

```python
from rtdetect import ActionEngine, AlertRouter, EventBuilder, SuppressionRegistry

registry = SuppressionRegistry()
events = EventBuilder(config, store, registry).build(findings)   # Finding → event（schema 见下）
routed = AlertRouter(config, registry).route(events)             # 分级路由 + 限流（纯函数）
decisions = ActionEngine(config, registry).decide(events)        # 处理决策（纯函数）
engine = ActionEngine(config, registry)
engine.register("block_route", lambda d: proxy.block(d["session_id"]))   # 可插拔动作钩子
engine.apply(decisions)                                          # enforce=false 时只记录、不执行
```

规则表同源：

```
python -m rtdetect.gen_rules_md            # 生成 rules-table.md
python -m rtdetect.gen_rules_md --check    # 同源校验，不一致 → exit 1
```

## 落盘布局

```
<record.root>/<session_id>/calls.jsonl          每调用一行（per-call 记录）
<record.root>/<session_id>/events.jsonl         Agent 事件（type=tool / progress）
<record.root>/<session_id>/session.json         per-session 聚合快照
<record.root>/<session_id>/snapshots/<rid>.json 原始请求/响应体（仅 snapshot=full）
<record.root>/__canary__/calls.jsonl            canary 探针记录（独立会话，不混入用户聚合）
```

## 口径约定

记录层（W1）：

- 未知值一律 `null`，不编造。`expected_cost`（per-call）、`consumption_rate`（session）自 W3 起填充，
  `output_similarity_max`（session，相邻输出相似度最大值）自 W4 起填充。
- `prompt_hash` = 请求体 messages/prompt/input 的确定性 JSON 哈希；`params_hash` = 参数子集哈希；
  `output_hash` = 助手文本哈希（SSE 按 delta 拼接）；`tool_args_hash` = 响应工具调用哈希。
- `tokens_spent` = 自报 usage 累加；自报 `total_tokens` 缺失时以 prompt+completion 之和计，
  缺失次数记入 `counters.usage_missing`。
- `repeat_ratio` = 相同 (prompt_hash+params_hash) 的重复调用数 / call_count；
  `tool_repeat_count` = 同 (tool+args_hash+result_hash) 的最长连续重复次数（3 连相同记 2）；
  `idle_elapsed_ms` = 距上次 progress 的时长，无进展时自会话起点起算。
- `session_id` / `request_id` 只允许 `A-Za-z0-9._-`，其余拒绝（路径安全，fail-closed）。
- 凭据类响应头按 `header_deny` 过滤，不落盘；拦截层只留痕，异常记录后照常抛出。
- 计费回调明细与实际扣费币种经信封 `evidence_extra` 落 `evidence.charge_events` /
  `evidence.charge_currency`（可选，仅加键）。

模型一致性（W2）：

- 三层归一：别名表 → 写法归一（去 provider 前缀、Anthropic 写法）→ 族/版本切分；
  变体后缀不合并（`gpt-4o` ≠ `gpt-4o-mini`）；`latest/preview/exp/dev` 视为不钉版本；
  只有 `known_families` 白名单内的族算 resolved，表外名只打标不判定。
- MDL-01（族异 HIGH）；MDL-02（请求钉版本、族同版本异 WARN；上游只报族名不判）；
  MDL-03（canary 通过率 < `canary_pass_rate_min` CRITICAL，强制 human_review）；
  MDL-04（自报 usage 与独立估算偏差 > `max_deviation` 且连续 ≥ `min_consecutive` HIGH，偏差取绝对值、方向记 evidence；
  每 (session, 族) 只报一条，evidence 记 `over_limit_total` 与最新偏差，不丢严重度）。
- 自证隔离：served 侧是自报；MDL-01/02 命中后强制触发 canary 复核；MDL-03/04 只用独立信号。
- 不可判定（表外名 / 上游只报族名 / 无法估算）→ 不产 Finding，只出 marker；
  可判定但证据不全（canary 未跑满）→ 降级 WARN + `downgraded_from` + `human_review_required`。
- canary：每 (session, subject) 至多一次，subject = (requested 族, route, upstream_provider, served_model)；
  独立会话 `__canary__`，**W3 对账须排除该会话**；探针显式 `status`
  （`enabled` / `disabled` 待校准 / `unimplemented`），通过率分母只算**启用且适用**的探针。
- tokenizer：OpenAI 族用 tiktoken（可选依赖，缺失则该族 `est_*` 置 null + 会话级降级 WARN）；
  非 OpenAI 族用字符类别启发式并标 `approximate=true`，默认**不参与** MDL-04 判定（`fallback.judge=false`），
  但估算值仍落盘留痕。
- 估算口径用 **requested 族**（声明侧），不受上游自报 `served_model` 影响；
  prompt 估算 = messages/tools 文本 + 每条消息固定开销（`message_overhead_tokens`）。

额度计量（W3）：

- 费率引擎「两基数 × 一倍率」：`mode: per_token`（input/output 分价，按 1M）、`mode: per_call`（按次），
  任一基数可乘 `multiplier`，`expected = max(base × multiplier, min_charge)`；
  匹配维度 `upstream_provider` / `family` / `version` 取**最具体命中**，同具体度多 plan → 歧义不判。
- 自证隔离：`expected_est` = 配置费率 × 独立估算 token（判定用）；`expected_reported` = 配置费率 × 自报 usage
  （仅入 evidence）。`actual_charged` / usage / 余额为自报。approximate 与 tokenizer 不可用一律不参与 QTA 判定；
  `per_call` 不依赖 token，估算不可用时仍可判。
- `basis` 默认 `requested`（声明侧，与估算口径一致）；显式 `served` 时 QTA-01/02 **降级 WARN + human_review**
  （自报参与复算，不得按 HIGH 定罪）。
- 币种：`pricing.currency` 仅文档化，不做换算；`evidence.charge_currency` 与之不一致 → marker `currency_mismatch` 不判。
- QTA-01/02（金额偏差超 `tol`，`expected=0` 时改用 `abs_tol`）；QTA-03（余额差 ≠ actual_charged，
  须余额窗口连续，窗口起点与断点不判）；QTA-04（同 request_id 扣费 ≥ `min_charges` CRITICAL，
  取记录条数与 `charge_events` 较大者，完全相同的落盘行去重）；QTA-05（有扣费无 usage，`per_call` 豁免）；
  QTA-06（消耗率 > 基线 × `baseline_k`，金额用 Σ `expected_est` 并要求覆盖率 ≥ `min_coverage`）。
- 不可判定（费率未命中/歧义/表外族/估算不可用/无扣费/余额缺失/窗口不连续/基线未配或歧义/窗口不足/
  覆盖率不足/币种不一致）→ 不产 Finding，只出 marker。
- canary 配额（`canary.quota`）：计数从 `__canary__` 落盘记录重放，只计已执行探针；
  超限 → 探针不执行（**不阻断用户流量**），仍落被拦记录 → 套件 incomplete → MDL-03 降级 WARN + human_review。
- 根因线索 `cost_decomposition.hint`：计费与「自报 usage × 配置费率」吻合 → `token_deviation`（关联 MDL-04）；
  连自报复算也不吻合 → `rate_or_arithmetic`；自报 usage 缺失 → `unknown`。

行为效率（W4）：

- 判定输入只有 `calls.jsonl` / `events.jsonl` + 当前配置；不读 `session.json`、不用当前时间、不用内存状态。
  窗口末端取**最后一条留痕的 ts**，整会话重放（本轮不按 `session.window_ms` 切窗）→ 同输入可复算。
- 相似度：归一化（NFC → 换行统一 → 空白折叠 → casefold）后文本哈希相等 → 1.0；
  否则字符 n-gram 指纹集合的 Jaccard。指纹 = n-gram 的 sha256 前 8 hex，去重升序，落
  `evidence.output_shingles`（**不含原文**）。超过 `max_shingles` 只保留前 N 个并标 `truncated`，
  **判定侧把 truncated 视为不可比**（截断集合可能高估，只保留哈希相等这条精确路径）→ 零误报优先。
- BHV-01（连续 ≥`min_repeat` 次相同 `(prompt_hash, params_hash)` 且游程内**严格相邻**输出相似度最小值
  ≥ `min_similarity`）；输出不可比（无文本 / 仅工具调用 / 截断）的调用不参与、也不打断游程。
- BHV-02（工具状态序列出现周期 ≤ `max_period` 的环 ≥ `min_cycles` 圈）；状态键默认 `tool|args_hash`
  （检测动作环，`result_hash` 仅入 evidence），可选 `tool_args_result`；同模式只报最小周期一条。
  **周期 1（同一 `(tool, args_hash)` 连续重复）单独用 `p1_min_cycles`（默认 3）**，降低正常重试 / 分页误报；
  周期 ≥ 2 仍用 `min_cycles`（默认 2）。
- BHV-03（`idle ≥ idle_ms` 且 `call_count ≥ min_calls` 且有效进展 = 0）；BHV-04（token ≥ `min_tokens`
  且有效进展 = 0，CRITICAL + human_review）。
- **有效进展**：`events.jsonl` 的 progress 事件，`behavior.progress.kinds` 白名单过滤（默认空 = 不限）+
  同 `(kind, detail_hash)` 连续重复只计 1 次。注意规则要求进展数**为 0**，任意一条有效进展即阻断判定，
  去重只保证计数口径不被重复打点抬高——**防刷点洗白的防线是 `kinds` 白名单**。
- **未埋点保护**：会话既无 tool 也无 progress 事件 → 视为未接 `AgentTracer`，BHV-03/04 不判
  （marker `progress_not_instrumented`）。
- BHV-04 的 token 默认用**独立估算累加**（自报虚低不漏检）；est 不可用（approximate / tokenizer 缺失）
  时改用自报累加并**降级 WARN + human_review**，不判 CRITICAL（与 W3 `basis=served` 一致）。
- BHV-05（同 `error_code` 连续游程 ≥ `min_repeat` 且无退避）；无退避 = `max(间隔)/min(间隔) < min_backoff_spread`，
  间隔不可算（同毫秒 / ts 不可解析）→ marker 不判。
- BHV 之间及与 MDL-04 / QTA-06 同源场景不做抑制，evidence 互链、W5 按 (session, subject) 归并。

告警与处理（W5）：

- event schema = 指令 §4 的 14 个字段（`event_id` / `ts` / `level` / `category` / `rule_id` /
  `session_id` / `request_id` / `requested_model` / `served_model` / `expected_cost` / `actual_charged` /
  `delta` / `tokens` / `evidence` / `threshold_snapshot` / `human_review_required` / `action_taken`）
  + 4 个治理字段：`dedup_key`（= `session_id|rule_id|subject`）、`root_cause_id`、`related_rule_ids`、`suppression`。
- **词表封闭**：`level` / `category` / `rule_id` 必须取自规则表，越界（含自造 rule_id、category 与规则表不符）
  直接抛错；`event_id` 由内容派生，不用当前时间、不用随机数 → 同输入可复算。
- **未知值一律 null**：没有 per-call 记录可补时，模型 / 金额 / token 留 null，不编造；
  `delta` 仅在 `expected_cost` 与 `actual_charged` 都在时计算。
- **同源归并只呈现、不抑制**：同 `(session_id, subject)` 视为同一根因（`root_cause_id` 相同、
  `related_rule_ids` 互链），`group_root_causes()` 供告警层按根因聚合；event 数量恒等于 Finding 数量。
- **分级路由**：WARN 仅日志；HIGH 即时通知 + 限流；CRITICAL 强通知 + 挂起会话 + `human_review_required=true`。
  限流是纯函数（依据调用方传入的 `history`），被限流的通知**仍落日志并显式登记** `rate_limited` 理由，不静默吞掉；
  CRITICAL 默认不限流（强通知必须送达）。配置校验不放宽闸门：WARN 加通道、HIGH 去掉 notify、CRITICAL 去掉 pager
  都会在加载配置时报错。
- **处理决策引擎**（指令 §5）：MDL-01/03 → `block_route`；QTA-01/04 → `suspend_retry` + `reconcile_ticket` +
  `freeze_billing`；QTA-02/03/05 与 MDL-04 → `reconcile_register` + `human_review`（记账不符，先对账再升级）；
  QTA-06 → `throttle` + `suspend_retry` + `human_review`（异常消耗止血，限流 + 挂起自动重试）；
  BHV-01~04 → `circuit_break` + `progress_checkpoint` + `limit_retry` + `cooldown`（超预算追加 `budget_terminate`）；
  BHV-05 → `force_backoff` + `terminate_after_k`；WARN 级（MDL-02）无动作，`action_taken="none"`。
- **动作执行边界**：`alerts.actions.enforce` 默认 `false` → 只记录决策、不执行；置 `true` 后逐个调用已注册钩子，
  **缺 fail-closed 钩子（`block_route` / `suspend_retry` / `freeze_billing` / `throttle`）立即抛 `ActionHookMissing`**，
  不允许静默不执行；非 fail-closed 动作缺钩子则跳过并登记 `action_skipped`。
- **fail-open 边界**：遥测瞬时故障走 `ActionEngine.telemetry_fault()` → WARN + `fail_open=true` + 显式登记，
  不产规则 event、不阻断业务；canary 配额超限同样 fail-open（W3 已实现）。配置里 `telemetry.fail_open` 只能为 true。
- **降级 / 抑制登记**（对齐 AWJ H13）：Finding 降级、CRITICAL 强制 human_review、限流、动作跳过、遥测故障
  全部写入 `SuppressionRegistry`，并挂到对应 event 的 `suppression` 字段。

## 配置说明

`detect_config.yaml` 是唯一真源：阈值集中在 `rules` 节，判定逻辑只读不改；`rules-table.md` 由它生成，勿手改。

| 配置节 | 作用 | 未配置 / 缺省时 |
|---|---|---|
| `record` / `session` | 落盘根、快照分级、头白名单、拦截路径、会话窗口 | 必填 |
| `model_normalization` / `canary` / `tokenizer` | 归一表、能力探针、token 估算 | 表外族只打标不产 Finding；tiktoken 缺失 → 该族 `est_*` 置 null |
| `pricing.plans` | 费率表（两基数 × 一倍率，最具体匹配） | **QTA-01/02/05/06 全域不判**（`pricing_unresolved` / `cost_unestimable`）；QTA-03/04 不依赖费率仍判 |
| `quota.baselines` | QTA-06 消耗率基线（`cost_per_hour`） | **QTA-06 不判**（`baseline_missing`） |
| `behavior` | 相似度 / 环 / 进展口径 | 缺省用内置默认（`shingle_size=3`、`max_shingles=1024`、`state_key=tool_args`、`kinds` 白名单空）；BHV 的判定输入来自 AgentTracer 写入的 tool / progress 事件，未埋点会话不判 |
| `alerts` | 路由 / 限流 / 动作 / 遥测 | 缺省即当前默认；配置校验不放宽闸门 |

要点：

- 费率与基线须按实际部署口径填写，**填错比不填更危险**；配置 `pricing.plans` / `quota.baselines` 后才启用相应规则。
- `behavior.progress.kinds` 为空 = 任意 progress 都算有效进展；防刷点洗白靠白名单收紧。
- `behavior.cycle.state_key=tool_args_result` 更严格（把 result 纳入状态键）。
- `behavior.similarity.max_shingles` 偏小会让长输出大量落入"不可比"，BHV-01 退化为漏检（零误报优先）。

## 动作钩子接入与 enforce 开关

- 动作名封闭在 `ACTION_NAMES`（14 个），规则 → 动作映射在 `actions.POLICY`（15 条规则）。
- `alerts.actions.enforce` 默认 `false`：`decide()` 只产决策记录，`apply()` 不执行任何钩子。
- 置 `true` 后逐个调用已注册钩子；钩子签名 `hook(decision: dict) -> None`。
- **fail-closed 动作**（`block_route` / `suspend_retry` / `freeze_billing` / `throttle`）缺钩子 → 立即抛 `ActionHookMissing`，
  拒绝静默放行；非 fail-closed 动作缺钩子 → 跳过并登记 `action_skipped`。
- 本库不含任何真实阻断 / 熔断 / 退款 / 限流实现，钩子由调用方提供。

```python
from rtdetect import ActionEngine, SuppressionRegistry

registry = SuppressionRegistry()
engine = ActionEngine(config, registry)          # enforce 取自 alerts.actions.enforce
engine.register("block_route", lambda d: proxy.block(d["session_id"]))
engine.register("throttle", lambda d: limiter.throttle(d["session_id"], d["params"]))
engine.register("suspend_retry", lambda d: scheduler.suspend(d["session_id"]))
results = engine.apply(engine.decide(events))    # 缺 fail-closed 钩子即抛 ActionHookMissing
```

遥测瞬时故障走 `engine.telemetry_fault(error, session_id=...)` → WARN + `fail_open=true` + 显式登记，
不产规则 event、不阻断业务；配置里 `alerts.telemetry.fail_open` 只能为 `true`。

## 已知局限

- 非 OpenAI 族暂无 MDL-04 与 QTA-01/02 覆盖（approximate 估算不参与判定），日后可补族专属 tokenizer。
- **待校准项**：canary 探针 P3（token 数指纹）`status: disabled`——基准值须用真实流量校准后才可启用，
  否则无法保证零误报；P6（上下文上限）`status: unimplemented`，仅保留声明。两者都不计入通过率分母。
- 未配置费率（`pricing.plans` 为空）时 QTA-01/02/05/06 全域不判（QTA-03/04 不依赖费率，仍判）；
  费率表须按实际中转站计费口径填写，填错比不填更危险。**配置 `pricing.plans` / `quota.baselines`
  后才启用相应规则**。
- 跨会话并发无法从单会话余额链检出，QTA-03 的窗口连续性只能排除同会话内的并发与快照丢失。
- 独立估算与自报 usage 存在 chat template 口径差异，这是 MDL-04 要求"连续 ≥ 3 次"的根因。
- **progress 埋点必须覆盖真实进展事件**：BHV-03/04 只看"有效进展数是否为 0"，
  若 Agent **只打 tool 不打 progress**（有调用、无进展点），未埋点保护不会触发，可能误报空转 / 无进展；
  反之只打 progress 不打 tool 时进展数 ≥ 1，不会命中。刷点式重复 progress 会被去重成 1 条但仍能阻断判定，
  需用 `behavior.progress.kinds` 白名单收紧。
- 相似度对模板化输出可能偏高；BHV-01 要求 prompt 键相同才触发，误报受控。
  超长输出（distinct n-gram > `max_shingles`）落入"不可比"，BHV-01 退化为漏检。
- 环检测只覆盖周期 ≤ `max_period` 的环；跨会话自循环 / 空转不检出（本轮单会话重放）。
- 仅工具调用、无文本输出的响应在 BHV-01 侧不可比（由 BHV-02 环检测覆盖）。
- 指令 §5 的处理策略表未列 MDL-04 与 QTA-06，本实现按裁定分别归类：MDL-04 归"记账不符"
  （`reconcile_register` + `human_review`，usage 偏差先对账核实再升级）；QTA-06 归"异常消耗止血"
  （`throttle` + `suspend_retry` + `human_review`，消耗率超基线时额度正在被浪费，须限流 + 挂起自动重试）。
  判定与路由不受影响，调整归类只需改 `actions.POLICY` 一处。
- 限流只压 `notify` 通道、不压日志；同根因的多个 event 各自计数，聚合呈现靠 `group_root_causes()`。
- 动作钩子由调用方提供，本库不含任何真实阻断 / 熔断 / 退款实现；`enforce=false` 时系统只产出决策记录。

## 自检

```
C:\python\python.exe runtime-detect\tests\w1_selftest.py
C:\python\python.exe runtime-detect\tests\w2_selftest.py
C:\python\python.exe runtime-detect\tests\w3_selftest.py
C:\python\python.exe runtime-detect\tests\w4_selftest.py
C:\python\python.exe runtime-detect\tests\w5_selftest.py
```

写临时目录、不触碰仓库归档；任一 FAIL → exit 1。

一键测试（串联 W1~W5 自检 + 端到端可复算 + 规则表同源 + 词表封闭 + 配置闸门 + LF/CRLF 双检出）：

```
C:\python\python.exe runtime-detect\tests\run_all.py
```

任一子项失败 → 打印 PASS/FAIL 汇总表并 exit 1。CI 在 ubuntu/windows × Python 3.11/3.13 上跑同一入口。
依赖：PyYAML（必需，缺失即报错）；tiktoken 可选，缺失时 W2 的真实 tiktoken 用例 `[SKIP]`（缺失路径由 B1 覆盖）。

