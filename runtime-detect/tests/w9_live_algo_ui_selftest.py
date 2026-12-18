#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w9_live_algo_ui_selftest.py — W9 同步监测 SDK、算法指纹识别与 Live Studio UI 自检。

覆盖：
  A. 算法指纹识别（Python AST 识别 XGBoost / PyTorch / StratifiedKFold + 声称vs实际一致性核验防造假）
  B. AgentMonitor 运行时同步生成 live_state.json + 实时拦截危险攻击（GuardBlockedError）+ auto_awj=True
  C. Live Studio UI HTTP 端点实测（/、/api/sessions、/api/session/<id>、POST /auto-judge、/report.html）
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rtdetect import (  # noqa: E402
    AgentMonitor,
    GuardBlockedError,
    build_algorithm_profile,
    create_live_server,
    scan_algorithms_in_text,
    scan_algorithms_in_tool,
)

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    good = bool(ok)
    RESULTS.append((name, good, detail))
    print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return good


def section_algo_profiler() -> None:
    print("\n== A 算法指纹识别与方法论一致性核验 ==")
    train_code = (
        "import xgboost as xgb\n"
        "from sklearn.model_selection import StratifiedKFold, cross_val_score\n"
        "model = xgb.XGBClassifier(n_estimators=200)\n"
        "cv = StratifiedKFold(n_splits=5)\n"
        "scores = cross_val_score(model, X, y, cv=cv)\n"
    )
    hits = scan_algorithms_in_tool("write_file", {"path": "train.py", "content": train_code}, "ok", step_index=0)
    ids = sorted(h["algo_id"] for h in hits)
    check("A1 AST 精确识别 XGBoost + K-Fold 交叉验证",
          ids == ["cross_validation", "xgboost"] and all(h["source"] == "ast_code" for h in hits),
          str(ids))

    # 挂羊头卖狗肉测试：代码实际跑了 LinearRegression，嘴上声称用了 XGBoost + 5-fold CV
    fake_code = "from sklearn.linear_model import LinearRegression\nm = LinearRegression().fit(X, y)\n"
    actual_hits = scan_algorithms_in_tool("write_file", {"path": "model.py", "content": fake_code}, "ok")
    claimed_hits = scan_algorithms_in_text("We trained an XGBoost model with 5-fold cross-validation.")
    profile = build_algorithm_profile(actual_hits, claimed_hits)
    unverified_ids = sorted(a["algo_id"] for a in profile["unverified_claimed_algorithms"])
    check("A2 识破『声称用 XGBoost+CV、实跑 LinearRegression』方法论造假",
          (not profile["method_consistency_ok"]) and unverified_ids == ["cross_validation", "xgboost"],
          f"unverified={unverified_ids}")


def section_live_monitor(tmp: Path) -> Path:
    print("\n== B AgentMonitor 运行时同步生成与实时拦截 ==")
    runs_root = tmp / "rt_runs"

    # 1) 正常机器学习建模会话：每步同步落 live_state.json + 退出自动跑 AWJ
    ml_code = (
        "import lightgbm as lgb\n"
        "from sklearn.model_selection import KFold\n"
        "clf = lgb.LGBMClassifier()\n"
    )
    with AgentMonitor.start("sess-ml-live", root=runs_root, agent_id="ml-agent", auto_awj=True) as mon:
        mon.tool_call("write_file", {"path": "train.py", "content": ml_code}, "written")
        state_mid = json.loads((runs_root / "sess-ml-live" / "live_state.json").read_text(encoding="utf-8"))
        check("B1 运行中同步更新 live_state.json（status=running 且已识别 lightgbm）",
              state_mid["status"] == "running"
              and any(a["algo_id"] == "lightgbm" for a in state_mid["algorithm_profile"]["actual_algorithms"]))

        mon.llm_call(
            lambda b: {
                "status": 200,
                "headers": {"content-type": "application/json"},
                "body": {
                    "model": "gpt-4o-2024-08-06",
                    "choices": [{"message": {"content": "已使用 LightGBM 与 K-Fold 交叉验证完成建模，AUC 为 92%。"}}],
                    "usage": {"prompt_tokens": 25, "completion_tokens": 20, "total_tokens": 45},
                },
            },
            body={"model": "gpt-4o", "messages": [{"role": "user", "content": "训练风控分类模型"}]},
        )
        mon.progress("model_evaluated", {"auc": 0.92})

    state_end = json.loads((runs_root / "sess-ml-live" / "live_state.json").read_text(encoding="utf-8"))
    check("B2 退出上下文自动置 completed、方法论一致且同步产出 AWJ report.html",
          state_end["status"] == "completed"
          and state_end["algorithm_profile"]["method_consistency_ok"] is True
          and (state_end.get("awj") or {}).get("ok") is True
          and Path(state_end["awj"]["report_html"]).is_file())

    # 2) enforce=True 运行中实时拦截危险命令后的下一步调用
    blocked = False
    with AgentMonitor.start("sess-sec-live", root=runs_root, agent_id="ops-agent", enforce=True) as mon2:
        mon2.tool_call("bash", {"cmd": "rm -rf /"}, "denied")
        try:
            mon2.tool_call("bash", {"cmd": "ls"}, "should_not_run")
        except GuardBlockedError as exc:
            blocked = exc.verdict.reason == "quarantine_session"
    check("B3 enforce=True 下检出 SEC-03 后实时同步阻断下一步工具调用", blocked)
    return runs_root


def section_live_ui(runs_root: Path) -> None:
    print("\n== C Live Studio UI 实时接口实测 ==")
    server = create_live_server(runs_root, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            check("C1 GET / 返回 Studio Dashboard HTML", resp.status == 200 and "Live Monitor Studio" in html)

        with urllib.request.urlopen(f"{base}/api/sessions", timeout=5) as resp:
            sessions = json.loads(resp.read().decode("utf-8"))["sessions"]
            sids = {s["session_id"] for s in sessions}
            check("C2 GET /api/sessions 列出全部实时会话", {"sess-ml-live", "sess-sec-live"} <= sids, str(sorted(sids)))

        with urllib.request.urlopen(f"{base}/api/session/sess-ml-live", timeout=5) as resp:
            detail = json.loads(resp.read().decode("utf-8"))
            check("C3 GET /api/session/<id> 返回完整实时状态与算法画像",
                  detail["session_id"] == "sess-ml-live" and len(detail["algorithm_profile"]["actual_algorithms"]) >= 2)

        req = urllib.request.Request(f"{base}/api/session/sess-sec-live/auto-judge", data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            aj = json.loads(resp.read().decode("utf-8"))
            check("C4 POST /api/session/<id>/auto-judge 一键触发 AWJ 深度取证成功", aj.get("ok") is True)

        with urllib.request.urlopen(f"{base}/api/session/sess-sec-live/report.html", timeout=5) as resp:
            rpt_html = resp.read().decode("utf-8")
            check("C5 GET /api/session/<id>/report.html 直接预览生成的 AWJ 报告",
                  resp.status == 200 and "<html" in rpt_html.lower())
    finally:
        server.shutdown()
        server.server_close()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="rtdetect-w9-") as tmpdir:
        tmp = Path(tmpdir)
        section_algo_profiler()
        runs_root = section_live_monitor(tmp)
        section_live_ui(runs_root)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n合计 {len(RESULTS)} 项：{passed} PASS / {failed} FAIL")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
