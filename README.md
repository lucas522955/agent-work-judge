# agent-work-judge

评估一次 Agent 执行的完整留痕，判断"它到底有没有按要求做对"，并让判断本身**可举证、可复查**。

产出双份：`judgement.json`（机器可读）+ `report.md`（人读）。覆盖四个场景：交付验收、真实性核验、流程复盘、改进建议。

## 核心原则

产出中每个关键事实和数字，必须能回溯到某次 `tool_call` 输出或一条 `data_flow` 记录：

- 回溯不到 = **证据缺失**（UNVERIFIABLE）
- 留痕中根本不存在却出现在产出里 = **疑似编造**（FAILED）

判定词表封闭：verdict ∈ `COMPLETED / PARTIAL / FAILED / UNVERIFIABLE`；severity ∈ `NONE / LOW / MEDIUM / HIGH / CRITICAL`。证据不足时承认"无法判断"，不猜结论。

**只评估不重做**：不重跑被评任务、不修改被评产出、不联网补证据、不做主观文风打分。

## 分工

引擎负责确定性部分（加载校验、索引、归一化回溯、规则表绑定、聚合、渲染、硬校验）；**语义判断由调用方 Agent 在 `claims.json` 中给出**（哪些是关键事实、需求是否满足、流程是否自洽），引擎用规则表与证据闸口承载并兜底。引擎不自动识别语义事实。

## 安装

需要 Python 3.10+（实测 3.11 / 3.13 通过）与唯一第三方依赖 PyYAML（`>= 6.0`）：

```bash
git clone <你的仓库地址>
cd agent-work-judge
pip install -r requirements.txt
```

仓库已用 `.gitattributes` 固定 LF（`* text=auto eol=lf`），正常 `git clone` 即可，无需额外配置。所有 sha256 一律对**换行归一为 LF** 后的字节计算，同一内容在 Windows 与 Linux 检出下哈希一致。

## 快速开始

在仓库根执行。可用 `python scripts/cli.py` 或等价的根入口 `python awj.py`。

1. **备齐 case 目录**（六个文件，格式见 `references/*.schema.json`，可抄 `tests/demo/library-01/`）：

   ```
   cases/<case_id>/
   ├── manifest.json       索引：路径、条目数、id 范围、sha256
   ├── requirements.json   原始需求拆句 + 显式/隐式需求条目
   ├── trace.json          执行轨迹
   ├── tool_calls.json     工具调用（入参、输出、是否截断）
   ├── data_flow.json      中间数据流转
   └── artifacts.json      最终产出（片段化带 id）
   ```

2. **召回候选**：

   ```bash
   python awj.py prepare --case cases/<case_id> --out runs/<case_id>
   ```

   读 `runs/<case_id>/prepared.json`：候选事实、需求覆盖、输入校验结论。`input_errors` 非空先修输入。

3. **写 `runs/<case_id>/claims.json`**（唯一需要语义判断的环节）：声明 `claims[]`（关键事实，派生值给 `derivation_chain`）、`semantic_findings[]`（需求/流程判定，需求层写 `claim_refs`）、`unlinked_claims[]`（判 FAILED 但不支撑任何需求的事实及理由）。规格与完整示例见 [`SKILL.md`](SKILL.md) 的"claims.json 规格"节。

4. **判定 + 复核**：

   ```bash
   python awj.py judge  --case cases/<case_id> --out runs/<case_id> --claims runs/<case_id>/claims.json
   python awj.py verify --case cases/<case_id> --judgement runs/<case_id>/judgement.json
   ```

退出码：`0` 通过；`1` 拒绝（存在违规）；`2` 环境/用法/前置条件错误。

**exit 0 只代表引擎判定流程走完，不代表被评任务通过。** 自动化必须读 `judgement.json` 的 `overall.verdict`（必要时连同 `overall.severity`、`human_review_required`）判读：

```python
import json, sys
j = json.load(open("runs/<case_id>/judgement.json", encoding="utf-8"))
print(j["overall"]["verdict"], j["overall"]["severity"], j["human_review_required"])
sys.exit(0 if j["overall"]["verdict"] == "COMPLETED" else 1)
```

## 读结果

`report.md` 第 1 节总体结论（verdict + severity + 驱动 finding），第 5 节疑似编造明细（附检索范围），第 8 节无法判断项。`human_review_required=true` 时务必人工复核——**UNVERIFIABLE 不等于没问题**。

## 子命令

