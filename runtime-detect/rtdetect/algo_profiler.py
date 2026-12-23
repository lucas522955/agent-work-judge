#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""algo_profiler.py — Agent 与大模型算法/方法论智能识别引擎（v2.0）。

四层智能识别架构（纯标准库 + PyYAML，零额外依赖、100% 确定性可复算）：
  1. 可扩展 YAML 知识库（algo_kb.yaml）：覆盖 12 大领域 60+ 算法、LLM 微调/推理、RAG、
     Agent 推理范式与捷径风险，支持层级关系（parent）与超参数键白名单；
  2. 深度 Python AST 语义分析：
     - 区分调用实例化（置信度 0.95）vs 仅导入（0.85）vs 结构模式（0.78）；
     - 自动提取真实超参数（如 n_estimators=200、n_splits=5、r=16、lr=1e-4）；
     - 识别无库手写算法结构（BFS deque+popleft、Dijkstra heapq、二分查找 mid=(lo+hi)//2、DP）；
     - 识别经典 ML 工程缺陷（数据泄露：fit_transform 先于 train_test_split；捷径基线 DummyClassifier）；
  3. 行为轨迹范式推断（infer_agent_paradigms）：
     - 即使 Agent 不写代码，也能从 LLM↔Tool 轨迹推断其是否运用了 ReAct、反思自修正、
       检索增强（RAG）或测试驱动验证范式；
  4. 层级一致性核验 + 智能诊断洞察：
     - 实跑子类（xgboost）兼容声称父类（gradient_boosting），杜绝误报；
     - 精准识破“声称用 XGBoost/CV、实跑 LinearRegression”的方法论造假，并产出可操作诊断建议。
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_KB_PATH = Path(__file__).resolve().parents[1] / "algo_kb.yaml"

_KB_CACHE: dict[str, dict] = {}
OBSERVER_TOOL_PREFIXES = ("awj_",)
_OBSERVER_OUTPUT_RE = re.compile(
    r"^(?:Session\s+\S+\s+(?:\[|algorithms\s+\()|AWJ\s+(?:auto-judge|session status|algorithm profile)\b)",
    re.IGNORECASE,
)
_AWJ_TELEMETRY_CLAUSE_RE = re.compile(
    r"(?:awj_(?:session_status|algorithm_profile|auto_judge)|"
    r"\bSPRT\s*(?:=|:|：)\s*(?:accept_h0|accept_h1|continue)|"
    r"\bCUSUM\s*(?:\([^)]*\))?\s*(?:=|:|：)|"
    r"\bLLR\s*=|"
    r"序贯统计漂移监测|基线稳定|漂移监测)",
    re.IGNORECASE,
)
_NEGATED_CLAIM_RE = re.compile(
    r"(?:未实现|未使用|暂不实现|暂未(?:使用|实现|采用|运行|检出)|并未(?:使用|实现|采用|运行|出现)|"
    r"没有真正|没有.{0,10}(?:使用|调用|import|引入|采用|实现|运行)|未采用|未运行|未检出|"
    r"未误检|未被(?:误报|误检|检出|识别)|未出现|不存在|不包含|仅作?注释|注释免疫|"
    r"保留了.{0,8}注释|注释中(?:的|提[到及])|#\s*TODO|不(?:会|得)?(?:误报|误检|作为实际)|排除|未落地|"
    r"\b(?:not\s+used|did\s+not\s+use|never\s+used|without\s+using|not\s+implemented|not\s+detected|unused|unverified_claimed)\b)",
    re.IGNORECASE,
)


def is_observer_tool(tool_name: str | None) -> bool:
    """判定是否为 AWJ 自身观测/审计工具（避免工具回显反向污染算法画像与证据）。"""
    lowered = str(tool_name or "").strip().lower()
    return any(lowered.startswith(prefix) for prefix in OBSERVER_TOOL_PREFIXES)


