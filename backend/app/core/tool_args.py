"""工具参数的轻量规范化：按 schema 做类型收敛，并报告缺参。

模型偶尔会把 `top_k` 写成 `"5"`、把 `files` 写成 JSON 字符串、把布尔写成
`"true"`。以前这些都会被原样传给 handler，然后在很里面炸出一个看不懂的
TypeError。这里只做三件事：能无损转的转、转不了的保留、必填缺失的报出来。
"""

from __future__ import annotations

import json
from typing import Any

__all__ = ["coerce_arguments", "missing_required"]


def _coerce_value(value: Any, schema: dict[str, Any]) -> Any:
    kind = str(schema.get("type") or "")
    if value is None:
        return value
    if kind == "integer" and isinstance(value, str):
        text = value.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
        return value
    if kind == "number" and isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return value
    if kind == "boolean" and isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "1"):
            return True
        if lowered in ("false", "no", "0"):
            return False
        return value
    if kind == "array" and isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                return value
            return parsed if isinstance(parsed, list) else value
        return value
    if kind == "object" and isinstance(value, str):
        text = value.strip()
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                return value
            return parsed if isinstance(parsed, dict) else value
    if kind == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


def coerce_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """按 properties 的类型收敛参数；schema 没声明的字段原样保留。"""
    properties = (schema or {}).get("properties") or {}
    if not properties:
        return dict(arguments or {})
    return {
        key: _coerce_value(value, properties[key]) if key in properties else value
        for key, value in (arguments or {}).items()
    }


def missing_required(schema: dict[str, Any], arguments: dict[str, Any]) -> list[str]:
    required = (schema or {}).get("required") or []
    return [key for key in required if key not in (arguments or {}) or arguments[key] is None]
