#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""schema_check.py — 轻量 schema 校验器（C-09，替代 jsonschema）

本机没有 jsonschema 且不得联网安装，这里按 C-09 三条硬要求实现：
  ① 扫描 7 份 schema 实际用到的全部关键字并输出清单；
  ② 清单外 / 未实现的关键字一律报错拒跑，禁止静默跳过；
  ③ 自测：7 份 schema 附带示例必须全过；M1 负向变体中属 schema 层可拦的必须被拒。

用法：
  python schema_check.py --scan                       扫描关键字清单 + 支持性检查
  python schema_check.py --selftest                   自测（示例 + M1 负向变体 + 拒跑守卫）
  python schema_check.py --validate <实例> <schema>    校验单个实例
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "design" / "schema"
M1_JUDGEMENTS = ROOT / "tests" / "m1-negative" / "judgements"

# ---------------------------------------------------------------- 关键字清单

# 已实现的关键字。扫描到清单外的关键字即拒跑，不做静默跳过。
SUPPORTED: dict[str, str] = {
    # 注释与元信息（不参与校验）
    "$schema": "元信息", "$id": "元信息", "title": "注释", "description": "注释",
    "examples": "注释", "default": "注释",
    # 结构
    "$defs": "定义集", "$ref": "本地引用", "type": "类型", "required": "必填",
    "properties": "属性集", "additionalProperties": "额外属性",
    "items": "数组元素", "enum": "枚举", "const": "常量", "pattern": "正则",
    # 数值与长度
    "minItems": "数组长度", "maxItems": "数组长度", "uniqueItems": "数组去重",
    "minimum": "数值下界", "maximum": "数值上界",
    "minLength": "字符串长度", "maxLength": "字符串长度",
    # 组合
    "allOf": "组合", "anyOf": "组合", "oneOf": "组合", "not": "组合",
    "if": "条件", "then": "条件", "else": "条件",
    # 格式（仅实现下列取值，其余取值同样拒跑）
    "format": "格式",
}

ANNOTATION_ONLY = {"$schema", "$id", "title", "description", "examples", "default"}
SCHEMA_VALUE_KEYS = {"items", "additionalProperties", "if", "then", "else", "not"}
SCHEMA_ARRAY_KEYS = {"allOf", "anyOf", "oneOf"}
SCHEMA_MAP_KEYS = {"properties", "$defs", "patternProperties"}

FORMAT_IMPLEMENTED = {
    "date-time": re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?"
                            r"(Z|[+-]\d{2}:?\d{2})?$"),
    "date": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
}

TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
}


class UnsupportedSchema(Exception):
    """schema 用到了清单外或未实现的关键字 —— 拒跑。"""


# ---------------------------------------------------------------- 扫描

def scan_keywords(schema, path: str = "$") -> dict[str, int]:
    """遍历 schema 对象层，收集实际用到的关键字（属性名不算关键字）。"""
    found: dict[str, int] = {}
    if isinstance(schema, bool) or not isinstance(schema, dict):
        return found
    for key, value in schema.items():
        found[key] = found.get(key, 0) + 1
        if key in SCHEMA_MAP_KEYS and isinstance(value, dict):
            for name, sub in value.items():
                for sub_key, count in scan_keywords(sub, f"{path}.{key}.{name}").items():
                    found[sub_key] = found.get(sub_key, 0) + count
        elif key in SCHEMA_ARRAY_KEYS and isinstance(value, list):
            for index, sub in enumerate(value):
                for sub_key, count in scan_keywords(sub, f"{path}.{key}[{index}]").items():
                    found[sub_key] = found.get(sub_key, 0) + count
        elif key in SCHEMA_VALUE_KEYS:
            if isinstance(value, dict):
                for sub_key, count in scan_keywords(value, f"{path}.{key}").items():
                    found[sub_key] = found.get(sub_key, 0) + count
    return found


def check_supported(keywords: dict[str, int], source: str) -> None:
    unsupported = sorted(set(keywords) - set(SUPPORTED))
    if unsupported:
        raise UnsupportedSchema(
            f"{source}: 用到未实现的关键字 {unsupported}，按 C-09 拒跑（禁止静默跳过）。"
            f"已实现关键字：{sorted(SUPPORTED)}"
        )


# ---------------------------------------------------------------- 校验

