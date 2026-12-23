#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_all.py — runtime-detect 一键测试（W6）

串联并逐项断言，逐项打印 PASS / FAIL / SKIP，末尾给汇总表；任一 FAIL 即 exit=1。

  1 w1-selftest     W1 拦截与留痕自检（65 项）
  2 w2-selftest     W2 模型一致性自检（56 项）
  3 w3-selftest     W3 额度计量自检（79 项）
  4 w4-selftest     W4 行为效率自检（58 项）
  5 w5-selftest     W5 告警与处理自检（51 项）
  6 rules-table     rules-table.md 与 detect_config.yaml 同源（--check）
  7 e2e-recompute   记录 → 判定 → event → 路由 → 决策 全链路两次重放逐键一致 + 落盘恒定 LF
  8 vocab-closed    event 词表封闭：自造 rule_id / 非法 level / category 不符 → 抛错
  9 config-gate     配置校验不放宽闸门：WARN 加通道 / HIGH 去 notify / CRITICAL 去 pager / fail_open=false → 报错
 10 lf-checkout     工作区文本恒定 LF（无 CRLF）
 11 crlf-checkout   强模拟 CRLF 副本：W1~W5 自检 + 规则表 --check 全绿

用法：
  python runtime-detect/tests/run_all.py
退出码：0 全部通过；1 存在失败项。

换行口径：仓库带 `.gitattributes`（`* text=auto eol=lf`），真实检出恒为 LF；第 11 项用"全量转 CRLF"
的强模拟副本覆盖 CRLF 检出（与 AWJ tests/run_all.py 的 crlf-checkout 同手法）。

