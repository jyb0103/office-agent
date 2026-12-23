"""工具抽象：ToolSpec + ToolContext + 注册表。

新增工具 = 写一个函数 + 一行 @tool 装饰器，不改主流程。
工具只依赖 domain 端口与注入的上下文，禁止自行建 DB/HTTP 连接。
"""

from __future__ import annotations

import inspect
import re
import types
import typing
from collections.abc import Callable, Collection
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
    """素材原文：`[{filename, text, chars, path}]`。"""
    rag_index: Any = None
    """素材的分块检索索引（`services.rag.Index`）。

    一次运行里可能检索十几次，每次重建索引都要把几万字重新切词；按素材清单
    缓存一份即可。素材在本轮不会变（上传发生在运行之前），所以缓存键用
    「文件名 + 字数」就够，不必逐字节比对。
    """
    rag_key: str = ""
    material_facts: dict[str, Any] = field(default_factory=dict)
    """脚本体检出来的素材结构（doc.analyze_material）：份数/段数/字数/图片/图注。"""
    todos: list[dict[str, Any]] = field(default_factory=list)
    artifact_ids: list[str] = field(default_factory=list)
    llm_text: str = ""
    reading: Any = None
    """本轮的理解结论（`agents.reading.TurnReading`）。

    类型写 Any 是为了不让工具层反向依赖 agents 层；用到它的只有子智能体：
    它们在内部直接调 handler，绕开了引擎的写权限门控，得自己按同一套
    `policy.decide_write` 过一遍。引擎主链路不用它——那边在 `_run_single_tool`
    里已经拦过了。
    """
    message: str = ""
    """他这一轮的原话。子智能体过门控时要用：`policy.decide_write` 会拿它查
    「先别 / 我点头了再 / 算了」这类确定性否决，没有原文就只剩理解层的结论。"""
    doc_style: dict[str, Any] = field(default_factory=dict)
    """这一轮用户在「文档格式」里点的那几项（字体 / 字号 / 字形 / 行距 / 缩进 / 对齐）。

    用户点了就以它为准，没点的那几项留空、继续跟版式预设走——所以在生成文档时
    只覆盖真正给了值的字段，不能用默认值把预设整个顶掉。空字典 = 全部由 Agent 判断。"""
    task_frame: Any = None
    """本轮任务框架（`agents.task_frame.TaskFrame`）；工具层只读，不反向依赖 agents。"""
    knowledge_citations: list[dict[str, Any]] = field(default_factory=list)
    """本轮引用台账。检索工具登记片段，交付前由 `knowledge.verify` 核对。"""
    skill_routes: list[str] = field(default_factory=list)
    """本轮 `skill.route` 给出的候选名。`skill.open` 的门禁用它判断
    「是我自己找出来的，还是拍脑袋点开的」。"""
    opened_skills: list[str] = field(default_factory=list)
    """本轮已经打开过的技能：打开正文后再读一次同一份不算乱调。"""
    skill_open_chars: int = 0
    """本轮已展开的技能正文总字数。`skill.open` 用它卡单轮预算：
    技能正文会随每一轮对话重发，开得越多，后续每一步都越贵。"""
    skill_open_progress: dict[str, int] = field(default_factory=dict)
    """每份技能本轮已返回到第几个字符（长技能截断后再次 open 从断点续传）。"""
    pack_candidates: list[str] = field(default_factory=list)
    """本轮 `knowledge.pack(query=...)` 给出的候选包 id。"""
    opened_packs: list[str] = field(default_factory=list)
    """本轮已经打开过的知识包：读章节 / 资料时不必再过一次相关性门。"""
    compose_probes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    """本轮按源码指纹缓存过的 Remotion 合成清单。

    `media.list_compositions` 要把整个项目写进临时目录、跑一次 esbuild 打包才能
    知道有哪些合成，冷启动 30 秒起步。模型改文案时经常重复提交几乎一样的
    `files`，同一份源码探两三次就白等一分多钟。键是排序后的 `path:sha1` 拼接，
    源码一改键就变，所以缓存不会返回过期结果。一轮结束随 ctx 一起丢掉。
    """
    audio_outputs: list[str] = field(default_factory=list)
    """本轮媒体工具生成过的音频本机路径（如 TTS 旁白），可被视频模板当作 BGM 引用。"""
    asset_fetch_failures: int = 0
    """本轮 `media.fetch_asset` 整次调用一个素材都没取到的次数。

    2026-12-18 的真实事故：视频2（无素材）连着试了 12 轮下载、换了一堆代理站，
    把 100 万 token 预算烧光，最后交出 3 张图还回复「做好了」。联网取素材失败
    绝大多数是**环境问题**（搜索不可用、目标站点连不上），再试一百次也一样；
    所以这里记失败次数，够三次就让工具直接喊停，让模型回头跟用户说清楚卡在哪。
    """
    video_render_failures: int = 0
    """本轮 `media.create_video` 连续渲染失败的次数（不含参数校验类拒绝）。

    2026-12-18 的真实事故：素材名解析有 bug 时模型连调 6 次 create_video，其中一次
    still 渲染干等 300 秒才超时，整轮卡死 8 分钟。连续两次渲染失败后就熔断，
    第三次调用直接拒绝并让模型停手、把错误告诉用户。渲染成功清零。
    """
    video_custom_render_failures: int = 0
    """本轮 `media.render_video`（原创 Remotion 路线）累计失败次数。

    R125：2026-12-22 的真实运行里，高质量路线连续遇到预检/超时/EPIPE 失败时，
    模型容易改走模板成片或删减画面层次“换一种思路”，效果明显变差。这里单独
    记录原创路线的失败次数与错误签名，用来阻断原样重试并锁住路线，不拿质量换完成。
    """
    video_custom_route_active: bool = False
    """本轮是否已经进入原创 Remotion 视频路线（保存过项目或开始渲染）。

    一旦进入，未拿到成片前不允许 `media.create_video` 等模板/图文路线来降级交差；
    原创路线渲染成功后才算完成。"""
    video_custom_completed: bool = False
    """本轮 `media.render_video` 是否已经成功产出成片（静帧不算）。"""
    video_custom_error_signature: str = ""
    """原创路线最近一次失败的归一化签名（错误码 + 错误文本）。"""
    video_custom_error_streak: int = 0
    """原创路线同一错误签名连续出现的次数；改源码后签名变化会重新计数。"""
    video_custom_failed_fingerprint: str = ""
    """原创路线最近一次失败时的源码指纹，用于拦住同一份源码原样重渲。"""

    def note_knowledge(self, citations: list[dict[str, Any]]) -> int:
        """登记引用，按 chunk_id 去重；返回本次新增条数。"""
        seen = {str(item.get("chunk_id") or "") for item in self.knowledge_citations}
        added = 0
        for citation in citations or []:
            chunk_id = str(citation.get("chunk_id") or "")
            if not chunk_id or chunk_id in seen:
                continue
            self.knowledge_citations.append(dict(citation))
            seen.add(chunk_id)
            added += 1
        return added

    def find_uploads(self, names: list[str] | None = None) -> list[UploadInfo]:
        if not names:
            return list(self.uploads)
        wanted = {name.strip() for name in names if name and name.strip()}
        return [upload for upload in self.uploads if upload.filename in wanted]

    def register_artifact(self, artifact: Artifact) -> Artifact:
        self.artifact_ids.append(artifact.id)
        return artifact


