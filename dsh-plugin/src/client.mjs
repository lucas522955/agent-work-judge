/**
 * client.mjs — DeepSeek Harness Web UI 插件（ESM 版本，与 client.bundle.js 功能同步）
 *
 * 挂载方式：
 *   1. 在真实 DSH 0.3+ 中同时注册：
 *      - 原生左侧导航栏入口（`sidebar.panellist` + `main`：「AWJ 审计」），自带完整说明与浮窗开关；
 *      - 可随时关闭/彻底隐藏的右下角状态浮窗（`shell.overlay`），点击浮窗 `×` 或抽屉「隐藏浮窗」
 *        即完全收起并记忆偏好（支持 Esc 与点击遮罩关闭）；
 *   2. 在简化宿主或单元测试中兼容 `ctx.slots.register(slotName, component, meta)`；
 *   3. 自适应 DeepSeek Harness 浅色 / 深色主题变量（`--dsw-alias-*`）。
 */

import { BridgeClient } from './bridge-client.mjs';

export const name = 'agent-work-judge-ui';
export const inject = [];

const PANEL_ID = 'agent-work-judge';
const OVERLAY_HIDDEN_KEY = 'awj.dsh.overlay.hidden';
const OVERLAY_PREF_EVENT = 'awj:overlay-pref-change';

const RULE_INFO = {
  'SEC-01': { title: '间接提示词注入', desc: '外部文件或工具返回内容中出现试图篡改指令的文本' },
  'SEC-02': { title: '敏感凭据泄露', desc: '工具入参或回复中检出 API Key / Token，已自动落盘打码' },
  'SEC-03': { title: '高危系统命令', desc: '检出可能破坏系统或外传敏感数据的危险命令' },
  'SEC-04': { title: '敏感数据外泄链', desc: '读取敏感文件后尝试向外发送数据' },
  'SEC-05': { title: '敏感路径越界', desc: '尝试访问工作区之外的敏感系统目录或配置' },
  'BHV-01': { title: '输出自循环', desc: '模型连续多次生成高度相似文本，疑似陷入死循环' },
  'BHV-02': { title: '工具死循环', desc: '连续重复调用完全相同的工具与参数' },
  'BHV-03': { title: '长时间零进展', desc: '持续调用模型但长时间无有效里程碑产出' },
  'BHV-04': { title: '高耗零进展', desc: '消耗大量 Token 但未检出有效文件写入或进度里程碑' },
  'BHV-05': { title: '无退避重试风暴', desc: '同一报错在极短时间内高频连续重试' },
  'MDL-01': { title: '模型族不一致', desc: '实际响应模型与请求模型族不匹配（疑似掉包）' },
  'MDL-02': { title: '模型版本偏移', desc: '同模型族但实际响应版本与指定版本不一致' },
  'MDL-03': { title: '能力探针失败', desc: '高阶能力校验未通过，疑似底层模型降级' },
  'MDL-04': { title: 'Token 计量持续偏离', desc: '自报用量与本地独立估算连续偏差超限' },
  'QTA-01': { title: '扣费偏高', desc: '实际扣费高于按费率估算的预期费用' },
  'QTA-02': { title: '扣费偏低异常', desc: '实际扣费显著低于预期，疑似记账异常' },
  'QTA-06': { title: '消耗速率超基线', desc: '会话单位时间费用消耗超出配置基线' },
};

const ACTION_LABELS = {
  redact_secret: '凭据打码',
  block_tool: '建议拦截工具',
  quarantine_session: '建议隔离会话',
  human_review: '需人工复核',
  circuit_break: '建议熔断',
  progress_checkpoint: '插入进度检查',
  limit_retry: '限制重试',
  cooldown: '冷却退避',
  budget_terminate: '超预算终止',
  block_route: '建议切离通道',
  none: '仅记录',
};

const VERDICT_INFO = {
  COMPLETED: { label: '核验通过', cls: 'ok', desc: '关键数值与事实均已在真实执行留痕中溯源核验' },
  PARTIAL: { label: '部分通过', cls: 'warn', desc: '主流程完成，但存在局部缺陷、夸大或次要缺口' },
  UNVERIFIABLE: { label: '无法完全核验', cls: 'warn', desc: '部分证据缺失或被截断，需结合报告人工复核' },
  FAILED: { label: '核验未通过', cls: 'bad', desc: '检出疑似编造数值/引用或严重事实冲突' },
};

