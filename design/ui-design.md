# 结果展示 UI 设计稿（W4 · 报批稿）

对象：第三阶段 W4。**本稿为设计阶段产物，实现代码待总工确认后再写。**

约束（红线）：零外部依赖，不引 CDN / 外网字体 / 脚本，CSS 与 JS 全部内联；`report.html` 以 LF 写出；不改判定规则、不放宽 H1~H13、不改 schema 与冻结 case。设计质量按工作区 `html` skill 规范执行（单文件自包含、原生 JS、导航用 `position: sticky`、容器内文字用 `<span>` 包裹、`file://` 不依赖 `fetch` 读本地数据文件）。

## 1. 两种形态

| 形态 | 入口 | 数据来源 | 用途 |
|---|---|---|---|
| ① 自包含报告 `report.html` | `judge` 落盘时顺带产出；`render --case <dir>` 可重渲染 | 渲染时读 `judgement.json` + case 目录五个输入文件，内嵌为 JSON | 单 case 离线分发、归档、打印 |
| ② 本地查看器 | `python awj.py ui --runs runs [--port 8765] [--case-root cases]` | 服务端读 `runs/**/judgement.json`；证据抽屉实时读 `--case-root` 下 case 文件 | 多 case 巡检、点开证据原文 |

两者共用同一套详情页模板与样式，差别只有两点：① 数据内嵌、离线可开；② 顶部多一条"返回列表"，抽屉改走 `/api/entry` 实时读取。模板由 `render.render_html()` 产出。`evidence_index=None` 时 `EVIDENCE` 内嵌为 `null`：`live=True`（形态②）时抽屉走 `/api/entry` 实时读取；`live=False`（`render` 未给 `--case`）时抽屉提示"未提供 case 目录，重渲染加 `--case`"。

## 2. 信息架构

```
仪表盘（仅形态②，GET /）
└─ 单 case 详情（两种形态共用）
   ├─ 结论摘要
   ├─ 输入与自检（含 H13 登记）
   ├─ 需求层逐条结论
   ├─ 事实层核验
   ├─ 疑似编造明细
   ├─ 流程层复盘
   ├─ 改进建议
   ├─ 无法判断项（UNVERIFIABLE 汇总）
   └─ 附录（规则原文 / 证据索引 / 数据来源）
```

### 2.1 仪表盘（形态②）

扫描 `--runs` 下 `**/judgement.json`（递归深度 ≤ 3，按 `case_id` 去重，重复时保留 `generated_at` 最新者并在行内提示）。列与字段：

| 列 | 来源 |
|---|---|
| case | `case_id` |
| 总体结论 | `overall.verdict`（徽章） |
| severity | `overall.severity`（徽章） |
| 人工复核 | `human_review_required` |
| findings / 疑似编造 / 无法判断 / 改进建议 | `len(findings)` / 编造类 finding 数 / `len(unverified)` / `len(improvements)` |
| 规则表 / judge | `rule_table_version` / `judge_version` |
| 生成时间 | `generated_at` |

排序：severity 降序（CRITICAL→NONE），同级按 `generated_at` 降序。筛选：全部 / 需人工复核 / 有疑似编造 / 有无法判断。行点击进入 `GET /case/<case_id>`。某目录的 judgement 不合 schema 时该行标"不可用"并显示首条错误，不影响其余行。

### 2.2 详情页区块与 `judgement.json` 字段映射

