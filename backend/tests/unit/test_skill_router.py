"""技能路由：可解释、可复现地挑候选。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.domain.skill_router import (  # noqa: E402
    register_provider,
    route_skills,
)

SKILLS = [
    {
        "name": "meeting-minutes",
        "title": "会议纪要",
        "description": "把会议速记整理成结论、待办和责任人",
        "triggers": ["会议纪要", "速记", "会议记录"],
        "category": "会议协作",
        "content": "## 步骤\n1. 通读\n2. 写结论",
        "enabled": True,
    },
    {
        "name": "thesis-format",
        "title": "论文格式",
        "description": "按学校规范调整论文封面、目录与参考文献格式",
        "triggers": ["论文格式", "参考文献", "封面"],
        "category": "论文写作",
        "content": "## 步骤\n1. 查规范",
        "enabled": True,
    },
    {
        "name": "disabled-skill",
        "title": "停用技能",
        "description": "已经被停用的技能，不应出现在候选里",
        "triggers": ["停用"],
        "category": "测试",
        "content": "x",
        "enabled": False,
    },
    {
        "name": "audio-to-text",
        "title": "录音转文字成稿",
        "description": "把录音整理成能直接用的文字稿，含分段、校对和格式输出",
        "triggers": ["录音转文字", "语音转写", "录音整理成文字", "听写稿"],
        "category": "文件处理",
        "content": "## 步骤\n1. 转写\n2. 校对",
        "enabled": True,
    },
]


def setup_module() -> None:
    register_provider(lambda: SKILLS)


def teardown_module() -> None:
    register_provider(None)


def test_routes_by_trigger_and_explains() -> None:
    hits = route_skills("帮我把这份会议记录整理成会议纪要", top_k=2)
    assert hits
    assert hits[0].skill.name == "meeting-minutes"
    assert any("触发词" in reason for reason in hits[0].reasons)


def test_disabled_skill_is_excluded() -> None:
    hits = route_skills("停用 技能 测试")
    assert all(hit.skill.name != "disabled-skill" for hit in hits)


def test_thesis_query_routes_to_thesis_skill() -> None:
    hits = route_skills("参考文献格式怎么排", top_k=2)
    assert hits[0].skill.name == "thesis-format"


def test_empty_message_returns_nothing() -> None:
    assert route_skills("   ") == []


def test_tolerates_one_word_difference_in_trigger() -> None:
    """换一个字还是得认出来：触发词「录音转文字」，用户说「录音转成文字」。

    以前只做整词 substring，差一个字就整条漏掉，用户得自己知道该说什么才命中。
    """
    hits = route_skills("把这段录音转成文字并整理纪要", top_k=3)
    assert hits
    assert hits[0].skill.name == "audio-to-text"
    assert any("触发词覆盖" in reason for reason in hits[0].reasons)


def test_one_shared_bigram_is_not_enough() -> None:
    """只撞上一个二元组的不能算命中，否则「文字」两个字就能匹配半个技能库。"""
    assert route_skills("这段文字太长", top_k=3) == []
