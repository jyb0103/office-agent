"""健康检查：返回版本/模式/模型/降级状态/引擎状态/扩展点摘要。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from ...agents.registry import engine_capabilities
from ..deps import ContainerDep
from .schemas import HealthOut

router = APIRouter(tags=["health"])


def _engine_state(container: ContainerDep) -> dict[str, Any]:
    """配置引擎 vs 实际生效引擎（无 Key / 未实现适配器自动降级）。"""
    settings = container.settings
    requested = settings.engine_kind
    capabilities = {item["name"]: item["status"] for item in engine_capabilities()}
    supported = capabilities.get(requested) == "implemented"
    configured = settings.real_model_configured and not container.runtime.degraded
    # deepagents 适配器尚未实现时由 real 引擎兜底（事件协议一致）
    effective = "mock" if requested == "mock" or not configured else "real"
    return {
        "engine": requested,
        "engine_effective": effective,
        "engine_supported": supported,
    }


@router.get("/health", response_model=HealthOut, summary="健康检查")
async def health(request: Request, container: ContainerDep) -> dict[str, Any]:
    base = container.runtime.health()
    engine_state = _engine_state(container)
    base["mode"] = engine_state["engine_effective"]
    base["mock"] = engine_state["engine_effective"] == "mock"
    return {"trace_id": request.state.trace_id, **base, **engine_state}
