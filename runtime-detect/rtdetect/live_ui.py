#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""live_ui.py — Agent 运行时实时监测与算法画像 Studio UI（零外部依赖，仅标准库 http.server）。

功能：
  - 以人类可读的对话名称、任务摘要、主对话/后台子任务分组展示全部会话（告别纯 UUID 列表）
  - 一分钟审计总览 + 实时 KPI 指标 + 护栏状态 + 中文化安全/行为告警 + 可读时间线
  - 算法与求解方法智能画像（AST 实跑 vs 回复声称一致性核验、中文分类与工程诊断）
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
from .live import AgentMonitor, GuardBlockedError, derive_session_display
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
<title>Agent Work Judge · Live Monitor Studio（实时伴随审计）</title>
<style>
:root{
  --bg:#0b0f17;--panel:#121826;--panel2:#182133;--border:#243047;--text:#e6edf7;--muted:#93a4be;--faint:#6e809d;
  --accent:#4f8cff;--ok:#22c55e;--warn:#f59e0b;--high:#f97316;--crit:#ef4444;
  --active-bg:#1b263d;--soft-bg:rgba(255,255,255,.03);--code-bg:rgba(0,0,0,.28);--body-sub:#cbd5e1;
  --mono:ui-monospace,SFMono-Regular,Consolas,monospace;
}
:root[data-theme="light"]{
  --bg:#f5f7fb;--panel:#ffffff;--panel2:#f8fafc;--border:#dce3ee;--text:#111827;--muted:#4b5563;--faint:#6b7280;
  --accent:#2563eb;--ok:#16a34a;--warn:#d97706;--high:#ea580c;--crit:#dc2626;
  --active-bg:#eff6ff;--soft-bg:#f8fafc;--code-bg:#f1f5f9;--body-sub:#374151;
}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.55}
.topbar{display:flex;align-items:center;justify-content:space-between;padding:13px 22px;background:var(--panel);border-bottom:1px solid var(--border);position:sticky;top:0;z-index:10;gap:12px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;font-size:15px}
.brand-sub{font-size:12px;color:var(--muted);font-weight:400;margin-left:4px}
.dot{width:10px;height:10px;border-radius:50%;background:var(--ok);box-shadow:0 0 10px var(--ok);flex-shrink:0}
.controls{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
button{background:var(--panel2);color:var(--text);border:1px solid var(--border);padding:7px 13px;border-radius:8px;cursor:pointer;font-size:13px;font-weight:500;font-family:inherit}
button:hover{border-color:var(--accent)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
button.primary:disabled{opacity:.5;cursor:not-allowed}
.layout{display:grid;grid-template-columns:320px 1fr;min-height:calc(100vh - 54px)}
.sidebar{background:var(--panel);border-right:1px solid var(--border);padding:14px;overflow-y:auto}
.side-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;gap:8px}
.side-head h3{font-size:13px;color:var(--text);font-weight:700}
.filter-tabs{display:flex;gap:6px;margin-bottom:12px}
.filter-tab{flex:1;padding:6px 8px;font-size:12px;border-radius:8px;background:var(--panel2);color:var(--muted);border:1px solid var(--border);text-align:center}
.filter-tab.active{background:rgba(79,140,255,.16);border-color:var(--accent);color:var(--accent);font-weight:600}
.tl-filter{display:inline-flex;gap:6px}
.tl-filter button{padding:4px 10px;font-size:12px;border-radius:6px}
.tl-filter button.active{background:rgba(79,140,255,.16);border-color:var(--accent);color:var(--accent);font-weight:600}
.sess-item{padding:11px 12px;border:1px solid var(--border);border-radius:10px;margin-bottom:9px;cursor:pointer;background:var(--panel2);transition:.15s}
.sess-item:hover,.sess-item.active{border-color:var(--accent);background:var(--active-bg)}
.sess-title{font-size:13.5px;font-weight:700;color:var(--text);line-height:1.35;margin-bottom:5px;word-break:break-word}
.sess-row{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:5px;flex-wrap:wrap}
.sess-meta{font-size:12px;color:var(--muted);display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.sess-id-tag{font-family:var(--mono);font-size:11px;color:var(--faint)}
.badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600;white-space:nowrap}
.b-primary{background:rgba(79,140,255,.16);color:#3b82f6}
.b-subagent{background:rgba(148,163,184,.18);color:var(--muted)}
.b-running,.b-active{background:rgba(79,140,255,.16);color:#3b82f6}
.b-completed,.b-ok{background:rgba(34,197,94,.16);color:#16a34a}
.b-recorded{background:rgba(148,163,184,.18);color:var(--muted)}
.b-quarantined,.b-blocked,.b-CRITICAL,.b-bad{background:rgba(239,68,68,.18);color:#dc2626}
.b-HIGH{background:rgba(249,115,22,.18);color:#ea580c}
.b-WARN,.b-warn,.b-MEDIUM{background:rgba(245,158,11,.18);color:#d97706}
:root:not([data-theme="light"]) .b-primary,:root:not([data-theme="light"]) .b-running,:root:not([data-theme="light"]) .b-active{color:#9cc2ff}
:root:not([data-theme="light"]) .b-completed,:root:not([data-theme="light"]) .b-ok{color:#4ade80}
:root:not([data-theme="light"]) .b-quarantined,:root:not([data-theme="light"]) .b-blocked,:root:not([data-theme="light"]) .b-CRITICAL,:root:not([data-theme="light"]) .b-bad{color:#fca5a5}
:root:not([data-theme="light"]) .b-HIGH{color:#fdba74}
:root:not([data-theme="light"]) .b-WARN,:root:not([data-theme="light"]) .b-warn,:root:not([data-theme="light"]) .b-MEDIUM{color:#fcd34d}
.main{padding:20px 26px 40px;overflow-y:auto;max-width:1280px}
.hero{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:14px;flex-wrap:wrap;gap:12px}
.hero-title{font-size:21px;font-weight:700;line-height:1.35;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.hero-summary{margin-top:6px;padding:8px 12px;background:var(--soft-bg);border:1px solid var(--border);border-radius:8px;font-size:13px;color:var(--body-sub)}
.hero-meta{margin-top:6px;font-size:12px;color:var(--muted);display:flex;gap:12px;flex-wrap:wrap;align-items:center}
.exec-banner{border-radius:12px;padding:14px 16px;margin-bottom:16px;border:1px solid var(--border);background:var(--panel);break-inside:avoid;page-break-inside:avoid}
.exec-banner.ok{border-left:4px solid var(--ok);background:linear-gradient(90deg,rgba(34,197,94,.1),var(--panel) 45%)}
.exec-banner.warn{border-left:4px solid var(--warn);background:linear-gradient(90deg,rgba(245,158,11,.12),var(--panel) 45%)}
.exec-banner.bad{border-left:4px solid var(--crit);background:linear-gradient(90deg,rgba(239,68,68,.13),var(--panel) 45%)}
.exec-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.exec-headline{font-size:15px;font-weight:700}
.exec-list{margin:6px 0 0;padding-left:18px;font-size:13px;color:var(--body-sub)}
.exec-list li{margin:2px 0}
.kpis{display:grid;grid-template-columns:repeat(5,minmax(130px,1fr));gap:12px;margin-bottom:16px}
.kpi{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:13px 14px;break-inside:avoid;page-break-inside:avoid}
.kpi .label{font-size:12px;color:var(--muted)}
.kpi .val{font-size:21px;font-weight:700;margin-top:4px}
.kpi .sub{font-size:11.5px;color:var(--faint);margin-top:2px}
.grid2{display:grid;grid-template-columns:1.05fr .95fr;gap:16px;margin-bottom:16px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:16px;margin-bottom:16px}
.grid2 .card{margin-bottom:0}
.card h2{font-size:14.5px;margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.sec-sub{font-size:12px;color:var(--muted);margin:8px 0 6px;font-weight:600}
.algo-chip{display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border-radius:8px;background:var(--panel2);border:1px solid var(--border);margin:0 6px 6px 0;font-size:12.5px}
.algo-chip.mismatch{border-color:var(--crit);background:rgba(239,68,68,.14);color:var(--crit)}
:root:not([data-theme="light"]) .algo-chip.mismatch{color:#fca5a5}
.algo-chip .cat{font-size:11px;color:var(--muted)}
.alert-card{padding:10px 12px;border-left:3px solid var(--crit);background:var(--panel2);border-radius:0 8px 8px 0;margin-bottom:9px;break-inside:avoid;page-break-inside:avoid}
.alert-card.warn{border-left-color:var(--warn)}
.alert-top{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.alert-desc{font-size:12.5px;color:var(--body-sub);margin-top:4px}
.alert-hits{margin:6px 0 4px;padding-left:18px;font-size:12px;color:var(--text)}
.alert-hits li{margin:2px 0}
.alert-action{font-size:12px;color:var(--muted);margin-top:4px}
details.tech{margin-top:6px;font-size:11.5px;color:var(--muted)}
details.tech summary{cursor:pointer;color:var(--faint)}
details.tech pre{margin-top:5px;padding:8px;background:var(--code-bg);border-radius:6px;overflow-x:auto;font-family:var(--mono);font-size:11px;color:var(--body-sub);white-space:pre-wrap;word-break:break-all}
.timeline-item{padding:10px 12px;border-left:3px solid var(--accent);background:var(--panel2);border-radius:0 8px 8px 0;margin-bottom:8px;break-inside:avoid;page-break-inside:avoid}
.timeline-item.sec{border-left-color:var(--crit)}
.timeline-item.prog{border-left-color:var(--ok)}
.mono{font-family:var(--mono);font-size:12px}
.muted{color:var(--muted)}
.faint{color:var(--faint);font-size:12px}
.empty{color:var(--muted);padding:20px;text-align:center}
a.report-link{display:inline-flex;align-items:center;gap:4px;padding:6px 12px;border-radius:8px;background:rgba(79,140,255,.14);border:1px solid rgba(79,140,255,.45);color:var(--accent);text-decoration:none;font-weight:600;font-size:13px}
a.report-link:hover{background:rgba(79,140,255,.24)}
@media(max-width:1024px){.layout{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}
@media print{
  :root,:root[data-theme="light"]{
    --bg:#ffffff;--panel:#ffffff;--panel2:#f9fafb;--border:#d1d5db;--text:#111827;--muted:#374151;--faint:#4b5563;
    --accent:#1d4ed8;--ok:#15803d;--warn:#b45309;--high:#c2410c;--crit:#b91c1c;--soft-bg:#f9fafb;--code-bg:#f3f4f6;--body-sub:#1f2937;
  }
  body{background:#fff !important;color:#111827 !important;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .topbar{position:static;border-bottom:2px solid #d1d5db}
  .controls,.sidebar,.tl-filter,details.tech{display:none !important}
  .layout{display:block}
  .main{padding:12px 0;max-width:100%}
  .kpis{grid-template-columns:repeat(5,1fr);gap:8px}
  .grid2{display:block}
  .grid2 .card{margin-bottom:14px}
  .card,.kpi,.exec-banner,.alert-card,.timeline-item{break-inside:avoid;page-break-inside:avoid;box-shadow:none}
}
</style>
</head>
<body>
<div class="topbar">
  <div class="brand">
    <span class="dot" id="liveDot"></span>
    <span>Agent Work Judge · 实时伴随审计控制台</span>
    <span class="brand-sub">让每次 AI 对话的安全风险、实跑算法与报告真实性一目了然</span>
  </div>
  <div class="controls">
    <span class="muted mono" id="syncTime">连接中...</span>
    <button id="toggleTheme" onclick="toggleTheme()">切换浅色主题</button>
    <button id="togglePoll" onclick="togglePolling()">暂停刷新</button>
    <button class="primary" id="btnAutoJudge" onclick="triggerAutoJudge()" disabled>一键运行深度证据链审计</button>
  </div>
</div>
<div class="layout">
  <aside class="sidebar">
    <div class="side-head">
      <h3>对话与任务列表</h3>
      <span class="faint" id="sessCountLabel"></span>
    </div>
    <div class="filter-tabs">
      <button class="filter-tab active" id="tabPrimary" onclick="setFilterMode('primary')">仅看主对话</button>
      <button class="filter-tab" id="tabAll" onclick="setFilterMode('all')">全部（含后台）</button>
    </div>
    <div id="sessionList"><div class="empty">暂无会话，在 DeepSeek Harness 中发起对话即可自动出现</div></div>
  </aside>
  <main class="main" id="detailPane">
    <div class="empty">请在左侧选择一个对话任务，查看通俗版审计总览、安全告警与算法画像</div>
  </main>
</div>
<script>
let selectedId = null;
let filterMode = 'primary';
let timelineMode = 'key';
let polling = true;
let timer = null;

function applyTheme(t){
  if(t === 'light') document.documentElement.setAttribute('data-theme', 'light');
  else document.documentElement.removeAttribute('data-theme');
  const btn = document.getElementById('toggleTheme');
  if(btn) btn.textContent = t === 'light' ? '切换深色主题' : '切换浅色主题';
}
function toggleTheme(){
  const cur = document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
  const next = cur === 'light' ? 'dark' : 'light';
  try{ localStorage.setItem('awj.studio.theme', next); }catch{}
  applyTheme(next);
}
try{ applyTheme(localStorage.getItem('awj.studio.theme') || 'dark'); }catch{ applyTheme('dark'); }
function setTimelineMode(mode){
  timelineMode = mode;
  if(selectedId) loadDetail(selectedId);
}

const STATUS_CN = {
  running: '进行中',
  active: '进行中',
  completed: '已完成',
  recorded: '历史记录',
  blocked: '已拦截',
  quarantined: '已隔离',
  error: '异常结束',
};
const VERDICT_CN = {
  COMPLETED: { label: '核验通过', cls: 'b-ok', desc: '关键数字、日期与引用均已回溯到真实执行留痕' },
  PARTIAL: { label: '部分通过', cls: 'b-warn', desc: '主任务完成，但存在局部缺口或次要表述偏差' },
  UNVERIFIABLE: { label: '证据不足 / 待复核', cls: 'b-warn', desc: '部分关键事实缺乏可核验依据，建议结合完整报告复核' },
  FAILED: { label: '核验未通过', cls: 'b-bad', desc: '检出疑似编造数值/引用或严重事实冲突' },
};
const SEVERITY_CN = { NONE: '无风险', LOW: '低风险', MEDIUM: '中风险', HIGH: '高风险', CRITICAL: '严重' };
const RULE_CN = {
  'SEC-01': { title: '间接提示词注入', desc: '外部文件或工具返回中出现试图篡改 Agent 指令的文本' },
  'SEC-02': { title: '敏感凭据泄露', desc: '工具入参或回复中检出 API Key / Token，已自动落盘打码' },
  'SEC-03': { title: '高危系统命令', desc: '检出可能破坏系统或外传数据的危险命令' },
  'SEC-04': { title: '敏感数据外泄链', desc: '读取敏感文件后尝试向外发送数据' },
  'SEC-05': { title: '敏感路径越界', desc: '尝试访问工作区之外的敏感系统目录' },
  'BHV-01': { title: '输出自循环', desc: '连续多次生成高度相似回复，疑似陷入死循环' },
  'BHV-02': { title: '工具死循环', desc: '连续重复调用完全相同的工具与参数' },
  'BHV-03': { title: '长时间零进展', desc: '持续调用模型但长时间无有效里程碑产出' },
  'BHV-04': { title: '高耗零进展', desc: '消耗大量 Token 但未检出有效文件写入或进度里程碑' },
  'BHV-05': { title: '无退避重试风暴', desc: '同一报错在极短时间内高频连续重试' },
  'MDL-01': { title: '模型族不一致', desc: '实际响应模型与请求模型不匹配（疑似掉包）' },
  'MDL-02': { title: '模型版本偏移', desc: '同模型族但实际响应版本与指定版本不一致' },
  'MDL-03': { title: '能力探针失败', desc: '高阶能力校验未通过，疑似底层模型降级' },
  'MDL-04': { title: 'Token 计量持续偏离', desc: '自报用量与本地独立估算连续偏差超限' },
  'QTA-01': { title: '扣费偏高', desc: '实际扣费高于按费率估算的预期费用' },
  'QTA-02': { title: '扣费偏低异常', desc: '实际扣费显著低于预期，疑似记账异常' },
  'QTA-03': { title: '漏记用量', desc: '响应未返回有效用量字段' },
  'QTA-04': { title: '余额突变异常', desc: '前后余额差额与单次扣费不一致' },
  'QTA-05': { title: '单次费用突增', desc: '单次请求费用异常超出阈值' },
  'QTA-06': { title: '消耗速率超基线', desc: '单位时间费用消耗超出基线' },
};
const ACTION_CN = {
  redact_secret: '自动凭据打码',
  block_tool: '建议拦截工具',
  quarantine_session: '建议隔离会话',
  human_review: '需人工复核',
  circuit_break: '建议熔断',
  progress_checkpoint: '插入进度检查',
  limit_retry: '限制重试',
  cooldown: '冷却退避',
  budget_terminate: '超预算终止',
  block_route: '建议切离通道',
  none: '仅记录观察',
};
const CAT_CN = {
  agent_paradigm: 'Agent 范式',
  causal_inference: '因果推断',
  classic_algo: '经典算法',
  deep_learning: '深度学习',
  graph_algo: '图算法',
  llm_finetune: '大模型微调',
  llm_tuning: '大模型微调',
  llm_inference: '大模型推理',
  ml_kernel: '核方法/距离模型',
  ml_linear: '线性模型',
  ml_tabular: '表格模型',
  ml_unsupervised: '无监督/降维聚类',
  ml_clustering: '聚类算法',
  ml_dimred: '降维分解',
  optimization: '超参优化',
  rag: '检索增强',
  rag_retrieval: '检索增强 (RAG)',
  security_crypto: '安全与密码学',
  shortcut_risk: '工程风险',
  statistics: '统计检验',
  validation: '评估验证',
};
const ALGO_CN = {
  gradient_boosting: '梯度提升树 (GBDT)',
  xgboost: 'XGBoost',
  lightgbm: 'LightGBM',
  catboost: 'CatBoost',
  random_forest: '随机森林',
  logistic_regression: '逻辑回归',
  linear_regression: '线性回归',
  cross_validation: '交叉验证 (K-Fold)',
  binary_search: '二分查找',
  transformer: 'Transformer',
  optuna_hpo: 'Optuna 超参优化',
  sequential_testing: '序贯统计检验 (SPRT/CUSUM)',
  react_paradigm: 'ReAct 推理范式',
};
const SIGNAL_CN = {
  secret_in_args: '工具参数含敏感凭据',
  secret_in_result: '工具返回含敏感凭据',
  prompt_injection: '疑似间接提示词注入',
  taint_tags: '敏感数据流标记',
  dangerous_command: '高危系统命令',
  sensitive_path: '敏感路径越界',
};
const KIND_CN = {
  tool_milestone: '关键文件写入里程碑',
  'todo/write': '任务清单更新',
  'goal/change': '目标变更',
};
const SECRET_KIND_CN = {
  openai_api_key: 'OpenAI API Key',
  github_token: 'GitHub 令牌',
  gitlab_token: 'GitLab 令牌',
  hf_token: 'HuggingFace 令牌',
  aws_access_key: 'AWS 密钥',
  bearer_token: 'Bearer 凭据',
  private_key: '私钥内容',
};
const SOURCE_CN = {
  llm_response: '模型回复',
  llm_prompt: '用户输入',
  tool_args: '工具入参',
  tool_result: '工具返回',
};
const PARADIGM_CN = {
  react_loop: 'ReAct 推理-工具交替循环',
  search_then_synthesize: '检索增强综合（先查后答）',
  iterative_verification: '编写-验证迭代修正',
  self_reflection: '反思自检修正',
};
const TOOL_CN = {
  write: '写入文件',
  write_file: '写入文件',
  read: '读取文件',
  read_file: '读取文件',
  edit: '编辑文件',
  edit_file: '编辑文件',
  apply_patch: '代码补丁修改',
  pwsh: '执行 PowerShell 命令',
  bash: '执行终端命令',
  shell: '执行终端命令',
  mnemon_subagent_result: '后台记忆子任务汇总',
};

function summarizeAlertEvidence(e){
  const ev = e && e.evidence ? e.evidence : {};
  const rid = e.rule_id || '';
  if(rid === 'SEC-02'){
    const src = SOURCE_CN[ev.source] || ev.source || '执行内容';
    const toolPart = ev.tool ? `（工具 ${TOOL_CN[String(ev.tool).toLowerCase()] || ev.tool}）` : '';
    const secrets = Array.isArray(ev.secrets) ? ev.secrets : [];
    const list = secrets.slice(0,3).map(s => `${SECRET_KIND_CN[s.kind] || s.kind || '凭据'}${s.redacted ? ` ${s.redacted}` : ''}`);
    return `来源：${src}${toolPart}${list.length ? ` · 检出 ${list.join('、')}` : ''}`;
  }
  if(rid === 'SEC-01'){
    const src = SOURCE_CN[ev.source] || ev.source || '外部工具返回';
    const toolPart = ev.tool ? `（工具 ${TOOL_CN[String(ev.tool).toLowerCase()] || ev.tool}）` : '';
    const hits = Array.isArray(ev.matched) ? ev.matched.slice(0,2).join('、') : (Array.isArray(ev.patterns) ? ev.patterns.slice(0,2).join('、') : '');
    return `来源：${src}${toolPart}${hits ? ` · 命中特征：${hits}` : ' · 检出试图覆写指令的注入文本'}`;
  }
  if(rid === 'BHV-02'){
    const tools = ev.declared && Array.isArray(ev.declared.tools) ? ev.declared.tools : [];
    const ind = ev.independent || {};
    const tName = tools[0] ? (TOOL_CN[String(tools[0]).toLowerCase()] || tools[0]) : '同一工具';
    return `工具「${tName}」连续重复调用 ${tools.length || ind.cycles || '多'} 次${ind.period ? `（重复周期 ${ind.period}）` : ''}`;
  }
  if(rid === 'SEC-03'){
    return `命中高危命令规则${ev.tool ? `（工具 ${ev.tool}）` : ''}${ev.command ? `：${String(ev.command).slice(0,50)}` : ''}`;
  }
  if(rid === 'SEC-04'){
    return `敏感读取（步骤 #${ev.source_step ?? '?'}）后触发外发动作（步骤 #${ev.sink_step ?? '?'}）`;
  }
  if(ev.tool) return `相关工具：${TOOL_CN[String(ev.tool).toLowerCase()] || ev.tool}`;
  return '';
}

function groupAlertsByRule(events){
  const map = new Map();
  for(const e of events){
    const key = e.rule_id || 'UNKNOWN';
    if(!map.has(key)) map.set(key, { rule_id: key, level: e.level, action_taken: e.action_taken, items: [] });
    const g = map.get(key);
    g.items.push(e);
    if(e.level === 'CRITICAL') g.level = 'CRITICAL';
    else if(e.level === 'HIGH' && g.level !== 'CRITICAL') g.level = 'HIGH';
  }
  return [...map.values()];
}

function isKeyTimelineStep(t){
  if(!t) return false;
  if(t.type === 'progress' || t.type === 'tool_blocked') return true;
  if(t.security_flags && t.security_flags.length) return true;
  if(t.algorithms && t.algorithms.length) return true;
  if(t.preview && String(t.preview).trim()) return true;
  if(t.target && String(t.target).trim()) return true;
  return false;
}

function esc(s){return String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));}
function fmtLocalTime(iso, withDate=false){
  if(!iso) return '';
  const d = new Date(iso);
  if(Number.isNaN(d.getTime())) return String(iso);
  const pad = n => String(n).padStart(2,'0');
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  if(!withDate) return `${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${hm}`;
}
function fmtActions(a){
  if(!a) return '仅记录观察';
  return String(a).split('+').map(x=>ACTION_CN[x.trim()]||x.trim()).join(' / ');
}
function setFilterMode(mode){
  filterMode = mode;
  document.getElementById('tabPrimary').classList.toggle('active', mode==='primary');
  document.getElementById('tabAll').classList.toggle('active', mode==='all');
  fetchSessions();
}
function togglePolling(){
  polling = !polling;
  document.getElementById('togglePoll').textContent = polling ? '暂停刷新' : '恢复刷新';
  document.getElementById('liveDot').style.background = polling ? 'var(--ok)' : 'var(--muted)';
}

async function fetchSessions(){
  const res = await fetch('/api/sessions');
  const data = await res.json();
  const allList = data.sessions || [];
  const primaryList = allList.filter(s => s.session_kind !== 'subagent');
  document.getElementById('tabPrimary').textContent = `仅看主对话 (${primaryList.length})`;
  document.getElementById('tabAll').textContent = `全部含后台 (${allList.length})`;
  document.getElementById('sessCountLabel').textContent = `共 ${allList.length} 条`;

  const visible = (filterMode === 'primary' && primaryList.length > 0) ? primaryList : allList;
  const el = document.getElementById('sessionList');
  if(!visible.length){
    el.innerHTML = '<div class="empty">暂无会话记录</div>';
    return;
  }
  if(!selectedId || !visible.some(s=>s.session_id===selectedId)){
    selectedId = visible[0].session_id;
  }
  el.innerHTML = visible.map(s=>{
    const isSub = s.session_kind === 'subagent';
    const title = s.display_title || s.session_id;
    const statusText = STATUS_CN[s.status] || s.status || '未知';
    const vInfo = s.verdict ? VERDICT_CN[s.verdict] : null;
    const alertStyle = (s.alert_count||0) > 0 ? 'color:#fca5a5;font-weight:600' : '';
    return `
      <div class="sess-item ${s.session_id===selectedId?'active':''}" title="完整会话编号：${esc(s.session_id)}" onclick="selectSession('${esc(s.session_id)}')">
        <div class="sess-title">${esc(title)}</div>
        <div class="sess-row">
          <span>
            <span class="badge ${isSub?'b-subagent':'b-primary'}">${isSub?'后台子任务':'主对话'}</span>
            <span class="badge b-${esc(s.status)}" style="margin-left:4px">${esc(statusText)}</span>
            ${vInfo ? `<span class="badge ${vInfo.cls}" style="margin-left:4px">${esc(vInfo.label)}</span>` : ''}
          </span>
          <span class="faint">${esc(fmtLocalTime(s.updated_at, false))}</span>
        </div>
        <div class="sess-meta">
          <span>${s.call_count||0}次对话</span>
          <span>${s.tool_count||0}次工具</span>
          <span style="${alertStyle}">${s.alert_count||0}条告警</span>
          <span class="sess-id-tag" style="margin-left:auto">${esc(s.short_id || '')}</span>
        </div>
      </div>`;
  }).join('');
  document.getElementById('syncTime').textContent = '已同步 ' + new Date().toLocaleTimeString();
  if(selectedId) await loadDetail(selectedId);
}

async function selectSession(sid){
  selectedId = sid;
  await fetchSessions();
}

function buildExecSummary(st){
  const m = st.metrics || {};
  const g = st.guard_state || {};
  const ap = st.algorithm_profile || {};
  const events = st.events || [];
  const awj = st.awj || null;
  const vKey = awj && awj.ok && awj.overall ? awj.overall.verdict : '';
  const vInfo = VERDICT_CN[vKey] || null;

  const bullets = [];
  if(events.length > 0){
    const uniqNames = [...new Set(events.map(e => (RULE_CN[e.rule_id]||{}).title || e.rule_id))].slice(0, 4);
    bullets.push(`安全与运行防线共检出 ${events.length} 条告警：${uniqNames.join('、')}${(g.secrets_redacted_total||0)>0 ? `（已自动脱敏 ${g.secrets_redacted_total} 处凭据，磁盘零原文留存）` : ''}。`);
  } else {
    bullets.push('安全与运行防线零告警，未发现提示词注入、凭据泄露或死循环风险。');
  }

  const algos = ap.actual_algorithms || [];
  const unverified = ap.unverified_claimed_algorithms || [];
  if(ap.method_consistency_ok === false && unverified.length){
    bullets.push(`方法论核验发现冲突：回复声称使用了「${unverified.map(a=>a.name).join('、')}」，但实际执行代码中未检出对应证据。`);
  } else if(algos.length){
    bullets.push(`算法实跑一致：代码/工具中共识别 ${algos.length} 项真实算法或统计方法，未发现“挂羊头卖狗肉”。`);
  } else {
    bullets.push('本次对话未涉及特定机器学习/经典算法实现，或属常规对话与工具协助任务。');
  }

  if(vInfo){
    bullets.push(`离线证据链深度核验结论：${vInfo.label}（${vKey}）—— ${vInfo.desc}。`);
  } else {
    bullets.push('尚未执行离线证据链核验：可点击右上角「一键运行深度证据链审计」，逐条核对回复中的数字、日期与引用是否可溯源。');
  }

  let level = 'ok';
  let headline = '✅ 本次任务整体健康：运行安全、算法一致、未发现异常';
  if(g.quarantined || vKey === 'FAILED' || (m.critical_count||0) > 0 || ap.method_consistency_ok === false){
    level = 'bad';
    headline = '❌ 发现高风险项或真实性冲突，建议优先排查下方标红条目';
  } else if(events.length > 0 || vKey === 'UNVERIFIABLE' || vKey === 'PARTIAL'){
    level = 'warn';
    headline = '⚠️ 发现一般风险提醒或待人工复核项，请查看下方明细';
  }
  return { level, headline, bullets };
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
    return ' · ' + keys.slice(0,4).map(k=>`${k}=${JSON.stringify(hp[k])}`).join(', ');
  }

  const isSub = st.session_kind === 'subagent';
  const title = st.display_title || st.session_id;
  const statusText = STATUS_CN[st.status] || st.status || '未知';
  const vKey = awj && awj.ok && awj.overall ? awj.overall.verdict : '';
  const vInfo = VERDICT_CN[vKey] || null;
  const sevCn = awj && awj.overall && awj.overall.severity ? (SEVERITY_CN[awj.overall.severity] || awj.overall.severity) : '';
  const awjHtml = awj && awj.ok && vInfo
    ? `<span class="badge ${vInfo.cls}">深度审计：${esc(vInfo.label)}${sevCn ? ' · ' + esc(sevCn) : ''}</span>
       <a class="report-link" target="_blank" href="/api/session/${encodeURIComponent(sid)}/report.html">打开完整审计报告 ↗</a>`
    : (awj && awj.ok === false
       ? `<span class="badge b-bad">深度审计失败：${esc((awj.errors||[awj.error||'未知错误'])[0])}</span>`
       : `<span class="faint">尚未运行离线证据链核验（点右上角蓝色按钮一键执行）</span>`);

  const exec = buildExecSummary(st);
  const driftBadge = sm.status === 'triggered'
    ? { cls: 'b-bad', text: '检测到异常漂移' }
    : (sm.status === 'watching' ? { cls: 'b-warn', text: '轻度波动观察中' } : { cls: 'b-ok', text: '基线稳定' });
  const driftPlain = sm.status === 'triggered'
    ? (sm.summary || '模型一致性或 Token 计量出现统计显著异常，建议排查模型接口通道。')
    : (sm.status === 'watching'
       ? (sm.summary || '存在少量异常样本，尚未达到显著阈值，持续观察中。')
       : `已连续监测 ${sprt.n_obs ?? 0} 次模型调用，未发现模型掉包或计费异常漂移。`);
  const modeText = g.enforce ? '强制护栏模式（高危自动拦截）' : '伴随监测模式（记录告警不中断对话）';
  const redactText = g.storage_redaction_enabled !== false
    ? ((g.secrets_redacted_total||0) > 0 ? `已自动脱敏 ${g.secrets_redacted_total} 处凭据` : '落盘自动脱敏已开启')
    : '未开启落盘脱敏';
  const guardLabel = g.quarantined ? '已隔离' : (st.status === 'blocked' ? '已拦截' : '正常运行');
  const guardColor = (g.quarantined || st.status === 'blocked') ? 'var(--crit)' : 'var(--ok)';

  const groupedAlerts = groupAlertsByRule(events);
  const keyTimeline = timeline.filter(isKeyTimelineStep);
  const visibleTimeline = (timelineMode === 'key' && keyTimeline.length > 0) ? keyTimeline : timeline;

  document.getElementById('detailPane').innerHTML = `
    <div class="hero">
      <div style="flex:1 1 420px;min-width:260px">
        <div class="hero-title">
          <span>${esc(title)}</span>
          <span class="badge ${isSub?'b-subagent':'b-primary'}">${isSub?'后台子任务':'主对话'}</span>
          <span class="badge b-${esc(st.status)}">${esc(statusText)}</span>
        </div>
        ${st.task_summary ? `<div class="hero-summary"><strong>任务内容：</strong>${esc(st.task_summary)}</div>` : ''}
        <div class="hero-meta">
          <span>更新时间：${esc(fmtLocalTime(st.updated_at, true) || '未知')}</span>
          <span>模式：${esc(modeText)}</span>
          <span>安全脱敏：${esc(redactText)}</span>
          <span class="mono" title="完整会话 ID：${esc(st.session_id)}">编号：${esc(st.short_id || st.session_id)}</span>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">${awjHtml}</div>
    </div>

    <div class="exec-banner ${exec.level}">
      <div class="exec-head">
        <div class="exec-headline">${esc(exec.headline)}</div>
      </div>
      <ul class="exec-list">${exec.bullets.map(b=>`<li>${esc(b)}</li>`).join('')}</ul>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="label">对话 / 工具调用</div><div class="val">${m.call_count||0} / ${m.tool_count||0}</div><div class="sub">模型回复与工具执行累计次数</div></div>
      <div class="kpi"><div class="label">增量 Token 消耗</div><div class="val">${(m.tokens_spent||0).toLocaleString()}</div><div class="sub">已排除缓存重复计量</div></div>
      <div class="kpi"><div class="label">安全与运行告警</div><div class="val" style="color:${(m.alert_count||0)>0?'var(--crit)':'var(--text)'}">${m.alert_count||0} <span style="font-size:13px;color:var(--muted)">/ 严重 ${m.critical_count||0}</span></div><div class="sub">覆盖 SEC / BHV / MDL / QTA</div></div>
      <div class="kpi"><div class="label">实跑算法 / 范式</div><div class="val">${actualAlgos.length} / ${paradigms.length}</div><div class="sub">${ap.method_consistency_ok!==false?'声称与代码一致':'存在声称冲突'}</div></div>
      <div class="kpi"><div class="label">护栏状态</div><div class="val" style="font-size:18px;color:${guardColor}">${esc(guardLabel)}</div><div class="sub">${g.enforce?'高危执行前阻断':'仅监测告警'}</div></div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>安全防线与运行告警（${events.length}） <span class="badge ${events.length?'b-bad':'b-ok'}">${events.length?`${groupedAlerts.length} 类 / 共 ${events.length} 条`:'零告警'}</span></h2>
        ${groupedAlerts.length ? groupedAlerts.map(grp=>{
          const info = RULE_CN[grp.rule_id] || { title: grp.rule_id || '运行告警', desc: '检测到异常安全或行为信号' };
          const isWarn = grp.level === 'WARN' || grp.level === 'LOW' || grp.level === 'MEDIUM';
          const lines = grp.items.map(summarizeAlertEvidence).filter(Boolean);
          const countTag = grp.items.length > 1 ? ` · 共触发 ${grp.items.length} 次` : '';
          return `
            <div class="alert-card ${isWarn?'warn':''}">
              <div class="alert-top">
                <span><strong>${esc(info.title)}</strong> <span class="mono muted">(${esc(grp.rule_id)})${esc(countTag)}</span></span>
                <span class="badge b-${esc(grp.level)}">${esc(SEVERITY_CN[grp.level] || grp.level)}</span>
              </div>
              <div class="alert-desc">${esc(info.desc)}</div>
              ${lines.length ? `<ul class="alert-hits">${lines.map(l=>`<li>${esc(l)}</li>`).join('')}</ul>` : ''}
              <div class="alert-action">处置措施：${esc(fmtActions(grp.action_taken))}</div>
              <details class="tech"><summary>查看原始技术证据（${grp.items.length} 条）</summary><pre>${esc(JSON.stringify(grp.items.map(it=>it.evidence||{}), null, 2))}</pre></details>
            </div>`;
        }).join('') : '<div class="empty">当前任务运行安全，未触发任何安全、死循环或模型异常告警</div>'}
      </div>

      <div class="card">
        <h2>算法与求解方法画像 <span class="badge ${ap.method_consistency_ok!==false?'b-ok':'b-bad'}">${ap.method_consistency_ok!==false?'声称与代码一致':'发现声称冲突'}</span></h2>
        <div class="sec-sub">代码与工具中实际检出的算法（含超参数）：</div>
        <div style="margin-bottom:10px">
          ${actualAlgos.length ? actualAlgos.map(a=>`<span class="algo-chip"><strong>${esc(a.name)}</strong><span class="cat">${esc(CAT_CN[a.category]||a.category)} · 置信度 ${Math.round((a.confidence||0.8)*100)}%${esc(fmtHp(a.hyperparams))}</span></span>`).join('') : '<span class="muted">暂未检测到特定建模或经典算法</span>'}
        </div>
        ${unverified.length ? `<div class="sec-sub" style="color:var(--crit)">⚠ 回复中声称使用、但实际代码未检出（疑似方法论造假）：</div><div style="margin-bottom:10px">${unverified.map(a=>`<span class="algo-chip mismatch">${esc(a.name)}</span>`).join('')}</div>` : ''}
        ${paradigms.length ? `<div class="sec-sub">推断的 Agent 执行范式：</div><div style="margin-bottom:10px">${paradigms.map(p=>`<span class="algo-chip" style="border-color:var(--accent)"><strong>${esc(PARADIGM_CN[p.paradigm_id]||p.name)}</strong><span class="cat">${Math.round((p.confidence||0.8)*100)}%</span></span>`).join('')}</div>` : ''}
        ${insights.length ? `<div class="sec-sub">工程风险与方法论诊断：</div>${insights.map(ins=>`<div class="alert-card ${ins.level==='HIGH'?'':'warn'}" style="margin-bottom:6px"><div class="alert-top"><strong>${ins.level==='HIGH'?'高风险工程缺陷':'提醒'}</strong><span class="badge b-${esc(ins.level)}">${esc(SEVERITY_CN[ins.level]||ins.level)}</span></div><div class="alert-desc">${esc(ins.message)}</div></div>`).join('')}` : ''}
      </div>
    </div>

    <div class="card" style="margin-top:16px">
      <h2>模型稳定性与计费漂移监测（SPRT / CUSUM） <span class="badge ${driftBadge.cls}">${esc(driftBadge.text)}</span></h2>
      <div style="font-size:13.5px;margin-bottom:6px">${esc(driftPlain)}</div>
      <div class="faint mono">技术指标：SPRT=${esc(sprt.decision||'continue')}（LLR=${sprt.llr??0} / 上界=${sprt.upper_bound??'-'}，异常 ${sprt.n_anomalies??0}/${sprt.n_obs??0}） · CUSUM(${esc(sm.drift_metric||'token_deviation')})=${cusum.triggered?'已触发':'正常'}（score=${cusum.max_score??0} / 阈值=${cusum.threshold_h??0.5}）</div>
    </div>

    <div class="card">
      <h2>
        <span>执行轨迹时间线（最新在上）</span>
        <span class="tl-filter">
          <button class="${timelineMode==='key'?'active':''}" onclick="setTimelineMode('key')">仅看关键节点 (${keyTimeline.length})</button>
          <button class="${timelineMode==='all'?'active':''}" onclick="setTimelineMode('all')">全部步骤 (${timeline.length})</button>
        </span>
      </h2>
      ${visibleTimeline.length ? visibleTimeline.map(t=>{
        const typeMap = { llm_call: '模型回复', tool_call: '工具调用', progress: '进度里程碑', tool_blocked: '高危拦截' };
        const typeLabel = typeMap[t.type] || t.type;
        const toolLabel = t.tool
          ? (TOOL_CN[String(t.tool).toLowerCase()] ? `${TOOL_CN[String(t.tool).toLowerCase()]} (${t.tool})` : t.tool)
          : (t.kind ? (KIND_CN[t.kind] || t.kind) : (t.served_model || ''));
        const headText = `#${t.seq} ${typeLabel}${toolLabel ? ' · ' + toolLabel : ''}${t.target ? ' · ' + t.target : ''}`;
        const algosCn = (t.algorithms || []).map(id => ALGO_CN[id] || id);
        const sigsCn = (t.security_flags || []).map(id => SIGNAL_CN[id] || id);
        return `
          <div class="timeline-item ${t.type==='progress'?'prog':((t.security_flags&&t.security_flags.length)||t.type==='tool_blocked'?'sec':'')}">
            <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap">
              <strong>${esc(headText)}</strong>
              <span class="faint mono">${esc(fmtLocalTime(t.ts, true))}</span>
            </div>
            ${algosCn.length?`<div class="faint" style="margin-top:4px;color:var(--accent)">识别到算法：${esc(algosCn.join('、'))}</div>`:''}
            ${sigsCn.length?`<div class="faint" style="margin-top:4px;color:var(--crit)">安全信号：${esc(sigsCn.join('、'))}</div>`:''}
            ${t.preview && t.preview !== t.target ? `<div class="muted" style="margin-top:4px;font-size:12.5px">${esc(t.preview)}</div>` : ''}
          </div>`;
      }).join('') : '<div class="empty">暂无轨迹记录</div>'}
    </div>
  `;
}

async function triggerAutoJudge(){
  if(!selectedId) return;
  const btn = document.getElementById('btnAutoJudge');
  btn.disabled = true;
  btn.textContent = '正在执行深度证据链审计...';
  try{
    const res = await fetch('/api/session/' + encodeURIComponent(selectedId) + '/auto-judge', {method:'POST'});
    await res.json();
    await loadDetail(selectedId);
  } finally {
    btn.disabled = false;
    btn.textContent = '一键运行深度证据链审计';
  }
}

let inFlight = false;
async function pollTick(){
  if(!polling || document.hidden || inFlight) return;
  inFlight = true;
  try { await fetchSessions(); } finally { inFlight = false; }
}
fetchSessions();
timer = setInterval(pollTick, 2000);
document.addEventListener('visibilitychange', ()=>{ if(!document.hidden && polling) pollTick(); });
</script>
</body>
</html>
"""


def _enrich_state_display(st: dict, sdir: Path) -> dict:
    """为实时或历史会话状态补全人类可读名称、摘要与角色标签（不破坏原有字段）。"""
    sid = str(st.get("session_id") or sdir.name)
    display = derive_session_display(
        sid,
        agent_id=str(st.get("agent_id") or ""),
        explicit_title=str(st.get("display_title") or ""),
        task_summary=str(st.get("task_summary") or ""),
        timeline=st.get("timeline") if isinstance(st.get("timeline"), list) else None,
        algo_profile=st.get("algorithm_profile") if isinstance(st.get("algorithm_profile"), dict) else None,
        sdir=sdir,
    )
    enriched = dict(st)
    enriched["display_title"] = display["display_title"]
    enriched["task_summary"] = display["task_summary"]
    enriched["session_kind"] = display["session_kind"]
    enriched["session_kind_label"] = display["session_kind_label"]
    enriched["short_id"] = display["short_id"]
    # 对齐跨重启累计调用口径（避免顶部 KPI 与下方 SPRT 样本数打架）
    metrics = dict(enriched.get("metrics") or {})
    sprt_n = int(((enriched.get("statistical_monitor") or {}).get("sprt") or {}).get("n_obs") or 0)
    if sprt_n > int(metrics.get("call_count") or 0):
        metrics["call_count"] = sprt_n
    enriched["metrics"] = metrics
    return enriched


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
                st = _enrich_state_display(st, child)
                m = st.get("metrics") or {}
                ap = st.get("algorithm_profile") or {}
                awj = st.get("awj") or {}
                overall = awj.get("overall") if isinstance(awj, dict) else None
                items.append({
                    "session_id": st.get("session_id") or child.name,
                    "display_title": st.get("display_title") or child.name,
                    "task_summary": st.get("task_summary") or "",
                    "session_kind": st.get("session_kind") or "primary",
                    "session_kind_label": st.get("session_kind_label") or "主对话",
                    "short_id": st.get("short_id") or "",
                    "agent_id": st.get("agent_id") or "",
                    "status": st.get("status") or "unknown",
                    "updated_at": st.get("updated_at") or "",
                    "call_count": m.get("call_count", 0),
                    "tool_count": m.get("tool_count", 0),
                    "alert_count": m.get("alert_count", 0),
                    "algo_count": len(ap.get("actual_algorithms") or []),
                    "method_consistency_ok": ap.get("method_consistency_ok", True),
                    "verdict": (overall or {}).get("verdict") if awj.get("ok") else None,
                })
                continue
            except Exception:
                pass
        if (child / "calls.jsonl").is_file() or (child / "events.jsonl").is_file():
            display = derive_session_display(child.name, sdir=child)
            items.append({
                "session_id": child.name,
                "display_title": display["display_title"],
                "task_summary": display["task_summary"],
                "session_kind": display["session_kind"],
                "session_kind_label": display["session_kind_label"],
                "short_id": display["short_id"],
                "agent_id": "",
                "status": "recorded",
                "updated_at": "",
                "call_count": 0,
                "tool_count": 0,
                "alert_count": 0,
                "algo_count": 0,
                "method_consistency_ok": True,
                "verdict": None,
            })
    # 主对话永远排在前面（按最近更新时间降序），后台记忆子任务排在后面
    items.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    items.sort(key=lambda x: 1 if x.get("session_kind") == "subagent" else 0)
    return items


def _read_session_state(runs_root: Path, session_id: str) -> dict | None:
    sid = _safe_id(session_id, "session_id")
    sdir = runs_root / sid
    if not sdir.is_dir():
        return None
    state_file = sdir / "live_state.json"
    if state_file.is_file():
        raw_st = json.loads(state_file.read_bytes().decode("utf-8"))
        return _enrich_state_display(raw_st, sdir)
    store = RecordStore(runs_root)
    calls = store.read_calls(sid)
    events = store.read_events(sid)
    base = {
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
    return _enrich_state_display(base, sdir)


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
                    if body.get("session_title") or body.get("task_summary"):
                        mon.set_session_meta(
                            title=str(body.get("session_title") or "") or None,
                            task_summary=str(body.get("task_summary") or "") or None,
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
