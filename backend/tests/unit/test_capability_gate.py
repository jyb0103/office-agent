"""能力门禁：允许模型自己选线，但不许拿着不相干的技能/包/插件硬套。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.domain.capability_gate import check_capability
from app.domain.skill_router import register_provider


def _ctx(**kwargs):
    base = {"opened_skills": [], "skill_routes": [], "opened_packs": [], "pack_candidates": []}
    base.update(kwargs)
    return SimpleNamespace(**base)


@pytest.fixture
def skill_provider():
    register_provider(
        lambda: [
            {
                "name": "weekly-report",
                "title": "周报",
                "description": "把一周的工作进展整理成周报，按项目、问题、下周计划组织。",
                "triggers": ["周报", "汇报", "本周"],
                "category": "汇报",
                "enabled": True,
            },
            {
                "name": "contract-review",
                "title": "合同审阅",
                "description": "审阅合同条款、付款节点、违约责任与风险，给出修改建议。",
                "triggers": ["合同", "条款", "违约"],
                "category": "合同",
                "enabled": True,
            },
        ]
    )
    yield
    register_provider(None)


def _write_pack(directory: Path, pack_id: str, title: str, tags: list[str], summary: str) -> None:
    data = {
        "id": pack_id,
        "title": title,
        "category": "测试",
        "summary": summary,
        "tags": tags,
        "sections": [],
        "sources": [],
        "resources": [],
    }
    (directory / f"{pack_id}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_irrelevant_skill_is_blocked_with_candidates(skill_provider) -> None:
    decision = check_capability(
        "skill.open",
        {"name": "weekly-report"},
        message="帮我审一下这份采购合同",
        tool_ctx=_ctx(),
    )
    assert decision.allow is False
    assert decision.reason == "skill_irrelevant"
    assert any(item["name"] == "contract-review" for item in decision.candidates)


def test_skill_reason_or_route_can_override(skill_provider) -> None:
    by_reason = check_capability(
        "skill.open",
        {"name": "weekly-report", "reason": "我要把合同进展写进周报，先看模板"},
        message="帮我审一下这份采购合同",
        tool_ctx=_ctx(),
    )
    assert by_reason.allow is True

    by_route = check_capability(
        "skill.open",
        {"name": "weekly-report"},
        message="帮我审一下这份采购合同",
        tool_ctx=_ctx(skill_routes=["weekly-report"]),
    )
    assert by_route.allow is True


def test_disabled_skill_is_blocked(skill_provider) -> None:
    register_provider(
        lambda: [
            {
                "name": "weekly-report",
                "title": "周报",
                "description": "把一周的工作进展整理成周报。",
                "triggers": ["周报"],
                "category": "汇报",
                "enabled": False,
            }
        ]
    )
    decision = check_capability(
        "skill.open",
        {"name": "weekly-report"},
        message="帮我写周报",
        tool_ctx=_ctx(),
    )
    assert decision.allow is False
    assert decision.reason == "skill_disabled"


def test_pack_relevance_gate(tmp_path: Path, monkeypatch) -> None:
    _write_pack(
        tmp_path,
        "KB-WORD-01",
        "Word 排版：从页面到定稿",
        ["Word", "排版", "页面"],
        "把 Word 文档的页面、样式、段落和行距定成一套基线。",
    )
    _write_pack(
        tmp_path,
        "KB-MINUTES-01",
        "会议纪要：从记录到跟进",
        ["会议", "纪要", "待办"],
        "把会议记录整理成结论、待办和责任人明确的纪要。",
    )
    monkeypatch.setenv("OA_KNOWLEDGE_PACKS_DIR", str(tmp_path))
    ctx = _ctx()

    blocked = check_capability(
        "knowledge.pack",
        {"pack_id": "KB-MINUTES-01"},
        message="帮我把这份 Word 文档排一下版",
        tool_ctx=ctx,
    )
    assert blocked.allow is False
    assert blocked.reason == "pack_irrelevant"

    allowed = check_capability(
        "knowledge.pack",
        {"pack_id": "KB-MINUTES-01", "reason": "客户会议既要结论也要待办，先看骨架"},
        message="帮我把这份 Word 文档排一下版",
        tool_ctx=ctx,
    )
    assert allowed.allow is True

    opened = check_capability(
        "knowledge.pack",
        {"pack_id": "KB-MINUTES-01", "section": "结论"},
        message="帮我把这份 Word 文档排一下版",
        tool_ctx=_ctx(opened_packs=["KB-MINUTES-01"]),
    )
    assert opened.allow is True


def test_media_mutation_requires_media_input() -> None:
    # `extra["ext"]` 真实存的是不带点的 `png` —— 夹具照这个形态来，
    # 否则测试绿着、线上每个图片都被判成「没有素材」。
    blocked = check_capability(
        "media.edit_image",
        {"prompt": "调亮"},
        message="把这张图调亮",
        uploads=[],
        tool_ctx=_ctx(),
    )
    assert blocked.allow is False
    assert blocked.reason == "media_missing"

    allowed = check_capability(
        "media.edit_image",
        {"prompt": "调亮"},
        message="把这张图调亮",
        uploads=[SimpleNamespace(ext="png")],
        tool_ctx=_ctx(),
    )
    assert allowed.allow is True
    # 带点的老形态也得认
    assert (
        check_capability(
            "media.edit_image",
            {"prompt": "调亮"},
            message="把这张图调亮",
            uploads=[SimpleNamespace(ext=".PNG")],
            tool_ctx=_ctx(),
        ).allow
        is True
    )


def test_media_kind_must_match_the_tool() -> None:
    """手里只有视频时不许去改图，只有图片时不许去剪视频。"""
    video_only = [SimpleNamespace(ext="mp4")]
    assert (
        check_capability(
            "media.edit_image",
            {},
            message="把这张图调亮",
            uploads=video_only,
            tool_ctx=_ctx(),
        ).allow
        is False
    )
    assert (
        check_capability(
            "media.edit_video",
            {},
            message="把这段视频裁一下",
            uploads=video_only,
            tool_ctx=_ctx(),
        ).allow
        is True
    )

    image_only = [SimpleNamespace(ext="jpg")]
    assert (
        check_capability(
            "media.edit_video",
            {},
            message="把这段视频裁一下",
            uploads=image_only,
            tool_ctx=_ctx(),
        ).allow
        is False
    )


def test_render_video_does_not_need_any_upload() -> None:
    """从代码渲染不需要素材；不能要求先跑 code.run_python（它默认是关的）。"""
    decision = check_capability(
        "media.render_video",
        {"files": []},
        message="做一个 3 秒片头",
        uploads=[],
        called_tools=set(),
        tool_ctx=_ctx(),
    )
    assert decision.allow is True


class _FakeArtifacts:
    """只实现门禁用到的那一个方法。"""

    def __init__(self, items: dict[str, object]) -> None:
        self._items = items

    def get(self, artifact_id: str, include_deleted: bool = False):  # noqa: ARG002
        return self._items.get(artifact_id)


def test_freshly_rendered_video_can_be_edited_further() -> None:
    """本轮刚渲染出来的视频，应该能接着剪。

    真实事故：`media.render_video` 渲染成功后模型接着调 `media.edit_video` 微调，
    门禁只看上传清单 → 空 → media_missing，自己做的片子自己剪不了。
    """
    tool_ctx = _ctx(
        artifact_ids=["art_new_mp4"],
        artifacts=_FakeArtifacts(
            {"art_new_mp4": SimpleNamespace(filename="品牌片头-12s.mp4", extra={"ext": "mp4"})}
        ),
    )
    decision = check_capability(
        "media.edit_video",
        {"source": "品牌片头-12s.mp4"},
        message="把片尾再拖长一秒",
        uploads=[],
        tool_ctx=tool_ctx,
    )
    assert decision.allow is True
    assert decision.reason == "media_produced"


def test_produced_kind_still_has_to_match_the_tool() -> None:
    """产物也算素材，但类别得对得上：拿一张图去剪视频，还是得拦。"""
    tool_ctx = _ctx(
        artifact_ids=["art_img"],
        artifacts=_FakeArtifacts(
            {"art_img": SimpleNamespace(filename="裁好的方图.png", extra={"ext": "png"})}
        ),
    )
    assert (
        check_capability(
            "media.edit_video",
            {},
            message="把这段视频裁一下",
            uploads=[],
            tool_ctx=tool_ctx,
        ).allow
        is False
    )
    assert (
        check_capability(
            "media.edit_image",
            {},
            message="把这张图调亮",
            uploads=[],
            tool_ctx=tool_ctx,
        ).allow
        is True
    )


def test_thesis_tool_requires_thesis_signal() -> None:
    frame = SimpleNamespace(deliverable_kind="report")
    blocked = check_capability(
        "doc.format_thesis",
        {},
        message="帮我把这份周报排一下",
        tool_ctx=_ctx(),
        task_frame=frame,
    )
    assert blocked.allow is False
    assert blocked.reason == "not_thesis"

    allowed = check_capability(
        "doc.format_thesis",
        {},
        message="帮我把毕业论文按学校模板排版",
        tool_ctx=_ctx(),
        task_frame=frame,
    )
    assert allowed.allow is True


def test_write_is_blocked_while_a_question_is_pending() -> None:
    """已经判断「该问一句」时，不许一边问一边先把文件落盘。"""
    reading = SimpleNamespace(
        needs_confirm=True,
        question="这份周报是给老板看，还是给客户看？",
        ask_options=["给老板看", "给客户看"],
    )
    blocked = check_capability(
        "doc.generate_report",
        {},
        message="帮我写份周报",
        tool_ctx=_ctx(reading=reading),
    )
    assert blocked.allow is False
    assert blocked.reason == "clarification_pending"
    assert "给老板看" in blocked.hint
    assert "给客户看" in blocked.hint

    # 只读动作不受影响：先把材料看清楚，再问，是允许的。
    allowed = check_capability(
        "file.read",
        {},
        message="帮我写份周报",
        tool_ctx=_ctx(reading=reading),
    )
    assert allowed.allow is True