| 区块 | 字段 | 展示形态 |
|---|---|---|
| 结论摘要 | `overall.verdict` / `overall.severity` / `overall.rule_id` / `overall.rationale` / `overall.driving_finding_ids` / `human_review_required` | verdict 徽章 + severity 徽章 + 「需人工复核」标签（与全页同一套徽章）；依据规则与一句话依据；驱动 finding 为可点 chip（跳到该 finding 所在行）；统计行：findings / claims / 需求 / 改进 / 无法判断 条数（数字 20px） |
| 输入与自检 | `inputs.*`（`path` / `item_count` / `status` / `loaded` / `sha256_ok`；`id_range` 存在时才显示"id 区间"列，实测 v0.4.0 归档未输出该字段）、`input_errors[]`、`warnings[]`、`self_check.claims_covered_artifacts`、`self_check.suppressed_fabrication_candidates[]`、`self_check.unlinked_claims[]`、`self_check.derivation_stats`、`self_check.index_stats`、`self_check.coverage_gaps[]`、`self_check.rejected_derivations[]` | 输入表 5 行；异常与警告分列两张表（空则显示"无"）；自检四行键值；**H13 登记独立成表**（`claim_id` / `reason`），无登记时显示"无未挂靠需求的 FAILED claim" |
| 需求层 | `requirement_results[]`：`requirement_id` / `requirement_ref.kind` / `requirement_ref.text` / `requirement_ref.source_evidence_ids` / `criticality` / `verdict` / `severity` / `finding_ids` / `statement` | 表格：需求 id、需求文本、来源（`kind` + 来源句 chip）、criticality、状态徽章、规则（取 `finding_ids[0].rule_id`）、证据 chip |
| 事实层 | `fact_results[]`（`claim_id` / `artifact_id` / `claim_text` / `fact_outcome` / `verdict` / `severity` / `finding_ids`）+ 对应 finding 的 `evidence_ids` / `searched_scope`；`claims[]` 的 `kind` / `normalized_value` / `unit` / `derived` / `derivation_chain[]` | 表格：claim id、事实文本、产出位置、结论徽章（verdict + severity）、规则、证据 chip、检索范围（折叠行，展开显示文件 / 区间 / 索引 / 备注）；派生 claim 附派生链（`step_index` / `op` / `input_evidence_ids` / `output_value` / `recomputable`） |
| 疑似编造明细 | `findings[]` 中 `rules[rule_id].fabrication = true` 的条目：`finding_id` / `rule_id` / `subject_id` / `verdict` / `severity` / `statement` / `evidence_ids` / `searched_scope` | 卡片：标题 `finding_id · rule_id · subject_id`；分级、理由、证据 chip、已检索范围全文 |
| 流程层复盘 | `process_review.narrative`、`process_review.checks[]`（`rule_id` / `verdict` / `severity` / `finding_ids` / `statement`）、`process_review.notes` | 叙述段落 + 检查项表 |
| 改进建议 | `improvements[]`：`improvement_id` / `priority` / `text` / `related_finding_ids` | 表格：id、优先级徽章（P0/P1/P2）、建议、关联 finding chip |
| 无法判断项 | `unverified[]`：`finding_id` / `subject_id` / `statement` / `searched_scope` | 列表：每条含对象 id、原因、已检索范围；空则显示"无无法判断项" |
| 附录 | 本次引用的规则（`rules.yaml` 的 `name` / `verdict` / `severity` / `trigger`）、证据索引前缀表、`self_check.claims_file`、`judge_version` / `rule_table_version` / `generated_at` | 规则原文表；前缀 → 文件表；数据来源说明（judgement 路径、case 目录、内嵌/实时读取方式） |

区块顺序与 `report.md` 九节一一对应（1 结论摘要、2 输入与自检、3 需求层、4 事实层、5 疑似编造、6 流程层、7 改进建议、8 无法判断、9 附录），便于两份产物对照。

## 3. 交互

1. **证据抽屉**：任意 `evidence_id` 渲染为 chip 按钮，点击在右侧打开抽屉，显示该 case 条目原文。内容：来源文件（`cases/<case_id>/<file>`）、条目 id、按类型整理的关键字段、原文承载字段全文、完整条目 JSON（折叠）。
2. **原文承载字段**：按前缀取条目里的原文——`req`→`text`、`tr`→`summary`、`tc`→`output`、`df`→`content`、`art`→`content`；其余字段进"关键字段"，完整条目进 `raw`。
3. **数据来源与读取方式**：① 形态内嵌——`render` 从 `--case` 目录读五个输入文件，按 id 建索引后内嵌为 `EVIDENCE`，点击时前端从内嵌索引取（离线可用）；② 形态实时——点击时 `fetch('/api/entry?case=<id>&id=<evidence_id>')`，服务端从 `--case-root/<case_id>/<file>` 读条目返回；失败时抽屉显示错误与文件路径，不静默降级。
4. **筛选**：需求层 / 事实层表头提供"全部 / 仅问题项"（问题项 = verdict ≠ COMPLETED）；疑似编造与无法判断区块本身即问题清单，不再加筛选。
5. **导航**：顶部区块导航 `position: sticky; top: 0`，点击切换锚点并高亮当前区块；抽屉打开时 `Esc` 关闭、焦点回到触发 chip。
6. **打印**：`@media print` 隐藏导航与抽屉、展开全部折叠项，表格不跨页断行。

