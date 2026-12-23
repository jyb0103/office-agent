"""技能工具：让 Agent 自己「找技能 / 读技能」，而不是把几十份技能全文硬塞进提示词。

背景：运行时会把已启用技能的全文拼进 system prompt。技能一多，这件事有两个
后果——提示词越来越贵，且模型在一堆互相矛盾的做法里挑一个。更稳的做法是
「先给索引，再按需展开」：

- `skill.catalog` 列可用技能与「什么时候用」；
- `skill.route` 按这一轮的话召回 2~3 个候选并说明为什么命中；
- `skill.open` 取回某份技能的完整步骤，模型照着执行。

三个工具都只读，不改技能状态；真正的启停仍在技能页。
"""

from __future__ import annotations

from typing import Any

from ...domain.skill_router import available_skills, get_skill, route_skills
from ..spec import ToolContext, tool

_MAX_OPEN_CALLS = 5
_MAX_OPEN_CHARS = 60_000
_TAIL_MIN_CHARS = 6_000
"""单轮展开 skill 的预算。

真正贵的是**次数**，不是字数：每 open 一份都要多一次完整的模型调用（几千
token 思考），而正文本身 95% 会命中缓存——实测全库缓存命中率 91.4%，命中
单价只有未命中的十分之一。所以：

- 卡份数（5）。8 份技能那一轮光 open 就占 8 次调用；描述已经够用时不该再读全文。
- 字数给宽（60,000）。这个量级下常见组合都能读全：guide 6.4k + compose 5k +
  timing 11.9k + effects 12k + transitions 10.4k = 45.7k 全在内。截断只会让模型
  读到一半去猜，反而多跑几轮。

`_TAIL_MIN_CHARS` 是留给最后一份的尾巴——只剩 2,000 字额度时不该给模型读
2,000 字（等于没读），让它读满 6,000 字，总量最多超一点点。"""



@tool(
    "skill.catalog",
    "列出当前可用的技能（名称、用途、触发词、风险等级）。不确定该用哪个技能时先看这张表",
    risk="low",
)
def skill_catalog(ctx: ToolContext) -> dict[str, Any]:
    del ctx
    skills = [
        {
            "name": doc.name,
            "title": doc.title,
            "description": doc.description[:160],
            "triggers": doc.triggers[:6],
            "category": doc.category,
            "risk": doc.risk,
        }
        for doc in available_skills()
        if doc.enabled
    ]
    return {
        "ok": True,
        "total": len(skills),
        "skills": skills,
        "_summary": f"当前有 {len(skills)} 个可用技能",
    }


@tool(
    "skill.route",
    "按用户这一轮的要求匹配技能，返回候选与命中原因（不执行）。"
    "当任务可能有多套做法、或不确定该套用哪份技能时调用它",
    risk="low",
)
def skill_route(
    ctx: ToolContext,
    request: str = "",
    top_k: int = 3,
    include_content: bool = False,
) -> dict[str, Any]:
    """`request` 留空时用这一轮用户原话。"""
    query = request.strip() or str(getattr(ctx, "message", "") or "")
    hits = route_skills(query, top_k=max(1, min(int(top_k or 3), 6)))
    routes = getattr(ctx, "skill_routes", None)
    if routes is not None:
        routes[:] = [hit.skill.name for hit in hits]
    return {
        "ok": True,
        "query": query,
        "candidates": [hit.to_dict(with_content=include_content) for hit in hits],
        "_summary": (
            "；".join(f"{hit.skill.name}({hit.score:.1f})" for hit in hits)
            if hits
            else "没有匹配到技能，按通用流程做"
        ),
    }