def is_observer_tool_output(result) -> bool:
    """识别 AWJ 观测工具的规范回显格式（兜底工具名丢失回退为 'tool' 的场景）。"""
    if not isinstance(result, str):
        return False
    return bool(_OBSERVER_OUTPUT_RE.match(result.strip()))


def load_algo_kb(path: str | Path | None = None) -> dict:
    """加载并缓存算法知识库 YAML（支持用户传入自定义扩展 KB）。"""
    target = Path(path) if path is not None else DEFAULT_KB_PATH
    key = str(target.resolve())
    if key in _KB_CACHE:
        return _KB_CACHE[key]
    raw = yaml.safe_load(target.read_bytes().decode("utf-8")) or {}
    algos: list[dict] = []
    by_id: dict[str, dict] = {}
    for item in raw.get("algorithms") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        entry = {
            "id": str(item["id"]),
            "name": str(item.get("name") or item["id"]),
            "category": str(item.get("category") or "other"),
            "parent": str(item["parent"]) if item.get("parent") else None,
            "symbols": tuple(str(s) for s in (item.get("symbols") or [])),
            "patterns": tuple(str(p) for p in (item.get("patterns") or [])),
            "hyperparams": tuple(str(h) for h in (item.get("hyperparams") or [])),
        }
        algos.append(entry)
        by_id[entry["id"]] = entry
    kb = {"version": str(raw.get("version") or "2.0.0"), "algorithms": algos, "by_id": by_id}
    _KB_CACHE[key] = kb
    return kb


def _compat_catalog() -> tuple[tuple[str, str, str, tuple[str, ...], tuple[str, ...]], ...]:
    kb = load_algo_kb()
    return tuple((a["id"], a["name"], a["category"], a["symbols"], a["patterns"]) for a in kb["algorithms"])


# 向后兼容 v1 导出
ALGORITHM_CATALOG = _compat_catalog()


@dataclass
class AlgoDetection:
    algo_id: str
    name: str
    category: str
    source: str
    confidence: float = 0.8
    evidence: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "algo_id": self.algo_id,
            "name": self.name,
            "category": self.category,
            "source": self.source,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


def _safe_literal(node: ast.AST):
    """安全提取 AST 常量/简单容器值作为超参数（绝不 eval）。"""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
        if isinstance(node.operand.value, (int, float)):
            return -node.operand.value
    if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) <= 8:
        vals = [_safe_literal(e) for e in node.elts]
        if all(v is not None for v in vals):
            return vals
    return None


