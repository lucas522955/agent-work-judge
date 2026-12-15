#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ui.py — 本机查看器（W4 形态②）

只监听本机、只用标准库 http.server，不起任何外部请求、不引第三方库。

端点：
  GET /                         仪表盘 HTML（服务端渲染，内联 CSS/JS）
  GET /case/<case_id>           详情页 HTML（EVIDENCE = null、LIVE = true）
  GET /api/cases                仪表盘数据
  GET /api/case/<case_id>       该 case 的 judgement.json 原样
  GET /api/entry?case=&id=      实时读 case 文件，返回与 EVIDENCE 同结构

扫描：--runs 可给多个根目录，每个根目录递归深度 ≤ 3，按 case_id 去重，
重复时保留 generated_at 最新者并在行内提示。
"""

from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import evidence as evidence_mod
import render as render_mod
import rules as rules_mod
import schema_check
import ui_template

ROOT = Path(__file__).resolve().parent.parent
RULES_PATH = ROOT / "scripts" / "rules.yaml"
JUDGEMENT_SCHEMA = ROOT / "design" / "schema" / "judgement.schema.json"

CASE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
EVIDENCE_ID_RE = re.compile(r"^(req|tr|tc|df|art)-\d{3,}$")
SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "NONE": 4}
MAX_DEPTH = 3
DASH_HEADERS = [
    "case", "总体结论", "severity", "人工复核", "findings",
    "疑似编造", "无法判断", "改进建议", "规则表 / judge", "生成时间",
]


def _esc(value) -> str:
    from html import escape

    return escape("" if value is None else str(value), quote=True)


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def scan_runs(roots: list[Path], rules: dict) -> list[dict]:
    """扫描 runs 根目录，返回按 severity / generated_at 排好的行。"""
    rules_by_id = rules_mod.index_rules(rules)
    schema = schema_check.load_json(JUDGEMENT_SCHEMA)
    by_case: dict[str, dict] = {}

    for root in roots:
        for path in sorted(root.rglob("judgement.json")):
            rel_parts = path.relative_to(root).parts
            if len(rel_parts) > MAX_DEPTH:
                continue
            row = _build_row(path, rules_by_id, schema)
            if row is None:
                continue
            case_id = row["case_id"]
            previous = by_case.get(case_id)
            if previous is None:
                by_case[case_id] = row
                continue
            keep_new = (
                previous["available"] is False and row["available"]
            ) or (
                row["available"] and previous["available"]
                and row["generated_at"] > previous["generated_at"]
            )
            if keep_new:
                row["duplicates"] = previous["duplicates"] + 1
                row["other_paths"] = previous["other_paths"] + [previous["path"]]
                by_case[case_id] = row
            else:
                previous["duplicates"] += 1
                previous["other_paths"].append(row["path"])

    rows = list(by_case.values())
    rows.sort(
        key=lambda r: (
            not r["available"],
            SEVERITY_ORDER.get(r["severity"], 9),
            _neg_key(r["generated_at"]),
        )
    )
    return rows


def _neg_key(value: str) -> str:
    """生成时间的降序键：把可排序字符映射为倒序，避免引入 datetime 解析分支。"""
    return "".join(chr(255 - ord(ch)) if ord(ch) < 255 else ch for ch in value or "")


def _build_row(path: Path, rules_by_id: dict, schema: dict) -> dict | None:
    try:
        judgement = schema_check.load_json(path)
    except Exception as exc:  # 文件损坏也算一行，标不可用
        return {
            "case_id": path.parent.name,
            "path": _rel(path),
            "available": False,
            "error": f"读取失败：{exc}",
            "verdict": None, "severity": None, "human_review_required": False,
            "findings": 0, "fabrication": 0, "unverified": 0, "improvements": 0,
            "rule_table_version": None, "judge_version": None, "generated_at": "",
            "duplicates": 0, "other_paths": [],
        }
    errors = schema_check.validate(judgement, schema)
    row = {
        "case_id": judgement.get("case_id") or path.parent.name,
        "path": _rel(path),
        "available": not errors,
        "error": errors[0] if errors else None,
        "verdict": (judgement.get("overall") or {}).get("verdict"),
        "severity": (judgement.get("overall") or {}).get("severity"),
        "human_review_required": bool(judgement.get("human_review_required")),
        "findings": len(judgement.get("findings") or []),
        "fabrication": sum(
            1 for f in judgement.get("findings") or []
            if (rules_by_id.get(f["rule_id"]) or {}).get("fabrication")
        ),
        "unverified": len(judgement.get("unverified") or []),
        "improvements": len(judgement.get("improvements") or []),
        "rule_table_version": judgement.get("rule_table_version"),
        "judge_version": judgement.get("judge_version"),
        "generated_at": judgement.get("generated_at") or "",
        "duplicates": 0,
        "other_paths": [],
    }
    return row


def render_dashboard(rows: list[dict], roots: list[str]) -> str:
    if rows:
        body_rows = []
        for row in rows:
            if row["available"]:
                link = (
                    f'<a data-case-link href="/case/{_esc(row["case_id"])}">'
                    f'<span class="mono nowrap">{_esc(row["case_id"])}</span></a>'
                )
            else:
                link = (
                    f'<span class="mono nowrap">{_esc(row["case_id"])}</span>'
                    '<div class="sub"><span>不可用：' + _esc(row["error"]) + "</span></div>"
                )
            dup = ""
            if row["duplicates"]:
                dup = (
                    f'<div class="sub"><span>另有 {row["duplicates"]} 份同名 case，'
                    "已保留生成时间最新者</span></div>"
                )
            review = (
                '<span class="badge review"><span>需人工复核</span></span>'
                if row["human_review_required"]
                else '<span class="badge s-NONE"><span>否</span></span>'
            )
            cells = [
                link + dup,
                render_mod._badge_verdict(row["verdict"]),
                render_mod._badge_severity(row["severity"]),
                review,
                str(row["findings"]),
                str(row["fabrication"]),
                str(row["unverified"]),
                str(row["improvements"]),
                f'{_esc(row["rule_table_version"])} / {_esc(row["judge_version"])}',
                _esc(row["generated_at"]),
            ]
            cls = ' class="row-bad"' if not row["available"] else ""
            body_rows.append(
                f'<tr{cls} data-review="{str(row["human_review_required"]).lower()}"'
                f' data-fab="{row["fabrication"]}" data-unv="{row["unverified"]}">'
                + "".join(f"<td><span>{c}</span></td>" for c in cells)
                + "</tr>"
            )
        head = "".join(f"<th><span>{_esc(h)}</span></th>" for h in DASH_HEADERS)
        table = (
            '<div class="table-wrap"><table id="dash-table" class="dash-table">'
            f"<thead><tr>{head}</tr></thead><tbody>{''.join(body_rows)}</tbody></table></div>"
        )
        filter_bar = (
            '<div class="filter" data-dash-filter>'
            '<button type="button" class="filter-btn active" data-filter="all"><span>全部</span></button>'
            '<button type="button" class="filter-btn" data-filter="review"><span>需人工复核</span></button>'
            '<button type="button" class="filter-btn" data-filter="fabrication"><span>有疑似编造</span></button>'
            '<button type="button" class="filter-btn" data-filter="unverified"><span>有无法判断</span></button>'
            f'<span class="filter-note" id="dash-note"><span>显示 {len(rows)} / {len(rows)} 个 case</span></span>'
            "</div>"
        )
        content = filter_bar + table
    else:
        content = '<p class="empty"><span>未找到 judgement.json：确认 --runs 指向归档根目录</span></p>'

    meta_chips = (
        f'<span class="chip-meta"><span>runs</span><b>{_esc(", ".join(roots))}</b></span>'
        f'<span class="chip-meta"><span>case</span><b>{len(rows)}</b></span>'
    )
    body = f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="brand"><span class="brand-mark"><span>AWJ</span></span><span class="brand-name"><span>agent-work-judge 归档巡检</span></span></div>
    <div class="meta">{meta_chips}</div>
  </div>
</header>
<main class="layout layout-single">
  <section id="dashboard" class="card">
    <h2><span>评估归档</span></h2>
    <p class="muted"><span>按 severity 降序、同级按生成时间降序；点击行进入详情页，详情页可点证据 chip 实时看原文。</span></p>
    {content}
  </section>
</main>"""
    data = "const META = " + json.dumps({"roots": roots, "count": len(rows)}, ensure_ascii=False) + ";"
    return ui_template.document(
        "归档巡检 · agent-work-judge", body, data, ui_template.DASHBOARD_JS
    )


