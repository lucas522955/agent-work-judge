#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""live_ui.py — Agent 运行时实时监测与算法画像 Studio UI（零外部依赖，仅标准库 http.server）。

功能：
  - 实时轮询展示运行中的 Agent 会话（KPI 指标、Guard 护栏状态、实时事件时间线）
  - 算法与求解方法指纹面板（AST 识别实际算法 vs 文本声称算法一致性核验）
  - 安全与行为告警流（SEC-01~05 / BHV-01~05 / MDL-01~04 / QTA-01~06）
  - 一键触发 AWJ Neuro-Symbolic Auto-Judge，并在浏览器直接打开自包含 report.html

用法：
    python awj.py live-ui --rt-runs runtime-detect/runs --port 8780
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .bridge import export_session_to_awj_case
from .live import AgentMonitor, GuardBlockedError
from .store import RecordStore, _atomic_write_bytes, _lock_for, _safe_id

REPO_ROOT = Path(__file__).resolve().parents[2]
MAX_REQUEST_BODY_BYTES = 10 * 1024 * 1024  # 10 MiB 请求体上限，防内存耗尽


class _PayloadTooLargeError(ValueError):
    pass

HTML_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Agent Work Judge · Live Monitor Studio</title>
<style>
:root{--bg:#0b0f17;--panel:#121826;--panel2:#182133;--border:#243047;--text:#e6edf7;--muted:#8fa1bd;
--accent:#4f8cff;--ok:#22c55e;--warn:#f59e0b;--high:#f97316;--crit:#ef4444;--mono:ui-monospace,SFMono-Regular,Consolas,monospace;}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.5}
.topbar{display:flex;align-items:center;justify-content:space-between;padding:14px 22px;background:var(--panel);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:10}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:15px}
.dot{width:10px;height:10px;border-radius:50%;background:var(--ok);box-shadow:0 0 10px var(--ok)}
.controls{display:flex;align-items:center;gap:10px}
button{background:var(--panel2);color:var(--text);border:1px solid var(--border);padding:7px 13px;border-radius:8px;cursor:pointer;font-size:13px;font-weight:500}
button:hover{border-color:var(--accent)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
button.primary:disabled{opacity:.5;cursor:not-allowed}
.layout{display:grid;grid-template-columns:280px 1fr;min-height:calc(100vh - 54px)}
.sidebar{background:var(--panel);border-right:1px solid var(--border);padding:14px;overflow-y:auto}
.sidebar h3{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-bottom:10px}
.sess-item{padding:10px 12px;border:1px solid var(--border);border-radius:10px;margin-bottom:8px;cursor:pointer;background:var(--panel2);transition:.15s}
.sess-item:hover,.sess-item.active{border-color:var(--accent);background:#1b263d}
.sess-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;font-weight:600}
.sess-meta{font-size:12px;color:var(--muted);display:flex;gap:8px;flex-wrap:wrap}
.badge{display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:600}
.b-running{background:rgba(79,140,255,.18);color:#8ab4ff}
.b-completed{background:rgba(34,197,94,.18);color:#4ade80}
.b-quarantined,.b-blocked,.b-CRITICAL{background:rgba(239,68,68,.2);color:#f87171}
.b-HIGH{background:rgba(249,115,22,.2);color:#fb923c}
.b-WARN{background:rgba(245,158,11,.2);color:#fbbf24}
.b-ok{background:rgba(34,197,94,.16);color:#4ade80}
.main{padding:20px 24px;overflow-y:auto}
.kpis{display:grid;grid-template-columns:repeat(5,minmax(130px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:14px}
.kpi .label{font-size:12px;color:var(--muted)}
.kpi .val{font-size:22px;font-weight:700;margin-top:4px;font-family:var(--mono)}
.grid2{display:grid;grid-template-columns:1.1fr .9fr;gap:16px;margin-bottom:16px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:16px}
.card h2{font-size:14px;margin-bottom:12px;display:flex;align-items:center;justify-content:space-between}
.algo-chip{display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:8px;background:var(--panel2);border:1px solid var(--border);margin:0 6px 6px 0;font-size:12px}
.algo-chip.mismatch{border-color:var(--crit);background:rgba(239,68,68,.12);color:#fca5a5}
.algo-chip .cat{font-size:10px;color:var(--muted);font-family:var(--mono)}
.timeline-item{padding:10px 12px;border-left:3px solid var(--accent);background:var(--panel2);border-radius:0 8px 8px 0;margin-bottom:8px}
.timeline-item.sec{border-left-color:var(--crit)}
.timeline-item.prog{border-left-color:var(--ok)}
.mono{font-family:var(--mono);font-size:12px}
.muted{color:var(--muted)}
.empty{color:var(--muted);padding:24px;text-align:center}
a.report-link{color:#8ab4ff;text-decoration:none;font-weight:600}
a.report-link:hover{text-decoration:underline}
@media(max-width:960px){.layout{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="topbar">
  <div class="brand"><span class="dot" id="liveDot"></span> Agent Work Judge · Live Monitor Studio</div>
  <div class="controls">
    <span class="muted mono" id="syncTime">waiting...</span>
    <button id="togglePoll" onclick="togglePolling()">暂停实时刷新</button>
    <button class="primary" id="btnAutoJudge" onclick="triggerAutoJudge()" disabled>一键 AWJ 自动深度审计</button>
  </div>
</div>
<div class="layout">
  <aside class="sidebar">
    <h3>实时会话列表</h3>
    <div id="sessionList"><div class="empty">暂无会话，使用 AgentMonitor.start() 接入即可实时出现</div></div>
  </aside>
  <main class="main" id="detailPane">
    <div class="empty">请在左侧选择一个 Agent 会话查看实时监测、安全告警与算法指纹</div>
  </main>
</div>
<script>
let selectedId = null;
let polling = true;
let timer = null;

function esc(s){return String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));}

function togglePolling(){
  polling = !polling;
  document.getElementById('togglePoll').textContent = polling ? '暂停实时刷新' : '恢复实时刷新';
  document.getElementById('liveDot').style.background = polling ? 'var(--ok)' : 'var(--muted)';
}

async function fetchSessions(){
  const res = await fetch('/api/sessions');
  const data = await res.json();
  const list = data.sessions || [];
  const el = document.getElementById('sessionList');
  if(!list.length){
    el.innerHTML = '<div class="empty">暂无会话</div>';
    return;
  }
  if(!selectedId || !list.some(s=>s.session_id===selectedId)) selectedId = list[0].session_id;
  el.innerHTML = list.map(s=>`
    <div class="sess-item ${s.session_id===selectedId?'active':''}" onclick="selectSession('${esc(s.session_id)}')">
      <div class="sess-top">
        <span class="mono">${esc(s.session_id)}</span>
        <span class="badge b-${esc(s.status)}">${esc(s.status)}</span>
      </div>
      <div class="sess-meta">
        <span>Calls: ${s.call_count}</span>
        <span>Tools: ${s.tool_count}</span>
        <span>Alerts: ${s.alert_count}</span>
        <span>Algos: ${s.algo_count}</span>
      </div>
    </div>`).join('');
  document.getElementById('syncTime').textContent = 'synced ' + new Date().toLocaleTimeString();
  if(selectedId) await loadDetail(selectedId);
}

async function selectSession(sid){
  selectedId = sid;
  await fetchSessions();
}

async function loadDetail(sid){
  const res = await fetch('/api/session/' + encodeURIComponent(sid));
  if(!res.ok) return;
  const st = await res.json();
  document.getElementById('btnAutoJudge').disabled = false;
  const m = st.metrics || {};
  const g = st.guard_state || {};
  const sm = st.statistical_monitor || {};
  const sprt = sm.sprt || {};
  const cusum = sm.cusum || {};
  const ap = st.algorithm_profile || {};
  const actualAlgos = ap.actual_algorithms || [];
  const unverified = ap.unverified_claimed_algorithms || [];
  const paradigms = ap.agent_paradigms || [];
  const insights = ap.insights || [];
  const events = st.events || [];
  const timeline = (st.timeline || []).slice().reverse();
  const awj = st.awj;

  function fmtHp(hp){
    const keys = Object.keys(hp||{});
    if(!keys.length) return '';
    return ' · ' + keys.map(k=>`${k}=${JSON.stringify(hp[k])}`).join(', ');
  }

  const awjHtml = awj && awj.ok
    ? `<span class="badge b-ok">AWJ ${esc((awj.overall||{}).verdict)} / ${esc((awj.overall||{}).severity)}</span>
       <a class="report-link" target="_blank" href="/api/session/${encodeURIComponent(sid)}/report.html">打开完整 report.html ↗</a>`
    : (awj && awj.ok === false
       ? `<span class="badge b-CRITICAL">AWJ 审计失败：${esc((awj.errors||[awj.error||'unknown'])[0])}</span>`
       : `<span class="muted">尚未运行离线深度取证（点击右上角一键执行）</span>`);

  const statBadgeClass = sm.status === 'triggered' ? 'b-CRITICAL' : (sm.status === 'watching' ? 'b-WARN' : 'b-ok');

  document.getElementById('detailPane').innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;flex-wrap:wrap;gap:10px">
      <div>
        <h1 style="font-size:19px">${esc(st.session_id)} <span class="badge b-${esc(st.status)}">${esc(st.status)}</span></h1>
        <div class="muted mono" style="margin-top:2px">agent=${esc(st.agent_id)} · updated=${esc(st.updated_at)} · enforce=${g.enforce?'ON':'OFF'}${g.storage_redaction_enabled!==false?` · STORAGE-REDACT(${g.secrets_redacted_total||0})`:''}${g.redaction_active?' · GUARD-REDACT':''}</div>
      </div>
      <div style="display:flex;align-items:center;gap:10px">${awjHtml}</div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="label">LLM / Tool 调用</div><div class="val">${m.call_count||0} / ${m.tool_count||0}</div></div>
      <div class="kpi"><div class="label">Token 消耗</div><div class="val">${m.tokens_spent||0}</div></div>
      <div class="kpi"><div class="label">告警 / CRITICAL</div><div class="val" style="color:${(m.critical_count||0)>0?'var(--crit)':'var(--text)'}">${m.alert_count||0} / ${m.critical_count||0}</div></div>
      <div class="kpi"><div class="label">识别算法 / 范式</div><div class="val">${actualAlgos.length} / ${paradigms.length}</div></div>
      <div class="kpi"><div class="label">护栏隔离状态</div><div class="val" style="font-size:16px;color:${g.quarantined?'var(--crit)':'var(--ok)'}">${g.quarantined?'QUARANTINED':'ACTIVE'}</div></div>
    </div>

    <div class="card" style="margin-bottom:16px">
      <h2>序贯统计漂移监测（SPRT / CUSUM） <span class="badge ${statBadgeClass}">${esc(sm.status || 'normal')}</span></h2>
      <div class="mono" style="display:flex;gap:18px;flex-wrap:wrap;margin-bottom:4px">
        <span>SPRT: <strong>${esc(sprt.decision || 'continue')}</strong> (LLR=${sprt.llr ?? 0} / 上界=${sprt.upper_bound ?? '-'}, 异常=${sprt.n_anomalies ?? 0}/${sprt.n_obs ?? 0})</span>
        <span>CUSUM(${esc(sm.drift_metric || 'token_deviation')}): <strong>${cusum.triggered ? 'TRIGGERED' : 'OK'}</strong> (max=${cusum.max_score ?? 0} / h=${cusum.threshold_h ?? 0.5}, n=${cusum.n_obs ?? 0})</span>
      </div>
      <div class="muted" style="font-size:12px">${esc(sm.summary || '基线稳定')}</div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>算法与求解方法智能画像 <span class="badge ${ap.method_consistency_ok!==false?'b-ok':'b-CRITICAL'}">${ap.method_consistency_ok!==false?'声称与实跑一致':'发现方法论不一致'}</span></h2>
        <div style="margin-bottom:10px">
          <div class="muted" style="font-size:12px;margin-bottom:6px">实际执行检测到的算法（AST / 符号 / 超参数）：</div>
          ${actualAlgos.length ? actualAlgos.map(a=>`<span class="algo-chip"><strong>${esc(a.name)}</strong><span class="cat">${esc(a.category)} · ${Math.round((a.confidence||0.8)*100)}%${esc(fmtHp(a.hyperparams))}</span></span>`).join('') : '<span class="muted">暂未检测到特定算法符号</span>'}
        </div>
        ${paradigms.length ? `<div style="margin-bottom:10px"><div class="muted" style="font-size:12px;margin-bottom:6px">推断的 Agent 推理与执行范式：</div>${paradigms.map(p=>`<span class="algo-chip" style="border-color:var(--accent)"><strong>${esc(p.name)}</strong><span class="cat">${Math.round((p.confidence||0.8)*100)}%</span></span>`).join('')}</div>` : ''}
        ${unverified.length ? `<div style="margin-top:8px"><div style="font-size:12px;color:#fca5a5;margin-bottom:6px">⚠ 声称使用但未在执行中检出的算法（疑似方法论造假）：</div>${unverified.map(a=>`<span class="algo-chip mismatch">${esc(a.name)}</span>`).join('')}</div>` : ''}
        ${insights.length ? `<div style="margin-top:10px"><div class="muted" style="font-size:12px;margin-bottom:6px">方法论审计洞察：</div>${insights.map(ins=>`<div class="timeline-item ${ins.level==='HIGH'?'sec':''}" style="margin-bottom:6px"><span class="badge b-${esc(ins.level)}">${esc(ins.level)}</span> <span style="margin-left:6px">${esc(ins.message)}</span></div>`).join('')}</div>` : ''}
      </div>

      <div class="card">
        <h2>实时安全与运行告警 (${events.length})</h2>
        ${events.length ? events.map(e=>`
          <div class="timeline-item sec">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <span><span class="badge b-${esc(e.level)}">${esc(e.level)}</span> <strong class="mono">${esc(e.rule_id)}</strong> (${esc(e.category)})</span>
              <span class="mono muted">${esc(e.action_taken||'none')}</span>
            </div>
            <div class="mono muted" style="margin-top:4px">${esc(JSON.stringify(e.evidence||{}).slice(0,180))}</div>
          </div>`).join('') : '<div class="empty" style="padding:12px">当前会话零告警</div>'}
      </div>
    </div>

    <div class="card">
      <h2>实时执行时间线（最新在上）</h2>
      ${timeline.length ? timeline.map(t=>`
        <div class="timeline-item ${t.type==='progress'?'prog':((t.security_flags&&t.security_flags.length)?'sec':'')}">
          <div style="display:flex;justify-content:space-between">
            <strong>#${t.seq} [${esc(t.type)}] ${esc(t.tool||t.served_model||t.kind||'')}</strong>
            <span class="mono muted">${esc(t.ts)}</span>
          </div>
          ${t.algorithms&&t.algorithms.length?`<div class="mono" style="margin-top:4px;color:#8ab4ff">算法识别: ${esc(t.algorithms.join(', '))}</div>`:''}
          ${t.security_flags&&t.security_flags.length?`<div class="mono" style="margin-top:4px;color:#f87171">安全信号: ${esc(t.security_flags.join(', '))}</div>`:''}
          ${t.preview?`<div class="muted" style="margin-top:4px">${esc(t.preview)}</div>`:''}
        </div>`).join('') : '<div class="empty">暂无轨迹记录</div>'}
    </div>
  `;
}

async function triggerAutoJudge(){
  if(!selectedId) return;
  const btn = document.getElementById('btnAutoJudge');
  btn.disabled = true;
  btn.textContent = '正在执行 AWJ 自动取证...';
  try{
    const res = await fetch('/api/session/' + encodeURIComponent(selectedId) + '/auto-judge', {method:'POST'});
    await res.json();
    await loadDetail(selectedId);
  } finally {
    btn.disabled = false;
    btn.textContent = '一键 AWJ 自动深度审计';
  }
}

let inFlight = false;
async function pollTick(){
  if(!polling || document.hidden || inFlight) return;
  inFlight = true;
  try { await fetchSessions(); } finally { inFlight = false; }
}
fetchSessions();
timer = setInterval(pollTick, 1500);
document.addEventListener('visibilitychange', ()=>{ if(!document.hidden && polling) pollTick(); });
</script>
</body>
</html>
"""


def _scan_sessions(runs_root: Path) -> list[dict]:
    if not runs_root.is_dir():
        return []
    items: list[dict] = []
    for child in sorted(runs_root.iterdir()):
        if not child.is_dir() or child.name.startswith("__"):
            continue
        state_file = child / "live_state.json"
        if state_file.is_file():
            try:
                st = json.loads(state_file.read_bytes().decode("utf-8"))
                m = st.get("metrics") or {}
                ap = st.get("algorithm_profile") or {}
                items.append({
                    "session_id": st.get("session_id") or child.name,
                    "agent_id": st.get("agent_id") or "",
                    "status": st.get("status") or "unknown",
                    "updated_at": st.get("updated_at") or "",
                    "call_count": m.get("call_count", 0),
                    "tool_count": m.get("tool_count", 0),
                    "alert_count": m.get("alert_count", 0),
                    "algo_count": len(ap.get("actual_algorithms") or []),
                })
                continue
            except Exception:
                pass
        if (child / "calls.jsonl").is_file() or (child / "events.jsonl").is_file():
            items.append({
                "session_id": child.name,
                "agent_id": "",
                "status": "recorded",
                "updated_at": "",
                "call_count": 0,
                "tool_count": 0,
                "alert_count": 0,
                "algo_count": 0,
            })
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return items


def _read_session_state(runs_root: Path, session_id: str) -> dict | None:
    sid = _safe_id(session_id, "session_id")
    sdir = runs_root / sid
    if not sdir.is_dir():
        return None
    state_file = sdir / "live_state.json"
    if state_file.is_file():
        return json.loads(state_file.read_bytes().decode("utf-8"))
    store = RecordStore(runs_root)
    calls = store.read_calls(sid)
    events = store.read_events(sid)
    return {
        "session_id": sid,
        "agent_id": calls[0].get("agent_id") if calls else "",
        "status": "recorded",
        "updated_at": calls[-1].get("ts") if calls else "",
        "metrics": {"call_count": len(calls), "tool_count": len(events), "tokens_spent": 0, "cost_spent": 0.0, "alert_count": 0, "critical_count": 0},
        "guard_state": {"enforce": False, "quarantined": False},
        "algorithm_profile": {"actual_algorithms": [], "claimed_algorithms": [], "unverified_claimed_algorithms": [], "method_consistency_ok": True},
        "events": [],
        "timeline": [],
        "awj": None,
    }


def _run_awj_for_session(runs_root: Path, session_id: str) -> dict:
    sid = _safe_id(session_id, "session_id")
    store = RecordStore(runs_root)
    sdir = runs_root / sid
    case_dir = sdir / "awj_case"
    run_dir = sdir / "awj_run"
    export_session_to_awj_case(store, sid, case_dir)
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import auto_claimer  # noqa: E402

    res = auto_claimer.VerifierGuidedAutoClaimer(max_rounds=3).run(case_dir, run_dir)
    overall = {}
    if res.judgement_path and res.judgement_path.is_file():
        overall = json.loads(res.judgement_path.read_text(encoding="utf-8")).get("overall") or {}
    awj_summary = {
        "ok": res.ok,
        "rounds": res.rounds,
        "case_dir": str(case_dir),
        "run_dir": str(run_dir),
        "judgement_path": str(res.judgement_path) if res.judgement_path else None,
        "report_html": str(run_dir / "report.html") if (run_dir / "report.html").is_file() else None,
        "overall": overall,
        "errors": res.errors,
    }
    state_file = sdir / "live_state.json"
    if state_file.is_file():
        with _lock_for(state_file):
            st = json.loads(state_file.read_bytes().decode("utf-8"))
            st["awj"] = awj_summary
            _atomic_write_bytes(state_file, (json.dumps(st, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return awj_summary


def create_live_server(runs_root: str | Path, host: str = "127.0.0.1", port: int = 8780) -> ThreadingHTTPServer:
    root_path = Path(runs_root)
    monitors: dict[str, AgentMonitor] = {}
    monitors_lock = threading.Lock()

    def _get_monitor(session_id: str, *, agent_id: str = "dsh-agent", enforce: bool = False) -> AgentMonitor:
        sid = _safe_id(session_id, "session_id")
        with monitors_lock:
            mon = monitors.get(sid)
            if mon is None:
                mon = AgentMonitor(sid, agent_id=agent_id, root=root_path, enforce=enforce)
                monitors[sid] = mon
            elif enforce and not mon.enforce:
                mon.set_enforce(True)
            return mon

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return None

        def _send_cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors()
            self.end_headers()

        def _send_json(self, payload: dict, status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._send_cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict:
            raw_len = self.headers.get("Content-Length") or "0"
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError(f"非法 Content-Length: {raw_len!r}") from exc
            if length < 0:
                raise ValueError("Content-Length 不得为负数")
            if length > MAX_REQUEST_BODY_BYTES:
                raise _PayloadTooLargeError(f"请求体超过上限 {MAX_REQUEST_BODY_BYTES} 字节")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"非法 JSON 请求体：{exc}") from exc
            if not isinstance(data, dict):
                raise ValueError("JSON 请求体顶层必须为对象")
            return data

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path in ("/", "/index.html"):
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self._send_cors()
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/health":
                self._send_json({"ok": True, "service": "agent-work-judge-live"})
                return
            if path == "/api/sessions":
                self._send_json({"sessions": _scan_sessions(root_path)})
                return
            if path.startswith("/api/session/"):
                rest = path[len("/api/session/"):]
                if rest.endswith("/report.html"):
                    sid = urllib.parse.unquote(rest[:-len("/report.html")])
                    try:
                        safe_sid = _safe_id(sid, "session_id")
                    except ValueError as exc:
                        self._send_json({"error": str(exc)}, 400)
                        return
                    rpt = root_path / safe_sid / "awj_run" / "report.html"
                    if not rpt.is_file():
                        self._send_json({"error": "report.html not generated yet"}, 404)
                        return
                    raw = rpt.read_bytes()
                    self.send_response(HTTPStatus.OK)
                    self._send_cors()
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                sid = urllib.parse.unquote(rest)
                try:
                    st = _read_session_state(root_path, sid)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                    return
                if st is None:
                    self._send_json({"error": "session not found"}, 404)
                    return
                self._send_json(st)
                return
            self._send_json({"error": "not found"}, 404)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path == "/api/check":
                try:
                    body = self._read_json_body()
                    sid = str(body.get("session_id") or "")
                    check_type = str(body.get("check_type") or "tool")
                    mon = _get_monitor(
                        sid,
                        agent_id=str(body.get("agent_id") or "dsh-agent"),
                        enforce=bool(body.get("enforce", True)),
                    )
                    if check_type == "request":
                        verdict = mon.guard.check_request(mon.session_id)
                    elif check_type == "tool":
                        verdict = mon.preflight_tool(str(body.get("tool") or "tool"), body.get("args"))
                    else:
                        self._send_json({"ok": False, "error": f"unknown check_type: {check_type!r}"}, 400)
                        return
                    if not verdict.allowed:
                        self._send_json({
                            "ok": False,
                            "allowed": False,
                            "reason": verdict.reason,
                            "retry_after_ms": verdict.retry_after_ms,
                            "state": mon.state,
                        }, 403)
                        return
                    self._send_json({"ok": True, "allowed": True, "reason": None})
                except _PayloadTooLargeError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 413)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path == "/api/ingest":
                try:
                    body = self._read_json_body()
                    sid = str(body.get("session_id") or "")
                    etype = str(body.get("event_type") or "")
                    mon = _get_monitor(
                        sid,
                        agent_id=str(body.get("agent_id") or "dsh-agent"),
                        enforce=bool(body.get("enforce", False)),
                    )
                    if etype == "pre_tool_call":
                        mon.pre_tool_call(str(body.get("tool") or "tool"), body.get("args"))
                    elif etype == "tool_call":
                        mon.tool_call(
                            str(body.get("tool") or "tool"),
                            body.get("args"),
                            body.get("result"),
                        )
                    elif etype == "llm_call":
                        req_body = body.get("request") if isinstance(body.get("request"), dict) else {
                            "model": body.get("requested_model") or "deepseek-chat",
                            "messages": [{"role": "user", "content": str(body.get("prompt") or "")}],
                        }
                        resp_body = body.get("response") if isinstance(body.get("response"), dict) else {
                            "model": body.get("served_model") or body.get("requested_model") or "deepseek-chat",
                            "choices": [{"message": {"content": str(body.get("output") or "")}}],
                            "usage": body.get("usage") or {},
                        }
                        mon.llm_call(
                            lambda _b, rb=resp_body: {"status": int(body.get("status", 200)), "headers": {}, "body": rb},
                            body=req_body,
                            upstream_provider=body.get("upstream_provider"),
                            route=body.get("route") or "/v1/chat/completions",
                        )
                    elif etype == "progress":
                        mon.progress(str(body.get("kind") or "step"), body.get("detail"))
                    elif etype == "session_end":
                        with mon._lock:
                            mon._status = "completed" if mon._status == "running" else mon._status
                        if body.get("auto_awj"):
                            mon.run_awj()
                        else:
                            mon.sync_state()
                    else:
                        self._send_json({"ok": False, "error": f"unknown event_type: {etype!r}"}, 400)
                        return
                    self._send_json({"ok": True, "allowed": True, "state": mon.state})
                except GuardBlockedError as exc:
                    self._send_json({
                        "ok": False,
                        "allowed": False,
                        "reason": exc.verdict.reason,
                        "retry_after_ms": exc.verdict.retry_after_ms,
                    }, 403)
                except _PayloadTooLargeError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 413)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                return

            if path.startswith("/api/session/") and path.endswith("/auto-judge"):
                sid = urllib.parse.unquote(path[len("/api/session/"):-len("/auto-judge")])
                try:
                    safe_sid = _safe_id(sid, "session_id")
                    with monitors_lock:
                        active_mon = monitors.get(safe_sid)
                    if active_mon is not None:
                        result = active_mon.run_awj()
                    else:
                        result = _run_awj_for_session(root_path, safe_sid)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                    return
                self._send_json(result)
                return
            self._send_json({"error": "not found"}, 404)

    return ThreadingHTTPServer((host, int(port)), Handler)


def serve_live_ui(runs_root: str | Path, host: str = "127.0.0.1", port: int = 8780) -> int:
    server = create_live_server(runs_root, host=host, port=port)
    print(f"Live Monitor Studio 已启动：http://{host}:{port}/  （监控目录：{Path(runs_root).resolve()}）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