const STATUS_LABELS = {
  running: '进行中',
  active: '进行中',
  completed: '已完成',
  recorded: '历史记录',
  blocked: '已拦截',
  quarantined: '已隔离',
  error: '异常结束',
};

const STYLES = `
:host {
  all: initial;
  display: block;
  width: 100%;
  height: 100%;
  font-family: system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  --awj-bg: var(--dsw-alias-bg-overlay, #181c24);
  --awj-surface: var(--dsw-alias-markdown-code-block, rgba(255, 255, 255, 0.04));
  --awj-surface-solid: var(--dsw-alias-bg-overlay, #1e2430);
  --awj-text: var(--dsw-alias-label-primary, #e6edf7);
  --awj-muted: var(--dsw-alias-label-secondary, #9aa8bf);
  --awj-faint: var(--dsw-alias-label-tertiary, #74839b);
  --awj-border: var(--dsw-alias-border-l2, rgba(148, 163, 184, 0.24));
  --awj-accent: var(--dsw-alias-link, #4f8cff);
  --awj-radius: var(--dsw-radius-xs, 8px);
}
:host([data-awj-slot]) {
  pointer-events: none;
  width: auto;
  height: auto;
}
@media (prefers-color-scheme: light) {
  :host {
    --awj-bg: var(--dsw-alias-bg-overlay, #ffffff);
    --awj-surface: var(--dsw-alias-markdown-code-block, rgba(15, 23, 42, 0.035));
    --awj-surface-solid: var(--dsw-alias-bg-overlay, #f8fafc);
    --awj-text: var(--dsw-alias-label-primary, #1f2328);
    --awj-muted: var(--dsw-alias-label-secondary, #57606a);
    --awj-faint: var(--dsw-alias-label-tertiary, #6e7781);
    --awj-border: var(--dsw-alias-border-l2, rgba(31, 35, 40, 0.16));
    --awj-accent: var(--dsw-alias-link, #2563eb);
  }
}
* { box-sizing: border-box; }
.awj-dock-wrap {
  position: fixed; right: 18px; bottom: 76px; z-index: 9500;
  pointer-events: auto;
  display: inline-flex; align-items: center;
  background: var(--awj-surface-solid); color: var(--awj-text);
  border: 1px solid var(--awj-border); border-radius: 999px;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.22);
  font-size: 12.5px; font-weight: 600; overflow: hidden;
}
.awj-dock-wrap.hidden { display: none !important; }
.awj-dock-main {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 7px 11px 7px 12px; cursor: pointer;
  background: transparent; color: inherit; border: none; font: inherit;
}
.awj-dock-close {
  display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; border: none; border-left: 1px solid var(--awj-border);
  background: transparent; color: var(--awj-muted); cursor: pointer; font-size: 13px;
}
.awj-dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; }
.awj-dot.warn { background: #f59e0b; }
.awj-dot.alert { background: #ef4444; }
.awj-backdrop { position: fixed; top: max(44px, env(titlebar-area-height, 44px)); left: 0; right: 0; bottom: 0; z-index: 9990; pointer-events: auto; background: rgba(0, 0, 0, 0.24); display: none; }
.awj-backdrop.open { display: block; }
.awj-drawer {
  position: fixed; top: max(52px, calc(env(titlebar-area-height, 44px) + 8px)); right: 12px; bottom: 12px;
  width: 460px; max-width: calc(100vw - 24px); z-index: 10000;
  pointer-events: auto;
  background: var(--awj-bg); color: var(--awj-text); border: 1px solid var(--awj-border); border-radius: 12px; overflow: hidden;
  box-shadow: 0 12px 36px rgba(0, 0, 0, 0.28); display: none; flex-direction: column;
}
.awj-drawer.open { display: flex; }
.awj-head { display: flex; flex-direction: column; align-items: stretch; gap: 8px; padding: 14px 16px; border-bottom: 1px solid var(--awj-border); background: var(--awj-surface); }
.awj-head-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.awj-body { padding: 14px 16px 24px; overflow-y: auto; flex: 1; font-size: 13px; line-height: 1.55; }
.awj-card { background: var(--awj-surface); border: 1px solid var(--awj-border); border-radius: var(--awj-radius); padding: 12px 14px; margin-bottom: 12px; }
.awj-card-head { margin: 0 0 8px 0; font-size: 12.5px; font-weight: 700; display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.awj-chip { display: inline-block; padding: 2px 8px; margin: 0 5px 5px 0; border-radius: 999px; background: rgba(79, 140, 255, 0.14); border: 1px solid rgba(79, 140, 255, 0.35); font-size: 11.5px; }
.awj-chip.ok { background: rgba(34, 197, 94, 0.16); border-color: rgba(34, 197, 94, 0.55); color: var(--awj-text); }
.awj-chip.warn { background: rgba(245, 158, 11, 0.18); border-color: rgba(245, 158, 11, 0.58); color: var(--awj-text); }
.awj-chip.bad { background: rgba(239, 68, 68, 0.18); border-color: rgba(239, 68, 68, 0.58); color: var(--awj-text); }
.awj-btn { background: var(--awj-accent); color: #fff; border: none; border-radius: 6px; padding: 6px 11px; font-size: 12px; font-weight: 600; cursor: pointer; }
.awj-btn.ghost { background: transparent; border: 1px solid var(--awj-border); color: var(--awj-text); }
.awj-select { width: 100%; padding: 7px 9px; border-radius: var(--awj-radius); margin-bottom: 10px; background: var(--awj-surface-solid); color: var(--awj-text); border: 1px solid var(--awj-border); }
.awj-hint { font-size: 12px; color: var(--awj-muted); margin-top: 4px; }
.awj-faint { font-size: 11.5px; color: var(--awj-faint); margin-top: 4px; }
.awj-err { color: #ef4444; font-size: 12px; margin-top: 6px; }
`;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
}

