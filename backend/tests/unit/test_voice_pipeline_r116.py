"""R116 回归：旁白自然度链路与 R115 视频标准提示词。

覆盖不联网的纯函数与提示词约束；真实 TTS 合成与混音在预览目录单独验收。
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from app.tools.builtin import voice as voice_mod
from app.tools.builtin.voice import (
    VOICE_PIPELINE_VERSION,
    _prepare_speech_text,
    _read_voice_meta,
    _voice_fingerprint,
    _write_voice_meta,
    dub_video,
    synthesize_voice,
)


def test_prepare_speech_text_turns_symbols_into_natural_pauses() -> None:
    raw = "## 一行代码·能走多远？\nAI/Web 开发；报名：www.boxuegu.com/match → 现在"
    out = _prepare_speech_text(raw)
    assert "##" not in out
    assert "AI、Web" in out
    assert "www.boxuegu.com/match" in out  # 网址里的斜杠不能被吃掉
    assert "；" not in out and "：" not in out and "·" not in out and "→" not in out
    assert out.endswith("。")


def test_prepare_speech_text_keeps_question_and_exclamation() -> None:
    assert _prepare_speech_text("你准备好了吗？") == "你准备好了吗？"
    assert _prepare_speech_text("现在开始！") == "现在开始！"
    assert _prepare_speech_text("   ") == ""


def test_voice_fingerprint_changes_with_pitch_and_pipeline_version() -> None:
    a = _voice_fingerprint("female", "zh-CN-XiaoxiaoNeural", -1, 0, "你好。")
    b = _voice_fingerprint("female", "zh-CN-XiaoxiaoNeural", -1, 2, "你好。")
    c = _voice_fingerprint("female", "zh-CN-XiaoxiaoNeural", 0, 0, "你好。")
    d = _voice_fingerprint("female", "zh-CN-XiaoxiaoNeural", -1, 0, "你好。")
    assert a != b and a != c and a == d
    assert VOICE_PIPELINE_VERSION


def test_voice_meta_roundtrip(tmp_path: Path) -> None:
    wav = tmp_path / "voice_test.wav"
    _write_voice_meta(wav, {"engine": "edge-tts", "voice": "zh-CN-YunxiNeural"})
    assert _read_voice_meta(wav)["voice"] == "zh-CN-YunxiNeural"
    assert _read_voice_meta(tmp_path / "missing.wav") == {}


def test_voice_tools_expose_new_naturalness_params() -> None:
    sig = inspect.signature(synthesize_voice)
    assert "pitch" in sig.parameters and "rate" in sig.parameters
    assert "music" in inspect.signature(dub_video).parameters


def test_sapi_fallback_cache_is_not_reused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = "你好。"
    fp = _voice_fingerprint("male", "zh-CN-YunxiNeural", -1, 0, body)
    target = tmp_path / f"voice_{fp}.wav"
    target.write_bytes(b"0" * 2048)
    _write_voice_meta(target, {"engine": "sapi", "voice": "Microsoft Kangkang"})
    monkeypatch.setattr(voice_mod, "_media_dir", lambda: tmp_path)
    monkeypatch.setattr(voice_mod, "_public_dir", lambda: tmp_path)

    def fake_edge(_body: str, _name: str, _rate: int, out: Path, pitch: int = 0) -> str:
        out.write_bytes(b"1" * 2048)
        return ""

    monkeypatch.setattr(voice_mod, "_synthesize_edge", fake_edge)

    class _Ctx:
        audio_outputs: list[str] = []

    res = voice_mod.synthesize_voice(_Ctx(), body, voice="male", rate=-1, pitch=0)
    assert res["ok"] is True
    assert res["engine"] == "edge-tts"
    assert res["voice"] == "zh-CN-YunxiNeural"
    assert not res.get("cached")


def test_video_prompt_pack_has_r115_and_voice_naturalness_rules() -> None:
    root = Path(__file__).resolve().parents[2] / "app" / "prompts"
    body = (root / "packs" / "video-production.md").read_text(encoding="utf-8")
    assert len(body) < 3600
    assert "先做导演，再选技巧" in body
    assert "单素材多镜头" in body
    assert "不原样重复同一张" in body
    assert "R115" in body
    assert "kit.tsx" in body and "scene_*.tsx" in body
    assert "female" in body and "male" in body and "rate" in body
    assert 'music="none"' in body
    system = (root / "system.md").read_text(encoding="utf-8")
    assert "不默认图片轮播" in system
    assert "R115" in system
    assert "music=\"none\"" in system