"""MCP 工具桥：把外部 MCP 服务器的工具接进 Agent 的调用面。

设计取舍：
- 不把每个 MCP 工具动态注册成独立函数，而是用 `mcp.tools` / `mcp.call`
  两个桥接工具。原因是一个服务器可能挂几十个工具，全注册进 OpenAI tools
  会挤爆上下文；桥接后模型先看清单、再按名字调用，和 skill.route 是同一套
  「先索引后展开」的思路。
- `mcp.call` 默认按高危处理：外部工具能做什么，本系统无法预先保证。只有
  调用方显式声明 `read_only=True` 时才按只读放行——这个声明也写进结果，
  出了事能追到是哪一次调用。
"""

from __future__ import annotations

from typing import Any

from ...core.utils import now_iso
from ...mcp import McpClient, McpError, load_server_configs
from ..spec import EFFECT_DESTRUCTIVE, EFFECT_READ, ToolContext, tool


def _configs(ctx: ToolContext) -> dict[str, Any]:
    return {item.name: item for item in load_server_configs(ctx.settings)}


def _call_effect(args: dict[str, Any]) -> str:
    return EFFECT_READ if bool(args.get("read_only")) else EFFECT_DESTRUCTIVE


@tool(
    "mcp.servers",
    "列出已配置的 MCP 服务器（名称、命令、超时）。只看配置，不启动进程",
    risk="low",
)
def mcp_servers(ctx: ToolContext) -> dict[str, Any]:
    configs = _configs(ctx)
    return {
        "ok": True,
        "enabled": bool(configs),
        "servers": [item.to_dict() for item in configs.values()],
        "_summary": f"已配置 {len(configs)} 个 MCP 服务器" if configs else "未配置 MCP 服务器",
    }


@tool(
    "mcp.tools",
    "连接一个 MCP 服务器并列出它提供的工具（名称、说明、参数 schema）。"
    "要用外部工具前先看这张清单",
    risk="low",
)
def mcp_tools(ctx: ToolContext, server: str) -> dict[str, Any]:
    configs = _configs(ctx)
    config = configs.get(str(server or "").strip().lower())
    if config is None:
        return {
            "ok": False,
            "error": f"没有这个 MCP 服务器：{server}",
            "available": sorted(configs),
        }
    try:
        with McpClient(config) as client:
            tools = client.list_tools()
    except McpError as exc:
        return {"ok": False, "error": str(exc), "server": config.name}
    summary = [
        {
            "name": str(item.get("name") or ""),
            "description": str(item.get("description") or "")[:200],
            "input_schema": item.get("inputSchema") or item.get("input_schema") or {},
        }
        for item in tools
        if item.get("name")
    ]
    return {
        "ok": True,
        "server": config.name,
        "total": len(summary),
        "tools": summary,
        "_summary": f"{config.name} 提供 {len(summary)} 个工具",
    }


@tool(
    "mcp.call",
    "调用一个 MCP 服务器上的工具。先用 mcp.tools 查清名字与参数；"
    "只读查询请显式传 read_only=true，会改动外部状态的调用按高危处理",
    risk="high",
    effect=_call_effect,
)
def mcp_call(
    ctx: ToolContext,
    server: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    read_only: bool = False,
) -> dict[str, Any]:
    configs = _configs(ctx)
    config = configs.get(str(server or "").strip().lower())
    if config is None:
        return {
            "ok": False,
            "error": f"没有这个 MCP 服务器：{server}",
            "available": sorted(configs),
        }
    name = str(tool_name or "").strip()
    if not name:
        return {"ok": False, "error": "缺少 tool_name"}
    try:
        with McpClient(config) as client:
            result = client.call_tool(name, dict(arguments or {}))
    except McpError as exc:
        return {"ok": False, "error": str(exc), "server": config.name, "tool": name}

    content = result.get("content") if isinstance(result, dict) else None
    text_parts: list[str] = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text_parts.append(str(item.get("text") or ""))
    return {
        "ok": not bool(result.get("isError")) if isinstance(result, dict) else True,
        "server": config.name,
        "tool": name,
        "read_only": bool(read_only),
        "content": content,
        "text": "\n".join(text_parts)[:4000],
        "structured": result.get("structuredContent") if isinstance(result, dict) else None,
        "at": now_iso(),
        "_summary": f"已调用 {config.name}.{name}",
    }
