"""R74 视频导演统筹：克制使用复杂转场/强运镜，按风格限额且不相邻，信息页保持稳定。"""

from __future__ import annotations

from pathlib import Path

from app.services import video_director
from app.services.video_templates import normalize_spec, pacing_summary


def _spec(style: str, scenes: list[dict] | None = None, **extra: object) -> dict:
    base_scenes = scenes or [
        {"type": "cover", "title": "封面"},
        {"type": "point", "title": "一", "bullets": ["甲", "乙"]},
        {"type": "image", "title": "二"},
        {"type": "quote", "quote": "三"},
        {"type": "outro", "title": "片尾"},
    ]
    return {"title": "导演测试", "style": style, "aspect": "16:9", "scenes": base_scenes, **extra}


def test_calm_style_keeps_only_one_non_adjacent_flashy_transition() -> None:
    scenes = [
        {"type": "cover", "title": "封面"},
        {"type": "point", "title": "甲", "transition": "flip", "camera": "orbit"},
        {"type": "image", "title": "乙", "transition": "glitch", "camera": "handheld"},
        {"type": "point", "title": "丙", "transition": "zoom-blur", "camera": "pan-left"},
        {"type": "outro", "title": "片尾", "transition": "flash"},
    ]
    norm = normalize_spec("promo", _spec("ancient", scenes))
    by_type = norm["scenes"]
    # 短片全片只保留 1 个炫技转场，且优先留给画面页（image）而不是文字页/片尾
    assert by_type[1].get("transition") == "fade"
    assert by_type[2].get("transition") == "glitch"
    assert by_type[3].get("transition") == "fade"
    assert by_type[4].get("transition") == "fade"
    # 信息页强运镜降为固定；画面页 handheld 是全片唯一强运镜，保留
    assert by_type[1].get("camera") == "static"
    assert by_type[2].get("camera") == "handheld"
    assert by_type[3].get("camera") == "static"
    director = norm["director"]
    assert director["style_energy"] == "restrained"
    assert director["transition_budget"] == 1
    assert director["adjusted"] is True
    assert any("预算" in item for item in director["notes"])
    assert any("固定镜头" in item for item in director["notes"])


def test_short_expressive_style_keeps_only_one_peak() -> None:
    scenes = [
        {"type": "cover", "title": "封面"},
        {"type": "point", "title": "甲", "transition": "flip"},
        {"type": "image", "title": "乙", "transition": "glitch"},
        {"type": "image", "title": "丙", "transition": "zoom-blur"},
        {"type": "outro", "title": "片尾", "transition": "flash"},
    ]
    norm = normalize_spec("social", _spec("comic", scenes))
    kinds = [scene.get("transition") for scene in norm["scenes"]]
    showy_positions = [i for i, kind in enumerate(kinds) if kind in video_director.FLASHY_TRANSITIONS]
    # 10 秒上下的漫画短片：全片只留 1 个记忆点，优先画面页的 glitch
    assert showy_positions == [2]
    assert norm["director"]["style_energy"] == "expressive"
    assert norm["director"]["transition_budget"] == 1
    assert any("短片最多 1 个" in item for item in norm["director"]["notes"])


def test_long_expressive_style_allows_two_non_adjacent() -> None:
    scenes = [
        {"type": "cover", "title": "封面", "duration": 4},
        {"type": "point", "title": "甲", "transition": "flip", "duration": 4},
        {"type": "image", "title": "乙", "transition": "glitch", "duration": 4},
        {"type": "image", "title": "丙", "transition": "zoom-blur", "duration": 4},
        {"type": "point", "title": "丁", "transition": "flash", "duration": 4},
        {"type": "outro", "title": "片尾", "duration": 4},
    ]
    norm = normalize_spec("social", _spec("comic", scenes, duration=24))
    kinds = [scene.get("transition") for scene in norm["scenes"]]
    showy_positions = [i for i, kind in enumerate(kinds) if kind in video_director.FLASHY_TRANSITIONS]
    assert norm["director"]["transition_budget"] == 2
    assert len(showy_positions) == 2
    assert all(b - a >= 2 for a, b in zip(showy_positions, showy_positions[1:]))