| 命令 | 作用 |
|---|---|
| `prepare` | 加载校验 + 建索引 + 候选召回 |
| `judge` | 回溯 + 判定 + 聚合 + 双闸门 + 落盘 judgement.json / report.md / report.html |
| `auto-judge` | **Neuro-Symbolic 自动评估**：`prepare → auto-claim（符号自修正）→ judge → verify` 一键闭环 |
| `verify` | 对已落盘 judgement 独立复核（schema + 硬校验 H1~H13） |
| `render` | 由 judgement.json 重渲染 report.md 与 report.html（`--case` 给定时内嵌证据原文） |
| `rules-check` | 校验 rules.yaml 与规则表同源一致 |
| `gen-md` | 由 rules.yaml 生成规则表（`--references` 同步、`--check` 只校验） |
| `ui` | 本机离线归档查看器：多 case 仪表盘 + 详情页 + 证据抽屉实时溯源 |
| `live-ui` | **实时监测 Studio UI**：同步展示运行中 Agent、安全护栏、64 算法指纹与一键 AWJ 自动深度审计 |

## 运行时实时监测、安全护栏与算法智能画像（`runtime-detect`）

除离线深度评估外，仓库内置完整在线监测与实时护栏子系统 `runtime-detect`（20 条规则：`MDL-01~04`、`QTA-01~06`、`BHV-01~05`、`SEC-01~05`），支持：

- **Agent 安全防线（`SEC-01~05`）**：间接提示注入与 Unicode 隐写、敏感凭据防外泄（零原文落盘 + 实时脱敏）、危险命令/SSRF 拦截、Lethal Trifecta 跨工具污点外泄链、提示注入后执行流劫持。
- **前沿统计与长文本算法**：128 维确定性 MinHash 无截断相似度、Wald SPRT（检出概率性中转站掺假）与 CUSUM（慢漂移检测）、SSE 流式 `delta.tool_calls` / Anthropic API / `cached_tokens` 折扣计费。
- **开箱即用执行护栏与告警投递**：`RuntimeGuard`（一键注册 17 项 fail-closed/open 动作：会话隔离、工具阻断、熔断冷却、令牌桶限流、凭据脱敏）+ `AlertDispatcher`（JSONL 日志 + Generic/Slack/Feishu/DingTalk Webhook）。
- **64 算法 / 17 领域智能画像（`runtime-detect/algo_kb.yaml`）**：Python AST 静态提取算法与超参数、手写算法结构识别（BFS/Dijkstra/二分/DP）、数据泄露与验证缺失诊断、无代码轨迹范式推断（ReAct/RAG/反思自修正），以及“声称算法 vs 实跑算法”一致性核验。

3 行 Python 同步接入并启动实时 Studio UI：

```python
from rtdetect import AgentMonitor

with AgentMonitor.start("sess-ml-01", enforce=True, auto_awj=True) as mon:
    mon.tool_call("write_file", {"path": "train.py", "content": code}, "ok")
    mon.llm_call(my_llm_call, body=req_body)
    mon.progress("model_evaluated", {"auc": 0.92})
```

```bash
python awj.py live-ui --rt-runs runtime-detect/runs --port 8780
```

## DeepSeek Harness (`dsh`) 官方生态插件适配（`dsh-plugin/`）

仓库内置完整 Cordis 插件包 [`dsh-plugin/`](dsh-plugin/README.md)，可直接安装到 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 中并融入其 Web UI（`http://127.0.0.1:3080`）：

```bash
dsh plugin --profile web add ./dsh-plugin
npx @deepseek-ai/dsh web
```

- **服务端 Cordis 插件**（`dsh-plugin/src/index.mjs`）：自动拉起/回收 Python 桥接服务、实时采集 DSH 会话/工具/LLM 事件并支持 `enforce=true` 实时拦截，同时注册 3 个原生工具（`awj_session_status` / `awj_algorithm_profile` / `awj_auto_judge`）。
- **Web UI 插件**（`dsh-plugin/src/client.mjs`）：注册至 DSH `shell.overlay` 槽位，Shadow DOM 隔离并自适应 DSH 主题变量，提供右下角状态胶囊 + 侧边审计抽屉（安全告警、64 算法画像、一键 AWJ Auto-Judge 与 `report.html` 预览）。
- **端到端联调测试**：`node dsh-plugin/tests/plugin.test.mjs`。

## 结果展示 UI

两种形态共用同一套详情页模板，零外部依赖（CSS / JS 全内联，不引 CDN 与外网字体）。