def _json_equal(left, right) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, dict) and isinstance(right, dict):
        if set(left) != set(right):
            return False
        return all(_json_equal(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return type(left) is type(right) and left == right


def _resolve_ref(ref: str, root: dict):
    if not ref.startswith("#"):
        raise UnsupportedSchema(f"仅支持本地引用（# 开头），实际为：{ref}")
    node = root
    for token in ref[1:].split("/"):
        if not token:
            continue
        token = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or token not in node:
            raise UnsupportedSchema(f"引用无法解析：{ref}")
        node = node[token]
    return node


def _type_ok(value, expected: str) -> bool:
    checker = TYPE_CHECKS.get(expected)
    if checker is None:
        raise UnsupportedSchema(f"未实现的 type 取值：{expected}")
    return checker(value)


def validate(instance, schema, root: dict | None = None, path: str = "$") -> list[str]:
    """返回错误列表；空列表表示通过。遇到未实现关键字抛 UnsupportedSchema。"""
    if root is None:
        root = schema if isinstance(schema, dict) else {}
    if isinstance(schema, bool):
        return [] if schema else [f"{path}: 不允许任何值（schema 为 false）"]
    if not isinstance(schema, dict):
        raise UnsupportedSchema(f"{path}: schema 必须是对象或布尔值")

    unknown = sorted(set(schema) - set(SUPPORTED))
    if unknown:
        raise UnsupportedSchema(f"{path}: 未实现的关键字 {unknown}")

    errors: list[str] = []

    if "$ref" in schema:
        target = _resolve_ref(schema["$ref"], root)
        errors.extend(validate(instance, target, root, path))

    if "type" in schema:
        expected = schema["type"]
        options = expected if isinstance(expected, list) else [expected]
        if not any(_type_ok(instance, item) for item in options):
            errors.append(f"{path}: 类型应为 {expected}，实际为 {type(instance).__name__}")

    if "enum" in schema and not any(_json_equal(instance, item) for item in schema["enum"]):
        errors.append(f"{path}: 取值 {instance!r} 不在枚举 {schema['enum']} 内")
    if "const" in schema and not _json_equal(instance, schema["const"]):
        errors.append(f"{path}: 取值 {instance!r} 应为常量 {schema['const']!r}")

    if "pattern" in schema and isinstance(instance, str):
        if not re.search(schema["pattern"], instance):
            errors.append(f"{path}: {instance!r} 不匹配 pattern {schema['pattern']!r}")

    if "format" in schema and isinstance(instance, str):
        name = schema["format"]
        regex = FORMAT_IMPLEMENTED.get(name)
        if regex is None:
            raise UnsupportedSchema(f"{path}: 未实现的 format 取值：{name}")
        if not regex.match(instance):
            errors.append(f"{path}: {instance!r} 不符合 format {name}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: 字符串长度 {len(instance)} 小于 minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: 字符串长度 {len(instance)} 大于 maxLength {schema['maxLength']}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} 小于 minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} 大于 maximum {schema['maximum']}")

    if isinstance(instance, dict):
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: 缺少必填字段 {name}")
        properties = schema.get("properties", {})
        for name, value in instance.items():
            if name in properties:
                errors.extend(validate(value, properties[name], root, f"{path}.{name}"))
            elif "additionalProperties" in schema:
                extra = schema["additionalProperties"]
                if extra is False:
                    errors.append(f"{path}: 不允许额外字段 {name}")
                elif isinstance(extra, dict):
                    errors.extend(validate(value, extra, root, f"{path}.{name}"))

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: 数组长度 {len(instance)} 小于 minItems {schema['minItems']}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: 数组长度 {len(instance)} 大于 maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            for i in range(len(instance)):
                for j in range(i + 1, len(instance)):
                    if _json_equal(instance[i], instance[j]):
                        errors.append(f"{path}: 数组元素 {i} 与 {j} 重复（uniqueItems）")
        if "items" in schema:
            for index, item in enumerate(instance):
                errors.extend(validate(item, schema["items"], root, f"{path}[{index}]"))

    for sub in schema.get("allOf", []):
        errors.extend(validate(instance, sub, root, path))

    if "anyOf" in schema:
        if not any(not validate(instance, sub, root, path) for sub in schema["anyOf"]):
            errors.append(f"{path}: 不满足 anyOf 中的任一分支")

    if "oneOf" in schema:
        matched = sum(1 for sub in schema["oneOf"] if not validate(instance, sub, root, path))
        if matched != 1:
            errors.append(f"{path}: oneOf 应恰好命中 1 个分支，实际命中 {matched} 个")

    if "not" in schema and not validate(instance, schema["not"], root, path):
        errors.append(f"{path}: 命中了 not 禁止的形态")

    if "if" in schema:
        if not validate(instance, schema["if"], root, path):
            if "then" in schema:
                errors.extend(validate(instance, schema["then"], root, path))
        elif "else" in schema:
            errors.extend(validate(instance, schema["else"], root, path))

    return errors


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def schema_files() -> list[Path]:
    return sorted(SCHEMA_DIR.glob("*.schema.json"))


# ---------------------------------------------------------------- 命令

def cmd_scan() -> int:
    totals: dict[str, int] = {}
    per_file: dict[str, dict[str, int]] = {}
    for path in schema_files():
        keywords = scan_keywords(load_json(path))
        per_file[path.name] = keywords
        for key, count in keywords.items():
            totals[key] = totals.get(key, 0) + count
    print(f"扫描 schema 文件数：{len(schema_files())}")
    print("实际用到的关键字清单（按字母序，次数为跨文件累计）：")
    for key in sorted(totals):
        print(f"  {key:<24} {totals[key]:>3}  [{SUPPORTED.get(key, '未实现')}]")
    print(f"关键字总数：{len(totals)}")
    unsupported = sorted(set(totals) - set(SUPPORTED))
    if unsupported:
        print(f"发现未实现关键字：{unsupported} —— 拒跑")
        return 1
    print(f"支持性检查：全部 {len(totals)} 个关键字均已实现")
    return 0


def cmd_selftest() -> int:
    failures: list[str] = []
    print("== 自测一：7 份 schema 附带示例必须全过 ==")
    for path in schema_files():
        schema = load_json(path)
        examples = schema.get("examples") or []
        if not examples:
            failures.append(f"{path.name}: 缺少 examples，无法自测")
            print(f"FAIL  {path.name}: 无示例")
            continue
        for index, example in enumerate(examples):
            errors = validate(example, schema)
            if errors:
                failures.append(f"{path.name} 示例[{index}]：{errors[0]}")
                print(f"FAIL  {path.name} 示例[{index}]：{errors[0]}")
            else:
                print(f"OK    {path.name} 示例[{index}]")

    print("== 自测二：M1 负向变体中属 schema 层可拦的必须被拒 ==")
    judgement_schema = load_json(SCHEMA_DIR / "judgement.schema.json")
    for path in sorted(M1_JUDGEMENTS.glob("*.json")):
        try:
            errors = validate(load_json(path), judgement_schema)
        except UnsupportedSchema as exc:
            failures.append(f"{path.name}: 校验器自身拒跑：{exc}")
            print(f"FAIL  {path.name}: {exc}")
            continue
        if errors:
            print(f"REJECT {path.name}: {errors[0]}")
        else:
            print(f"PASS  {path.name}")

    print("== 自测三：清单外关键字必须拒跑 ==")
    probe = {"type": "object", "dependentRequired": {"a": ["b"]}}
    try:
        validate({}, probe)
    except UnsupportedSchema as exc:
        print(f"OK    拒跑生效：{str(exc)[:60]}…")
    else:
        failures.append("未实现关键字未被拒跑")
        print("FAIL  未实现关键字未被拒跑")

    if failures:
        print(f"自测失败：{len(failures)} 项")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("自测全部通过")
    return 0


def cmd_validate(instance_path: Path, schema_path: Path) -> int:
    schema = load_json(schema_path)
    instance = load_json(instance_path)
    try:
        errors = validate(instance, schema)
    except UnsupportedSchema as exc:
        print(f"REJECT（schema 不受支持）{exc}")
        return 2
    if errors:
        for item in errors:
            print(f"REJECT  {item}")
        print(f"结果：拒绝（{len(errors)} 项违规）")
        return 1
    print(f"结果：通过（{instance_path.name} 符合 {schema_path.name}）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="轻量 schema 校验器（C-09）")
    parser.add_argument("--scan", action="store_true", help="扫描关键字清单")
    parser.add_argument("--selftest", action="store_true", help="运行自测")
    parser.add_argument("--validate", nargs=2, metavar=("INSTANCE", "SCHEMA"),
                        help="校验单个实例")
    args = parser.parse_args()
    if args.scan:
        return cmd_scan()
    if args.selftest:
        return cmd_selftest()
    if args.validate:
        return cmd_validate(Path(args.validate[0]), Path(args.validate[1]))
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