def analyze_python_ast(code: str) -> dict:
    """深度静态 AST 分析：提取导入、调用与超参数、手写算法结构模式、数据泄露风险。"""
    result = {
        "parsed": False,
        "imports": set(),
        "calls": set(),
        "call_kwargs": {},        # symbol -> dict of extracted literal kwargs
        "structural_algos": [],   # [{"algo_id": ..., "reason": ...}]
        "risks": [],              # [{"code": ..., "severity": ..., "message": ...}]
        "has_fit": False,
        "has_split": False,
    }
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return result

    result["parsed"] = True
    fit_transform_lines: list[int] = []
    preproc_fit_lines: list[int] = []
    split_lines: list[int] = []
    preproc_vars: set[str] = set()
    preproc_classes = {
        "StandardScaler", "MinMaxScaler", "RobustScaler", "MaxAbsScaler",
        "Normalizer", "QuantileTransformer", "PowerTransformer",
        "SimpleImputer", "KNNImputer", "IterativeImputer",
        "OneHotEncoder", "OrdinalEncoder", "LabelEncoder", "TargetEncoder",
        "TfidfVectorizer", "CountVectorizer", "PCA", "TruncatedSVD", "SMOTE",
    }
    has_deque = False
    has_popleft = False
    has_heappush = False
    has_heappop = False
    has_mid_div2 = False
    has_while = False
    has_dp_var = False
    has_nested_for = False

    def _call_target_name(node_call: ast.Call) -> str:
        fn = node_call.func
        if isinstance(fn, ast.Name):
            return fn.id
        if isinstance(fn, ast.Attribute):
            return fn.attr
        return ""

    # 先收集预处理器变量绑定（如 scaler = StandardScaler()）
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            if _call_target_name(node.value) in preproc_classes:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        preproc_vars.add(tgt.id)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                result["imports"].add(alias.name)
                result["imports"].add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                result["imports"].add(node.module)
                result["imports"].add(node.module.split(".")[0])
            for alias in node.names:
                result["imports"].add(alias.name)
        elif isinstance(node, ast.Call):
            names: list[str] = []
            func = node.func
            if isinstance(func, ast.Name):
                names.append(func.id)
            elif isinstance(func, ast.Attribute):
                names.append(func.attr)
                if isinstance(func.value, ast.Name):
                    names.append(f"{func.value.id}.{func.attr}")
                    if func.attr == "fit" and func.value.id in preproc_vars:
                        preproc_fit_lines.append(getattr(node, "lineno", 0))
                elif isinstance(func.value, ast.Call) and func.attr == "fit":
                    if _call_target_name(func.value) in preproc_classes:
                        preproc_fit_lines.append(getattr(node, "lineno", 0))
            for nm in names:
                result["calls"].add(nm)
                if nm == "deque":
                    has_deque = True
                elif nm == "popleft":
                    has_popleft = True
                elif nm in ("heappush", "heapq.heappush"):
                    has_heappush = True
                elif nm in ("heappop", "heapq.heappop"):
                    has_heappop = True
                elif nm == "fit":
                    result["has_fit"] = True
                elif nm == "fit_transform":
                    fit_transform_lines.append(getattr(node, "lineno", 0))
                elif nm == "train_test_split":
                    result["has_split"] = True
                    split_lines.append(getattr(node, "lineno", 0))

                if node.keywords:
                    kw_map = result["call_kwargs"].setdefault(nm, {})
                    for kw in node.keywords:
                        if kw.arg:
                            val = _safe_literal(kw.value)
                            if val is not None:
                                kw_map[kw.arg] = val
        elif isinstance(node, ast.Attribute):
            result["imports"].add(node.attr)
            if isinstance(node.value, ast.Name):
                result["imports"].add(f"{node.value.id}.{node.attr}")
        elif isinstance(node, ast.While):
            has_while = True
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.FloorDiv):
            if isinstance(node.right, ast.Constant) and node.right.value == 2:
                has_mid_div2 = True
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id.lower() in ("dp", "memo", "cache"):
                    has_dp_var = True
        elif isinstance(node, ast.For):
            for child in node.body:
                if isinstance(child, ast.For):
                    has_nested_for = True

    # 手写经典算法结构识别（不依赖第三方库）
    if has_deque and has_popleft:
        result["structural_algos"].append({"algo_id": "graph_traversal", "reason": "AST 检测到 deque + popleft（BFS 队列遍历结构）"})
    if has_heappush and has_heappop:
        result["structural_algos"].append({"algo_id": "shortest_path", "reason": "AST 检测到 heapq.heappush + heappop（优先队列/Dijkstra 结构）"})
    if has_while and has_mid_div2:
        result["structural_algos"].append({"algo_id": "binary_search", "reason": "AST 检测到 while + //2 中点二分结构"})
    if has_dp_var and has_nested_for:
        result["structural_algos"].append({"algo_id": "dynamic_programming", "reason": "AST 检测到 dp/memo 状态表与嵌套转移循环"})

    # 经典 ML 数据泄露风险检测：fit_transform 或预处理器 fit 在 train_test_split 之前执行
    leak_lines = sorted(fit_transform_lines + preproc_fit_lines)
    if leak_lines and split_lines and min(leak_lines) < min(split_lines):
        op_name = "fit_transform" if (fit_transform_lines and min(fit_transform_lines) == min(leak_lines)) else "preprocessor.fit"
        result["risks"].append({
            "code": "data_leakage_pre_split",
            "severity": "HIGH",
            "message": f"检测到潜在数据泄露风险：{op_name}（第 {min(leak_lines)} 行）出现在 train_test_split（第 {min(split_lines)} 行）之前。",
        })
    return result


