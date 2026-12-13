"""工具参数 JSON 修复：只修结构，不猜语义。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.core.json_repair import repair_json_object  # noqa: E402


def test_repairs_truncated_object() -> None:
    parsed, note = repair_json_object('{"script": "print(1)"')
    assert parsed == {"script": "print(1)"}
    assert "括号" in note


def test_repairs_code_fence_and_tail_text() -> None:
    raw = '```json\n{"top_k": 5}\n```\n以上是参数'
    parsed, _ = repair_json_object(raw)
    assert parsed == {"top_k": 5}


def test_repairs_trailing_comma() -> None:
    parsed, note = repair_json_object('{"files": ["a.docx",],}')
    assert parsed == {"files": ["a.docx"]}
    assert "尾逗号" in note


def test_does_not_invent_from_garbage() -> None:
    parsed, reason = repair_json_object("{not json")
    assert parsed is None
    assert "键值对" in reason


def test_rejects_non_object() -> None:
    parsed, _ = repair_json_object('["a", "b"]')
    assert parsed is None


# ------------------------------------------------ 2026-12-12：真实链路上撞到的两类


def test_escapes_bare_newline_inside_string() -> None:
    """模型写长中文参数时会在字符串里按回车，JSON 不允许裸换行。

    这是 `finish_reason=tool_calls`（模型自己写完，不是被预算切断）那类坏参数
    最常见的成因。旧版把控制字符直接删掉、正则还特意放过 `\\n`，等于一直没修。
    转义优先于删除：删了会让两行粘成一行，语义丢了但解析成功，比报错更坏。
    """
    raw = '{"todos": ["写 Root.tsx：四幕分镜 + 底部固定中文字幕\n配乐（进行中）"]}'
    parsed, note = repair_json_object(raw)
    assert parsed is not None
    assert "\n" in parsed["todos"][0]  # 换行保住了，不是被删掉
    assert "控制字符" in note


def test_escapes_tab_inside_string() -> None:
    parsed, _ = repair_json_object('{"body": "第一段\t第二段"}')
    assert parsed == {"body": "第一段\t第二段"}


def test_keeps_newlines_between_tokens() -> None:
    """结构里的换行是合法的，不许转义——转了会变成字符串里的 `\\n` 字面量。"""
    parsed, note = repair_json_object('{\n  "todos": ["a", "b"]\n}')
    assert parsed == {"todos": ["a", "b"]}
    assert note == "无需修复"


def test_drops_last_truncated_array_item() -> None:
    """预算把数组最后一条从中间切断时，丢掉那条、留下前面的完整项。

    比整份参数作废强；而且丢掉的一定是没写完的那项，留下来的每条都是模型
    自己写完整的，不算造数据。
    """
    raw = '{"todos": ["写 Root.tsx（进行中）", "渲 2 张静帧（第 300'
    parsed, _ = repair_json_object(raw)
    assert parsed is not None
    assert parsed["todos"][0] == "写 Root.tsx（进行中）"


def test_drops_last_truncated_object_item() -> None:
    parsed, _ = repair_json_object(
        '{"todos": [{"content":"写 Root.tsx","status":"in_progress"},{"content":"渲静帧（第 300'
    )
    assert parsed is not None
    items = parsed["todos"]
    assert items[0]["content"] == "写 Root.tsx"
    assert items[0]["status"] == "in_progress"
