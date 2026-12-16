# 运行时检测 — W3 停线反馈

- 对象：《运行时检测实施指令》§7 W3（额度计量 QTA-01~06）；《运行时检测 - W3 方案核准单》
- 状态：**W3 已完成，停线待核实；未提交、未推送**
- 基线：远程 main = `f77726c`（v1.1 已终验签核）；W1、W2 已核验通过
- 解释器：`C:\python\python.exe`（Python 3.11.9 + PyYAML 6.0.3；本机 tiktoken 可用）

## 1 完成清单

### 1.1 按方案 §7 模块划分实现

| 文件 | 职责 |
| --- | --- |
| `rtdetect/pricing.py`（新） | 费率引擎：`CostEstimate` / `PricingEngine`；两基数 × 一倍率、最具体匹配、歧义与未命中、复算 |
| `rtdetect/detectors/quota.py`（新） | `QuotaDetector`：`evaluate_call`（QTA-01/02/05）与 `evaluate_session`（QTA-01~06） |
| `rtdetect/config.py` | `PRICING_MODES` / `PRICING_BASES`、`pricing` / `quota` 访问器、`_validate_pricing()`（配置错误即刻抛错） |
| `rtdetect/recorder.py` | `pricing` 构造参数、`expected_cost` + `evidence.pricing`、`cost_est_spent` / `est_calls`、`consumption_rate`、`record_canary_block()` |
| `rtdetect/canary.py` | `probe_status()`、`quota_limits` / `quota_state` / `quota_exceeded`、`run_suite` 闸门与 `_blocked_suite()` |
| `rtdetect/detectors/model.py` | MDL-04 evidence 补 `over_limit_total` / `latest_abs_deviation` / `latest_direction` |
| `rtdetect/__init__.py`、`detectors/__init__.py` | 导出 `QuotaDetector` / `PricingEngine` / `CostEstimate` / `probe_status` |
| `detect_config.yaml` | `canary.quota`、探针显式 `status`、`pricing`、`quota.baselines`、QTA 阈值增量 |
| `rules-table.md` | 由 `detect_config.yaml` 重新生成（勿手改） |
| `README.md` | 补 W3 用法与口径；已知局限标注 P3 待校准 / P6 未实现 / 费率未配时不判 |
| `tests/w3_selftest.py`（新） | W3 自检 79 项 |

记录层只加键、字段集合未变，W1 自检 65 项仍全绿（证据 805）。

### 1.2 核准单 12 条裁定 + 2 条安全约束的落地

1. **basis 默认 requested（声明侧）**，估算口径与声明侧一致（A9、C11）。
2. **QTA-02 不排除 served≠requested**：换便宜模型且按实计费是真实记账口径不一致；evidence 标 `served_differs_from_requested`、互链 MDL-01，W5 归并（C10）。
3. **QTA 与 MDL-04 根因重叠不做同源抑制**：`related_rules` 互链，W5 按 (session, subject) 归并（C8）。
4. **QTA-03 容差 `abs_tol=1e-6`、`rel_tol=0`**（指令 §3 已同步修订；D4 零误报、I4 可配）。
5. **QTA-03 窗口连续性**：仅当 `balance_before[i] == balance_after[i-1]` 时判，断点与起点不判（D2、D5）。
6. **QTA-04 取记录条数与 `charge_events` 较大者**，完全相同的落盘行去重（E2、E4）。
7. **QTA-05 per_call 豁免**（F2）。
8. **QTA-06 配置基线 + Σ `expected_est` + 覆盖率门槛**（G1、G2、G5、G6）。
9. `min_window_ms=300000`、`min_coverage=0.8`（G5、G6、I7、I8）。
10. **canary 配额 50 次 / 0.5 成本 / 200 次每小时、`on_exceed=skip`**：超限探针不执行、不阻断用户流量（J3~J6）。
11. **币种不换算**，`currency` 仅文档化；`charge_currency` 不一致 → marker `currency_mismatch` 不判（C12）。
12. **expected 不舍入**，舍入差由 `abs_tol` 吸收（A1~A5、D4）。
13. **安全约束一**：显式 `basis=served` 时 QTA-01/02 降级 WARN + `human_review_required` + `downgraded_from=HIGH`，evidence 标 `basis_self_reported=true`，不得按 HIGH 定罪（C11、证据 809 场景四）。
14. **安全约束二**：actual 与 expected 币种不一致只标 marker、不判（C12）。