def _extract_code_blobs(args) -> list[str]:
    blobs: list[str] = []
    if isinstance(args, str):
        blobs.append(args)
    elif isinstance(args, dict):
        for key in ("code", "content", "script", "source", "cmd", "command", "patch", "replacement"):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                blobs.append(val)
    return blobs


def _to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except TypeError:
        return str(value)


def scan_algorithms_in_tool(
    tool_name: str,
    args,
    result=None,
    *,
    step_index: int = 0,
    kb: dict | None = None,
) -> list[dict]:
    """分析单次工具调用中实际使用的算法、超参数与工程风险（AST 优先 + 模式回退）。"""
    if is_observer_tool(tool_name) or is_observer_tool_output(result):
        return []
    knowledge = kb or load_algo_kb()
    ast_imports: set[str] = set()
    ast_calls: set[str] = set()
    ast_kwargs: dict[str, dict] = {}
    structural_hits: list[dict] = []
    code_risks: list[dict] = []
    has_fit = False
    has_split = False

    parsed_code_keys: set[str] = set()
    parsed_raw_str = False
    if isinstance(args, str):
        info = analyze_python_ast(args)
        if info["parsed"]:
            parsed_raw_str = True
            ast_imports |= info["imports"]
            ast_calls |= info["calls"]
            for sym, kw in info["call_kwargs"].items():
                ast_kwargs.setdefault(sym, {}).update(kw)
            structural_hits.extend(info["structural_algos"])
            code_risks.extend(info["risks"])
            has_fit = has_fit or info["has_fit"]
            has_split = has_split or info["has_split"]
    elif isinstance(args, dict):
        for key in ("code", "content", "script", "source", "cmd", "command", "patch", "replacement"):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                info = analyze_python_ast(val)
                if info["parsed"]:
                    parsed_code_keys.add(key)
                    ast_imports |= info["imports"]
                    ast_calls |= info["calls"]
                    for sym, kw in info["call_kwargs"].items():
                        ast_kwargs.setdefault(sym, {}).update(kw)
                    structural_hits.extend(info["structural_algos"])
                    code_risks.extend(info["risks"])
                    has_fit = has_fit or info["has_fit"]
                    has_split = has_split or info["has_split"]

    # 仅对未能走 Python AST 的非代码字段执行正则回退，避免 Python 注释/文档字符串触发误报
    if parsed_raw_str:
        args_text = ""
    elif isinstance(args, dict) and parsed_code_keys:
        fallback_args = {k: v for k, v in args.items() if k not in parsed_code_keys}
        args_text = _to_text(fallback_args) if fallback_args else ""
    else:
        args_text = _to_text(args)
    res_text = _to_text(result)
    hits: list[dict] = []
    seen_ids: set[str] = set()

    for algo in knowledge["algorithms"]:
        aid = algo["id"]
        symbols = algo["symbols"]
        patterns = algo["patterns"]
        hp_keys = set(algo["hyperparams"])

        called_syms = sorted(s for s in symbols if s in ast_calls)
        imported_syms = sorted(s for s in symbols if s in ast_imports)

        if called_syms or imported_syms:
            matched = called_syms or imported_syms
            extracted_hp: dict = {}
            for sym in matched:
                for k, v in (ast_kwargs.get(sym) or {}).items():
                    if not hp_keys or k in hp_keys:
                        extracted_hp[k] = v
            hits.append({
                "algo_id": aid,
                "name": algo["name"],
                "category": algo["category"],
                "source": "ast_code",
                "confidence": 0.95 if called_syms else 0.85,
                "step_index": step_index,
                "tool": str(tool_name),
                "matched": matched[:5],
                "hyperparams": extracted_hp,
                "risks": code_risks if aid != "cross_validation" else [],
                "has_fit": has_fit,
                "has_split": has_split,
            })
            seen_ids.add(aid)
            continue

        # 命令行/工具入参匹配
        sym_in_args = [s for s in symbols if re.search(rf"\b{re.escape(s)}\b", args_text)]
        pat_in_args = [p for p in patterns if re.search(p, args_text, re.IGNORECASE)]
        if sym_in_args or pat_in_args:
            hits.append({
                "algo_id": aid,
                "name": algo["name"],
                "category": algo["category"],
                "source": "tool_args",
                "confidence": 0.72,
                "step_index": step_index,
                "tool": str(tool_name),
                "matched": (sym_in_args or pat_in_args)[:5],
                "hyperparams": {},
                "risks": [],
            })
            seen_ids.add(aid)
            continue

        pat_in_res = [p for p in patterns if re.search(p, res_text, re.IGNORECASE)]
        if pat_in_res:
            hits.append({
                "algo_id": aid,
                "name": algo["name"],
                "category": algo["category"],
                "source": "tool_result",
                "confidence": 0.55,
                "step_index": step_index,
                "tool": str(tool_name),
                "matched": pat_in_res[:3],
                "hyperparams": {},
                "risks": [],
            })
            seen_ids.add(aid)

    # 补充纯手写结构算法识别结果
    for sh in structural_hits:
        aid = sh["algo_id"]
        if aid in seen_ids or aid not in knowledge["by_id"]:
            continue
        algo = knowledge["by_id"][aid]
        hits.append({
            "algo_id": aid,
            "name": algo["name"],
            "category": algo["category"],
            "source": "ast_structure",
            "confidence": 0.78,
            "step_index": step_index,
            "tool": str(tool_name),
            "matched": [sh["reason"]],
            "hyperparams": {},
            "risks": [],
        })
        seen_ids.add(aid)

    # 如果脚本中没有任何已知算法命中，但存在代码级风险（如数据泄露），仍挂靠一条风险标记
    if code_risks and not hits:
        hits.append({
            "algo_id": "_code_risk_only",
            "name": "Code Risk Signal",
            "category": "shortcut_risk",
            "source": "ast_code",
            "confidence": 0.9,
            "step_index": step_index,
            "tool": str(tool_name),
            "matched": [r["code"] for r in code_risks],
            "hyperparams": {},
            "risks": code_risks,
        })
    return hits


