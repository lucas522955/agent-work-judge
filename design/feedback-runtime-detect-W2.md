# 运行时检测 — W2 停线反馈

- 对象：《运行时检测实施指令》§7 W2；《运行时检测 - W2 方案核准单》
- 状态：**W2 已完成，停线待核实；未提交、未推送**
- 基线：远程 main = `f77726c`（v1.1 已终验签核）；W1 已核验通过
- 解释器：`C:\python\python.exe`（Python 3.11.9 + PyYAML 6.0.3；本机 tiktoken 可用，精确路径已验证）

## 1 完成清单

### 1.1 按方案 §10 模块划分实现

| 文件 | 职责 |
| --- | --- |
| `rtdetect/model_identity.py` | 三层归一：别名表 → 写法归一（去 provider 前缀、Anthropic 写法）→ 族/版本切分 |
| `rtdetect/tokenizer.py` | 独立 token 估算：tiktoken（可选依赖）+ 字符类别启发式（标 approximate） |
| `rtdetect/canary.py` | 能力 canary 探针：探针读取 / 执行（走 instrument_call）/ 结果评估 |
| `rtdetect/findings.py` | `Finding` / `DetectionResult` 与降级规则（finding_id 确定性派生） |
| `rtdetect/detectors/model.py` | MDL-01~04 判定器（重放式，同输入可复算） |
| `rtdetect/gen_rules_md.py` | 规则表 md 同源生成与 `--check` |
| `tests/w2_selftest.py` | W2 自检 56 项 |
| `rules-table.md` | 由 `detect_config.yaml` 生成（勿手改） |
| `detect_config.yaml` | 新增 `model_normalization` / `canary` / `tokenizer` 三节 |

记录层（W1）扩展：新增 evidence 键 `requested_model_raw`、`tokenizer`；填充预留字段 `est_prompt_tokens` /
`est_completion_tokens` / `fingerprint.canary`。**字段集合未变**，W1 自检 65 项仍全绿（证据 705）。

### 1.2 核准单 7 条裁定的落地

1. **approximate 不参与 MDL-04**：`tokenizer.fallback.judge: false`；估算值仍落盘并标 `approximate=true`（自检 F6/F7）。
2. **偏差取绝对值、方向记 evidence**：`_deviation` 产出 `abs_deviation` + `direction`（F2/F5）。
3. **补 `evidence.requested_model_raw`**：新记录必带（C1）；历史记录无该键 → `raw_missing` marker + 用归一值降级处理，不编造（D7）。
4. **canary 单独记账**：独立会话 `__canary__` + agent `__canary__`；判定排除该会话（G5）；配置与 README 注明 W3 对账须排除。
5. **别名表草案入配置**：`model_normalization.aliases` + `known_families`；表外名只打标不产 Finding（D5）。
6. **规则表 md 同源**：`gen_rules_md.py` → `rules-table.md`，`--check` 纳入自检（H1~H3、证据 707）。
7. **subject 含 served_model**：subject = (requested 族, route, upstream_provider, served_model)；每 (session, subject) 至多复核一次（E6/E7）。

### 1.3 验收对照

| 验收项 | 自检项 |
| --- | --- |
| 每规则 ≥1 正例命中正确 rule_id + level | D1（MDL-01 HIGH）、D3（MDL-02 WARN）、E3（MDL-03 CRITICAL）、F1（MDL-04 HIGH） |
| ≥1 干净负例零误报 | D4、D5、D6、E1、F3、F4 |
| 表外名 / 族名缺失确不产 Finding | D4（族名缺失）、D5（表外名） |
| tokenizer 缺失 est_* 为 null 且只降级 WARN | C5、F8、F9 |
| approximate 不参与判定但留痕 | F6、F7 |
| 同 calls.jsonl 重放两次逐键一致 | G1 |
| 改阈值不改逻辑、正负例随之变化 | G3、G4 |
| canary 未跑满 → WARN + human_review，不出现 CRITICAL | E8、E9 |
| MDL-03 必带 human_review | E4 |
| 规则表 md `--check` 通过 | H1~H3、证据 707 |
| requested_model_raw 新记录必带 | C1 |
| 不碰 W3/W4/W5 边界 | 判定器只产 Finding（无 event / 告警 / 动作），G2 判定无副作用 |
| 不改 AWJ 既有文件与冻结 case | 证据 706、709 |

