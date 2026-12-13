"""待办工具：todo.write / todo.list（演示计划能力，低风险）。

## 为什么入参是字符串数组而不是对象数组

2026-12-12 真实链路里唯一一次 `bad_format` 就出在这里：模型给 `todo.write`
写参数时自己发明了字段（`task` + `描述`），JSON 也在中途坏掉，结果**整个
run 作废、0.155 元白花**。根因不是模型手抖，是这套 `build_schema` 只从签名
推类型，`list[dict]` 只能生成 `{"type":"array","items":{"type":"object"}}`——
**一个字段名都没告诉它**，它只能猜。

改成 `list[str]` 后，模型只需输出 `["写 Root.tsx（进行中）", "渲静帧"]`：
嵌套少两层、没有字段名要猜，写坏的概率随之下降。状态写在括号里，
由这里解析成 `pending / in_progress / completed / cancelled`。

同时保留对对象数组的容忍——模型有时候不看 schema，还是按 `{content, status}`
写，甚至把 `content` 写成 `task` / `title` / `描述`。这些都能读，宁可这里多认
几个键，也不要让一次误写把整轮工作废掉。
"""

from __future__ import annotations

import re
from typing import Any

from ..spec import ToolContext, tool

_VALID_STATUS = {"pending", "in_progress", "completed", "cancelled"}

#: 中英文状态词 → 内部状态。模型写「进行中」比写 `in_progress` 顺手得多。
_STATUS_WORDS: dict[str, str] = {
    "待办": "pending",
    "未开始": "pending",
    "pending": "pending",
    "todo": "pending",
    "进行中": "in_progress",
    "在做": "in_progress",
    "进行": "in_progress",
    "in_progress": "in_progress",
    "doing": "in_progress",
    "已完成": "completed",
    "完成": "completed",
    "已完成": "completed",
    "completed": "completed",
    "done": "completed",
    "已取消": "cancelled",
    "取消": "cancelled",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}

#: 行尾括号里的状态：`（进行中）` / `(done)` / `【已完成】` / `[x]`
#: 上限给到 16 字符：`in_progress` 就有 11 个，卡 8 会把这个词漏掉。
_STATUS_TAIL = re.compile(r"[（(\[【]\s*([^）)\]】]{1,16})\s*[）)\]】]\s*$")

#: 对象形态里可能承载正文的键。模型发明字段是常事，多认几个不吃亏。
_TEXT_KEYS = ("content", "task", "title", "text", "描述", "名称", "name")


def _status_of(word: str) -> str:
    key = (word or "").strip()
    return _STATUS_WORDS.get(key) or _STATUS_WORDS.get(key.lower()) or ""


def _split_tail(text: str) -> tuple[str, str]:
    """`写 Root.tsx（进行中）` → (`写 Root.tsx`, `in_progress`)。认不出就按待办。"""
    match = _STATUS_TAIL.search(text)
    if not match:
        return text.strip(), "pending"
    status = _status_of(match.group(1))
    if not status:
        # 括号里不是状态词（「写报告（第二版）」），整串都算正文
        return text.strip(), "pending"
    return text[: match.start()].strip(), status


def _read_item(item: Any) -> tuple[str, str]:
    """一条待办 → (正文, 状态)。字符串和对象两种写法都收。"""
    if isinstance(item, str):
        return _split_tail(item)
    if isinstance(item, dict):
        text = ""
        for key in _TEXT_KEYS:
            value = str(item.get(key) or "").strip()
            if value:
                text = value
                break
        if not text:
            # 一个键都对不上：取第一个非空字符串值，总比丢掉这条强
            for value in item.values():
                if isinstance(value, str) and value.strip():
                    text = value.strip()
                    break
        status = _status_of(str(item.get("status") or ""))
        if not status:
            # 对象形态也可能只在正文尾巴上标状态
            text, status = _split_tail(text)
        return text, status or "pending"
    return str(item or "").strip(), "pending"


def _normalize(todos: Any) -> list[dict[str, Any]]:
    if isinstance(todos, dict):
        # 模型有时包一层 `{"todos": [...]}`
        todos = todos.get("todos") or todos.get("items") or []
    if isinstance(todos, str):
        todos = [line for line in todos.splitlines() if line.strip()]
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(list(todos or [])[:20]):
        content, status = _read_item(item)
        if not content:
            continue
        if status not in _VALID_STATUS:
            status = "pending"
        normalized.append({"id": f"t{index + 1}", "content": content, "status": status})
    return normalized


@tool(
    "todo.write",
    "写入/更新任务计划，返回完整计划列表。todos 传**字符串数组**，一条一项，"
    "状态写在行尾括号里：`[\"写 Root.tsx（进行中）\", \"渲静帧（待办）\", \"出片（已完成）\"]`。"
    "状态词可用 待办 / 进行中 / 已完成 / 已取消，不写默认待办。"
    "最多 20 条、每条一句话，**不要写成对象数组**。",
    risk="low",
)
def write_todos(ctx: ToolContext, todos: list[str]) -> dict[str, Any]:
    normalized = _normalize(todos)
    if not normalized:
        # 空计划是合法输入（真实模型常先传空 todo），不触发红色失败卡
        return {"todos": ctx.todos, "ok": True, "_summary": "计划为空，已忽略"}
    ctx.todos = normalized
    return {
        "todos": ctx.todos,
        "count": len(ctx.todos),
        "_summary": f"计划已更新（{len(ctx.todos)} 条）",
    }


@tool("todo.list", "读取当前任务计划（todos）", risk="low")
def list_todos(ctx: ToolContext) -> dict[str, Any]:
    done = sum(1 for item in ctx.todos if item.get("status") == "completed")
    return {
        "todos": ctx.todos,
        "count": len(ctx.todos),
        "_summary": f"当前计划 {len(ctx.todos)} 条，已完成 {done} 条",
    }
