"""按内容选 BGM 与混音结果的基础约束。

2026-12-23 用户提出「根据视频内容适当的添加 BGM」：这里锁住内置曲库完整、
内容关键词能挑对气质、以及混音后音轨长度与原片一致。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from app.tools.builtin.bgm import (
    BGM_STYLES,
    _probe_video,
    bgm_file,
    choose_bgm,
    mix_bgm,
    select_bgm,
)


def test_builtin_library_has_every_track_on_disk():
    assert len(BGM_STYLES) >= 6
    for style_id in BGM_STYLES:
        path = bgm_file(style_id)
        assert path.is_file(), f"{style_id} 缺少 {path}"
        assert path.stat().st_size > 100_000


def test_auto_selects_by_video_content():
    assert select_bgm("auto", "洛阳历史文化与城市文旅宣传片，古都、非遗")[0] == "guofeng"
    assert select_bgm("auto", "新品发布会，科技产品与数据汇报")[0] == "tech"
    assert select_bgm("auto", "校园美食探店 vlog，周末露营")[0] == "light"
    assert select_bgm("auto", "马拉松赛事与运动健身活力快剪")[0] == "upbeat"
    assert select_bgm("auto", "城市航拍纪录片，壮丽山河与时代变迁")[0] == "cinematic"
    assert select_bgm("auto", "毕业旅行，温暖回忆与陪伴成长")[0] == "warm"


def test_explicit_mood_overrides_content():
    assert select_bgm("古风", "科技产品发布会")[0] == "guofeng"
    assert select_bgm("欢快", "纪录片")[0] == "upbeat"
    assert select_bgm("cinematic", "")[0] == "cinematic"


def test_no_clue_falls_back_to_light_and_explains():
    style, reason = select_bgm("auto", "")
    assert style == "light"
    assert "轻松明亮" in reason


def test_model_guessed_cinematic_does_not_hijack_different_content():
    """模型曾把所有视频的 mood 都填成 cinematic；用户没点名风格时必须按内容重选。"""
    style, reason = choose_bgm(
        "cinematic",
        "老虎习性科普短片：独居、条纹、游泳、夜行、领地与保护，画面是深色系的自然纪录风格 老虎习性科普_成片.mp4",
        "生成一段科普老虎习性的科普视频",
    )
    assert style == "light"
    assert "科普" in reason


def test_auto_styles_differ_by_video_type():
    cases = [
        ("洛阳历史文化与城市文旅宣传片，古都、非遗 洛阳文旅宣传片.mp4", "做一个洛阳文旅宣传片", "guofeng"),
        ("周口师范学院招生宣传片：1600亩校园、66个本科专业、2.49万在校生，面向高考考生与家长", "做一个招生宣传片", "upbeat"),
        ("AI的七十年科普短片：人工智能发展历程与关键技术", "生成AI科普视频", "tech"),
        ("校园美食探店 vlog，周末露营", "剪一个周末探店视频", "light"),
        ("马拉松赛事与运动健身活力快剪", "做一个运动快剪", "upbeat"),
        ("毕业旅行，温暖回忆与陪伴成长", "做一个毕业旅行纪念视频", "warm"),
    ]
    picked = {
        choose_bgm("cinematic", context, user_message)[0]
        for context, user_message, _expected in cases
    }
    # 同样的曲库最终应至少分出 4 种气质，不能再全是 cinematic
    assert len(picked) >= 4
    assert "cinematic" not in picked
    for context, user_message, expected in cases:
        assert choose_bgm("cinematic", context, user_message)[0] == expected


def test_explicit_user_request_still_honors_mood():
    style, reason = choose_bgm("古风", "科技产品发布会，数据汇报", "给这个视频配个古风背景音乐")
    assert style == "guofeng"
    assert "指定风格" in reason


def test_user_content_words_alone_do_not_count_as_bgm_request():
    """用户说「科技产品视频」只是在描述片子，不是点名要科技风配乐；仍应由内容推断。"""
    style, _ = choose_bgm("cinematic", "校园美食探店 vlog，周末露营", "剪一个周末探店视频")
    assert style == "light"


def _ffmpeg() -> str:
    from app.tools.builtin.media import _ffmpeg_exe

    return _ffmpeg_exe()


def test_mix_bgm_keeps_duration_and_adds_audio(tmp_path: Path):
    ffmpeg = _ffmpeg()
    if not ffmpeg:
        return
    source = tmp_path / "silent.mp4"
    subprocess.run(  # noqa: S603
        [
            ffmpeg, "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=navy:s=320x180:d=2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
        ],
        check=True,
    )
    target = tmp_path / "with_bgm.mp4"
    error = mix_bgm(source, target, "light", span=2.0, has_audio=False)
    assert error == ""
    assert target.is_file() and target.stat().st_size > 4096
    span, has_audio = _probe_video(target)
    assert has_audio is True
    assert abs(span - 2.0) < 0.35