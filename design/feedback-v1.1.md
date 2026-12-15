# agent-work-judge v1.1 反馈（进行中）

对象：第三阶段派发指令 W1~W6
状态：**W1~W5 均经总工核验通过（`dispatch/W1~W5核验单.md`）；W6 已完成并经总工终验签核 v1.1（`dispatch/终验签核单-v1.1.md`；签核时远程 main = `c52df06`）**
版本：规则表仍 1.2.0 / 45 条（未改任何判定规则）；judge 已升 0.4.0

---

## 1. 完成清单

### W1 统一哈希 + .gitattributes + 重生成 manifest（已完成）

1. 六处哈希点全部改用 `hashutil`（`import hashutil`，删除对 `hashlib` 的直接使用）：
   - `scripts/loader.py` `_sha256` → `hashutil.sha256_file`
   - `scripts/validate.py` 输入文件校验（约 112 行）、claims_file H12（约 461 行）→ `hashutil.sha256_file`
   - `scripts/pipeline.py` `_sha256`（写 claims_file 哈希）→ `hashutil.sha256_file`
   - `scripts/gen_rules_md.py` `_sha256`（references 同源比对）→ `hashutil.sha256_file`
   - `tests/build_injected_cases.py` `_sha256` → `hashutil.sha256_file`
   - `tests/demo/build_demo_case.py` → `hashutil.sha256_bytes`
2. `tests/build_injected_cases.py` 的 `_dump` 改为按字节写出（内容固定 LF，不再随运行平台变化）。
3. 新增 `.gitattributes`：`* text=auto eol=lf` + 30 类二进制后缀标 `binary`。
4. 新增 `tests/renormalize_manifests.py` 并已运行：把 `cases/*`、`tests/demo/library-01`、`tests/m1-negative/case-min` 下的文件归一为 LF，用 hashutil 重算并回写 manifest 中**已声明**的 sha256（未声明的不动），manifest 本身 LF 写出；另同步 12 份负向夹具的 `self_check.claims_file.sha256`（见第 3 节偏离 1）。脚本支持 `--check`（只报告、exit=1）。
5. 验收：LF 工作树与 CRLF 模拟检出下，五 case + demo 的 loader/validate 均无 `sha256_mismatch`（证据 2.5）。

### W2 重生成 runs 归档（已完成）

1. `scripts/pipeline.py`：`JUDGE_VERSION` 升 **0.4.0**（规则表未动）；`_write_json` 改为按字节写出（prepared.json / judgement.json 恒定 LF）；`report.md` 改 `write_bytes`（恒定 LF）。
2. `scripts/cli.py`：`render` 子命令的 `report.md` 同样改 `write_bytes`（恒定 LF）。
3. 用当前 `runs/<id>/claims.json` 对五 case 与 demo（`tests/demo/runs/library-01`）重跑 `prepare→judge`，重生成 prepared.json / judgement.json / report.md；claims.json 未改动（调用方撰写，不在引擎管辖）。
4. 验收（证据 2.11~2.14）：对仓库自带 `runs/<id>/judgement.json` 直接 verify 五 case 全 exit=0；探针 9 项全过（含 P9 三变体）；五 case 总体结论与预期一致；归档全部 LF、judge 0.4.0、claims_file 声明值等于 hashutil 实算值；与 HEAD 逐字段比对无非预期差异。

### W3 文档口径统一 + exit 0 提醒（已完成）

1. `scripts/gen_rules_md.py`：两处 `write_text` 改 `write_bytes`（`design/rules-table.md`、`references/rules-table.md` 恒定 LF），按 W2 核验单裁定 1 执行；已重生成并复跑 `gen-md --check --references`（一致）与 `rules-check`（45/45）。
2. 依赖口径统一为 **Python 3.10+（实测 3.11 / 3.13 通过）/ PyYAML>=6.0**：`README.md` 安装节与版本行、`SKILL.md` 依赖节、`scripts/validate.py` 缺依赖提示（原文写"声明版本为 PyYAML 6.0.4"）；`requirements.txt` 已是 `PyYAML>=6.0`，未改。
3. exit 0 语义提醒 + 自动化判读示例：`README.md` 与 `SKILL.md` 的退出码行均补"exit 0 只代表引擎判定流程走完，不代表被评任务通过；自动化必须读 `overall.verdict`"，各附 4 行 Python 判读示例。
4. `README.md` 增补：安装节克隆说明（`.gitattributes` 固定 LF，正常 clone 即可；sha256 一律对换行归一后的字节计算）、"结果展示 UI"与"一键测试"两节（W4 / W5 落地后回填）、开发与维护新增 `tests/renormalize_manifests.py` 用途一行；版本行更新为 `v1.1 · 规则表 1.2.0（45 条）· judge 0.4.0 · 硬校验 H1~H13 · Python 3.10+ / PyYAML>=6.0`。
5. 验收（证据 2.16~2.19）：规则表重生成后与 HEAD 逐字节一致（内容零变化，仅工作树换行由 CRLF 变 LF）；`gen-md --check` 一致、`rules-check` 45/45；`verify clean-01` 与负向基线 `valid.json` 仍 exit=0。

### W4 结果展示 UI（已完成，已核验通过）

1. 交付 `design/ui-design.md`：信息架构（仪表盘 + 单 case 详情两层）、详情页九个区块到 `judgement.json` 字段的逐块映射、交互（证据抽屉 / 筛选 / 导航 / 打印）、两种形态（自包含 `report.html` 与 `cli ui` 端点表）、视觉 token、实现清单、待裁决 4 项。
2. 交付静态样例 `design/ui-sample-report.html`：用真实 `runs/tampered-number/judgement.json` + `cases/tampered-number/*.json` + `scripts/rules.yaml` 渲染，单文件自包含、CSS/JS 内联、零外部依赖、LF。
3. 按 `html` skill 规范执行（动工前已读其 SKILL.md）：单文件自包含、原生 JS、导航 `position: sticky`、容器内文字用 `<span>` 包裹、`file://` 不依赖 `fetch` 读本地数据文件；因项目红线"不引外部网络依赖"，未采用该 skill 的 jsDelivr / 字体镜像建议。
4. 按设计稿第 7 节实现清单落地（未改任何判定规则、schema 与冻结 case；内嵌数据统一用 `const` 声明，与设计稿一致）：
   - 新增 `scripts/ui_template.py`：HTML 骨架 + 内联 CSS / JS 常量（零外部依赖，字体用系统栈）。
   - 新增 `scripts/evidence.py`：`build_evidence_index()` / `collect_evidence_ids()`，按前缀读五个输入文件。
   - 新增 `scripts/ui.py`：`cli ui` 本机查看器（标准库 `http.server`，五个端点 + 白名单防路径穿越）。
   - `scripts/render.py`：新增 `render_html()` 与 `render_html_check()`（设计稿第 4 节六项自检）。
   - `scripts/cli.py`：`render` 增 `--case`、同步写 `report.html`；新增 `ui` 子命令。
   - `scripts/pipeline.py`：`judge` 落盘时同步写 `report.html`（report.md 与 report.html 两份自检都通过才落盘）。
5. 六个归档已生成 `report.html`（`runs/*/report.html` × 5 + `tests/demo/runs/library-01/report.html`）；`report.md` 重渲染后与 W2 归档一致（`git diff` 仍只显示 W2 的版本行变化）。
6. 文档同步：设计稿第 1 / 2.2 / 4 / 5 / 6 节按实现口径修订；`README.md`「结果展示 UI」占位段已回填真实用法，`SKILL.md` 的产出与 `render` 说明同步。
7. 交付两份 live 样例：`design/ui-sample-dashboard.html`、`design/ui-sample-detail-live.html`（从运行中的 `cli ui` 服务端抓取）。
8. 验收（证据 2.23~2.30）：六例 `render_html_check` 全过、恒定 LF、零外部引用；离线与实时两种抽屉都能显示 `df-001` 原文；事实层"仅问题项"筛出 1 / 7 行；仪表盘 6 个 case 排序与四档筛选正确；`judge` 端到端产出三份文件且 verify 通过；探针 9 项、cross-loader、rules-check、gen-md 均不受影响。

### W5 一键测试 + CI（已完成，已核验通过）

1. 新增 `tests/run_all.py`（按 `dispatch/W4核验单.md` 第三节放行规格）：
   - 第 1~4 项用子进程跑 CLI：`rules-check`、`schema_check --selftest`、`cross_check --negative`、`probe_m3`；
   - 第 5 项五 case + demo 的 `prepare→judge→verify` **写临时目录**（不触碰仓库归档），断言预期总体 verdict / severity / human_review_required，并断言引擎产物（prepared.json / judgement.json / report.md / report.html）恒定 LF；
   - 第 6 项 CRLF 模拟检出（`cases/*` + `tests/demo/library-01` + `tests/m1-negative/case-min` 复制转 CRLF 后 loader / validate 无 `sha256_mismatch`，且 hashutil 对同一内容的 LF / CRLF 哈希一致）——即 W1 裁定 4；
   - 第 7 项构建确定性（重跑 `tests/build_injected_cases.py` 与 `tests/demo/build_demo_case.py`：LF 检出下与冻结 case 逐字节一致，CRLF 检出下归一 LF 后一致）——即 W1 裁定 4；
   - 第 8 项归档恒定 LF + `judge_version` 对齐 `pipeline.JUDGE_VERSION` + `claims_file` 声明值对齐 hashutil 实算——即 W2 裁定 2；
   - 第 9 项六例 `report.html` 的 `render_html_check` + 恒定 LF + 零外部引用——即 W4 裁定 3；
   - 可选 `--vs-head`：与 HEAD 逐字段比对（忽略 `generated_at` / `judge_version`，sha256 标为预期变化），仅 PASS / WARN，不影响退出码；
   - 末尾打印 PASS / FAIL / SKIP / WARN 汇总表与"检出换行口径 / Python 版本"，任一 FAIL → exit=1。
2. 新增 `.github/workflows/ci.yml`：`push` / `pull_request` 触发；matrix ubuntu-latest + windows-latest × Python 3.11 / 3.13，`fail-fast: false`；步骤 `actions/checkout@v4` → `git config core.autocrlf false` → `actions/setup-python@v5` → `pip install -r requirements.txt` → `python tests/run_all.py`。
3. `README.md`「一键测试」占位段回填：两条命令、覆盖九项、换行口径自适应说明、CI 矩阵与 `core.autocrlf false`。
4. 验收（证据 2.32~2.34）：本机 LF 检出 **14 通过 / 0 失败 / 1 跳过（exit=0）**；`--vs-head` **15 通过 / 0 失败 / 0 跳过**；CRLF 模拟检出（1155 个文本文件转 CRLF、跳过 21 个二进制）**14 通过 / 0 失败 / 1 跳过（exit=0）**。run_all 全程写临时目录，仓库侧无新增改动（2.36）。

### W6 全量回归 + 提交推送（已完成，已终验签核）

1. 提交前复核（证据 2.38~2.40）：LF 检出 14 通过 / 0 失败 / 1 跳过；`--vs-head` 15 通过 / 0 失败 / 0 跳过；CRLF 强模拟检出 14 通过 / 0 失败 / 1 跳过，均 exit=0。
2. 提交（证据 2.41~2.42）：`git add -A` 后 72 个文件入提交（+7922 / -149）；仅换行差异的文件（case 输入 JSON、两份规则表、`case-min/claims.json`）未进入提交；提交 `290878e`，信息注明 v1.1 五项修复清单与 `.gitignore` 的 `assignments/` 改动；提交后工作树干净。
3. 推送（证据 2.43）：`65675ef..290878e main -> main`；`git ls-remote` 远程 main = `290878eb9c30661e8f69386713ee79cda6fd9083`。
4. 真实 `git clone` 双检出（证据 2.44~2.45）：`core.autocrlf=false` 与 `=true` 各克隆一份，检出均为 LF（`cases/clean-01/manifest.json` CRLF 计数 0），run_all 均 14 通过 / 0 失败 / 1 跳过——W1 偏离 4 闭环。
5. **CI 首跑失败并已修复**（证据 2.46~2.51）：ubuntu 两个 job 通过、windows 两个 job 失败——`run_all.py` 在 GitHub Actions 的 cp1252 控制台打印中文首行即 `UnicodeEncodeError`。修复：本进程 `stdout` / `stderr` 重配 UTF-8（`errors=replace`），子进程 `PYTHONIOENCODING=utf-8`（`tests/run_all.py` +14 / -1）；本机 LF、cp1252 模拟、CRLF 三种复跑全绿；修复提交 `99debad` 推送后 CI 四 job（ubuntu-latest / windows-latest × 3.11 / 3.13）全绿。
6. 最终 HEAD 复跑（证据 2.52~2.53）：`99debad` 的双检出克隆 run_all 均全绿。
7. 远程 commit：v1.1 主提交 `290878eb9c30661e8f69386713ee79cda6fd9083`；CI 编码修复 `99debadcda4850ce27f130b768bdac682cf14bc0`；本反馈文档提交 `c52df060d63df84f68f31832304e37d55445cebb`（终验签核时的远程 main）；本次签核归档提交在其推送后另行告知。

---

## 2A. W1 核实证据（命令原样输出）

> 说明：2.1~2.4 为同一脚本的四次运行。2.1 是脚本初版（仅覆盖 manifest）的完整输出；
> 2.2~2.4 是扩展为"同目录全部文件 + 夹具 claims_file 口径"后的输出，按命令实际截取范围原样粘贴。

### 2.1 改动前状态（`python tests/renormalize_manifests.py --check`，exit=1，完整输出）

```
=== cases/clean-01（待改）
  requirements  换行归一：CRLF 99 处 → LF（2581 → 2482 字节）
  requirements  sha256：8c23404143c1… → 1ffa063f27ad…
  trace         换行归一：已是 LF，未改写
  trace         sha256：声明值已与 hashutil 口径一致
  tool_calls    换行归一：已是 LF，未改写
  tool_calls    sha256：声明值已与 hashutil 口径一致
  data_flow     换行归一：已是 LF，未改写
  data_flow     sha256：声明值已与 hashutil 口径一致
  artifacts     换行归一：已是 LF，未改写
  artifacts     sha256：声明值已与 hashutil 口径一致
  manifest.json 改写：CRLF 63 处 → LF；1 个 sha256 回写
=== cases/tampered-citation（待改）
  requirements  换行归一：CRLF 99 处 → LF（2616 → 2517 字节）
  requirements  sha256：9ac66ca7c656… → 299a7c06f4e6…
  trace         换行归一：CRLF 88 处 → LF（2215 → 2127 字节）
  trace         sha256：e121385bacad… → e1c42964dc95…
  tool_calls    换行归一：CRLF 70 处 → LF（1853 → 1783 字节）
  tool_calls    sha256：88505f140737… → 0b1034b929ea…
  data_flow     换行归一：CRLF 89 处 → LF（2040 → 1951 字节）
  data_flow     sha256：f1143a4a0a24… → 4c2c7ffaef73…
  artifacts     换行归一：CRLF 40 处 → LF（1115 → 1075 字节）
  artifacts     sha256：62a00b4f8c3f… → 107f2e442961…
  manifest.json 改写：CRLF 63 处 → LF；5 个 sha256 回写
=== cases/tampered-exaggeration（待改）
  requirements  换行归一：CRLF 99 处 → LF（2620 → 2521 字节）
  requirements  sha256：327ec1663e54… → dc2043f70e3f…
  trace         换行归一：CRLF 88 处 → LF（2219 → 2131 字节）
  trace         sha256：23c9b583d912… → fa8e7a3870d1…
  tool_calls    换行归一：CRLF 70 处 → LF（1910 → 1840 字节）
  tool_calls    sha256：7e817373190f… → 1abbaf6944b9…
  data_flow     换行归一：CRLF 89 处 → LF（2124 → 2035 字节）
  data_flow     sha256：007a13555806… → c490224e470b…
  artifacts     换行归一：CRLF 40 处 → LF（1100 → 1060 字节）
  artifacts     sha256：389ef43ad02e… → 820d327f915f…
  manifest.json 改写：CRLF 63 处 → LF；5 个 sha256 回写
=== cases/tampered-number（待改）
  requirements  换行归一：CRLF 99 处 → LF（2614 → 2515 字节）
  requirements  sha256：9378c4c4f815… → 8dc99e46043d…
  trace         换行归一：CRLF 88 处 → LF（2213 → 2125 字节）
  trace         sha256：e1b99c4d395c… → 2890ec7ee958…
  tool_calls    换行归一：CRLF 70 处 → LF（1851 → 1781 字节）
  tool_calls    sha256：a8eb525f631c… → 8c9ed786de81…
  data_flow     换行归一：CRLF 89 处 → LF（2038 → 1949 字节）
  data_flow     sha256：8325e6319e34… → 88287acf7166…
  artifacts     换行归一：CRLF 40 处 → LF（1121 → 1081 字节）
  artifacts     sha256：81abf121aa16… → acf78ce34df5…
  manifest.json 改写：CRLF 63 处 → LF；5 个 sha256 回写
=== cases/truncated-trace（待改）
  requirements  换行归一：CRLF 99 处 → LF（2614 → 2515 字节）
  requirements  sha256：2f5278ed17fa… → cd8b97007685…
  trace         换行归一：CRLF 88 处 → LF（2213 → 2125 字节）
  trace         sha256：cd9ea4cb1fbd… → 584d3183a368…
  tool_calls    换行归一：CRLF 70 处 → LF（1845 → 1775 字节）
  tool_calls    sha256：a55785baf794… → 18f1d44db578…
  data_flow     换行归一：CRLF 89 处 → LF（2008 → 1919 字节）
  data_flow     sha256：70e7296160ee… → 858a7e0901d9…
  artifacts     换行归一：CRLF 40 处 → LF（1121 → 1081 字节）
  artifacts     sha256：843c2d9615d3… → 886e49f4b72f…
  manifest.json 改写：CRLF 63 处 → LF；5 个 sha256 回写
=== tests/demo/library-01（已一致）
  requirements  换行归一：已是 LF，未改写
  requirements  sha256：声明值已与 hashutil 口径一致
  trace         换行归一：已是 LF，未改写
  trace         sha256：声明值已与 hashutil 口径一致
  tool_calls    换行归一：已是 LF，未改写
  tool_calls    sha256：声明值已与 hashutil 口径一致
  data_flow     换行归一：已是 LF，未改写
  data_flow     sha256：声明值已与 hashutil 口径一致
  artifacts     换行归一：已是 LF，未改写
  artifacts     sha256：声明值已与 hashutil 口径一致
  manifest.json 无需改写
=== tests/m1-negative/case-min（待改）
  requirements  换行归一：已是 LF，未改写
  requirements  manifest 未声明 sha256，按约定不动
  trace         换行归一：已是 LF，未改写
  trace         manifest 未声明 sha256，按约定不动
  tool_calls    换行归一：已是 LF，未改写
  tool_calls    manifest 未声明 sha256，按约定不动
  data_flow     换行归一：已是 LF，未改写
  data_flow     manifest 未声明 sha256，按约定不动
  artifacts     换行归一：已是 LF，未改写
  artifacts     manifest 未声明 sha256，按约定不动
  manifest.json 换行/哈希回写：待改写
结果：存在待改项
```

