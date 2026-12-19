/**
 * index.mjs — DeepSeek Harness (Cordis) 服务端插件入口
 *
 * 能力：
 *   1. 自动拉起或复用 Python `awj.py live-ui` 桥接服务，卸载时通过 Cordis dispose 自动回收；
 *   2. 监听 DeepSeek Harness 会话、工具调用与 LLM 响应事件，实时推送到 AWJ /api/ingest；
 *   3. 当 `enforce: true` 且触发 RuntimeGuard 隔离/阻断时，向宿主返回阻断信号；
 *   4. 向 DSH `tools` 服务注册 3 个原生工具（awj_session_status / awj_algorithm_profile / awj_auto_judge）。
 */

import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { BridgeClient } from './bridge-client.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');

export const name = 'agent-work-judge';
export const inject = [];

function sanitizeSessionId(raw) {
  const cleaned = String(raw || 'dsh-default').replace(/[^A-Za-z0-9._-]/g, '_');
  return cleaned && cleaned !== '.' && cleaned !== '..' ? cleaned : 'dsh-default';
}

async function waitForBridge(client, timeoutMs = 8000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const h = await client.health();
    if (h.ok) return true;
    await new Promise((r) => setTimeout(r, 200));
  }
  return false;
}

export function apply(ctx, rawConfig = {}) {
  const config = {
    bridgeUrl: 'http://127.0.0.1:8780',
    autoStartBridge: true,
    pythonBin: 'python',
    enforce: false,
    autoAwjOnSessionEnd: false,
    runsDir: path.join(REPO_ROOT, 'runtime-detect', 'runs'),
    repoRoot: REPO_ROOT,
    ...rawConfig,
  };

  const client = new BridgeClient(config.bridgeUrl);
  let childProc = null;

  async function ensureBridge() {
    const h = await client.health();
    if (h.ok) return true;
    if (!config.autoStartBridge) return false;
    const url = new URL(config.bridgeUrl);
    const port = url.port || '8780';
    const host = url.hostname || '127.0.0.1';
    const awjScript = path.join(config.repoRoot, 'awj.py');
    const runsPath = path.isAbsolute(config.runsDir)
      ? config.runsDir
      : path.join(config.repoRoot, config.runsDir);

    childProc = spawn(
      config.pythonBin,
      [awjScript, 'live-ui', '--rt-runs', runsPath, '--host', host, '--port', String(port)],
      { cwd: config.repoRoot, stdio: 'ignore', windowsHide: true },
    );
    childProc.unref?.();
    return await waitForBridge(client, 8000);
  }

  const readyPromise = ensureBridge().catch(() => false);

  // ---------------------------------------------------------------- 1. 监听 DSH 生命周期事件
  const safeOn = (eventName, handler) => {
    if (typeof ctx?.on === 'function') {
      return ctx.on(eventName, handler);
    }
    return undefined;
  };

  safeOn('tool/after', async (ev = {}) => {
    await readyPromise;
    const sid = sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id);
    return await client.ingest({
      session_id: sid,
      agent_id: ev.agentId || ev.agent_id || 'dsh-agent',
      event_type: 'tool_call',
      enforce: config.enforce,
      tool: ev.tool || ev.name || 'tool',
      args: ev.args ?? ev.input ?? {},
      result: ev.result ?? ev.output ?? '',
    });
  });

  safeOn('llm/response', async (ev = {}) => {
    await readyPromise;
    const sid = sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id);
    return await client.ingest({
      session_id: sid,
      agent_id: ev.agentId || ev.agent_id || 'dsh-agent',
      event_type: 'llm_call',
      enforce: config.enforce,
      requested_model: ev.requestedModel || ev.model || 'deepseek-chat',
      served_model: ev.servedModel || ev.response?.model || ev.model || 'deepseek-chat',
      prompt: ev.prompt || '',
      output: ev.output || ev.text || '',
      usage: ev.usage || ev.response?.usage || {},
      request: ev.request,
      response: ev.response,
    });
  });

  safeOn('session/progress', async (ev = {}) => {
    await readyPromise;
    const sid = sanitizeSessionId(ev.sessionId || ev.session_id);
    return await client.ingest({
      session_id: sid,
      event_type: 'progress',
      kind: ev.kind || 'step',
      detail: ev.detail ?? {},
    });
  });

  safeOn('session/ended', async (ev = {}) => {
    await readyPromise;
    const sid = sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id);
    return await client.ingest({
      session_id: sid,
      event_type: 'session_end',
      auto_awj: Boolean(config.autoAwjOnSessionEnd),
    });
  });

  // ---------------------------------------------------------------- 2. 注册原生 DSH Agent 工具
  const registerTools = (toolsSvc) => {
    if (!toolsSvc || typeof toolsSvc.register !== 'function') return;
    toolsSvc.register({
      name: 'awj_session_status',
      description: 'Query live Agent Work Judge security alerts, RuntimeGuard status, and KPI metrics for a session.',
      parameters: {
        type: 'object',
        properties: { session_id: { type: 'string' } },
        required: ['session_id'],
      },
      execute: async ({ session_id }) => {
        await readyPromise;
        const st = await client.getSession(sanitizeSessionId(session_id));
        if (!st) return { ok: false, error: 'session not found' };
        return {
          ok: true,
          session_id: st.session_id,
          status: st.status,
          metrics: st.metrics,
          guard_state: st.guard_state,
          alerts: (st.events || []).map((e) => ({ rule_id: e.rule_id, level: e.level, category: e.category, action: e.action_taken })),
        };
      },
    });

    toolsSvc.register({
      name: 'awj_algorithm_profile',
      description: 'Inspect AST-detected algorithms, extracted hyperparameters, inferred agent paradigms, and method consistency diagnostics.',
      parameters: {
        type: 'object',
        properties: { session_id: { type: 'string' } },
        required: ['session_id'],
      },
      execute: async ({ session_id }) => {
        await readyPromise;
        const st = await client.getSession(sanitizeSessionId(session_id));
        if (!st) return { ok: false, error: 'session not found' };
        return { ok: true, session_id: st.session_id, algorithm_profile: st.algorithm_profile };
      },
    });

    toolsSvc.register({
      name: 'awj_auto_judge',
      description: 'Export the live session to an AWJ case and run Neuro-Symbolic auto-judge to produce judgement.json and report.html.',
      parameters: {
        type: 'object',
        properties: { session_id: { type: 'string' } },
        required: ['session_id'],
      },
      execute: async ({ session_id }) => {
        await readyPromise;
        const sid = sanitizeSessionId(session_id);
        const result = await client.runAutoJudge(sid);
        return { ...result, report_url: client.reportUrl(sid) };
      },
    });
  };

  if (typeof ctx?.inject === 'function') {
    ctx.inject(['tools'], (subCtx) => {
      registerTools(subCtx.tools);
    });
  } else if (typeof ctx?.get === 'function') {
    registerTools(ctx.get('tools'));
  } else if (ctx?.tools) {
    registerTools(ctx.tools);
  }

  // ---------------------------------------------------------------- 3. Cordis 卸载清理
  safeOn('dispose', () => {
    if (childProc && !childProc.killed) {
      try {
        childProc.kill();
      } catch {
        // ignore
      }
      childProc = null;
    }
  });

  return { client, readyPromise };
}
