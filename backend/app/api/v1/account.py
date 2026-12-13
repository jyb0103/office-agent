"""账号资料接口：给左栏底部身份卡用（读资料 / 改名 / 退出）。

登录页还没有，`auth_mode=local` 时「退出」是安全的空操作；接口形状按将来的
账号体系定好，接登录页时只换 `AccountService` 的实现，前端不用改。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from ..deps import ContainerDep
from .schemas import AccountLogoutOut, AccountProfileOut, AccountRenameIn

router = APIRouter(tags=["account"])


@router.get("/account/me", response_model=AccountProfileOut, summary="当前用户资料")
async def get_account(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {"trace_id": request.state.trace_id, **container.account.profile()}


@router.patch("/account/profile", response_model=AccountProfileOut, summary="修改显示名")
async def rename_account(
    body: AccountRenameIn, request: Request, container: ContainerDep
) -> dict[str, Any]:
    profile = container.account.rename(body.display_name)
    return {"trace_id": request.state.trace_id, **profile}


@router.post("/account/logout", response_model=AccountLogoutOut, summary="退出登录")
async def logout(request: Request, container: ContainerDep) -> dict[str, Any]:
    result = container.account.sign_out()
    return {"trace_id": request.state.trace_id, **result}
