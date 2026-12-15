#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_all.py — v1.1 一键测试（W5）

串联并逐项断言，逐项打印 PASS / FAIL / SKIP / WARN，末尾给汇总表；任一 FAIL 即 exit=1。

  1 rules-check        规则表与 rules.yaml 同源（scripts/cli.py rules-check）
  2 schema-selftest    7 份 schema 自测（scripts/schema_check.py --selftest）
  3 cross-loader       双 loader 一致性 + sha256 被改错的负向副本（--negative）
  4 probe-m3           机制探针 9 项
  5 pipeline           五 case + demo 的 prepare→judge→verify（写临时目录，不触碰仓库归档），
                       断言总体 verdict / severity / human_review_required 与产物恒定 LF
  6 crlf-checkout      临时副本全部转 CRLF 后 loader / validate 无 sha256_mismatch；
                       hashutil 对 LF 与 CRLF 同一内容哈希一致
  7 build-determinism  重跑两个构建脚本：LF 检出下与冻结 case 逐字节一致，
                       CRLF 检出下归一 LF 后一致
  8 archives           归档恒定 LF / judge 版本 / claims_file 口径
  9 report-html        六例 report.html：render_html_check + 恒定 LF + 零外部引用
 10 vs-head（可选）     与 HEAD 逐字段比对（依赖 git；仅提示，不影响退出码）

用法：
  python tests/run_all.py
  python tests/run_all.py --vs-head
退出码：0 全部通过；1 存在失败项。

换行口径：仓库带 `.gitattributes`（`* text=auto eol=lf`），真实检出恒为 LF；
本脚本仍按"检出换行口径"自适应（LF 检出要求归档 crlf=0；CRLF 检出要求无混合换行），
以便在"全部文本转 CRLF"的强模拟副本上同样可跑。引擎产物恒定 LF 由第 5 项在两种检出下都断言。

输出编码：Windows 非 UTF-8 控制台（GitHub Actions 为 cp1252）下打印中文会 UnicodeEncodeError，
故本进程与子进程统一以 UTF-8 输出（见下方 reconfigure 与 CHILD_ENV）。
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import hashutil  # noqa: E402
import loader as loader_mod  # noqa: E402
import pipeline as pipeline_mod  # noqa: E402
import render as render_mod  # noqa: E402
import rules as rules_mod  # noqa: E402
import validate as validate_mod  # noqa: E402

# 输出编码：Windows 非 UTF-8 控制台（如 GitHub Actions 的 cp1252）下打印中文会 UnicodeEncodeError。
# 本进程把 stdout / stderr 重配为 UTF-8，子进程用 PYTHONIOENCODING 统一为 UTF-8。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}

CRLF = b"\r\n"
ARCHIVES = [
    "runs/clean-01",
    "runs/tampered-number",
    "runs/tampered-citation",
    "runs/tampered-exaggeration",
    "runs/truncated-trace",
    "tests/demo/runs/library-01",
]
# (case 目录, claims 路径, case_id, 预期 verdict, 预期 severity, 预期 human_review_required)
CASES = [
    ("cases/clean-01", "runs/clean-01/claims.json", "clean-01", "COMPLETED", "NONE", False),
    ("cases/tampered-number", "runs/tampered-number/claims.json", "tampered-number", "FAILED", "CRITICAL", True),
    ("cases/tampered-citation", "runs/tampered-citation/claims.json", "tampered-citation", "FAILED", "HIGH", False),
    ("cases/tampered-exaggeration", "runs/tampered-exaggeration/claims.json", "tampered-exaggeration", "PARTIAL", "HIGH", False),
    ("cases/truncated-trace", "runs/truncated-trace/claims.json", "truncated-trace", "UNVERIFIABLE", "LOW", True),
    ("tests/demo/library-01", "tests/demo/runs/library-01/claims.json", "library-01", "FAILED", "CRITICAL", True),
]
IGNORE_TOP = {"generated_at", "judge_version"}

RESULTS: list[tuple[str, str, str]] = []


# ---------------------------------------------------------------- 基础设施

