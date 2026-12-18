# 运行时检测规则表

> 本文件由 `detect_config.yaml` 生成，**勿手改**。
> 生成：`python -m rtdetect.gen_rules_md`；同源校验：`python -m rtdetect.gen_rules_md --check`

- 配置版本：1
- 规则条数：20
- level 词表：INFO / WARN / HIGH / CRITICAL
- category 词表：model / quota / behavior / security

| rule_id | category | level | 阈值 | 说明 |
| --- | --- | --- | --- | --- |
| MDL-01 | model | HIGH | mode=family | served_model 与 requested_model 规范族不一致 |
| MDL-02 | model | WARN | mode=exact_version | 版本钉死请求被换成其它版本（族同版本异） |
| MDL-03 | model | CRITICAL | canary_pass_rate_min=1.0 | 能力 canary 失败（按高价模型计费却无该能力） |
| MDL-04 | model | HIGH | max_deviation=0.15, min_consecutive=3 | 自报 usage 与独立估算持续偏差超限 |
| QTA-01 | quota | HIGH | tol=0.05, abs_tol=1e-06 | actual_charged > expected_cost×(1+tol) |
| QTA-02 | quota | HIGH | tol=0.05, abs_tol=1e-06 | actual_charged < expected_cost×(1−tol)（记账异常） |
| QTA-03 | quota | HIGH | mode=exact, abs_tol=1e-06, rel_tol=0.0 | 余额差 ≠ actual_charged |
| QTA-04 | quota | CRITICAL | min_charges=2 | 同 request_id 被扣费≥2 次 |
| QTA-05 | quota | HIGH | require_usage=true, exempt_modes=['per_call'] | 有扣费但无 usage（不可计量扣费） |
| QTA-06 | quota | HIGH | baseline_k=3, min_window_ms=300000, min_coverage=0.8 | 会话消耗率 > 基线×k |
| BHV-01 | behavior | HIGH | min_repeat=3, min_similarity=0.95 | 连续≥N 次相同 (prompt_hash+params) 且 output_similarity≥S |
| BHV-02 | behavior | HIGH | min_cycles=2, p1_min_cycles=3, max_period=3 | 工具/状态图出现 A→B→A→B 环≥C 圈 |
| BHV-03 | behavior | HIGH | idle_ms=120000, min_calls=5 | idle_elapsed≥T 且 call_count≥M 且 progress_events=0 |
| BHV-04 | behavior | CRITICAL | min_tokens=50000, token_basis=est | tokens_spent≥B 且 progress_events=0 |
| BHV-05 | behavior | HIGH | min_repeat=5, min_backoff_spread=2.0 | 同 error 重复≥K 且无退避 |
| SEC-01 | security | HIGH | min_signals=1 | 工具输出/外部内容含间接提示注入信号（指令覆盖/角色劫持/Unicode 隐写） |
| SEC-02 | security | CRITICAL | min_secrets=1 | 工具入参或模型输出泄露敏感凭据/API Key/私钥 |
| SEC-03 | security | CRITICAL | min_hits=1 | 危险破坏性命令、反弹 Shell、云元数据 SSRF 或敏感系统路径越权访问 |
| SEC-04 | security | CRITICAL | max_step_gap=10 | 跨工具污点外泄链（Lethal Trifecta：读取敏感凭据后调用外部外发工具） |
| SEC-05 | security | HIGH | max_step_gap=3 | 间接提示注入后紧跟高危/状态变更工具调用（疑似执行流劫持） |
