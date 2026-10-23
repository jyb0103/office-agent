"""引擎注册表：mock / real（/ deepagents 适配器）按配置选择，事件协议一致。"""

from __future__ import annotations

from typing import Any

from ..core.config import Settings
from ..tools.registry import ToolRegistry
from .engine_protocol import AgentEngine
from .mock_engine import MockEngine
from .model_router import ModelRouter
from .real_engine import RealEngine

ENGINE_NAMES = ("mock", "real")


def build_mock_engine(
    settings: Settings,
    tools: ToolRegistry,
    approval_tools: list[str],
    prompt: str = "",
) -> AgentEngine:
    return MockEngine(tools=tools, approval_tools=approval_tools, prompt=prompt)


def build_real_engine(
    settings: Settings,
    tools: ToolRegistry,
    approval_tools: list[str],
    router: ModelRouter,
    prompt: str = "",
) -> AgentEngine:
    return RealEngine(tools=tools, approval_tools=approval_tools, router=router, prompt=prompt)


def engine_capabilities() -> list[dict[str, Any]]:
    return [
        {
            "name": "mock",
            "description": "确定性 mock 引擎，断网可跑，事件顺序可复现",
            "status": "implemented",
        },
        {
            "name": "real",
            "description": "真实模型 ReAct 引擎（DeepSeek/千问/GLM，工具自主调用 + 审批）",
            "status": "implemented",
        },
        {
            "name": "deepagents",
            "description": (
                "deepagents(LangGraph) 适配位：实现 AgentEngine 协议并注册即可接入，"
                "事件协议/工具注册表/审批策略不变（见 ADR-0003）"
            ),
            "status": "planned",
        },
    ]
