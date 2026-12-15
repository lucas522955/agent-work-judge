#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cross_check.py — 双 loader 一致性交叉测试（M2 核验单附注②）

loader.load_case 与 validate.load_case 是两套独立实现（validate 刻意不调用 loader）。
本测试对同一 case 比对两者的结论：
  1. 每个输入文件的条目数；
  2. 全部 id 的集合；
  3. 每个输入文件的可用性（present）；
  4. sha256 校验结论。
任一不一致即判失败。--negative 额外构造一个 manifest sha256 被改错的副本，
验证两套 loader 对"文件不可用"的结论同样一致。

用法：
  python tests/cross-loader/cross_check.py
  python tests/cross-loader/cross_check.py --case cases/clean-01
  python tests/cross-loader/cross_check.py --negative
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import loader as loader_mod  # noqa: E402
import validate as validate_mod  # noqa: E402

INPUT_KEYS = ["requirements", "trace", "tool_calls", "data_flow", "artifacts"]


def _validate_sha_conclusion(key: str, present: dict, errors: list[str]) -> str:
    if not present.get(key):
        return "unusable"
    if any(err.startswith(f"{key}: sha256 不符") for err in errors):
        return "unusable"
    return "ok"


def _loader_sha_conclusion(summary: dict) -> str:
    if summary.get("status") != "ok":
        return "unusable"
    if summary.get("sha256_ok") is False:
        return "unusable"
    return "ok"


def compare(case_dir: Path) -> list[str]:
    problems: list[str] = []
    case = loader_mod.load_case(case_dir)
    ids, present, errors = validate_mod.load_case(case_dir)

    for key in INPUT_KEYS:
        loader_count = len(case.items.get(key, []))
        validate_count = sum(1 for _id, (file_key, _item) in ids.items() if file_key == key)
        if loader_count != validate_count:
            problems.append(f"{key}: 条目数不一致 loader={loader_count} validate={validate_count}")

        if bool(case.present.get(key)) != bool(present.get(key)):
            problems.append(
                f"{key}: 可用性不一致 loader={case.present.get(key)} validate={present.get(key)}"
            )

        loader_sha = _loader_sha_conclusion(case.inputs_summary.get(key, {}))
        validate_sha = _validate_sha_conclusion(key, present, errors)
        if loader_sha != validate_sha:
            problems.append(
                f"{key}: sha256 结论不一致 loader={loader_sha} validate={validate_sha}"
            )

    loader_ids = set(case.ids)
    validate_ids = set(ids)
    if loader_ids != validate_ids:
        only_loader = sorted(loader_ids - validate_ids)
        only_validate = sorted(validate_ids - loader_ids)
        problems.append(
            f"id 集合不一致：仅 loader 有 {only_loader}，仅 validate 有 {only_validate}"
        )

    return problems


def _corrupt_manifest_sha(case_dir: Path, target: Path) -> None:
    manifest_path = target / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    declared = manifest["inputs"]["tool_calls"]["sha256"]
    manifest["inputs"]["tool_calls"]["sha256"] = "0" * 64 if declared != "0" * 64 else "1" * 64
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="双 loader 一致性交叉测试")
    parser.add_argument("--case", action="append", help="case 目录，可重复；默认扫 cases/ 与夹具")
    parser.add_argument("--negative", action="store_true", help="额外跑 sha256 被改错的副本")
    args = parser.parse_args()

    if args.case:
        case_dirs = [Path(item) for item in args.case]
    else:
        case_dirs = sorted(p for p in (ROOT / "cases").iterdir() if p.is_dir())
        case_dirs.append(ROOT / "tests" / "m1-negative" / "case-min")

    failed = False
    for case_dir in case_dirs:
        problems = compare(case_dir)
        status = "一致" if not problems else "不一致"
        print(f"[{status}] {case_dir.name}")
        for problem in problems:
            print(f"    - {problem}")
        failed = failed or bool(problems)

    if args.negative:
        source = ROOT / "cases" / "clean-01"
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "clean-01-sha-broken"
            shutil.copytree(source, target)
            _corrupt_manifest_sha(source, target)
            problems = compare(target)
            status = "一致" if not problems else "不一致"
            print(f"[{status}] clean-01（tool_calls sha256 被改错的副本）")
            for problem in problems:
                print(f"    - {problem}")
            failed = failed or bool(problems)

    print("结果：" + ("通过（两套 loader 结论一致）" if not failed else "失败（存在不一致）"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
