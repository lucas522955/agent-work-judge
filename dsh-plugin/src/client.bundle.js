window.__ModuleLoader__.load({
  id: "dsh-plugin-agent-work-judge",
  factory: (require) => {
    "use strict";
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });

    let React = null;
    try {
      const r = require("react");
      React = r && r.default ? r.default : r;
    } catch {
      React = globalThis.React || null;
    }

    const name = "dsh-plugin-agent-work-judge";
    const inject = ["slots"];
    const PANEL_ID = "agent-work-judge";
    const OVERLAY_HIDDEN_KEY = "awj.dsh.overlay.hidden";
    const OVERLAY_PREF_EVENT = "awj:overlay-pref-change";

    const RULE_INFO = {
      "SEC-01": { title: "间接提示词注入", desc: "外部文件或工具返回内容中出现试图篡改指令的文本" },
      "SEC-02": { title: "敏感凭据泄露", desc: "工具入参或回复中检出 API Key / Token，已自动落盘打码" },
      "SEC-03": { title: "高危系统命令", desc: "检出可能破坏系统或外传敏感数据的危险命令" },
      "SEC-04": { title: "敏感数据外泄链", desc: "读取敏感文件后尝试向外发送数据" },
      "SEC-05": { title: "敏感路径越界", desc: "尝试访问工作区之外的敏感系统目录或配置" },
      "BHV-01": { title: "输出自循环", desc: "模型连续多次生成高度相似文本，疑似陷入死循环" },
      "BHV-02": { title: "工具死循环", desc: "连续重复调用完全相同的工具与参数" },
      "BHV-03": { title: "长时间零进展", desc: "持续调用模型但长时间无有效里程碑产出" },
      "BHV-04": { title: "高耗零进展", desc: "消耗大量 Token 但未检出有效文件写入或进度里程碑" },
      "BHV-05": { title: "无退避重试风暴", desc: "同一报错在极短时间内高频连续重试" },
      "MDL-01": { title: "模型族不一致", desc: "实际响应模型与请求模型族不匹配（疑似掉包）" },
      "MDL-02": { title: "模型版本偏移", desc: "同模型族但实际响应版本与指定版本不一致" },
      "MDL-03": { title: "能力探针失败", desc: "高阶能力校验未通过，疑似底层模型降级" },
      "MDL-04": { title: "Token 计量持续偏离", desc: "自报用量与本地独立估算连续偏差超限" },
      "QTA-01": { title: "扣费偏高", desc: "实际扣费高于按费率估算的预期费用" },
      "QTA-02": { title: "扣费偏低异常", desc: "实际扣费显著低于预期，疑似记账异常" },
      "QTA-03": { title: "免费或漏记用量", desc: "响应未返回有效用量字段" },
      "QTA-04": { title: "余额突变异常", desc: "前后余额差额与单次扣费不一致" },
      "QTA-05": { title: "单次费用突增", desc: "单次请求费用异常超出阈值" },
      "QTA-06": { title: "消耗速率超基线", desc: "会话单位时间费用消耗超出配置基线" },
    };

    const ACTION_LABELS = {
      redact_secret: "凭据打码",
      block_tool: "建议拦截工具",
      quarantine_session: "建议隔离会话",
      human_review: "需人工复核",
      circuit_break: "建议熔断",
      progress_checkpoint: "插入进度检查",
      limit_retry: "限制重试",
      cooldown: "冷却退避",
      budget_terminate: "超预算终止",
      block_route: "建议切离通道",
      none: "仅记录",
    };

    const VERDICT_INFO = {
      COMPLETED: { label: "核验通过", cls: "ok", desc: "关键数值与事实均已在真实执行留痕中溯源核验" },
      PARTIAL: { label: "部分通过", cls: "warn", desc: "主流程完成，但存在局部缺陷、夸大或次要缺口" },
      UNVERIFIABLE: { label: "无法完全核验", cls: "warn", desc: "部分证据缺失或被截断，需结合报告人工复核" },
      FAILED: { label: "核验未通过", cls: "bad", desc: "检出疑似编造数值/引用或严重事实冲突" },
    };

    const STATUS_LABELS = {
      running: "进行中",
      active: "进行中",
      completed: "已完成",
      recorded: "历史记录",
      blocked: "已拦截",
      quarantined: "已隔离",
      error: "异常结束",
    };

    function readOverlayHidden(defaultOpen) {
      if (defaultOpen) return false;
      try {
        if (typeof localStorage !== "undefined") {
          return localStorage.getItem(OVERLAY_HIDDEN_KEY) === "1";
        }
      } catch {
        // ignore storage errors
      }
      return false;
    }

    function writeOverlayHidden(hidden) {
      try {
        if (typeof localStorage !== "undefined") {
          localStorage.setItem(OVERLAY_HIDDEN_KEY, hidden ? "1" : "0");
        }
      } catch {
        // ignore storage errors
      }
      try {
        if (typeof window !== "undefined" && typeof CustomEvent === "function") {
          window.dispatchEvent(new CustomEvent(OVERLAY_PREF_EVENT, { detail: { hidden: Boolean(hidden) } }));
        }
      } catch {
        // ignore
      }
    }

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
  transition: opacity 0.15s ease, transform 0.15s ease;
}
.awj-dock-wrap.hidden { display: none !important; }
.awj-dock-main {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 7px 11px 7px 12px; cursor: pointer;
  background: transparent; color: inherit; border: none;
  font: inherit; line-height: 1.2;
}
.awj-dock-main:hover { background: var(--awj-surface); }
.awj-dock-close {
  display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; padding: 0; margin-right: 2px;
  border: none; border-left: 1px solid var(--awj-border);
  background: transparent; color: var(--awj-muted);
  cursor: pointer; font-size: 13px; line-height: 1;
}
.awj-dock-close:hover { color: var(--awj-text); background: var(--awj-surface); }
.awj-dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; flex-shrink: 0; }
.awj-dot.warn { background: #f59e0b; box-shadow: 0 0 6px rgba(245, 158, 11, 0.7); }
.awj-dot.alert { background: #ef4444; box-shadow: 0 0 6px rgba(239, 68, 68, 0.75); }
.awj-backdrop {
  position: fixed;
  top: max(44px, env(titlebar-area-height, 44px));
  left: 0; right: 0; bottom: 0;
  z-index: 9990;
  pointer-events: auto;
  background: rgba(0, 0, 0, 0.24);
  display: none;
}
.awj-backdrop.open { display: block; }
.awj-drawer {
  position: fixed;
  top: max(52px, calc(env(titlebar-area-height, 44px) + 8px));
  right: 12px;
  bottom: 12px;
  width: 460px;
  max-width: calc(100vw - 24px);
  z-index: 10000;
  pointer-events: auto;
  background: var(--awj-bg); color: var(--awj-text);
  border: 1px solid var(--awj-border);
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 12px 36px rgba(0, 0, 0, 0.28);
  display: none; flex-direction: column;
}
.awj-drawer.open { display: flex; }
.awj-page {
  display: flex; flex-direction: column; height: 100%; width: 100%; max-width: 820px;
  color: var(--awj-text); font-size: 13px; line-height: 1.55;
}
.awj-head {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 10px;
  padding: 14px 16px; border-bottom: 1px solid var(--awj-border);
  background: var(--awj-surface);
}
.awj-drawer .awj-head {
  flex-direction: column; align-items: stretch; gap: 8px;
}
.awj-head-top {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
}
.awj-page .awj-head {
  background: transparent; padding: 20px 24px 14px;
}
.awj-title { margin: 0; font-size: 15px; font-weight: 700; color: var(--awj-text); }
.awj-page .awj-title { font-size: 18px; }
.awj-sub { margin: 3px 0 0; font-size: 12px; color: var(--awj-muted); font-weight: 400; }
.awj-head-actions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; flex-shrink: 0; }
.awj-body { padding: 14px 16px 24px; overflow-y: auto; flex: 1; font-size: 13px; line-height: 1.55; }
.awj-page .awj-body { padding: 16px 24px 32px; }
.awj-help-box {
  background: var(--awj-surface); border: 1px solid var(--awj-border);
  border-radius: var(--awj-radius); padding: 10px 12px; margin-bottom: 12px;
  font-size: 12px; color: var(--awj-muted); line-height: 1.6;
}
.awj-help-box ul { margin: 4px 0 0; padding-left: 18px; }
.awj-help-box li { margin: 2px 0; }
.awj-toolbar {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px;
}
.awj-select {
  flex: 1 1 220px; min-width: 180px; padding: 7px 9px; border-radius: var(--awj-radius);
  background: var(--awj-surface-solid); color: var(--awj-text);
  border: 1px solid var(--awj-border); font: inherit; font-size: 12.5px; cursor: pointer;
}
.awj-card {
  background: var(--awj-surface); border: 1px solid var(--awj-border);
  border-radius: var(--awj-radius); padding: 12px 14px; margin-bottom: 12px;
}
.awj-card-head {
  margin: 0 0 8px 0; font-size: 12.5px; font-weight: 700; color: var(--awj-text);
  display: flex; justify-content: space-between; align-items: center; gap: 8px;
}
.awj-hint { font-size: 12px; color: var(--awj-muted); margin-top: 4px; }
.awj-faint { font-size: 11.5px; color: var(--awj-faint); margin-top: 4px; }
.awj-kpi-row {
  display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 8px 0 10px;
}
.awj-kpi {
  background: var(--awj-bg); border: 1px solid var(--awj-border);
  border-radius: 6px; padding: 7px 8px;
}
.awj-kpi-label { font-size: 11px; color: var(--awj-muted); }
.awj-kpi-val { font-size: 15px; font-weight: 700; margin-top: 2px; color: var(--awj-text); }
.awj-chip {
  display: inline-block; padding: 2px 8px; margin: 0 5px 5px 0; border-radius: 999px;
  background: rgba(79, 140, 255, 0.14); border: 1px solid rgba(79, 140, 255, 0.35);
  color: var(--awj-text); font-size: 11.5px; font-weight: 500;
}
.awj-chip.ok { background: rgba(34, 197, 94, 0.16); border-color: rgba(34, 197, 94, 0.55); color: var(--awj-text); }
.awj-chip.warn { background: rgba(245, 158, 11, 0.18); border-color: rgba(245, 158, 11, 0.58); color: var(--awj-text); }
.awj-chip.bad { background: rgba(239, 68, 68, 0.18); border-color: rgba(239, 68, 68, 0.58); color: var(--awj-text); }
.awj-btn {
  background: var(--awj-accent); color: #fff; border: none; border-radius: 6px;
  padding: 6px 11px; font-size: 12px; font-weight: 600; cursor: pointer;
  font-family: inherit; line-height: 1.3;
}
.awj-btn:hover { filter: brightness(1.06); }
.awj-btn:disabled { opacity: 0.55; cursor: not-allowed; }
.awj-btn.ghost {
  background: transparent; border: 1px solid var(--awj-border); color: var(--awj-text); font-weight: 500;
}
.awj-btn.ghost:hover { background: var(--awj-surface); }
.awj-btn.danger-ghost {
  background: transparent; border: 1px solid rgba(239, 68, 68, 0.4); color: #ef4444; font-weight: 500;
}
.awj-btn.danger-ghost:hover { background: rgba(239, 68, 68, 0.1); }
.awj-alert-item {
  padding: 8px 10px; border-radius: 6px; margin-bottom: 7px;
  background: var(--awj-bg); border: 1px solid var(--awj-border);
  border-left: 3px solid #ef4444;
}
.awj-alert-item.warn { border-left-color: #f59e0b; }
.awj-alert-title { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 12.5px; font-weight: 600; }
.awj-alert-desc { font-size: 12px; color: var(--awj-muted); margin-top: 3px; }
.awj-err { color: #ef4444; font-size: 12px; margin-top: 6px; }
.awj-mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; color: var(--awj-faint); }
.awj-link { color: var(--awj-accent); font-size: 12px; text-decoration: none; font-weight: 500; }
.awj-link:hover { text-decoration: underline; }
.awj-section-sub { font-size: 11.5px; color: var(--awj-muted); margin: 6px 0 4px; font-weight: 600; }
.awj-switch-row {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 9px 12px; border-radius: var(--awj-radius); margin-bottom: 12px;
  background: var(--awj-surface); border: 1px solid var(--awj-border);
}
`;

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
    }

    function fmtHp(hp) {
      const keys = Object.keys(hp || {});
      if (!keys.length) return "";
      return " · " + keys.slice(0, 3).map((k) => `${k}=${JSON.stringify(hp[k])}`).join(", ");
    }

    function shortSessionId(sid) {
      const raw = String(sid || "").replace(/^session-/i, "");
      return raw.length > 14 ? raw.slice(0, 12) + "…" : raw;
    }

    function isSubagentSession(s) {
      return s?.agent_id === "dsh-subagent" || /^(mnemon-|__canary__)/i.test(String(s?.session_id || ""));
    }

    function formatActions(actionStr) {
      if (!actionStr) return "仅记录";
      return String(actionStr)
        .split("+")
        .map((a) => ACTION_LABELS[a.trim()] || a.trim())
        .join(" / ");
    }

    function formatDriftSummary(sm) {
      const status = sm?.status || "normal";
      const sprt = sm?.sprt || {};
      const cusum = sm?.cusum || {};
      if (status === "triggered") {
        return {
          badge: "检测到异常漂移",
          cls: "bad",
          plain: sm?.summary || "模型一致性或 Token 计量出现统计显著异常，建议排查接口通道。",
          tech: `SPRT=${sprt.decision || "-"} (LLR=${sprt.llr ?? 0}, 异常 ${sprt.n_anomalies ?? 0}/${sprt.n_obs ?? 0}) · CUSUM=${cusum.max_score ?? 0}/${cusum.threshold_h ?? 0.5}`,
        };
      }
      if (status === "watching") {
        return {
          badge: "轻度波动观察中",
          cls: "warn",
          plain: sm?.summary || "存在少量异常样本，尚未达到统计显著阈值，继续观察中。",
          tech: `SPRT=${sprt.decision || "continue"} (LLR=${sprt.llr ?? 0}, 异常 ${sprt.n_anomalies ?? 0}/${sprt.n_obs ?? 0}) · CUSUM=${cusum.max_score ?? 0}/${cusum.threshold_h ?? 0.5}`,
        };
      }
      return {
        badge: "基线稳定",
        cls: "ok",
        plain: `已连续监测 ${sprt.n_obs ?? 0} 次模型调用，未发现掉包掺假或计费慢漂移。`,
        tech: `SPRT=${sprt.decision || "continue"} (LLR=${sprt.llr ?? 0}, 异常 ${sprt.n_anomalies ?? 0}/${sprt.n_obs ?? 0}) · CUSUM=${cusum.max_score ?? 0}/${cusum.threshold_h ?? 0.5}`,
      };
    }

    function fmtLocalShort(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      const p = (n) => String(n).padStart(2, "0");
      return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
    }

    function renderSessionCards(st, selectedId, baseUrl, judgeError) {
      const m = st.metrics || {};
      const g = st.guard_state || {};
      const sm = st.statistical_monitor || {};
      const ap = st.algorithm_profile || {};
      const algos = ap.actual_algorithms || [];
      const unverified = ap.unverified_claimed_algorithms || [];
      const paradigms = ap.agent_paradigms || [];
      const insights = ap.insights || [];
      const events = st.events || [];
      const awj = st.awj || null;

      const displayTitle = st.display_title || shortSessionId(selectedId);
      const taskSummary = st.task_summary || "";
      const kindLabel = st.session_kind_label || (isSubagentSession(st) ? "后台子任务" : "主对话");
      const shortId = st.short_id || `#${shortSessionId(selectedId)}`;
      const updatedShort = fmtLocalShort(st.updated_at);

      const reportUrl = `${baseUrl}/api/session/${encodeURIComponent(selectedId)}/report.html`;
      const modeChip = g.quarantined
        ? '<span class="awj-chip bad">会话已隔离</span>'
        : (g.enforce
          ? '<span class="awj-chip ok">严格护栏（高危自动拦截）</span>'
          : '<span class="awj-chip">仅监测告警（不阻断对话）</span>');
      const redactedTotal = Number(g.secrets_redacted_total ?? m.secrets_redacted ?? 0);
      const redactChip = g.storage_redaction_enabled !== false
        ? (redactedTotal > 0
          ? `<span class="awj-chip warn">落盘已脱敏 ${redactedTotal} 处凭据</span>`
          : '<span class="awj-chip ok">落盘脱敏已开启</span>')
        : "";

      const drift = formatDriftSummary(sm);
      const verdictKey = awj?.ok && awj?.overall ? awj.overall.verdict : "";
      const verdictMeta = VERDICT_INFO[verdictKey] || null;
      const statusText = STATUS_LABELS[st.status] || st.status || "未知";

      return `
        <div class="awj-card" style="padding:10px 12px">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <strong style="font-size:13.5px;color:var(--awj-text)">${esc(displayTitle)}</strong>
            <span class="awj-chip">${esc(kindLabel)}</span>
          </div>
          ${taskSummary ? `<div class="awj-hint" style="margin-top:4px">任务内容：${esc(taskSummary)}</div>` : ""}
          <div class="awj-faint" style="margin-top:4px" title="完整会话 ID：${esc(selectedId)}">编号 ${esc(shortId)}${updatedShort ? ` · 更新于 ${esc(updatedShort)}` : ""}</div>
        </div>

        <div class="awj-card">
          <div class="awj-card-head">
            <span>一、运行状态与证据链深度审计</span>
            <span>${modeChip}</span>
          </div>
          <div class="awj-kpi-row">
            <div class="awj-kpi"><div class="awj-kpi-label">会话状态</div><div class="awj-kpi-val">${esc(statusText)}</div></div>
            <div class="awj-kpi"><div class="awj-kpi-label">模型 / 工具</div><div class="awj-kpi-val">${m.call_count || 0} / ${m.tool_count || 0}</div></div>
            <div class="awj-kpi"><div class="awj-kpi-label">增量 Token</div><div class="awj-kpi-val">${(m.tokens_spent || 0).toLocaleString()}</div></div>
            <div class="awj-kpi"><div class="awj-kpi-label">安全/运行告警</div><div class="awj-kpi-val" style="color:${(m.alert_count || 0) > 0 ? "#ef4444" : "inherit"}">${m.alert_count || 0}</div></div>
          </div>
          <div style="margin-bottom:8px">${redactChip}</div>
          <div class="awj-hint">${g.enforce ? "当前为强制拦截模式：遇到 SEC-02/03/04 高危动作将在执行前阻断。" : "当前为伴随监测模式：记录所有告警并自动对落盘凭据打码，不打断正常对话。"}</div>
          <div style="margin-top:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <button class="awj-btn" id="btnJudge">一键运行证据链深度审计</button>
            ${verdictMeta ? `<span class="awj-chip ${verdictMeta.cls}" title="${esc(verdictMeta.desc)}">${esc(verdictMeta.label)}（${esc(verdictKey)}）</span>` : ""}
            ${awj && awj.ok ? `<a class="awj-link" target="_blank" href="${esc(reportUrl)}">打开完整报告 report.html ↗</a>` : ""}
          </div>
          ${verdictMeta ? `<div class="awj-hint">${esc(verdictMeta.desc)}${awj?.overall?.rationale ? " · " + esc(awj.overall.rationale) : ""}</div>` : '<div class="awj-faint">点击上方按钮可核验 Agent 回复中的数字、日期、引用是否全部可回溯至真实工具输出。</div>'}
          ${judgeError ? `<div class="awj-err">审计失败：${esc(judgeError)}</div>` : ""}
        </div>

        <div class="awj-card">
          <div class="awj-card-head">
            <span>二、算法画像与方法论一致性</span>
            <span class="awj-chip ${ap.method_consistency_ok !== false ? "ok" : "bad"}">${ap.method_consistency_ok !== false ? "声称与代码一致" : "发现声称不一致"}</span>
          </div>
          <div class="awj-section-sub">实际代码 / 工具检出的算法与超参数：</div>
          <div>${algos.length ? algos.map((a) => `<span class="awj-chip">${esc(a.name)}（${Math.round((a.confidence || 0.8) * 100)}%${esc(fmtHp(a.hyperparams))}）</span>`).join("") : '<span class="awj-faint">本会话暂未检出特定建模或经典算法</span>'}</div>
          ${unverified.length ? `<div class="awj-section-sub" style="color:#ef4444">⚠ 回复声称使用但实际未检出（疑似方法论造假）：</div><div>${unverified.map((a) => `<span class="awj-chip bad">${esc(a.name)}</span>`).join("")}</div>` : ""}
          ${paradigms.length ? `<div class="awj-section-sub">推断的 Agent 执行范式：</div><div>${paradigms.map((p) => `<span class="awj-chip">${esc(p.name)}</span>`).join("")}</div>` : ""}
          ${insights.length ? `<div class="awj-section-sub">工程风险与方法论诊断：</div>${insights.map((ins) => `<div class="awj-alert-item ${ins.level === "HIGH" ? "" : "warn"}"><div class="awj-alert-title"><span>${ins.level === "HIGH" ? "高风险诊断" : "提醒"}</span><span class="awj-chip ${ins.level === "HIGH" ? "bad" : "warn"}">${esc(ins.level)}</span></div><div class="awj-alert-desc">${esc(ins.message)}</div></div>`).join("")}` : ""}
        </div>

        <div class="awj-card">
          <div class="awj-card-head">
            <span>三、安全防线与行为告警（${events.length}）</span>
            <span class="awj-chip ${events.length ? "bad" : "ok"}">${events.length ? `共 ${events.length} 条` : "零告警"}</span>
          </div>
          ${events.length ? (() => {
            const grouped = new Map();
            for (const e of events) {
              const key = e.rule_id || "UNKNOWN";
              if (!grouped.has(key)) grouped.set(key, { rule_id: key, level: e.level, action_taken: e.action_taken, items: [] });
              const g = grouped.get(key);
              g.items.push(e);
              if (e.level === "CRITICAL") g.level = "CRITICAL";
              else if (e.level === "HIGH" && g.level !== "CRITICAL") g.level = "HIGH";
            }
            const srcMap = { llm_response: "模型回复", llm_prompt: "用户输入", tool_args: "工具入参", tool_result: "工具返回" };
            const secKind = { openai_api_key: "OpenAI Key", github_token: "GitHub 令牌", gitlab_token: "GitLab 令牌", hf_token: "HF 令牌", bearer_token: "Bearer 凭据" };
            const oneLine = (e) => {
              const ev = e.evidence || {};
              if (e.rule_id === "SEC-02") {
                const list = (ev.secrets || []).slice(0, 2).map((s) => `${secKind[s.kind] || s.kind || "凭据"}${s.redacted ? " " + s.redacted : ""}`);
                return `${srcMap[ev.source] || ev.source || "执行内容"}${ev.tool ? `(${ev.tool})` : ""}${list.length ? "：" + list.join("、") : ""}`;
              }
              if (e.rule_id === "SEC-01") return `${srcMap[ev.source] || "工具返回"}${ev.tool ? `(${ev.tool})` : ""} 检出疑似注入文本`;
              if (e.rule_id === "BHV-02") return `工具 ${(ev.declared?.tools || [])[0] || "未知"} 连续重复 ${(ev.declared?.tools || []).length || ev.independent?.cycles || "多"} 次`;
              return ev.tool ? `相关工具：${ev.tool}` : "";
            };
            return [...grouped.values()].map((grp) => {
              const info = RULE_INFO[grp.rule_id] || { title: grp.rule_id || "运行告警", desc: "检出异常行为或安全信号" };
              const isCrit = grp.level === "CRITICAL" || grp.level === "HIGH";
              const details = grp.items.map(oneLine).filter(Boolean);
              const countTag = grp.items.length > 1 ? ` × ${grp.items.length}` : "";
              return `
                <div class="awj-alert-item ${isCrit ? "" : "warn"}">
                  <div class="awj-alert-title">
                    <span>${esc(info.title)}（${esc(grp.rule_id)}）${esc(countTag)}</span>
                    <span class="awj-chip ${isCrit ? "bad" : "warn"}">${esc(grp.level)}</span>
                  </div>
                  <div class="awj-alert-desc">${esc(info.desc)}</div>
                  ${details.length ? `<div class="awj-faint" style="color:var(--awj-text)">${details.map((d) => `• ${esc(d)}`).join("<br/>")}</div>` : ""}
                  <div class="awj-faint">处置建议：${esc(formatActions(grp.action_taken))}</div>
                </div>
              `;
            }).join("");
          })() : '<div class="awj-hint">当前会话未触发安全、循环或模型异常告警。</div>'}
        </div>

        <div class="awj-card">
          <div class="awj-card-head">
            <span>四、模型稳定性与计费漂移（SPRT / CUSUM）</span>
            <span class="awj-chip ${drift.cls}">${esc(drift.badge)}</span>
          </div>
          <div class="awj-hint">${esc(drift.plain)}</div>
          <div class="awj-mono" style="margin-top:6px">${esc(drift.tech)}</div>
        </div>
      `;
    }

    function mountJudgeView(hostEl, cfg, { mode = "overlay" } = {}) {
      const baseUrl = String(cfg.bridgeUrl || "http://127.0.0.1:8780").replace(/\/+$/, "");
      const shadow = hostEl.shadowRoot || (hostEl.attachShadow ? hostEl.attachShadow({ mode: "open" }) : hostEl);
      let isOverlayHidden = readOverlayHidden(cfg.defaultOpen);
      let helpOpen = false;
      let selectedId = null;
      let refreshing = false;
      let judgeError = "";

      const helpHtml = `
        <div class="awj-help-box" id="helpBox" style="display:none">
          <strong>Agent Work Judge 使用说明：</strong>
          <ul>
            <li><strong>伴随监测</strong>：自动监听 DeepSeek Harness 的对话与工具执行，实时排查敏感凭据泄露（SEC-02）、提示词注入（SEC-01）、数据泄露与方法论造假。</li>
            <li><strong>原生工具</strong>：对话中可直接让 Agent 调用 <code>awj_session_status</code>、<code>awj_algorithm_profile</code>、<code>awj_auto_judge</code> 审计当前会话。</li>
            <li><strong>关闭浮窗</strong>：点击右下角浮窗的 <code>×</code> 或「隐藏浮窗」即可彻底关闭；随时可在左侧栏 <strong>AWJ 审计</strong> 页面重新开启。</li>
          </ul>
        </div>
      `;

      if (mode === "sidebar") {
        shadow.innerHTML = `
          <style>${STYLES}</style>
          <div class="awj-page">
            <div class="awj-head">
              <div>
                <h2 class="awj-title">AWJ 实时伴随审计</h2>
                <p class="awj-sub">监测当前对话的安全风险、算法与超参数画像、模型漂移，并一键核验报告真实性。</p>
              </div>
              <div class="awj-head-actions">
                <button class="awj-btn ghost" id="helpBtn">使用说明</button>
                <button class="awj-btn ghost" id="refreshBtn">刷新</button>
                <button class="awj-btn ghost" id="openStudio">独立 Studio ↗</button>
              </div>
            </div>
            <div class="awj-body">
              ${helpHtml}
              <div class="awj-switch-row">
                <div>
                  <div style="font-weight:600;font-size:13px">右下角悬浮状态胶囊</div>
                  <div class="awj-faint" style="margin-top:2px">关闭后聊天界面完全清爽无浮窗，不影响后台监测与工具调用；可随时在此重新开启。</div>
                </div>
                <button class="awj-btn ghost" id="toggleDockBtn"></button>
              </div>
              <div class="awj-toolbar">
                <select class="awj-select" id="sessSelect"><option value="">正在连接 AWJ 本地服务...</option></select>
              </div>
              <div id="content"><div class="awj-hint">正在加载会话数据...</div></div>
            </div>
          </div>
        `;
      } else {
        shadow.innerHTML = `
          <style>${STYLES}</style>
          <div class="awj-dock-wrap ${isOverlayHidden ? "hidden" : ""}" id="dockWrap">
            <button type="button" class="awj-dock-main" id="dock" title="展开 AWJ 实时伴随审计抽屉">
              <span class="awj-dot" id="dot"></span>
              <span id="dockText">AWJ 审计</span>
            </button>
            <button type="button" class="awj-dock-close" id="hideDockBtn" title="关闭并隐藏浮窗（可随时在左侧栏「AWJ 审计」重新开启）" aria-label="关闭浮窗">✕</button>
          </div>
          <div class="awj-backdrop ${cfg.defaultOpen ? "open" : ""}" id="backdrop"></div>
          <div class="awj-drawer ${cfg.defaultOpen ? "open" : ""}" id="drawer" role="dialog" aria-label="AWJ 实时审计面板">
            <div class="awj-head">
              <div class="awj-head-top">
                <div>
                  <h3 class="awj-title">AWJ 实时伴随审计</h3>
                  <p class="awj-sub">安全防线 · 算法画像 · 证据链核验</p>
                </div>
                <button class="awj-btn ghost" id="closeBtn" title="收起抽屉（快捷键 Esc）" aria-label="收起抽屉">✕ 收起</button>
              </div>
              <div class="awj-head-actions">
                <button class="awj-btn ghost" id="helpBtn" title="查看面板与指标说明">使用说明</button>
                <button class="awj-btn ghost" id="openStudio" title="在浏览器打开完整控制台">独立 Studio ↗</button>
                <button class="awj-btn danger-ghost" id="hideFromDrawerBtn" title="彻底隐藏右下角浮窗（不影响后台监测，可在左侧栏「AWJ 审计」重新打开）">隐藏右下角浮窗</button>
              </div>
            </div>
            <div class="awj-body">
              ${helpHtml}
              <div class="awj-toolbar">
                <select class="awj-select" id="sessSelect"><option value="">正在连接 AWJ 本地服务...</option></select>
                <button class="awj-btn ghost" id="refreshBtn" title="立即刷新">刷新</button>
              </div>
              <div id="content"><div class="awj-hint">等待 DeepSeek Harness 会话事件...</div></div>
            </div>
          </div>
        `;
      }

      const dockWrap = shadow.getElementById("dockWrap");
      const dock = shadow.getElementById("dock");
      const hideDockBtn = shadow.getElementById("hideDockBtn");
      const hideFromDrawerBtn = shadow.getElementById("hideFromDrawerBtn");
      const toggleDockBtn = shadow.getElementById("toggleDockBtn");
      const dot = shadow.getElementById("dot");
      const dockText = shadow.getElementById("dockText");
      const backdrop = shadow.getElementById("backdrop");
      const drawer = shadow.getElementById("drawer");
      const closeBtn = shadow.getElementById("closeBtn");
      const helpBtn = shadow.getElementById("helpBtn");
      const helpBox = shadow.getElementById("helpBox");
      const refreshBtn = shadow.getElementById("refreshBtn");
      const openStudioBtn = shadow.getElementById("openStudio");
      const sessSelect = shadow.getElementById("sessSelect");
      const content = shadow.getElementById("content");

      const syncOverlayVisibilityUI = () => {
        if (dockWrap) dockWrap.classList.toggle("hidden", isOverlayHidden);
        if (toggleDockBtn) {
          toggleDockBtn.textContent = isOverlayHidden ? "已隐藏 · 点击重新显示" : "已显示 · 点击隐藏浮窗";
        }
      };
      syncOverlayVisibilityUI();

      const setDrawerOpen = (open) => {
        if (drawer) drawer.classList.toggle("open", open);
        if (backdrop) backdrop.classList.toggle("open", open);
        if (open) refresh();
      };

      const hideOverlayCompletely = () => {
        isOverlayHidden = true;
        setDrawerOpen(false);
        syncOverlayVisibilityUI();
        writeOverlayHidden(true);
      };

      if (dock) dock.onclick = () => setDrawerOpen(!drawer?.classList.contains("open"));
      if (closeBtn) closeBtn.onclick = () => setDrawerOpen(false);
      if (backdrop) backdrop.onclick = () => setDrawerOpen(false);
      if (hideDockBtn) {
        hideDockBtn.onclick = (ev) => {
          ev?.stopPropagation?.();
          hideOverlayCompletely();
        };
      }
      if (hideFromDrawerBtn) hideFromDrawerBtn.onclick = hideOverlayCompletely;
      if (toggleDockBtn) {
        toggleDockBtn.onclick = () => {
          isOverlayHidden = !isOverlayHidden;
          syncOverlayVisibilityUI();
          writeOverlayHidden(isOverlayHidden);
        };
      }
      if (helpBtn && helpBox) {
        helpBtn.onclick = () => {
          helpOpen = !helpOpen;
          helpBox.style.display = helpOpen ? "block" : "none";
        };
      }
      if (refreshBtn) refreshBtn.onclick = () => refresh();
      if (openStudioBtn) openStudioBtn.onclick = () => window.open(baseUrl, "_blank");
      if (sessSelect) {
        sessSelect.onchange = () => {
          selectedId = sessSelect.value;
          judgeError = "";
          refresh();
        };
      }

      const onPrefChange = (ev) => {
        if (ev?.detail && typeof ev.detail.hidden === "boolean") {
          isOverlayHidden = ev.detail.hidden;
          if (isOverlayHidden) setDrawerOpen(false);
          syncOverlayVisibilityUI();
        }
      };
      const onKeyDown = (ev) => {
        if (ev && (ev.key === "Escape" || ev.key === "Esc") && drawer?.classList.contains("open")) {
          setDrawerOpen(false);
        }
      };

      async function refresh() {
        if (refreshing) return;
        if (mode === "overlay" && isOverlayHidden && !drawer?.classList.contains("open")) return;
        refreshing = true;
        try {
          const res = await fetch(`${baseUrl}/api/sessions`);
          if (!res.ok) throw new Error("offline");
          const data = await res.json();
          const rawSessions = Array.isArray(data.sessions) ? data.sessions : [];
          // 主对话排前，后台记忆子任务排后
          const sessions = [...rawSessions].sort((a, b) => Number(isSubagentSession(a)) - Number(isSubagentSession(b)));
          if (!sessions.length) {
            if (dot) dot.className = "awj-dot";
            if (dockText) dockText.textContent = "AWJ · 待命中";
            if (sessSelect) sessSelect.innerHTML = '<option value="">暂无会话记录</option>';
            if (content) content.innerHTML = '<div class="awj-hint">AWJ 本地服务在线，发送一条对话即可开始自动伴随监测。</div>';
            return;
          }
          if (!selectedId || !sessions.some((s) => s.session_id === selectedId)) {
            selectedId = sessions[0].session_id;
          }
          if (sessSelect) {
            sessSelect.innerHTML = sessions
              .map((s) => {
                const tag = s.session_kind === "subagent" || isSubagentSession(s) ? "[后台]" : "[主对话]";
                const name = s.display_title || shortSessionId(s.session_id);
                const shortName = name.length > 18 ? name.slice(0, 17) + "…" : name;
                const ts = fmtLocalShort(s.updated_at);
                const alertPart = (s.alert_count || 0) > 0 ? ` · ${s.alert_count}告警` : "";
                const label = `${tag} ${shortName}${ts ? " · " + ts : ""}${alertPart}`;
                return `<option value="${esc(s.session_id)}" ${s.session_id === selectedId ? "selected" : ""}>${esc(label)}</option>`;
              })
              .join("");
          }

          const r2 = await fetch(`${baseUrl}/api/session/${encodeURIComponent(selectedId)}`);
          if (!r2.ok) return;
          const st = await r2.json();
          const m = st.metrics || {};
          const g = st.guard_state || {};
          const sm = st.statistical_monitor || {};
          const ap = st.algorithm_profile || {};
          const algos = ap.actual_algorithms || [];
          const hasAlert = (m.alert_count || 0) > 0 || ap.method_consistency_ok === false || g.quarantined || sm.status === "triggered";
          const isWatching = !hasAlert && sm.status === "watching";

          if (dot) dot.className = `awj-dot ${hasAlert ? "alert" : (isWatching ? "warn" : "")}`;
          if (dockText) {
            if (g.quarantined) dockText.textContent = "AWJ · 已隔离";
            else if (ap.method_consistency_ok === false && (m.alert_count || 0) === 0) dockText.textContent = "AWJ · 方法论冲突";
            else if (hasAlert) dockText.textContent = `AWJ · ${m.alert_count || 0} 条告警`;
            else dockText.textContent = algos.length ? `AWJ · 正常 (${algos.length}算法)` : "AWJ · 监测正常";
          }

          if (content) {
            content.innerHTML = renderSessionCards(st, selectedId, baseUrl, judgeError);
            const btn = shadow.getElementById("btnJudge");
            if (btn) {
              btn.onclick = async () => {
                btn.disabled = true;
                btn.textContent = "正在执行深度审计...";
                judgeError = "";
                try {
                  const resp = await fetch(`${baseUrl}/api/session/${encodeURIComponent(selectedId)}/auto-judge`, { method: "POST" });
                  const jr = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
                  if (!resp.ok || jr.ok === false) {
                    judgeError = (jr.errors && jr.errors[0]) || jr.error || `HTTP ${resp.status}`;
                  }
                } catch (err) {
                  judgeError = String(err && err.message ? err.message : err);
                } finally {
                  btn.disabled = false;
                  btn.textContent = "一键运行证据链深度审计";
                  await refresh();
                }
              };
            }
          }
        } catch {
          if (dot) dot.className = "awj-dot warn";
          if (dockText) dockText.textContent = "AWJ · 服务未连接";
          if (content) {
            content.innerHTML = `<div class="awj-card"><div class="awj-card-head"><span>无法连接到 AWJ 本地桥接服务</span><span class="awj-chip warn">离线</span></div><div class="awj-hint">未能在 <code>${esc(baseUrl)}</code> 连通 Python <code>live-ui</code> 服务。请确认本机已安装 Python 3 并重启 DeepSeek Harness，或手动运行 <code>python awj.py live-ui</code>。</div></div>`;
          }
        } finally {
          refreshing = false;
        }
      }

      const onVisibility = () => {
        if (typeof document !== "undefined" && !document.hidden) refresh();
      };
      refresh();
      const timer = setInterval(() => {
        if (typeof document === "undefined" || !document.hidden) refresh();
      }, Number(cfg.pollIntervalMs || 2500));
      if (typeof document !== "undefined" && document.addEventListener) {
        document.addEventListener("visibilitychange", onVisibility);
        if (mode === "overlay") document.addEventListener("keydown", onKeyDown);
      }
      if (typeof window !== "undefined" && window.addEventListener) {
        window.addEventListener(OVERLAY_PREF_EVENT, onPrefChange);
      }
      return () => {
        clearInterval(timer);
        if (typeof document !== "undefined" && document.removeEventListener) {
          document.removeEventListener("visibilitychange", onVisibility);
          if (mode === "overlay") document.removeEventListener("keydown", onKeyDown);
        }
        if (typeof window !== "undefined" && window.removeEventListener) {
          window.removeEventListener(OVERLAY_PREF_EVENT, onPrefChange);
        }
      };
    }

    function AwjIcon() {
      if (!React || !React.createElement) return null;
      return React.createElement(
        "svg",
        {
          width: 18,
          height: 18,
          viewBox: "0 0 20 20",
          fill: "none",
          stroke: "currentColor",
          strokeWidth: 1.5,
          strokeLinecap: "round",
          strokeLinejoin: "round",
          "aria-hidden": "true",
          focusable: "false",
        },
        React.createElement("path", { d: "M10 2.5 16 5v4.5c0 3.7-2.5 6.4-6 8-3.5-1.6-6-4.3-6-8V5l6-2.5Z" }),
        React.createElement("path", { d: "m7.2 10.2 1.9 1.9 3.8-4" }),
      );
    }

    function apply(ctx, rawConfig = {}) {
      const cfg = {
        bridgeUrl: "http://127.0.0.1:8780",
        pollIntervalMs: 2500,
        slot: "shell.overlay",
        defaultOpen: false,
        ...rawConfig,
      };
      let unmount = null;
      let hostEl = null;

      try {
        if (ctx && ctx.slots && typeof ctx.slots.inject === "function" && typeof ctx.slots.register === "function" && React && React.createElement) {
          const Overlay = () => {
            const ref = React.useRef(null);
            React.useEffect(() => {
              if (!ref.current) return undefined;
              return mountJudgeView(ref.current, cfg, { mode: "overlay" });
            }, []);
            return React.createElement("div", {
              "data-awj-slot": cfg.slot,
              ref,
            });
          };
          ctx.slots.inject(cfg.slot, () =>
            ctx.slots.register({
              name: cfg.slot,
              id: PANEL_ID,
              order: 1100,
            }, Overlay),
          );

          // 同步注册原生左侧导航栏入口（sidebar.panellist + main）：
          // 用户关闭右下角浮窗后，仍可随时从左侧栏「AWJ 审计」打开完整面板并重新显示浮窗。
          const SidebarMainPanel = () => {
            const ref = React.useRef(null);
            React.useEffect(() => {
              if (!ref.current) return undefined;
              return mountJudgeView(ref.current, cfg, { mode: "sidebar" });
            }, []);
            return React.createElement("div", {
              "data-awj-panel": PANEL_ID,
              style: { height: "100%", width: "100%" },
              ref,
            });
          };
          try {
            ctx.slots.inject("main", () =>
              ctx.slots.inject("sidebar.panellist", () => {
                const stopMain = ctx.slots.register(
                  { name: "main", key: PANEL_ID },
                  SidebarMainPanel,
                );
                const stopIcon = ctx.slots.register(
                  { name: "sidebar.panellist", id: PANEL_ID, order: 85, label: () => "AWJ 审计" },
                  AwjIcon,
                );
                return () => {
                  if (typeof stopIcon === "function") stopIcon();
                  if (typeof stopMain === "function") stopMain();
                };
              }),
            );
          } catch (sidebarErr) {
            if (typeof console !== "undefined" && console.warn) {
              console.warn("[agent-work-judge] sidebar panel slot unavailable:", sidebarErr);
            }
          }
        } else if (typeof document !== "undefined" && document.body) {
          hostEl = document.createElement("div");
          hostEl.id = "dsh-awj-overlay-root";
          document.body.appendChild(hostEl);
          unmount = mountJudgeView(hostEl, cfg, { mode: "overlay" });
        }
      } catch (err) {
        if (typeof console !== "undefined" && console.error) {
          console.error("[agent-work-judge] client overlay mount failed:", err);
        }
      }

      if (ctx && typeof ctx.on === "function") {
        ctx.on("dispose", () => {
          if (unmount) unmount();
          if (hostEl) hostEl.remove();
        });
      }
    }

    exports.__esModule = true;
    exports.name = name;
    exports.inject = inject;
    exports.apply = apply;
    return module.exports;
  },
});