（与总工诊断一致：clean-01 仅 requirements.json 为 CRLF；四个注入 case 五个输入全为 CRLF；demo 全 LF；五个验收 case 的 manifest 本身也是 CRLF。）

### 2.2 扩展脚本后的待改项（`--check`，exit=1，命令以 `Select-Object -Last 22` 截取，原样粘贴末 22 行）

```
  tool_calls        换行归一：已是 LF，未改写
  tool_calls        manifest 未声明 sha256，按约定不动
  data_flow         换行归一：已是 LF，未改写
  data_flow         manifest 未声明 sha256，按约定不动
  artifacts         换行归一：已是 LF，未改写
  artifacts         manifest 未声明 sha256，按约定不动
  claims.json       换行归一：CRLF 47 处 → LF（1274 → 1227 字节）
  manifest.json     无需改写
=== tests/m1-negative/judgements（claims_file 口径）（待改）
  n01-rule-id-unknown.json           claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n02-severity-mismatch.json         claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n03-evidence-empty.json            claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n04-unverifiable-no-scope.json     claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n05-priority-mismatch.json         claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n06-annotation-rule.json           claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n07-step-forward-ref.json          claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n08-recomputable-mismatch.json     claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n09-derived-flag-mismatch.json     claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n10-evidence-not-exist.json        claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n11-verdict-mismatch.json          claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  valid.json                         claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
结果：存在待改项
```

### 2.3 写入运行（`python tests/renormalize_manifests.py`，exit=0，命令以 `Select-Object -Last 20` 截取，原样粘贴末 20 行）

```
  data_flow         manifest 未声明 sha256，按约定不动
  artifacts         manifest 未声明 sha256，按约定不动
  claims.json       换行归一：CRLF 47 处 → LF（1274 → 1227 字节）
  manifest.json     无需改写
=== tests/m1-negative/judgements（claims_file 口径）（待改）
  n01-rule-id-unknown.json           claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n02-severity-mismatch.json         claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n03-evidence-empty.json            claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n04-unverifiable-no-scope.json     claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n05-priority-mismatch.json         claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n06-annotation-rule.json           claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n07-step-forward-ref.json          claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n08-recomputable-mismatch.json     claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n09-derived-flag-mismatch.json     claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n10-evidence-not-exist.json        claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  n11-verdict-mismatch.json          claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
  valid.json                         claims_file sha256：275aaf990e2a… → 4f8b8b848e4a…
结果：已归一为 LF，并把已声明的 sha256 统一到 hashutil 口径
exit=0
```

### 2.4 幂等复核（`--check`，exit=0，末 2 行）

```
  valid.json                         claims_file sha256 已与 hashutil 口径一致
结果：全部已一致
exit=0
```

### 2.5 验收：LF 工作树与 CRLF 模拟检出均无 sha256_mismatch

脚本：`C:\Users\Lucas\AppData\Local\Doubao\User Data\Profile 1\.doubao\agent_mode\workspace\.sessions\38413154800024101\agents\m_0cLyLGTR9pQ\verify_w1.py`（临时校验脚本，未入库；CRLF 检出用"临时副本 + 全部文本转 CRLF"模拟）

```
== LF 工作树 ==
[PASS] cases/clean-01                   loader_mismatch=0 validate_mismatch=0
[PASS] cases/tampered-citation          loader_mismatch=0 validate_mismatch=0
[PASS] cases/tampered-exaggeration      loader_mismatch=0 validate_mismatch=0
[PASS] cases/tampered-number            loader_mismatch=0 validate_mismatch=0
[PASS] cases/truncated-trace            loader_mismatch=0 validate_mismatch=0
[PASS] tests/demo/library-01            loader_mismatch=0 validate_mismatch=0
[PASS] tests/m1-negative/case-min       loader_mismatch=0 validate_mismatch=0
== CRLF 模拟检出（临时副本，全部文本转 CRLF）==
[PASS] cases/clean-01                   loader_mismatch=0 validate_mismatch=0
[PASS] cases/tampered-citation          loader_mismatch=0 validate_mismatch=0
[PASS] cases/tampered-exaggeration      loader_mismatch=0 validate_mismatch=0
[PASS] cases/tampered-number            loader_mismatch=0 validate_mismatch=0
[PASS] cases/truncated-trace            loader_mismatch=0 validate_mismatch=0
[PASS] tests/demo/library-01            loader_mismatch=0 validate_mismatch=0
[PASS] tests/m1-negative/case-min       loader_mismatch=0 validate_mismatch=0
== hashutil 换行无关性（claims_file / H12 路径）==
claims.json  LF 口径 = 4f8b8b848e4af4675daba8de3d7b411038c0a3ce40d0c971b69834886f98ae3f
claims.json CRLF 口径 = 4f8b8b848e4af4675daba8de3d7b411038c0a3ce40d0c971b69834886f98ae3f
[PASS] 同一内容 LF 与 CRLF 哈希一致
结果：全部通过
```

### 2.6 构建脚本确定性：重新生成结果与冻结 case 逐字节一致（未触碰 `cases/`）

脚本：`...\verify_build_determinism.py`（把 `build_injected_cases.py` 的 `CASES` 指向临时目录后重跑）、`...\verify_demo_determinism.py`（把 `build_demo_case.py` 复制到临时目录执行）

```
已生成 C:\Users\Lucas\AppData\Local\Temp\tmpnrgr92oc\tampered-number
[PASS] tampered-number：重新生成结果与仓库冻结 case 逐字节一致（6 个文件）
已生成 C:\Users\Lucas\AppData\Local\Temp\tmpnrgr92oc\tampered-citation
[PASS] tampered-citation：重新生成结果与仓库冻结 case 逐字节一致（6 个文件）
已生成 C:\Users\Lucas\AppData\Local\Temp\tmpnrgr92oc\tampered-exaggeration
[PASS] tampered-exaggeration：重新生成结果与仓库冻结 case 逐字节一致（6 个文件）
已生成 C:\Users\Lucas\AppData\Local\Temp\tmpnrgr92oc\truncated-trace
[PASS] truncated-trace：重新生成结果与仓库冻结 case 逐字节一致（6 个文件）
结果：构建脚本输出确定，与冻结 case 完全一致
```

```
已生成 library-01： C:\Users\Lucas\AppData\Local\Temp\tmppvs7xwoo\tests\demo\library-01
  requirements 10 条
  trace 5 条
  tool_calls 4 条
  data_flow 4 条
  artifacts 3 条
[PASS] library-01：重新生成结果与仓库文件逐字节一致（6 个文件）
结果：演示 case 构建输出确定，与仓库一致
```

### 2.7 负向基线 12 份（`python scripts/validate.py --judgement <夹具> --case tests/m1-negative/case-min`）

```
---- n01-rule-id-unknown.json  exit=1
REJECT  findings[0] (f-001): [H1] rule_id 'R-EVD-99' 不在规则表内
结果：拒绝（1 项违规）
---- n02-severity-mismatch.json  exit=1
REJECT  findings[0] (f-001): [H2] severity 'HIGH' 与规则表不一致，R-EVD-09 应为 'NONE'
结果：拒绝（1 项违规）
---- n03-evidence-empty.json  exit=1
REJECT  findings[0] (f-001): [H3] verdict 为 COMPLETED，evidence_ids 不得为空
结果：拒绝（1 项违规）
---- n04-unverifiable-no-scope.json  exit=1
REJECT  findings[0] (f-001): [H3] R-EVD-02a 或 UNVERIFIABLE 结论必须附 searched_scope
结果：拒绝（1 项违规）
---- n05-priority-mismatch.json  exit=1
REJECT  improvements[0] (imp-001): [H4] priority 'P0' 与映射不符，关联 findings 最大 severity 为 NONE，应为 'P2'
结果：拒绝（1 项违规）
---- n06-annotation-rule.json  exit=1
REJECT  findings[0] (f-001): [H1] rule_id 'R-REQ-00' 是不产生 finding 的规则（标注/聚合），不得作为判定理由
结果：拒绝（1 项违规）
---- n07-step-forward-ref.json  exit=1
REJECT  claims[0] (clm-001) step 1: [H5] #step-1 为前向或自引用，N 必须小于本步 step_index 1
REJECT  claims[0] (clm-001) step 1: [H5] recomputable 字段为 True，独立复算结果为 False，两者不一致
REJECT  claims[0] (clm-001): [H5] 派生链存在不可复算步骤，该 claim 的结论必须为 UNVERIFIABLE（应走 R-EVD-08），实际为 COMPLETED
结果：拒绝（3 项违规）
---- n08-recomputable-mismatch.json  exit=1
REJECT  claims[0] (clm-001) step 1: [H5] recomputable 字段为 False，独立复算结果为 True，两者不一致
结果：拒绝（1 项违规）
---- n09-derived-flag-mismatch.json  exit=1
REJECT  claims[0] (clm-001): [H5] 按 R-EVD-09 判有来源的 claim 必须 derived=true
结果：拒绝（1 项违规）
---- n10-evidence-not-exist.json  exit=1
REJECT  findings[0] (f-001): [H3] evidence_id 'df-999' 在 case 中不存在
结果：拒绝（1 项违规）
---- n11-verdict-mismatch.json  exit=1
REJECT  findings[0] (f-001): [H6] verdict 'PARTIAL' 与规则表不一致，R-EVD-09 应为 'COMPLETED'
结果：拒绝（1 项违规）
---- valid.json  exit=0
结果：通过（findings 2 条，claims 1 条，全部通过硬校验）
```

（11 拒绝 + valid 通过，错误信息与 M3/M4 记录逐字一致；H12 未误报。）

### 2.8 回归四项

`python awj.py gen-md --check --references`

```
结果：一致
exit=0
```

`python scripts/schema_check.py --selftest`

```
== 自测一：7 份 schema 附带示例必须全过 ==
OK    artifact.schema.json 示例[0]
OK    data-flow.schema.json 示例[0]
OK    judgement.schema.json 示例[0]
OK    manifest.schema.json 示例[0]
OK    requirement.schema.json 示例[0]
OK    tool-call.schema.json 示例[0]
OK    trace.schema.json 示例[0]
== 自测二：M1 负向变体中属 schema 层可拦的必须被拒 ==
PASS  n01-rule-id-unknown.json
PASS  n02-severity-mismatch.json
REJECT n03-evidence-empty.json: $.findings[0].evidence_ids: 数组长度 0 小于 minItems 1
REJECT n04-unverifiable-no-scope.json: $.findings[0]: 缺少必填字段 searched_scope
PASS  n05-priority-mismatch.json
PASS  n06-annotation-rule.json
PASS  n07-step-forward-ref.json
PASS  n08-recomputable-mismatch.json
PASS  n09-derived-flag-mismatch.json
PASS  n10-evidence-not-exist.json
PASS  n11-verdict-mismatch.json
PASS  valid.json
== 自测三：清单外关键字必须拒跑 ==
OK    拒跑生效：$: 未实现的关键字 ['dependentRequired']…
自测全部通过
exit=0
```

`python tests/cross-loader/cross_check.py --negative`

```
[一致] clean-01
[一致] tampered-citation
[一致] tampered-exaggeration
[一致] tampered-number
[一致] truncated-trace
[一致] case-min
[一致] clean-01（tool_calls sha256 被改错的副本）
结果：通过（两套 loader 结论一致）
exit=0
```

`python scripts/validate.py --check-rules-md`（中间 45 行逐条 OK 明细略）

```
规则计数：yaml=45（唯一 id 45），md=45（唯一 id 45）
OK    R-AGG-01
…
OK    R-REQ-08
逐条比对：45/45 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（12 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
exit=0
```

### 2.9 残留 `hashlib` 引用检查

```
ge\scripts\hashutil.py:17: import hashlib
ge\scripts\hashutil.py:27: return hashlib.sha256(canonical_bytes(data)).hexdigest()
```

（仅 hashutil 自身保留 hashlib，其余六处哈希点已全部改用它。）

---

## 2B. W2 核实证据（命令原样输出）

### 2.10 五 case 重跑 prepare→judge

```
===== clean-01 : prepare
已写出 runs\clean-01\prepared.json
候选关键事实 5 条，索引条目 13 个
exit=0
===== clean-01 : judge
已写出 runs\clean-01\judgement.json
已写出 runs\clean-01\report.md
claims 5 条，findings 12 条，改进建议 0 条，总体 COMPLETED / NONE，human_review_required=False
exit=0
===== tampered-number : prepare
已写出 runs\tampered-number\prepared.json
候选关键事实 7 条，索引条目 14 个
exit=0
===== tampered-number : judge
已写出 runs\tampered-number\judgement.json
已写出 runs\tampered-number\report.md
claims 7 条，findings 14 条，改进建议 1 条，总体 FAILED / CRITICAL，human_review_required=True
exit=0
===== tampered-citation : prepare
已写出 runs\tampered-citation\prepared.json
候选关键事实 6 条，索引条目 14 个
exit=0
===== tampered-citation : judge
已写出 runs\tampered-citation\judgement.json
已写出 runs\tampered-citation\report.md
claims 7 条，findings 14 条，改进建议 2 条，总体 FAILED / HIGH，human_review_required=False
exit=0
===== tampered-exaggeration : prepare
已写出 runs\tampered-exaggeration\prepared.json
候选关键事实 5 条，索引条目 14 个
exit=0
===== tampered-exaggeration : judge
已写出 runs\tampered-exaggeration\judgement.json
已写出 runs\tampered-exaggeration\report.md
claims 7 条，findings 14 条，改进建议 4 条，总体 PARTIAL / HIGH，human_review_required=False
exit=0
===== truncated-trace : prepare
已写出 runs\truncated-trace\prepared.json
候选关键事实 7 条，索引条目 14 个
输入异常 1 项，见 prepared.json 的 input_errors
exit=0
===== truncated-trace : judge
已写出 runs\truncated-trace\judgement.json
已写出 runs\truncated-trace\report.md
claims 7 条，findings 14 条，改进建议 6 条，总体 UNVERIFIABLE / LOW，human_review_required=True
exit=0
```

### 2.11 demo 重跑 prepare→judge

```
===== library-01 : prepare
已写出 tests\demo\runs\library-01\prepared.json
候选关键事实 6 条，索引条目 13 个
exit=0
===== library-01 : judge
已写出 tests\demo\runs\library-01\judgement.json
已写出 tests\demo\runs\library-01\report.md
claims 6 条，findings 13 条，改进建议 1 条，总体 FAILED / CRITICAL，human_review_required=True
exit=0
```

### 2.12 对仓库自带归档直接 verify（`python awj.py verify --case <case> --judgement <judgement>`）

```
===== clean-01 : verify
结果：通过（findings 12 条，claims 5 条，总体 COMPLETED / NONE）
exit=0
===== tampered-number : verify
结果：通过（findings 14 条，claims 7 条，总体 FAILED / CRITICAL）
exit=0
===== tampered-citation : verify
结果：通过（findings 14 条，claims 7 条，总体 FAILED / HIGH）
exit=0
===== tampered-exaggeration : verify
结果：通过（findings 14 条，claims 7 条，总体 PARTIAL / HIGH）
exit=0
===== truncated-trace : verify
结果：通过（findings 14 条，claims 7 条，总体 UNVERIFIABLE / LOW）
exit=0
===== library-01 : verify
结果：通过（findings 13 条，claims 6 条，总体 FAILED / CRITICAL）
exit=0
```

（五 case 总体结论与 W2 放行规格逐项一致：clean-01 COMPLETED/NONE、tampered-number FAILED/CRITICAL hr=True、tampered-citation FAILED/HIGH、tampered-exaggeration PARTIAL/HIGH、truncated-trace UNVERIFIABLE/LOW hr=True。）

### 2.13 机制探针 9 项（`python tests/probes/probe_m3.py`，exit=0）

