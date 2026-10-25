"""Agent 引擎协议：mock / real / deepagents 适配器都实现同一协议，事件协议不变。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..core.config import Settings
from ..domain.entities import UploadInfo
from ..domain.ports import (
    ApprovalGate,
    ApprovalRepository,
    ArtifactRepository,
    FileStorage,
    MessageRepository,
)
from ..tools.registry import ToolRegistry


@dataclass
class RunContext:
    """一次运行引擎可用的全部依赖（全部为 domain 端口，便于替换实现）。"""

    thread_id: str
    run_id: str
    trace_id: str
    message: str
    mode: str
    model: str
    degraded: bool
    settings: Settings
    messages: MessageRepository
    artifacts: ArtifactRepository
    approvals: ApprovalRepository
    storage: FileStorage
    approval_gate: ApprovalGate
    tools: ToolRegistry
    approval_tools: list[str]
    uploads: list[UploadInfo] = field(default_factory=list)
    llm_text: str = ""
    output_format: str = "docx"
    """本轮追加的系统提示词（需求路由的规范包 + 项目说明）；为空表示不追加。"""
    prompt_extra: str = ""
    """本轮关联的项目（左栏「项目」里选中的文档文件夹），无项目时为 None。"""
    project: dict[str, Any] | None = None

    @property
    def tool_names(self) -> list[str]:
        return self.tools.names()


@dataclass(frozen=True)
class EngineEvent:
    """引擎输出：正常事件写库 + 推送；comment 为 SSE 注释心跳（不写库）。"""

    event: str
    data: dict[str, Any]
    comment: str | None = None


class AgentEngine(Protocol):
    name: str

    def run(self, ctx: RunContext) -> AsyncIterator[EngineEvent]: ...


# ---------------------------------------------------------------------------
# deepagents（LangGraph）适配位（计划书 7.9 / ADR-0003）
#
# 接入方式：新增 `agents/deepagents_engine.py` 实现上面的 AgentEngine 协议，并在
# `agents/registry.py` 的工厂里按配置返回；事件协议、工具注册表、审批策略、前端均不改。
# 需要做的映射（差异只允许留在适配层内）：
#   deepagents todos        -> plan.updated.todos（id/content/status 同构）
#   tool call / tool result -> tool.started / tool.finished（input/output 用 ToolContext 同构）
#   interrupt / HITL        -> approval.required（复用 ApprovalGate.create/wait）
#   subagent 调用           -> 主事件流内追加 tool.finished.subagent（字段只追加）
#   final state             -> run.completed（tokens/cost 由 ModelRouter 汇总）
# 本版不引入 deepagents 依赖（避免重依赖），只保留协议与文档位置。
# ---------------------------------------------------------------------------