def test_root_flashy_transition_becomes_single_peak_moment() -> None:
    spec = {
        "title": "顶层转场测试",
        "style": "cinematic",
        "aspect": "16:9",
        "transition": "glitch",
        "scenes": [
            {"type": "cover", "title": "封面"},
            {"type": "point", "title": "要点", "bullets": ["甲"]},
            {
                "type": "montage",
                "title": "快剪",
                "clips": [{"title": "一"}, {"title": "二"}],
            },
            {"type": "outro", "title": "片尾"},
        ],
    }
    norm = normalize_spec("promo", spec)
    assert "transition" not in norm  # 不再全片套用
    types = [scene["type"] for scene in norm["scenes"]]
    assert types == ["cover", "point", "montage", "outro"]
    assert norm["scenes"][2].get("transition") == "glitch"
    assert "transition" not in norm["scenes"][1]
    assert norm["director"]["kept"] == ["scene3:glitch"]
    assert any("只保留在镜头 3" in item for item in norm["director"]["notes"])


def test_montage_clip_transitions_are_budgeted() -> None:
    scenes = [
        {"type": "cover", "title": "封面"},
        {
            "type": "montage",
            "title": "快剪",
            "clips": [
                {"title": "一", "transition": "flash"},
                {"title": "二", "transition": "glitch"},
                {"title": "三", "transition": "diagonal"},
            ],
        },
        {"type": "outro", "title": "片尾"},
    ]
    calm = normalize_spec("promo", _spec("ancient", scenes))
    calm_clips = calm["scenes"][1]["clips"]
    assert all("transition" not in clip for clip in calm_clips)

    # 短片漫画快剪内部也一律硬切/默认轻转场，不保留内部炫技小转场
    short_expressive = normalize_spec("social", _spec("comic", scenes))
    assert all("transition" not in clip for clip in short_expressive["scenes"][1]["clips"])

    long_scenes = [
        {"type": "cover", "title": "封面", "duration": 4},
        {
            "type": "montage",
            "title": "快剪",
            "duration": 4,
            "clips": [
                {"title": "一", "transition": "flash"},
                {"title": "二", "transition": "glitch"},
                {"title": "三", "transition": "diagonal"},
            ],
        },
        {"type": "image", "title": "图", "duration": 4},
        {"type": "image", "title": "图二", "duration": 4},
        {"type": "image", "title": "图三", "duration": 4},
        {"type": "outro", "title": "片尾", "duration": 4},
    ]
    expressive = normalize_spec("social", _spec("comic", long_scenes, duration=24))
    exp_clips = expressive["scenes"][1]["clips"]
    assert exp_clips[0].get("transition") == "flash"
    assert all("transition" not in clip for clip in exp_clips[1:])


def test_strong_camera_is_capped_across_film() -> None:
    scenes = [
        {"type": "cover", "title": "封面", "camera": "orbit"},
        {"type": "image", "title": "图", "camera": "handheld"},
        {"type": "outro", "title": "片尾", "camera": "orbit"},
    ]
    norm = normalize_spec("promo", _spec("cinematic", scenes))
    # 克制型风格全片强运镜预算 1：封面 orbit 保留，其余降档
    assert norm["scenes"][0].get("camera") == "orbit"
    assert norm["scenes"][1].get("camera") == "push-in"
    assert norm["scenes"][2].get("camera") == "static"
    notes = " ".join(norm["director"]["notes"])
    assert "强运镜预算" in notes


def test_director_summary_and_tsx_defaults_are_restrained() -> None:
    norm = normalize_spec(
        "promo",
        _spec(
            "cinematic",
            [
                {"type": "cover", "title": "封面"},
                {"type": "image", "title": "图", "transition": "flash"},
                {"type": "image", "title": "图二", "transition": "glitch"},
                {"type": "outro", "title": "片尾"},
            ],
        ),
    )
    summary = video_director.director_summary(norm)
    assert "导演统筹已收敛过量技巧" in summary

    tsx = Path(__file__).resolve().parents[2].joinpath("app", "templates", "video", "deck_root.tsx").read_text(
        encoding="utf-8"
    )
    # 自动默认转场池不再循环 whip/glitch/flash 等炫技组合
    assert '["whip-left", "zoom-blur", "slide-up", "flash", "glitch", "zoom"]' not in tsx
    assert '["zoom-blur", "slide-left", "flash", "glitch", "diagonal", "whip-left"]' not in tsx
    assert "defaultClipPool" in tsx and "TEXT_HEAVY_TYPES" in tsx
    # 转场以分镜名义起点为基准：场景不再提前 leadBefore 进场（否则配音按 at 混入会慢半拍），
    # 改为当前场景尾部延长 leadAfter 与下一镜进场重叠，重叠量仍只有一份。
    assert "const from = active;" in tsx
    assert "const frames = Math.max(1, dur + leadAfter);" in tsx
    assert "const from = Math.max(0, active - leadBefore);" not in tsx
    assert "fast?: boolean;" in tsx