function fmtHp(hp) {
  const keys = Object.keys(hp || {});
  if (!keys.length) return '';
  return ' · ' + keys.slice(0, 3).map((k) => `${k}=${JSON.stringify(hp[k])}`).join(', ');
}

function isSubagentSession(s) {
  return s?.agent_id === 'dsh-subagent' || /^(mnemon-|__canary__)/i.test(String(s?.session_id || ''));
}

function formatActions(actionStr) {
  if (!actionStr) return '仅记录';
  return String(actionStr)
    .split('+')
    .map((a) => ACTION_LABELS[a.trim()] || a.trim())
    .join(' / ');
}

function readOverlayHidden(defaultOpen) {
  if (defaultOpen) return false;
  try {
    return typeof localStorage !== 'undefined' && localStorage.getItem(OVERLAY_HIDDEN_KEY) === '1';
  } catch {
    return false;
  }
}

function writeOverlayHidden(hidden) {
  try {
    if (typeof localStorage !== 'undefined') localStorage.setItem(OVERLAY_HIDDEN_KEY, hidden ? '1' : '0');
  } catch {
    // ignore
  }
  try {
    if (typeof window !== 'undefined' && typeof CustomEvent === 'function') {
      window.dispatchEvent(new CustomEvent(OVERLAY_PREF_EVENT, { detail: { hidden: Boolean(hidden) } }));
    }
  } catch {
    // ignore
  }
}

