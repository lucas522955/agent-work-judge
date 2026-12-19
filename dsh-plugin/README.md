# `dsh-plugin-agent-work-judge` — DeepSeek Harness 插件适配器

将 **Agent Work Judge (AWJ) v2.0** 与 **runtime-detect** 完整接入 [DeepSeek Harness (`@deepseek-ai/dsh`)](https://github.com/deepseek-ai/deepseek-harness) 的 Cordis 插件包与 Web UI 扩展。

## 功能特性

1. **Cordis 服务端插件（`src/index.mjs`）**：
   - 自动拉起（或连接已有）Python `awj.py live-ui` 本地桥接服务，卸载时随 Cordis `dispose` 自动回收。
   - 实时监听 DSH 的 `tool/after`、`llm/response`、`session/progress`、`session/ended` 事件，同步运行 `SEC-01~05` 安全防线、`BHV/MDL/QTA` 检测与 64 算法 AST 画像。
   - 向 DSH `tools` 服务注册 3 个原生工具：`awj_session_status`、`awj_algorithm_profile`、`awj_auto_judge`，Agent 可在对话中直接自检。
2. **DeepSeek Harness Web UI 插件（`src/client.mjs`）**：
   - 通过 `@deepseek-ai/dsh-client-ui-slots` 注册到 `shell.overlay` 槽位，使用 Shadow DOM 样式隔离并自动继承 DSH 主题变量（`--dsh-bg` / `--dsh-surface` / `--dsh-border` / `--dsh-text` / `--dsh-accent`）。
   - 在 DSH Web 界面右下角展示实时状态胶囊（点击展开右侧审计抽屉）：安全告警、64 算法指纹与超参数、方法论造假警告、一键触发 AWJ Auto-Judge 并直接打开 `report.html`。

## 安装与使用

前置条件：Python 3.10+（已安装根目录 `requirements.txt` 中的 PyYAML）与 Node.js 18+。

### 方式 A：通过 DeepSeek Harness CLI 安装本地插件包

```bash
git clone https://github.com/lucas522955/agent-work-judge.git
cd agent-work-judge
pip install -r requirements.txt

# 添加到 DeepSeek Harness 的 web profile
dsh plugin --profile web add ./dsh-plugin
npx @deepseek-ai/dsh web
```

### 方式 B：手动配置 `cordis.patch.yml`

将 [`cordis.patch.yml`](./cordis.patch.yml) 中的 `agent-work-judge-server` 与 `agent-work-judge-client-ui` 条目合并到 `$DSH_HOME/profiles/web/cordis.patch.yml` 即可。

可配项说明：
- `bridgeUrl`：本地桥接服务地址（默认 `http://127.0.0.1:8780`）
- `autoStartBridge`：是否在插件启动时自动拉起 Python `awj.py live-ui`（默认 `true`）
- `enforce`：是否启用 `RuntimeGuard` 实时阻断/隔离（默认 `false`）
- `autoAwjOnSessionEnd`：会话结束时是否自动跑完 AWJ `auto-judge`（默认 `false`）

## 运行端到端联调测试

```bash
node dsh-plugin/tests/plugin.test.mjs
```