### 1.3 W2 三约束随 W3 落地（未改已签核的 W2 代码口径）

| 约束 | 落地 | 自检 |
| --- | --- | --- |
| MDL-04 evidence 记持续超标累计与最新偏差 | `over_limit_total` / `latest_abs_deviation` / `latest_direction`，仍每 (session, 族) 一条 | K4、K5 |
| canary 探针显式 status | P1/P2/P4/P5 `enabled`、P3 `disabled`（待校准）、P6 `unimplemented`；README 已知局限已标注 | K1、K2 |
| pass_rate 分母只算"启用且适用"探针 | 断言锁定 0.75 = 3/4 | K3 |

### 1.4 验收对照（核准单 §四）

| 验收项 | 自检项 / 证据 |
| --- | --- |
| ① 六规则各 ≥1 正例命中正确 rule_id + level，三种计费口径各正负例 | C1/C2/C4/C5（per_token、倍率、per_call）、D1、D7、E1、E4、F1、G1；负例 C3/C6、D4、E3/E5、F3、G3 |
| ② 全部不可判场景不产 Finding | H1~H6（费率未命中 / 表外族 / 歧义 / approximate / tokenizer 不可用 / 无扣费）、D2/D5/D6、F2/G4/G5/G6/G7、C12 |
| ③ `cost_decomposition.hint` 能区分 token 偏差与费率/算术偏差；basis=served 降级生效 | C7、C9、C11；证据 809 场景四 |
| ④ canary 排除生效；配额超限 → 探针不执行、MDL-03 降级 WARN + human_review、不出现 CRITICAL | J1~J6；证据 809 场景六 |
| ⑤ 同 calls.jsonl 重放两次逐键一致、判定无副作用、阈值可配逻辑零改动 | I1、I2、I3~I8 |
| ⑥ 回归 W1/W2 自检、AWJ `run_all`、规则表 `--check` 全绿，W2 三约束落地 | 证据 805、806、807、808；K1~K5 |

### 1.5 本轮未做

- 未提交、未推送（按停线纪律）。
- 未实现 W4（行为效率）、W5（event / 告警 / 动作）、W6（验证与回归）。
- QTA-06 历史基线未实现（仅配置基线）。

## 2 核实证据

**证据 801｜文件清单（W3 后 runtime-detect/ 全量）**

命令：

```
Get-ChildItem -LiteralPath "D:\ai agent work judge\runtime-detect" -Recurse -File | Select-Object @{n='path';e={$_.FullName.Substring($repo.Length+1)}}, Length | Format-Table -AutoSize | Out-String -Width 200
```

输出：

```

path                                          Length
----                                          ------
runtime-detect\detect_config.yaml               9609
runtime-detect\README.md                       11711
runtime-detect\rules-table.md                   1991
runtime-detect\rtdetect\__init__.py             1908
runtime-detect\rtdetect\agent.py                1645
runtime-detect\rtdetect\canary.py              15692
runtime-detect\rtdetect\config.py               7831
runtime-detect\rtdetect\findings.py             2992
runtime-detect\rtdetect\gen_rules_md.py         2622
runtime-detect\rtdetect\hashing.py              1966
runtime-detect\rtdetect\model_identity.py       4201
runtime-detect\rtdetect\pricing.py              8495
runtime-detect\rtdetect\proxy.py                9755
runtime-detect\rtdetect\recorder.py            20328
runtime-detect\rtdetect\records.py              2639
runtime-detect\rtdetect\store.py                4594
runtime-detect\rtdetect\tokenizer.py            5331
runtime-detect\rtdetect\detectors\__init__.py    287
runtime-detect\rtdetect\detectors\model.py     17044
runtime-detect\rtdetect\detectors\quota.py     26737
runtime-detect\tests\w1_selftest.py            20915
runtime-detect\tests\w2_selftest.py            25972
runtime-detect\tests\w3_selftest.py            48278
```