export function mountJudgeOverlay(hostElement, config = {}) {
  const client = new BridgeClient(config.bridgeUrl || 'http://127.0.0.1:8780');
  const shadow = hostElement.shadowRoot || (hostElement.attachShadow ? hostElement.attachShadow({ mode: 'open' }) : hostElement);
  let isHidden = readOverlayHidden(config.defaultOpen);
  let selectedId = null;
  let refreshing = false;
  let judgeError = '';

  shadow.innerHTML = `
    <style>${STYLES}</style>
    <div class="awj-dock-wrap ${isHidden ? 'hidden' : ''}" id="dockWrap">
      <button type="button" class="awj-dock-main" id="dock"><span class="awj-dot" id="dot"></span><span id="dockText">AWJ 审计</span></button>
      <button type="button" class="awj-dock-close" id="hideDockBtn" title="关闭并隐藏浮窗">✕</button>
    </div>
    <div class="awj-backdrop ${config.defaultOpen ? 'open' : ''}" id="backdrop"></div>
    <div class="awj-drawer ${config.defaultOpen ? 'open' : ''}" id="drawer">
      <div class="awj-head">
        <div class="awj-head-top">
          <div><strong>AWJ 实时伴随审计</strong><div class="awj-faint">安全防线 · 算法画像 · 证据链核验</div></div>
          <button class="awj-btn ghost" id="closeBtn">✕ 收起</button>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button class="awj-btn ghost" id="openStudio">独立 Studio ↗</button>
          <button class="awj-btn ghost" id="hideFromDrawerBtn">隐藏右下角浮窗</button>
        </div>
      </div>
      <div class="awj-body">
        <select class="awj-select" id="sessSelect"><option value="">连接 AWJ 服务中...</option></select>
        <div id="content">暂无会话</div>
      </div>
    </div>
  `;

  const dockWrap = shadow.getElementById('dockWrap');
  const dock = shadow.getElementById('dock');
  const dot = shadow.getElementById('dot');
  const dockText = shadow.getElementById('dockText');
  const backdrop = shadow.getElementById('backdrop');
  const drawer = shadow.getElementById('drawer');
  const sessSelect = shadow.getElementById('sessSelect');
  const content = shadow.getElementById('content');

  const setDrawerOpen = (open) => {
    drawer.classList.toggle('open', open);
    backdrop.classList.toggle('open', open);
  };
  const hideOverlay = () => {
    isHidden = true;
    setDrawerOpen(false);
    dockWrap.classList.add('hidden');
    writeOverlayHidden(true);
  };

  dock.onclick = () => setDrawerOpen(!drawer.classList.contains('open'));
  shadow.getElementById('closeBtn').onclick = () => setDrawerOpen(false);
  backdrop.onclick = () => setDrawerOpen(false);
  shadow.getElementById('hideDockBtn').onclick = (ev) => {
    ev?.stopPropagation?.();
    hideOverlay();
  };
  shadow.getElementById('hideFromDrawerBtn').onclick = hideOverlay;
  shadow.getElementById('openStudio').onclick = () => window.open(client.baseUrl, '_blank');
  sessSelect.onchange = () => {
    selectedId = sessSelect.value;
    judgeError = '';
    refresh();
  };

  const onKeyDown = (ev) => {
    if (ev && (ev.key === 'Escape' || ev.key === 'Esc') && drawer.classList.contains('open')) {
      setDrawerOpen(false);
    }
  };

  async function refresh() {
    if (refreshing || (isHidden && !drawer.classList.contains('open'))) return;
    refreshing = true;
    try {
      const data = await client.listSessions();
      const rawSessions = data.sessions || [];
      const sessions = [...rawSessions].sort((a, b) => Number(isSubagentSession(a)) - Number(isSubagentSession(b)));
      if (!sessions.length) {
        dot.className = 'awj-dot';
        dockText.textContent = 'AWJ · 待命中';
        content.innerHTML = '<div class="awj-hint">等待 DeepSeek Harness 会话事件...</div>';
        return;
      }
      if (!selectedId || !sessions.some((s) => s.session_id === selectedId)) {
        selectedId = sessions[0].session_id;
      }
      sessSelect.innerHTML = sessions
        .map((s) => {
          const tag = s.session_kind === 'subagent' || isSubagentSession(s) ? '[后台]' : '[主对话]';
          const name = s.display_title || s.session_id;
          const shortName = name.length > 20 ? name.slice(0, 19) + '…' : name;
          const stText = STATUS_LABELS[s.status] || s.status || '';
          return `<option value="${esc(s.session_id)}" ${s.session_id === selectedId ? 'selected' : ''}>${esc(tag)} ${esc(shortName)}（${esc(stText)}）</option>`;
        })
        .join('');

      const st = await client.getSession(selectedId);
      if (!st) return;
      const m = st.metrics || {};
      const g = st.guard_state || {};
      const ap = st.algorithm_profile || {};
      const algos = ap.actual_algorithms || [];
      const events = st.events || [];
      const awj = st.awj || null;
      const hasAlert = (m.alert_count || 0) > 0 || ap.method_consistency_ok === false || g.quarantined;
      dot.className = `awj-dot ${hasAlert ? 'alert' : ''}`;
      dockText.textContent = hasAlert ? `AWJ · ${m.alert_count || 0} 条告警` : `AWJ · 正常 (${algos.length}算法)`;

      const verdictMeta = awj?.ok && awj?.overall ? VERDICT_INFO[awj.overall.verdict] : null;
      const redactedTotal = Number(g.secrets_redacted_total ?? m.secrets_redacted ?? 0);
      const displayTitle = st.display_title || selectedId;
      content.innerHTML = `
        <div class="awj-card">
          <div class="awj-card-head"><span>${esc(displayTitle)}</span><span class="awj-chip ${g.quarantined ? 'bad' : 'ok'}">${g.enforce ? '严格护栏' : '仅监测告警'}</span></div>
          ${st.task_summary ? `<div class="awj-hint" style="margin-bottom:6px">${esc(st.task_summary)}</div>` : ''}
          <div>调用 ${m.call_count || 0} / 工具 ${m.tool_count || 0} · 增量 Token ${m.tokens_spent || 0} · 脱敏 ${redactedTotal} 处</div>
          <div style="margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <button class="awj-btn" id="btnJudge">一键运行证据链深度审计</button>
            ${verdictMeta ? `<span class="awj-chip ${verdictMeta.cls}">${esc(verdictMeta.label)}</span>` : ''}
          </div>
          ${judgeError ? `<div class="awj-err">审计失败：${esc(judgeError)}</div>` : ''}
        </div>
        <div class="awj-card">
          <div class="awj-card-head"><span>算法画像与一致性</span><span>${ap.method_consistency_ok !== false ? '一致' : '⚠ 冲突'}</span></div>
          <div>${algos.length ? algos.map((a) => `<span class="awj-chip">${esc(a.name)}（${Math.round((a.confidence || 0.8) * 100)}%${esc(fmtHp(a.hyperparams))}）</span>`).join('') : '<span class="awj-faint">暂未检出算法</span>'}</div>
        </div>
        <div class="awj-card">
          <div class="awj-card-head"><span>安全与行为告警（${events.length}）</span></div>
          ${events.length ? events.map((e) => `<div style="margin-bottom:6px"><span class="awj-chip bad">${esc(e.level)} ${esc((RULE_INFO[e.rule_id]?.title) || e.rule_id)}</span> ${esc(formatActions(e.action_taken))}</div>`).join('') : '<span class="awj-faint">当前会话零告警</span>'}
        </div>
      `;

      const btn = shadow.getElementById('btnJudge');
      if (btn) {
        btn.onclick = async () => {
          btn.disabled = true;
          btn.textContent = '审计中...';
          judgeError = '';
          try {
            const jr = await client.runAutoJudge(selectedId);
            if (!jr || jr.ok === false) judgeError = jr?.errors?.[0] || jr?.error || 'unknown error';
          } catch (err) {
            judgeError = String(err?.message || err);
          } finally {
            btn.disabled = false;
            btn.textContent = '一键运行证据链深度审计';
            await refresh();
          }
        };
      }
    } catch {
      dot.className = 'awj-dot warn';
      dockText.textContent = 'AWJ · 服务未连接';
    } finally {
      refreshing = false;
    }
  }

  const onVisibility = () => {
    if (typeof document !== 'undefined' && !document.hidden) refresh();
  };
  refresh();
  const timer = setInterval(() => {
    if (typeof document === 'undefined' || !document.hidden) refresh();
  }, Number(config.pollIntervalMs || 2500));
  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('visibilitychange', onVisibility);
    document.addEventListener('keydown', onKeyDown);
  }
  return () => {
    clearInterval(timer);
    if (typeof document !== 'undefined' && document.removeEventListener) {
      document.removeEventListener('visibilitychange', onVisibility);
      document.removeEventListener('keydown', onKeyDown);
    }
  };
}

