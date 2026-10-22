"""工具包：导入本包即完成所有工具注册（装饰器副作用）。

新增工具：在 tools/ 下新建模块并在这里加一行 import（主流程零改动）。
"""

from .registry import (
    TOOLS,
    ToolContext,
    approval_tools,
    get_tool,
    registry_snapshot,
    tool,
    tool_names,
)

# 导入即注册（顺序无关）
from . import doc_tools, file_tools, mail_tools, todo_tools  # noqa: F401,E402

__all__ = [
    "TOOLS",
    "ToolContext",
    "approval_tools",
    "get_tool",
    "registry_snapshot",
    "tool",
    "tool_names",
]