**证据 802｜W3 自检（第一次运行，79 项）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w3_selftest.py"　（末行 exit= 为退出码）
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
[PASS] I2 判定无副作用（不写记录） — 3631 字节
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
[PASS] L3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w3-pdr0y4ba\rules-table-tampered.md

合计 79 项：79 PASS / 0 FAIL

exit=0
```

**证据 803｜W3 自检（第二次运行）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w3_selftest.py"　（末行 exit= 为退出码）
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
[PASS] I2 判定无副作用（不写记录） — 3631 字节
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
[PASS] L3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w3-jtgewy9_\rules-table-tampered.md

合计 79 项：79 PASS / 0 FAIL

exit=0
```

**证据 804｜两次自检输出的一致性比较**

命令：

```
C:\python\python.exe compare_runs.py %TEMP%\rtw3ev\802_w3_run1.txt %TEMP%\rtw3ev\803_w3_run2.txt
```

输出：

```
run1 行数=107  run2 行数=107
剔除临时目录随机名后逐行一致：True（差异行数 0）

exit=0
```

**证据 805｜W1 自检回归（记录层扩展后仍全绿）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w1_selftest.py"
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
[PASS] C14 落盘恒定 LF — 1606 字节
[PASS] C15 full 模式落原始请求/响应 — C:\Users\Lucas\AppData\Local\Temp\rtdetect-w1-n0oawlhj\c-full\sess-f\snapshots\rid-f1.json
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
[PASS] E8 W3/W4 字段不编造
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

**证据 806｜W2 自检回归（含 W2 三约束落地后）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w2_selftest.py"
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
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w2-tc5tc1yg\rules-table-tampered.md

合计 56 项：56 PASS / 0 FAIL

