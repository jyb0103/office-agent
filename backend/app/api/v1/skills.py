"""技能接口：列表 + 启停（启停后运行时提示词立即重建）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from ..deps import ContainerDep
from .schemas import SkillListOut, SkillPatchIn, SkillPatchOut

router = APIRouter(tags=["skills"])


@router.get("/skills", response_model=SkillListOut, summary="已加载技能与启用状态")
async def list_skills(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "skills": container.skills.list_skills(),
        "prompt_chars": container.skills.prompt_chars(),
    }


@router.patch(
    "/skills/{skill_id}",
    response_model=SkillPatchOut,
    summary="启用/停用技能（立即影响运行时提示词与模板 enabled 状态）",
)
async def patch_skill(
    skill_id: str, body: SkillPatchIn, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = container.skills.set_enabled(skill_id, body.enabled)
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/prompt-packs",
    summary="内置提示词包（按需求自动匹配注入本轮 system prompt）",
)
async def list_prompt_packs(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "packs": container.prompt_packs.list_packs(),
        "max_per_run": 2,
    }
