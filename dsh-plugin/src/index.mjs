/**
 * index.mjs — DeepSeek Harness (Cordis) 服务端插件入口
 *
 * 能力：
 *   1. 自动拉起或复用 Python `awj.py live-ui` 桥接服务，捕获启动日志并在 Cordis 卸载时自动回收；
 *   2. 双协议监听 DeepSeek Harness 事件：
 *      - 原生 DSH 0.3+ `session/event`（自动折叠 `user/message` / `assistant/message` / `tool/call`+`tool/result` / `todo/write` / `goal/change` / `turn/end`）；
 *      - 兼容直连事件 `tool/before` / `tool/after` / `llm/response` / `session/progress` / `session/ended`；
 *   3. 当 `enforce: true` 且触发 RuntimeGuard 预检/隔离/阻断时，向宿主返回阻断信号；
 *   4. 零外部依赖同步向 DSH 0.3+ `tools` 服务注册 3 个完整声明 `output: { schema, render }` 与
 *      `presentCall` 的原生工具（awj_session_status / awj_algorithm_profile / awj_auto_judge）。
 */

import { execFile, spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { BridgeClient } from './bridge-client.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');

export const name = 'agent-work-judge';
export const inject = [];

const MILESTONE_TOOLS = new Set([
  'write',
  'write_file',
  'edit',
  'edit_file',
  'apply_patch',
  'create_file',
  'notebook_edit',
  'wsl-write',
  'wsl-edit',
]);

function isObserverTool(name) {
  return /^awj_/i.test(String(name || '').trim());
}

