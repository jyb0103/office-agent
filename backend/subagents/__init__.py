"""子智能体包：1 个实现（doc_agent）+ 2 个占位声明（sheet/research）。"""

from .registry import SUBAGENTS, SubagentSpec, load_subagents, subagent

__all__ = ["SUBAGENTS", "SubagentSpec", "load_subagents", "subagent"]