def test_too_short_scene_durations_lifted_to_readable_hold() -> None:
    """模型给 7 秒短片压出 1.2–2.4s 的碎切分镜时，节奏校验托到可读停留而不是照单全收。"""
    scenes = [
        {"type": "cover", "title": "封面", "duration": 1.3},
        {"type": "montage", "title": "快剪", "duration": 4.0, "clips": [{"title": "一"}, {"title": "二"}]},
        {"type": "outro", "title": "片尾", "duration": 1.0},
    ]
    norm = normalize_spec("social", _spec("comic", scenes))
    durations = [scene["duration"] for scene in norm["scenes"]]
    # 封面 ≥2.0s、双段快剪 2×1.2=2.4s 已满足 4.0s 保持、片尾 ≥1.6s
    assert durations == [2.0, 4.0, 1.6]
    assert norm["pacing"]["adjusted"] is True
    assert any("保证画面停留可读" in note for note in norm["pacing"]["notes"])

    # 总时长本来就不够时，被托底的镜头不再为了凑 6s 反被压缩
    short_total = normalize_spec(
        "social",
        _spec(
            "comic",
            [
                {"type": "cover", "title": "封面", "duration": 1.2},
                {"type": "montage", "title": "快剪", "duration": 2.0, "clips": [{"title": "一"}]},
                {"type": "outro", "title": "片尾", "duration": 1.0},
            ],
        ),
    )
    short_durations = [scene["duration"] for scene in short_total["scenes"]]
    assert short_durations == [2.0, 2.4, 1.6]
    assert abs(sum(short_durations) - 6.0) < 0.01
def test_v2_star_camping_short_cuts_are_calmed_into_fast_slow_rhythm() -> None:
    """R75 用户反馈：7.8s 成片里 3 段快剪每段只有 0.8s、整片切得太碎。

    节奏保护把镜头托到可读停留：封面 2.0s、双屏 2.4s、3 段快剪 3.6s（每段 1.2s）、
    片尾 1.6s，总时长 9.6s；快剪仍是全片最快段，但不再一闪而过。
    """
    spec = _spec(
        "comic",
        [
            {"type": "cover", "title": "周末露营装备", "duration": 1.9},
            {"type": "split", "title": "精装版 vs 真实版", "duration": 2.1, "left": {"title": "出发前", "caption": "47 件"}, "right": {"title": "到营地", "caption": "3 件"}},
            {
                "type": "montage",
                "title": "装备真相",
                "duration": 2.4,
                "clips": [{"title": "帐篷"}, {"title": "篝火"}, {"title": "回家"}],
            },
            {"type": "outro", "title": "周末别宅", "duration": 1.4},
        ],
    )
    norm = normalize_spec("social", spec)
    durations = [scene["duration"] for scene in norm["scenes"]]
    assert durations == [2.0, 2.4, 3.6, 1.6]
    assert sum(durations) == 9.6
    pacing = norm["pacing"]
    assert pacing["adjusted"] is True
    assert pacing["montage_clip_min"] == 1.2
    assert pacing["total_seconds"] == 9.6
    assert pacing["rhythm"] == durations
    assert any("3 段" in note for note in pacing["notes"])
    assert "快慢并进" in pacing_summary(norm)

    # 原本就够长的镜头不被改动
    calm = normalize_spec(
        "social",
        _spec(
            "cinematic",
            [
                {"type": "cover", "title": "封面", "duration": 3.0},
                {"type": "image", "title": "画面", "duration": 4.0},
                {"type": "outro", "title": "片尾", "duration": 2.0},
            ],
        ),
    )
    assert [scene["duration"] for scene in calm["scenes"]] == [3.0, 4.0, 2.0]
    assert calm["pacing"]["adjusted"] is False
    assert pacing_summary(calm) == ""
