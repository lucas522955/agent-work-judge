# 运行时检测 — W1 停线反馈

- 对象：`design/运行时检测实施指令.md` §7 W1「拦截与留痕」
- 状态：**W1 已完成，停线待核实；未提交、未推送**
- 基线：远程 main = `f77726c`（v1.1 已终验签核）；本轮工作树仅新增 `runtime-detect/` 与未跟踪的指令文件
- 解释器：`C:\python\python.exe`（Python 3.11.9 + PyYAML 6.0.3）

## 1 完成清单

### 1.1 交付内容

新增 `runtime-detect/`（11 个文件，见证据 601）：

| 文件 | 职责 |
| --- | --- |
| `detect_config.yaml` | 阈值与规则表唯一来源：record / session / model_aliases / rules（15 条） |
| `rtdetect/config.py` | 读配置并校验：level/category 词表封闭、rule_id 格式与白名单、snapshot 模式 |
| `rtdetect/hashing.py` | 直接加载 AWJ `scripts/hashutil.py`，不重复实现哈希 |
| `rtdetect/records.py` | `PerCallRecord` / `PerSessionRecord`（字段对齐指令 §2） |
| `rtdetect/store.py` | 落盘：`calls.jsonl` / `events.jsonl` / `session.json` / `snapshots/`，恒定 LF、路径白名单 |
| `rtdetect/recorder.py` | 记录核心：调用生命周期、per-session 聚合、事件留痕 |
| `rtdetect/proxy.py` | 代理层拦截点：`instrument_call`（框架无关）+ `ASGIDetectMiddleware`（ASGI） |
| `rtdetect/agent.py` | Agent 运行时拦截点：`AgentTracer`（llm_call / tool_call / progress / snapshot） |
| `tests/w1_selftest.py` | W1 自检 65 项 |
| `README.md` | 用法、落盘布局、口径约定 |

要点：

1. 两个拦截点：代理层（ASGI 中间件 + 框架无关包装）与 Agent 循环（tool-call / progress 埋点）。
2. 两个粒度：per-call 落 `calls.jsonl`，per-session 聚合落 `session.json`，Agent 事件落 `events.jsonl`。
3. 哈希口径复用 AWJ：CRLF / 孤立 CR 归一为 LF 后 sha256；结构化对象先做确定性序列化（sort_keys、紧凑分隔符）。
4. 只留痕不判定：不产生 event、不告警、不阻断；上游异常记录 `error_code` 后照常抛出。
5. 未实现字段保持 `null`（`est_*`、`expected_cost`、`fingerprint.canary`、`output_similarity_max`、`consumption_rate`），不编造。
6. 凭据类响应头（authorization / cookie / api-key 等）按 `header_deny` 过滤，不落盘。
7. `session_id` / `request_id` 路径白名单（`A-Za-z0-9._-`），非法即拒（fail-closed）。

### 1.2 本轮未做

- 未提交、未推送（按停线纪律）。
- 未改 AWJ 任何既有文件（证据 607）；AWJ 一键测试 14 过 / 0 败 / 1 跳过（证据 606）。

## 2 核实证据

**证据 601｜新增文件清单**

命令：

```
Get-ChildItem -LiteralPath "D:\ai agent work judge\runtime-detect" -Recurse -File | Select-Object @{n='path';e={$_.FullName.Substring($repo.Length+1)}}, Length | Format-Table -AutoSize | Out-String -Width 200
```

输出：

```

path                                Length
----                                ------
runtime-detect\detect_config.yaml     3551
runtime-detect\README.md              4521
runtime-detect\rtdetect\__init__.py   1013
runtime-detect\rtdetect\agent.py      1645
runtime-detect\rtdetect\config.py     4726
runtime-detect\rtdetect\hashing.py    1966
runtime-detect\rtdetect\proxy.py      9456
runtime-detect\rtdetect\recorder.py  15174
runtime-detect\rtdetect\records.py    2639
runtime-detect\rtdetect\store.py      4594
runtime-detect\tests\w1_selftest.py  20915
```

**证据 602｜W1 自检（第一次运行）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w1_selftest.py"　（末行 exit= 为退出码）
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
[PASS] C14 落盘恒定 LF — 1200 字节
[PASS] C15 full 模式落原始请求/响应 — C:\Users\Lucas\AppData\Local\Temp\rtdetect-w1-wzbkrun9\c-full\sess-f\snapshots\rid-f1.json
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

**证据 603｜W1 自检（第二次运行）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w1_selftest.py"　（末行 exit= 为退出码）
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
[PASS] C14 落盘恒定 LF — 1200 字节
[PASS] C15 full 模式落原始请求/响应 — C:\Users\Lucas\AppData\Local\Temp\rtdetect-w1-qeaf8mpw\c-full\sess-f\snapshots\rid-f1.json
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

**证据 604｜两次自检输出的一致性比较**

命令：

```
C:\python\python.exe compare_runs.py %TEMP%\rtw1ev\602_selftest_run1.txt %TEMP%\rtw1ev\603_selftest_run2.txt
```