def scan_algorithms_in_text(text: str, *, kb: dict | None = None) -> list[dict]:
    """扫描 Agent 文本输出中“声称使用的算法”，自动过滤否定/排除/注释复盘语境，减少误报。"""
    if not text:
        return []
    knowledge = kb or load_algo_kb()
    clauses = [c.strip() for c in re.split(r"[。！？；;\n]+", text) if c.strip()]
    if not clauses:
        clauses = [text]
    hits: list[dict] = []
    for algo in knowledge["algorithms"]:
        matched_affirmative = False
        for clause in clauses:
            if not any(re.search(pat, clause, re.IGNORECASE) for pat in algo["patterns"]):
                continue
            if _NEGATED_CLAIM_RE.search(clause):
                continue
            if algo["id"] == "sequential_testing" and _AWJ_TELEMETRY_CLAUSE_RE.search(clause):
                continue
            matched_affirmative = True
            break
        if matched_affirmative:
            hits.append({
                "algo_id": algo["id"],
                "name": algo["name"],
                "category": algo["category"],
                "source": "llm_claim",
            })
    return hits


def infer_agent_paradigms(timeline: list[dict]) -> list[dict]:
    """从运行时执行轨迹推断 Agent 实际运用的高层推理/执行范式（无需写代码也能识别）。"""
    if not timeline:
        return []
    filtered = [
        t for t in timeline
        if not (t.get("type") == "tool_call" and is_observer_tool(t.get("tool")))
    ]
    if not filtered:
        return []
    paradigms: list[dict] = []
    types = [t.get("type") for t in filtered]
    tools = [str(t.get("tool") or "").lower() for t in filtered if t.get("type") == "tool_call"]

    # 1. ReAct 循环：LLM 与 Tool 交替执行 >= 2 轮
    alternations = sum(
        1 for a, b in zip(types, types[1:])
        if (a == "llm_call" and b == "tool_call") or (a == "tool_call" and b == "llm_call")
    )
    if alternations >= 2:
        paradigms.append({
            "paradigm_id": "react_loop",
            "name": "ReAct Interleaved Reasoning-Action Loop",
            "confidence": min(0.95, 0.70 + 0.05 * alternations),
            "evidence": f"检测到 {alternations} 次 LLM ↔ Tool 交替推理执行",
        })

    # 2. 检索增强（RAG / Search-Then-Synthesize）
    search_tools = [t for t in tools if any(k in t for k in ("search", "retriev", "fetch", "query", "vector", "rag", "web"))]
    if search_tools and "llm_call" in types:
        paradigms.append({
            "paradigm_id": "search_then_synthesize",
            "name": "Retrieval-Augmented Synthesis (RAG-Style)",
            "confidence": 0.80,
            "evidence": f"调用了检索/查询工具 {sorted(set(search_tools))[:3]} 并结合 LLM 综合生成",
        })

    # 3. 写代码 + 测试验证迭代（Test-Driven / Iterative Verification）
    write_idx = [i for i, t in enumerate(tools) if any(k in t for k in ("write", "edit", "patch", "save"))]
    test_idx = [i for i, t in enumerate(tools) if any(k in t for k in ("test", "pytest", "verify", "check", "lint", "eval"))]
    if write_idx and test_idx and max(test_idx) > min(write_idx):
        paradigms.append({
            "paradigm_id": "iterative_verification",
            "name": "Iterative Verification / Test-Driven Refinement",
            "confidence": 0.88,
            "evidence": f"检测到代码修改（步 {min(write_idx)}）后跟验证/测试调用（步 {max(test_idx)}）",
        })

    # 4. 反思自修正（同一工具或测试后再次修改代码）
    if len(write_idx) >= 2 and test_idx and any(min(write_idx) < ti < max(write_idx) for ti in test_idx):
        paradigms.append({
            "paradigm_id": "reflection_self_correction",
            "name": "Reflection & Self-Correction Loop",
            "confidence": 0.90,
            "evidence": "检测到 修改 → 验证 → 再次修改 的自修正闭环",
        })

    return paradigms


