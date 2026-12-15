#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""loader.py — case 加载与输入校验（M2）

只读 case 目录，不修改任何输入文件。加载结果包含：
  files / items / ids      供后续模块按 id 取条目
  input_errors             输入异常清单（不静默修复，原样登记）
  warnings                 观察项（sha256 未声明等，不参与 verdict）
  inputs_summary           五个输入的加载状态，写入 judgement.inputs

拒跑条件（抛 CaseFatal）：manifest 缺失、不可解析、schema_version 不匹配、manifest 本身不合 schema。
其余异常一律降级登记：文件缺失或 sha256 不符时该文件视为不可用（等同缺失），相关结论只能 UNVERIFIABLE。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import ids as ids_module
import schema_check

INPUT_KEYS = ["requirements", "trace", "tool_calls", "data_flow", "artifacts"]
SCHEMA_BY_KEY = {
    "requirements": "requirement.schema.json",
    "trace": "trace.schema.json",
    "tool_calls": "tool-call.schema.json",
    "data_flow": "data-flow.schema.json",
    "artifacts": "artifact.schema.json",
}
MANIFEST_SCHEMA = "manifest.schema.json"
SUPPORTED_SCHEMA_VERSION = "1.0.0"
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "design" / "schema"


class CaseFatal(Exception):
    """case 不可评估：manifest 层面即失败，评估器拒跑。"""


@dataclass
class Case:
    case_dir: Path
    case_id: str
    manifest: dict
    files: dict = field(default_factory=dict)
    items: dict = field(default_factory=dict)
    ids: dict = field(default_factory=dict)
    present: dict = field(default_factory=dict)
    input_errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    inputs_summary: dict = field(default_factory=dict)

    def entry(self, entry_id: str):
        """按 id 取 (文件键, 条目)；不存在返回 (None, None)。"""
        return self.ids.get(entry_id, (None, None))

    def error(self, code: str, target: str, message: str, impact: str | None = None) -> None:
        record = {"code": code, "target": target, "message": message}
        if impact:
            record["impact"] = impact
        self.input_errors.append(record)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_schema(name: str) -> dict:
    return schema_check.load_json(SCHEMA_DIR / name)


def load_case(case_dir: Path) -> Case:
    case_dir = Path(case_dir)
    manifest_path = case_dir / "manifest.json"
    if not manifest_path.exists():
        raise CaseFatal(f"case 目录缺少 manifest.json：{manifest_path}")
    try:
        manifest = schema_check.load_json(manifest_path)
    except json.JSONDecodeError as exc:
        raise CaseFatal(f"manifest.json 无法解析：{exc}") from exc

    if manifest.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
        raise CaseFatal(
            f"manifest schema_version 为 {manifest.get('schema_version')!r}，"
            f"评估器只支持 {SUPPORTED_SCHEMA_VERSION}，拒绝加载"
        )
    manifest_errors = schema_check.validate(manifest, _load_schema(MANIFEST_SCHEMA))
    if manifest_errors:
        raise CaseFatal("manifest.json 不符合 schema：" + "；".join(manifest_errors[:3]))

    case = Case(case_dir=case_dir, case_id=manifest["case_id"], manifest=manifest)
    declared_inputs = manifest.get("inputs") or {}

    for key in INPUT_KEYS:
        spec = declared_inputs.get(key)
        if not spec:
            case.error("schema_invalid", key, "manifest.inputs 缺少该键", "该输入整体不可用")
            case.present[key] = False
            case.items[key] = []
            case.inputs_summary[key] = {
                "path": "", "item_count": 0, "status": "missing", "loaded": False,
            }
            continue

        rel_path = spec.get("path", "")
        path = case_dir / rel_path
        summary = {"path": rel_path, "item_count": 0, "status": "ok", "loaded": False}
        if spec.get("sha256"):
            summary["sha256"] = spec["sha256"]
        case.inputs_summary[key] = summary

        if spec.get("status") == "missing" or not path.exists():
            case.error(
                "file_missing", rel_path,
                "manifest 声明缺失或文件不存在",
                "依赖该输入的结论一律 UNVERIFIABLE，不得判疑似编造",
            )
            case.present[key] = False
            case.items[key] = []
            summary["status"] = "missing"
            continue

        if spec.get("sha256"):
            actual = _sha256(path)
            if actual != spec["sha256"]:
                case.error(
                    "sha256_mismatch", rel_path,
                    f"sha256 不符：声明 {spec['sha256'][:12]}…，实际 {actual[:12]}…",
                    "该文件视为不可用，等同缺失（D-08）",
                )
                case.present[key] = False
                case.items[key] = []
                summary["status"] = "unusable"
                summary["sha256_ok"] = False
                continue
            summary["sha256_ok"] = True
        else:
            case.warnings.append({
                "code": "sha256_not_declared",
                "target": rel_path,
                "message": "manifest 未声明 sha256，未做完整性校验；不影响判定。",
            })

        try:
            data = schema_check.load_json(path)
        except json.JSONDecodeError as exc:
            case.error("schema_invalid", rel_path, f"JSON 无法解析：{exc}", "该文件视为不可用")
            case.present[key] = False
            case.items[key] = []
            summary["status"] = "unusable"
            continue

        schema_errors = schema_check.validate(data, _load_schema(SCHEMA_BY_KEY[key]))
        if schema_errors:
            case.error(
                "schema_invalid", rel_path,
                "不符合 schema：" + "；".join(schema_errors[:3]),
                "该文件内容不可信，视为不可用；相关结论一律 UNVERIFIABLE",
            )
            case.present[key] = False
            case.items[key] = []
            summary["status"] = "unusable"
            continue

        if data.get("case_id") != case.case_id:
            case.error(
                "schema_invalid", rel_path,
                f"case_id 与 manifest 不一致：{data.get('case_id')!r} != {case.case_id!r}",
            )

        items = data.get("items") or []
        case.files[key] = data
        case.items[key] = items
        case.present[key] = True
        summary["item_count"] = len(items)
        summary["loaded"] = True

        declared_count = spec.get("item_count")
        if declared_count is not None and declared_count != len(items):
            case.error(
                "item_count_mismatch", rel_path,
                f"manifest 声明 {declared_count} 条，实际 {len(items)} 条",
            )

        for code, target, message in ids_module.check_items(key, items):
            case.error(code, target, message)

        for item in items:
            if isinstance(item, dict) and item.get("output_truncated") is True:
                case.error(
                    "output_truncated", item.get("id", rel_path),
                    "工具输出在归档时被截断",
                    "依赖该输出的事实只能判 UNVERIFIABLE，禁止据此判疑似编造（R-EVD-10）",
                )

    # id 索引与引用完整性（在全部文件加载完成后统一检查）
    for key in INPUT_KEYS:
        for item in case.items.get(key, []):
            if isinstance(item, dict) and ids_module.is_valid_input_id(item.get("id")):
                case.ids.setdefault(item["id"], (key, item))

    for key in INPUT_KEYS:
        for code, target, message in ids_module.check_references(
            key, case.items.get(key, []), case.ids
        ):
            case.error(code, target, message)

    return case
