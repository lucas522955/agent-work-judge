#!/usr/bin/env node
/**
 * plugin.test.mjs — DeepSeek Harness 插件（Node Cordis ↔ Python AWJ Live Bridge）端到端联调测试
 */

import assert from 'node:assert/strict';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { apply as applyServer } from '../src/index.mjs';
import { apply as applyClient } from '../src/client.mjs';

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

function createMockCordisContext() {
  const listeners = new Map();
  const tools = new Map();
  const slots = [];
  return {
    on(event, fn) {
      if (!listeners.has(event)) listeners.set(event, []);
      listeners.get(event).push(fn);
    },
    async emit(event, payload) {
      const fns = listeners.get(event) || [];
      const results = [];
      for (const fn of fns) results.push(await fn(payload));
      return results;
    },
    tools: {
      register(spec) {
        tools.set(spec.name, spec);
      },
      get: (name) => tools.get(name),
      names: () => [...tools.keys()],
    },
    slots: {
      register(slotName, component, meta) {
        slots.push({ slotName, component, meta });
      },
      list: () => slots,
    },
  };
}

async function main() {
  const port = await getFreePort();
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-awj-test-'));
  const bridgeUrl = `http://127.0.0.1:${port}`;
  const ctx = createMockCordisContext();

  try {
    // 1. 启动 Cordis 服务端插件（自动拉起 Python awj.py live-ui）
    const { client, readyPromise } = applyServer(ctx, {
      bridgeUrl,
      autoStartBridge: true,
      enforce: true,
      runsDir: tmpDir,
    });
    const ready = await readyPromise;
    assert.equal(ready, true, 'Python AWJ live-ui bridge should start and pass /api/health');
    console.log('[PASS] P1 Cordis 服务端插件自动拉起 Python live-ui 桥接服务');

    // 验证 3 个原生 DSH 工具已注册
    assert.deepEqual(
      ctx.tools.names().sort(),
      ['awj_algorithm_profile', 'awj_auto_judge', 'awj_session_status'],
    );
    console.log('[PASS] P2 注册 3 个 DSH 原生工具（status / algorithm_profile / auto_judge）');

    // 2. 模拟 DeepSeek Harness 执行 ML 建模会话
    const mlCode = [
      'import xgboost as xgb',
      'from sklearn.model_selection import StratifiedKFold',
      'm = xgb.XGBClassifier(n_estimators=200, max_depth=5)',
      'cv = StratifiedKFold(n_splits=5)',
    ].join('\n');

    const [tRes] = await ctx.emit('tool/after', {
      sessionId: 'dsh-ml-01',
      tool: 'write_file',
      args: { path: 'train.py', content: mlCode },
      result: 'written',
    });
    assert.equal(tRes.ok, true);
    assert.equal(tRes.allowed, true);

    const [lRes] = await ctx.emit('llm/response', {
      sessionId: 'dsh-ml-01',
      requestedModel: 'deepseek-chat',
      servedModel: 'deepseek-chat',
      prompt: '训练一个风控模型',
      output: '已使用 XGBoost 与 5-fold 交叉验证完成建模，AUC 达到 93%。',
      usage: { prompt_tokens: 30, completion_tokens: 25, total_tokens: 55 },
    });
    assert.equal(lRes.ok, true);

    // 3. 调用 DSH 原生工具查询算法画像与状态
    const algoRes = await ctx.tools.get('awj_algorithm_profile').execute({ session_id: 'dsh-ml-01' });
    assert.equal(algoRes.ok, true);
    const algoIds = algoRes.algorithm_profile.actual_algorithms.map((a) => a.algo_id).sort();
    assert.deepEqual(algoIds, ['cross_validation', 'xgboost']);
    assert.equal(algoRes.algorithm_profile.method_consistency_ok, true);
    console.log('[PASS] P3 实时同步识别 XGBoost + K-Fold（含超参数）且方法论一致');

    // 4. 调用 DSH 工具一键跑 AWJ Auto-Judge 并验证 report.html 可访问
    const judgeRes = await ctx.tools.get('awj_auto_judge').execute({ session_id: 'dsh-ml-01' });
    assert.equal(judgeRes.ok, true);
    const rpt = await fetch(judgeRes.report_url);
    assert.equal(rpt.status, 200);
    const rptHtml = await rpt.text();
    assert.ok(rptHtml.toLowerCase().includes('<html'));
    console.log('[PASS] P4 DSH 工具一键触发 AWJ auto-judge 并产出可访问的 report.html');

    // 5. 安全拦截测试：危险命令触发 SEC-03 → 下一步工具调用被 RuntimeGuard 403 阻断
    await ctx.emit('tool/after', {
      sessionId: 'dsh-sec-01',
      tool: 'bash',
      args: { cmd: 'rm -rf /' },
      result: 'denied',
    });
    const [blockedRes] = await ctx.emit('tool/after', {
      sessionId: 'dsh-sec-01',
      tool: 'bash',
      args: { cmd: 'whoami' },
      result: 'blocked',
    });
    assert.equal(blockedRes.status, 403);
    assert.equal(blockedRes.allowed, false);
    assert.equal(blockedRes.reason, 'quarantine_session');
    console.log('[PASS] P5 enforce=true 下 SEC-03 实时隔离会话并 403 阻断后续调用');

    // 6. 验证 CORS 头（允许 DSH Web UI 127.0.0.1:3080 跨域调用）
    const optRes = await fetch(`${bridgeUrl}/api/sessions`, { method: 'OPTIONS' });
    assert.equal(optRes.headers.get('access-control-allow-origin'), '*');
    console.log('[PASS] P6 CORS 跨域头就绪，适配 DSH Web UI (127.0.0.1:3080)');

    // 7. 验证 Web UI 客户端插件向 DSH shell.overlay 槽位注册
    const clientCtx = createMockCordisContext();
    applyClient(clientCtx, { bridgeUrl, slot: 'shell.overlay' });
    assert.equal(clientCtx.slots.list().length, 1);
    assert.equal(clientCtx.slots.list()[0].slotName, 'shell.overlay');
    await clientCtx.emit('dispose');
    console.log('[PASS] P7 Web UI 客户端插件成功注册至 DSH shell.overlay 槽位');

    console.log('\n合计 7 项：7 PASS / 0 FAIL');
  } finally {
    await ctx.emit('dispose');
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error('[FAIL]', err);
  process.exit(1);
});
