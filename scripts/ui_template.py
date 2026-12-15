#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ui_template.py — 结果展示 UI 的 HTML 骨架与内联 CSS / JS（W4）

两种形态共用：自包含 report.html 与 cli ui 的服务端渲染页面。
约束：单文件自包含，CSS 写在 <style>、JS 写在 <script>，不拆外部文件；
零外部依赖（不引 CDN、外网字体、脚本），字体用系统栈。
"""

from __future__ import annotations

CSS = """
:root{
  --bg:#F6F7F9; --card:#FFFFFF; --line:#E4E7EC; --fg:#1F2933; --muted:#5B6673;
  --accent:#1D4ED8; --accent-soft:#EFF4FF;
  --ok-fg:#15803D; --ok-bg:#DCFCE7; --warn-fg:#B45309; --warn-bg:#FEF3C7;
  --bad-fg:#B91C1C; --bad-bg:#FEE2E2; --neutral-fg:#4B5563; --neutral-bg:#E5E7EB;
  --info-fg:#1E40AF; --info-bg:#DBEAFE;
  --mono: ui-monospace, Consolas, "Courier New", monospace;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--fg);
  font:14px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
code,.mono{font-family:var(--mono);font-size:12px}
.nowrap{white-space:nowrap}
h2{font-size:16px;margin:0 0 12px}
h3{font-size:14px;margin:18px 0 8px;color:var(--muted);font-weight:600}
p{margin:8px 0}
a{color:var(--accent)}
.topbar{background:var(--card);border-bottom:1px solid var(--line)}
.topbar-inner{max-width:1280px;margin:0 auto;padding:12px 16px;display:flex;flex-wrap:wrap;
  gap:8px 16px;align-items:center;justify-content:space-between}
.brand{display:flex;align-items:center;gap:8px}
.brand-mark{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;
  border-radius:6px;background:var(--accent);color:#fff;font-weight:700;font-size:12px}
.brand-name{font-weight:600}
.backlink{font-size:13px;text-decoration:none}
.meta{display:flex;flex-wrap:wrap;gap:6px}
.chip-meta{display:inline-flex;gap:4px;padding:2px 8px;border:1px solid var(--line);border-radius:999px;
  font-size:12px;color:var(--muted);background:#fff}
.secnav{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.96);
  border-bottom:1px solid var(--line);display:flex;gap:2px;overflow-x:auto;padding:0 12px}
.secnav a{padding:10px 12px;color:var(--muted);text-decoration:none;white-space:nowrap;
  border-bottom:2px solid transparent;font-size:13px}
.secnav a.active{color:var(--accent);border-bottom-color:var(--accent);font-weight:600}
.layout{max-width:1280px;margin:0 auto;padding:20px 16px 64px;display:grid;
  grid-template-columns:minmax(0,1fr) 300px;gap:20px;align-items:start}
.layout-single{grid-template-columns:minmax(0,1fr)}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin-bottom:20px}
.card-danger{border-color:#FCA5A5}
.side-card{position:sticky;top:56px}
.verdict-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}
.badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:12px;
  font-weight:600;border:1px solid transparent}
