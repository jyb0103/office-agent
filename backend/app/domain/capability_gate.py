"""能力调用门禁：第三、第四大脑的「调用前自检」。

它不决定「必须走哪条线」——选线仍然由模型按这一轮的素材自己判断。门禁只拦
三种明显不成立的情况：

1. 技能已停用，却还去打开它；
2. 打开一份和这一轮毫无关系的技能 / 知识包（名字没提、route 没命中、正文也没
   有词汇交集），说明它在拍脑袋点开；
3. 插件缺了必须的输入：没有论文任务却去套论文格式、没有图片视频却去编辑媒体。

三种情况都允许模型用 `reason` 说明理由后放行——门禁是「先自证」，不是「不许走」。
这样既不把选线写死，也不会让一次误点直接把不相干的模板套到用户素材上。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..domain.pack_library import get_pack, match_packs
from ..domain.skill_router import get_skill, route_skills
from .media import KIND_IMAGE, KIND_VIDEO, MEDIA_EXTS, media_kind

__all__ = ["CapabilityDecision", "check_capability"]

#: 要「点对象」的媒体动作 → 它需要的素材类别。
#:
#: `media.render_video` 刻意不在表里：它从代码渲染，本来就不需要素材。
_MEDIA_NEEDS: dict[str, frozenset[str]] = {
    "media.edit_image": frozenset({KIND_IMAGE}),
    "media.edit_image_ai": frozenset({KIND_IMAGE}),
    "media.edit_image_nl": frozenset({KIND_IMAGE}),
    "media.edit_video": frozenset({KIND_VIDEO}),
    "media.auto_edit_video": frozenset({KIND_VIDEO}),
}
_MEDIA_MUTATIONS: frozenset[str] = frozenset(
    {*_MEDIA_NEEDS, "media.render_video", "media.create_video"}
)
#: 媒体后缀只认 `domain.media.MEDIA_EXTS` 那一份。手抄第二份曾经分过叉：
#: 这里写的是带点的 `.png`，而 `extra["ext"]` 存的是不带点的 `png`，
#: 结果每个真实上传的图片都被判成「没有素材」。
_THESIS_TOOLS: frozenset[str] = frozenset({"doc.format_thesis", "doc.cnki_style_profile"})
#: 这些工具会改文件或外部状态。理解层还有一句没问完时，先别让它们落盘：
#: 追问是为了把结果做对，不是问完再返工。普通读写 / 检索 / 脚本不在这里拦，
#: 它们要么只读，要么有自己的写权限门控。
_PENDING_QUESTION_TOOLS: frozenset[str] = _MEDIA_MUTATIONS | frozenset(
    {"doc.generate_report", "file.delete", "doc.format_thesis"}
)
_THESIS_SIGNALS: tuple[str, ...] = (
    "论文",
    "学位",
    "毕业",
    "查重",
    "知网",
    "开题",
    "答辩",
    "摘要",
    "参考文献",
    "文献综述",
    "thesis",
    "dissertation",
)
#: 这些词几乎每轮都会出现，不能算「相关」。否则「帮我把这份文档整理一下」
#: 会把所有带「文档」二字的技能都判成相关。
_STOP_TERMS: frozenset[str] = frozenset(
    {
        "帮我",
        "一下",
        "这个",
        "那个",
        "这份",
        "那份",
        "我的",
        "可以",
        "需要",
        "现在",
        "然后",
        "还是",
        "就是",
        "什么",
        "怎么",
        "如何",
        "文档",
        "文件",
        "内容",
        "格式",
        "整理",
        "处理",
        "生成",
        "修改",
        "看看",
        "根据",
        "用户",
    }
)


@dataclass
class CapabilityDecision:
    allow: bool
    reason: str = ""
    hint: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow": self.allow,
            "reason": self.reason,
            "hint": self.hint,
            "candidates": self.candidates,
        }


def _allow(reason: str) -> CapabilityDecision:
    return CapabilityDecision(True, reason=reason)


def _block(reason: str, hint: str, candidates: list[dict[str, Any]] | None = None) -> CapabilityDecision:
    return CapabilityDecision(False, reason=reason, hint=hint, candidates=candidates or [])


def _terms(text: str) -> set[str]:
    """中英混排的粗切词：中文取二字窗，英文取长度 ≥3 的词。"""
    raw = str(text or "").lower()
    terms: set[str] = set()
    for word in re.findall(r"[a-z][a-z0-9\-]{2,}", raw):
        terms.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", raw):
        for index in range(len(run) - 1):
            term = run[index : index + 2]
            if term not in _STOP_TERMS:
                terms.add(term)
    return terms


def _overlap(message: str, corpus: str) -> int:
    if not message.strip() or not corpus.strip():
        return 0
    return len(_terms(message) & _terms(corpus))


def _explicit(message: str, *names: str) -> bool:
    lowered = message.lower()
    return any(name and name.lower() in lowered for name in names)


def _reason_ok(value: Any) -> bool:
    text = str(value or "").strip()
    return len(text) >= 8


def _check_skill(args: dict[str, Any], message: str, tool_ctx: Any) -> CapabilityDecision:
    name = str(args.get("name") or "").strip()
    doc = get_skill(name)
    if doc is None:
        # 不存在就让工具自己回「没有这个技能 + 可用清单」，门禁不替它编。
        return _allow("unknown_skill")
    if not doc.enabled:
        return _block(
            "skill_disabled",
            f"技能「{doc.title or doc.name}」在当前设置里是停用的。先看技能页/能力地图里启用的同类技能。",
        )
    if _explicit(message, doc.name, doc.title):
        return _allow("explicit_name")
    if doc.name in tool_ctx.opened_skills:
        return _allow("already_opened")
    if doc.name in tool_ctx.skill_routes:
        return _allow("route_candidate")
    if _reason_ok(args.get("reason")):
        return _allow("model_reason")
    if _overlap(message, f"{doc.title} {doc.description} {' '.join(doc.triggers)}") >= 1:
        return _allow("lexical_overlap")
    # 只在「路由器已经给出别的候选」时判负：消息太短、路由器没信号时，
    # 宁可放模型自己去判断，也不拿一个空候选列表硬拦。
    candidates = route_skills(message, top_k=6)
    if not candidates:
        return _allow("no_route_signal")
    if any(hit.skill.name == doc.name for hit in candidates):
        return _allow("route_candidate")
    return _block(
        "skill_irrelevant",
        (
            f"技能「{doc.title or doc.name}」和这一轮的要求对不上。"
            "先看下面的候选；确实需要它，就在 reason 里写清「为什么非它不可」再打开。"
            "没有合适的就按通用流程做，不要拿一份技能硬套。"
        ),
        [hit.to_dict() for hit in candidates[:3]],
    )


def _check_pack(args: dict[str, Any], message: str, tool_ctx: Any) -> CapabilityDecision:
    pack_id = str(args.get("pack_id") or "").strip()
    if not pack_id:
        # 列清单 / 按 query 找候选，都是发现动作，不拦。
        return _allow("discovery")
    pack = get_pack(pack_id)
    if pack is None:
        return _allow("unknown_pack")
    if str(pack.get("id") or "") in tool_ctx.opened_packs:
        return _allow("already_opened")
    if str(pack.get("id") or "") in tool_ctx.pack_candidates:
        return _allow("query_candidate")
    title = str(pack.get("title") or "")
    if _explicit(message, str(pack.get("id") or ""), title):
        return _allow("explicit_name")
    if _reason_ok(args.get("reason")):
        return _allow("model_reason")
    corpus = " ".join(
        [
            title,
            str(pack.get("category") or ""),
            " ".join(str(tag) for tag in pack.get("tags") or []),
            str(pack.get("summary") or ""),
        ]
    )
    if _overlap(message, corpus) >= 1:
        return _allow("lexical_overlap")
    candidates = match_packs(message)
    if not candidates:
        return _allow("no_match_signal")
    if any(str(item.get("id") or "") == str(pack.get("id") or "") for item in candidates):
        return _allow("query_candidate")
    return _block(
        "pack_irrelevant",
        (
            f"知识包「{title}」和这一轮的要求对不上。先看候选包的「能/做不到」，"
            "确实需要它就在 reason 里说明理由再打开；不要为了用模板而用模板。"
        ),
        [
            {
                "id": str(item.get("id") or ""),
                "title": str(item.get("title") or ""),
                "category": str(item.get("category") or ""),
                "summary": str(item.get("summary") or "")[:120],
            }
            for item in candidates[:3]
        ],
    )


def _upload_kinds(uploads: list[Any]) -> set[str]:
    """这一轮素材覆盖的类别集合。

    走 `media_kind`，不直接比集合：`extra["ext"]` 存的是不带点的 `png`，
    而格式表里的后缀带点，裸比较会让每个真实图片都掉出去。
    """
    kinds: set[str] = set()
    for item in uploads:
        kind = media_kind(str(getattr(item, "ext", "")))
        if kind:
            kinds.add(kind)
    return kinds


def _produced_kinds(tool_ctx: Any) -> set[str]:
    """本轮**已经产出**的媒体产物，也算「手上有素材」。

    只看上传清单会漏掉最常见的一条线：先 `media.render_video` 渲染出片子，
    再想 `media.edit_video` 微调 —— 那时上传清单是空的，于是被判 media_missing，
    自己刚做出来的视频自己剪不了。
    """
    repo = getattr(tool_ctx, "artifacts", None)
    produced = list(getattr(tool_ctx, "artifact_ids", None) or [])
    kinds: set[str] = set()
    if repo is None or not produced:
        return kinds
    for artifact_id in produced:
        try:
            item = repo.get(artifact_id)
        except Exception:  # noqa: BLE001 - 查库失败不该把门禁带崩，按「没查到」处理
            continue
        if item is None:
            continue
        extra = getattr(item, "extra", None) or {}
        ext = str(extra.get("ext") or "")
        if not ext:
            ext = Path(str(getattr(item, "filename", ""))).suffix
        kind = media_kind(ext)
        if kind:
            kinds.add(kind)
    return kinds


def _check_media(
    name: str,
    uploads: list[Any],
    called_tools: set[str],
    tool_ctx: Any = None,
) -> CapabilityDecision:
    # 从代码渲染：不需要用户给素材，产物是新文件，直接放行。
    # 旧逻辑要求「先跑过 code.run_python」，而那个工具默认是关的 —— 等于永远不放行。
    if name in ("media.render_video", "media.create_video"):
        return _allow("render_from_code")
    need = _MEDIA_NEEDS.get(name) or frozenset({KIND_IMAGE, KIND_VIDEO})
    if _upload_kinds(uploads) & need:
        return _allow("media_upload")
    if _produced_kinds(tool_ctx) & need:
        return _allow("media_produced")
    wanted = "图片" if need == frozenset({KIND_IMAGE}) else "视频"
    return _block(
        "media_missing",
        f"这一轮没有{wanted}素材，先别调 `{name}`。先 `file.list` 确认用户上传了什么；"
        f"没有{wanted}就直说需要{wanted}，不要凭空生成或拿占位文件硬做。",
    )


def _check_thesis(name: str, message: str, uploads: list[Any], task_frame: Any) -> CapabilityDecision:
    if str(getattr(task_frame, "deliverable_kind", "")) == "thesis":
        return _allow("task_frame_thesis")
    corpus = message + " " + " ".join(str(getattr(item, "filename", "")) for item in uploads)
    if any(signal in corpus.lower() for signal in _THESIS_SIGNALS):
        return _allow("thesis_signal")
    return _block(
        "not_thesis",
        f"这一轮没有论文/学位论文的迹象，`{name}` 会把论文版式套到普通文档上。"
        "普通文档走 `doc.generate_report`；如果确实在排论文，在对话里说明「论文」再调用。",
    )


def _check_pending_question(tool_ctx: Any) -> CapabilityDecision:
    """理解层还有一句没问完时，先别落盘。

    这是「思考门禁」里最便宜的一道：模型已经判断「缺关键信息、该问一句」，
    就不能一边问一边先做一版。先问、等他补，再动手——追问的价值在于
    少返工，不在于问完再改。
    """
    reading = getattr(tool_ctx, "reading", None)
    if reading is None:
        return _allow("no_reading")
    if not bool(getattr(reading, "needs_confirm", False)):
        return _allow("no_pending_question")
    question = str(getattr(reading, "question", "") or getattr(reading, "missing", "") or "").strip()
    detail = f"「{question}」" if question else "一个会改变结果的信息"
    options = [
        str(option).strip()
        for option in (getattr(reading, "ask_options", None) or [])
        if str(option).strip()
    ][:3]
    hint = (
        f"这一轮还有一句要问清楚：{detail}。先把问题问出去，等他补一句再动手；"
        "不要先落盘，也不要拿占位内容硬做。"
    )
    if options:
        hint = f"{hint} 可以直接给这几个方向：{' / '.join(options)}。"
    hint = f"{hint} 同一个问题不要反复问；但不同问题可以继续问，整个任务不设总轮数上限；他答不上来，就给一个默认方案 + 两个备选。"
    return _block("clarification_pending", hint)


def check_capability(
    name: str,
    args: dict[str, Any],
    *,
    message: str,
    uploads: list[Any] | None = None,
    called_tools: set[str] | None = None,
    tool_ctx: Any = None,
    task_frame: Any = None,
) -> CapabilityDecision:
    """在执行工具前判一次「这次调用成不成立」。

    只覆盖会「选错对象」的动作；普通读写、检索、脚本执行不在这里拦，
    它们各有自己的写权限门控或参数校验。
    """
    uploads = uploads or []
    called_tools = called_tools or set()
    if tool_ctx is None:
        return _allow("no_context")

    # 先把「还有一句没问完」的写动作拦住，再判具体工具。
    if name in _PENDING_QUESTION_TOOLS:
        pending = _check_pending_question(tool_ctx)
        if not pending.allow:
            return pending

    if name == "skill.open":
        return _check_skill(args, message, tool_ctx)
    if name == "knowledge.pack":
        return _check_pack(args, message, tool_ctx)
    if name in _MEDIA_MUTATIONS:
        return _check_media(name, uploads, called_tools, tool_ctx)
    if name in _THESIS_TOOLS:
        return _check_thesis(name, message, uploads, task_frame)
    return _allow("not_gated")