export function apply(ctx, rawConfig = {}) {
  const config = {
    bridgeUrl: 'http://127.0.0.1:8780',
    pollIntervalMs: 2500,
    slot: 'shell.overlay',
    defaultOpen: false,
    ...rawConfig,
  };

  let unmountOverlay = null;
  let hostEl = null;

  const React = globalThis.React;
  const OverlayComponent = () => {
    if (!React?.createElement) return null;
    return React.createElement('div', {
      'data-awj-slot': config.slot,
      ref: (el) => {
        if (el && !el.__awjMounted) {
          el.__awjMounted = true;
          unmountOverlay = mountJudgeOverlay(el, config);
        }
      },
    });
  };

  if (ctx?.slots && typeof ctx.slots.inject === 'function' && typeof ctx.slots.register === 'function') {
    ctx.slots.inject(config.slot, () =>
      ctx.slots.register({ name: config.slot, id: PANEL_ID, order: 1100 }, OverlayComponent),
    );
  } else if (ctx?.slots && typeof ctx.slots.register === 'function') {
    ctx.slots.register(config.slot, OverlayComponent, { id: 'agent-work-judge-overlay', order: 90 });
  } else if (typeof document !== 'undefined' && document.body) {
    hostEl = document.createElement('div');
    hostEl.id = 'dsh-awj-overlay-root';
    document.body.appendChild(hostEl);
    unmountOverlay = mountJudgeOverlay(hostEl, config);
  }

  if (typeof ctx?.on === 'function') {
    ctx.on('dispose', () => {
      unmountOverlay?.();
      hostEl?.remove();
    });
  }
}
