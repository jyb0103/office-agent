"""`todo.write` 的入参容错。

2026-12-12 真实链路里唯一一次 `bad_format` 就出在这个工具上：模型自己发明了
`task` / `描述` 字段，JSON 中途坏掉，整个 run 作废、0.155 元白花。根因是
`build_schema` 只从签名推类型，`list[dict]` 生成 `{"type":"array","items":
{"type":"object"}}`——一个字段名都没告诉它。

改成 `list[str]` 之后模型只需输出字符串数组；同时保留对对象形态的容忍，
因为模型有时候不看 schema。下面几条钉住这两种情况。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.tools.builtin.todo import _normalize  # noqa: E402


def test_string_form_reads_status_from_tail() -> None:
    got = _normalize(["写 Root.tsx（进行中）", "渲静帧", "出片（已完成）"])
    assert [item["status"] for item in got] == ["in_progress", "pending", "completed"]
    assert got[0]["content"] == "写 Root.tsx"


def test_string_form_accepts_english_status() -> None:
    got = _normalize(["write Root.tsx (in_progress)", "render (done)"])
    assert [item["status"] for item in got] == ["in_progress", "completed"]


def test_string_form_keeps_parenthesis_that_is_not_a_status() -> None:
    got = _normalize(["写报告（第二版）"])
    assert got[0]["content"] == "写报告（第二版）"
    assert got[0]["status"] == "pending"


def test_object_form_tolerates_invented_keys() -> None:
    """模型不看 schema 时会写 `task` / `描述`——这里都要认，别把一条丢掉。"""
    got = _normalize([{"task": "写 Root.tsx", "描述": "写完单个文件", "status": "进行中"}])
    assert len(got) == 1
    assert got[0]["content"] == "写 Root.tsx"
    assert got[0]["status"] == "in_progress"


def test_object_form_with_content_key_still_works() -> None:
    got = _normalize([{"content": "渲静帧", "status": "pending"}])
    assert got == [{"id": "t1", "content": "渲静帧", "status": "pending"}]


def test_wrapped_object_is_unwrapped() -> None:
    got = _normalize({"todos": ["a（进行中）", "b"]})
    assert [item["content"] for item in got] == ["a", "b"]


def test_unknown_status_falls_back_to_pending() -> None:
    got = _normalize([{"content": "x", "status": "瞎写的"}])
    assert got[0]["status"] == "pending"


def test_empty_input_is_not_an_error() -> None:
    assert _normalize([]) == []
    assert _normalize(None) == []
