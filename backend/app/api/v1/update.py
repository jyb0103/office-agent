"""检查更新接口：比对「页面当前跑的构建」与「服务端 dist 的构建」。

前端每 10 分钟（以及窗口重新获得焦点时）带自己的 build 号来问一次，
拿到 `has_update=true` 就提示刷新——本机部署换了构建以后，已经打开的页面
不会一直挂在旧 JS 上。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from ..deps import ContainerDep
from .schemas import UpdateCheckOut

router = APIRouter(tags=["update"])


@router.get("/update/check", response_model=UpdateCheckOut, summary="检查前端是否有新构建")
async def check_update(
    request: Request,
    container: ContainerDep,
    current_build: str = Query(
        default="",
        max_length=64,
        description="页面当前加载的构建号（assets/index-<hash>.js 里的 hash）；开发态可留空",
    ),
) -> dict[str, Any]:
    return {"trace_id": request.state.trace_id, **container.updates.check(current_build)}
