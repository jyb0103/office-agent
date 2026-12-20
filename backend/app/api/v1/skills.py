"""技能接口：列表 + 启停（启停后运行时提示词立即重建）。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, File, Request, UploadFile, status

from ...core.errors import AppError, ErrorCode
from ...services.skill_drafter import draft_skill as draft_skill_doc
from ..deps import ContainerDep
from .schemas import (
    SkillCatalogOut,
    SkillDetailOut,
    SkillDraftIn,
    SkillDraftOut,
    SkillGithubImportIn,
    SkillGithubImportOut,
    SkillInstallOut,
    SkillListOut,
    SkillPatchIn,
    SkillPatchOut,
)

router = APIRouter(tags=["skills"])


@router.get("/skills", response_model=SkillListOut, summary="已加载技能与启用状态")
def list_skills(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "skills": container.skills.list_skills(),
        "prompt_chars": container.skills.prompt_chars(),
    }


@router.get(
    "/skills/catalog",
    response_model=SkillCatalogOut,
    summary="技能库：可一键添加的内置技能（未添加的不进提示词）",
)
def list_skill_catalog(request: Request, container: ContainerDep) -> dict[str, Any]:
    items = container.skills.list_catalog()
    categories = list(dict.fromkeys(item["category"] for item in items if item["category"]))
    return {"trace_id": request.state.trace_id, "skills": items, "categories": categories}


@router.post(
    "/skills/catalog/{skill_id}/install",
    response_model=SkillInstallOut,
    status_code=status.HTTP_201_CREATED,
    summary="从技能库添加技能（复制到 app/skills 并默认启用）",
    responses={404: {"description": "技能库里没有这个技能"}, 409: {"description": "已经添加过"}},
)
def install_skill_from_catalog(
    skill_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = container.skills.install_from_catalog(skill_id)
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/skills/catalog/{slug}/detail",
    response_model=SkillDetailOut,
    summary="技能库条目详情（元信息 + 正文）",
    responses={404: {"description": "技能库里没有这个技能"}},
)
def skill_catalog_detail(
    slug: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    return {"trace_id": request.state.trace_id, **container.skills.catalog_detail(slug)}


@router.get(
    "/skills/{skill_id}/detail",
    response_model=SkillDetailOut,
    summary="已安装技能详情（元信息 + 正文）",
    responses={404: {"description": "技能不存在"}},
)
def skill_detail(
    skill_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    return {"trace_id": request.state.trace_id, **container.skills.skill_detail(skill_id)}


@router.get(
    "/skills/audit",
    summary="逐个技能过准入闸门：结构 / 调用条件 / 能力边界 / 验收标准 / 质量分",
)
def audit_skills(request: Request, container: ContainerDep) -> dict[str, Any]:
    reports = container.skills.audit_all()
    return {
        "trace_id": request.state.trace_id,
        "skills": reports,
        "summary": {
            "total": len(reports),
            "pass": sum(1 for item in reports if item["verdict"] == "pass"),
            "warn": sum(1 for item in reports if item["verdict"] == "warn"),
            "fail": sum(1 for item in reports if item["verdict"] == "fail"),
        },
    }


@router.patch(
    "/skills/{skill_id}",
    response_model=SkillPatchOut,
    summary="启用/停用技能（立即影响运行时提示词与模板 enabled 状态）",
)
def patch_skill(
    skill_id: str, body: SkillPatchIn, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = container.skills.set_enabled(skill_id, body.enabled)
    return {"trace_id": request.state.trace_id, **result}


@router.post(
    "/skills/draft",
    response_model=SkillDraftOut,
    summary="让当前模型把一句话需求写成一张技能便签（没模型时返回本地骨架）",
    responses={400: {"description": "没说清楚要什么"}},
)
async def draft_skill(
    body: SkillDraftIn, request: Request, container: ContainerDep
) -> dict[str, Any]:
    """「先让模型写一版，再让人改」比「从空白模板开始」容易得多。

    产物是一份合法的 SKILL.md，前端拿走后仍然走 /skills/import 落盘，
    所以这里不写任何文件，也不改任何运行期状态。
    """
    idea = body.idea.strip()
    if not idea:
        # "   " 能过 min_length=1，但对模型和本地骨架都是纯噪声：当场拒掉比生成垃圾好
        raise AppError(ErrorCode.BAD_REQUEST, "先用一句话说清这个技能要做什么")
    draft = await draft_skill_doc(
        container.runtime.router,
        container.settings,
        idea,
        taken={item["name"] for item in container.skills.list_skills()},
    )
    return {"trace_id": request.state.trace_id, **draft}


@router.post(
    "/skills/import",
    status_code=status.HTTP_201_CREATED,
    summary="导入技能（上传一个 SKILL.md，导入后立即出现在技能列表里）",
    responses={409: {"description": "已有同名技能"}, 400: {"description": "文件为空或非 UTF-8"}},
)
async def import_skill(
    request: Request, container: ContainerDep, file: UploadFile = File(...)
) -> dict[str, Any]:
    from ...services.skill_service import MAX_SKILL_BYTES

    declared = getattr(file, "size", None)
    if isinstance(declared, int) and declared > MAX_SKILL_BYTES:
        raise AppError(
            ErrorCode.BAD_REQUEST, f"技能文件超过 {MAX_SKILL_BYTES // 1024}KB 上限"
        )
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_SKILL_BYTES:
            raise AppError(
                ErrorCode.BAD_REQUEST, f"技能文件超过 {MAX_SKILL_BYTES // 1024}KB 上限"
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    # 读盘 + 解析 + 写盘都是同步的，放线程池跑：直接在这里调会把事件循环占住，
    # 同一时刻的 SSE 心跳与别的请求都得排队等这个 SKILL.md 落盘。
    result = await asyncio.to_thread(
        container.skills.import_skill, file.filename or "SKILL.md", data
    )
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/skills/trash",
    summary="技能回收站：被删除、仍可恢复的技能目录",
)
def list_skill_trash(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "skills": container.skills.list_skill_trash(),
    }


@router.post(
    "/skills/trash/{entry_id}/restore",
    summary="从技能回收站恢复（目标同名时拒绝覆盖）",
    responses={404: {"description": "回收站里没有该技能"}, 409: {"description": "同名技能已存在"}},
)
def restore_skill_trash(
    entry_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = container.skills.restore_skill_from_trash(entry_id)
    return {"trace_id": request.state.trace_id, **result}


@router.delete(
    "/skills/trash/{entry_id}",
    summary="彻底删除技能回收站条目（不可恢复）",
    responses={404: {"description": "回收站里没有该技能"}},
)
def purge_skill_trash(
    entry_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = container.skills.purge_skill_from_trash(entry_id)
    return {"trace_id": request.state.trace_id, **result}


@router.delete(
    "/skills/{skill_id}",
    summary="删除技能（目录挪进 app/skills/.trash，可人工捞回）",
)
def delete_skill(skill_id: str, request: Request, container: ContainerDep) -> dict[str, Any]:
    result = container.skills.delete_skill(skill_id)
    return {"trace_id": request.state.trace_id, **result}


@router.post(
    "/skills/github",
    response_model=SkillGithubImportOut,
    status_code=status.HTTP_201_CREATED,
    summary="从 GitHub 仓库导入开源技能（先过准入审查再落盘）",
    responses={
        400: {"description": "仓库地址不合法"},
        404: {"description": "仓库里没有 SKILL.md，或没有指定的技能"},
    },
)
def import_skill_from_github(
    body: SkillGithubImportIn, request: Request, container: ContainerDep
) -> dict[str, Any]:
    """把 GitHub 上的开源 Agent Skill 拉进来。

    技能正文会进运行时提示词，等于让外部作者的话对 agent 发号施令，
    所以**先审查后入库**：审查结论里带出具体意见（危险指令、越权话术、
    保留名、正文体量），由人决定要不要留。
    """
    result = container.skills.import_from_github(
        body.repo,
        skill=body.skill,
        target=body.target,
        install=body.install,
    )
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/prompt-packs",
    summary="内置提示词包（按需求自动匹配注入本轮 system prompt）",
)
def list_prompt_packs(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "packs": container.prompt_packs.list_packs(),
        "max_per_run": 2,
    }
