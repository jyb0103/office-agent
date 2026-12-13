"""扩展点接口：工具（含启停）/ 子智能体（技能见 skills.py，模板见 templates.py）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from ..deps import ContainerDep
from .schemas import SubagentListOut, ToolListOut, ToolPatchIn, ToolPatchOut

router = APIRouter(tags=["extensions"])


@router.get("/tools", response_model=ToolListOut, summary="已注册工具（含 JSON Schema 与启用状态）")
async def list_tools(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {"trace_id": request.state.trace_id, "tools": container.tools.list_tools()}


@router.patch(
    "/tools/{tool_name}",
    response_model=ToolPatchOut,
    summary="启用 / 停用单个工具（插件开关按组调它）",
)
async def patch_tool(
    tool_name: str,
    payload: ToolPatchIn,
    request: Request,
    container: ContainerDep,
) -> dict[str, Any]:
    result = container.tools.set_enabled(tool_name, payload.enabled)
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/subagents", response_model=SubagentListOut, summary="已注册子智能体（1 实现 + 2 占位）"
)
async def list_subagents(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "subagents": container.runtime.subagent_list(),
    }
