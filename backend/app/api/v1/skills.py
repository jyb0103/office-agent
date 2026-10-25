"""技能接口：列表 + 启停（启停后运行时提示词立即重建）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Request, UploadFile, status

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


@router.post(
    "/skills/import",
    status_code=status.HTTP_201_CREATED,
    summary="导入技能（上传一个 SKILL.md，导入后立即出现在技能列表里）",
    responses={409: {"description": "已有同名技能"}, 400: {"description": "文件为空或非 UTF-8"}},
)
async def import_skill(
    request: Request, container: ContainerDep, file: UploadFile = File(...)
) -> dict[str, Any]:
    data = await file.read()
    result = container.skills.import_skill(file.filename or "SKILL.md", data)
    return {"trace_id": request.state.trace_id, **result}


@router.delete(
    "/skills/{skill_id}",
    summary="删除技能（目录挪进 app/skills/.trash，可人工捞回）",
)
async def delete_skill(skill_id: str, request: Request, container: ContainerDep) -> dict[str, Any]:
    result = container.skills.delete_skill(skill_id)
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
