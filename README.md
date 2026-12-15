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

需要 Python 3.10+ 与唯一第三方依赖 PyYAML：

```bash
git clone <你的仓库地址>
cd agent-work-judge
pip install -r requirements.txt
```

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

## 读结果

`report.md` 第 1 节总体结论（verdict + severity + 驱动 finding），第 5 节疑似编造明细（附检索范围），第 8 节无法判断项。`human_review_required=true` 时务必人工复核——**UNVERIFIABLE 不等于没问题**。

## 子命令

| 命令 | 作用 |
|---|---|
| `prepare` | 加载校验 + 建索引 + 候选召回 |
| `judge` | 回溯 + 判定 + 聚合 + 双闸门 + 落盘双份输出 |
| `verify` | 对已落盘 judgement 独立复核（schema + 硬校验 H1~H13） |
| `render` | 由 judgement.json 重渲染 report.md |
| `rules-check` | 校验 rules.yaml 与规则表同源一致 |
| `gen-md` | 由 rules.yaml 生成规则表（`--references` 同步、`--check` 只校验） |

## 仓库结构

```
SKILL.md            技能说明与 claims.json 规格
awj.py              根便捷入口（转发 scripts/cli.py）
scripts/            规则引擎（cli + 各模块 + rules.yaml 真源 + 生成器）
references/         7 份输入输出 schema + 判定规则表（与真源同源）
cases/              五个冻结验收 case（干净 1 + 注入 4）
runs/               五 case 的双份输出与 claims/prepared 归档
tests/              负向基线、双 loader 交叉、机制探针、演示 case
design/             总体方案、规则表、schema、各里程碑反馈与总验收报告
dispatch/           派发指令、裁决书、M0~M4 核验单、终验签核单
```

## 开发与维护

```bash
python awj.py rules-check                 # 规则表同源校验
python tests/probes/probe_m3.py           # 机制探针（9 项）
python tests/cross-loader/cross_check.py --negative   # 双 loader 交叉
```

改 `scripts/rules.yaml` 后：`python awj.py gen-md --references` 再 `rules-check`。
改 `design/schema/*.json` 后必须同步示例并重跑 `python scripts/schema_check.py --selftest`，全绿方可交付。

## 已知局限

详见 [`SKILL.md`](SKILL.md) "已知局限"：派生探测有界（三步以上未声明派生存在残余漏检）、语义识别由 Agent 完成、留痕不全时结论为 UNVERIFIABLE 需人工复核。

## 版本

v1.0 · 规则表 1.2.0（45 条）· 硬校验 H1~H13 · 唯一第三方依赖 PyYAML。