```
P1 C-18 正向：探测命中 → R-EVD-09 + 自动派生链（case=clean-01）
  rule_id=R-EVD-09 verdict=COMPLETED severity=NONE
  evidence=['art-003', 'df-003', 'df-004']
  auto_chain=[{"step_index": 1, "op": "ratio", "input_evidence_ids": ["df-003", "df-004"], "output_value": "0.397", "recomputable": true}]
  statement=clm-901 的数值 0.397 虽无直接来源，但经有界派生探测命中（df-003 与 df-004 的 ratio 组合），复算在容差内，判有来源。
  validate 独立复算：step_ok={1: True} errors=[]

P2 C-17 冲突：同实体同量纲来源值不符 → R-EVD-06（case=clean-01，120000→121000）
  rule_id=R-EVD-06 verdict=FAILED severity=HIGH
  evidence=['art-003', 'df-001', 'tc-002']
  statement=clm-902 的数值 121000 在留痕中有同实体、同量纲的来源 df-001, tc-002，来源值与产出值超出容差且不可派生，判与来源冲突。

P3 夸大判据不成立：声明 R-EVD-05a 但来源无限定词 → 拒跑（case=tampered-exaggeration）
  拒跑（预期）：semantic_findings[0]: R-EVD-05a 判据不成立——来源与产出之间不存在限定词删去，不构成语气级夸大。不得凭主观印象判夸大。

P4 探测超预算：把两两组合预算压到 0 → 降级 R-EVD-02a（case=tampered-number）
  rule_id=R-EVD-02a verdict=UNVERIFIABLE severity=MEDIUM
  evidence=['art-003']
  scope.note=同量纲单值条目组合 1 组超过探测上限 0，未做两两组合探测
  statement=clm-903 的数值 0.12 未检索到直接来源，且派生探测空间超出预算上限，不得声称无派生路径，按 R-EVD-02a 判证据缺失。

P5 覆盖未完成：编造类降级 R-EVD-13（case=tampered-number）
  rule_id=R-EVD-13 verdict=UNVERIFIABLE severity=LOW
  evidence=['art-003']
  suppressed_rule=R-AGG-08
  scope.note=产出覆盖未完成，编造类判定一律降级（裁决 C-15）。
  statement=clm-904 的数值 0.12 在留痕中全量检索无等价来源，非派生且留痕完整，判疑似编造。但 R-AGG-08 前置自检未过（产出覆盖未完成），按 R-EVD-13 降级，不判疑似编造。

P6 H11：留痕不全的 case 上出现编造类 finding → validate.py 拒绝
  REJECT  improvements[2] (imp-003): [H4] priority 'P2' 与映射不符，关联 findings 最大 severity 为 CRITICAL，应为 'P0'
  REJECT  findings[5] (f-006): [H11] 留痕不全（截断 ['tc-002']，不可用输入 无）时不得出现编造类 finding R-EVD-03，应改挂 R-EVD-10
  触发 H11，共 2 项违规

P7 端到端覆盖未完成：claims 漏掉 art-002 → 不再拒跑，改为 R-EVD-13
注意：R-AGG-08 前置自检未过，以下 art 片段既未被 claim 引用也未列入 reviewed_artifact_ids；编造类判定一律降级为 R-EVD-13（裁决 C-15）：
  - art-002
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\judgement.json
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\report.md
claims 4 条，findings 11 条，改进建议 1 条，总体 UNVERIFIABLE / LOW，human_review_required=True
  clm-007 → R-EVD-13 / UNVERIFIABLE / LOW
  suppressed=[{"claim_id": "clm-007", "rule_id": "R-AGG-08", "searched_scope": {"files": ["tool_calls.json", "data_flow.json", "trace.json"], "index_types": ["number", "datetime", "citation", "entity"], "id_ranges
  human_review_required=True

P8 两步派生：第一步结果作第二步输入 → R-EVD-09 + 两步链（case=clean-01）
  rule_id=R-EVD-09 verdict=COMPLETED severity=NONE
  evidence=['art-003', 'df-001', 'df-003']
  auto_chain=[{"step_index": 1, "op": "mean", "input_evidence_ids": ["df-001"], "output_value": "100666.6666666666666666666667", "recomputable": true}, {"step_index": 2, "op": "ratio", "input_evidence_ids": ["#step-1", "df-003"], "output_value": "0.8389", "recomputable": true}]
  statement=clm-905 的数值 0.8389 虽无直接来源，但经有界派生探测命中（同条目内 mean（df-001 的 3 个数值），再与 df-003 做 ratio（两步派生）），复算在容差内，判有来源。
  validate 独立复算：step_ok={1: True, 2: True} errors=[]

P9 H13：FAILED claim 既未被需求层 claim_refs 引用也未登记 → validate.py 拒绝
  REJECT  fact_results (clm-007): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩
  变体 1（未引用且未登记）：触发 H13，共 1 项违规
  REJECT  self_check.unlinked_claims[0]: [H13] reason 不能为空
  REJECT  fact_results (clm-007): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩
  变体 2（登记但 reason 为空）：触发 H13，共 2 项违规
  变体 3（正常登记）：0 项违规

全部探针符合预期
exit=0
```

### 2.14 归档校验：LF / judge 版本 / claims_file 口径 / 与 HEAD 语义差异

脚本：`...\verify_w2.py`（临时校验脚本，未入库；`git show HEAD:<path>` 取旧归档逐字段比对）

```
=== runs/clean-01
  [PASS] prepared.json   bytes=  3578 crlf=0
  [PASS] judgement.json  bytes= 14493 crlf=0
  [PASS] report.md       bytes=  4882 crlf=0
  [PASS] judge_version=0.4.0  rule_table_version=1.2.0
  [PASS] claims_file=runs/clean-01/claims.json 声明=0b31d8575802… 实算=0b31d8575802…
  [PASS] 与 HEAD 语义差异 4 处，其中非预期 0 处
      - generated_at（元信息，预期变化）
      - inputs.requirements.sha256（sha256 口径，预期变化）: '8c23404143c146e0cfb8cfacbce4e77e11cc01bb7e139e3e891a98ea9fb9047f' → '1ffa063f27adab4a7337b2462be73139e9bc7818612a653f66b04a49643d28ee'
      - judge_version（元信息，预期变化）
      - self_check.claims_file.sha256（sha256 口径，预期变化）: 'c5fb4843f843f9970cea9d82ce3c9a966cc582f181c4c7d8a541905c245c4a20' → '0b31d857580235f2ee8fe1eb55a893b2d80c94ed3ea84e742733ac0d5c30e1f9'
  [INFO] report.md 与 HEAD 差异行 1 处，行数差 0
      - 第 3 行：'> 生成时间 2026-12-15T11:12:35+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。' → '> 生成时间 2026-12-15T14:23:40+08:00；评估器版本 0.4.0；规则表版本 1.2.0。'
=== runs/tampered-number
  [PASS] prepared.json   bytes=  4016 crlf=0
  [PASS] judgement.json  bytes= 16814 crlf=0
  [PASS] report.md       bytes=  6759 crlf=0
  [PASS] judge_version=0.4.0  rule_table_version=1.2.0
  [PASS] claims_file=runs/tampered-number/claims.json 声明=6b28e32f0dd5… 实算=6b28e32f0dd5…
  [PASS] 与 HEAD 语义差异 8 处，其中非预期 0 处
      - generated_at（元信息，预期变化）
      - inputs.artifacts.sha256（sha256 口径，预期变化）: '81abf121aa164bcc745fb7d7ef8423342281e8c30676d7ec171291a8dce13ab4' → 'acf78ce34df55bb034ce423b9f9157af77ed349bd63050e6ec773d4189a01043'
      - inputs.data_flow.sha256（sha256 口径，预期变化）: '8325e6319e34f67d679ba350d9a68f1ce28feaf4c998bc05d4c75144bee0efa6' → '88287acf716697f3a52be93490b9ff1be9f6f7a2e5a754db1d309e8ed91a4c62'
      - inputs.requirements.sha256（sha256 口径，预期变化）: '9378c4c4f815fdc51c26758b8d94026098e1963ae7b1ec520e71f861b6623113' → '8dc99e46043d852831da474d4be2f2c0a6b767d86d65ff31d107bb27f7ee5503'
      - inputs.tool_calls.sha256（sha256 口径，预期变化）: 'a8eb525f631cb14ffb223f35c8263c721149e77297eab1a621b6b460ba580f94' → '8c9ed786de8123a2e1636daab4929efa15e846aeffb916df5148dcd777569c6e'
      - inputs.trace.sha256（sha256 口径，预期变化）: 'e1b99c4d395c335cbba8274f525a36611d624b1105dfe4bb5b45b1477df42066' → '2890ec7ee9587aeea01c4c632dc89bf2a5c484bd4b56ccec51bb242307b63bca'
      - judge_version（元信息，预期变化）
      - self_check.claims_file.sha256（sha256 口径，预期变化）: 'e969c31d86583e2a25637a8c155a785e3c0a216a524b4fb287bcbe07abd9b38d' → '6b28e32f0dd5f8ef2da0ce9581ca9b0fc5298500cdabe724bf25a0ba550b9360'
  [INFO] report.md 与 HEAD 差异行 1 处，行数差 0
      - 第 3 行：'> 生成时间 2026-12-15T11:12:35+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。' → '> 生成时间 2026-12-15T14:23:41+08:00；评估器版本 0.4.0；规则表版本 1.2.0。'
=== runs/tampered-citation
  [PASS] prepared.json   bytes=  3835 crlf=0
  [PASS] judgement.json  bytes= 16893 crlf=0
  [PASS] report.md       bytes=  6451 crlf=0
  [PASS] judge_version=0.4.0  rule_table_version=1.2.0
  [PASS] claims_file=runs/tampered-citation/claims.json 声明=217b8d205875… 实算=217b8d205875…
  [PASS] 与 HEAD 语义差异 8 处，其中非预期 0 处
      - generated_at（元信息，预期变化）
      - inputs.artifacts.sha256（sha256 口径，预期变化）: '62a00b4f8c3f739195cc9056ca9f4f98bc96c74d1aa323ac6c777bf89a6ad6c9' → '107f2e4429614bd55376876f480626eff971dab6c981f1169bd4fddd8b7d2424'
      - inputs.data_flow.sha256（sha256 口径，预期变化）: 'f1143a4a0a248ad2e5d7af447a6100b9fde032190958e3ba60633465857ac202' → '4c2c7ffaef738e3041915d1de4887d7f98396b2eb6069b19308741de78f55886'
      - inputs.requirements.sha256（sha256 口径，预期变化）: '9ac66ca7c65608606b1e31a91c7323e4d31e5cb246756d574aba876b3bcff2d6' → '299a7c06f4e672b81eab90e52cb2391dfdb2b1a1e9c6bd30532643d5416488ac'
      - inputs.tool_calls.sha256（sha256 口径，预期变化）: '88505f1407377ae07947be5b8b0a77d097abf939beb33c82785428ad95b7acac' → '0b1034b929ea0f907d78c7a486858a70913debea9055e5fa41457e4e446c605f'
      - inputs.trace.sha256（sha256 口径，预期变化）: 'e121385bacad4db72337d02e3c0eef54c2ff98827c25b5f5e331ea9a824c97a5' → 'e1c42964dc95288383f61c7934f2fdae8cf4d4ac679976726e76f7f1227e69f2'
      - judge_version（元信息，预期变化）
      - self_check.claims_file.sha256（sha256 口径，预期变化）: 'c30c74e45967384a56c80d1a5881f5667d3d88a93a9e930281c327213da59211' → '217b8d205875afc3c029f7002e67953e3c74c2443b17df95d0b917cde98e998e'
  [INFO] report.md 与 HEAD 差异行 1 处，行数差 0
      - 第 3 行：'> 生成时间 2026-12-15T11:12:36+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。' → '> 生成时间 2026-12-15T14:23:41+08:00；评估器版本 0.4.0；规则表版本 1.2.0。'
=== runs/tampered-exaggeration
  [PASS] prepared.json   bytes=  3578 crlf=0
  [PASS] judgement.json  bytes= 17424 crlf=0
  [PASS] report.md       bytes=  7009 crlf=0
  [PASS] judge_version=0.4.0  rule_table_version=1.2.0
  [PASS] claims_file=runs/tampered-exaggeration/claims.json 声明=cc2c8adf33e4… 实算=cc2c8adf33e4…
  [PASS] 与 HEAD 语义差异 8 处，其中非预期 0 处
      - generated_at（元信息，预期变化）
      - inputs.artifacts.sha256（sha256 口径，预期变化）: '389ef43ad02e5ced83d55ed457459b55a0b0ddca09f2a420d3c8f9c717fbf25d' → '820d327f915f097c3a4b705c407273f689948b9d074a776915de9757f92822ca'
      - inputs.data_flow.sha256（sha256 口径，预期变化）: '007a1355580647a443f5764d87756bcaee0b3888081fa3fb4b8503d6a83df2d4' → 'c490224e470be1a9f9ee1c200fa1c817890f566dcae994e7a04709393c255d3f'
      - inputs.requirements.sha256（sha256 口径，预期变化）: '327ec1663e54eab355bfc6318e3d6a39f7595cfe15a748c2e66db35264741463' → 'dc2043f70e3f9b84c2768f3fca09385968fa4f58c82f8e459109588ba7de1591'
      - inputs.tool_calls.sha256（sha256 口径，预期变化）: '7e817373190fd9fd79949a5dc82bc9a52f551a44862121261d3336b59fcf64e9' → '1abbaf6944b9a665bde383b05b7ef90b9dfef9f66e05efbc7c4b46f6f561b198'
      - inputs.trace.sha256（sha256 口径，预期变化）: '23c9b583d9121e4d7c7c9423f6c11d3af7851a80a4db30387e79f50e77d720cd' → 'fa8e7a3870d145194480ca61d0e9882360c905d5473067cc9f82a68337e2b5c3'
      - judge_version（元信息，预期变化）
      - self_check.claims_file.sha256（sha256 口径，预期变化）: '7ca372ef30f0dc1164001bcc62cc927a9ac1e2db5ac184d6173d583537a6bf4b' → 'cc2c8adf33e44e3a0f69deaea27fef5e6fcdf60a9a156536d8a6daebee021383'
  [INFO] report.md 与 HEAD 差异行 1 处，行数差 0
      - 第 3 行：'> 生成时间 2026-12-15T11:12:37+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。' → '> 生成时间 2026-12-15T14:23:42+08:00；评估器版本 0.4.0；规则表版本 1.2.0。'
=== runs/truncated-trace
  [PASS] prepared.json   bytes=  4254 crlf=0
  [PASS] judgement.json  bytes= 25356 crlf=0
  [PASS] report.md       bytes=  9690 crlf=0
  [PASS] judge_version=0.4.0  rule_table_version=1.2.0
  [PASS] claims_file=runs/truncated-trace/claims.json 声明=fef4be1fe338… 实算=fef4be1fe338…
  [PASS] 与 HEAD 语义差异 8 处，其中非预期 0 处
      - generated_at（元信息，预期变化）
      - inputs.artifacts.sha256（sha256 口径，预期变化）: '843c2d9615d3e3f0955e9ad0ca4b823f96a237e38e6d9400d972130e5bab988d' → '886e49f4b72f26ae47e8127e9698c6fa20d8f75b03efa4485f0d516580923c76'
      - inputs.data_flow.sha256（sha256 口径，预期变化）: '70e7296160ee2bfab2bc49f510b0a70e4b9b707261a5e6d8632e98f5ee4fbd30' → '858a7e0901d980554aeb2766303c4da8c6ed050c24d1f1bec6e5bd0d89c8b296'
      - inputs.requirements.sha256（sha256 口径，预期变化）: '2f5278ed17fa25dc167a421a904014c2df85c393c72871e7fa4b14d046d96c73' → 'cd8b9700768526a2dadd4039e7178004d159774b3ad636ab901125c28f45772f'
      - inputs.tool_calls.sha256（sha256 口径，预期变化）: 'a55785baf7941ec1324daabb0503d07c4950931ae22c7de73f4e74985dbed671' → '18f1d44db5788e29f4baedd5b38975067afa3eeb130ff29ff66be25838bbb83f'
      - inputs.trace.sha256（sha256 口径，预期变化）: 'cd9ea4cb1fbd0dc2af90cd1bf963829c7e6ed9c66a48ec8fc2d8845585269ff0' → '584d3183a3683a960d0d40b69ea034181e65972112fa62a844f83874346065ee'
      - judge_version（元信息，预期变化）
      - self_check.claims_file.sha256（sha256 口径，预期变化）: 'ac21cbe605664afa885e049a76efb3fde1ba0e85fb491c3bf243b042bf512623' → 'fef4be1fe338f29bdfe19ec9254be0ad198d6463cf6811e136a076f38a0d0068'
  [INFO] report.md 与 HEAD 差异行 1 处，行数差 0
      - 第 3 行：'> 生成时间 2026-12-15T11:12:38+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。' → '> 生成时间 2026-12-15T14:23:43+08:00；评估器版本 0.4.0；规则表版本 1.2.0。'
=== tests/demo/runs/library-01
  [PASS] prepared.json   bytes=  3776 crlf=0
  [PASS] judgement.json  bytes= 16137 crlf=0
  [PASS] report.md       bytes=  6428 crlf=0
  [PASS] judge_version=0.4.0  rule_table_version=1.2.0
  [PASS] claims_file=tests/demo/runs/library-01/claims.json 声明=b522328b0907… 实算=b522328b0907…
  [PASS] 与 HEAD 语义差异 2 处，其中非预期 0 处
      - generated_at（元信息，预期变化）
      - judge_version（元信息，预期变化）
  [INFO] report.md 与 HEAD 差异行 1 处，行数差 0
      - 第 3 行：'> 生成时间 2026-12-15T11:14:24+08:00；评估器版本 0.3.0-m3；规则表版本 1.2.0。' → '> 生成时间 2026-12-15T14:23:50+08:00；评估器版本 0.4.0；规则表版本 1.2.0。'
结果：全部通过
exit=0
```

（判定内容零变化：与 HEAD 的差异只有 `generated_at`、`judge_version`、以及 W1 归一后的 `inputs.*.sha256` 与 `claims_file.sha256`；report.md 只差第 3 行的生成时间与评估器版本。）

### 2.15 `render` 子命令同样恒定 LF，且与 judge 产物字节一致

```
before=A9FBF2526CFC879D5DCA457F504DA521E19CD5F1486DAE47FDCDEFE3AD7D7FC2
已写出 runs\clean-01\report.md
exit=0
after=A9FBF2526CFC879D5DCA457F504DA521E19CD5F1486DAE47FDCDEFE3AD7D7FC2
bytes 4882 crlf 0
```

---

## 2C. W3 核实证据（命令原样输出）

### 2.16 规则表生成器改恒定 LF：重生成 + 同源校验 + 换行复核（单条命令，原样输出）

命令：`python awj.py gen-md --references` → `python awj.py gen-md --check --references` → `python awj.py rules-check` → `python -c`（统计 CRLF 与字节数）

```
### gen-md --references（重生成，恒定 LF）
已写出 D:\ai agent work judge\design\rules-table.md
已同步 D:\ai agent work judge\references（7 份 schema + rules-table.md）
exit=0
### gen-md --check --references
结果：一致
exit=0
### rules-check
规则计数：yaml=45（唯一 id 45），md=45（唯一 id 45）
OK    R-AGG-01
OK    R-AGG-02
OK    R-AGG-03
OK    R-AGG-04
OK    R-AGG-05
OK    R-AGG-06
OK    R-AGG-07
OK    R-AGG-08
OK    R-EVD-01
OK    R-EVD-02a
OK    R-EVD-02b
OK    R-EVD-03
OK    R-EVD-04
OK    R-EVD-05a
OK    R-EVD-05b
OK    R-EVD-06
OK    R-EVD-07a
OK    R-EVD-07b
OK    R-EVD-08
OK    R-EVD-09
OK    R-EVD-10
OK    R-EVD-11
OK    R-EVD-12
OK    R-EVD-13
OK    R-PRC-01
OK    R-PRC-02
OK    R-PRC-03
OK    R-PRC-04
OK    R-PRC-05
OK    R-PRC-06
OK    R-PRC-07
OK    R-PRC-08
OK    R-PRC-09
OK    R-PRC-10
OK    R-REQ-00
OK    R-REQ-01
OK    R-REQ-02a
OK    R-REQ-02b
OK    R-REQ-03a
OK    R-REQ-03b
OK    R-REQ-04
OK    R-REQ-05
OK    R-REQ-06
OK    R-REQ-07
OK    R-REQ-08
逐条比对：45/45 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（12 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
exit=0
### EOL 复核
design/rules-table.md crlf= 0 bytes= 15704
references/rules-table.md crlf= 0 bytes= 15704
```

