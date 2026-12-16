# runtime-detect v1.0 终验签核单

总工终验：**通过，签核 runtime-detect v1.0**
验收基线（被验收对象）：`3612b7547296f450b97486324605477b7f11634d`（父 f77726c，49 文件 / 15063 行）
远程 main：`19b5aba`（归档提交，仅 W6 反馈文档，不影响基线）；ls-remote 确认
提交链：f77726c(AWJ v1.1 签核口径) → 3612b75(runtime-detect v1.0 基线) → 19b5aba(W6 反馈归档)
归档说明：签核单钉验收基线 3612b75，不追踪归档提交号；基线之后的仅文档/依赖声明提交不影响本签核结论。

## 一、能力闭环（中转站/Agent 运行时检测）

| 平面 | 规则 | 核心机制 |
|---|---|---|
| 模型一致性 | MDL-01~04 | 三层别名归一 + canary 独立探针 + 独立 tokenizer；自报不可单独定罪，命中强制 canary 复核 |
| 额度计量 | QTA-01~06 | 费率引擎（per_token/per_call/倍率）+ expected_est/expected_reported/actual 三方比对分解根因 + 余额对账 + 去重；canary 排除与配额 |
| 行为效率 | BHV-01~05 | shingle 指纹相似度 + 连续游程自循环 + 工具环检测 + 有效进展空转/无进展 + 退避识别重试风暴；未埋点保护 |
| 告警处理 | W5 | event schema + dedup 归并 + 三档路由 + 处理决策引擎 + 可插拔动作钩子 + fail-closed/open 边界 |
| 留痕底座 | W1 | 代理层 + Agent 循环双拦截，calls/events/session 恒 LF，哈希复用 AWJ hashutil，凭据头过滤、路径白名单 |

## 二、总工独立复跑（非下属会话脚本）

- **真实 git clone ×2（autocrlf false/true）**：HEAD=19b5aba、检出 CRLF=0、AWJ run_all 14/0/1 + runtime-detect run_all 11/0/0 全绿。
- 本地全量自检：W1 65 / W2 56 / W3 79 / W4 58 / W5 51 全 PASS；runtime-detect 一键 11/0/0；规则表 --check 同源。
- QTA-06 POLICY=(throttle, suspend_retry, human_review)，throttle 入 FAIL_CLOSED_ACTIONS（止血归类落地）。
- git diff --stat 为空（AWJ 既有跟踪文件零改动）；AWJ 冻结 case 与规则表未受影响。
- 判定可复算：同输入重放逐字一致、无副作用；词表越界即抛错、配置校验不放宽闸门、enforce=true 缺钩子即抛 ActionHookMissing。

## 三、W6 三条待确认裁定

1. **throttle 归入 fail-closed**——认可。QTA-06 是正在发生的额度浪费，enforce=true 缺 throttle 钩子而静默放行＝继续烧额度，违背止血意图；fail-closed 迫使调用方接入或显式关闭 enforce，与"模型不符缺钩子即抛"一致。
2. **是否另做"摘掉 eol=lf 的真实 CRLF 检出"**——不需要。eol=lf 是仓库锁定口径，真实检出恒 LF 是预期；CRLF 稳健性由一键测试第 11 项强模拟副本覆盖（hashutil 归一）。反口径人为场景无实际意义。
3. **补独立 requirements.txt**——要求补。`runtime-detect/requirements.txt` 声明 PyYAML>=6.0（硬依赖），tiktoken 列为可选 extra（注释说明缺失则 est_* 降级），便于独立使用。作为一次仅依赖声明小提交，基线仍钉 3612b75。

## 四、遗留与已知局限（非阻断，写入 README）

- 跨会话自循环/空转不检出（单会话重放）；环检测覆盖周期≤max_period；超长输出近似相似度不参与 BHV-01（完全相同走哈希快路径仍检出）。
- 非 OpenAI 族暂无 MDL-04 覆盖（approximate 不参与判定）；QTA-06 仅配置基线，历史基线留后续。
- 进度判定依赖 Agent 接入 AgentTracer 且 progress 埋点覆盖真实进展；未埋点会话保护不判，埋点不全（有 tool 无 progress）仍可能误报。
- 真实阻断/熔断/退款/通知投递为可插拔钩子，本库只产决策不执行；canary 探针 P3 待真实流量校准、P6 未实现。
- 定位：运行时辅助检测与可举证告警引擎，非无人值守最终裁判；语义诚实性仍依赖接入方埋点与配置。

## 五、收尾补充

下属补 `runtime-detect/requirements.txt`（裁定 3）一次小提交并推送、确认 CI 绿即可；无需再为同步 commit 号做任何提交。

**runtime-detect v1.0 签核生效。**