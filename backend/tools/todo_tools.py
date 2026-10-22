"""待办工具：todo.write / todo.list（演示计划能力，低风险）。

主流程的 plan.updated 事件同样读写 ctx.todos，保证"模型计划"与"事件计划"一致。
"""

from __future__ import annotations

from .registry import ToolContext, tool

_VALID_STATUS = {"pending", "in_progress", "completed", "cancelled"}


@tool("todo.write", "写入/更新任务计划（todos），返回完整计划列表", risk="low")
def write_todos(ctx: ToolContext, todos: list[dict]) -> dict:
    normalized: list[dict] = []
    for i, item in enumerate(todos or []):
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        status = str(item.get("status", "pending"))
        if status not in _VALID_STATUS:
            status = "pending"
        normalized.append(
            {
                "id": str(item.get("id") or f"t{i + 1}"),
                "content": content,
                "status": status,
            }
        )
    if not normalized:
        return {"todos": ctx.todos, "ok": False, "_summary": "计划为空，已忽略"}
    ctx.todos = normalized
    return {
        "todos": ctx.todos,
        "count": len(ctx.todos),
        "_summary": f"计划已更新（{len(ctx.todos)} 条）",
    }


@tool("todo.list", "读取当前任务计划（todos）", risk="low")
def list_todos(ctx: ToolContext) -> dict:
    done = sum(1 for t in ctx.todos if t.get("status") == "completed")
    return {
        "todos": ctx.todos,
        "count": len(ctx.todos),
        "_summary": f"当前计划 {len(ctx.todos)} 条，已完成 {done} 条",
    }
