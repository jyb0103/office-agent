"""扩展点 1：工具注册表。

新增能力 = 写一个函数 + 一行 @tool 装饰器，**不需要改主流程**：
- schema 由函数签名自动生成（第一个参数 ctx 会被跳过）；
- risk 决定审批策略（与 APPROVAL_RULES 环境变量求交集）；
- 返回值必须是 dict；约定以下划线开头的键为"内部字段"，不会出现在事件 output 里：
    _summary  -> tool.finished 的 summary
    _material / _sources 等 -> 供主流程内部使用
"""

from __future__ import annotations

import inspect
import types
import typing
from dataclasses import dataclass, field
from typing import Any, Callable, get_args, get_origin


@dataclass
class ToolContext:
    """一次运行的上下文，工具通过它拿到仓储、目录、素材与计划。"""

    thread_id: str
    run_id: str
    repo: Any
    settings: Any
    trace_id: str = ""
    started_at: str = ""
    mode: str = "mock"
    degraded: bool = False
    # 上传素材与解析结果
    uploads: list[dict] = field(default_factory=list)
    # file.read 产出的素材正文与来源
    material_text: str = ""
    material_sources: list[dict] = field(default_factory=list)
    # 计划 todos（演示计划能力）
    todos: list[dict] = field(default_factory=list)
    # 本轮产物 / 模型生成的正文
    artifact_ids: list[str] = field(default_factory=list)
    llm_text: str = ""
    # 连接器
    mail_connector: Any = None

    def find_uploads(self, names: list[str] | None = None) -> list[dict]:
        if not names:
            return list(self.uploads)
        wanted = {n.strip() for n in names if n and n.strip()}
        return [u for u in self.uploads if u.get("filename") in wanted]


@dataclass
class ToolSpec:
    name: str
    description: str
    risk: str
    fn: Callable
    schema: dict
    usage: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "risk": self.risk,
            "schema": self.schema,
        }


# 全局注册表：启动时由 agent.py 导入各 tools 模块触发注册
TOOLS: dict[str, ToolSpec] = {}


_PY_TO_JSON = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _json_type(annotation: Any) -> dict:
    """把 Python 类型注解映射成 JSON Schema 片段（够用即可，不追求完备）。"""
    if annotation in (inspect.Parameter.empty, Any):
        return {"type": "string"}
    origin = get_origin(annotation)
    if origin in (list, tuple, set):
        args = get_args(annotation)
        return {"type": "array", "items": _json_type(args[0]) if args else {"type": "string"}}
    if origin is dict:
        return {"type": "object"}
    if origin is typing.Union or origin is types.UnionType:  # Optional[str] / str | None
        args = [a for a in get_args(annotation) if a is not type(None)]
        return _json_type(args[0]) if args else {"type": "string"}
    return {"type": _PY_TO_JSON.get(annotation, "string")}


def build_schema(fn: Callable) -> dict:
    # 解析字符串注解（`from __future__ import annotations` 时注解是字符串）
    try:
        hints = inspect.get_annotations(fn, eval_str=True)
    except Exception:  # noqa: BLE001 - 无法解析时退回原始注解
        hints = {}
    sig = inspect.signature(fn)
    properties: dict[str, dict] = {}
    required: list[str] = []
    for i, (name, param) in enumerate(sig.parameters.items()):
        if i == 0 and name in ("ctx", "context"):
            continue  # 运行上下文不暴露给模型
        if name.startswith("_"):
            continue
        annotation = hints.get(name, param.annotation)
        schema = _json_type(annotation)
        if param.default is inspect.Parameter.empty:
            required.append(name)
        else:
            default = param.default
            if isinstance(default, (str, int, float, bool)) or default is None:
                schema = {**schema, "default": default}
        properties[name] = schema
    return {"type": "object", "properties": properties, "required": required}


def tool(name: str, description: str, risk: str = "low"):
    """装饰器：注册一个工具。risk ∈ low|high，high 是否审批由 APPROVAL_RULES 决定。"""

    def deco(fn: Callable) -> Callable:
        if risk not in ("low", "high"):
            raise ValueError(f"invalid risk {risk!r} for tool {name}")
        TOOLS[name] = ToolSpec(
            name=name,
            description=description,
            risk=risk,
            fn=fn,
            schema=build_schema(fn),
            usage=(inspect.getdoc(fn) or "").strip().splitlines()[0] if inspect.getdoc(fn) else "",
        )
        return fn

    return deco


def get_tool(name: str) -> ToolSpec | None:
    return TOOLS.get(name)


def tool_names() -> list[str]:
    return sorted(TOOLS)


def registry_snapshot() -> list[dict]:
    return [TOOLS[n].to_dict() for n in tool_names()]


def approval_tools(rules: set[str]) -> list[str]:
    """注册表里声明为 high 且被 APPROVAL_RULES 命中的工具。"""
    return [n for n in tool_names() if TOOLS[n].risk == "high" and n in rules]