@tool(
    "skill.open",
    "读取某份技能的完整步骤与验收标准；先 route 再 open，不要凭技能名猜内容。"
    "若返回 truncated=true，再调用一次并把 max_chars 调大（上限 30000），会从断点继续返回剩余正文。"
    "如果这份技能不在本轮候选里、正文也对不上，先别打开；确有理由时用 reason 说明。",
    risk="low",
)
def skill_open(
    ctx: ToolContext,
    name: str,
    max_chars: int = 24000,
    reason: str = "",
) -> dict[str, Any]:
    doc = get_skill(name)
    if doc is None:
        return {
            "ok": False,
            "error": f"没有这个技能：{name}",
            "available": [item.name for item in available_skills() if item.enabled][:20],
        }
    if not doc.enabled:
        return {
            "ok": False,
            "error": f"技能已停用：{name}",
            "available": [item.name for item in available_skills() if item.enabled][:20],
        }

    opened = getattr(ctx, "opened_skills", None)
    opened_list = list(opened or [])
    used_chars = int(getattr(ctx, "skill_open_chars", 0) or 0)
    progress = getattr(ctx, "skill_open_progress", None)
    if not isinstance(progress, dict):
        progress = {}
        try:
            setattr(ctx, "skill_open_progress", progress)
        except Exception:
            pass
    prior = int(progress.get(doc.name, 0) or 0)

    def _budget(granted: int = 0, consumed: int = 1) -> str:
        left_calls = max(0, _MAX_OPEN_CALLS - len(opened_list) - consumed)
        left_chars = max(0, _MAX_OPEN_CHARS - used_chars - granted)
        return f"本轮还能展开 {left_calls} 份 / {left_chars} 字"

    # 同一份技能本轮打开过：没读完且这次要得更多时，从断点继续发；已读完才不重发。
    if doc.name in opened_list:
        total = len(doc.content)
        if prior < total:
            remaining = max(0, _MAX_OPEN_CHARS - used_chars)
            cap = max(500, min(int(max_chars or 24000), 30000))
            target = min(total, max(prior, cap))
            grant = min(target - prior, remaining) if remaining > 0 else 0
            if grant > 0:
                body = doc.content[prior:prior + grant]
                new_prior = prior + len(body)
                progress[doc.name] = new_prior
                ctx.skill_open_chars = used_chars + len(body)
                return {
                    "ok": True,
                    "name": doc.name,
                    "title": doc.title,
                    "already_opened": True,
                    "continued": True,
                    "offset": prior,
                    "content": body,
                    "truncated": new_prior < total,
                    "reason": reason.strip(),
                    "_budget": _budget(len(body), consumed=0),
                    "_summary": f"继续展开技能 {doc.name}（第 {prior + 1}–{new_prior} 字，共 {total} 字）",
                }
            if remaining <= 0:
                note = f"{doc.name} 正文尚未读完，但本轮技能字数预算已用完；先按已读到的内容动手做"
            else:
                suggest = min(total, prior + 8000)
                note = (
                    f"{doc.name} 已返回前 {prior}/{total} 字，还有 {total - prior} 字未读；"
                    f"把 max_chars 调到 {suggest} 再调一次会从断点继续返回"
                )
            return {
                "ok": True,
                "name": doc.name,
                "title": doc.title,
                "already_opened": True,
                "content": "",
                "truncated": True,
                "offset": prior,
                "reason": reason.strip(),
                "_budget": _budget(consumed=0),
                "_summary": note,
            }
        return {
            "ok": True,
            "name": doc.name,
            "title": doc.title,
            "already_opened": True,
            "content": "",
            "_budget": _budget(consumed=0),
            "_summary": f"{doc.name} 本轮已经完整展开过，按上面读到的内容做",
        }

    if len(opened_list) >= _MAX_OPEN_CALLS:
        return {
            "ok": False,
            "name": doc.name,
            "error": (
                f"本轮已经展开 {len(opened_list)} 份技能（共 {used_chars} 字），到了单轮上限。"
                "这些正文后面每一步都要重发一遍，再多读会把整轮成本推上去。"
                "先按上面读到的动手写；确实卡住再看，用 max_chars 只取最相关的一段。"
            ),
            "opened": opened_list,
            "_summary": f"{doc.name} 未展开：本轮技能预算已用完（{len(opened_list)} 份 / {used_chars} 字）",
        }

    remaining = max(0, _MAX_OPEN_CHARS - used_chars)
    if remaining <= 0:
        return {
            "ok": False,
            "name": doc.name,
            "error": (
                f"本轮技能正文已读到 {used_chars} 字，到了单轮上限。"
                "先按已经读到的做；真需要这份，用 max_chars 摘一小段。"
            ),
            "opened": opened_list,
            "_summary": f"{doc.name} 未展开：技能正文字数预算已用完（{used_chars} 字）",
        }

    limit = max(500, min(int(max_chars or 24000), 30000))
    limit = min(limit, max(remaining, _TAIL_MIN_CHARS))
    body = doc.content[:limit]
    if opened is not None and doc.name not in opened:
        opened.append(doc.name)
    progress[doc.name] = len(body)
    granted = len(body)
    ctx.skill_open_chars = used_chars + granted
    return {
        "ok": True,
        "name": doc.name,
        "title": doc.title,
        "description": doc.description,
        "risk": doc.risk,
        "content": body,
        "truncated": len(doc.content) > limit,
        "reason": reason.strip(),
        "_budget": _budget(granted),
        "_summary": f"已展开技能 {doc.name}（{len(body)} 字）",
    }
