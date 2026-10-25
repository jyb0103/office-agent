"""工具抽象：ToolSpec + ToolContext + 注册表。

新增工具 = 写一个函数 + 一行 @tool 装饰器，不改主流程。
工具只依赖 domain 端口与注入的上下文，禁止自行建 DB/HTTP 连接。
"""

from __future__ import annotations

import inspect
import re
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..core.config import Settings
from ..domain.entities import Artifact, UploadInfo
from ..domain.enums import Risk
from ..domain.ports import ArtifactRepository, FileStorage

_PY_TO_JSON: dict[Any, str] = {str: "string", int: "integer", float: "number", bool: "boolean"}


@dataclass
class ToolContext:
    """一次运行内共享的可变上下文（工具通过它取数、登记产物、更新计划）。"""

    thread_id: str
    run_id: str
    trace_id: str
    settings: Settings
    artifacts: ArtifactRepository
    storage: FileStorage
    mode: str = "mock"
    degraded: bool = False
    uploads: list[UploadInfo] = field(default_factory=list)
    material_text: str = ""
    material_sources: list[dict[str, Any]] = field(default_factory=list)
    """脚本体检出来的素材结构（doc.analyze_material）：份数/段数/字数/图片/图注。"""
    material_facts: dict[str, Any] = field(default_factory=dict)
    todos: list[dict[str, Any]] = field(default_factory=list)
    artifact_ids: list[str] = field(default_factory=list)
    llm_text: str = ""

    def find_uploads(self, names: list[str] | None = None) -> list[UploadInfo]:
        if not names:
            return list(self.uploads)
        wanted = {name.strip() for name in names if name and name.strip()}
        return [upload for upload in self.uploads if upload.filename in wanted]

    def register_artifact(self, artifact: Artifact) -> Artifact:
        self.artifact_ids.append(artifact.id)
        return artifact


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk: Risk
    schema: dict[str, Any]
    handler: Callable[..., dict[str, Any]] = field(repr=False)

    @property
    def requires_approval_default(self) -> bool:
        return self.risk == Risk.HIGH


# OpenAI function name 只允许 [a-zA-Z0-9_-]；内部工具名用 `group.verb`，
# 暴露给模型 / OpenAI tools schema 时统一转成 `group_verb`，调用回来再映射。
_TOOL_API_NAME_RE = re.compile(r"[^0-9A-Za-z_-]")


def _json_type(annotation: Any) -> dict[str, Any]:
    if annotation in (inspect.Parameter.empty, Any):
        return {"type": "string"}
    origin = typing.get_origin(annotation)
    if origin in (list, tuple, set):
        args = typing.get_args(annotation)
        return {"type": "array", "items": _json_type(args[0]) if args else {"type": "string"}}
    if origin is dict:
        return {"type": "object"}
    if origin is typing.Union or origin is types.UnionType:
        union_args = [arg for arg in typing.get_args(annotation) if arg is not type(None)]
        return _json_type(union_args[0]) if union_args else {"type": "string"}
    return {"type": _PY_TO_JSON.get(annotation, "string")}


def build_schema(handler: Callable[..., Any], *, required_all: bool = False) -> dict[str, Any]:
    """由函数签名自动生成 JSON Schema；跳过 ctx 与下划线私有参数。"""
    hints: dict[str, Any]
    try:
        hints = inspect.get_annotations(handler, eval_str=True)
    except Exception:
        hints = {}
    signature = inspect.signature(handler)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for index, (name, param) in enumerate(signature.parameters.items()):
        if index == 0 and name in ("ctx", "context"):
            continue
        if name.startswith("_"):
            continue
        annotation = hints.get(name, param.annotation)
        schema = _json_type(annotation)
        if param.default is inspect.Parameter.empty or required_all:
            required.append(name)
        else:
            if isinstance(param.default, (str, int, float, bool)) or param.default is None:
                schema = {**schema, "default": param.default}
        properties[name] = schema
    return {"type": "object", "properties": properties, "required": required}


def api_tool_name(name: str) -> str:
    """内部工具名 -> OpenAI function 名（`file.read` -> `file_read`）。"""
    return _TOOL_API_NAME_RE.sub("_", name.replace(".", "_"))


def openai_tool(spec: ToolSpec) -> dict[str, Any]:
    """由 ToolSpec 自动生成 OpenAI tools 中的一项（schema 复用 build_schema 结果）。"""
    description = spec.description
    if spec.risk == Risk.HIGH:
        description += "（高风险：内核会在执行前请求用户审批）"
    return {
        "type": "function",
        "function": {
            "name": api_tool_name(spec.name),
            "description": description,
            "parameters": spec.schema,
        },
    }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(
        self, name: str, description: str, risk: Risk | str = Risk.LOW
    ) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., dict[str, Any]]]:
        pattern = re.compile(r"^[a-z0-9]+(?:\.[a-z0-9_]+)+$")
        if not pattern.match(name):
            raise ValueError(f"工具名必须形如 group.verb：{name}")
        risk_value = Risk(risk) if isinstance(risk, str) else risk

        def decorator(handler: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
            self._tools[name] = ToolSpec(
                name=name,
                description=description,
                risk=risk_value,
                schema=build_schema(handler),
                handler=handler,
            )
            return handler

        return decorator

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def remove(self, name: str) -> None:
        self._tools.pop(name, None)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def all(self) -> list[ToolSpec]:
        return [self._tools[name] for name in self.names()]

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "risk": spec.risk.value,
                "schema": spec.schema,
            }
            for spec in self.all()
        ]

    def approval_tools(self, rules: set[str]) -> list[str]:
        return [spec.name for spec in self.all() if spec.risk == Risk.HIGH and spec.name in rules]

    # ---------- 暴露给模型的 OpenAI tools ----------
    def openai_tools(self) -> list[dict[str, Any]]:
        """自动生成 OpenAI tools 数组（供真实模型 function calling 使用）。"""
        return [openai_tool(spec) for spec in self.all()]

    def api_name_map(self) -> dict[str, str]:
        """OpenAI function 名 -> 内部工具名。"""
        return {api_tool_name(spec.name): spec.name for spec in self.all()}

    def resolve(self, name: str) -> ToolSpec | None:
        """解析模型返回的函数名：兼容 `file_read` / `file.read` 两种写法。"""
        spec = self.get(name)
        if spec is not None:
            return spec
        for candidate in self.all():
            if api_tool_name(candidate.name) == name:
                return candidate
        return None


# 全局注册表：builtin 模块导入即注册
REGISTRY = ToolRegistry()
tool = REGISTRY.register