输出：

```
run1 行数=85  run2 行数=85
剔除临时目录随机名后逐行一致：True（差异行数 0）

exit=0
```

**证据 605｜留痕样例（落盘文件原样内容）**

命令：

```
C:\python\python.exe demo_record.py %TEMP%\rtw1ev\sample
```

输出：

```
--- calls.jsonl（2408 字节 / 2 行 / CRLF 0）---
{"actual_charged": 0.0004, "agent_id": "agent-demo", "balance_after": 0.9996, "balance_before": 1.0, "completion_tokens": 8, "error_code": null, "est_completion_tokens": null, "est_prompt_tokens": null, "evidence": {"request_unparsed": false, "response_model": "gpt-4o-2024-08-06", "usage": {"completion_tokens": 8, "prompt_tokens": 12, "total_tokens": 20}}, "expected_cost": null, "fingerprint": {"canary": null, "headers": {"content-type": "application/json", "x-request-id": "rid-demo-1"}, "logprobs_available": false, "system_fingerprint": "fp_demo"}, "latency_ms": 120, "output_hash": "527ebcc51f246bc49813ccd44d3ea7ef75514e26310aaeb8341827de55fa5284", "params_hash": "35983723844d065c22aa08794f041247b70a21a9434c0eb6c124b72de872b976", "prompt_hash": "0279b51f29eb57314bf581d2d15fc409c1c44aa2eddd8f55cd4736db34cbfa93", "prompt_tokens": 12, "request_id": "rid-demo-1", "requested_model": "gpt-4o", "route": "/v1/chat/completions", "served_model": "gpt-4o-2024-08-06", "session_id": "sess-demo", "snapshot_ref": null, "status": 200, "tool_args_hash": "e0979680b590bc3d4936ee12d324af95896d91cb56d9eea34cfa405592bf91df", "total_tokens": 20, "ts": "2023-11-14T22:13:20.000Z", "ttft_ms": 45, "upstream_provider": "up-1"}
{"actual_charged": 0.0004, "agent_id": "agent-demo", "balance_after": null, "balance_before": null, "completion_tokens": 8, "error_code": null, "est_completion_tokens": null, "est_prompt_tokens": null, "evidence": {"request_unparsed": false, "response_model": "gpt-4o-2024-08-06", "usage": {"completion_tokens": 8, "prompt_tokens": 12, "total_tokens": 20}}, "expected_cost": null, "fingerprint": {"canary": null, "headers": {"content-type": "application/json"}, "logprobs_available": false, "system_fingerprint": "fp_demo"}, "latency_ms": 95, "output_hash": "527ebcc51f246bc49813ccd44d3ea7ef75514e26310aaeb8341827de55fa5284", "params_hash": "35983723844d065c22aa08794f041247b70a21a9434c0eb6c124b72de872b976", "prompt_hash": "0279b51f29eb57314bf581d2d15fc409c1c44aa2eddd8f55cd4736db34cbfa93", "prompt_tokens": 12, "request_id": "rid-demo-2", "requested_model": "gpt-4o", "route": "/v1/chat/completions", "served_model": "gpt-4o-2024-08-06", "session_id": "sess-demo", "snapshot_ref": null, "status": 200, "tool_args_hash": "e0979680b590bc3d4936ee12d324af95896d91cb56d9eea34cfa405592bf91df", "total_tokens": 20, "ts": "2023-11-14T22:13:26.000Z", "ttft_ms": 38, "upstream_provider": "up-1"}
--- events.jsonl（412 字节 / 2 行 / CRLF 0）---
{"args_hash": "2705007830b41c009a195954d4133c7aa8012801277f9aeb6612d81859a6e380", "repeat_streak": 1, "result_hash": "909b256f2bb9da081d9bcf48656ba8a0fcdd873e0e497614c93b52008efccad3", "tool": "search", "ts": "2023-11-14T22:13:22.000Z", "type": "tool"}
{"detail_hash": "8565a568653654ae5b4d4444245fa76e8bdea8c7d0db4a75bcffbb60bd6a0452", "kind": "step_done", "ts": "2023-11-14T22:13:23.000Z", "type": "progress"}
--- session.json（480 字节 / 1 行 / CRLF 0）---
{"agent_id": "agent-demo", "call_count": 2, "consumption_rate": null, "cost_spent": 0.0008, "counters": {"charged_calls": 2, "errors": 0, "repeat_calls": 1, "tool_calls": 1, "usage_missing": 0}, "idle_elapsed_ms": 3000, "output_similarity_max": null, "progress_events": 1, "repeat_ratio": 0.5, "session_id": "sess-demo", "tokens_per_progress": 40.0, "tokens_spent": 40, "tool_repeat_count": 0, "window_end": "2023-11-14T22:13:26.000Z", "window_start": "2023-11-14T22:13:20.000Z"}

exit=0
```

**证据 606｜AWJ 一键测试回归（证明未影响既有产物）**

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

**证据 607｜工作树状态（仅新增、无改动）**

命令：