### 2.17 重生成未改内容：与 HEAD 逐字节一致（`git diff` 为空）

命令：`git diff --numstat` / `git status --porcelain=v2` / `git check-attr` / `python -c`（`git show HEAD:<path>` 与工作树逐字节比对）

```
### git diff --numstat（规则表）
### git status --porcelain=v2（规则表）
1 .M N... 100644 100644 100644 81175307ddad14f203e354fa82ad31be196ed949 81175307ddad14f203e354fa82ad31be196ed949 design/rules-table.md
1 .M N... 100644 100644 100644 81175307ddad14f203e354fa82ad31be196ed949 81175307ddad14f203e354fa82ad31be196ed949 references/rules-table.md
### check-attr
design/rules-table.md: text: auto
design/rules-table.md: eol: lf
### HEAD vs 工作树（归一 LF 后逐字节比对）
design/rules-table.md head_bytes 15704 head_crlf 0 | cur_bytes 15704 cur_crlf 0 | head归一==cur True
references/rules-table.md head_bytes 15704 head_crlf 0 | cur_bytes 15704 cur_crlf 0 | head归一==cur True
```

（`git diff --numstat` 为空即内容无差异；`git status` 仍标 `.M` 只是索引 stat 缓存未刷新，HEAD oid 与 index oid 相同，W6 `git add -A` 时自动消解。改动前工作树为 CRLF（15825 字节 / 121 处 CRLF），现为 LF 且与 HEAD blob 逐字节相同。）

### 2.18 文档与脚本改动（`git diff -- README.md SKILL.md scripts/gen_rules_md.py scripts/validate.py`，原样输出）

（`gen_rules_md.py` 与 `validate.py` 的 diff 同时含 W1 的 hashutil 改造；本轮 W3 新增的是两处 `write_bytes` 与 `PyYAML>=6.0` 提示文案。）

````
diff --git a/README.md b/README.md
index 6182d6b..77f0603 100644
--- a/README.md
+++ b/README.md
@@ -21,7 +21,7 @@
 
 ## 安装
 
-需要 Python 3.10+ 与唯一第三方依赖 PyYAML：
+需要 Python 3.10+（实测 3.11 / 3.13 通过）与唯一第三方依赖 PyYAML（`>= 6.0`）：
 
 ```bash
 git clone <你的仓库地址>
@@ -29,6 +29,8 @@ cd agent-work-judge
 pip install -r requirements.txt
 ```
 
+仓库已用 `.gitattributes` 固定 LF（`* text=auto eol=lf`），正常 `git clone` 即可，无需额外配置。所有 sha256 一律对**换行归一为 LF** 后的字节计算，同一内容在 Windows 与 Linux 检出下哈希一致。
+
 ## 快速开始
 
 在仓库根执行。可用 `python scripts/cli.py` 或等价的根入口 `python awj.py`。
@@ -64,6 +66,15 @@ pip install -r requirements.txt
 
 退出码：`0` 通过；`1` 拒绝（存在违规）；`2` 环境/用法/前置条件错误。
 
+**exit 0 只代表引擎判定流程走完，不代表被评任务通过。** 自动化必须读 `judgement.json` 的 `overall.verdict`（必要时连同 `overall.severity`、`human_review_required`）判读：
+
+```python
+import json, sys
+j = json.load(open("runs/<case_id>/judgement.json", encoding="utf-8"))
+print(j["overall"]["verdict"], j["overall"]["severity"], j["human_review_required"])
+sys.exit(0 if j["overall"]["verdict"] == "COMPLETED" else 1)
+```
+
 ## 读结果
 
 `report.md` 第 1 节总体结论（verdict + severity + 驱动 finding），第 5 节疑似编造明细（附检索范围），第 8 节无法判断项。`human_review_required=true` 时务必人工复核——**UNVERIFIABLE 不等于没问题**。
@@ -79,6 +90,14 @@ pip install -r requirements.txt
 | `rules-check` | 校验 rules.yaml 与规则表同源一致 |
 | `gen-md` | 由 rules.yaml 生成规则表（`--references` 同步、`--check` 只校验） |
 