#: 一次调用的**效果分级**。门控以前只问「会不会写」，于是「往产物目录写一份新
#: PDF」和「删掉你的素材」被算成一件事，同一个门槛；现在分三档，判据才精细得起来。
#:
#: - `read`：只读。数页数、量字号、看一眼目录——随时可以跑，不该惊动他。
#: - `output`：只往产物目录写新文件。这是他本来就要的结果，授权只取决于
#:   「他这一轮是不是让你动手」，不取决于「写」这个动作本身。
#: - `destructive`：会动到已有文件（删除 / 改名 / 覆盖 / 执行外部命令）。
#:   这里才需要更强的凭据：一句「你看着弄」不足以担保「删掉那份旧稿」。
EFFECT_READ = "read"
EFFECT_OUTPUT = "output"
EFFECT_DESTRUCTIVE = "destructive"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk: Risk
    schema: dict[str, Any]
    handler: Callable[..., dict[str, Any]] = field(repr=False)
    #: 这一次调用会不会改动用户的文件——授权门控只问这一件事。
    #:
    #: 默认由 `risk` 推出来（高风险 = 会写），但有些工具**一次调用里既能读也能写**：
    #: `code.run_python` 跑一段打印 PDF 页数的脚本，和跑一段生成 PDF 的脚本，
    #: 是两件事。按工具名一刀切，读也被当成写——线上就发生过模型只想量一下标题
    #: 字号，卡片却写「他还在商量，没有拍板」，一步都没跑成。
    mutates: Callable[[dict[str, Any]], bool] | None = field(default=None, repr=False)
    #: 更细的效果：返回 `EFFECT_READ` / `EFFECT_OUTPUT` / `EFFECT_DESTRUCTIVE`。
    #: 给了它就按它判，`mutates` 退成兜底（两者都缺省 = 高风险一律按会写处理）。
    effect: Callable[[dict[str, Any]], str] | None = field(default=None, repr=False)

    @property
    def requires_approval_default(self) -> bool:
        return self.risk == Risk.HIGH

    def effect_kind(self, args: dict[str, Any]) -> str:
        """这一次调用落在哪一档。

        判不出来的方向要选对：**按最严的那一档办**。门控认不出这一步会动什么，
        就没资格替它担保。
        """
        if self.risk != Risk.HIGH:
            return EFFECT_READ
        if self.effect is not None:
            try:
                value = str(self.effect(args) or "")
            except Exception:  # 分类器自己炸了，别把门拆了
                return EFFECT_DESTRUCTIVE
            if value in (EFFECT_READ, EFFECT_OUTPUT, EFFECT_DESTRUCTIVE):
                return value
            return EFFECT_DESTRUCTIVE
        if self.mutates is None:
            # 没声明效果的高风险工具：不知道它会不会动已有文件，就按会动办。
            # 想告诉门控「我只是往产物目录写新文件」的工具，必须自己声明。
            return EFFECT_DESTRUCTIVE
        try:
            return EFFECT_OUTPUT if self.mutates(args) else EFFECT_READ
        except Exception:
            return EFFECT_DESTRUCTIVE

    def mutates_files(self, args: dict[str, Any]) -> bool:
        """这一步要不要「他说过要动手」这道授权。

        判不出来时按「会写」处理：门控认不出这一步的性质，就没资格替它担保。
        """
        return self.effect_kind(args) != EFFECT_READ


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
        description += "（高风险：执行前内核会核对这一步是否由他明确要求，没说就别硬做）"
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
        #: 被停用的工具名。停用后既不出现在给模型的 tools 里，也解析不到——
        #: 等于从这一轮的能力清单里拿掉，而不是「还在清单里、调用时才报错」。
        #: 插件页的「启用/停用」开关写的就是这份集合（见 services/tool_service.py）。
        self._disabled: set[str] = set()

    # ---------- 启停 ----------
    def set_disabled(self, names: Collection[str]) -> None:
        """整体替换停用清单；只认已注册的工具名，免得脏数据一直留在集合里。"""
        self._disabled = {name for name in names if name in self._tools}

    def disabled_names(self) -> list[str]:
        return sorted(self._disabled)

    def is_enabled(self, name: str) -> bool:
        return name in self._tools and name not in self._disabled

    def enabled_names(self) -> list[str]:
        return [name for name in self.names() if name not in self._disabled]

    def register(
        self,
        name: str,
        description: str,
        risk: Risk | str = Risk.LOW,
        *,
        mutates: Callable[[dict[str, Any]], bool] | None = None,
        effect: Callable[[dict[str, Any]], str] | None = None,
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
                mutates=mutates,
                effect=effect,
            )
            return handler

        return decorator

    def get(self, name: str) -> ToolSpec | None:
        if name in self._disabled:
            return None
        return self._tools.get(name)

    def remove(self, name: str) -> None:
        self._tools.pop(name, None)
        self._disabled.discard(name)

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
                "enabled": spec.name not in self._disabled,
            }
            for spec in self.all()
        ]

    def approval_tools(self, rules: set[str]) -> list[str]:
        return [
            spec.name
            for spec in self.all()
            if spec.risk == Risk.HIGH and spec.name in rules and spec.name not in self._disabled
        ]

    # ---------- 暴露给模型的 OpenAI tools ----------
    def openai_tools(self, only: Collection[str] | None = None) -> list[dict[str, Any]]:
        """自动生成 OpenAI tools 数组（供真实模型 function calling 使用）。

        `only` 给定时只导出这几件工具。工具不出现在上下文里，模型就不会顺手用它：
        一句「你好」看见 doc_generate_report，很容易理解成「那我把这批材料出一份文档」。
        被停用的工具同样不导出——这就是「停用」的全部含义。
        """
        specs = self.all() if only is None else [s for s in self.all() if s.name in set(only)]
        return [openai_tool(spec) for spec in specs if spec.name not in self._disabled]

    def api_name_map(self) -> dict[str, str]:
        """OpenAI function 名 -> 内部工具名。"""
        return {
            api_tool_name(spec.name): spec.name
            for spec in self.all()
            if spec.name not in self._disabled
        }

    def resolve(self, name: str, *, include_disabled: bool = False) -> ToolSpec | None:
        """解析模型返回的函数名：兼容 `file_read` / `file.read` 两种写法。

        `include_disabled=True` 只用来**区分两种失败**：「名字写错了」和
        「这件工具被用户停用了」。后者要回一句「在插件页打开」，而不是
        「未注册」—— 否则模型会以为名字错了，换个写法再试一遍。
        执行层永远走默认值（拿不到被停用的工具）。
        """
        spec = self.get(name)
        if spec is not None:
            return spec
        for candidate in self.all():
            if candidate.name in self._disabled and not include_disabled:
                continue
            if api_tool_name(candidate.name) == name:
                return candidate
        return None


# 全局注册表：builtin 模块导入即注册
REGISTRY = ToolRegistry()
tool = REGISTRY.register