```
git -C "D:\ai agent work judge" status --porcelain --untracked-files=all
```

输出：

```
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213\345\256\236\346\226\275\346\214\207\344\273\244.md"
?? runtime-detect/README.md
?? runtime-detect/detect_config.yaml
?? runtime-detect/rtdetect/__init__.py
?? runtime-detect/rtdetect/agent.py
?? runtime-detect/rtdetect/config.py
?? runtime-detect/rtdetect/hashing.py
?? runtime-detect/rtdetect/proxy.py
?? runtime-detect/rtdetect/recorder.py
?? runtime-detect/rtdetect/records.py
?? runtime-detect/rtdetect/store.py
?? runtime-detect/tests/w1_selftest.py
```

**证据 608｜反馈文件写入后的工作树状态（仍无既有文件被改动）**

命令：

```
git -C "D:\ai agent work judge" status --porcelain --untracked-files=all
```

输出：

```
?? design/feedback-runtime-detect.md
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213\345\256\236\346\226\275\346\214\207\344\273\244.md"
?? runtime-detect/README.md
?? runtime-detect/detect_config.yaml
?? runtime-detect/rtdetect/__init__.py
?? runtime-detect/rtdetect/agent.py
?? runtime-detect/rtdetect/config.py
?? runtime-detect/rtdetect/hashing.py
?? runtime-detect/rtdetect/proxy.py
?? runtime-detect/rtdetect/recorder.py
?? runtime-detect/rtdetect/records.py
?? runtime-detect/rtdetect/store.py
?? runtime-detect/tests/w1_selftest.py
```

**证据 609｜独立复核（反馈文件证据块与采集文件逐字比对）**

命令：

```
C:\python\python.exe verify_w1_feedback.py "D:\ai agent work judge\design\feedback-runtime-detect.md" %TEMP%\rtw1ev
```

输出：

```
[PASS] 证据块齐全：文件内 ['601', '602', '603', '604', '605', '606', '607', '608']；应核 ['601', '602', '603', '604', '605', '606', '607', '608']；跳过 []
[PASS] 证据 601 与 601_files.txt 逐字一致（559 字符）
[PASS] 证据 602 与 602_selftest_run1.txt 逐字一致（2798 字符）
[PASS] 证据 603 与 603_selftest_run2.txt 逐字一致（2798 字符）
[PASS] 证据 604 与 604_compare.txt 逐字一致（58 字符）
[PASS] 证据 605 与 605_sample.txt 逐字一致（3436 字符）
[PASS] 证据 606 与 606_awj_runall.txt 逐字一致（1068 字符）
[PASS] 证据 607 与 607_git.txt 逐字一致（526 字符）
[PASS] 证据 608 与 608_git_after.txt 逐字一致（563 字符）
[PASS] 反馈文件恒定 LF（CRLF 0）
复核结论：全部一致

exit=0
```

## 3 偏离与待裁决

1. **交付位置与形态为自定默认值**（澄清提问 120 秒内无回应，按最自然默认执行，可整体回退）：
   同仓新增 `runtime-detect/`、纯库 + 适配器形态、无新增第三方依赖（tokenizer 方案推迟到 W2 决策）。
   若需独立仓库或改造成可 pip 安装的包，本轮产物可整体迁移；待裁决。
2. **QTA-02 的 level 口径**：指令 §3 写「MEDIUM→HIGH」，但 §0.4 判定词表不含 MEDIUM。
   本轮规则表按 `HIGH` 入表（词表校验会拒绝 MEDIUM）；是否引入 MEDIUM 档、或改为「低于阈值不告警」，待裁决。
3. **per-call 记录新增 `params_hash` 字段**：指令 §2 字段表未列，但 BHV-01 的重复键定义为
   「相同 (prompt_hash+params)」，需要 params 的可审计表示；待确认是否保留。
4. **`tokens_spent` 口径**：自报 `total_tokens` 缺失时以 `prompt_tokens + completion_tokens` 之和计，
   缺失次数记入 `counters.usage_missing`；待确认。
5. **快照默认档为 `hash`**（不落原始请求/响应体，只落哈希 + 过滤后响应头 + usage）；
   `full` 档可开（超限截断并保留全文 sha256）；默认档待确认。
6. **W1 范围切分**：`output_similarity_max`（W4）、`consumption_rate`（需基线，W3/W4）、
   `est_*`（W2）、`expected_cost`（W3）、`canary`（W2）本轮保持 `null`；
   per-session 侧只做纯累加与可直接算出的派生量（repeat_ratio / tool_repeat_count /
   idle_elapsed_ms / tokens_per_progress）。
7. **拦截层不做 fail-closed 动作**：本轮只保证「发生过就记下来」，阻断/挂起/熔断按指令在 W5 落地；
   上游异常一律记录后抛出，不静默放行。
8. **本轮未触碰 AWJ 规则表与冻结 case**；`runtime-detect/` 与 AWJ 唯一的代码耦合是
   `hashing.py` 按路径加载 `scripts/hashutil.py`（口径必须一致，故不复制实现）。
