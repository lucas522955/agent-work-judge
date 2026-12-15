#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""renormalize_manifests.py — 把 case 输入统一为 LF，并按 hashutil 口径重算各处已声明的 sha256。

背景（v1.1 问题 1）：注入 case 的输入文件曾以文本模式写出（Windows 下为 CRLF），
manifest 里声明的 sha256 绑定的是当时的字节，Linux/LF 检出即 sha256_mismatch。
统一口径后（hashutil：换行归一为 LF 再算哈希），同一内容在 LF 与 CRLF 检出下哈希一致。

本脚本只做三件事，均不触碰任何语义内容、不重排原有格式：
  1. 把每个 case 目录下的全部文件（输入文件、manifest.json 及同目录辅助文件如 claims.json）
     归一为 LF 字节写回；
  2. 用 hashutil 重算并回写 manifest 中**已声明**的 sha256（未声明的不新增、不改动）；
  3. 同步 tests/m1-negative/judgements/*.json 中 self_check.claims_file.sha256 到同一口径
     （H12 改用 hashutil 后，夹具里按旧口径声明的哈希会失配，须一并重算）。
哈希回写一律采用"文本内替换旧值"的方式，缩进、换行风格与键顺序全部保持原样。

用法：
  python tests/renormalize_manifests.py            # 归一 + 回写
  python tests/renormalize_manifests.py --check    # 只报告，不写文件；存在待改项时 exit=1
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import hashutil  # noqa: E402  scripts/ 下的统一哈希口径

CASE_DIRS = sorted(p for p in (ROOT / "cases").iterdir() if p.is_dir())
CASE_DIRS += [ROOT / "tests" / "demo" / "library-01", ROOT / "tests" / "m1-negative" / "case-min"]
FIXTURE_DIR = ROOT / "tests" / "m1-negative" / "judgements"


def _to_lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _mask_sha(obj):
    """复制一份并抹掉所有 sha256 字段，用于比对"除哈希外内容未变"。"""
    if isinstance(obj, dict):
        return {key: ("<sha256>" if key == "sha256" and isinstance(value, str)
                      else _mask_sha(value)) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_mask_sha(item) for item in obj]
    return obj


def _normalize_file(path: Path, write: bool) -> tuple[str, bool]:
    """把单个文件归一为 LF；返回 (消息, 是否待改)。"""
    original = path.read_bytes()
    normalized = _to_lf(original)
    if normalized == original:
        return "换行归一：已是 LF，未改写", False
    message = (f"换行归一：CRLF {original.count(bytes([13, 10]))} 处 → LF"
               f"（{len(original)} → {len(normalized)} 字节）")
    if write:
        path.write_bytes(normalized)
    return message, True


def process(case_dir: Path, write: bool) -> tuple[list[str], bool]:
    """返回 (报告行, 是否有待改项)。"""
    lines: list[str] = []
    pending = False
    manifest_path = case_dir / "manifest.json"
    raw_manifest = manifest_path.read_bytes()
    manifest_text = raw_manifest.decode("utf-8")
    manifest = json.loads(manifest_text)
    inputs = manifest.get("inputs") or {}
    updates: dict[str, tuple[str, str]] = {}
    handled = {manifest_path.resolve()}

    for key, spec in inputs.items():
        if not isinstance(spec, dict):
            continue
        rel = spec.get("path")
        if not rel:
            continue
        path = case_dir / rel
        if not path.is_file():
            lines.append(f"  {key:17s} 文件不存在，跳过：{rel}")
            continue
        handled.add(path.resolve())

        message, changed = _normalize_file(path, write)
        lines.append(f"  {key:17s} {message}")
        pending = pending or changed

        declared = spec.get("sha256")
        if declared is None:
            lines.append(f"  {key:17s} manifest 未声明 sha256，按约定不动")
            continue

        actual = hashutil.sha256_file(path) if write else hashutil.sha256_bytes(
            _to_lf(path.read_bytes()))
        if actual != declared:
            pending = True
            lines.append(f"  {key:17s} sha256：{declared[:12]}… → {actual[:12]}…")
            updates[key] = (declared, actual)
        else:
            lines.append(f"  {key:17s} sha256：声明值已与 hashutil 口径一致")

    # 同目录其它文件（如 case-min/claims.json）：只归一换行，不改内容、不新增声明
    for path in sorted(case_dir.iterdir()):
        if not path.is_file() or path.resolve() in handled:
            continue
        message, changed = _normalize_file(path, write)
        lines.append(f"  {path.name:17s} {message}")
        pending = pending or changed

    # manifest 本身：LF 归一 + 文本内替换已声明的哈希值（不重排格式）
    new_text = manifest_text.replace("\r\n", "\n").replace("\r", "\n")
    for key, (old, new) in updates.items():
        count = new_text.count(old)
        if count != 1:
            raise SystemExit(
                f"{manifest_path}：{key} 的旧 sha256 在文本中出现 {count} 次，无法安全替换，已中止"
            )
        new_text = new_text.replace(old, new)

    new_manifest = json.loads(new_text)
    if _mask_sha(new_manifest) != _mask_sha(manifest):
        raise SystemExit(f"{manifest_path}：改写后除 sha256 外内容发生变化，已中止（不应发生）")
    for key, spec in (new_manifest.get("inputs") or {}).items():
        if isinstance(spec, dict) and spec.get("sha256") and spec.get("path"):
            target = case_dir / spec["path"]
            if target.is_file():
                expected = (hashutil.sha256_file(target) if write
                            else hashutil.sha256_bytes(_to_lf(target.read_bytes())))
                if spec["sha256"] != expected:
                    raise SystemExit(f"{manifest_path}：{key} 回写后仍与 hashutil 口径不一致，已中止")

    new_bytes = new_text.encode("utf-8")
    if new_bytes != raw_manifest:
        pending = True
        changed = []
        if _to_lf(raw_manifest) != raw_manifest:
            changed.append("CRLF %d 处 → LF" % raw_manifest.count(bytes([13, 10])))
        if updates:
            changed.append(f"{len(updates)} 个 sha256 回写")
        lines.append("  manifest.json     改写：" + ("；".join(changed) if changed else "字节变化"))
        if write:
            manifest_path.write_bytes(new_bytes)
    else:
        lines.append("  manifest.json     无需改写")

    return lines, pending


def process_fixtures(write: bool) -> tuple[list[str], bool]:
    """同步夹具的 self_check.claims_file.sha256 到 hashutil 口径。"""
    lines: list[str] = []
    pending = False
    for fixture in sorted(FIXTURE_DIR.glob("*.json")):
        raw = fixture.read_bytes()
        text = raw.decode("utf-8")
        data = json.loads(text)
        claims_file = (data.get("self_check") or {}).get("claims_file") or {}
        rel = claims_file.get("path")
        declared = claims_file.get("sha256")
        if not rel or not declared:
            lines.append(f"  {fixture.name:34s} 未声明 claims_file，跳过")
            continue
        target = Path(rel) if Path(rel).is_absolute() else (ROOT / rel)
        if not target.is_file():
            lines.append(f"  {fixture.name:34s} claims 文件不存在：{rel}")
            continue
        actual = hashutil.sha256_file(target)
        if actual == declared:
            lines.append(f"  {fixture.name:34s} claims_file sha256 已与 hashutil 口径一致")
            continue
        pending = True
        lines.append(f"  {fixture.name:34s} claims_file sha256：{declared[:12]}… → {actual[:12]}…")
        if not write:
            continue
        count = text.count(declared)
        if count != 1:
            raise SystemExit(f"{fixture}：旧 sha256 在文本中出现 {count} 次，无法安全替换，已中止")
        new_text = text.replace(declared, actual)
        if _mask_sha(json.loads(new_text)) != _mask_sha(data):
            raise SystemExit(f"{fixture}：改写后除 sha256 外内容发生变化，已中止（不应发生）")
        fixture.write_bytes(new_text.encode("utf-8"))
    return lines, pending


def main() -> int:
    parser = argparse.ArgumentParser(description="case 输入 LF 归一 + 已声明 sha256 口径统一")
    parser.add_argument("--check", action="store_true", help="只报告不写文件；存在待改项时 exit=1")
    args = parser.parse_args()
    write = not args.check

    total_pending = False
    for case_dir in CASE_DIRS:
        lines, pending = process(case_dir, write)
        total_pending = total_pending or pending
        print(f"=== {case_dir.relative_to(ROOT).as_posix()}"
              f"{'（待改）' if pending else '（已一致）'}")
        for line in lines:
            print(line)

    lines, pending = process_fixtures(write)
    total_pending = total_pending or pending
    print(f"=== tests/m1-negative/judgements（claims_file 口径）{'（待改）' if pending else '（已一致）'}")
    for line in lines:
        print(line)

    if args.check:
        print("结果：" + ("存在待改项" if total_pending else "全部已一致"))
        return 1 if total_pending else 0
    print("结果：已归一为 LF，并把已声明的 sha256 统一到 hashutil 口径")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