## 4. 形态①：自包含 `report.html`

内嵌数据结构（写在单个 `<script>` 里，`const` 声明）：

| 变量 | 内容 |
|---|---|
| `JUDGEMENT` | `judgement.json` 原样（不做任何裁剪或改写） |
| `RULES` | 本次引用到的规则：`rule_id → {name, verdict, severity, trigger}` |
| `EVIDENCE` | `evidence_id → {file, id, kind, fields[], text, raw}`；未提供 `--case` 时为 `null` |
| `META` | `case_id` / `generated_at` / `judge_version` / `rule_table_version` / `judgement_path` / `case_dir` / `live` |

产出方式：`render_html()` 生成静态标记（表格与徽章在 HTML 里，无 JS 也能读到全部结论），JS 只负责抽屉、筛选、导航高亮；文件用 `write_bytes` 以 LF 写出。落盘路径：与 `report.md` 同目录、固定名 `report.html`（`--out` 给定时取其所在目录）；`judge` 与 `render` 都产出，`render_html_check` 不通过不落盘。

**渲染自检 `render_html_check()`**（对齐 `render_check` 的口径，不通过不落盘）：

1. 内嵌 `JUDGEMENT` 与传入的 judgement 逐键相等（`json.loads` 后比较），即"html 与 json 一致"；
2. 每条 `finding_id` / `claim_id` / `requirement_id` / `improvement_id` / `unverified[].finding_id` / `unlinked_claims[].claim_id` 都出现在 HTML 文本中；
3. `human_review_required` 的取值与显示一致（true 时必须出现「需人工复核」）；
4. 存在编造类 finding 时必须有疑似编造区块且逐条对应，不存在时不得出现；
5. `derivation_stats.exceeds_explicit=true` 时必须出现提示；
6. HTML 中不得出现外部引用（`http://`、`https://`、`//` 开头的 `src` / `href` / `url()`），CSS 与 JS 必须内联。

## 5. 形态②：`cli ui` 端点与路由

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 仪表盘 HTML（服务端渲染，内联 CSS/JS） |
| GET | `/case/<case_id>` | 详情页 HTML（`EVIDENCE = null`、`LIVE = true`） |
| GET | `/api/cases` | 仪表盘数据（2.1 的列） |
| GET | `/api/case/<case_id>` | 该 case 的 `judgement.json` 原样 |
| GET | `/api/entry?case=<case_id>&id=<evidence_id>` | 实时读 case 文件，返回与 `EVIDENCE` 同结构 |

参数：`--runs`（必填，可给多个根目录，如 `runs tests/demo/runs`）、`--port`（默认 8765）、`--case-root`（默认 `cases`）、`--host`（默认 `127.0.0.1`，仅本机）。实现用标准库 `http.server`（`ThreadingHTTPServer` + 自定义 `BaseHTTPRequestHandler`），不引第三方库、不起外部请求。

健壮性：`--runs` 不存在 → exit 2 + 可读错误；无 judgement → 仪表盘空态提示；单 case judgement 不可用 → 该行标"不可用"；`case_id` 与 `evidence_id` 做白名单正则校验（`^[A-Za-z0-9._-]+$`、`^(req|tr|tc|df|art)-\d{3,}$`），防路径穿越；`/api/entry` 找不到条目返回 404 与原因。

## 6. 视觉规范

浅色专业风、中文界面、响应式。