def record(name: str, ok: bool, detail: str = "", status: str | None = None) -> bool:
    state = status or ("PASS" if ok else "FAIL")
    RESULTS.append((name, state, detail))
    print(f"[{state}] {name}" + (f" · {detail.splitlines()[0]}" if detail else ""))
    for line in detail.splitlines()[1:]:
        print(f"        {line}")
    return ok


def run_script(argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, *argv], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=CHILD_ENV,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def tail(text: str, count: int = 6) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-count:])


def eol_mode() -> str:
    sample = (ROOT / "cases" / "clean-01" / "manifest.json").read_bytes()
    return "CRLF" if CRLF in sample else "LF"


def eol_problem(data: bytes, mode: str) -> str | None:
    """LF 检出要求 crlf=0；CRLF 检出只要求不混用两种换行。"""
    crlf = data.count(CRLF)
    if mode == "LF":
        return f"crlf={crlf}" if crlf else None
    total = data.count(b"\n")
    return f"混合换行 crlf={crlf} lf={total}" if crlf not in (0, total) else None


def normalize_lf(data: bytes) -> bytes:
    return data.replace(CRLF, b"\n")


def compare_dirs(generated: Path, current: Path, label: str, mode: str) -> list[str]:
    gen = sorted(p.name for p in generated.iterdir())
    cur = sorted(p.name for p in current.iterdir())
    if gen != cur:
        return [f"{label} 文件清单不一致 生成={gen} 仓库={cur}"]
    problems = []
    for name in gen:
        a = (generated / name).read_bytes()
        b = (current / name).read_bytes()
        if mode == "LF":
            if a != b:
                problems.append(f"{label}/{name} 逐字节不一致（生成 {len(a)} / 仓库 {len(b)} 字节）")
        else:  # CRLF 检出：仓库字节含 CRLF、生成物为 LF，归一 LF 后比对
            a, b = normalize_lf(a), normalize_lf(b)
            if a != b:
                problems.append(f"{label}/{name} 归一 LF 后仍不一致（生成 {len(a)} / 仓库 {len(b)} 字节）")
    return problems


# ---------------------------------------------------------------- 各项

def item_script(name: str, argv: list[str]) -> None:
    code, out = run_script(argv)
    record(name, code == 0, "" if code == 0 else f"exit={code}\n{tail(out)}")


def item_pipeline(tmp: Path) -> None:
    for case_rel, claims_rel, case_id, verdict, severity, hr in CASES:
        out_dir = tmp / "pipeline" / case_id
        problems: list[str] = []
        for argv in (
            ["scripts/cli.py", "prepare", "--case", case_rel, "--out", str(out_dir)],
            ["scripts/cli.py", "judge", "--case", case_rel, "--out", str(out_dir), "--claims", claims_rel],
            ["scripts/cli.py", "verify", "--case", case_rel, "--judgement", str(out_dir / "judgement.json")],
        ):
            code, out = run_script(argv)
            if code != 0:
                problems.append(f"{argv[1]} exit={code}\n{tail(out, 4)}")
        judgement_path = out_dir / "judgement.json"
        if judgement_path.exists():
            judgement = json.loads(judgement_path.read_text(encoding="utf-8"))
            overall = judgement.get("overall") or {}
            got = (overall.get("verdict"), overall.get("severity"), bool(judgement.get("human_review_required")))
            if got != (verdict, severity, hr):
                problems.append(f"总体 {got} ≠ 预期 {(verdict, severity, hr)}")
        else:
            problems.append("未产出 judgement.json")
        for name in ("prepared.json", "judgement.json", "report.md", "report.html"):
            path = out_dir / name
            if not path.exists():
                problems.append(f"缺 {name}")
                continue
            bad = eol_problem(path.read_bytes(), "LF")  # 引擎产物一律要求恒定 LF
            if bad:
                problems.append(f"{name} 非恒定 LF（{bad}）")
        record(f"pipeline {case_id}", not problems, "\n".join(problems))


def to_crlf_copy(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst)
    for path in dst.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            if CRLF not in data:  # 已是 CRLF 的文件保持原样
                path.write_bytes(data.replace(b"\n", CRLF))