### 1.4 本轮未做

- 未提交、未推送（按停线纪律）。
- 未实现 W3（额度计量）、W4（行为效率）、W5（event / 告警 / 动作）。

## 2 核实证据

**证据 701｜文件清单（W2 后 runtime-detect/ 全量）**

命令：

```
Get-ChildItem -LiteralPath "D:\ai agent work judge\runtime-detect" -Recurse -File | Select-Object @{n='path';e={$_.FullName.Substring($repo.Length+1)}}, Length | Format-Table -AutoSize | Out-String -Width 200
```

输出：

```

path                                          Length
----                                          ------
runtime-detect\detect_config.yaml               7201
runtime-detect\README.md                        7969
runtime-detect\rules-table.md                   1866
runtime-detect\rtdetect\__init__.py             1648
runtime-detect\rtdetect\agent.py                1645
runtime-detect\rtdetect\canary.py              11974
runtime-detect\rtdetect\config.py               5947
runtime-detect\rtdetect\findings.py             2992
runtime-detect\rtdetect\gen_rules_md.py         2622
runtime-detect\rtdetect\hashing.py              1966
runtime-detect\rtdetect\model_identity.py       4201
runtime-detect\rtdetect\proxy.py                9755
runtime-detect\rtdetect\recorder.py            16569
runtime-detect\rtdetect\records.py              2639
runtime-detect\rtdetect\store.py                4594
runtime-detect\rtdetect\tokenizer.py            5331
runtime-detect\rtdetect\detectors\__init__.py    237
runtime-detect\rtdetect\detectors\model.py     16460
runtime-detect\tests\w1_selftest.py            20915
runtime-detect\tests\w2_selftest.py            25972
```

**证据 702｜W2 自检（第一次运行）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w2_selftest.py"　（末行 exit= 为退出码）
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
[PASS] F2 偏差方向记 evidence — {"declared": {"reported_total": 20}, "independent": {"estimated_total": 11, "approximate": false}, "delta": 9, "abs_deviation": 0.8181818181818182, "direction": "over"}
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
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w2-c2jh_xbr\rules-table-tampered.md

合计 56 项：56 PASS / 0 FAIL

exit=0
```

**证据 703｜W2 自检（第二次运行）**

命令：

```
C:\python\python.exe "D:\ai agent work judge\runtime-detect\tests\w2_selftest.py"　（末行 exit= 为退出码）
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
[PASS] F2 偏差方向记 evidence — {"declared": {"reported_total": 20}, "independent": {"estimated_total": 11, "approximate": false}, "delta": 9, "abs_deviation": 0.8181818181818182, "direction": "over"}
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
[PASS] H3 篡改后 --check 失败 — [FAIL] 规则表与 detect_config.yaml 不同源：C:\Users\Lucas\AppData\Local\Temp\rtdetect-w2-q4sqiqko\rules-table-tampered.md

合计 56 项：56 PASS / 0 FAIL

exit=0
```

**证据 704｜两次自检输出的一致性比较**

命令：

```
C:\python\python.exe compare_runs.py %TEMP%\rtw2ev\702_w2_run1.txt %TEMP%\rtw2ev\703_w2_run2.txt
```

输出：

```
run1 行数=76  run2 行数=76
剔除临时目录随机名后逐行一致：True（差异行数 0）

