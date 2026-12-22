"""子智能体注册表：导入各实现模块触发注册（1 实现 + 2 未实现占位）。

占位（research_agent / sheet_agent）保留注册用于内部规划与测试，但不会
出现在 /api/v1/subagents 目录、/health 计数或给模型的可用清单里。
"""

from __future__ import annotations

from . import doc_agent, research_agent, sheet_agent  # noqa: F401
from .spec import REGISTRY, SubagentRegistry, SubagentSpec, subagent

__all__ = ["REGISTRY", "SubagentRegistry", "SubagentSpec", "subagent"]
