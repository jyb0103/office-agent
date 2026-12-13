"""工具参数按 schema 收敛：模型给错类型时先无损纠正。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.core.tool_args import coerce_arguments, missing_required  # noqa: E402


SCHEMA = {
    "type": "object",
    "properties": {
        "top_k": {"type": "integer"},
        "enabled": {"type": "boolean"},
        "names": {"type": "array", "items": {"type": "string"}},
        "note": {"type": "string"},
    },
    "required": ["top_k"],
}


def test_coerces_string_numbers_and_booleans() -> None:
    args = coerce_arguments(SCHEMA, {"top_k": "5", "enabled": "true"})
    assert args["top_k"] == 5
    assert args["enabled"] is True


def test_coerces_json_string_array_and_scalar_to_string() -> None:
    args = coerce_arguments(SCHEMA, {"names": '["a.docx", "b.docx"]', "note": 12})
    assert args["names"] == ["a.docx", "b.docx"]
    assert args["note"] == "12"


def test_leaves_unparseable_values_untouched() -> None:
    args = coerce_arguments(SCHEMA, {"top_k": "五"})
    assert args["top_k"] == "五"


def test_missing_required() -> None:
    assert missing_required(SCHEMA, {}) == ["top_k"]
    assert missing_required(SCHEMA, {"top_k": 3}) == []