exit=0
```

**证据 705｜W1 自检回归（记录层扩展后仍全绿）**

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
[PASS] C14 落盘恒定 LF — 1233 字节
[PASS] C15 full 模式落原始请求/响应 — C:\Users\Lucas\AppData\Local\Temp\rtdetect-w1-o2m9pkug\c-full\sess-f\snapshots\rid-f1.json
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

**证据 706｜AWJ 一键测试回归（证明未影响既有产物与冻结 case）**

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

**证据 707｜规则表 md 同源校验**

命令：

```
C:\python\python.exe -m rtdetect.gen_rules_md --check
```

输出：

```
[PASS] 规则表同源：D:\ai agent work judge\runtime-detect\rules-table.md

exit=0
```

**证据 708｜判定样例（真实运行产出的 Finding / canary 记录 / per-call 记录）**

命令：

```
C:\python\python.exe demo_detect.py %TEMP%\rtw2ev\sample
```

输出：

```
--- 场景一 逐次判定（MDL-01 + canary 复核 → MDL-03） ---
{
  "findings": [
    {
      "category": "model",
      "downgraded_from": null,
      "evidence": {
        "declared": {
          "requested_model_raw": "gpt-4o"
        },
        "independent": {
          "canary": {
            "complete": true,
            "pass_rate": 0.75,
            "reviewed": true
          }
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
      "finding_id": "3099cbe3adf9d170",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-demo-1",
      "rule_id": "MDL-01",
      "searched_scope": {
        "request_id": "rid-demo-1",
        "scope": "call",
        "session_id": "sess-demo"
      },
      "session_id": "sess-demo",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "threshold_snapshot": {
        "mode": "family"
      },
      "ts": "2023-11-14T22:13:20.000Z"
    },
    {
      "category": "model",
      "downgraded_from": null,
      "evidence": {
        "complete": true,
        "declared": {
          "requested_family": "gpt-4o",
          "served_model": "gpt-4o-mini-2024-07-18"
        },
        "independent": {
          "canary": {
            "complete": true,
            "origin_request_id": "rid-demo-1",
            "origin_session_id": "sess-demo",
            "pass_rate": 0.75,
            "probes": [
              {
                "applicable": true,
                "error": null,
                "executed": true,
                "expected": {
                  "logprobs": "available"
                },
                "observed": {
                  "logprobs_available": false
                },
                "passed": false,
                "probe_id": "P1",
                "signal": "logprobs"
              },
              {
                "applicable": true,
                "error": null,
                "executed": true,
                "expected": {
                  "system_fingerprint": "present"
                },
                "observed": {
                  "system_fingerprint": "fp_demo"
                },
                "passed": true,
                "probe_id": "P2",
                "signal": "system_fingerprint"
              },
              {
                "applicable": true,
                "error": null,
                "executed": true,
                "expected": {
                  "json": true
                },
                "observed": {
                  "content": "{\"ok\": true}",
                  "json_valid": true
                },
                "passed": true,
                "probe_id": "P4",
                "signal": "json_object"
              },
              {
                "applicable": true,
                "error": null,
                "executed": true,
                "expected": {
                  "tool_calls": "present"
                },
                "observed": {
                  "tool_calls": 1
                },
                "passed": true,
                "probe_id": "P5",
                "signal": "tool_call"
              }
            ],
            "subject": {
              "requested_family": "gpt-4o",
              "requested_model_raw": "gpt-4o",
              "route": "/v1/chat/completions",
              "served_model": "gpt-4o-mini-2024-07-18",
              "upstream_provider": "up-1"
            },
            "ts": "2023-11-14T22:13:20.000Z"
          }
        },
        "pass_rate": 0.75
      },
      "finding_id": "a858eae936562df0",
      "human_review_required": true,
      "level": "CRITICAL",
      "request_id": "rid-demo-1",
      "rule_id": "MDL-03",
      "searched_scope": {
        "probes": [
          "P1",
          "P2",
          "P4",
          "P5"
        ],
        "scope": "canary_suite",
        "session_id": "sess-demo",
        "subject": {
          "requested_family": "gpt-4o",
          "requested_model_raw": "gpt-4o",
          "route": "/v1/chat/completions",
          "served_model": "gpt-4o-mini-2024-07-18",
          "upstream_provider": "up-1"
        }
      },
      "session_id": "sess-demo",
      "subject": "gpt-4o|/v1/chat/completions|up-1|gpt-4o-mini-2024-07-18",
      "threshold_snapshot": {
        "canary_pass_rate_min": 1.0
      },
      "ts": "2023-11-14T22:13:20.000Z"
    }
  ],
  "markers": []
}
--- canary 记录样例（__canary__/calls.jsonl 第 1 条 fingerprint.canary） ---
{
  "applicable": true,
  "error": null,
  "executed": true,
  "expected": {
    "logprobs": "available"
  },
  "observed": {
    "logprobs_available": false
  },
  "origin_request_id": "rid-demo-1",
  "origin_session_id": "sess-demo",
  "passed": false,
  "probe_id": "P1",
  "signal": "logprobs",
  "subject": {
    "requested_family": "gpt-4o",
    "requested_model_raw": "gpt-4o",
    "route": "/v1/chat/completions",
    "served_model": "gpt-4o-mini-2024-07-18",
    "upstream_provider": "up-1"
  }
}
canary 记录条数：4
--- 场景二 会话重放（MDL-04） ---
{
  "findings": [
    {
      "category": "model",
      "downgraded_from": null,
      "evidence": {
        "abs_deviation": 99.0,
        "declared": {
          "reported_total": 1000
        },
        "delta": 990,
        "direction": "over",
        "independent": {
          "approximate": false,
          "estimated_total": 10
        }
      },
      "finding_id": "bf7f9f7c689a0c01",
      "human_review_required": false,
      "level": "HIGH",
      "request_id": "rid-q-2",
      "rule_id": "MDL-04",
      "searched_scope": {
        "call_count": 3,
        "consecutive": 3,
        "requested_family": "gpt-4o",
        "scope": "session_calls",
        "session_id": "sess-quota"
      },
      "session_id": "sess-quota",
      "subject": "requested_family=gpt-4o",
      "threshold_snapshot": {
        "max_deviation": 0.15,
        "min_consecutive": 3
      },
      "ts": "2023-11-14T22:13:20.000Z"
    }
  ],
  "markers": []
}
--- per-call 记录样例（est_* / tokenizer / requested_model_raw） ---
{
  "est_completion_tokens": 1,
  "est_prompt_tokens": 9,
  "evidence.requested_model_raw": "gpt-4o",
  "evidence.tokenizer": {
    "approximate": false,
    "completion": {
      "approximate": false,
      "provider": "tiktoken",
      "tokens": 1,
      "unavailable": false
    },
    "family": "gpt-4o",
    "prompt": {
      "approximate": false,
      "provider": "tiktoken",
      "tokens": 9,
      "unavailable": false
    },
    "unavailable": false
  },
  "prompt_tokens": 500,
  "request_id": "rid-q-0",
  "requested_model": "gpt-4o",
  "served_model": "gpt-4o-2024-08-06"
}

exit=0
```

**证据 709｜工作树状态（仅新增、无既有文件被改动）**

命令：

```
git -C "D:\ai agent work judge" status --porcelain --untracked-files=all
```

输出：

```
?? design/feedback-runtime-detect-W2.md
?? design/feedback-runtime-detect.md
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\226\271\346\241\210.md"
?? "design/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213\345\256\236\346\226\275\346\214\207\344\273\244.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W1\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\350\277\220\350\241\214\346\227\266\346\243\200\346\265\213-W2\346\226\271\346\241\210\346\240\270\345\207\206\345\215\225.md"
?? runtime-detect/README.md
?? runtime-detect/detect_config.yaml
?? runtime-detect/rtdetect/__init__.py
?? runtime-detect/rtdetect/agent.py
?? runtime-detect/rtdetect/canary.py
?? runtime-detect/rtdetect/config.py
?? runtime-detect/rtdetect/detectors/__init__.py
?? runtime-detect/rtdetect/detectors/model.py
?? runtime-detect/rtdetect/findings.py
?? runtime-detect/rtdetect/gen_rules_md.py
?? runtime-detect/rtdetect/hashing.py
?? runtime-detect/rtdetect/model_identity.py
?? runtime-detect/rtdetect/proxy.py
?? runtime-detect/rtdetect/recorder.py
?? runtime-detect/rtdetect/records.py
?? runtime-detect/rtdetect/store.py
?? runtime-detect/rtdetect/tokenizer.py
?? runtime-detect/rules-table.md
?? runtime-detect/tests/w1_selftest.py
?? runtime-detect/tests/w2_selftest.py
```

**证据 710｜独立复核（本文件证据 701~709 与采集文件逐字比对；本块为追加记录，不参与比对）**

命令：

```
C:\python\python.exe verify_w2_feedback.py "D:\ai agent work judge\design\feedback-runtime-detect-W2.md" %TEMP%\rtw2ev
```

输出：

```
反馈文件：D:\ai agent work judge\design\feedback-runtime-detect-W2.md
解析到证据块：9 个（编号 701, 702, 703, 704, 705, 706, 707, 708, 709）
[PASS] 证据 701 — 与 701_files.txt 逐字一致（1166 字符）
[PASS] 证据 702 — 与 702_w2_run1.txt 逐字一致（4773 字符）
[PASS] 证据 703 — 与 703_w2_run2.txt 逐字一致（4773 字符）
[PASS] 证据 704 — 与 704_compare.txt 逐字一致（58 字符）
[PASS] 证据 705 — 与 705_w1_regression.txt 逐字一致（2798 字符）
[PASS] 证据 706 — 与 706_awj_runall.txt 逐字一致（1068 字符）
[PASS] 证据 707 — 与 707_rules_check.txt 逐字一致（73 字符）
[PASS] 证据 708 — 与 708_sample.txt 逐字一致（7159 字符）
[PASS] 证据 709 — 与 709_git.txt 逐字一致（1335 字符）
复核结果：9 通过 / 0 失败
exit=0
```

## 3 偏离与待裁决

1. **估算口径用 requested 族（声明侧），不用 served（自报）**：独立信号不应受自报影响，上游换模型时估算口径仍按用户请求。是否改用 served 族，待裁决。
2. **MDL-04 每 (session, requested 族) 只产一条 Finding**（首次达标时），后续持续超标不重复产出；W5 的 `dedup_key` 仍适用。
3. **无法估算的调用不参与、也不重置连续计数**（避免估算缺口造成漏检）。若应"重置"，需改。
4. **canary 探针实际可用 4 条**：P1（logprobs）、P2（system_fingerprint）、P4（结构化输出）、P5（工具调用）；**P3（token 数指纹）默认关闭**——基准值须用真实流量校准，否则零误报无法保证；**P6（上下文上限）仅保留声明，W2 未实现**。方案列了 6 条，本轮落地 4 条，待裁决是否补。
5. **canary `sample_rate` 默认 0**：与"每 (session, subject) 一次"的裁定一致，采样作为可选增强默认关闭。
6. **subject 键不含 `requested_model_raw`**（按裁定四分量）；raw 仅作为 canary 请求的上下文携带，故同一族内换别名写法不会触发新复核。
7. **tokenizer 不可用的会话级降级 Finding 的 subject 为 `"tokenizer"`**（非 subject_key 形式），便于 W5 dedup 区分。
8. **prompt 估算口径** = messages / tools 文本 + 每条消息固定开销（`message_overhead_tokens`，默认 4）；与自报 usage 的 chat template 差异正是 MDL-04 要求"连续 ≥ 3 次"的根因，开销值可配。
9. **canary 成本**：独立会话记账，W3 对账须排除；canary 请求本身消耗额度，是否设配额上限待 W3 定。
10. **非 OpenAI 族暂无 MDL-04 覆盖**（approximate 不参与判定），已按裁定记为已知局限。
11. **本机 tiktoken 可用**：精确路径已验证（B6）；缺失路径通过 `disable_backend` 强制验证（B1、C5、F8、F9）。