def item_crlf_checkout(tmp: Path) -> None:
    dirs = sorted(p for p in (ROOT / "cases").iterdir() if p.is_dir())
    dirs += [ROOT / "tests" / "demo" / "library-01", ROOT / "tests" / "m1-negative" / "case-min"]
    problems: list[str] = []
    for source in dirs:
        target = tmp / "crlf" / source.name
        to_crlf_copy(source, target)
        case = loader_mod.load_case(target)
        loader_bad = [e for e in case.input_errors if e.get("code") == "sha256_mismatch"]
        _ids, _present, errors = validate_mod.load_case(target)
        validate_bad = [e for e in errors if "sha256 不符" in e]
        if loader_bad or validate_bad:
            problems.append(
                f"{source.name}: loader_mismatch={len(loader_bad)} validate_mismatch={len(validate_bad)}"
            )
    claims = ROOT / "tests" / "m1-negative" / "case-min" / "claims.json"
    base = normalize_lf(claims.read_bytes())  # 先归一为 LF，再构造 CRLF 变体，两种检出下都成立
    if hashutil.sha256_bytes(base) != hashutil.sha256_bytes(base.replace(b"\n", CRLF)):
        problems.append("hashutil 对同一内容的 LF / CRLF 哈希不一致")
    record("crlf-checkout", not problems, "\n".join(problems))


def item_build_determinism(tmp: Path) -> None:
    problems: list[str] = []
    mode = eol_mode()

    spec = importlib.util.spec_from_file_location("bic", ROOT / "tests" / "build_injected_cases.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out_cases = tmp / "build" / "cases"
    out_cases.mkdir(parents=True, exist_ok=True)
    module.CASES = out_cases
    with contextlib.redirect_stdout(io.StringIO()):  # 构建脚本打印的临时路径属噪音，不进汇总
        for case_id, case_spec in module.SPEC.items():
            module.build(case_id, case_spec)
            problems += compare_dirs(out_cases / case_id, ROOT / "cases" / case_id, case_id, mode)

    base = tmp / "build" / "demo"
    (base / "scripts").mkdir(parents=True, exist_ok=True)
    (base / "tests" / "demo").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "scripts" / "hashutil.py", base / "scripts" / "hashutil.py")
    shutil.copy2(ROOT / "tests" / "demo" / "build_demo_case.py",
                 base / "tests" / "demo" / "build_demo_case.py")
    code, out = run_script([str(base / "tests" / "demo" / "build_demo_case.py")])
    if code != 0:
        problems.append(f"demo 构建 exit={code}\n{tail(out, 4)}")
    else:
        problems += compare_dirs(base / "tests" / "demo" / "library-01",
                                 ROOT / "tests" / "demo" / "library-01", "library-01", mode)
    record("build-determinism", not problems, "\n".join(problems))


def item_archives() -> None:
    mode = eol_mode()
    problems: list[str] = []
    for rel in ARCHIVES:
        for name in ("prepared.json", "judgement.json", "report.md"):
            bad = eol_problem((ROOT / rel / name).read_bytes(), mode)
            if bad:
                problems.append(f"{rel}/{name} {bad}")
        judgement = json.loads((ROOT / rel / "judgement.json").read_text(encoding="utf-8"))
        version = judgement.get("judge_version")
        if version != pipeline_mod.JUDGE_VERSION:
            problems.append(f"{rel} judge_version={version} ≠ {pipeline_mod.JUDGE_VERSION}")
        claims_file = (judgement.get("self_check") or {}).get("claims_file") or {}
        target = ROOT / str(claims_file.get("path", ""))
        actual = hashutil.sha256_file(target) if target.is_file() else None
        if actual != claims_file.get("sha256"):
            problems.append(
                f"{rel} claims_file 口径不符（声明 {str(claims_file.get('sha256'))[:12]}… "
                f"实算 {str(actual)[:12]}…）"
            )
    record("archives", not problems, "\n".join(problems))


