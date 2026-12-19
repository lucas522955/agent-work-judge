window.__ModuleLoader__.load({
  id: "dsh-plugin-agent-work-judge",
  factory: (require) => {
    "use strict";
    let React = null;
    try {
      const r = require("react");
      React = r && r.default ? r.default : r;
    } catch {
      React = globalThis.React || null;
    }

    const name = "dsh-plugin-agent-work-judge";
    const inject = ["slots"];

    const STYLES = `
:host { all: initial; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
.awj-dock {
  position: fixed; right: 18px; bottom: 18px; z-index: 9999;
  display: flex; align-items: center; gap: 8px;
  padding: 8px 14px; border-radius: 999px; cursor: pointer;
  background: var(--dsh-surface, #151b28); color: var(--dsh-text, #e6edf7);
  border: 1px solid var(--dsh-border, #2a364d);
  box-shadow: 0 8px 24px rgba(0,0,0,.35); font-size: 13px; font-weight: 600;
}
.awj-dot { width: 9px; height: 9px; border-radius: 50%; background: #22c55e; }
.awj-dot.alert { background: #ef4444; box-shadow: 0 0 8px #ef4444; }
.awj-drawer {
  position: fixed; top: 0; right: 0; width: 420px; max-width: 94vw; height: 100vh; z-index: 10000;
  background: var(--dsh-bg, #0e131e); color: var(--dsh-text, #e6edf7);
  border-left: 1px solid var(--dsh-border, #263248);
  box-shadow: -12px 0 36px rgba(0,0,0,.45);
  display: none; flex-direction: column;
}
.awj-drawer.open { display: flex; }
.awj-head {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 16px; border-bottom: 1px solid var(--dsh-border, #263248);
  background: var(--dsh-surface, #141b29);
}
.awj-body { padding: 14px 16px; overflow-y: auto; flex: 1; font-size: 13px; line-height: 1.5; }
.awj-card {
  background: var(--dsh-surface, #141b29); border: 1px solid var(--dsh-border, #263248);
  border-radius: 10px; padding: 12px; margin-bottom: 12px;
}
.awj-card h4 { margin: 0 0 8px 0; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: #8fa1bd; }
.awj-chip {
  display: inline-block; padding: 3px 8px; margin: 0 5px 5px 0; border-radius: 6px;
  background: rgba(79,140,255,.15); border: 1px solid rgba(79,140,255,.35); font-size: 12px;
}
.awj-chip.bad { background: rgba(239,68,68,.15); border-color: #ef4444; color: #fca5a5; }
.awj-btn {
  background: var(--dsh-accent, #4f8cff); color: #fff; border: none; border-radius: 7px;
  padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer;
}
.awj-btn.ghost { background: transparent; border: 1px solid var(--dsh-border, #2a364d); color: var(--dsh-text, #e6edf7); }
.awj-select {
  width: 100%; padding: 6px 8px; border-radius: 7px; margin-bottom: 10px;
  background: var(--dsh-surface, #141b29); color: var(--dsh-text, #e6edf7);
  border: 1px solid var(--dsh-border, #2a364d);
}
`;

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
    }

    function mountJudgeOverlay(hostEl, cfg) {
      const baseUrl = String(cfg.bridgeUrl || "http://127.0.0.1:8780").replace(/\/+$/, "");
      const shadow = hostEl.attachShadow ? hostEl.attachShadow({ mode: "open" }) : hostEl;
      shadow.innerHTML = `
        <style>${STYLES}</style>
        <div class="awj-dock" id="dock"><span class="awj-dot" id="dot"></span><span id="dockText">AWJ Judge</span></div>
        <div class="awj-drawer ${cfg.defaultOpen ? "open" : ""}" id="drawer">
          <div class="awj-head">
            <strong>Agent Work Judge · DSH Panel</strong>
            <div style="display:flex;gap:6px">
              <button class="awj-btn ghost" id="openStudio">Studio ↗</button>
              <button class="awj-btn ghost" id="closeBtn">✕</button>
            </div>
          </div>
          <div class="awj-body">
            <select class="awj-select" id="sessSelect"><option value="">连接 AWJ 服务中...</option></select>
            <div id="content">暂无会话</div>
          </div>
        </div>
      `;

      const dock = shadow.getElementById("dock");
      const dot = shadow.getElementById("dot");
      const dockText = shadow.getElementById("dockText");
      const drawer = shadow.getElementById("drawer");
      const sessSelect = shadow.getElementById("sessSelect");
      const content = shadow.getElementById("content");
      let selectedId = null;

      dock.onclick = () => drawer.classList.toggle("open");
      shadow.getElementById("closeBtn").onclick = () => drawer.classList.remove("open");
      shadow.getElementById("openStudio").onclick = () => window.open(baseUrl, "_blank");
      sessSelect.onchange = () => { selectedId = sessSelect.value; refresh(); };

      async function refresh() {
        try {
          const res = await fetch(`${baseUrl}/api/sessions`);
          if (!res.ok) throw new Error("offline");
          const data = await res.json();
          const sessions = data.sessions || [];
          if (!sessions.length) {
            dockText.textContent = "AWJ · Idle";
            content.innerHTML = '<div style="color:#8fa1bd">等待 DeepSeek Harness 会话事件...</div>';
            return;
          }
          if (!selectedId || !sessions.some((s) => s.session_id === selectedId)) {
            selectedId = sessions[0].session_id;
          }
          sessSelect.innerHTML = sessions
            .map((s) => `<option value="${esc(s.session_id)}" ${s.session_id === selectedId ? "selected" : ""}>${esc(s.session_id)} (${esc(s.status)})</option>`)
            .join("");

          const r2 = await fetch(`${baseUrl}/api/session/${encodeURIComponent(selectedId)}`);
          if (!r2.ok) return;
          const st = await r2.json();
          const m = st.metrics || {};
          const ap = st.algorithm_profile || {};
          const algos = ap.actual_algorithms || [];
          const paradigms = ap.agent_paradigms || [];
          const insights = ap.insights || [];
          const events = st.events || [];
          const hasAlert = (m.alert_count || 0) > 0 || ap.method_consistency_ok === false;
          dot.className = `awj-dot ${hasAlert ? "alert" : ""}`;
          dockText.textContent = hasAlert ? `AWJ · ${m.alert_count || 0} 告警` : `AWJ · ${algos.length} 算法`;

          const reportUrl = `${baseUrl}/api/session/${encodeURIComponent(selectedId)}/report.html`;
          content.innerHTML = `
            <div class="awj-card">
              <h4>状态与指标</h4>
              <div>状态：<strong>${esc(st.status)}</strong> · 调用 ${m.call_count || 0} / 工具 ${m.tool_count || 0} · Token ${m.tokens_spent || 0}</div>
              <div style="margin-top:8px;display:flex;gap:8px;align-items:center">
                <button class="awj-btn" id="btnJudge">一键 AWJ 自动深度审计</button>
                ${st.awj && st.awj.ok ? `<a style="color:#8ab4ff;font-size:12px" target="_blank" href="${esc(reportUrl)}">查看 report.html ↗</a>` : ""}
              </div>
            </div>
            <div class="awj-card">
              <h4>算法与求解方法画像（${ap.method_consistency_ok !== false ? "一致" : "⚠ 发现不一致"}）</h4>
              <div>${algos.length ? algos.map((a) => `<span class="awj-chip">${esc(a.name)} (${Math.round((a.confidence || 0.8) * 100)}%)</span>`).join("") : '<span style="color:#8fa1bd">暂未检出算法</span>'}</div>
              ${paradigms.length ? `<div style="margin-top:6px">${paradigms.map((p) => `<span class="awj-chip">${esc(p.name)}</span>`).join("")}</div>` : ""}
              ${insights.map((ins) => `<div style="margin-top:6px;color:#fca5a5">[${esc(ins.level)}] ${esc(ins.message)}</div>`).join("")}
            </div>
            <div class="awj-card">
              <h4>安全与运行告警 (${events.length})</h4>
              ${events.length ? events.map((e) => `<div style="margin-bottom:6px"><span class="awj-chip bad">${esc(e.level)} ${esc(e.rule_id)}</span> ${esc(e.action_taken || "none")}</div>`).join("") : '<span style="color:#8fa1bd">当前会话零告警</span>'}
            </div>
          `;

          const btn = shadow.getElementById("btnJudge");
          if (btn) {
            btn.onclick = async () => {
              btn.disabled = true;
              btn.textContent = "审计中...";
              await fetch(`${baseUrl}/api/session/${encodeURIComponent(selectedId)}/auto-judge`, { method: "POST" });
              await refresh();
            };
          }
        } catch {
          dockText.textContent = "AWJ · Offline";
        }
      }

      refresh();
      const timer = setInterval(refresh, Number(cfg.pollIntervalMs || 2000));
      return () => clearInterval(timer);
    }

    function apply(ctx, rawConfig = {}) {
      const cfg = {
        bridgeUrl: "http://127.0.0.1:8780",
        pollIntervalMs: 2000,
        slot: "shell.overlay",
        defaultOpen: false,
        ...rawConfig,
      };
      let unmount = null;
      let hostEl = null;

      if (ctx && ctx.slots && typeof ctx.slots.inject === "function" && typeof ctx.slots.register === "function" && React && React.createElement) {
        const Overlay = () => {
          const ref = React.useRef(null);
          React.useEffect(() => {
            if (!ref.current) return undefined;
            return mountJudgeOverlay(ref.current, cfg);
          }, []);
          return React.createElement("div", {
            "data-awj-slot": cfg.slot,
            ref,
          });
        };
        ctx.slots.inject(cfg.slot, function* () {
          yield ctx.slots.register({
            name: cfg.slot,
            id: "agent-work-judge",
            order: 1100,
          }, Overlay);
        });
      } else if (typeof document !== "undefined" && document.body) {
        hostEl = document.createElement("div");
        hostEl.id = "dsh-awj-overlay-root";
        document.body.appendChild(hostEl);
        unmount = mountJudgeOverlay(hostEl, cfg);
      }

      if (ctx && typeof ctx.on === "function") {
        ctx.on("dispose", () => {
          if (unmount) unmount();
          if (hostEl) hostEl.remove();
        });
      }
    }

    return { __esModule: true, name, inject, apply };
  },
});