exit=0
```

**证据 807｜AWJ 一键测试回归（证明未影响既有产物与冻结 case）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\tests\run_all.py"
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

**证据 808｜规则表 md 同源校验**

命令：

```
C:\python\python.exe -m rtdetect.gen_rules_md --check
```

输出：

```
[PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md

exit=0
```

**证据 809｜判定样例（真实运行产出的 QTA-01~06 Finding / 降级 / 不可判 marker / canary 排除）**

命令：

```
C:\python\python.exe demo_detect_w3.py %TEMP%\rtw3ev\sample
```

输出：

```
--- 演示费率与基线（内存注入，仓库配置为空） ---
{
  "expected_cost（本机 tiktoken 独立复算）": 3.2500000000000004e-05,
  "pricing": {
    "basis": "requested",
    "currency": "USD",
    "default": null,
    "plans": [
      {
        "id": "up1-gpt-4o",
        "match": {
          "family": "gpt-4o",
          "upstream_provider": "up-1"
        },
        "mode": "per_token",
        "rate_in_per_1m": 2.5,
        "rate_out_per_1m": 10.0
      },
      {
        "id": "up1-deepseek",
        "match": {
          "family": "deepseek-chat"
        },
        "mode": "per_call",
        "per_call": 0.002
      }
    ]
  },
  "quota.baselines": [
    {
      "cost_per_hour": 1e-06,
      "id": "up1",
      "match": {
        "upstream_provider": "up-1"
      }
    }
  ]
}
--- 场景一 金额偏差（QTA-01 超额 / QTA-02 少收 / 容差内零误报） ---
{
  "findings": [
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "cost_decomposition": {
          "actual": 4.8750000000000006e-05,
          "delta_vs_est": 1.6250000000000002e-05,
          "delta_vs_reported": -2.625e-05,
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": 7.500000000000001e-05,
          "hint": "rate_or_arithmetic",
          "token_deviation": 0.5
        },
        "declared": {
          "actual_charged": 4.8750000000000006e-05,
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
            "completion": 1,
            "prompt": 9
          },
          "expected_est": 3.2500000000000004e-05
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
          "expected_est": 3.2500000000000004e-05,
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
      "finding_id": "2cbd7aa8a1b6aaeb",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-over",
      "rule_id": "QTA-01",
      "searched_scope": {
        "request_id": "rid-over",
        "scope": "call",
        "session_id": "sess-cost"
      },
      "session_id": "sess-cost",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "tol": 0.05
      },
      "ts": "2023-11-14T22:13:20.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "cost_decomposition": {
          "actual": 1.6250000000000002e-05,
          "delta_vs_est": -1.6250000000000002e-05,
          "delta_vs_reported": -5.8750000000000005e-05,
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": 7.500000000000001e-05,
          "hint": "rate_or_arithmetic",
          "token_deviation": 0.5
        },
        "declared": {
          "actual_charged": 1.6250000000000002e-05,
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
            "completion": 1,
            "prompt": 9
          },
          "expected_est": 3.2500000000000004e-05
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
          "expected_est": 3.2500000000000004e-05,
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
      "finding_id": "e98568463895f2a4",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-under",
      "rule_id": "QTA-02",
      "searched_scope": {
        "request_id": "rid-under",
        "scope": "call",
        "session_id": "sess-cost"
      },
      "session_id": "sess-cost",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "tol": 0.05
      },
      "ts": "2023-11-14T22:13:20.000Z"
    }
  ],
  "markers": [
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-over",
      "session_id": "sess-cost"
    },
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-under",
      "session_id": "sess-cost"
    },
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-ok",
      "session_id": "sess-cost"
    },
    {
      "detail": {
        "elapsed_ms": 0.0,
        "min_window_ms": 300000.0
      },
      "marker": "window_too_short",
      "session_id": "sess-cost"
    }
  ]
}
--- 场景二 对账（QTA-03 / QTA-04 / QTA-05） ---
{
  "findings": [
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "cost_decomposition": {
          "actual": 0.01,
          "delta_vs_est": 0.0099675,
          "delta_vs_reported": 0.009925,
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": 7.500000000000001e-05,
          "hint": "rate_or_arithmetic",
          "token_deviation": 0.5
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
            "completion": 1,
            "prompt": 9
          },
          "expected_est": 3.2500000000000004e-05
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
          "expected_est": 3.2500000000000004e-05,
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
      "finding_id": "a53b5ca7d284f24a",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-b1",
      "rule_id": "QTA-01",
      "searched_scope": {
        "request_id": "rid-b1",
        "scope": "call",
        "session_id": "sess-recon"
      },
      "session_id": "sess-recon",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "tol": 0.05
      },
      "ts": "2023-11-14T22:13:20.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "cost_decomposition": {
          "actual": 0.02,
          "delta_vs_est": 0.0199675,
          "delta_vs_reported": 0.019925000000000002,
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": 7.500000000000001e-05,
          "hint": "rate_or_arithmetic",
          "token_deviation": 0.5
        },
        "declared": {
          "actual_charged": 0.02,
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
            "completion": 1,
            "prompt": 9
          },
          "expected_est": 3.2500000000000004e-05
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
          "expected_est": 3.2500000000000004e-05,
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
      "finding_id": "a523cdaae9119c50",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-b2",
      "rule_id": "QTA-01",
      "searched_scope": {
        "request_id": "rid-b2",
        "scope": "call",
        "session_id": "sess-recon"
      },
      "session_id": "sess-recon",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "tol": 0.05
      },
      "ts": "2023-11-14T22:13:21.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "cost_decomposition": {
          "actual": 0.01,
          "delta_vs_est": 0.0099675,
          "delta_vs_reported": 0.009925,
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": 7.500000000000001e-05,
          "hint": "rate_or_arithmetic",
          "token_deviation": 0.5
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
            "completion": 1,
            "prompt": 9
          },
          "expected_est": 3.2500000000000004e-05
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
          "expected_est": 3.2500000000000004e-05,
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
      "finding_id": "e0bf92f48a61410d",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-dup",
      "rule_id": "QTA-01",
      "searched_scope": {
        "request_id": "rid-dup",
        "scope": "call",
        "session_id": "sess-recon"
      },
      "session_id": "sess-recon",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "tol": 0.05
      },
      "ts": "2023-11-14T22:13:22.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "declared": {
          "actual_charged": 0.01,
          "usage": {
            "completion": null,
            "prompt": null,
            "total": null
          }
        },
        "independent": {
          "mode": "per_token",
          "plan_id": "up1-gpt-4o"
        },
        "note": "有扣费但自报 usage 三项全缺，无法计量"
      },
      "finding_id": "c05cdaafc143a0b2",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-nousage",
      "rule_id": "QTA-05",
      "searched_scope": {
        "request_id": "rid-nousage",
        "scope": "call",
        "session_id": "sess-recon"
      },
      "session_id": "sess-recon",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "exempt_modes": [
          "per_call"
        ],
        "require_usage": true
      },
      "ts": "2023-11-14T22:13:23.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "cost_decomposition": {
          "actual": 0.01,
          "delta_vs_est": 0.0099675,
          "delta_vs_reported": null,
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": null,
          "hint": "unknown",
          "token_deviation": null
        },
        "declared": {
          "actual_charged": 0.01,
          "charge_currency": null,
          "reported_usage": {
            "completion": null,
            "prompt": null,
            "total": null
          }
        },
        "independent": {
          "approximate": false,
          "est_tokens": {
            "completion": 1,
            "prompt": 9
          },
          "expected_est": 3.2500000000000004e-05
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
          "expected_est": 3.2500000000000004e-05,
          "expected_reported": null,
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
          "expected_reported": null
        },
        "served_differs_from_requested": false
      },
      "finding_id": "fcfff92df73c8588",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-nousage",
      "rule_id": "QTA-01",
      "searched_scope": {
        "request_id": "rid-nousage",
        "scope": "call",
        "session_id": "sess-recon"
      },
      "session_id": "sess-recon",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-2024-08-06",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "tol": 0.05
      },
      "ts": "2023-11-14T22:13:23.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "declared": {
          "actual_charged": 0.02,
          "balance_after": 0.98,
          "balance_before": 0.99
        },
        "derived": {
          "balance_delta": 0.010000000000000009,
          "diff": -0.009999999999999992,
          "direction": "under"
        },
        "tolerance": {
          "abs_tol": 1e-06,
          "effective": 1e-06,
          "rel_tol": 0.0
        }
      },
      "finding_id": "03f395c29c6b3113",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-b2",
      "rule_id": "QTA-03",
      "searched_scope": {
        "request_id": "rid-b2",
        "scope": "balance_window",
        "session_id": "sess-recon",
        "upstream_provider": "up-1"
      },
      "session_id": "sess-recon",
      "subject": "balance|up-1",
      "threshold_snapshot": {
        "abs_tol": 1e-06,
        "mode": "exact",
        "rel_tol": 0.0
      },
      "ts": "2023-11-14T22:13:21.000Z"
    },
    {
      "category": "quota",
      "downgraded_from": null,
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
              "ts": "2023-11-14T22:13:22.000Z"
            }
          ]
        },
        "note": "同 request_id 出现多次扣费"
      },
      "finding_id": "95d9daaf38e7fefb",
      "human_review_required": true,
      "level": "CRITICAL",
      "request_id": "rid-dup",
      "rule_id": "QTA-04",
      "searched_scope": {
        "request_id": "rid-dup",
        "rows": 1,
        "scope": "request_id_group",
        "session_id": "sess-recon"
      },
      "session_id": "sess-recon",
      "subject": "request_id|rid-dup",
      "threshold_snapshot": {
        "min_charges": 2
      },
      "ts": "2023-11-14T22:13:22.000Z"
    }
  ],
  "markers": [
    {
      "detail": "窗口起点无前序快照可核对连续性，不判 QTA-03",
      "marker": "balance_window_start",
      "request_id": "rid-b1",
      "session_id": "sess-recon"
    },
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-dup",
      "session_id": "sess-recon"
    },
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-nousage",
      "session_id": "sess-recon"
    },
    {
      "detail": {
        "elapsed_ms": 3000.0,
        "min_window_ms": 300000.0
      },
      "marker": "window_too_short",
      "session_id": "sess-recon"
    }
  ]
}
--- 场景三 消耗率（QTA-06） ---
{
  "findings": [
    {
      "category": "quota",
      "downgraded_from": null,
      "evidence": {
        "baseline": {
          "cost_per_hour": 1e-06,
          "match": {
            "agent_id": "agent-demo",
            "family": "gpt-4o",
            "upstream_provider": "up-1"
          },
          "plan_id": "up1"
        },
        "declared": {
          "charged_calls": 3,
          "cost_spent_reported": 9.750000000000001e-05
        },
        "independent": {
          "cost_spent_est": 9.750000000000001e-05,
          "coverage": 1.0,
          "estimable_calls": 3
        },
        "window": {
          "consumption_rate": 0.00029250000000000006,
          "elapsed_ms": 1200000.0
        }
      },
      "finding_id": "0c37347d723aea5f",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": null,
      "rule_id": "QTA-06",
      "searched_scope": {
        "call_count": 3,
        "charged_calls": 3,
        "elapsed_ms": 1200000.0,
        "scope": "session_window",
        "session_id": "sess-rate"
      },
      "session_id": "sess-rate",
      "subject": "session|sess-rate",
      "threshold_snapshot": {
        "baseline_cost_per_hour": 1e-06,
        "baseline_k": 3.0,
        "baseline_plan_id": "up1",
        "min_coverage": 0.8,
        "min_window_ms": 300000.0
      },
      "ts": "2023-11-14T22:33:23.000Z"
    }
  ],
  "markers": [
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-rate-0",
      "session_id": "sess-rate"
    },
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-rate-1",
      "session_id": "sess-rate"
    },
    {
      "detail": "余额或扣费字段缺失，不判 QTA-03",
      "marker": "balance_missing",
      "request_id": "rid-rate-2",
      "session_id": "sess-rate"
    }
  ]
}
--- 场景四 basis=served 降级（不得按 HIGH 定罪） ---
[
  {
    "basis_self_reported": true,
    "downgraded_from": "HIGH",
    "human_review_required": true,
    "level": "WARN",
    "rule_id": "QTA-01"
  }
]
--- 场景五 不可判（费率未命中 → 只出 marker） ---
{
  "findings": [],
  "markers": [
    "pricing_unresolved",
    "balance_missing",
    "window_too_short"
  ]
}
--- 场景六 canary 会话对账排除 ---
{
  "canary 记录条数": 4,
  "findings": [],
  "markers": [
    "canary_session_excluded"
  ],
  "quota_state": {
    "calls": 4,
    "calls_last_hour": 4,
    "cost": 0.000355
  }
}
--- per-call 记录样例（expected_cost / evidence.pricing） ---
{
  "actual_charged": 4.8750000000000006e-05,
  "evidence.pricing": {
    "basis": "requested",
    "basis_self_reported": false,
    "currency": "USD",
    "expected_est": 3.2500000000000004e-05,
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
  "expected_cost": 3.2500000000000004e-05,
  "request_id": "rid-over"
}

exit=0
```

**证据 810｜工作树状态（仅新增、无既有文件被改动）**

命令：

```
git -C "D:\ai agent work judge" status --porcelain --untracked-files=all
```

输出：

```
?? design/feedback-runtime-detect-W2.md
?? design/feedback-runtime-detect.md
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\226\271\346\241\210.md"
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W3\346\226\271\346\241\210.md"
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213\345\256\236\346\226\275\346\214\207\344\273\244.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W1\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\226\271\346\241\210\346\240\270\345\207\206\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W3\346\226\271\346\241\210\346\240\270\345\207\206\345\215\225.md"
?? runtime-detect/README.md
?? runtime-detect/detect_config.yaml
?? runtime-detect/rtdetect/__init__.py
?? runtime-detect/rtdetect/agent.py
?? runtime-detect/rtdetect/canary.py
?? runtime-detect/rtdetect/config.py
?? runtime-detect/rtdetect/detectors/__init__.py
?? runtime-detect/rtdetect/detectors/model.py
?? runtime-detect/rtdetect/detectors/quota.py
?? runtime-detect/rtdetect/findings.py
?? runtime-detect/rtdetect/gen_rules_md.py
?? runtime-detect/rtdetect/hashing.py
?? runtime-detect/rtdetect/model_identity.py
?? runtime-detect/rtdetect/pricing.py
?? runtime-detect/rtdetect/proxy.py
?? runtime-detect/rtdetect/recorder.py
?? runtime-detect/rtdetect/records.py
?? runtime-detect/rtdetect/store.py
?? runtime-detect/rtdetect/tokenizer.py
?? runtime-detect/rules-table.md
?? runtime-detect/tests/w1_selftest.py
?? runtime-detect/tests/w2_selftest.py
?? runtime-detect/tests/w3_selftest.py
```

**证据 811｜独立复核（本文件证据 801~810 与采集文件逐字比对；本块为追加记录，不参与比对）**

命令：

```
C:\python\python.exe verify_rtdetect_w3_feedback.py "D:\ai agent work judge\design\feedback-runtime-detect-W3.md" %TEMP%\rtw3ev
```

输出：

```
反馈文件：D:\ai agent work judge\design\feedback-runtime-detect-W3.md
解析到证据块：10 个（编号 801, 802, 803, 804, 805, 806, 807, 808, 809, 810）
[PASS] 证据 801 — 与 801_files.txt 逐字一致（1325 字符）
[PASS] 证据 802 — 与 802_w3_run1.txt 逐字一致（6220 字符）
[PASS] 证据 803 — 与 803_w3_run2.txt 逐字一致（6220 字符）
[PASS] 证据 804 — 与 804_compare.txt 逐字一致（60 字符）
[PASS] 证据 805 — 与 805_w1_regression.txt 逐字一致（2798 字符）
[PASS] 证据 806 — 与 806_w2_regression.txt 逐字一致（4868 字符）
[PASS] 证据 807 — 与 807_awj_runall.txt 逐字一致（1068 字符）
[PASS] 证据 808 — 与 808_rules_check.txt 逐字一致（73 字符）
[PASS] 证据 809 — 与 809_sample.txt 逐字一致（24090 字符）
[PASS] 证据 810 — 与 810_git.txt 逐字一致（1819 字符）
复核结果：10 通过 / 0 失败
```

## 3 偏离与待裁决

1. **QTA-03 窗口起点（无前序快照）不判** + marker `balance_window_start`（严格按方案"仅当 `balance_before[i] == balance_after[i-1]` 时判"）。代价是单调用会话无法判 QTA-03；替代方案是判起点但接受"跨会话并发不可检出"的残余风险。
2. **QTA-04 去重键取 `(ts, actual_charged)` 而非仅 ts**：避免同毫秒两笔真实扣费被漏计，同时仍能识别完全重复的落盘行。
3. **费率未解析（未命中 / 歧义 / 表外族）时 QTA-01/02/05 全不判**（QTA-05 因无法确认 per_call 豁免也一并跳过）；QTA-03/04 不依赖费率仍判。属覆盖局限。
4. **判定侧按当前配置重算 expected**（同输入可复算）；记录层 `expected_cost` 只是记录时口径快照；session 级 `consumption_rate` 用独立口径 Σ `expected_cost`。
5. **仓库配置默认不配任何费率与基线**（`pricing.plans` / `quota.baselines` 为空，仅注释示例），避免示例费率在真实部署中产生误报；未配置 → QTA-01/02/05/06 全域不判。判定样例（证据 809）的费率与基线为脚本内存注入，已在输出首段标明。
6. **币种不一致通过可选 `evidence.charge_currency` 判定**（经信封 `evidence_extra` 传入）；`evidence.charge_events` 同为可选加键，记录层未新增字段。
7. **canary 配额只计 `executed` 探针**；被拦下的记录落盘但不计入用量。
8. **`cost_decomposition.hint` 的 `rate_or_arithmetic` 分支重新定义**：方案 §2.4 原定义为"actual ≈ `expected_est` 且偏离 `expected_reported`"，但命中 QTA-01/02 时 actual 必然偏离 `expected_est`（否则不命中），该分支不可达。实现改为：计费与「自报 usage × 配置费率」吻合 → `token_deviation`（关联 MDL-04）；连自报复算也不吻合 → `rate_or_arithmetic`；自报 usage 缺失 → `unknown`。待裁决。
9. **QTA-06 基线来源仅支持配置基线**（`quota.baselines`）；历史基线按方案留后续。