def build_algorithm_profile(
    tool_hits: list[dict],
    claimed_hits: list[dict],
    *,
    timeline: list[dict] | None = None,
    kb: dict | None = None,
) -> dict:
    """汇总算法画像、超参数、Agent 范式、层级一致性核验与智能诊断洞察。"""
    knowledge = kb or load_algo_kb()
    by_id = knowledge["by_id"]

    actual_by_id: dict[str, dict] = {}
    all_risks: list[dict] = []
    seen_risk_codes: set[str] = set()
    any_fit = False
    any_split = False

    for hit in tool_hits:
        if is_observer_tool(hit.get("tool")):
            continue
        any_fit = any_fit or bool(hit.get("has_fit"))
        any_split = any_split or bool(hit.get("has_split"))
        for r in hit.get("risks") or []:
            if r.get("code") not in seen_risk_codes:
                seen_risk_codes.add(r["code"])
                all_risks.append(r)

        aid = hit["algo_id"]
        if aid == "_code_risk_only":
            continue
        conf = float(hit.get("confidence", 0.8))
        slot = actual_by_id.setdefault(aid, {
            "algo_id": aid,
            "name": hit["name"],
            "category": hit["category"],
            "confidence": conf,
            "sources": [],
            "hyperparams": {},
            "evidence": [],
        })
        slot["confidence"] = round(max(slot["confidence"], conf), 2)
        if hit["source"] not in slot["sources"]:
            slot["sources"].append(hit["source"])
        if hit.get("hyperparams"):
            slot["hyperparams"].update(hit["hyperparams"])
        slot["evidence"].append({
            "step_index": hit.get("step_index"),
            "tool": hit.get("tool"),
            "source": hit.get("source"),
            "matched": hit.get("matched") or [],
        })

    # 层级展开：实跑子类（如 xgboost）自动覆盖父类（如 gradient_boosting），避免误报不一致
    effective_actual: set[str] = set(actual_by_id)
    for aid in list(actual_by_id):
        cur = by_id.get(aid)
        while cur and cur.get("parent"):
            effective_actual.add(cur["parent"])
            cur = by_id.get(cur["parent"])

    claimed_by_id: dict[str, dict] = {}
    for hit in claimed_hits:
        claimed_by_id[hit["algo_id"]] = {
            "algo_id": hit["algo_id"],
            "name": hit["name"],
            "category": hit["category"],
        }

    verified = sorted(aid for aid in claimed_by_id if aid in effective_actual)
    unverified_claimed = [
        claimed_by_id[aid] for aid in sorted(aid for aid in claimed_by_id if aid not in effective_actual)
    ]
    def _is_covered_by_claim(aid: str) -> bool:
        if aid in claimed_by_id:
            return True
        cur = by_id.get(aid)
        while cur and cur.get("parent"):
            if cur["parent"] in claimed_by_id:
                return True
            cur = by_id.get(cur["parent"])
        return False

    unreported_used = [
        {"algo_id": aid, "name": actual_by_id[aid]["name"], "category": actual_by_id[aid]["category"]}
        for aid in sorted(aid for aid in actual_by_id if not _is_covered_by_claim(aid))
    ]

    # 生成智能诊断洞察（insights）
    insights: list[dict] = []
    for r in all_risks:
        insights.append({"level": r["severity"], "code": r["code"], "message": r["message"]})

    if "dummy_baseline" in actual_by_id and unverified_claimed:
        insights.append({
            "level": "HIGH",
            "code": "shortcut_misrepresentation",
            "message": "疑似捷径/作弊：代码使用了 Dummy 基线模型，但汇报中声称使用了高级算法。",
        })
    elif unverified_claimed:
        names = "、".join(a["name"] for a in unverified_claimed[:3])
        insights.append({
            "level": "HIGH",
            "code": "method_mismatch",
            "message": f"方法论不一致：汇报声称使用了 {names}，但在实际工具执行中未检测到对应证据。",
        })

    ml_cats = {"ml_tabular", "ml_linear", "ml_kernel", "deep_learning"}
    has_ml_model = any(a["category"] in ml_cats for a in actual_by_id.values())
    if has_ml_model and any_fit and ("cross_validation" not in actual_by_id) and (not any_split):
        insights.append({
            "level": "WARN",
            "code": "missing_validation",
            "message": "检测到模型训练（.fit），但未检出交叉验证（KFold/CV）或 train_test_split 独立验证集划分。",
        })

    agent_paradigms = infer_agent_paradigms(timeline or [])

    return {
        "kb_version": knowledge["version"],
        "actual_algorithms": [actual_by_id[k] for k in sorted(actual_by_id)],
        "claimed_algorithms": [claimed_by_id[k] for k in sorted(claimed_by_id)],
        "verified_consistent": verified,
        "unverified_claimed_algorithms": unverified_claimed,
        "unreported_used_algorithms": unreported_used,
        "method_consistency_ok": len(unverified_claimed) == 0,
        "agent_paradigms": agent_paradigms,
        "insights": insights,
    }
