"""旁白音色的语言选择 / 文案清理。

2026-12-22：用户反馈成片旁白生硬。根因之一是 .venv 没装 edge-tts 一直退回 SAPI，
且英文旁白用了中文音色。这里锁住「按语言选母语神经音色」与朗读前清理规则。
"""

from __future__ import annotations

from app.tools.builtin.voice import (
    EDGE_VOICES,
    clean_for_speech,
    detect_language,
    pick_edge_voice,
    split_sentences,
)


def test_chinese_text_uses_chinese_neural_voice():
    lang, voice = pick_edge_voice("本周我们完成了三件事：对齐需求、上线灰度、复盘指标。", "female")
    assert lang == "zh"
    assert voice == "zh-CN-XiaoxiaoNeural"


def test_english_text_switches_to_english_voice():
    lang, voice = pick_edge_voice(
        "Shadowing takes only fifteen minutes a day. Listen first, then read along.",
        "female",
    )
    assert lang == "en"
    assert voice == "en-US-AvaNeural"


def test_mixed_chinese_with_english_terms_stays_chinese():
    text = "Shadowing（影子跟读）每天只要十五分钟，先听一遍再看原文跟读。"
    assert detect_language(text) == "zh"


def test_voice_keys_map_to_male_and_female_variants():
    assert pick_edge_voice("你好，欢迎收听。", "male") == ("zh", "zh-CN-YunxiNeural")
    assert pick_edge_voice("你好，欢迎收听。", "male2") == ("zh", "zh-CN-YunjianNeural")
    assert pick_edge_voice("Welcome to the show.", "male") == ("en", "en-US-AndrewNeural")


def test_unknown_voice_key_falls_back_to_default_female():
    assert pick_edge_voice("你好", "robot")[1] == EDGE_VOICES["zh"]["female"]
    assert pick_edge_voice("Hello there, welcome aboard.", "robot")[1] == EDGE_VOICES["en"]["female"]


def test_clean_for_speech_strips_markdown_and_emoji():
    raw = "## 小标题\n\n- **重点**：看[官网](https://example.com) 🎉\n- `shadowing` 每天 15 分钟"
    cleaned = clean_for_speech(raw)
    assert "**" not in cleaned
    assert "##" not in cleaned
    assert "https://" not in cleaned
    assert "🎉" not in cleaned
    assert "重点" in cleaned
    assert "shadowing" in cleaned
    assert "\n- " not in cleaned


def test_split_sentences_keeps_decimals_and_punctuation():
    text = "洛阳，一座把一亿五千万人次请进来的城。2024 年，全市接待游客 1.53 亿人次。"
    parts = split_sentences(text)
    assert parts == [
        "洛阳，一座把一亿五千万人次请进来的城。",
        "2024 年，全市接待游客 1.53 亿人次。",
    ]


def test_split_sentences_english_and_multiline():
    text = "Shadowing takes fifteen minutes a day. Four steps: listen, read, shadow!\nNo partner? Talk to yourself."
    assert split_sentences(text) == [
        "Shadowing takes fifteen minutes a day.",
        "Four steps: listen, read, shadow!",
        "No partner?",
        "Talk to yourself.",
    ]


def test_split_sentences_single_sentence_without_end_mark():
    assert split_sentences("洛阳欢迎你") == ["洛阳欢迎你"]
    assert split_sentences("   ") == []