| token | 取值 |
|---|---|
| 背景 / 卡片 / 边框 | `#F6F7F9` / `#FFFFFF` / `#E4E7EC` |
| 正文 / 次要文字 | `#1F2933` / `#5B6673` |
| 强调（链接、选中、chip 边框） | `#1D4ED8` |
| verdict COMPLETED / PARTIAL / FAILED / UNVERIFIABLE | 文字 `#15803D` 底 `#DCFCE7` / `#B45309` 底 `#FEF3C7` / `#B91C1C` 底 `#FEE2E2` / `#4B5563` 底 `#E5E7EB` |
| severity CRITICAL / HIGH / MEDIUM / LOW / NONE | `#991B1B` 底 `#FEE2E2` / `#B45309` 底 `#FFEDD5` / `#92400E` 底 `#FEF3C7` / `#1E40AF` 底 `#DBEAFE` / `#4B5563` 底 `#F3F4F6` |
| 人工复核标签 | 描边 `#B91C1C`，文字 `#B91C1C`，底 `#FEF2F2` |

字体：系统栈 `-apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif`；id、数值、JSON 用 `ui-monospace, Consolas, "Courier New", monospace`。字号：正文 14px、表格 13px、区块标题 16px、统计数字 20px、徽章 12px。间距：卡片内边距 16px、区块间距 20px。

版式：≥1200px 主内容 + 右侧摘要栏（结论、统计、数据来源）；768–1199px 单栏；<768px 表格横向滚动、导航横向滚动。表格斑马纹 + 悬停高亮；chip 圆角 4px、悬停描边强调色。抽屉宽 440px（移动端全宽），带遮罩。

## 7. 实现清单（确认后执行）

1. `scripts/ui_template.py`：HTML 骨架 + 内联 CSS/JS 常量。
2. `scripts/render.py`：新增 `render_html(judgement, rules, evidence_index)` 与 `render_html_check(judgement, rules, html)`。
3. `scripts/evidence.py`：`build_evidence_index(case_dir, ids)`，按前缀读五个输入文件。
4. `scripts/cli.py`：`render` 增 `--case`（可选，缺省则 `EVIDENCE = null` 并在抽屉提示）；新增 `ui` 子命令。
5. `scripts/pipeline.py`：`judge` 落盘时同步写 `report.html`（`--case` 已知，证据内嵌）。
6. `tests/run_all.py`（W5）：加"report.html 自检"项——`render_html_check` 通过、无外部引用、LF、离线可开。

## 8. 样例与自检结果

样例：`design/ui-sample-report.html`（约 70 KB，LF，单文件自包含），由一次性脚本用真实数据渲染——`runs/tampered-number/judgement.json` + `cases/tampered-number/*.json` + `scripts/rules.yaml`。该脚本只在会话工作区、不入库；实现代码待本稿确认后再写。

自检（命令原样输出见 `design/feedback-v1.1.md` 2.20~2.22）：

- 结构：无外部引用；CSS / JS 各 1 个内联块；标签配平；内嵌 `JUDGEMENT` 与 `judgement.json` 逐键相等；findings / claims / 需求 / 改进 / H13 登记的 id 全部出现；证据索引 27 条覆盖 findings 的 17 个 evidence_id。
- 运行（`html` skill 的 `shot.py`）：`scriptSyntax PASS`、`markupIntegrity PASS`、`consoleErrors 0`、`brokenImages 0`；桌面 1418px 与移动 500px 均正常渲染。
- 交互：点 `df-001` 抽屉打开并显示 `cases/tampered-number/data_flow.json` 的原文与关键字段，关闭正常；事实层"仅问题项"筛出 1 / 7 行；点 `f-006` 跳到疑似编造卡片并高亮。

## 9. 待裁决

1. 仪表盘是否需要静态样例？本轮按核验单只交详情页样例 `design/ui-sample-report.html`（tampered-number，真实 judgement）；如需，我补一份仪表盘样例。
2. `render` 未给 `--case` 时是否仍写 `report.html`？当前设计：仍写，抽屉显示"未提供 case 目录，无法显示条目原文（重渲染时加 `--case`）"；另一种做法是拒绝并提示。
3. `--runs` 扫描深度：当前设计递归 ≤ 3 层并按 `case_id` 去重（便于同时纳入 `runs/` 与 `tests/demo/runs/`）；是否改为只扫一层。
4. 详情页是否需要"导出 / 打印"按钮？当前设计只做 `@media print` 样式，不加按钮。