def make_handler(rows: list[dict], rules: dict, case_root: Path, roots: list[str]):
    """按当前归档生成请求处理器。"""
    by_case = {row["case_id"]: row for row in rows}
    judgement_cache: dict[str, dict] = {}

    class Handler(BaseHTTPRequestHandler):
        server_version = "agent-work-judge-ui"

        def log_message(self, fmt, *args):  # 静默访问日志，避免刷屏
            pass

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, code: int, payload) -> None:
            data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            self._send(code, data, "application/json; charset=utf-8")

        def _send_html(self, code: int, html: str) -> None:
            self._send(code, html.encode("utf-8"), "text/html; charset=utf-8")

        def _error_page(self, code: int, reason: str) -> None:
            body = (
                '<main class="layout layout-single"><section class="card">'
                f'<h2><span>无法打开（{code}）</span></h2>'
                f'<p class="error"><span>{_esc(reason)}</span></p>'
                '<p><a href="/"><span>← 返回列表</span></a></p>'
                "</section></main>"
            )
            self._send_html(code, ui_template.document("无法打开", body, "", ""))

        def _load_judgement(self, case_id: str):
            row = by_case.get(case_id)
            if row is None:
                return None, "未收录该 case_id"
            if not row["available"]:
                return None, f"该 case 的 judgement 不可用：{row['error']}"
            if case_id not in judgement_cache:
                judgement_cache[case_id] = schema_check.load_json(Path(row["path"]))
            return judgement_cache[case_id], None

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/":
                return self._send_html(200, render_dashboard(rows, roots))
            if path == "/api/cases":
                return self._send_json(200, rows)
            if path.startswith("/case/"):
                return self._case_page(path[len("/case/"):])
            if path.startswith("/api/case/"):
                return self._case_api(path[len("/api/case/"):])
            if path == "/api/entry":
                return self._entry_api(parse_qs(parsed.query))
            return self._error_page(404, f"未知路径：{path}")

        def _case_page(self, case_id: str):
            if not CASE_ID_RE.match(case_id):
                return self._error_page(400, "case_id 不符合白名单")
            judgement, error = self._load_judgement(case_id)
            if error:
                return self._error_page(404, error)
            row = by_case[case_id]
            html = render_mod.render_html(
                judgement,
                rules,
                None,
                live=True,
                judgement_path=row["path"],
                case_dir=(case_root / case_id).as_posix(),
                back_link="/",
            )
            return self._send_html(200, html)

        def _case_api(self, case_id: str):
            if not CASE_ID_RE.match(case_id):
                return self._send_json(400, {"error": "case_id 不符合白名单"})
            judgement, error = self._load_judgement(case_id)
            if error:
                return self._send_json(404, {"error": error})
            return self._send_json(200, judgement)

        def _entry_api(self, query: dict):
            case_id = (query.get("case") or [""])[0]
            evidence_id = (query.get("id") or [""])[0]
            if not CASE_ID_RE.match(case_id):
                return self._send_json(400, {"error": "case_id 不符合白名单"})
            if not EVIDENCE_ID_RE.match(evidence_id):
                return self._send_json(400, {"error": "evidence_id 不符合白名单"})
            root = case_root.resolve()
            case_dir = (root / case_id).resolve()
            if root != case_dir and root not in case_dir.parents:
                return self._send_json(400, {"error": "路径越界"})
            if not case_dir.is_dir():
                return self._send_json(404, {"error": f"case 目录不存在：{case_dir.as_posix()}"})
            index = evidence_mod.build_evidence_index(case_dir, [evidence_id])
            if evidence_id not in index:
                return self._send_json(
                    404,
                    {"error": f"条目不存在：{case_dir.as_posix()}/{evidence_mod.FILE_BY_PREFIX.get(evidence_id.split('-', 1)[0], '?')}"},
                )
            return self._send_json(200, index[evidence_id])

    return Handler


def cmd_ui(args) -> int:
    roots = [Path(p) for p in args.runs]
    for root in roots:
        if not root.is_dir():
            sys.stderr.write(f"环境错误：runs 目录不存在 {root}\n")
            return 2
    case_root = Path(args.case_root)
    if not case_root.is_dir():
        sys.stderr.write(f"环境错误：case 根目录不存在 {case_root}\n")
        return 2

    rules = rules_mod.load_rules(RULES_PATH)
    rows = scan_runs(roots, rules)
    root_labels = [_rel(root) for root in roots]
    handler = make_handler(rows, rules, case_root, root_labels)
    try:
        server = ThreadingHTTPServer((args.host, args.port), handler)
    except OSError as exc:
        sys.stderr.write(f"环境错误：无法监听 {args.host}:{args.port}（{exc}）\n")
        return 2

    print(f"归档 {len(rows)} 个 case，runs = {', '.join(root_labels)}")
    print(f"case 根目录 = {_rel(case_root)}")
    print(f"已启动 http://{args.host}:{args.port}/  （Ctrl+C 停止）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
    return 0