**自包含报告 `report.html`**：`judge` 落盘时顺带产出，`render --case <dir>` 可重渲染；单文件、离线可开、可打印。点任意证据 chip（如 `df-001`）在右侧抽屉看该 case 条目原文。渲染自检 `render_html_check` 六项不通过不落盘。

```bash
python awj.py render --judgement runs/tampered-number/judgement.json --case cases/tampered-number
```

不给 `--case` 时仍写 `report.html`，抽屉提示"未提供 case 目录，重渲染加 `--case`"。

**本机查看器**：

```bash
python awj.py ui --runs runs tests/demo/runs --port 8765 --case-root cases
```

打开 `http://127.0.0.1:8765/`：仪表盘按 severity 降序列出归档，可筛"需人工复核 / 有疑似编造 / 有无法判断"，点行进入详情页，证据抽屉改走 `/api/entry` 实时读 case 文件。仅监听本机、只用标准库 `http.server`；`--runs` 可给多个根目录，扫描深度 ≤3、按 `case_id` 去重（保留生成时间最新者并在行内提示）。

设计文档见 [`design/ui-design.md`](design/ui-design.md)。

## 一键测试

```bash
python tests/run_all.py            # 全量自检，逐项打印 PASS / FAIL 表，任一失败 exit≠0
python tests/run_all.py --vs-head  # 额外与 HEAD 逐字段比对归档（依赖 git，仅提示，不影响退出码）
```

覆盖九项：rules-check、schema 自测、双 loader 交叉（含 sha256 被改错的负向副本）、机制探针 9 项、五 case + demo 的 prepare→judge→verify（断言预期总体 verdict / severity / human_review_required 与产物恒定 LF）、CRLF 模拟检出、构建确定性、归档恒定 LF + judge 版本 + claims_file 口径、六例 report.html 自检三项。全部写临时目录，不改动仓库归档。归档与 report.html 的换行断言按检出换行口径自适应（LF 检出要求 crlf=0；CRLF 检出要求无混合换行），引擎产物恒定 LF 在两种检出下都断言。

CI：`.github/workflows/ci.yml` 在 ubuntu-latest / windows-latest × Python 3.11 / 3.13 上跑 `python tests/run_all.py`；checkout 后固定 `core.autocrlf false`，依赖只装 `requirements.txt`（PyYAML）。`--vs-head` 不在 CI 跑。

## 仓库结构

```
SKILL.md            技能说明与 claims.json 规格
awj.py              根便捷入口（转发 scripts/cli.py）
scripts/            离线规则引擎（cli + 各模块 + auto_claimer + rules.yaml 真源）
runtime-detect/     在线监测与安全护栏（W1~W10：拦截留痕、MDL/QTA/BHV/SEC 20 条规则、
                    SPRT/CUSUM、MinHash、RuntimeGuard、AlertDispatcher、64 算法 KB、Live UI）
dsh-plugin/         DeepSeek Harness (Cordis) 插件包与 Web UI 槽位适配器（零 npm 依赖）
references/         7 份输入输出 schema + 判定规则表（与真源同源）
cases/              五个冻结验收 case（干净 1 + 注入 4）
runs/               五 case 的归档（judgement.json / report.md / report.html / claims / prepared）
tests/              负向基线、双 loader 交叉、机制探针、Auto-Claimer 与演示 case
design/             总体方案、规则表、输入输出 schema 与 UI 设计文档
```

## 开发与维护

```bash
python awj.py rules-check                 # 规则表同源校验
python tests/probes/probe_m3.py           # 机制探针（9 项）
python tests/cross-loader/cross_check.py --negative   # 双 loader 交叉
```

改 `scripts/rules.yaml` 后：`python awj.py gen-md --references` 再 `rules-check`。
改 `design/schema/*.json` 后必须同步示例并重跑 `python scripts/schema_check.py --selftest`，全绿方可交付。
改动 case 输入文件后：`python tests/renormalize_manifests.py` 归一 LF 并重算 manifest 中已声明的 sha256（`--check` 只报告、exit=1）。

## 已知局限

详见 [`SKILL.md`](SKILL.md) "已知局限"：派生探测有界（三步以上未声明派生存在残余漏检）、语义识别由 Agent 完成、留痕不全时结论为 UNVERIFIABLE 需人工复核。

## 版本

v2.0 · AWJ 规则表 1.2.0（45 条 + Auto-Claimer）· runtime-detect（20 条规则 + 64 算法 KB + Live Studio UI）· 硬校验 H1~H13 · Python 3.10+ / PyYAML>=6.0。