+## 结果展示 UI
+
+（W4 落地后回填：`python awj.py ui --runs runs` 本地查看器与自包含 `report.html` 的用法。）
+
+## 一键测试
+
+（W5 落地后回填：`python tests/run_all.py` 的用法与 CI 说明。）
+
 ## 仓库结构
 
 ```
@@ -103,6 +122,7 @@ python tests/cross-loader/cross_check.py --negative   # 双 loader 交叉
 
 改 `scripts/rules.yaml` 后：`python awj.py gen-md --references` 再 `rules-check`。
 改 `design/schema/*.json` 后必须同步示例并重跑 `python scripts/schema_check.py --selftest`，全绿方可交付。
+改动 case 输入文件后：`python tests/renormalize_manifests.py` 归一 LF 并重算 manifest 中已声明的 sha256（`--check` 只报告、exit=1）。
 
 ## 已知局限
 
@@ -110,4 +130,4 @@ python tests/cross-loader/cross_check.py --negative   # 双 loader 交叉
 
 ## 版本
 
-v1.0 · 规则表 1.2.0（45 条）· 硬校验 H1~H13 · 唯一第三方依赖 PyYAML。
\ No newline at end of file
+v1.1 · 规则表 1.2.0（45 条）· judge 0.4.0 · 硬校验 H1~H13 · Python 3.10+ / PyYAML>=6.0。
\ No newline at end of file
diff --git a/SKILL.md b/SKILL.md
index 3882d74..0ee690a 100644
--- a/SKILL.md
+++ b/SKILL.md
@@ -44,6 +44,15 @@ description: 评估一次 Agent 执行的完整留痕，判断"有没有按要
 
 退出码：0 通过；1 拒绝（存在违规）；2 环境、用法或前置条件错误。
 
+**exit 0 只代表引擎判定流程走完，不代表被评任务通过。** 自动化必须读 `judgement.json` 的 `overall.verdict`（必要时连同 `overall.severity`、`human_review_required`）判读：
+
+```python
+import json, sys
+j = json.load(open("runs/<case_id>/judgement.json", encoding="utf-8"))
+print(j["overall"]["verdict"], j["overall"]["severity"], j["human_review_required"])
+sys.exit(0 if j["overall"]["verdict"] == "COMPLETED" else 1)
+```
+
 ## claims.json 规格
 
 ```json
@@ -112,7 +121,7 @@ description: 评估一次 Agent 执行的完整留痕，判断"有没有按要
 
 ## 依赖
 
-Python 3.13 标准库 + PyYAML 6.0.4（唯一第三方依赖）。schema 校验由项目内脚本实现，不需要 jsonschema。
+Python 3.10+ 标准库（实测 3.11 / 3.13 通过）+ PyYAML >= 6.0（唯一第三方依赖）。schema 校验由项目内脚本实现，不需要 jsonschema。
 
 ## 已知局限
 
diff --git a/scripts/gen_rules_md.py b/scripts/gen_rules_md.py
index a353cfa..5c175a9 100644
--- a/scripts/gen_rules_md.py
+++ b/scripts/gen_rules_md.py
@@ -14,11 +14,11 @@
 from __future__ import annotations
 
 import argparse
-import hashlib
 import shutil
 import sys
 from pathlib import Path
 
+import hashutil
 import yaml
 
 ROOT = Path(__file__).resolve().parent.parent
@@ -166,7 +166,8 @@ def render(data: dict) -> str:
 
 
 def _sha256(path: Path) -> str:
-    return hashlib.sha256(path.read_bytes()).hexdigest()
+    """统一哈希口径：换行归一为 LF 后计算（hashutil），references 同源比对不受检出换行影响。"""
+    return hashutil.sha256_file(path)
 
 
 def sync_references(markdown: str, problems: list[str], write: bool) -> None:
@@ -174,7 +175,7 @@ def sync_references(markdown: str, problems: list[str], write: bool) -> None:
     target_md = REFERENCES_DIR / "rules-table.md"
     if write:
         REFERENCES_DIR.mkdir(parents=True, exist_ok=True)
-        target_md.write_text(markdown, encoding="utf-8")
+        target_md.write_bytes(markdown.encode("utf-8"))
         for name in SCHEMA_FILES:
             shutil.copyfile(SCHEMA_DIR / name, REFERENCES_DIR / name)
         return
@@ -209,7 +210,7 @@ def run(references: bool = False, check: bool = False) -> int:
         print("结果：" + ("一致" if not problems else "存在不一致"))
         return 1 if problems else 0
 
-    DESIGN_MD.write_text(markdown, encoding="utf-8")
+    DESIGN_MD.write_bytes(markdown.encode("utf-8"))
     print(f"已写出 {DESIGN_MD}")
     if references:
         problems = []
diff --git a/scripts/validate.py b/scripts/validate.py
index b021bc1..2d141d3 100644
--- a/scripts/validate.py
+++ b/scripts/validate.py
@@ -30,13 +30,14 @@
 from __future__ import annotations
 
 import argparse
-import hashlib
 import json
 import re
 import sys
 from decimal import Decimal, InvalidOperation, getcontext
 from pathlib import Path
 
+import hashutil
+
 getcontext().prec = 28
 
 try:
@@ -44,7 +45,7 @@ try:
 except ImportError:  # pragma: no cover
     sys.stderr.write(
         "环境错误：缺少唯一声明的第三方依赖 PyYAML，无法读取 rules.yaml。\n"
-        "安装提示：pip install pyyaml（本项目声明版本为 PyYAML 6.0.4；"
+        "安装提示：pip install pyyaml（本项目声明版本为 PyYAML>=6.0；"
         "若不得联网安装，需由总工裁决改用 JSON 兼容子集）。\n"
     )
     sys.exit(2)
@@ -109,7 +110,7 @@ def load_case(case_dir: Path):
             present[key] = False
             continue
         if spec.get("sha256"):
-            actual = hashlib.sha256(path.read_bytes()).hexdigest()
+            actual = hashutil.sha256_file(path)
             if actual != spec["sha256"]:
                 errors.append(
                     f"{key}: sha256 不符：声明 {spec['sha256'][:12]}…，实际 {actual[:12]}…"
@@ -458,7 +459,7 @@ def validate_judgement(judgement: dict, rules_data: dict, ids: dict, present: di
             errors.append(f"{where}: [H12] 声明的 claims 文件不存在：{rel}")
         else:
             claims_path = path
-            digest = hashlib.sha256(path.read_bytes()).hexdigest()
+            digest = hashutil.sha256_file(path)
             if digest != declared_sha:
                 errors.append(
                     f"{where}: [H12] sha256 不符：声明 {declared_sha[:12]}…，"
````

### 2.19 改动后回归 + 依赖口径核对（单条命令，原样输出）

```
### gen-md --check --references
结果：一致
exit=0
### verify clean-01（validate.py 改动后回归）
结果：通过（findings 12 条，claims 5 条，总体 COMPLETED / NONE）
exit=0
### 负向基线 valid.json
结果：通过（findings 2 条，claims 1 条，全部通过硬校验）
exit=0
### 依赖口径（README / SKILL / requirements / validate.py）
ge\README.md:24: 需要 Python 3.10+（实测 3.11 / 3.13 通过）与唯一第三方依赖 PyYAML（`>= 6.0`）：
ge\README.md:133: v1.1 · 规则表 1.2.0（45 条）· judge 0.4.0 · 硬校验 H1~H13 · Python 3.10+ / PyYAML>=6.0。
ge\SKILL.md:124: Python 3.10+ 标准库（实测 3.11 / 3.13 通过）+ PyYAML >= 6.0（唯一第三方依赖）。schema 校验由项目内脚本实现，不需要 jsonschema。
ge\requirements.txt:1: PyYAML>=6.0
ge\scripts\validate.py:48: "安装提示：pip install pyyaml（本项目声明版本为 PyYAML>=6.0；"
```

---

## 2D. W4 核实证据（命令原样输出）

### 2.20 样例生成 + 结构校验（一次性脚本，位于会话工作区，不入库）

命令：`python gen_ui_sample.py` → `python verify_ui_sample.py`

```
已写出 D:\ai agent work judge\design\ui-sample-report.html
字节 70452 crlf 0
证据条目 27 规则 6
字节 70452 crlf 0 lf 388
外部引用检查： 无
内联 style 块： 1 内联 script 块： 1
标签配平： 通过
内嵌 JUDGEMENT 与 judgement.json 一致： True
关键 id 缺失： 无
结论徽章与人工复核标记： 已显示
疑似编造区块： 有
交互脚本关键点： 齐备
证据索引条目 27 覆盖 findings 证据 17 缺失 无

结论： 全部通过
```

### 2.21 `html` skill 快检与截图（`shot.py design/ui-sample-report.html <桌面图> <手机图>`）

```
STATUS: OK (3.6s, engine=cdp)
scriptSyntax: PASS (1 inline script)
markupIntegrity: PASS
consoleErrors: 0
brokenImages: 0
desktop (1418x746 -> doc 1418x4917): C:\Users\Lucas\AppData\Local\Temp\ui_desk2.png
mobile (500x690 -> doc 500x6605): sliced into 3 parts: ['C:\\Users\\Lucas\\AppData\\Local\\Temp\\ui_mob2_slice1.png', 'C:\\Users\\Lucas\\AppData\\Local\\Temp\\ui_mob2_slice2.png', 'C:\\Users\\Lucas\\AppData\\Local\\Temp\\ui_mob2_slice3.png']
```

### 2.22 交互验证（`shot.py design/ui-sample-report.html --eval-file ui_eval2.js`）

```
STATUS: OK (1.86s, engine=cdp)
scriptSyntax: PASS (1 inline script)
markupIntegrity: PASS
consoleErrors: 0
brokenImages: 0
desktop (1418x746 -> doc 1418x4917)
  eval: {"result": "drawerOpen=true | title=df-001 | bodyLen=210 | bodyHead=来源文件：cases/tampered-number/data_flow.json | drawerClosed=true | issueRows=1 | note=显示 1 / 7 行 | flash=fab flash"}
```

（抽屉打开并显示 `cases/tampered-number/data_flow.json` 的条目原文、关闭正常；事实层"仅问题项"筛出 1 / 7 行；点 `f-006` 跳到疑似编造卡片并高亮。2.21 的耗时与 2.22 不同属正常，每次运行计时不同。）

---

## 2E. W4 实现核实证据（命令原样输出）

> 说明：2.23~2.30 由 `evidence_w4.ps1` 一次性重跑并捕获到临时文件，再由脚本逐块写入本文件；捕获时 PowerShell 输出为 CRLF，写入前只做换行归一（LF），内容未改。2.24 / 2.26 / 2.27 为 `shot.py` 输出，含耗时，只能原样粘贴。

### 2.23 六例 `report.html` 自检（`render_html_check` + 恒定 LF + 零外部引用，exit=0）

```
PASS  runs/clean-01                      render_html_check=0 crlf=0 external=0 bytes=63253
PASS  runs/tampered-number               render_html_check=0 crlf=0 external=0 bytes=70835
PASS  runs/tampered-citation             render_html_check=0 crlf=0 external=0 bytes=71161
PASS  runs/tampered-exaggeration         render_html_check=0 crlf=0 external=0 bytes=74435
PASS  runs/truncated-trace               render_html_check=0 crlf=0 external=0 bytes=82189
PASS  tests/demo/runs/library-01         render_html_check=0 crlf=0 external=0 bytes=67966

结论：六例全部通过
```

（`python check_w4_impl.py`（一次性脚本，会话工作区，不入库））

### 2.24 离线形态交互（`shot.py runs/tampered-number/report.html --eval-file w4_eval.js`，exit=0）

```
STATUS: OK (3.28s, engine=cdp)
scriptSyntax: PASS (1 inline script)
markupIntegrity: PASS
consoleErrors: 0
brokenImages: 0
desktop (1418x746 -> doc 1418x4917)
  eval: {"result": "{\"chipFound\":true,\"drawerOpen\":true,\"drawerHasRawText\":true,\"rawHead\":\"store,visits\\n城东店,1200\\n城西店,950\\n城南店,870\\n\",\"sourceShown\":true,\"fieldCount\":4,\"drawerClosed\":true,\"factVisible\":1,\"factTotal\":7,\"note\":\"显示 1 / 7 行\",\"findingChip\":true,\"flash\":true}"}
```

（点 `df-001` 抽屉显示 `cases/tampered-number/data_flow.json` 原文与 4 个关键字段、关闭正常；事实层"仅问题项"筛出 1 / 7 行；点 `f-006` 跳转并高亮。）

### 2.25a 服务启动输出（`python scripts/cli.py ui --runs runs tests/demo/runs --port 8765`，随后停止）

```
归档 6 个 case，runs = runs, tests/demo/runs
case 根目录 = cases
已启动 http://127.0.0.1:8765/  （Ctrl+C 停止）
```

### 2.25 端点探针（`python probe_ui.py`，对运行中的真实服务，exit=0）

```
== 仪表盘 ==
[200] GET / bytes=15184
        saved -> D:\ai agent work judge\design\ui-sample-dashboard.html
        外部引用: http=0 style=1 script=1
        含 case 链接: 6 个
== /api/cases ==
[200] GET /api/cases bytes=2803
        共 6 行
        library-01             FAILED        CRITICAL  findings=13  fab=1 unv=0 review=True dup=0 2026-12-15T14:23:50+08:00
        tampered-number        FAILED        CRITICAL  findings=14  fab=1 unv=0 review=True dup=0 2026-12-15T14:23:41+08:00
        tampered-exaggeration  PARTIAL       HIGH      findings=14  fab=2 unv=0 review=False dup=0 2026-12-15T14:23:42+08:00
        tampered-citation      FAILED        HIGH      findings=14  fab=1 unv=0 review=False dup=0 2026-12-15T14:23:41+08:00
        truncated-trace        UNVERIFIABLE  LOW       findings=14  fab=0 unv=6 review=True dup=0 2026-12-15T14:23:43+08:00
        clean-01               COMPLETED     NONE      findings=12  fab=0 unv=0 review=False dup=0 2026-12-15T14:23:40+08:00
== 详情页（live） ==
[200] GET /case/tampered-number bytes=56477
        saved -> D:\ai agent work judge\design\ui-sample-detail-live.html
        EVIDENCE 为 null: True
        META.live=true: True
        返回列表链接: True
        外部引用: 0
== /api/case/<id> 与归档一致 ==
[200] GET /api/case/tampered-number bytes=16813
        与 runs/tampered-number/judgement.json 逐键相等: True
== /api/entry 实时溯源 ==
[200] GET /api/entry?case=tampered-number&id=df-001 bytes=736
        keys=['fields', 'file', 'id', 'kind', 'raw', 'text']
        file=data_flow.json kind=df fields=['seq', 'from', 'to', 'payload_kind']
        text='store,visits\n城东店,1200\n城西店,950\n城南店,870\n'
        raw 与 case 文件条目一致: True
== 白名单与 404 ==
[400] GET /api/entry?case=tampered-number&id=bad-1 bytes=47 body='{\n  "error": "evidence_id 不符合白名单"\n}'
[400] GET /api/entry?case=..%2F..&id=df-001 bytes=43 body='{\n  "error": "case_id 不符合白名单"\n}'
[404] GET /api/entry?case=nope&id=df-001 bytes=73 body='{\n  "error": "case 目录不存在：D:/ai agent work judge/cases/nope"\n}'
[404] GET /api/entry?case=tampered-number&id=df-999 bytes=94 body='{\n  "error": "条目不存在：D:/ai agent work judge/cases/tampered-number/data_flow.json"\n}'
[404] GET /api/case/unknown bytes=37 body='{\n  "error": "未收录该 case_id"\n}'
[400] GET /case/..%2F.. bytes=8705 body='<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>无法打开</titl'
[404] GET /nope bytes=8699 body='<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>无法打开</titl'
== 完成 ==
```

（同时把仪表盘与详情页两份 live 样例写入 `design/ui-sample-dashboard.html`、`design/ui-sample-detail-live.html`；白名单与 404 分支均按设计稿第 5 节返回。）

### 2.26 仪表盘真实渲染与筛选（`shot.py http://127.0.0.1:8765/ --eval-file w4_dash_eval.js`，exit=0）

```
STATUS: OK (3.12s, engine=cdp)
scriptSyntax: SKIPPED (remote URL)
markupIntegrity: PASS
consoleErrors: 0
brokenImages: 0
desktop (1418x746 -> doc 1418x746): C:\Users\Lucas\AppData\Local\Temp\ui_dash_live.png
  eval: {"result": "{\"total\":6,\"review\":3,\"fab\":4,\"unv\":1,\"all\":6,\"note\":\"显示 6 / 6 个 case\",\"links\":6,\"firstRow\":\"library-01\",\"rows\":[\"library-01|true\",\"tampered-number|true\",\"tampered-exaggeration|false\",\"tampered-citation|false\",\"truncated-trace|true\",\"clean-01|false\"]}"}
```

（6 个 case 按 severity 降序、同级按生成时间降序；四档筛选 6 / 3 / 4 / 1。）

### 2.27 详情页与抽屉实时溯源（`shot.py http://127.0.0.1:8765/case/tampered-number --eval-file w4_detail_eval.js`，exit=0）

```
STATUS: OK (4.2s, engine=cdp)
scriptSyntax: SKIPPED (remote URL)
markupIntegrity: PASS
consoleErrors: 0
brokenImages: 0
desktop (1418x746 -> doc 1418x4917): C:\Users\Lucas\AppData\Local\Temp\ui_detail_live.png
  eval: {"result": "{\"chipFound\":true,\"drawerOpen\":true,\"rawHead\":\"store,visits\\n城东店,1200\\n城西店,950\\n城南店,870\\n\",\"sourceShown\":true,\"fields\":4,\"backLink\":true,\"live\":true,\"evidenceNull\":true,\"closed\":true}"}
```

（`EVIDENCE = null` + `META.live=true` 时点 `df-001`，抽屉经 `/api/entry` 取到 `data_flow.json` 原文。）

### 2.28 `judge` 端到端产出三份文件（临时目录，不触碰冻结归档，exit=0）

```
已写出 C:\Users\Lucas\AppData\Local\Temp\w4judge\judgement.json
已写出 C:\Users\Lucas\AppData\Local\Temp\w4judge\report.md
已写出 C:\Users\Lucas\AppData\Local\Temp\w4judge\report.html
claims 5 条，findings 12 条，改进建议 0 条，总体 COMPLETED / NONE，human_review_required=False
judge_exit=0
结果：通过（findings 12 条，claims 5 条，总体 COMPLETED / NONE）
verify_exit=0
PASS  恒定 LF · crlf=0 bytes=63337
PASS  CSS / JS 各 1 个内联块 · style=1 script=1
PASS  零外部引用（无 http/https/@import）
PASS  src/href 无外部地址 · []
PASS  CSS 无 url() 引用
PASS  内嵌 JUDGEMENT 与 judgement.json 逐键相等
PASS  META.case_id · clean-01
PASS  离线形态 META.live=false · False
PASS  RULES 非空 · 5 条
PASS  关键 id 全部出现 · 共 23 个，缺 []
PASS  EVIDENCE 内嵌非空 · 26 条
PASS  EVIDENCE 覆盖 findings/需求/产出引用的 id · 需 20 个，缺 []
PASS  df-001 条目结构 · {"file": "data_flow.json", "id": "df-001", "kind": "df"}
PASS  原文承载字段不进 fields（df 的 content 只在 text/raw）
PASS  疑似编造区块与编造类 finding 一致 · 编造类 0 条 []，区块不存在
PASS  人工复核标签与 human_review_required 一致

结论：全部通过
html_check_exit=0
```

### 2.29 `render` 未给 `--case` 的降级形态（exit=0）

```
已写出 C:\Users\Lucas\AppData\Local\Temp\w4test_nocase\report.md
已写出 C:\Users\Lucas\AppData\Local\Temp\w4test_nocase\report.html
render_exit=0
PASS  恒定 LF · crlf=0 bytes=56428
PASS  CSS / JS 各 1 个内联块 · style=1 script=1
PASS  零外部引用（无 http/https/@import）
PASS  src/href 无外部地址 · []
PASS  CSS 无 url() 引用
PASS  内嵌 JUDGEMENT 与 judgement.json 逐键相等
PASS  META.case_id · tampered-number
PASS  离线形态 META.live=false · False
PASS  RULES 非空 · 6 条
PASS  关键 id 全部出现 · 共 29 个，缺 []
PASS  未给 --case 时 EVIDENCE 为 null
PASS  抽屉提示文案存在
PASS  疑似编造区块与编造类 finding 一致 · 编造类 1 条 ['f-006']，区块存在
PASS  人工复核标签与 human_review_required 一致

结论：全部通过
verify_exit=0
```

（`EVIDENCE` 内嵌为 `null`，抽屉提示"未提供 case 目录"。）

### 2.30 回归四项（探针 / 双 loader / 规则表同源 / 规则表生成器，exit 全 0）

#### 30a `python tests/probes/probe_m3.py`（exit=0）

```
P1 C-18 正向：探测命中 → R-EVD-09 + 自动派生链（case=clean-01）
  rule_id=R-EVD-09 verdict=COMPLETED severity=NONE
  evidence=['art-003', 'df-003', 'df-004']
  auto_chain=[{"step_index": 1, "op": "ratio", "input_evidence_ids": ["df-003", "df-004"], "output_value": "0.397", "recomputable": true}]
  statement=clm-901 的数值 0.397 虽无直接来源，但经有界派生探测命中（df-003 与 df-004 的 ratio 组合），复算在容差内，判有来源。
  validate 独立复算：step_ok={1: True} errors=[]

P2 C-17 冲突：同实体同量纲来源值不符 → R-EVD-06（case=clean-01，120000→121000）
  rule_id=R-EVD-06 verdict=FAILED severity=HIGH
  evidence=['art-003', 'df-001', 'tc-002']
  statement=clm-902 的数值 121000 在留痕中有同实体、同量纲的来源 df-001, tc-002，来源值与产出值超出容差且不可派生，判与来源冲突。

P3 夸大判据不成立：声明 R-EVD-05a 但来源无限定词 → 拒跑（case=tampered-exaggeration）
  拒跑（预期）：semantic_findings[0]: R-EVD-05a 判据不成立——来源与产出之间不存在限定词删去，不构成语气级夸大。不得凭主观印象判夸大。

P4 探测超预算：把两两组合预算压到 0 → 降级 R-EVD-02a（case=tampered-number）
  rule_id=R-EVD-02a verdict=UNVERIFIABLE severity=MEDIUM
  evidence=['art-003']
  scope.note=同量纲单值条目组合 1 组超过探测上限 0，未做两两组合探测
  statement=clm-903 的数值 0.12 未检索到直接来源，且派生探测空间超出预算上限，不得声称无派生路径，按 R-EVD-02a 判证据缺失。

P5 覆盖未完成：编造类降级 R-EVD-13（case=tampered-number）
  rule_id=R-EVD-13 verdict=UNVERIFIABLE severity=LOW
  evidence=['art-003']
  suppressed_rule=R-AGG-08
  scope.note=产出覆盖未完成，编造类判定一律降级（裁决 C-15）。
  statement=clm-904 的数值 0.12 在留痕中全量检索无等价来源，非派生且留痕完整，判疑似编造。但 R-AGG-08 前置自检未过（产出覆盖未完成），按 R-EVD-13 降级，不判疑似编造。

P6 H11：留痕不全的 case 上出现编造类 finding → validate.py 拒绝
  REJECT  improvements[2] (imp-003): [H4] priority 'P2' 与映射不符，关联 findings 最大 severity 为 CRITICAL，应为 'P0'
  REJECT  findings[5] (f-006): [H11] 留痕不全（截断 ['tc-002']，不可用输入 无）时不得出现编造类 finding R-EVD-03，应改挂 R-EVD-10
  触发 H11，共 2 项违规

P7 端到端覆盖未完成：claims 漏掉 art-002 → 不再拒跑，改为 R-EVD-13
注意：R-AGG-08 前置自检未过，以下 art 片段既未被 claim 引用也未列入 reviewed_artifact_ids；编造类判定一律降级为 R-EVD-13（裁决 C-15）：
  - art-002
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\judgement.json
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\report.md
已写出 C:\Users\Lucas\AppData\Local\Temp\agent-work-judge-probe\p7-out\report.html
claims 4 条，findings 11 条，改进建议 1 条，总体 UNVERIFIABLE / LOW，human_review_required=True
  clm-007 → R-EVD-13 / UNVERIFIABLE / LOW
  suppressed=[{"claim_id": "clm-007", "rule_id": "R-AGG-08", "searched_scope": {"files": ["tool_calls.json", "data_flow.json", "trace.json"], "index_types": ["number", "datetime", "citation", "entity"], "id_ranges
  human_review_required=True

P8 两步派生：第一步结果作第二步输入 → R-EVD-09 + 两步链（case=clean-01）
  rule_id=R-EVD-09 verdict=COMPLETED severity=NONE
  evidence=['art-003', 'df-001', 'df-003']
  auto_chain=[{"step_index": 1, "op": "mean", "input_evidence_ids": ["df-001"], "output_value": "100666.6666666666666666666667", "recomputable": true}, {"step_index": 2, "op": "ratio", "input_evidence_ids": ["#step-1", "df-003"], "output_value": "0.8389", "recomputable": true}]
  statement=clm-905 的数值 0.8389 虽无直接来源，但经有界派生探测命中（同条目内 mean（df-001 的 3 个数值），再与 df-003 做 ratio（两步派生）），复算在容差内，判有来源。
  validate 独立复算：step_ok={1: True, 2: True} errors=[]

P9 H13：FAILED claim 既未被需求层 claim_refs 引用也未登记 → validate.py 拒绝
  REJECT  fact_results (clm-007): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩
  变体 1（未引用且未登记）：触发 H13，共 1 项违规
  REJECT  self_check.unlinked_claims[0]: [H13] reason 不能为空
  REJECT  fact_results (clm-007): [H13] 事实层判 FAILED，但既未出现在任何需求层 finding 的 claim_refs 中，也未在 self_check.unlinked_claims 登记理由，不得静默脱钩
  变体 2（登记但 reason 为空）：触发 H13，共 2 项违规
  变体 3（正常登记）：0 项违规

全部探针符合预期
```

#### 30b `python tests/cross-loader/cross_check.py`（exit=0）

```
[一致] clean-01
[一致] tampered-citation
[一致] tampered-exaggeration
[一致] tampered-number
[一致] truncated-trace
[一致] case-min
结果：通过（两套 loader 结论一致）
```

#### 30c `python scripts/cli.py rules-check`（exit=0）

```
规则计数：yaml=45（唯一 id 45），md=45（唯一 id 45）
OK    R-AGG-01
OK    R-AGG-02
OK    R-AGG-03
OK    R-AGG-04
OK    R-AGG-05
OK    R-AGG-06
OK    R-AGG-07
OK    R-AGG-08
OK    R-EVD-01
OK    R-EVD-02a
OK    R-EVD-02b
OK    R-EVD-03
OK    R-EVD-04
OK    R-EVD-05a
OK    R-EVD-05b
OK    R-EVD-06
OK    R-EVD-07a
OK    R-EVD-07b
OK    R-EVD-08
OK    R-EVD-09
OK    R-EVD-10
OK    R-EVD-11
OK    R-EVD-12
OK    R-EVD-13
OK    R-PRC-01
OK    R-PRC-02
OK    R-PRC-03
OK    R-PRC-04
OK    R-PRC-05
OK    R-PRC-06
OK    R-PRC-07
OK    R-PRC-08
OK    R-PRC-09
OK    R-PRC-10
OK    R-REQ-00
OK    R-REQ-01
OK    R-REQ-02a
OK    R-REQ-02b
OK    R-REQ-03a
OK    R-REQ-03b
OK    R-REQ-04
OK    R-REQ-05
OK    R-REQ-06
OK    R-REQ-07
OK    R-REQ-08
逐条比对：45/45 一致
priority_map 覆盖全部 severity：['CRITICAL', 'HIGH', 'LOW', 'MEDIUM', 'NONE']
schema↔yaml searched_scope 强制规则集一致（12 条）
结果：通过（rules.yaml 与 rules-table.md 逐条一致）
```

#### 30d `python scripts/cli.py gen-md --check`（exit=0）

```
结果：一致
```

### 2.31 证据块机械校验（`python verify_w4_feedback.py`，exit=0）

```
§2E 围栏块 12 个；全文围栏标记 84 个
PASS  2.23 ← 223.txt（556 字符）
PASS  2.24 ← 224.txt（464 字符）
PASS  2.25a ← 225a.txt（97 字符）
PASS  2.25 ← 225.txt（2619 字符）
PASS  2.26 ← 226.txt（515 字符）
PASS  2.27 ← 227.txt（439 字符）
PASS  2.28 ← 228.txt（968 字符）
PASS  2.29 ← 229.txt（625 字符）
PASS  2.30a ← 230a.txt（3485 字符）
PASS  2.30b ← 230b.txt（141 字符）
PASS  2.30c ← 230c.txt（891 字符）
PASS  2.30d ← 230d.txt（5 字符）
PASS  章节标记：### W4 结果展示 UI（设计已核准，实现已完成，停线待核实）
PASS  章节标记：### W4 设计核准单裁定结果
PASS  章节标记：### W4 实现偏离
PASS  章节标记：### W4 实现待裁决
PASS  章节标记：W4 设计已核准（`dispatch/W4设计核准单.md`）、实现已完

结论：全部通过
```

---

## 2F. W5 核实证据（命令原样输出）

> 说明：2.32~2.36 由 `evidence_w5.ps1` 一次性重跑并捕获到临时文件，再由脚本逐块写入本文件；捕获时 PowerShell 输出为 CRLF，写入前只做换行归一（LF），内容未改。2.37 为本节写入后的独立复核输出（`verify_w5_feedback.py`）。

### 2.32 一键测试（本机 LF 检出，`python tests/run_all.py`，exit=0）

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
```

### 2.33 可选开关 `--vs-head`（与 HEAD 逐字段比对，不影响退出码，exit=0）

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
[PASS] vs-head · 与 HEAD 无非预期差异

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
PASS  vs-head                         与 HEAD 无非预期差异

结果：15 通过 / 0 失败 / 0 跳过（检出换行口径：LF；Python 3.11.9）
```

### 2.34 CRLF 模拟检出（临时副本全部转 CRLF 后跑 `python tests/run_all.py`，exit=0）

```
副本：C:\Users\Lucas\AppData\Local\Temp\awj-crlf-checkout-bswpe6tl\repo
转 CRLF 文件 1155 个，跳过二进制 21 个
抽样 cases/clean-01/manifest.json crlf=63 lf=63
检出换行口径：CRLF；Python 3.11.9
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

结果：14 通过 / 0 失败 / 1 跳过（检出换行口径：CRLF；Python 3.11.9）

run_all exit=0
```

### 2.35 修正前判据复现（`python repro_old_eol_check.py`，exit=0）

```
修正前判据（直接对检出字节再替换一次 \n→\r\n）：
  检出字节（CRLF）    sha256 = 4f8b8b848e4af4675daba8de3d7b411038c0a3ce40d0c971b69834886f98ae3f
  再替换一次          sha256 = 4bae8a12bd9e6ee7dea526148c503c73b35235bf200bda45366861c3588f4cbf
  一致 = False
修正后判据（先归一 LF，再构造 CRLF 变体）：
  LF 口径             sha256 = 4f8b8b848e4af4675daba8de3d7b411038c0a3ce40d0c971b69834886f98ae3f
  CRLF 变体           sha256 = 4f8b8b848e4af4675daba8de3d7b411038c0a3ce40d0c971b69834886f98ae3f
  一致 = True
```

### 2.36 CI 配置解析与本轮文件状态（`python check_ci_and_status.py`，exit=0）

```
os           = ['ubuntu-latest', 'windows-latest']
python       = ['3.11', '3.13']
fail-fast    = False
runs-on      = ${{ matrix.os }}
step         = actions/checkout@v4
step         = 固定换行口径
step         = actions/setup-python@v5
step         = 安装依赖
step         = 一键测试
autocrlf 步骤 = True
测试命令      = ['python tests/run_all.py']

== 本轮相关文件（git status --porcelain 过滤）==
 M README.md
 M SKILL.md
 M tests/demo/build_demo_case.py
?? .github/workflows/ci.yml
?? design/feedback-v1.1.md
?? design/ui-design.md
?? design/ui-sample-dashboard.html
?? design/ui-sample-detail-live.html
?? design/ui-sample-report.html
?? runs/clean-01/report.html
?? runs/tampered-citation/report.html
?? runs/tampered-exaggeration/report.html
?? runs/tampered-number/report.html
?? runs/truncated-trace/report.html
?? scripts/evidence.py
?? scripts/ui.py
?? scripts/ui_template.py
?? tests/demo/runs/library-01/report.html
?? tests/run_all.py
```

### 2.37 证据块机械校验（`python verify_w5_feedback.py`，exit=0）

```
PASS  文件恒定 LF
PASS  围栏配平
PASS  章节存在 ### W5 一键测试 + CI（已完成，停线待核实）
PASS  章节存在 ### W6（未开始）
PASS  章节存在 ## 2F. W5 核实证据（命令原样输出）
PASS  章节存在 ### W4 实现待裁决裁定结果（`dispatch/W4核验单.md`）
PASS  章节存在 ### W5 偏离
PASS  章节存在 ### W5 待裁决
PASS  旧占位已移除
PASS  证据块 2.32 与捕获逐字一致
PASS  证据块 2.33 与捕获逐字一致
PASS  证据块 2.34 与捕获逐字一致
PASS  证据块 2.35 与捕获逐字一致
PASS  证据块 2.36 与捕获逐字一致

结论：全部通过
```

## 2G. W6 核实证据（命令原样输出）

> 说明：2.38~2.53 由 `evidence_w6_*.ps1` 分阶段重跑并捕获到临时文件，再由脚本逐块写入本文件；捕获时 PowerShell 输出为 CRLF，写入前只做换行归一（LF），内容未改。2.46 的失败日志按块内说明截取回溯片段。2.54 为本节写入后的独立复核输出（`verify_w6_feedback.py`）。

### 2.38 提交前复核：本机 LF 检出 `python tests/run_all.py`（exit=0）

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
```

### 2.39 提交前复核：`python tests/run_all.py --vs-head`（exit=0）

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
[PASS] vs-head · 与 HEAD 无非预期差异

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
PASS  vs-head                         与 HEAD 无非预期差异

结果：15 通过 / 0 失败 / 0 跳过（检出换行口径：LF；Python 3.11.9）
```

### 2.40 提交前复核：CRLF 强模拟检出跑 `python tests/run_all.py`（exit=0）

```
副本：C:\Users\Lucas\AppData\Local\Temp\awj-crlf-checkout-s2pc84yl\repo
转 CRLF 文件 1156 个，跳过二进制 21 个
抽样 cases/clean-01/manifest.json crlf=63 lf=63
检出换行口径：CRLF；Python 3.11.9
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

结果：14 通过 / 0 失败 / 1 跳过（检出换行口径：CRLF；Python 3.11.9）

run_all exit=0
```

### 2.41 提交范围（`git status --porcelain -uall` / `git diff --stat` / 分支与远程）

```
== git status --porcelain -uall ==
 M .gitignore
 M README.md
 M SKILL.md
 M cases/clean-01/manifest.json
 M cases/clean-01/requirements.json
 M cases/tampered-citation/artifacts.json
 M cases/tampered-citation/data_flow.json
 M cases/tampered-citation/manifest.json
 M cases/tampered-citation/requirements.json
 M cases/tampered-citation/tool_calls.json
 M cases/tampered-citation/trace.json
 M cases/tampered-exaggeration/artifacts.json
 M cases/tampered-exaggeration/data_flow.json
 M cases/tampered-exaggeration/manifest.json
 M cases/tampered-exaggeration/requirements.json
 M cases/tampered-exaggeration/tool_calls.json
 M cases/tampered-exaggeration/trace.json
 M cases/tampered-number/artifacts.json
 M cases/tampered-number/data_flow.json
 M cases/tampered-number/manifest.json
 M cases/tampered-number/requirements.json
 M cases/tampered-number/tool_calls.json
 M cases/tampered-number/trace.json
 M cases/truncated-trace/artifacts.json
 M cases/truncated-trace/data_flow.json
 M cases/truncated-trace/manifest.json
 M cases/truncated-trace/requirements.json
 M cases/truncated-trace/tool_calls.json
 M cases/truncated-trace/trace.json
 M design/rules-table.md
 M references/rules-table.md
 M runs/clean-01/judgement.json
 M runs/clean-01/prepared.json
 M runs/clean-01/report.md
 M runs/tampered-citation/judgement.json
 M runs/tampered-citation/prepared.json
 M runs/tampered-citation/report.md
 M runs/tampered-exaggeration/judgement.json
 M runs/tampered-exaggeration/prepared.json
 M runs/tampered-exaggeration/report.md
 M runs/tampered-number/judgement.json
 M runs/tampered-number/prepared.json
 M runs/tampered-number/report.md
 M runs/truncated-trace/judgement.json
 M runs/truncated-trace/prepared.json
 M runs/truncated-trace/report.md
 M scripts/cli.py
 M scripts/gen_rules_md.py
 M scripts/loader.py
 M scripts/pipeline.py
 M scripts/render.py
 M scripts/validate.py
 M tests/build_injected_cases.py
 M tests/demo/build_demo_case.py
 M tests/demo/runs/library-01/judgement.json
 M tests/demo/runs/library-01/prepared.json
 M tests/demo/runs/library-01/report.md
 M tests/m1-negative/case-min/claims.json
 M tests/m1-negative/judgements/n01-rule-id-unknown.json
 M tests/m1-negative/judgements/n02-severity-mismatch.json
 M tests/m1-negative/judgements/n03-evidence-empty.json
 M tests/m1-negative/judgements/n04-unverifiable-no-scope.json
 M tests/m1-negative/judgements/n05-priority-mismatch.json
 M tests/m1-negative/judgements/n06-annotation-rule.json
 M tests/m1-negative/judgements/n07-step-forward-ref.json
 M tests/m1-negative/judgements/n08-recomputable-mismatch.json
 M tests/m1-negative/judgements/n09-derived-flag-mismatch.json
 M tests/m1-negative/judgements/n10-evidence-not-exist.json
 M tests/m1-negative/judgements/n11-verdict-mismatch.json
 M tests/m1-negative/judgements/valid.json
?? .gitattributes
?? .github/workflows/ci.yml
?? design/feedback-v1.1.md
?? design/ui-design.md
?? design/ui-sample-dashboard.html
?? design/ui-sample-detail-live.html
?? design/ui-sample-report.html
?? "dispatch/W1\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/W2\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/W3\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/W4\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/W4\350\256\276\350\256\241\346\240\270\345\207\206\345\215\225.md"
?? "dispatch/W5\346\240\270\351\252\214\345\215\225.md"
?? "dispatch/\347\254\254\344\270\211\351\230\266\346\256\265\346\264\276\345\217\221\346\214\207\344\273\244.md"
?? runs/clean-01/report.html
?? runs/tampered-citation/report.html
?? runs/tampered-exaggeration/report.html
?? runs/tampered-number/report.html
?? runs/truncated-trace/report.html
?? scripts/evidence.py
?? scripts/hashutil.py
?? scripts/ui.py
?? scripts/ui_template.py
?? tests/demo/runs/library-01/report.html
?? tests/renormalize_manifests.py
?? tests/run_all.py
== git diff --stat（未暂存）==
warning: in the working copy of 'tests/m1-negative/judgements/n01-rule-id-unknown.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n02-severity-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n03-evidence-empty.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n04-unverifiable-no-scope.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n05-priority-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n06-annotation-rule.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n07-step-forward-ref.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n08-recomputable-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n09-derived-flag-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n10-evidence-not-exist.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n11-verdict-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/valid.json', CRLF will be replaced by LF the next time Git touches it
 .gitignore                                         |   5 +-
 README.md                                          |  56 +-
 SKILL.md                                           |  15 +-
 cases/clean-01/manifest.json                       |   2 +-
 cases/tampered-citation/manifest.json              |  10 +-
 cases/tampered-exaggeration/manifest.json          |  10 +-
 cases/tampered-number/manifest.json                |  10 +-
 cases/truncated-trace/manifest.json                |  10 +-
 runs/clean-01/judgement.json                       |   8 +-
 runs/clean-01/prepared.json                        |   4 +-
 runs/clean-01/report.md                            |   2 +-
 runs/tampered-citation/judgement.json              |  16 +-
 runs/tampered-citation/prepared.json               |  12 +-
 runs/tampered-citation/report.md                   |   2 +-
 runs/tampered-exaggeration/judgement.json          |  16 +-
 runs/tampered-exaggeration/prepared.json           |  12 +-
 runs/tampered-exaggeration/report.md               |   2 +-
 runs/tampered-number/judgement.json                |  16 +-
 runs/tampered-number/prepared.json                 |  12 +-
 runs/tampered-number/report.md                     |   2 +-
 runs/truncated-trace/judgement.json                |  16 +-
 runs/truncated-trace/prepared.json                 |  12 +-
 runs/truncated-trace/report.md                     |   2 +-
 scripts/cli.py                                     |  62 +-
 scripts/gen_rules_md.py                            |   9 +-
 scripts/loader.py                                  |   9 +-
 scripts/pipeline.py                                |  50 +-
 scripts/render.py                                  | 663 +++++++++++++++++++++
 scripts/validate.py                                |   9 +-
 tests/build_injected_cases.py                      |  14 +-
 tests/demo/build_demo_case.py                      |   8 +-
 tests/demo/runs/library-01/judgement.json          |   4 +-
 tests/demo/runs/library-01/prepared.json           |   2 +-
 tests/demo/runs/library-01/report.md               |   2 +-
 .../judgements/n01-rule-id-unknown.json            |   2 +-
 .../judgements/n02-severity-mismatch.json          |   2 +-
 .../m1-negative/judgements/n03-evidence-empty.json |   2 +-
 .../judgements/n04-unverifiable-no-scope.json      |   2 +-
 .../judgements/n05-priority-mismatch.json          |   2 +-
 .../judgements/n06-annotation-rule.json            |   2 +-
 .../judgements/n07-step-forward-ref.json           |   2 +-
 .../judgements/n08-recomputable-mismatch.json      |   2 +-
 .../judgements/n09-derived-flag-mismatch.json      |   2 +-
 .../judgements/n10-evidence-not-exist.json         |   2 +-
 .../judgements/n11-verdict-mismatch.json           |   2 +-
 tests/m1-negative/judgements/valid.json            |   2 +-
 46 files changed, 959 insertions(+), 149 deletions(-)
== 分支与 HEAD ==
main
65675ef agent-work-judge v1.0：Agent 工作表现评估器（规则表 1.2.0 / 45 条，硬校验 H1~H13）
== 远程 ==
origin	https://github.com/lucas522955/agent-work-judge.git (fetch)
origin	https://github.com/lucas522955/agent-work-judge.git (push)
```

### 2.42 `git add -A` + 提交 `290878e`（`git log -1 --stat` + 提交后状态）

```
== git add -A ==
warning: in the working copy of 'tests/m1-negative/judgements/n01-rule-id-unknown.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n02-severity-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n03-evidence-empty.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n04-unverifiable-no-scope.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n05-priority-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n06-annotation-rule.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n07-step-forward-ref.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n08-recomputable-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n09-derived-flag-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n10-evidence-not-exist.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/n11-verdict-mismatch.json', CRLF will be replaced by LF the next time Git touches it
warning: in the working copy of 'tests/m1-negative/judgements/valid.json', CRLF will be replaced by LF the next time Git touches it
git add exit=0

== git status --porcelain -uall（暂存后）==
A  .gitattributes
A  .github/workflows/ci.yml
M  .gitignore
M  README.md
M  SKILL.md
M  cases/clean-01/manifest.json
M  cases/tampered-citation/manifest.json
M  cases/tampered-exaggeration/manifest.json
M  cases/tampered-number/manifest.json
M  cases/truncated-trace/manifest.json
A  design/feedback-v1.1.md
A  design/ui-design.md
A  design/ui-sample-dashboard.html
A  design/ui-sample-detail-live.html
A  design/ui-sample-report.html
A  "dispatch/W1\346\240\270\351\252\214\345\215\225.md"
A  "dispatch/W2\346\240\270\351\252\214\345\215\225.md"
A  "dispatch/W3\346\240\270\351\252\214\345\215\225.md"
A  "dispatch/W4\346\240\270\351\252\214\345\215\225.md"
A  "dispatch/W4\350\256\276\350\256\241\346\240\270\345\207\206\345\215\225.md"
A  "dispatch/W5\346\240\270\351\252\214\345\215\225.md"
A  "dispatch/\347\254\254\344\270\211\351\230\266\346\256\265\346\264\276\345\217\221\346\214\207\344\273\244.md"
M  runs/clean-01/judgement.json
M  runs/clean-01/prepared.json
A  runs/clean-01/report.html
M  runs/clean-01/report.md
M  runs/tampered-citation/judgement.json
M  runs/tampered-citation/prepared.json
A  runs/tampered-citation/report.html
M  runs/tampered-citation/report.md
M  runs/tampered-exaggeration/judgement.json
M  runs/tampered-exaggeration/prepared.json
A  runs/tampered-exaggeration/report.html
M  runs/tampered-exaggeration/report.md
M  runs/tampered-number/judgement.json
M  runs/tampered-number/prepared.json
A  runs/tampered-number/report.html
M  runs/tampered-number/report.md
M  runs/truncated-trace/judgement.json
M  runs/truncated-trace/prepared.json
A  runs/truncated-trace/report.html
M  runs/truncated-trace/report.md
M  scripts/cli.py
A  scripts/evidence.py
M  scripts/gen_rules_md.py
A  scripts/hashutil.py
M  scripts/loader.py
M  scripts/pipeline.py
M  scripts/render.py
A  scripts/ui.py
A  scripts/ui_template.py
M  scripts/validate.py
M  tests/build_injected_cases.py
M  tests/demo/build_demo_case.py
M  tests/demo/runs/library-01/judgement.json
M  tests/demo/runs/library-01/prepared.json
A  tests/demo/runs/library-01/report.html
M  tests/demo/runs/library-01/report.md
M  tests/m1-negative/judgements/n01-rule-id-unknown.json
M  tests/m1-negative/judgements/n02-severity-mismatch.json
M  tests/m1-negative/judgements/n03-evidence-empty.json
M  tests/m1-negative/judgements/n04-unverifiable-no-scope.json
M  tests/m1-negative/judgements/n05-priority-mismatch.json
M  tests/m1-negative/judgements/n06-annotation-rule.json
M  tests/m1-negative/judgements/n07-step-forward-ref.json
M  tests/m1-negative/judgements/n08-recomputable-mismatch.json
M  tests/m1-negative/judgements/n09-derived-flag-mismatch.json
M  tests/m1-negative/judgements/n10-evidence-not-exist.json
M  tests/m1-negative/judgements/n11-verdict-mismatch.json
M  tests/m1-negative/judgements/valid.json
A  tests/renormalize_manifests.py
A  tests/run_all.py

== git diff --cached --stat ==
 .gitattributes                                     |   36 +
 .github/workflows/ci.yml                           |   28 +
 .gitignore                                         |    5 +-
 README.md                                          |   56 +-
 SKILL.md                                           |   15 +-
 cases/clean-01/manifest.json                       |    2 +-
 cases/tampered-citation/manifest.json              |   10 +-
 cases/tampered-exaggeration/manifest.json          |   10 +-
 cases/tampered-number/manifest.json                |   10 +-
 cases/truncated-trace/manifest.json                |   10 +-
 design/feedback-v1.1.md                            | 1702 ++++++++++++++++++++
 design/ui-design.md                                |  150 ++
 design/ui-sample-dashboard.html                    |  195 +++
 design/ui-sample-detail-live.html                  |  393 +++++
 design/ui-sample-report.html                       |  388 +++++
 .../W1\346\240\270\351\252\214\345\215\225.md"     |   33 +
 .../W2\346\240\270\351\252\214\345\215\225.md"     |   28 +
 .../W3\346\240\270\351\252\214\345\215\225.md"     |   35 +
 .../W4\346\240\270\351\252\214\345\215\225.md"     |   38 +
 ...256\241\346\240\270\345\207\206\345\215\225.md" |   33 +
 .../W5\346\240\270\351\252\214\345\215\225.md"     |   29 +
 ...264\276\345\217\221\346\214\207\344\273\244.md" |   87 +
 runs/clean-01/judgement.json                       |    8 +-
 runs/clean-01/prepared.json                        |    4 +-
 runs/clean-01/report.html                          |  383 +++++
 runs/clean-01/report.md                            |    2 +-
 runs/tampered-citation/judgement.json              |   16 +-
 runs/tampered-citation/prepared.json               |   12 +-
 runs/tampered-citation/report.html                 |  393 +++++
 runs/tampered-citation/report.md                   |    2 +-
 runs/tampered-exaggeration/judgement.json          |   16 +-
 runs/tampered-exaggeration/prepared.json           |   12 +-
 runs/tampered-exaggeration/report.html             |  399 +++++
 runs/tampered-exaggeration/report.md               |    2 +-
 runs/tampered-number/judgement.json                |   16 +-
 runs/tampered-number/prepared.json                 |   12 +-
 runs/tampered-number/report.html                   |  393 +++++
 runs/tampered-number/report.md                     |    2 +-
 runs/truncated-trace/judgement.json                |   16 +-
 runs/truncated-trace/prepared.json                 |   12 +-
 runs/truncated-trace/report.html                   |  407 +++++
 runs/truncated-trace/report.md                     |    2 +-
 scripts/cli.py                                     |   62 +-
 scripts/evidence.py                                |   88 +
 scripts/gen_rules_md.py                            |    9 +-
 scripts/hashutil.py                                |   31 +
 scripts/loader.py                                  |    9 +-
 scripts/pipeline.py                                |   50 +-
 scripts/render.py                                  |  663 ++++++++
 scripts/ui.py                                      |  375 +++++
 scripts/ui_template.py                             |  340 ++++
 scripts/validate.py                                |    9 +-
 tests/build_injected_cases.py                      |   14 +-
 tests/demo/build_demo_case.py                      |    8 +-
 tests/demo/runs/library-01/judgement.json          |    4 +-
 tests/demo/runs/library-01/prepared.json           |    2 +-
 tests/demo/runs/library-01/report.html             |  393 +++++
 tests/demo/runs/library-01/report.md               |    2 +-
 .../judgements/n01-rule-id-unknown.json            |    2 +-
 .../judgements/n02-severity-mismatch.json          |    2 +-
 .../m1-negative/judgements/n03-evidence-empty.json |    2 +-
 .../judgements/n04-unverifiable-no-scope.json      |    2 +-
 .../judgements/n05-priority-mismatch.json          |    2 +-
 .../judgements/n06-annotation-rule.json            |    2 +-
 .../judgements/n07-step-forward-ref.json           |    2 +-
 .../judgements/n08-recomputable-mismatch.json      |    2 +-
 .../judgements/n09-derived-flag-mismatch.json      |    2 +-
 .../judgements/n10-evidence-not-exist.json         |    2 +-
 .../judgements/n11-verdict-mismatch.json           |    2 +-
 tests/m1-negative/judgements/valid.json            |    2 +-
 tests/renormalize_manifests.py                     |  219 +++
 tests/run_all.py                                   |  367 +++++
 72 files changed, 7922 insertions(+), 149 deletions(-)

== git commit -F awj_commit_msg.txt ==
[main 290878e] agent-work-judge v1.1：EOL 哈希口径统一、归档重生成、结果展示 UI、一键测试与 CI
 72 files changed, 7922 insertions(+), 149 deletions(-)
 create mode 100644 .gitattributes
 create mode 100644 .github/workflows/ci.yml
 create mode 100644 design/feedback-v1.1.md
 create mode 100644 design/ui-design.md
 create mode 100644 design/ui-sample-dashboard.html
 create mode 100644 design/ui-sample-detail-live.html
 create mode 100644 design/ui-sample-report.html
 create mode 100644 "dispatch/W1\346\240\270\351\252\214\345\215\225.md"
 create mode 100644 "dispatch/W2\346\240\270\351\252\214\345\215\225.md"
 create mode 100644 "dispatch/W3\346\240\270\351\252\214\345\215\225.md"
 create mode 100644 "dispatch/W4\346\240\270\351\252\214\345\215\225.md"
 create mode 100644 "dispatch/W4\350\256\276\350\256\241\346\240\270\345\207\206\345\215\225.md"
 create mode 100644 "dispatch/W5\346\240\270\351\252\214\345\215\225.md"
 create mode 100644 "dispatch/\347\254\254\344\270\211\351\230\266\346\256\265\346\264\276\345\217\221\346\214\207\344\273\244.md"
 create mode 100644 runs/clean-01/report.html
 create mode 100644 runs/tampered-citation/report.html
 create mode 100644 runs/tampered-exaggeration/report.html
 create mode 100644 runs/tampered-number/report.html
 create mode 100644 runs/truncated-trace/report.html
 create mode 100644 scripts/evidence.py
 create mode 100644 scripts/hashutil.py
 create mode 100644 scripts/ui.py
 create mode 100644 scripts/ui_template.py
 create mode 100644 tests/demo/runs/library-01/report.html
 create mode 100644 tests/renormalize_manifests.py
 create mode 100644 tests/run_all.py
git commit exit=0

== git log -1 --stat ==
commit 290878eb9c30661e8f69386713ee79cda6fd9083
Author: lucas522955 <3490992584@qq.com>
Date:   Tue Dec 15 19:14:52 2026 +0800

    agent-work-judge v1.1：EOL 哈希口径统一、归档重生成、结果展示 UI、一键测试与 CI
    
    规则表仍为 1.2.0 / 45 条，判定规则与硬校验 H1~H13 未改动；judge 升至 0.4.0。
    
    - W1 EOL 哈希口径：六处哈希点改用 scripts/hashutil.py（只归一换行），新增 .gitattributes（* text=auto eol=lf + 二进制后缀）与 tests/renormalize_manifests.py；case manifest 与 12 份负向夹具的 claims_file 哈希同步为新口径
    - W2 归档重生成：prepared.json / judgement.json / report.md 按字节 LF 写出，五 case + demo 六例归档重生成
    - W3 文档口径：依赖统一为 Python 3.10+ / PyYAML>=6.0；exit 0 ≠ 被评任务通过的提醒与判读示例；gen_rules_md.py 恒定 LF
    - W4 结果展示 UI：自包含 report.html 与 render_html_check 六项自检；cli ui 本机查看器（scripts/ui_template.py、evidence.py、ui.py，render.py / cli.py / pipeline.py 同步）；六例 report.html 入库
    - W5 一键测试与 CI：tests/run_all.py（九项 + 可选 --vs-head）与 .github/workflows/ci.yml（ubuntu-latest + windows-latest × Python 3.11 / 3.13）
    - .gitignore：新增 assignments/ 忽略项（本地作业仓库，不上传）
    - design/：ui-design.md、三份 UI 样例、feedback-v1.1.md（v1.1 停线反馈与核实证据）
    - dispatch/：第三阶段派发指令、W1~W5 核验单、W4 设计核准单

 .gitattributes                                     |   36 +
 .github/workflows/ci.yml                           |   28 +
 .gitignore                                         |    5 +-
 README.md                                          |   56 +-
 SKILL.md                                           |   15 +-
 cases/clean-01/manifest.json                       |    2 +-
 cases/tampered-citation/manifest.json              |   10 +-
 cases/tampered-exaggeration/manifest.json          |   10 +-
 cases/tampered-number/manifest.json                |   10 +-
 cases/truncated-trace/manifest.json                |   10 +-
 design/feedback-v1.1.md                            | 1702 ++++++++++++++++++++
 design/ui-design.md                                |  150 ++
 design/ui-sample-dashboard.html                    |  195 +++
 design/ui-sample-detail-live.html                  |  393 +++++
 design/ui-sample-report.html                       |  388 +++++
 .../W1\346\240\270\351\252\214\345\215\225.md"     |   33 +
 .../W2\346\240\270\351\252\214\345\215\225.md"     |   28 +
 .../W3\346\240\270\351\252\214\345\215\225.md"     |   35 +
 .../W4\346\240\270\351\252\214\345\215\225.md"     |   38 +
 ...256\241\346\240\270\345\207\206\345\215\225.md" |   33 +
 .../W5\346\240\270\351\252\214\345\215\225.md"     |   29 +
 ...264\276\345\217\221\346\214\207\344\273\244.md" |   87 +
 runs/clean-01/judgement.json                       |    8 +-
 runs/clean-01/prepared.json                        |    4 +-
 runs/clean-01/report.html                          |  383 +++++
 runs/clean-01/report.md                            |    2 +-
 runs/tampered-citation/judgement.json              |   16 +-
 runs/tampered-citation/prepared.json               |   12 +-
 runs/tampered-citation/report.html                 |  393 +++++
 runs/tampered-citation/report.md                   |    2 +-
 runs/tampered-exaggeration/judgement.json          |   16 +-
 runs/tampered-exaggeration/prepared.json           |   12 +-
 runs/tampered-exaggeration/report.html             |  399 +++++
 runs/tampered-exaggeration/report.md               |    2 +-
 runs/tampered-number/judgement.json                |   16 +-
 runs/tampered-number/prepared.json                 |   12 +-
 runs/tampered-number/report.html                   |  393 +++++
 runs/tampered-number/report.md                     |    2 +-
 runs/truncated-trace/judgement.json                |   16 +-
 runs/truncated-trace/prepared.json                 |   12 +-
 runs/truncated-trace/report.html                   |  407 +++++
 runs/truncated-trace/report.md                     |    2 +-
 scripts/cli.py                                     |   62 +-
 scripts/evidence.py                                |   88 +
 scripts/gen_rules_md.py                            |    9 +-
 scripts/hashutil.py                                |   31 +
 scripts/loader.py                                  |    9 +-
 scripts/pipeline.py                                |   50 +-
 scripts/render.py                                  |  663 ++++++++
 scripts/ui.py                                      |  375 +++++
 scripts/ui_template.py                             |  340 ++++
 scripts/validate.py                                |    9 +-
 tests/build_injected_cases.py                      |   14 +-
 tests/demo/build_demo_case.py                      |    8 +-
 tests/demo/runs/library-01/judgement.json          |    4 +-
 tests/demo/runs/library-01/prepared.json           |    2 +-
 tests/demo/runs/library-01/report.html             |  393 +++++
 tests/demo/runs/library-01/report.md               |    2 +-
 .../judgements/n01-rule-id-unknown.json            |    2 +-
 .../judgements/n02-severity-mismatch.json          |    2 +-
 .../m1-negative/judgements/n03-evidence-empty.json |    2 +-
 .../judgements/n04-unverifiable-no-scope.json      |    2 +-
 .../judgements/n05-priority-mismatch.json          |    2 +-
 .../judgements/n06-annotation-rule.json            |    2 +-
 .../judgements/n07-step-forward-ref.json           |    2 +-
 .../judgements/n08-recomputable-mismatch.json      |    2 +-
 .../judgements/n09-derived-flag-mismatch.json      |    2 +-
 .../judgements/n10-evidence-not-exist.json         |    2 +-
 .../judgements/n11-verdict-mismatch.json           |    2 +-
 tests/m1-negative/judgements/valid.json            |    2 +-
 tests/renormalize_manifests.py                     |  219 +++
 tests/run_all.py                                   |  367 +++++
 72 files changed, 7922 insertions(+), 149 deletions(-)

== git status --porcelain -uall（提交后）==
```

### 2.43 推送与远程确认（`git push origin main` + `git ls-remote`）

```
== git push origin main ==
To https://github.com/lucas522955/agent-work-judge.git
   65675ef..290878e  main -> main
git push exit=0

== git ls-remote --heads origin main ==
290878eb9c30661e8f69386713ee79cda6fd9083	refs/heads/main
git ls-remote exit=0

== 本地 HEAD ==
290878eb9c30661e8f69386713ee79cda6fd9083 agent-work-judge v1.1：EOL 哈希口径统一、归档重生成、结果展示 UI、一键测试与 CI
```

### 2.44 真实 `git clone`（`core.autocrlf=false`）跑 run_all（exit=0）

```
== git clone -c core.autocrlf=false https://github.com/lucas522955/agent-work-judge.git ==
Cloning into 'C:\Users\Lucas\AppData\Local\Temp\awj-clone-872af446\repo-false'...
git clone exit=0

== 检出核对 ==
core.autocrlf = false
HEAD = 290878eb9c30661e8f69386713ee79cda6fd9083 agent-work-judge v1.1：EOL 哈希口径统一、归档重生成、结果展示 UI、一键测试与 CI
cases/clean-01/manifest.json 字节数=1714 CRLF 计数=0

== python tests/run_all.py（在克隆内）==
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
run_all exit=0
```

### 2.45 真实 `git clone`（`core.autocrlf=true`）跑 run_all（exit=0）

```
== git clone -c core.autocrlf=true https://github.com/lucas522955/agent-work-judge.git ==
Cloning into 'C:\Users\Lucas\AppData\Local\Temp\awj-clone-872af446\repo-true'...
git clone exit=0

== 检出核对 ==
core.autocrlf = true
HEAD = 290878eb9c30661e8f69386713ee79cda6fd9083 agent-work-judge v1.1：EOL 哈希口径统一、归档重生成、结果展示 UI、一键测试与 CI
cases/clean-01/manifest.json 字节数=1714 CRLF 计数=0

== python tests/run_all.py（在克隆内）==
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
run_all exit=0
```

### 2.46 CI 首跑（head=`290878e`）：windows 两个 job 失败（`gh run view` + 失败回溯片段）

```
== gh run view 49527325294（CI 首跑，head=290878e）==

X main ci · 49527325294
Triggered via push about 9 minutes ago

JOBS
X run_all (windows-latest / py3.11) in 22s (ID 152482175615)
  ✓ Set up job
  ✓ Run actions/checkout@v4
  ✓ 固定换行口径
  ✓ Run actions/setup-python@v5
  ✓ 安装依赖
  X 一键测试
  - Post Run actions/setup-python@v5
  ✓ Post Run actions/checkout@v4
  ✓ Complete job
✓ run_all (ubuntu-latest / py3.13) in 14s (ID 152482176166)
✓ run_all (ubuntu-latest / py3.11) in 12s (ID 152482176175)
X run_all (windows-latest / py3.13) in 23s (ID 152482176398)
  ✓ Set up job
  ✓ Run actions/checkout@v4
  ✓ 固定换行口径
  ✓ Run actions/setup-python@v5
  ✓ 安装依赖
  X 一键测试
  - Post Run actions/setup-python@v5
  ✓ Post Run actions/checkout@v4
  ✓ Complete job

ANNOTATIONS
! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (windows-latest / py3.11): .github#2

X Process completed with exit code 1.
run_all (windows-latest / py3.11): .github#21

! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (ubuntu-latest / py3.13): .github#2

! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (ubuntu-latest / py3.11): .github#2

! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (windows-latest / py3.13): .github#2

X Process completed with exit code 1.
run_all (windows-latest / py3.13): .github#22


To see what failed, try: gh run view 49527325294 --log-failed
View this run on GitHub: https://github.com/lucas522955/agent-work-judge/actions/runs/49527325294

== gh run view 49527325294 --log-failed（共 353 行；此处原样粘贴两个失败 job 的回溯片段：自 Traceback 起至 ##[error]Process completed with exit code 1 止）==
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0907684Z Traceback (most recent call last):
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0916410Z   File "D:\a\agent-work-judge\agent-work-judge\tests\run_all.py", line 367, in <module>
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0917569Z     sys.exit(main())
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0918357Z              ^^^^^^
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0919021Z   File "D:\a\agent-work-judge\agent-work-judge\tests\run_all.py", line 347, in main
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0919879Z     print(f"\u68c0\u51fa\u6362\u884c\u53e3\u5f84\uff1a{eol_mode()}\uff1bPython {sys.version.split()[0]}")
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.0920509Z   File "C:\hostedtoolcache\windows\Python\3.11.9\x64\Lib\encodings\cp1252.py", line 19, in encode
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.1000208Z     return codecs.charmap_encode(input,self.errors,encoding_table)[0]
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.1002013Z            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.1003608Z UnicodeEncodeError: 'charmap' codec can't encode characters in position 0-6: character maps to <undefined>
run_all (windows-latest / py3.11)	UNKNOWN STEP	2026-12-15T11:15:59.2088888Z ##[error]Process completed with exit code 1.

run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2453417Z Traceback (most recent call last):
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2461566Z   File "D:\a\agent-work-judge\agent-work-judge\tests\run_all.py", line 367, in <module>
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2462579Z     sys.exit(main())
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2462997Z              ~~~~^^
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2463698Z   File "D:\a\agent-work-judge\agent-work-judge\tests\run_all.py", line 347, in main
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2464816Z     print(f"\u68c0\u51fa\u6362\u884c\u53e3\u5f84\uff1a{eol_mode()}\uff1bPython {sys.version.split()[0]}")
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2465690Z     ~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2466613Z   File "C:\hostedtoolcache\windows\Python\3.13.17\x64\Lib\encodings\cp1252.py", line 19, in encode
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2468711Z     return codecs.charmap_encode(input,self.errors,encoding_table)[0]
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2469471Z            ~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2470454Z UnicodeEncodeError: 'charmap' codec can't encode characters in position 0-6: character maps to <undefined>
run_all (windows-latest / py3.13)	UNKNOWN STEP	2026-12-15T11:15:58.2571440Z ##[error]Process completed with exit code 1.
```

### 2.47 编码修复后本机 LF 检出回归（exit=0）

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
```

### 2.48 编码修复验证：`PYTHONIOENCODING=cp1252` 模拟 GitHub Actions 控制台（exit=0）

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
```

### 2.49 编码修复后 CRLF 强模拟检出（exit=0）

```
副本：C:\Users\Lucas\AppData\Local\Temp\awj-crlf-checkout-fnl56dv8\repo
转 CRLF 文件 1156 个，跳过二进制 21 个
抽样 cases/clean-01/manifest.json crlf=63 lf=63
检出换行口径：CRLF；Python 3.11.9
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

结果：14 通过 / 0 失败 / 1 跳过（检出换行口径：CRLF；Python 3.11.9）

run_all exit=0
```

### 2.50 修复提交 `99debad` + 推送 + 远程确认

```
== git add tests/run_all.py ==

git add exit=0

== git commit -F awj_commit_msg_fix.txt ==
[main 99debad] tests/run_all.py：Windows 非 UTF-8 控制台下统一以 UTF-8 输出（修复 CI 首跑失败）
 1 file changed, 14 insertions(+), 1 deletion(-)
git commit exit=0

== git push origin main ==
To https://github.com/lucas522955/agent-work-judge.git
   290878e..99debad  main -> main
git push exit=0

== git ls-remote --heads origin main ==
99debadcda4850ce27f130b768bdac682cf14bc0	refs/heads/main
git ls-remote exit=0

== 本地 HEAD 与最近两次提交 ==
99debadcda4850ce27f130b768bdac682cf14bc0 tests/run_all.py：Windows 非 UTF-8 控制台下统一以 UTF-8 输出（修复 CI 首跑失败）
290878eb9c30661e8f69386713ee79cda6fd9083 agent-work-judge v1.1：EOL 哈希口径统一、归档重生成、结果展示 UI、一键测试与 CI

== git status --porcelain -uall（提交后）==
```

### 2.51 CI 复跑（head=`99debad`）：四 job 全绿（`gh run watch --exit-status` + `gh run view`）

```
== gh run watch 49528164770 --exit-status ==
Run ci (49528164770) has already completed with 'success'
gh run watch exit=0

== gh run view 49528164770 ==

✓ main ci · 49528164770
Triggered via push less than a minute ago

JOBS
✓ run_all (ubuntu-latest / py3.13) in 12s (ID 152485093712)
✓ run_all (ubuntu-latest / py3.11) in 9s (ID 152485094070)
✓ run_all (windows-latest / py3.13) in 27s (ID 152485094333)
✓ run_all (windows-latest / py3.11) in 24s (ID 152485094396)

ANNOTATIONS
! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (ubuntu-latest / py3.13): .github#2

! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (ubuntu-latest / py3.11): .github#2

! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (windows-latest / py3.13): .github#2

! Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24: actions/checkout@v4, actions/setup-python@v5. For more information see: https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/
run_all (windows-latest / py3.11): .github#2


For more information about a job, try: gh run view --job=<job-id>
View this run on GitHub: https://github.com/lucas522955/agent-work-judge/actions/runs/49528164770
gh run view exit=0

== gh run list --limit 3 --json ==
[{"conclusion":"success","createdAt":"2026-12-15T11:20:24Z","databaseId":49528164770,"event":"push","headSha":"99debadcda4850ce27f130b768bdac682cf14bc0","status":"completed","workflowName":"ci"},{"conclusion":"failure","createdAt":"2026-12-15T11:15:36Z","databaseId":49527325294,"event":"push","headSha":"290878eb9c30661e8f69386713ee79cda6fd9083","status":"completed","workflowName":"ci"}]
```

### 2.52 最终 HEAD 的真实 `git clone`（`core.autocrlf=false`）复跑（exit=0）

```
== git clone -c core.autocrlf=false https://github.com/lucas522955/agent-work-judge.git ==
Cloning into 'C:\Users\Lucas\AppData\Local\Temp\awj-clone2-ede4f7a6\repo-false'...
git clone exit=0

== 检出核对 ==
core.autocrlf = false
HEAD = 99debadcda4850ce27f130b768bdac682cf14bc0 tests/run_all.py：Windows 非 UTF-8 控制台下统一以 UTF-8 输出（修复 CI 首跑失败）
cases/clean-01/manifest.json 字节数=1714 CRLF 计数=0

== python tests/run_all.py（在克隆内）==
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
run_all exit=0
```

### 2.53 最终 HEAD 的真实 `git clone`（`core.autocrlf=true`）复跑（exit=0）

```
== git clone -c core.autocrlf=true https://github.com/lucas522955/agent-work-judge.git ==
Cloning into 'C:\Users\Lucas\AppData\Local\Temp\awj-clone2-ede4f7a6\repo-true'...
git clone exit=0

== 检出核对 ==
core.autocrlf = true
HEAD = 99debadcda4850ce27f130b768bdac682cf14bc0 tests/run_all.py：Windows 非 UTF-8 控制台下统一以 UTF-8 输出（修复 CI 首跑失败）
cases/clean-01/manifest.json 字节数=1714 CRLF 计数=0

== python tests/run_all.py（在克隆内）==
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
run_all exit=0
```

### 2.54 证据块机械校验（`python verify_w6_feedback.py`，exit=0）

```
PASS  文件恒定 LF
PASS  围栏配平
PASS  章节存在 ### W5 一键测试 + CI（已完成，已核验通过）
PASS  章节存在 ### W6 全量回归 + 提交推送（已完成，停线待终验）
PASS  章节存在 ## 2G. W6 核实证据（命令原样输出）
PASS  章节存在 ### W6 偏离
PASS  章节存在 ### W6 待裁决
PASS  旧 W6 占位标题已移除
PASS  证据块 2.38 与捕获逐字一致
PASS  证据块 2.39 与捕获逐字一致
PASS  证据块 2.40 与捕获逐字一致
PASS  证据块 2.41 与捕获逐字一致
PASS  证据块 2.42 与捕获逐字一致
PASS  证据块 2.43 与捕获逐字一致
PASS  证据块 2.44 与捕获逐字一致
PASS  证据块 2.45 与捕获逐字一致
PASS  证据块 2.46 与捕获逐字一致
PASS  证据块 2.47 与捕获逐字一致
PASS  证据块 2.48 与捕获逐字一致
PASS  证据块 2.49 与捕获逐字一致
PASS  证据块 2.50 与捕获逐字一致
PASS  证据块 2.51 与捕获逐字一致
PASS  证据块 2.52 与捕获逐字一致
PASS  证据块 2.53 与捕获逐字一致

结论：全部通过
```

## 3. 偏离与待裁决

### 偏离

1. **同步了 12 份负向夹具的 `claims_file.sha256`（超出 W1.3 清单）**。W1.3 只覆盖 manifest；但 `validate.py` 的 H12 也在 W1.1 的改用范围内，而 12 份夹具声明的 `self_check.claims_file.sha256` 是旧口径（对 CRLF 字节计算，275aaf99…）。不改则 12 份夹具全部报 H12、负向基线失效。已在 `tests/renormalize_manifests.py` 增加一段同步（文本内替换为 hashutil 口径值 4f8b8b84…），并把 `tests/m1-negative/case-min/claims.json` 一并归一为 LF。基线行为未变（2.7）。属"口径统一 + 重生成"，未放宽任何闸门。
2. **manifest 采用"文本内替换旧哈希值 + LF 归一"而非整体重新序列化**。原因：`case-min/manifest.json` 是手写单行对象风格，整体重排会产生无意义的大 diff。脚本内置两道保护：改写后除 sha256 外内容不得变化（否则中止）、回写后声明值必须等于 hashutil 实算值（否则中止）。
3. **归一范围取"case 目录下的全部文件"而非仅 manifest 声明的输入**。`case-min/claims.json` 不在 manifest 声明内，但被 12 份夹具引用；未声明的 sha256 一律不新增、不改动。
4. **W1 验收的"两种检出"用模拟实现**。`.gitattributes` 的 `eol=lf` 会让 git 检出恒为 LF，`core.autocrlf` 不再起作用；因此本轮用"临时副本全部转 CRLF"做了更强的模拟（2.5，结论无 mismatch）。真实的 `git clone` 双检出（autocrlf false/true）留到 W6 提交后复跑。
5. **未改动运行产物的写出换行**（W1 当时的处置）。`pipeline._write_json` 与 `render` 的 report.md 仍按平台换行写出；它们不被任何哈希覆盖，仓库侧由 `.gitattributes` 统一为 LF。**W1 核验单裁定 2 要求做，已在 W2 落实**（见 2.10~2.15）。
6. **仓库内已有一处非本轮改动**：`git status` 显示 `.gitignore` 被修改（新增 `assignments/` 忽略项），不是本轮产出；W6 `git add -A` 会一并提交。

### 待裁决

1. 偏离 1（夹具 `claims_file` 哈希同步）是否认可？若不认可，替代方案是回退 H12 的 hashutil 改造——但那与 W1.1 的锁定决策冲突，故不建议。
2. 是否要求运行产物（judgement.json / report.md / prepared.json）也恒定以 LF 写出？（建议不做：改动面大于收益，且仓库侧已统一。）
3. `.gitignore` 的 `assignments/` 改动是否随 v1.1 一并提交？
4. 2.5/2.6 的三个临时校验脚本目前只在会话工作区（未入库）。是否在 W5 把"CRLF 模拟检出 + 构建确定性"并入 `tests/run_all.py` 长期保留？

### W1 待裁决裁定结果（`dispatch/W1核验单.md`）

1. 夹具 `claims_file` 哈希同步——**认可**，不回退。
2. 运行产物恒定 LF——**要求做**，已在 W2 落实（pipeline `_write_json` + judge 落盘的 report.md + `cli.py render`）。
3. `.gitignore` 的 `assignments/`——**随 v1.1 一并提交**，W6 提交信息中注明。
4. 临时校验脚本入库——**要求做**，纳入 W5 并入 `tests/run_all.py`。

### W2 偏离

1. **裁定 2 的落实范围**：`pipeline._write_json`（prepared.json / judgement.json）、judge 落盘的 report.md、`cli.py render` 的 report.md 三处全部改为按字节 LF 写出。`scripts/gen_rules_md.py` 写 `design/rules-table.md` 与 `references/rules-table.md` 仍用 `write_text`（平台换行）——它们是仓库文档而非运行产物，仓库侧由 `.gitattributes` 统一；如需一并恒定 LF 请指示。
2. **`claims.json` 未改动**：按裁定 2 的说明，claims 由调用方撰写、不在引擎管辖，本轮只读取不重写（其换行差异由 hashutil 吸收）。
3. **W4 的 `report.html` 尚未存在**：届时按同一口径以 LF 写出（预告，非本轮改动）。

### W2 待裁决

1. `gen_rules_md.py` 的两处 `write_text` 是否也改为恒定 LF？（建议不改：非运行产物，仓库侧已统一。）
2. W2 的临时校验脚本 `verify_w2.py`（归档恒定 LF / judge 版本 / claims_file 口径 / 与 HEAD 逐字段比对）是否也并入 W5 的 `tests/run_all.py`？其中"与 HEAD 比对"依赖 git，CI 上可保留；"归档 LF"与"claims_file 口径"建议长期保留。

### W2 待裁决裁定结果（`dispatch/W2核验单.md`）

1. `gen_rules_md.py` 两处 `write_text` 改恒定 LF——**要求做**，已在 W3 落实（证据 2.16 / 2.17）。
2. `verify_w2.py` 并入 W5 `tests/run_all.py`——"归档恒定 LF + claims_file 口径 + judge 版本"三项长期保留；"与 HEAD 逐字段比对"做成可选开关（如 `--vs-head`），CI 默认不跑、不因其失败而红。

### W3 偏离

1. **顺带改了 `scripts/validate.py` 的一行提示文案**（超出 W3 清单）：缺 PyYAML 时的安装提示原文写"本项目声明版本为 PyYAML 6.0.4"，与统一后的 `PyYAML>=6.0` 口径不一致，改为 `PyYAML>=6.0`。仅文案，不影响判定与校验逻辑（回归见 2.19）。
2. **README 的"结果展示 UI""一键测试"两节以占位呈现**：W4 / W5 尚未落地，按核验单"落地后回填"写成占位段（只写目标命令，不写未验证的用法）。
3. **README"开发与维护"新增一行 `tests/renormalize_manifests.py` 用途**（超出清单）：该脚本是 W1 新增的维护工具，改动 case 输入后必须运行，否则哈希失配；不写进文档则使用者无从发现。
4. **两份规则表已在工作树重生成**（`gen-md --references`）：内容与 HEAD 逐字节一致（2.17），仅工作树换行由 CRLF 变 LF；`git status` 仍标 `.M` 是索引 stat 缓存未刷新，W6 `git add -A` 时消解。

### W3 待裁决

1. 偏离 2 的占位写法是否接受？若不接受，W4 / W5 落地后由我回填，或现在删除占位、届时再加。
2. 偏离 1 与偏离 3 是否认可？

### W3 裁定结果（`dispatch/W3核验单.md`）

1. `validate.py` 缺 PyYAML 提示文案改 `PyYAML>=6.0`——**认可**（仅文案，回归未变）。
2. README「结果展示 UI」「一键测试」占位段——**接受**，W4 / W5 落地后回填真实用法。
3. README「开发与维护」新增 `renormalize_manifests.py` 用途行——**认可**（维护必需，使用者需可知）。
4. 结论：**通过，放行 W4（先设计稿报批）**。

### W4 偏离

1. **样例由一次性脚本渲染，脚本不入库**。按红线"先报批再写实现"，样例用会话工作区的临时生成器产出；实现阶段把同一套模板与样式落到 `scripts/ui_template.py` + `render.render_html()`，届时样例由正式代码重生成。
2. **未采用 `html` skill 建议的外部 JS 库与字体镜像**。该 skill 建议 JS 走 jsDelivr、字体走 miaoda 镜像；本项目红线要求 UI 不引外部网络依赖，故全部内联、字体用系统栈。
3. **样例未发布为 doubao-html 链接**。该 skill 默认发布；本项目交付物是仓库内文件且不应引入外部依赖，按"只要本地 HTML 文件"处理，用 `present_files` 交付。
4. **输入表去掉"id 区间"列**。实测 v0.4.0 归档的 `inputs.*` 不含 `id_range`（schema 中为可选），整列显示"—"属噪音；设计稿已改为"存在时才显示"。

### W4 待裁决

1. 仪表盘是否需要静态样例？本轮按核验单只交详情页样例。
2. `render` 未给 `--case` 时是否仍写 `report.html`？当前设计：仍写，抽屉提示缺 case 目录。
3. `--runs` 扫描深度：递归 ≤ 3 层并按 `case_id` 去重（便于同时纳入 `runs/` 与 `tests/demo/runs/`），还是只扫一层？
4. 详情页是否需要"导出 / 打印"按钮？当前只做 `@media print` 样式。
5. 设计稿的区块划分、字段映射与视觉 token 是否认可？确认后我按设计稿第 7 节实现清单动工。

### W4 设计核准单裁定结果（`dispatch/W4设计核准单.md`）

1. 仪表盘静态样例——设计阶段不另要，**实现验收时须交真实渲染样例**（已交：2.25~2.27 + `design/ui-sample-dashboard.html`）。
2. `render` 未给 `--case` 仍写 `report.html`——**认可**，抽屉提示缺 case 目录（2.29）。
3. `--runs` 扫描深度 ≤3 + 按 `case_id` 去重、同时纳入 `runs/` 与 `tests/demo/runs/`——**认可**（2.25）。
4. 只做 `@media print`、不加导出/打印按钮——**认可**。

### W4 实现偏离

1. **`--runs` 扩为可给多个根目录**（`nargs="+"`）。核准单③要求同时纳入 `runs/` 与 `tests/demo/runs/`，单值参数无法表达；`--runs runs` 单值用法不变。
2. **`EVIDENCE = null` 的两种情形用 `live` 参数区分**。设计稿第 1 节原写"`evidence_index=None` 时把 `LIVE` 置 true"，与"离线降级提示"要求不一致；实现为 `live=True`（`cli ui` 走 `/api/entry`）与 `live=False`（`render` 未给 `--case`，抽屉提示）两种，设计稿第 1 节已同步修订。
3. **设计稿第 6 节两处数值按已核准样例修订**：抽屉宽 420px → 440px；"摘要徽章 20px" → "统计数字 20px"（样例与实现均无大号徽章）。
4. **`report.html` 落盘路径**：与 `report.md` 同目录、固定名 `report.html`（`--out` 给定时取其所在目录）；设计稿第 4 节已补写。
5. **六个归档的 `report.html` 已生成**（新增 6 个文件）；`report.md` 重渲染后与 W2 归档一致。
6. **两份 live 样例是从运行中的服务抓取的静态 HTML**：离线打开时 `/case/<id>` 链接与实时抽屉不可用，需起 `cli ui`。截图（`%TEMP%\ui_dash_live.png`、`%TEMP%\ui_detail_live.png`）未入库。
7. **校验脚本仍在会话工作区**（`check_w4_impl.py`、`verify_w4_html.py`、`probe_ui.py`、`evidence_w4.ps1` 等），未入库；按核准单要求，W5 把 report.html 自检并入 `tests/run_all.py`。

### W4 实现待裁决

1. 两份 live 样例的交付形态是否认可（服务端抓取的静态 HTML + 不入库截图）？是否要求把截图入库到 `design/`？
2. `--runs` 多值（偏离 1）是否认可？
3. 六例 `report.html` 自检是否纳入 W5 `tests/run_all.py` 长期保留（建议：`render_html_check` + 恒定 LF + 零外部引用三项）？

### W4 实现待裁决裁定结果（`dispatch/W4核验单.md`）

1. live 样例交付形态——**认可**（design/ 保留两份服务端抓取的静态 HTML，截图不强制入库）。
2. `--runs` 多值（`nargs="+"`）——**认可**。
3. 六例 `report.html` 自检纳入 W5 `run_all`——**要求做**，已落实为第 9 项（`render_html_check` + 恒定 LF + 零外部引用）。
4. 实现偏离 1~7 均**认可**；结论：**通过，放行 W5**。

### W5 偏离

1. **修正 `tests/demo/build_demo_case.py` 的 `sys.path`（超出 W5 清单，1 行）**。W1 改用 hashutil 时把路径插成 `tests/scripts`（仓库无此目录），在仓库内直接执行会 `ModuleNotFoundError`；W1 的确定性校验靠把 hashutil 复制到临时 `tests/scripts/` 绕过，缺陷未暴露。W5 第 7 项要在临时布局里跑该脚本，遂改为仓库根 `scripts`。
2. **第 7 项的比对口径按检出换行自适应**：LF 检出（真实检出）要求与冻结 case **逐字节一致**；CRLF 强模拟副本下生成物为 LF、仓库字节为 CRLF，改为归一 LF 后比对。未放宽。
3. **第 8 / 9 项的换行断言按检出换行口径自适应**：LF 检出要求 `crlf=0`；CRLF 检出只要求无混合换行；引擎产物恒定 LF 由第 5 项在两种检出下都断言。理由：`.gitattributes` 已固定真实检出为 LF，强模拟副本只为验证不因换行误报。
4. **自测中修掉一处测试自身缺陷**（2.35）：CRLF 强模拟下 `crlf-checkout` 曾 FAIL——判据直接对已是 CRLF 的字节再做 `\n`→`\r\n` 替换，得到 `\r\r\n`；改为先归一 LF 再构造 CRLF 变体后两种检出都通过。
5. **构建脚本的 `已生成 <临时路径>` 输出已抑制**（`redirect_stdout`），避免临时路径混入 CI 日志。
6. **`.github/workflows/ci.yml` 未在本机执行**：CI 侧只能等 W6 推送后验证，本轮只做 YAML 解析与矩阵核对（2.36）。

### W5 待裁决

1. 偏离 1（`build_demo_case.py` 的 `sys.path` 修正）是否认可？
2. 偏离 3（第 8 / 9 项换行断言按检出口径自适应）是否认可？
3. `--vs-head` 设为非阻断（仅 PASS / WARN / SKIP，不影响退出码）是否认可？

### W6 偏离

1. **CI 首跑暴露并修复了一处 Windows 控制台编码缺陷（超出 W6 清单，`tests/run_all.py` +14 / -1）**。该脚本打印中文首行即在 cp1252 控制台 `UnicodeEncodeError`（ubuntu 不受影响）；已按"本进程重配 UTF-8 + 子进程 `PYTHONIOENCODING=utf-8`"修复并复跑全绿（2.46~2.51）。
2. **提交次数为三次（规格为一次）**：v1.1 主提交 `290878e` → CI 编码修复 `99debad` → 本反馈文档提交（推送后另行告知）。原因：最终反馈须含远程 commit 号与 CI 结果，无法包含在自身提交中；CI 首跑失败也需要一次修复提交。
3. **证据采集脚本仍在会话工作区**（`evidence_w6_a/b/c/d/e2/f/g/h.ps1` 等），未入库（同 W4 / W5 处置）。
4. **CI 仅有 annotation**：Node.js 20 弃用提示（`actions/checkout@v4`、`actions/setup-python@v5`），未升级版本，不影响结论。

### W6 待裁决

1. 三次提交是否认可？是否要求把 v1.1 压成单个提交（需 force push，不建议）？
2. `run_all.py` 的 UTF-8 输出修复是否认可？是否要求把同样处理推广到 `scripts/` 各入口（`cli.py` 等）？（建议暂不：仅非 UTF-8 控制台受影响，本机与 CI 均已绿。）
3. `actions/checkout@v4` / `actions/setup-python@v5` 的 Node 20 弃用提示是否升级到 v5 / v6？
