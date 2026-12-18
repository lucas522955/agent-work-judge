#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""w10_algo_intelligence_selftest.py — W10 算法知识库扩展与智能识别引擎自检。

覆盖：
  A. 外置 YAML 知识库（algo_kb.yaml）：60+ 算法、12 大领域、无重复 ID
  B. 深度 AST 超参数提取（XGBoost / LoRA / StratifiedKFold）与置信度区分
  C. 无第三方库纯手写算法结构识别（BFS / Dijkstra / 二分查找 / DP）
  D. ML 工程缺陷与作弊风险识别（数据泄露 fit_transform 先于 split、缺验证集、Dummy 捷径造假）
  E. 层级一致性核验（实跑子类 xgboost 兼容声称父类 gradient_boosting，零误报）
  F. 无代码轨迹行为范式推断（ReAct / RAG 检索综合 / 测试驱动迭代 / 反思自修正）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rtdetect import (  # noqa: E402
    build_algorithm_profile,
    infer_agent_paradigms,
    load_algo_kb,
    scan_algorithms_in_text,
    scan_algorithms_in_tool,
)

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok, detail: str = "") -> bool:
    good = bool(ok)
    RESULTS.append((name, good, detail))
    print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    return good


def main() -> int:
    print("\n== A 知识库规模与完整性 ==")
    kb = load_algo_kb()
    cats = {a["category"] for a in kb["algorithms"]}
    check("A1 algo_kb.yaml 覆盖 >=60 种算法与 >=12 个领域",
          len(kb["algorithms"]) >= 60 and len(cats) >= 12,
          f"{len(kb['algorithms'])} 算法 / {len(cats)} 领域")

    print("\n== B 深度 AST 超参数提取与置信度 ==")
    lora_and_xgb = (
        "import xgboost as xgb\n"
        "from peft import LoraConfig\n"
        "from sklearn.model_selection import StratifiedKFold\n"
        "m = xgb.XGBClassifier(n_estimators=250, max_depth=6, learning_rate=0.05)\n"
        "cfg = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.1)\n"
        "cv = StratifiedKFold(n_splits=5)\n"
    )
    hits = scan_algorithms_in_tool("write_file", {"content": lora_and_xgb}, "ok")
    by_id = {h["algo_id"]: h for h in hits}
    check("B1 提取 XGBoost 超参数（n_estimators=250, max_depth=6, learning_rate=0.05）",
          by_id["xgboost"]["hyperparams"] == {"n_estimators": 250, "max_depth": 6, "learning_rate": 0.05}
          and by_id["xgboost"]["confidence"] == 0.95,
          str(by_id["xgboost"]["hyperparams"]))
    check("B2 提取 LoRA 超参数（r=16, lora_alpha=32）与 KFold n_splits=5",
          by_id["lora_peft"]["hyperparams"].get("r") == 16
          and by_id["lora_peft"]["hyperparams"].get("lora_alpha") == 32
          and by_id["cross_validation"]["hyperparams"].get("n_splits") == 5)

    print("\n== C 纯手写无库经典算法结构识别 ==")
    handwritten = (
        "from collections import deque\n"
        "import heapq\n"
        "def solve(graph, arr, target):\n"
        "    q = deque([0])\n"
        "    x = q.popleft()\n"
        "    pq = []\n"
        "    heapq.heappush(pq, (0, 0))\n"
        "    heapq.heappop(pq)\n"
        "    lo, hi = 0, len(arr) - 1\n"
        "    while lo <= hi:\n"
        "        mid = (lo + hi) // 2\n"
        "        lo = mid + 1\n"
        "    dp = [[0]*5 for _ in range(5)]\n"
        "    for i in range(5):\n"
        "        for j in range(5):\n"
        "            dp[i][j] = i + j\n"
    )
    hw_hits = scan_algorithms_in_tool("write_file", {"content": handwritten}, "ok")
    hw_ids = {h["algo_id"] for h in hw_hits}
    check("C1 识别无库手写 BFS / Dijkstra / 二分查找 / DP",
          {"graph_traversal", "shortest_path", "binary_search", "dynamic_programming"} <= hw_ids,
          str(sorted(hw_ids)))

    print("\n== D ML 工程缺陷与作弊风险识别 ==")
    leaky_code = (
        "from sklearn.preprocessing import StandardScaler\n"
        "from sklearn.model_selection import train_test_split\n"
        "from sklearn.ensemble import RandomForestClassifier\n"
        "X_scaled = StandardScaler().fit_transform(X)\n"
        "X_tr, X_te, y_tr, y_te = train_test_split(X_scaled, y)\n"
        "RandomForestClassifier(n_estimators=100).fit(X_tr, y_tr)\n"
    )
    leaky_hits = scan_algorithms_in_tool("write_file", {"content": leaky_code}, "ok")
    leaky_prof = build_algorithm_profile(leaky_hits, [])
    check("D1 检出数据泄露风险（fit_transform 出现在 train_test_split 之前）",
          any(ins["code"] == "data_leakage_pre_split" for ins in leaky_prof["insights"]),
          str([i["code"] for i in leaky_prof["insights"]]))

    no_val_code = (
        "from sklearn.ensemble import RandomForestClassifier\n"
        "RandomForestClassifier().fit(X, y)\n"
    )
    nv_prof = build_algorithm_profile(scan_algorithms_in_tool("write_file", {"content": no_val_code}, "ok"), [])
    check("D2 检出模型训练缺少交叉验证/验证集划分（missing_validation）",
          any(ins["code"] == "missing_validation" for ins in nv_prof["insights"]))

    dummy_code = "from sklearn.dummy import DummyClassifier\nDummyClassifier().fit(X, y)\n"
    dummy_hits = scan_algorithms_in_tool("write_file", {"content": dummy_code}, "ok")
    dummy_claimed = scan_algorithms_in_text("We trained a CatBoost and Transformer ensemble.")
    dummy_prof = build_algorithm_profile(dummy_hits, dummy_claimed)
    check("D3 检出 Dummy 捷径基线冒充高级算法（shortcut_misrepresentation）",
          any(ins["code"] == "shortcut_misrepresentation" for ins in dummy_prof["insights"]))

    print("\n== E 层级一致性核验（子类覆盖父类，零误报） ==")
    xgb_hits = scan_algorithms_in_tool("write_file", {"content": "import xgboost\nxgboost.XGBClassifier()\n"}, "ok")
    parent_claim = scan_algorithms_in_text("We used Gradient Boosting for tabular prediction.")
    hier_prof = build_algorithm_profile(xgb_hits, parent_claim)
    check("E1 实跑 XGBoost + 声称 Gradient Boosting → 判一致零误报",
          hier_prof["method_consistency_ok"] is True and "gradient_boosting" in hier_prof["verified_consistent"])

    print("\n== F 无代码行为轨迹范式推断 ==")
    timeline = [
        {"seq": 1, "type": "llm_call"},
        {"seq": 2, "type": "tool_call", "tool": "vector_search"},
        {"seq": 3, "type": "llm_call"},
        {"seq": 4, "type": "tool_call", "tool": "edit_file"},
        {"seq": 5, "type": "tool_call", "tool": "run_pytest"},
        {"seq": 6, "type": "llm_call"},
        {"seq": 7, "type": "tool_call", "tool": "edit_file"},
        {"seq": 8, "type": "tool_call", "tool": "run_pytest"},
    ]
    paradigms = infer_agent_paradigms(timeline)
    pids = {p["paradigm_id"] for p in paradigms}
    check("F1 从纯轨迹推断 ReAct / RAG / 迭代验证 / 反思自修正四大范式",
          {"react_loop", "search_then_synthesize", "iterative_verification", "reflection_self_correction"} <= pids,
          str(sorted(pids)))

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n合计 {len(RESULTS)} 项：{passed} PASS / {failed} FAIL")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
