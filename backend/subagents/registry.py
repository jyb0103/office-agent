"""子智能体注册表：声明式注册（扩展点 3）。

- doc_agent：唯一实现（读素材 → 成文 → 生成 DOCX）；
- sheet_agent / research_agent：占位声明，工具列表为空，不参与调度演示；
  后续只需在占位声明旁补工具与提示词即可启用，装配代码不变。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger("oav.subagents")

SUBAGENTS: dict[str, "SubagentSpec"] = {}


@dataclass
class SubagentSpec:
    name: str
    description: str
    status: str  # implemented | placeholder
    prompt: str = ""
    tools: list[str] = field(default_factory=list)
    runner: Callable[[Any, str], dict] | None = None

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "tools": list(self.tools),
        }


def subagent(
    name: str,
    description: str,
    status: str = "implemented",
    prompt: str = "",
    tools: list[str] | None = None,
):
    def deco(fn: Callable[[Any, str], dict] | None = None):
        SUBAGENTS[name] = SubagentSpec(
            name=name,
            description=description,
            status=status,
            prompt=prompt,
            tools=list(tools or []),
            runner=fn,
        )
        return fn or (lambda *a, **k: {})

    return deco


def load_subagents() -> list[dict]:
    """导入各子智能体模块触发注册（agent.py 启动时调用一次）。"""
    from . import doc_agent, research_agent, sheet_agent  # noqa: F401 - 触发注册

    logger.info(
        "已注册子智能体：%s",
        ", ".join(f"{s.name}({s.status})" for s in SUBAGENTS.values()),
    )
    return [s.to_dict() for s in SUBAGENTS.values()]