function isObserverToolOutput(text) {
  if (typeof text !== 'string' || !text.trim()) return false;
  return /^(?:Session\s+\S+\s+(?:\[|algorithms\s+\()|AWJ\s+(?:auto-judge|session status|algorithm profile)\b)/i.test(text.trim());
}

function isBackgroundSessionId(sid) {
  return /^(mnemon-|__canary__)/i.test(String(sid || '').trim());
}

function stripSystemReminders(text) {
  if (typeof text !== 'string') return '';
  let cleaned = text
    .replace(/<system-reminder\b[^>]*>[\s\S]*?<\/system-reminder>/gi, '')
    .replace(/<runtime-memory-file\b[^>]*>[\s\S]*?<\/runtime-memory-file>/gi, '')
    .replace(/<(?:mnemon|macro-memory)[^>]*>[\s\S]*?<\/(?:mnemon|macro-memory)[^>]*>/gi, '')
    .trim();
  if (!cleaned) return '';
  // 忽略 dsh-mnemon / dsh-macro-memory 等记忆插件作为 user/message 注入的上下文快照
  if (
    /^MNEMON\s+RUNTIME\s+MEMORY\s+SNAPSHOT\b/i.test(cleaned) ||
    /^MNEMON\s+VIEW\s+TOOLS\b/i.test(cleaned) ||
    /^\[(?:mnemon|macro-memory)\b/i.test(cleaned) ||
    /^(?:<!--\s*macro-memory|当前记忆库现状|记忆库现状快照)/i.test(cleaned)
  ) {
    return '';
  }
  return cleaned;
}

function sanitizeSessionId(raw) {
  const cleaned = String(raw || 'dsh-default').replace(/[^A-Za-z0-9._-]/g, '_');
  return cleaned && cleaned !== '.' && cleaned !== '..' ? cleaned : 'dsh-default';
}

function extractBlocksText(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content
    .filter((b) => b && typeof b === 'object' && b.type === 'text' && typeof b.text === 'string')
    .map((b) => b.text)
    .join('\n')
    .trim();
}

function parseToolArgs(raw) {
  if (raw == null) return {};
  if (typeof raw === 'object') return raw;
  if (typeof raw === 'string') {
    try {
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' ? parsed : { raw };
    } catch {
      return { raw };
    }
  }
  return { raw: String(raw) };
}

function normalizeUsage(raw) {
  if (!raw || typeof raw !== 'object') return {};
  const prompt = raw.prompt_tokens ?? raw.input_tokens ?? raw.inputTokens;
  const completion = raw.completion_tokens ?? raw.output_tokens ?? raw.outputTokens;
  const explicitCached =
    raw.cached_tokens ??
    raw.cache_read_input_tokens ??
    raw.cacheReadTokens ??
    raw.cacheReadInputTokens;
  const rawTotal = raw.total_tokens ?? raw.totalTokens;

  let cached = typeof explicitCached === 'number' && explicitCached > 0 ? explicitCached : 0;
  let total = rawTotal;
  if (typeof prompt === 'number' && typeof completion === 'number') {
    const uncachedSum = prompt + completion;
    if (typeof rawTotal === 'number' && rawTotal > uncachedSum) {
      // DSH/pi-ai 在 Prompt Cache 命中时：inputTokens 为未命中增量，totalTokens 含整窗缓存读取；
      // 按增量 token 计入 total_tokens，避免同一缓存上下文在每步被重复累加 10x+ 触发误报。
      cached = Math.max(cached, rawTotal - uncachedSum);
      total = uncachedSum;
    } else if (typeof rawTotal !== 'number') {
      total = uncachedSum;
    }
  }

  const out = {};
  if (typeof prompt === 'number') out.prompt_tokens = prompt;
  if (typeof completion === 'number') out.completion_tokens = completion;
  if (typeof total === 'number') out.total_tokens = total;
  if (cached > 0) out.cached_tokens = cached;
  if (typeof rawTotal === 'number' && cached > 0) out.context_total_tokens = rawTotal;
  return out;
}

function cleanJsonValue(value) {
  if (value === undefined) return undefined;
  if (value === null || typeof value === 'boolean' || typeof value === 'string') return value;
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (Array.isArray(value)) {
    return value
      .map((item) => cleanJsonValue(item))
      .filter((item) => item !== undefined);
  }
  if (typeof value === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(value)) {
      const cleaned = cleanJsonValue(v);
      if (cleaned !== undefined) out[k] = cleaned;
    }
    return out;
  }
  return String(value);
}

function cleanJsonObject(value) {
  const cleaned = cleanJsonValue(value);
  return cleaned && typeof cleaned === 'object' && !Array.isArray(cleaned) ? cleaned : {};
}

function safeJsonText(value) {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function probePythonExecutable(cmd, baseArgs = []) {
  return new Promise((resolve) => {
    try {
      execFile(
        cmd,
        [...baseArgs, '--version'],
        { timeout: 2500, windowsHide: true, encoding: 'utf8' },
        (err, stdout, stderr) => {
          if (err) {
            resolve(false);
            return;
          }
          const out = `${stdout || ''} ${stderr || ''}`;
          resolve(/Python\s+3\./i.test(out));
        },
      );
    } catch {
      resolve(false);
    }
  });
}

async function resolvePythonInvocation(preferredBin) {
  const candidates = [];
  const seen = new Set();
  const pushCand = (cmd, prefixArgs = []) => {
    const key = `${cmd}\0${prefixArgs.join('\0')}`;
    if (!cmd || seen.has(key)) return;
    seen.add(key);
    candidates.push({ cmd, prefixArgs });
  };

  pushCand(preferredBin);
  if (process.platform === 'win32') {
    pushCand('python');
    pushCand('py', ['-3']);
    for (const fixed of ['C:\\python\\python.exe', 'C:\\Python312\\python.exe', 'C:\\Python311\\python.exe', 'C:\\Python310\\python.exe']) {
      if (fs.existsSync(fixed)) pushCand(fixed);
    }
    pushCand('python3');
  } else {
    pushCand('python3');
    pushCand('python');
  }

  for (const cand of candidates) {
    if (await probePythonExecutable(cand.cmd, cand.prefixArgs)) {
      return cand;
    }
  }
  return { cmd: preferredBin || 'python', prefixArgs: [] };
}

async function waitForBridge(client, timeoutMs = 8000, isExited = () => false) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const h = await client.health();
    if (h.ok) return true;
    if (isExited()) return false;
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

  const log = ctx?.logger || null;
  const client = new BridgeClient(config.bridgeUrl);
  let childProc = null;
  let stderrBuf = '';
  let bridgeStartPromise = null;
  let lastSessionId = null;
  let lastUserSessionId = null;

  // 每个会话的实时上下文缓冲（用于配对 DSH session/event 的 user/message 与 tool/call ↔ tool/result）
  const sessionPrompts = new Map();       // sid -> latest user prompt
  const sessionTitles = new Map();        // sid -> human-readable conversation title
  const pendingToolCalls = new Map();     // sid -> Map<callId, { tool, args }>

  async function ensureBridge() {
    const h = await client.health();
    if (h.ok) return true;
    if (!config.autoStartBridge) return false;
    if (bridgeStartPromise) return await bridgeStartPromise;

    bridgeStartPromise = (async () => {
      try {
        const url = new URL(config.bridgeUrl);
        const port = url.port || '8780';
        const host = url.hostname || '127.0.0.1';
        const awjScript = path.join(config.repoRoot, 'awj.py');
        const runsPath = path.isAbsolute(config.runsDir)
          ? config.runsDir
          : path.join(config.repoRoot, config.runsDir);
        const py = await resolvePythonInvocation(config.pythonBin);
        let exited = false;
        stderrBuf = '';

        childProc = spawn(
          py.cmd,
          [...py.prefixArgs, awjScript, 'live-ui', '--rt-runs', runsPath, '--host', host, '--port', String(port)],
          { cwd: config.repoRoot, stdio: ['ignore', 'ignore', 'pipe'], windowsHide: true },
        );
        childProc.stderr?.on('data', (chunk) => {
          stderrBuf = (stderrBuf + String(chunk)).slice(-4096);
        });
        childProc.on('error', (err) => {
          exited = true;
          log?.warn?.(`[agent-work-judge] failed to spawn python bridge (${py.cmd}): ${err.message}`);
        });
        childProc.on('exit', () => {
          exited = true;
        });
        childProc.unref?.();
        const ok = await waitForBridge(client, 8000, () => exited);
        if (!ok) {
          log?.warn?.(
            `[agent-work-judge] python bridge did not become healthy at ${config.bridgeUrl}` +
              (stderrBuf.trim() ? `: ${stderrBuf.trim().slice(-400)}` : ''),
          );
        }
        return ok;
      } finally {
        bridgeStartPromise = null;
      }
    })();

    return await bridgeStartPromise;
  }

  const readyPromise = ensureBridge().catch((err) => {
    log?.warn?.(`[agent-work-judge] ensureBridge error: ${err?.message || err}`);
    return false;
  });

  const safeRun = async (label, fn) => {
    try {
      const ready = await readyPromise;
      if (!ready && config.autoStartBridge) {
        await ensureBridge();
      }
      return await fn();
    } catch (err) {
      log?.warn?.(`[agent-work-judge] ${label} failed: ${err?.message || err}`);
      return { ok: false, error: String(err?.message || err) };
    }
  };

  const registerListener = (eventName, handler) => {
    if (typeof ctx?.on !== 'function') return undefined;
    try {
      if (typeof ctx?.effect === 'function') {
        return ctx.effect(() => ctx.on(eventName, handler), `agent-work-judge: ${eventName}`);
      }
      return ctx.on(eventName, handler);
    } catch (err) {
      log?.warn?.(`[agent-work-judge] listener ${eventName} registration failed: ${err?.message || err}`);
      return undefined;
    }
  };

  const noteSession = (sid, { isBackground = false } = {}) => {
    if (sid && sid !== 'dsh-default') {
      lastSessionId = sid;
      if (!isBackground && !isBackgroundSessionId(sid)) {
        lastUserSessionId = sid;
      }
    }
    return sid;
  };

  async function resolveTargetSessionId(args, exec) {
    const explicit = typeof args?.session_id === 'string' ? args.session_id.trim() : '';
    if (explicit) return sanitizeSessionId(explicit);
    const fromExec =
      exec?.session?.id ??
      exec?.agent?.session?.id ??
      exec?.agent?.id ??
      exec?.sessionId;
    if (typeof fromExec === 'string' && fromExec.trim()) {
      return sanitizeSessionId(fromExec.trim());
    }
    if (lastUserSessionId) return lastUserSessionId;
    if (lastSessionId) return lastSessionId;
    try {
      const listed = await client.listSessions();
      const sessions = Array.isArray(listed?.sessions) ? listed.sessions : [];
      const preferred =
        sessions.find((s) => s?.agent_id !== 'dsh-subagent' && !isBackgroundSessionId(s?.session_id)) ||
        sessions[0];
      const first = preferred?.session_id;
      if (typeof first === 'string' && first.trim()) return sanitizeSessionId(first.trim());
    } catch {
      // ignore fallback error
    }
    return null;
  }

  // ---------------------------------------------------------------- 1A. 原生 DSH 0.3+ session/event 协议适配
  registerListener('session/event', (session, event) => {
    try {
      const type = event?.type;
      if (!type) return undefined;
      const rawSid = session?.header?.id ?? session?.id ?? event?.sessionId;
      const isSubagent = session?.header?.origin === 'subagent';
      const sid = noteSession(sanitizeSessionId(rawSid), { isBackground: isSubagent });
      const agentId = isSubagent ? 'dsh-subagent' : 'dsh-agent';
      const nativeTitle = String(session?.header?.title || session?.title || session?.name || '').trim();
      if (nativeTitle && !sessionTitles.has(sid)) {
        sessionTitles.set(sid, nativeTitle);
      }
      const data = event?.data || {};

      if (type === 'user/message') {
        const prompt = stripSystemReminders(extractBlocksText(data?.message?.content ?? data?.content));
        if (prompt) {
          sessionPrompts.set(sid, prompt);
          if (!sessionTitles.has(sid)) {
            sessionTitles.set(sid, prompt.split(/\r?\n/)[0].slice(0, 60));
          }
        }
        return undefined;
      }

      if (type === 'tool/call') {
        const toolName = String(data?.name || 'tool');
        const observer = isObserverTool(toolName);
        const args = parseToolArgs(data?.arguments);
        const callId = String(data?.callId || `call-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
        let pending = pendingToolCalls.get(sid);
        if (!pending) {
          pending = new Map();
          pendingToolCalls.set(sid, pending);
        }
        // 即使为 AWJ 自身观测工具，也必须登记 callId -> observer=true，
        // 否则 DSH 在 tool/result 仅携带 toolCallId（不带 toolName）时会回退为 "tool" 绕过过滤。
        pending.set(callId, { tool: toolName, args, observer });
        if (observer) return undefined;
        if (config.enforce) {
          return safeRun('session/event:tool/call:preflight', () =>
            client.check({
              session_id: sid,
              agent_id: agentId,
              check_type: 'tool',
              enforce: true,
              tool: toolName,
              args,
            }),
          );
        }
        return undefined;
      }

      if (type === 'tool/result') {
        const msg = data?.message || {};
        const callId = msg?.toolCallId ?? msg?.source?.callId ?? data?.callId;
        const pending = pendingToolCalls.get(sid);
        const matched = callId && pending?.get(String(callId));
        if (callId && pending) pending.delete(String(callId));
        const toolName = String(matched?.tool || msg?.source?.toolName || data?.name || 'tool');
        const resultText =
          extractBlocksText(msg?.content ?? data?.content) ||
          (msg?.isError ? '[tool_error]' : '');
        if (matched?.observer || isObserverTool(toolName) || isObserverToolOutput(resultText)) {
          return undefined;
        }
        const args = matched?.args ?? {};
        const isMilestone = !msg?.isError && MILESTONE_TOOLS.has(toolName.toLowerCase());
        return safeRun('session/event:tool/result', async () => {
          const res = await client.ingest({
            session_id: sid,
            agent_id: agentId,
            session_title: sessionTitles.get(sid) || '',
            task_summary: sessionPrompts.get(sid) || '',
            event_type: 'tool_call',
            enforce: config.enforce,
            tool: toolName,
            args,
            result: resultText,
          });
          if (isMilestone && res?.ok !== false) {
            const target = String(args?.file_path || args?.path || args?.target || '');
            await client.ingest({
              session_id: sid,
              agent_id: agentId,
              event_type: 'progress',
              kind: 'tool_milestone',
              detail: { tool: toolName, target },
            });
          }
          return res;
        });
      }

      if (type === 'assistant/message') {
        const output = extractBlocksText(data?.message?.content ?? data?.content);
        const usage = normalizeUsage(data?.usage);
        const model = data?.model || data?.route?.model || 'deepseek-chat';
        const prompt = sessionPrompts.get(sid) || '';
        return safeRun('session/event:assistant/message', () =>
          client.ingest({
            session_id: sid,
            agent_id: agentId,
            session_title: sessionTitles.get(sid) || '',
            task_summary: prompt,
            event_type: 'llm_call',
            enforce: config.enforce,
            requested_model: model,
            served_model: model,
            prompt,
            output,
            usage,
          }),
        );
      }

      if (type === 'todo/write' || type === 'goal/change') {
        return safeRun(`session/event:${type}`, () =>
          client.ingest({
            session_id: sid,
            agent_id: agentId,
            event_type: 'progress',
            kind: type,
            detail: data,
          }),
        );
      }

      if (type === 'turn/end') {
        const pending = pendingToolCalls.get(sid);
        const dangling = pending
          ? [...pending.values()].filter((item) => !item.observer && !isObserverTool(item.tool))
          : [];
        pendingToolCalls.delete(sid);
        const reasonKind = data?.reason?.kind;
        return safeRun('session/event:turn/end', async () => {
          for (const item of dangling) {
            await client.ingest({
              session_id: sid,
              agent_id: agentId,
              event_type: 'tool_call',
              enforce: config.enforce,
              tool: item.tool,
              args: item.args,
              result: '',
            });
          }
          if (reasonKind === 'completed' || reasonKind === 'error' || reasonKind === 'aborted') {
            return await client.ingest({
              session_id: sid,
              agent_id: agentId,
              event_type: 'session_end',
              auto_awj: Boolean(config.autoAwjOnSessionEnd && reasonKind === 'completed'),
            });
          }
          return { ok: true };
        });
      }

      return undefined;
    } catch (err) {
      log?.warn?.(`[agent-work-judge] session/event handler error: ${err?.message || err}`);
      return undefined;
    }
  });

  // ---------------------------------------------------------------- 1B. 兼容直连事件协议（mock / 自定义宿主）
  registerListener('tool/before', (ev = {}) =>
    safeRun('tool/before', () => {
      const sid = noteSession(sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id));
      return client.check({
        session_id: sid,
        agent_id: ev.agentId || ev.agent_id || 'dsh-agent',
        check_type: 'tool',
        enforce: ev.enforce ?? config.enforce,
        tool: ev.tool || ev.name || 'tool',
        args: ev.args ?? ev.input ?? {},
      });
    }),
  );

  registerListener('tool/after', (ev = {}) =>
    safeRun('tool/after', () => {
      const toolName = String(ev.tool || ev.name || 'tool');
      const resultVal = ev.result ?? ev.output ?? '';
      if (isObserverTool(toolName) || isObserverToolOutput(typeof resultVal === 'string' ? resultVal : '')) {
        return { ok: true, skipped: 'observer_tool' };
      }
      const sid = noteSession(sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id));
      return client.ingest({
        session_id: sid,
        agent_id: ev.agentId || ev.agent_id || 'dsh-agent',
        event_type: 'tool_call',
        enforce: config.enforce,
        tool: toolName,
        args: ev.args ?? ev.input ?? {},
        result: resultVal,
      });
    }),
  );

  registerListener('llm/response', (ev = {}) =>
    safeRun('llm/response', () => {
      const sid = noteSession(sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id));
      const cleanPrompt = stripSystemReminders(ev.prompt || '') || sessionPrompts.get(sid) || '';
      return client.ingest({
        session_id: sid,
        agent_id: ev.agentId || ev.agent_id || 'dsh-agent',
        event_type: 'llm_call',
        enforce: config.enforce,
        requested_model: ev.requestedModel || ev.model || 'deepseek-chat',
        served_model: ev.servedModel || ev.response?.model || ev.model || 'deepseek-chat',
        prompt: cleanPrompt,
        output: ev.output || ev.text || '',
        usage: normalizeUsage(ev.usage || ev.response?.usage),
        request: ev.request,
        response: ev.response,
      });
    }),
  );

  registerListener('session/progress', (ev = {}) =>
    safeRun('session/progress', () => {
      const sid = noteSession(sanitizeSessionId(ev.sessionId || ev.session_id));
      return client.ingest({
        session_id: sid,
        event_type: 'progress',
        kind: ev.kind || 'step',
        detail: ev.detail ?? {},
      });
    }),
  );

  registerListener('session/ended', (ev = {}) =>
    safeRun('session/ended', () => {
      const sid = sanitizeSessionId(ev.sessionId || ev.session_id || ev.session?.id);
      sessionPrompts.delete(sid);
      pendingToolCalls.delete(sid);
      return client.ingest({
        session_id: sid,
        event_type: 'session_end',
        auto_awj: Boolean(config.autoAwjOnSessionEnd),
      });
    }),
  );

  // ---------------------------------------------------------------- 2. 注册原生 DSH 0.3+ Agent 工具（零外部依赖，严格符合 assertToolDefinition 契约）
  const SESSION_ID_PARAMETERS = {
    type: 'object',
    additionalProperties: false,
    properties: {
      session_id: {
        type: 'string',
        description: 'Session ID to inspect. Optional: defaults to the current DSH session or latest active session.',
      },
    },
  };

  const buildToolDefinitions = () => [
    {
      name: 'awj_session_status',
      description:
        'Query live Agent Work Judge security alerts (SEC-01~05), SPRT/CUSUM drift telemetry, RuntimeGuard status, ' +
        'and KPI metrics for a session. Omit `session_id` to inspect the current or latest session.',
      parameters: SESSION_ID_PARAMETERS,
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            ok: { type: 'boolean' },
            session_id: { type: 'string' },
            status: { type: 'string' },
            error: { type: 'string' },
            metrics: { type: 'object', properties: {}, additionalProperties: true },
            guard_state: { type: 'object', properties: {}, additionalProperties: true },
            statistical_monitor: { type: 'object', properties: {}, additionalProperties: true },
            alerts: {
              type: 'array',
              items: {
                type: 'object',
                additionalProperties: false,
                properties: {
                  rule_id: { type: 'string' },
                  level: { type: 'string' },
                  category: { type: 'string' },
                  action: { type: 'string' },
                },
                required: ['rule_id', 'level', 'category', 'action'],
              },
            },
          },
          required: ['ok'],
        },
        render: (_args, value) => {
          if (!value || value.ok === false) {
            return [{ type: 'text', text: `AWJ session status error: ${value?.error || 'unknown error'}` }];
          }
          const m = value.metrics || {};
          const g = value.guard_state || {};
          const sm = value.statistical_monitor || {};
          const redactInfo = g.storage_redaction_enabled !== false
            ? `, storage_redaction=ON(redacted=${g.secrets_redacted_total ?? m.secrets_redacted ?? 0})`
            : '';
          const head = `Session ${value.session_id} [${value.status || 'unknown'}] — calls=${m.call_count ?? 0}, tools=${m.tool_count ?? 0}, alerts=${m.alert_count ?? 0}, drift=${sm.status || 'normal'}${redactInfo}`;
          return [{ type: 'text', text: `${head}\n${safeJsonText(value)}` }];
        },
      },
      presentCall: (args) => ({
        card: 'generic',
        title: args?.session_id ? `AWJ status (${args.session_id})` : 'Inspect AWJ session status',
      }),
      execute: async (args, exec) =>
        safeRun('tool:awj_session_status', async () => {
          const sid = await resolveTargetSessionId(args || {}, exec);
          if (!sid) return { ok: false, error: 'no active AWJ session found' };
          const st = await client.getSession(sid);
          if (!st) return { ok: false, error: `session not found: ${sid}` };
          return cleanJsonObject({
            ok: true,
            session_id: String(st.session_id || sid),
            status: String(st.status || 'active'),
            metrics: cleanJsonObject(st.metrics),
            guard_state: cleanJsonObject(st.guard_state),
            statistical_monitor: cleanJsonObject(st.statistical_monitor),
            alerts: (Array.isArray(st.events) ? st.events : []).map((e) => ({
              rule_id: String(e?.rule_id ?? ''),
              level: String(e?.level ?? ''),
              category: String(e?.category ?? ''),
              action: String(e?.action_taken ?? ''),
            })),
          });
        }),
    },
    {
      name: 'awj_algorithm_profile',
      description:
        'Inspect AST-detected algorithms, extracted hyperparameters, inferred agent paradigms, and method consistency ' +
        'diagnostics for a session. Omit `session_id` to inspect the current or latest session.',
      parameters: SESSION_ID_PARAMETERS,
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            ok: { type: 'boolean' },
            session_id: { type: 'string' },
            error: { type: 'string' },
            algorithm_profile: { type: 'object', properties: {}, additionalProperties: true },
          },
          required: ['ok'],
        },
        render: (_args, value) => {
          if (!value || value.ok === false) {
            return [{ type: 'text', text: `AWJ algorithm profile error: ${value?.error || 'unknown error'}` }];
          }
          const ap = value.algorithm_profile || {};
          const names = (ap.actual_algorithms || []).map((a) => a.name || a.algo_id).filter(Boolean);
          const head = `Session ${value.session_id} algorithms (${names.length}): ${names.length ? names.join(', ') : 'none'} | consistency=${ap.method_consistency_ok !== false ? 'OK' : 'MISMATCH'}`;
          return [{ type: 'text', text: `${head}\n${safeJsonText(value)}` }];
        },
      },
      presentCall: (args) => ({
        card: 'generic',
        title: args?.session_id ? `AWJ algorithm profile (${args.session_id})` : 'Profile session algorithms',
      }),
      execute: async (args, exec) =>
        safeRun('tool:awj_algorithm_profile', async () => {
          const sid = await resolveTargetSessionId(args || {}, exec);
          if (!sid) return { ok: false, error: 'no active AWJ session found' };
          const st = await client.getSession(sid);
          if (!st) return { ok: false, error: `session not found: ${sid}` };
          return cleanJsonObject({
            ok: true,
            session_id: String(st.session_id || sid),
            algorithm_profile: cleanJsonObject(st.algorithm_profile),
          });
        }),
    },
    {
      name: 'awj_auto_judge',
      description:
        'Export a live session to an AWJ evidence case and run Neuro-Symbolic auto-judge to produce judgement.json ' +
        'and report.html. Omit `session_id` to audit the current or latest session.',
      parameters: SESSION_ID_PARAMETERS,
      output: {
        schema: {
          type: 'object',
          additionalProperties: false,
          properties: {
            ok: { type: 'boolean' },
            session_id: { type: 'string' },
            error: { type: 'string' },
            rounds: { type: 'integer' },
            case_dir: { type: 'string' },
            run_dir: { type: 'string' },
            judgement_path: { oneOf: [{ type: 'string' }, { type: 'null' }] },
            report_html: { oneOf: [{ type: 'string' }, { type: 'null' }] },
            report_url: { type: 'string' },
            overall: { type: 'object', properties: {}, additionalProperties: true },
            errors: { type: 'array', items: { type: 'string' } },
          },
          required: ['ok'],
        },
        render: (_args, value) => {
          if (!value || value.ok === false) {
            const msg = (Array.isArray(value?.errors) && value.errors[0]) || value?.error || 'auto-judge failed';
            return [{ type: 'text', text: `AWJ auto-judge failed: ${msg}\n${safeJsonText(value)}` }];
          }
          const ov = value.overall || {};
          const head = `AWJ auto-judge ${value.session_id || ''}: verdict=${ov.verdict || 'UNKNOWN'} severity=${ov.severity || 'N/A'} report=${value.report_url || ''}`;
          return [{ type: 'text', text: `${head}\n${safeJsonText(value)}` }];
        },
      },
      presentCall: (args) => ({
        card: 'generic',
        title: args?.session_id ? `AWJ auto-judge (${args.session_id})` : 'Run AWJ auto-judge',
      }),
      execute: async (args, exec) =>
        safeRun('tool:awj_auto_judge', async () => {
          const sid = await resolveTargetSessionId(args || {}, exec);
          if (!sid) return { ok: false, error: 'no active AWJ session found' };
          const result = await client.runAutoJudge(sid);
          if (!result || typeof result !== 'object') {
            return { ok: false, session_id: sid, error: 'empty response from AWJ bridge' };
          }
          const out = {
            ok: Boolean(result.ok),
            session_id: sid,
            report_url: client.reportUrl(sid),
          };
          if (typeof result.error === 'string' && result.error) out.error = result.error;
          if (Number.isInteger(result.rounds)) out.rounds = result.rounds;
          if (typeof result.case_dir === 'string') out.case_dir = result.case_dir;
          if (typeof result.run_dir === 'string') out.run_dir = result.run_dir;
          if (result.judgement_path === null || typeof result.judgement_path === 'string') {
            out.judgement_path = result.judgement_path;
          }
          if (result.report_html === null || typeof result.report_html === 'string') {
            out.report_html = result.report_html;
          }
          if (result.overall && typeof result.overall === 'object') {
            out.overall = cleanJsonObject(result.overall);
          }
          if (Array.isArray(result.errors)) {
            out.errors = result.errors.map((e) => String(e));
          }
          return cleanJsonObject(out);
        }),
    },
  ];

  const registerTools = (toolsSvc, ownerCtx) => {
    if (!toolsSvc || typeof toolsSvc.register !== 'function') return;
    const defs = buildToolDefinitions();
    for (const def of defs) {
      try {
        if (typeof ownerCtx?.effect === 'function') {
          ownerCtx.effect(() => {
            try {
              return toolsSvc.register(def);
            } catch (err) {
              log?.error?.(`[agent-work-judge] failed to register tool "${def.name}": ${err?.message || err}`);
              return () => {};
            }
          }, `agent-work-judge: ${def.name}`);
        } else {
          toolsSvc.register(def);
        }
      } catch (err) {
        log?.error?.(`[agent-work-judge] failed to bind tool "${def.name}": ${err?.message || err}`);
      }
    }
  };

  if (typeof ctx?.inject === 'function') {
    ctx.inject(['tools'], (subCtx) => {
      registerTools(subCtx.tools, subCtx);
    });
  } else if (typeof ctx?.get === 'function') {
    registerTools(ctx.get('tools'), ctx);
  } else if (ctx?.tools) {
    registerTools(ctx.tools, ctx);
  }

  // ---------------------------------------------------------------- 3. Cordis 卸载清理
  const cleanup = () => {
    sessionPrompts.clear();
    pendingToolCalls.clear();
    if (childProc && !childProc.killed) {
      try {
        childProc.kill();
      } catch {
        // ignore
      }
      childProc = null;
    }
  };

  if (typeof ctx?.effect === 'function') {
    ctx.effect(() => cleanup, 'agent-work-judge: bridge cleanup');
  } else if (typeof ctx?.on === 'function') {
    ctx.on('dispose', cleanup);
  }

  return {
    client,
    readyPromise,
    preflightCheck: (sessionId, tool, args) =>
      safeRun('preflightCheck', () =>
        client.check({
          session_id: sanitizeSessionId(sessionId),
          check_type: 'tool',
          enforce: true,
          tool,
          args,
        }),
      ),
  };
}