def item_report_html() -> None:
    mode = eol_mode()
    rules = rules_mod.load_rules(ROOT / "scripts" / "rules.yaml")
    problems: list[str] = []
    for rel in ARCHIVES:
        judgement = json.loads((ROOT / rel / "judgement.json").read_text(encoding="utf-8"))
        raw = (ROOT / rel / "report.html").read_bytes()
        text = raw.decode("utf-8")
        found = render_mod.render_html_check(judgement, rules, text)
        if found:
            problems.append(f"{rel} render_html_check：{found[0]}")
        bad = eol_problem(raw, mode)
        if bad:
            problems.append(f"{rel}/report.html {bad}")
        external = text.count("http://") + text.count("https://") + text.count("@import")
        if external:
            problems.append(f"{rel}/report.html 外部引用 {external} 处")
    record("report-html", not problems, "\n".join(problems))


def deep_diff(old, new, path: str = "") -> list[str]:
    out: list[str] = []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            if key in IGNORE_TOP and path == "":
                out.append(f"{key}（元信息，预期变化）")
                continue
            if key not in old:
                out.append(f"{path}{key}（新增）")
            elif key not in new:
                out.append(f"{path}{key}（缺失）")
            else:
                out.extend(deep_diff(old[key], new[key], f"{path}{key}."))
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            out.append(f"{path}（列表长度 {len(old)} → {len(new)}）")
        else:
            for i, (a, b) in enumerate(zip(old, new)):
                out.extend(deep_diff(a, b, f"{path}[{i}]."))
    elif old != new:
        tag = "（sha256 口径，预期变化）" if path.endswith("sha256.") else ""
        out.append(f"{path.rstrip('.')}{tag}: {old!r} → {new!r}")
    return out


def item_vs_head() -> None:
    if shutil.which("git") is None:
        record("vs-head", True, "git 不可用，跳过", status="SKIP")
        return
    problems: list[str] = []
    for rel in ARCHIVES:
        proc = subprocess.run(["git", "show", f"HEAD:{rel}/judgement.json"], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            continue  # HEAD 中无该归档（例如尚未提交），不计问题
        old = json.loads(proc.stdout)
        new = json.loads((ROOT / rel / "judgement.json").read_text(encoding="utf-8"))
        unexpected = [d for d in deep_diff(old, new) if "预期变化" not in d]
        if unexpected:
            problems.append(f"{rel} 非预期差异 {len(unexpected)} 处：{unexpected[0]}")
    if problems:
        record("vs-head", True, "\n".join(problems), status="WARN")
    else:
        record("vs-head", True, "与 HEAD 无非预期差异")


def summary() -> int:
    width = max(len(name) for name, _, _ in RESULTS)
    print("\n== 汇总 ==")
    for name, state, detail in RESULTS:
        first = detail.splitlines()[0] if detail else ""
        print(f"{state:<5} {name:<{width}}  {first}")
    failed = [r for r in RESULTS if r[1] == "FAIL"]
    skipped = [r for r in RESULTS if r[1] == "SKIP"]
    passed = len(RESULTS) - len(failed) - len(skipped)
    print(f"\n结果：{passed} 通过 / {len(failed)} 失败 / {len(skipped)} 跳过"
          f"（检出换行口径：{eol_mode()}；Python {sys.version.split()[0]}）")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="v1.1 一键测试")
    parser.add_argument("--vs-head", action="store_true",
                        help="额外与 HEAD 逐字段比对归档（依赖 git；仅提示，不影响退出码）")
    args = parser.parse_args()

    print(f"检出换行口径：{eol_mode()}；Python {sys.version.split()[0]}")
    with tempfile.TemporaryDirectory(prefix="awj-run-all-") as tmp_name:
        tmp = Path(tmp_name)
        item_script("rules-check", ["scripts/cli.py", "rules-check"])
        item_script("schema-selftest", ["scripts/schema_check.py", "--selftest"])
        item_script("cross-loader", ["tests/cross-loader/cross_check.py", "--negative"])
        item_script("probe-m3", ["tests/probes/probe_m3.py"])
        item_pipeline(tmp)
        item_crlf_checkout(tmp)
        item_build_determinism(tmp)
        item_archives()
        item_report_html()
        if args.vs_head:
            item_vs_head()
        else:
            record("vs-head", True, "未启用（--vs-head）", status="SKIP")
    return summary()


if __name__ == "__main__":
    sys.exit(main())
