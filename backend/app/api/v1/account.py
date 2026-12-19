"""账号资料接口：给左栏底部身份卡用（读资料 / 改名 / 退出）。

登录页还没有，`auth_mode=local` 时「退出」是安全的空操作；接口形状按将来的
账号体系定好，接登录页时只换 `AccountService` 的实现，前端不用改。
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request, Response

from ..deps import ContainerDep
from .schemas import AccountLogoutOut, AccountProfileOut, AccountRenameIn

router = APIRouter(tags=["account"])


@router.get("/account/me", response_model=AccountProfileOut, summary="当前用户资料")
async def get_account(request: Request, container: ContainerDep) -> dict[str, Any]:
    profile = container.account.profile()
    if container.settings.auth_required:
        profile["auth_mode"] = "account"
        profile["signed_in"] = bool(getattr(request.state, "auth_user_id", ""))
    return {"trace_id": request.state.trace_id, **profile}


@router.patch("/account/profile", response_model=AccountProfileOut, summary="修改显示名")
def rename_account(
    body: AccountRenameIn, request: Request, container: ContainerDep
) -> dict[str, Any]:
    profile = container.account.rename(body.display_name)
    return {"trace_id": request.state.trace_id, **profile}


@router.post("/account/logout", response_model=AccountLogoutOut, summary="退出登录")
async def logout(request: Request, container: ContainerDep, response: Response) -> dict[str, Any]:
    settings = container.settings
    session_id = request.cookies.get(settings.auth_cookie_name, "")
    # 后端必须真正撤销会话；只删浏览器 Cookie 等于没退出。
    await asyncio.to_thread(container.auth.logout, session_id)
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        secure=bool(settings.auth_cookie_secure) and not settings.allow_insecure_auth,
        samesite=settings.auth_cookie_samesite,
    )
    result = {
        "ok": True,
        "auth_mode": "account" if settings.auth_required else "local",
        "signed_in": not settings.auth_required,
        "next": "/login" if settings.auth_required else "",
        "message": "已退出登录" if settings.auth_required else "本机工作区没有登录态，本地数据都保留着",
    }
    return {"trace_id": request.state.trace_id, **result}


@router.post("/account/logout-all", response_model=AccountLogoutOut, summary="退出全部设备")
async def logout_all(
    request: Request, container: ContainerDep, response: Response
) -> dict[str, Any]:
    """撤销当前账号的所有服务端会话（含当前会话）——怀疑账号泄露时一键踢掉全部设备。"""
    settings = container.settings
    user_id = str(getattr(request.state, "auth_user_id", "") or "")
    if settings.auth_required and user_id:
        await asyncio.to_thread(container.auth.logout_all, user_id)
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        secure=bool(settings.auth_cookie_secure) and not settings.allow_insecure_auth,
        samesite=settings.auth_cookie_samesite,
    )
    result = {
        "ok": True,
        "auth_mode": "account" if settings.auth_required else "local",
        "signed_in": not settings.auth_required,
        "next": "/login" if settings.auth_required else "",
        "message": "已退出全部设备，请重新登录" if settings.auth_required else "本机工作区没有登录态",
    }
    return {"trace_id": request.state.trace_id, **result}