输出编码：Windows 非 UTF-8 控制台（GitHub Actions 为 cp1252）下打印中文会 UnicodeEncodeError，
故本进程与子进程统一以 UTF-8 输出。
"""
from __future__ import annotations

import copy
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # runtime-detect/
sys.path.insert(0, str(ROOT))

from rtdetect import (  # noqa: E402
    ActionEngine,
    AlertRouter,
    Config,
    EventBuilder,
    QuotaDetector,
    RecordStore,
    Recorder,
    SuppressionRegistry,
    Tokenizer,
    build_finding,
    instrument_call,
    load_config,
)

import yaml  # noqa: E402  （rtdetect.config 的硬依赖，缺失时本脚本同样直接失败）

CONFIG_PATH = ROOT / "detect_config.yaml"
CRLF = b"\r\n"
RESULTS: list[tuple[str, str, str]] = []

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT)}


# ---------------------------------------------------------------- 基础设施
def record(name: str, ok: bool, detail: str = "", status: str | None = None) -> bool:
    state = status or ("PASS" if ok else "FAIL")
    RESULTS.append((name, state, detail))
    print(f"[{state}] {name}" + (f" · {detail.splitlines()[0]}" if detail else ""))
    for line in detail.splitlines()[1:]:
        print(f"        {line}")
    return ok


def run_script(argv: list[str], cwd: Path = ROOT, env: dict | None = None) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, *argv], cwd=cwd, capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env or CHILD_ENV,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def tail(text: str, count: int = 6) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines[-count:])


def item_script(name: str, argv: list[str], cwd: Path = ROOT, env: dict | None = None) -> None:
    code, out = run_script(argv, cwd=cwd, env=env)
    record(name, code == 0, "" if code == 0 else f"exit={code}\n{tail(out)}")


# ---------------------------------------------------------------- 测试替身
class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeUpstream:
    def __init__(self, *, content="今天的订单已经处理完毕。", charged=None) -> None:
        self.content = content
        self.charged = charged

    def __call__(self, body: dict) -> dict:
        envelope = {
            "status": 200,
            "headers": {"content-type": "application/json"},
            "body": {
                "model": "gpt-4o-2024-08-06",
                "choices": [{"message": {"content": self.content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        }
        if self.charged is not None:
            envelope["actual_charged"] = self.charged
        return envelope


class FakeEncoding:
    """1 字符 = 1 token（与 w2/w3/w4/w5 自检同口径，不依赖 tiktoken）。"""

    def encode(self, text: str) -> list:
        return list(text or "")


class FakeBackend:
    def get_encoding(self, name: str) -> FakeEncoding:
        return FakeEncoding()


REQ = {"model": "gpt-4o", "messages": [{"role": "user", "content": "查一下今天的订单"}]}


def build_config(**mutations) -> Config:
    raw = copy.deepcopy(load_config(CONFIG_PATH).raw)
    for path, value in mutations.items():
        node = raw
        keys = path.split("__")
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        node[keys[-1]] = value
    return Config(raw, CONFIG_PATH)


def finding(config: Config, rule_id: str, *, subject="s", session_id="sess-1"):
    return build_finding(
        rule=config.rule(rule_id), ts="2026-01-01T00:00:00.000Z", subject=subject,
        session_id=session_id, request_id=None, searched_scope={"scope": "test"}, evidence={},
        threshold_snapshot=dict(config.rule(rule_id).threshold),
    )


# ---------------------------------------------------------------- 7 端到端可复算
def item_e2e_recompute(tmp: Path) -> None:
    problems: list[str] = []
    config = build_config(pricing={"currency": "USD", "basis": "requested", "default": None,
                                   "plans": [{"id": "up1-gpt-4o",
                                              "match": {"upstream_provider": "up-1",
                                                        "family": "gpt-4o"},
                                              "mode": "per_token", "rate_in_per_1m": 2.5,
                                              "rate_out_per_1m": 10.0}]})
    store = RecordStore(tmp / "e2e", snapshot="hash")
    recorder = Recorder(config, store=store, clock=FakeClock(), id_factory=lambda: "rid",
                        tokenizer=Tokenizer(config, backend=FakeBackend()))
    instrument_call(recorder, FakeUpstream(), body=REQ, session_id="sess-probe",
                    request_id="rid-probe", agent_id="agent-1",
                    route="/v1/chat/completions", upstream_provider="up-1")
    cost = store.read_calls("sess-probe")[-1]["expected_cost"]
    for index in range(2):
        instrument_call(recorder, FakeUpstream(charged=cost * 2), body=REQ, session_id="sess-e2e",
                        request_id=f"rid-e2e-{index}", agent_id="agent-1",
                        route="/v1/chat/completions", upstream_provider="up-1")
        recorder.clock.advance(1)

    def pipeline() -> tuple[list, list, list]:
        result = QuotaDetector(config, store).evaluate_session("sess-e2e")
        events = EventBuilder(config, store, SuppressionRegistry()).build(result.findings)
        routed = AlertRouter(config, SuppressionRegistry()).route(events)
        decisions = ActionEngine(config, SuppressionRegistry()).decide(events)
        return events, routed, decisions

    first, second = pipeline(), pipeline()
    if not first[0]:
        problems.append("未产出 event（QTA-01 应命中）")
    if first != second:
        problems.append("两次重放结果不一致")
    if first[0] and first[0][0]["rule_id"] != "QTA-01":
        problems.append(f"命中规则 {first[0][0]['rule_id']} ≠ QTA-01")
    for path in sorted(store.root.rglob("*")):
        if path.is_file() and CRLF in path.read_bytes():
            problems.append(f"{path.name} 非恒定 LF")
    if CRLF in store.calls_path("sess-e2e").read_bytes():
        problems.append("calls.jsonl 非恒定 LF")
    record("e2e-recompute", not problems, "\n".join(problems))


# ---------------------------------------------------------------- 8 词表封闭
def item_vocab_closed() -> None:
    config = build_config()
    problems: list[str] = []
    cases = [
        ("自造 rule_id", {"rule_id": "MDL-99"}, "不在规则表"),
        ("非法 level", {"level": "SEVERE"}, "不在词表"),
        ("category 与规则表不一致", {"category": "quota"}, "不一致"),
    ]
    for label, mutation, expected in cases:
        item = finding(config, "MDL-01")
        for key, value in mutation.items():
            setattr(item, key, value)
        try:
            EventBuilder(config).build_one(item)
            problems.append(f"{label} 未抛错")
        except ValueError as exc:
            if expected not in str(exc):
                problems.append(f"{label} 抛错文案不符：{exc}")
    record("vocab-closed", not problems, "\n".join(problems))


# ---------------------------------------------------------------- 9 配置闸门
def item_config_gate(tmp: Path) -> None:
    problems: list[str] = []
    cases = [
        ("WARN 加通道", {"alerts__routing": {"INFO": ["log"], "WARN": ["log", "notify"],
                                             "HIGH": ["log", "notify"],
                                             "CRITICAL": ["log", "notify", "pager"]}}),
        ("HIGH 去 notify", {"alerts__routing": {"INFO": ["log"], "WARN": ["log"],
                                                "HIGH": ["log"],
                                                "CRITICAL": ["log", "notify", "pager"]}}),
        ("CRITICAL 去 pager", {"alerts__routing": {"INFO": ["log"], "WARN": ["log"],
                                                   "HIGH": ["log", "notify"],
                                                   "CRITICAL": ["log", "notify"]}}),
        ("telemetry.fail_open=false", {"alerts__telemetry": {"fail_open": False}}),
    ]
    for label, mutation in cases:
        raw = copy.deepcopy(load_config(CONFIG_PATH).raw)
        for path, value in mutation.items():
            node = raw
            keys = path.split("__")
            for key in keys[:-1]:
                node = node.setdefault(key, {})
            node[keys[-1]] = value
        target = tmp / "gate" / (label.replace(" ", "_") + ".yaml")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(raw, allow_unicode=True, sort_keys=False), encoding="utf-8")
        try:
            load_config(target)
            problems.append(f"{label} 未报错")
        except (ValueError, SystemExit) as exc:
            if isinstance(exc, SystemExit):
                problems.append(f"{label} 以 SystemExit 退出（应抛 ValueError）")
    record("config-gate", not problems, "\n".join(problems))


# ---------------------------------------------------------------- 10/11 换行检出
TEXT_SUFFIXES = {".py", ".yaml", ".yml", ".md", ".json", ".jsonl", ".txt"}


def text_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*")
                  if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES
                  and "__pycache__" not in path.parts)


def item_lf_checkout() -> None:
    problems = [str(path.relative_to(ROOT)) for path in text_files(ROOT)
                if CRLF in path.read_bytes()]
    record("lf-checkout", not problems, "\n".join(problems))


def to_crlf_copy(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "runs"))
    for path in dst.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            if CRLF not in data:
                path.write_bytes(data.replace(b"\n", CRLF))


def item_crlf_checkout(tmp: Path) -> None:
    # 副本保持仓库形状：rtdetect/hashing.py 按 parents[2]/scripts/hashutil.py 定位 AWJ 哈希口径，
    # 故必须一并复制 scripts/hashutil.py（同样转 CRLF），否则副本内自检无法加载哈希口径。
    base = tmp / "crlf"
    copy_root = base / "runtime-detect"
    to_crlf_copy(ROOT, copy_root)
    hashutil_src = ROOT.parent / "scripts" / "hashutil.py"
    (base / "scripts").mkdir(parents=True, exist_ok=True)
    data = hashutil_src.read_bytes()
    (base / "scripts" / "hashutil.py").write_bytes(
        data if CRLF in data else data.replace(b"\n", CRLF))
    converted = [path for path in text_files(copy_root) if CRLF in path.read_bytes()]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(copy_root)}
    problems: list[str] = []
    if len(converted) != len(text_files(copy_root)):
        problems.append(f"CRLF 转换不完整：{len(converted)}/{len(text_files(copy_root))}")
    for name in ("w1_selftest.py", "w2_selftest.py", "w3_selftest.py", "w4_selftest.py",
                 "w5_selftest.py"):
        code, out = run_script([str(copy_root / "tests" / name)], cwd=copy_root, env=env)
        if code != 0:
            problems.append(f"{name} exit={code}\n{tail(out, 4)}")
    code, out = run_script(["-m", "rtdetect.gen_rules_md", "--check"], cwd=copy_root, env=env)
    if code != 0:
        problems.append(f"rules-table --check exit={code}\n{tail(out, 4)}")
    record("crlf-checkout", not problems, "\n".join(problems))


# ---------------------------------------------------------------- 汇总
def summary() -> int:
    width = max(len(name) for name, _, _ in RESULTS)
    print("\n== 汇总 ==")
    for name, state, detail in RESULTS:
        first = detail.splitlines()[0] if detail else ""
        print(f"{state:<5} {name:<{width}}  {first}")
    failed = [item for item in RESULTS if item[1] == "FAIL"]
    skipped = [item for item in RESULTS if item[1] == "SKIP"]
    passed = len(RESULTS) - len(failed) - len(skipped)
    print(f"\n结果：{passed} 通过 / {len(failed)} 失败 / {len(skipped)} 跳过"
          f"（Python {sys.version.split()[0]}）")
    return 1 if failed else 0


def main() -> int:
    print(f"runtime-detect 一键测试；Python {sys.version.split()[0]}；根 {ROOT}")
    with tempfile.TemporaryDirectory(prefix="rtdetect-run-all-") as name:
        tmp = Path(name)
        for index, label in enumerate(("w1", "w2", "w3", "w4", "w5"), start=1):
            item_script(f"{label}-selftest", [str(ROOT / "tests" / f"{label}_selftest.py")])
        item_script("w7-security-upgrade", [str(ROOT / "tests" / "w7_security_upgrade_selftest.py")])
        item_script("w8-enforcement-notifier", [str(ROOT / "tests" / "w8_enforcement_notifier_selftest.py")])
        item_script("w9-live-algo-ui", [str(ROOT / "tests" / "w9_live_algo_ui_selftest.py")])
        item_script("w10-algo-intelligence", [str(ROOT / "tests" / "w10_algo_intelligence_selftest.py")])
        item_script("w11-hardening-upgrade", [str(ROOT / "tests" / "w11_hardening_upgrade_selftest.py")])
        item_script("rules-table", ["-m", "rtdetect.gen_rules_md", "--check"])
        item_e2e_recompute(tmp)
        item_vocab_closed()
        item_config_gate(tmp)
        item_lf_checkout()
        item_crlf_checkout(tmp)
    return summary()


if __name__ == "__main__":
    sys.exit(main())