.badge + .badge{margin-left:6px}
.v-COMPLETED{color:var(--ok-fg);background:var(--ok-bg)}
.v-PARTIAL{color:var(--warn-fg);background:var(--warn-bg)}
.v-FAILED{color:var(--bad-fg);background:var(--bad-bg)}
.v-UNVERIFIABLE{color:var(--neutral-fg);background:var(--neutral-bg)}
.s-CRITICAL{color:#991B1B;background:#FEE2E2}
.s-HIGH{color:#B45309;background:#FFEDD5}
.s-MEDIUM{color:#92400E;background:#FEF3C7}
.s-LOW{color:var(--info-fg);background:var(--info-bg)}
.s-NONE{color:var(--neutral-fg);background:#F3F4F6}
.review{color:var(--bad-fg);background:#FEF2F2;border-color:#FCA5A5}
.tag{display:inline-block;padding:1px 6px;border:1px solid var(--line);border-radius:4px;
  font-size:12px;color:var(--muted);margin-right:6px}
.kv{margin:0}
.kv-row{display:flex;gap:12px;padding:6px 0;border-bottom:1px dashed var(--line)}
.kv-row:last-child{border-bottom:none}
.kv-row dt{flex:0 0 220px;color:var(--muted);font-size:13px}
.kv-row dd{margin:0;flex:1 1 auto;min-width:0}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin-top:14px}
.stat{display:flex;flex-direction:column;align-items:flex-start;padding:8px 12px;border:1px solid var(--line);
  border-radius:6px;min-width:92px;background:#fff}
.stat-num{font-size:20px;font-weight:700;line-height:1.2}
.stat-label{font-size:12px;color:var(--muted)}
.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:13px;background:#fff}
th,td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{background:#FAFBFC;color:var(--muted);font-weight:600;white-space:nowrap}
tbody tr:nth-child(even){background:#FCFDFE}
tbody tr:hover{background:var(--accent-soft)}
td.num{text-align:right;font-family:var(--mono)}
td.wide{min-width:260px}
tr.flash{animation:flash 1.6s ease-out}
@keyframes flash{from{background:#FEF3C7}to{background:transparent}}
.chip{font:12px/1 var(--mono);padding:4px 6px;border:1px solid var(--line);border-radius:4px;
  background:#fff;color:var(--accent);cursor:pointer;margin:0 4px 4px 0;white-space:nowrap}
.chip:hover{border-color:var(--accent);background:var(--accent-soft)}
.chip-finding{color:var(--muted)}
.chip-finding:hover{color:var(--accent)}
.filter{display:flex;align-items:center;gap:6px;margin-bottom:10px;flex-wrap:wrap}
.filter-btn{padding:4px 10px;border:1px solid var(--line);border-radius:4px;background:#fff;
  color:var(--muted);font-size:12px;cursor:pointer}
.filter-btn.active{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}
.filter-note{font-size:12px;color:var(--muted);margin-left:4px}
.scope summary{cursor:pointer;color:var(--accent);font-size:12px}
.scope-body{margin-top:6px;padding:8px;background:#FAFBFC;border:1px solid var(--line);border-radius:4px;
  font-size:12px;color:var(--muted)}
.sub{margin-top:4px;font-size:12px;color:var(--muted)}
.empty{padding:10px;border:1px dashed var(--line);border-radius:6px;color:var(--muted);background:#FAFBFC}
.hint{padding:8px 10px;border:1px solid #FCD34D;background:#FEF3C7;border-radius:6px;color:#92400E}
.muted{color:var(--muted)}
.small{font-size:12px}
.narrative{background:#FAFBFC;border:1px solid var(--line);border-radius:6px;padding:12px}
.fab,.unv{border:1px solid var(--line);border-left:3px solid var(--bad-fg);border-radius:6px;
  padding:12px;margin-bottom:12px;background:#fff}
.unv{border-left-color:var(--neutral-fg)}
.fab h3,.unv h3{margin:0 0 8px;color:var(--fg);display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.dot{color:var(--muted)}
.fab-grade{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.row-inline{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.tips{margin:0;padding-left:18px;color:var(--muted);font-size:13px}
.dash-table tbody tr{cursor:pointer}
.dash-table td a{text-decoration:none}
.row-bad{background:#FEF2F2}
.backdrop{position:fixed;inset:0;background:rgba(15,23,42,.35);z-index:30}
.drawer{position:fixed;top:0;right:0;bottom:0;width:440px;max-width:100%;background:#fff;
  border-left:1px solid var(--line);box-shadow:-8px 0 24px rgba(15,23,42,.10);z-index:40;
  display:flex;flex-direction:column}
.drawer[hidden],.backdrop[hidden]{display:none}
.drawer-head{display:flex;align-items:center;justify-content:space-between;gap:8px;
  padding:12px 16px;border-bottom:1px solid var(--line)}
.drawer-head h2{margin:0;font-size:15px}
.drawer-close{border:1px solid var(--line);background:#fff;border-radius:4px;padding:4px 10px;
  cursor:pointer;font-size:12px;color:var(--muted)}
.drawer-body{padding:16px;overflow:auto;flex:1 1 auto}
.drawer-body h3{margin:14px 0 6px}
.raw-text{white-space:pre-wrap;word-break:break-word;background:#FAFBFC;border:1px solid var(--line);
  border-radius:6px;padding:10px;font-family:var(--mono);font-size:12px;margin:0}
.fields{margin:0}
.field{display:flex;gap:10px;padding:4px 0;border-bottom:1px dashed var(--line)}
.field dt{flex:0 0 130px;color:var(--muted);font-size:12px}
.field dd{margin:0;flex:1 1 auto;min-width:0;font-size:12px;word-break:break-word}
.raw pre{background:#FAFBFC;border:1px solid var(--line);border-radius:6px;padding:10px;
  font-family:var(--mono);font-size:12px;overflow:auto;margin:6px 0 0}
.error{padding:10px;border:1px solid #FCA5A5;background:#FEF2F2;border-radius:6px;color:var(--bad-fg)}
@media (max-width:1199px){.layout{grid-template-columns:minmax(0,1fr)}.side-card{position:static}}
@media (max-width:767px){.layout{padding:12px 10px 48px}.card{padding:12px}
  .kv-row{flex-direction:column;gap:2px}.kv-row dt{flex:none}}
@media print{.secnav,.drawer,.backdrop,.filter,.backlink{display:none}
  .layout{display:block;max-width:none}.card{break-inside:avoid;border-color:#ccc}}
"""

# 详情页脚本：证据抽屉、筛选、导航高亮、打印展开。数据由调用方以 const 声明内嵌。
DETAIL_JS = """
(function () {
  var drawer = document.getElementById('drawer');
  var backdrop = document.getElementById('backdrop');
  var body = document.getElementById('drawer-body');
  var title = document.getElementById('drawer-title');
  var closeBtn = document.getElementById('drawer-close');
  var lastTrigger = null;

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }

  function fieldValue(v) {
    if (v === null || v === undefined) { return '<span class="muted">—</span>'; }
    if (typeof v === 'object') { return '<code>' + esc(JSON.stringify(v)) + '</code>'; }
    return '<span>' + esc(v) + '</span>';
  }

  function renderEntry(item) {
    var h = '';
    h += '<p class="muted"><span>来源文件：</span><code>' + esc(META.case_dir + '/' + item.file) + '</code></p>';
    h += '<h3><span>原文</span></h3>';
    h += '<pre class="raw-text">' + esc(item.text || '（该条目无原文承载字段）') + '</pre>';
    h += '<h3><span>关键字段</span></h3><dl class="fields">';
    (item.fields || []).forEach(function (kv) {
      h += '<div class="field"><dt><span>' + esc(kv[0]) + '</span></dt><dd>' + fieldValue(kv[1]) + '</dd></div>';
    });
    h += '</dl>';
    h += '<details class="raw"><summary><span>完整条目 JSON</span></summary><pre>'
       + esc(JSON.stringify(item.raw, null, 2)) + '</pre></details>';
    return h;
  }

  function openEntry(id, trigger) {
    lastTrigger = trigger || null;
    title.textContent = id;
    drawer.hidden = false;
    backdrop.hidden = false;
    if (META.live) {
      body.innerHTML = '<p class="muted"><span>读取中…</span></p>';
      fetch('/api/entry?case=' + encodeURIComponent(META.case_id) + '&id=' + encodeURIComponent(id))
        .then(function (r) {
          if (!r.ok) { return r.text().then(function (t) { throw new Error(t || ('HTTP ' + r.status)); }); }
          return r.json();
        })
        .then(function (item) { body.innerHTML = renderEntry(item); })
        .catch(function (err) {
          body.innerHTML = '<p class="error"><span>读取失败：' + esc(err.message) + '</span></p>';
        });
      return;
    }
    if (!EVIDENCE) {
      body.innerHTML = '<p class="error"><span>未提供 case 目录，无法显示条目原文；'
        + '重渲染时加 --case 即可内嵌。</span></p>';
      return;
    }
    var item = EVIDENCE[id];
    body.innerHTML = item
      ? renderEntry(item)
      : '<p class="error"><span>内嵌索引中没有该条目。</span></p>';
  }

  function closeDrawer() {
    drawer.hidden = true;
    backdrop.hidden = true;
    if (lastTrigger) { lastTrigger.focus(); }
  }

  function jumpToFinding(id) {
    var row = document.getElementById('row-' + id);
    if (!row) { return; }
    row.scrollIntoView({ block: 'center' });
    row.classList.add('flash');
    setTimeout(function () { row.classList.remove('flash'); }, 1600);
  }

  document.addEventListener('click', function (e) {
    var entry = e.target.closest('[data-entry]');
    if (entry) { openEntry(entry.getAttribute('data-entry'), entry); return; }
    var finding = e.target.closest('[data-finding]');
    if (finding) { jumpToFinding(finding.getAttribute('data-finding')); }
  });

  closeBtn.addEventListener('click', closeDrawer);
  backdrop.addEventListener('click', closeDrawer);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !drawer.hidden) { closeDrawer(); }
  });

  Array.prototype.forEach.call(document.querySelectorAll('[data-filter-group]'), function (group) {
    var target = document.getElementById(group.getAttribute('data-filter-group'));
    var note = document.getElementById(group.getAttribute('data-filter-group') + '-note');
    group.addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-filter]');
      if (!btn) { return; }
      Array.prototype.forEach.call(group.querySelectorAll('button[data-filter]'), function (b) {
        b.classList.toggle('active', b === btn);
      });
      var mode = btn.getAttribute('data-filter');
      var rows = Array.prototype.slice.call(target.querySelectorAll('tbody tr'));
      rows.forEach(function (tr) {
        tr.hidden = (mode === 'issue' && tr.getAttribute('data-verdict') === 'COMPLETED');
      });
      if (note) {
        note.innerHTML = '<span>显示 ' + rows.filter(function (tr) { return !tr.hidden; }).length
          + ' / ' + rows.length + ' 行</span>';
      }
    });
  });

  var links = Array.prototype.slice.call(document.querySelectorAll('.secnav a'));
  var sections = links.map(function (a) { return document.querySelector(a.getAttribute('href')); })
                      .filter(Boolean);
  function onScroll() {
    var y = window.scrollY + 120;
    var current = sections[0];
    sections.forEach(function (s) { if (s.offsetTop <= y) { current = s; } });
    links.forEach(function (a) {
      a.classList.toggle('active', a.getAttribute('href') === '#' + current.id);
    });
  }
  if (sections.length) {
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }

  window.addEventListener('beforeprint', function () {
    Array.prototype.forEach.call(document.querySelectorAll('details'), function (d) { d.open = true; });
  });
})();
"""

# 仪表盘脚本：按 data 属性筛选行（全部 / 需人工复核 / 有疑似编造 / 有无法判断）。
DASHBOARD_JS = """
(function () {
  var group = document.querySelector('[data-dash-filter]');
  if (!group) { return; }
  var table = document.getElementById('dash-table');
  var note = document.getElementById('dash-note');
  group.addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-filter]');
    if (!btn) { return; }
    Array.prototype.forEach.call(group.querySelectorAll('button[data-filter]'), function (b) {
      b.classList.toggle('active', b === btn);
    });
    var mode = btn.getAttribute('data-filter');
    var rows = Array.prototype.slice.call(table.querySelectorAll('tbody tr'));
    rows.forEach(function (tr) {
      var show = true;
      if (mode === 'review') { show = tr.getAttribute('data-review') === 'true'; }
      if (mode === 'fabrication') { show = Number(tr.getAttribute('data-fab') || 0) > 0; }
      if (mode === 'unverified') { show = Number(tr.getAttribute('data-unv') || 0) > 0; }
      tr.hidden = !show;
    });
    if (note) {
      note.innerHTML = '<span>显示 ' + rows.filter(function (tr) { return !tr.hidden; }).length
        + ' / ' + rows.length + ' 个 case</span>';
    }
  });
  Array.prototype.forEach.call(table.querySelectorAll('tbody tr'), function (tr) {
    tr.addEventListener('click', function (e) {
      if (e.target.closest('a')) { return; }
      var link = tr.querySelector('a[data-case-link]');
      if (link) { window.location.href = link.getAttribute('href'); }
    });
  });
})();
"""


def document(title: str, body: str, data: str, script: str) -> str:
    """拼出完整 HTML 文档：内联 CSS、内联数据、内联脚本，不引任何外部资源。"""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title}</title>\n"
        f"<style>{CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "<script>\n"
        f"{data}\n"
        f"{script}\n"
        "</script>\n"
        "</body>\n"
        "</html>\n"
    )
