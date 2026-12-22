"""R77 参考片剪辑语法内化：六档剪辑风格、音乐节拍对齐、pulse 卡点与提示词包。"""

from __future__ import annotations

import json
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import prompt_packs, video_editing
from app.services.video_director import apply_pacing_guard, director_summary
from app.services.video_templates import normalize_spec


def _write_click_track(path: Path, bpm: int = 120, seconds: int = 8, sr: int = 22050) -> Path:
    y = np.zeros(sr * seconds, dtype=np.float32)
    rs = np.random.RandomState(1)
    beat = 60.0 / bpm
    t = 0.0
    while t < seconds:
        start = int(t * sr)
        n = min(int(0.03 * sr), len(y) - start)
        if n <= 0:
            break
        env = np.exp(-np.linspace(0, 6, n))
        y[start : start + n] += 0.8 * env * rs.randn(n).astype(np.float32)
        t += beat
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    return path


def _spec(style: str, scenes: list[dict], **extra: object) -> dict:
    return {"title": "剪辑语法测试", "style": style, "aspect": "9:16", "scenes": scenes, **extra}


def test_edit_style_resolution_and_inference() -> None:
    assert video_editing.normalize_edit_style("节拍卡点") == "beat_pulse"
    assert video_editing.normalize_edit_style("闪白分屏") == "split_flash"
    assert video_editing.normalize_edit_style("遮罩转场") == "mask_transition"
    # 未知描述不再返回空串，而是生成稳定的 gen id；自动匹配也只产出自动 id，不查固定片型关键词。
    unknown_id = video_editing.normalize_edit_style("乱写")
    assert unknown_id.startswith("gen:")
    assert video_editing.infer_edit_style("tutorial", "cinematic").startswith("auto:")
    assert video_editing.infer_edit_style("tutorial", "cinematic") == video_editing.infer_edit_style("tutorial", "cinematic")

    norm = normalize_spec(
        "social",
        _spec(
            "cinematic",
            [{"type": "cover", "title": "封面"}, {"type": "image", "title": "图"}, {"type": "outro", "title": "片尾"}],
            edit_style="旅行闪白",
        ),
    )
    # 特征原子按词叠加识别，未收录写法也能落到对应剪辑特征，不让非法值打断渲染。
    assert norm["editing"]["id"] == "split_flash"
    assert norm["editing"]["inferred"] is False

    explicit = normalize_spec(
        "social",
        _spec(
            "cinematic",
            [{"type": "cover", "title": "封面"}, {"type": "image", "title": "图"}, {"type": "outro", "title": "片尾"}],
            edit_style="闪白分屏",
        ),
    )
    assert explicit["editing"]["id"] == "split_flash"
    assert explicit["editing"]["inferred"] is False
    assert "关键词" in explicit["editing"]["text"] and "字/屏" in explicit["editing"]["text"]
    # 任意未收录组合词也不报错，按哈希投射成稳定剪辑基因。
    custom = normalize_spec(
        "social",
        _spec(
            "极光材质",
            [{"type": "cover", "title": "封面"}, {"type": "outro", "title": "片尾"}],
            edit_style="未知剪辑词甲+未知剪辑词乙",
        ),
    )
    assert custom["editing"]["id"].startswith("mix:")
    assert custom["editing"]["unknown_terms"]


def test_bpm_estimator_and_montage_beat_alignment(tmp_path: Path) -> None:
    audio = _write_click_track(tmp_path / "click_120.wav", bpm=120)
    detected = video_editing.estimate_bpm(str(audio))
    assert detected is not None
    assert 118.5 <= detected["bpm"] <= 121.5
    assert detected["confidence"] >= 0.9

    norm = normalize_spec(
        "social",
        _spec(
            "comic",
            [
                {"type": "cover", "title": "封面", "duration": 2.0},
                {
                    "type": "montage",
                    "title": "快剪",
                    "duration": 2.4,
                    "camera": "pulse",
                    "clips": [{"title": "一"}, {"title": "二"}, {"title": "三"}],
                },
                {"type": "outro", "title": "片尾", "duration": 1.6},
            ],
            edit_style="beat_pulse",
            beat_sync=True,
            audio="click_120.wav",
        ),
    )
    info = video_editing.apply_beat_sync(norm, str(audio))
    assert info["enabled"] is True
    assert info["source"] == "audio"
    assert 118.5 <= info["bpm"] <= 121.5
    # 120 BPM 每拍 0.5s；3 段快剪每段 3 拍（1.5s）既 >=1.2s 又可落在拍点上。
    assert norm["scenes"][1]["duration"] == pytest.approx(4.5, abs=0.05)
    assert info["aligned"][0]["beats_per_clip"] == 3
    assert "4.50s" in video_editing.beat_sync_summary(norm)

    # 重新托底后 pacing 的 rhythm/total 要跟着节拍对齐后的时长走。
    apply_pacing_guard(norm)
    assert norm["pacing"]["rhythm"][1] == pytest.approx(4.5, abs=0.05)
    assert norm["pacing"]["total_seconds"] == pytest.approx(8.1, abs=0.05)


def test_beat_sync_without_audio_does_not_force_cuts() -> None:
    norm = normalize_spec(
        "social",
        _spec(
            "comic",
            [
                {"type": "cover", "title": "封面", "duration": 2.0},
                {"type": "montage", "title": "快剪", "duration": 2.4, "clips": [{"title": "一"}, {"title": "二"}, {"title": "三"}]},
                {"type": "outro", "title": "片尾", "duration": 1.6},
            ],
            beat_sync=True,
        ),
    )
    info = video_editing.apply_beat_sync(norm, None)
    assert info["enabled"] is False
    # 节奏托底已把 3 段快剪抬到 3.6s；没有音频时不再二次改动时长。
    assert norm["scenes"][1]["duration"] == 3.6
    assert video_editing.beat_sync_summary(norm) == ""


def test_explicit_bpm_syncs_without_audio_file() -> None:
    norm = normalize_spec(
        "social",
        _spec(
            "comic",
            [
                {"type": "cover", "title": "封面", "duration": 2.0},
                {"type": "montage", "title": "快剪", "duration": 2.4, "clips": [{"title": "一"}, {"title": "二"}]},
                {"type": "outro", "title": "片尾", "duration": 1.6},
            ],
            beat_sync=True,
            bpm=100,
        ),
    )
    info = video_editing.apply_beat_sync(norm, None)
    assert info["enabled"] is True and info["source"] == "manual"
    # 100 BPM 每拍 0.6s；两段各 2 拍 = 1.2s，正好满足最短停留，不把快剪拉长。
    assert norm["scenes"][1]["duration"] == pytest.approx(2.4, abs=0.05)


def test_pulse_camera_is_allowed_on_montage_and_downgraded_elsewhere() -> None:
    norm = normalize_spec(
        "social",
        _spec(
            "cinematic",
            [
                {"type": "cover", "title": "封面", "camera": "pulse"},
                {"type": "image", "title": "图", "camera": "pulse"},
                {"type": "montage", "title": "快剪", "camera": "pulse", "clips": [{"title": "一"}, {"title": "二"}]},
                {"type": "outro", "title": "片尾"},
            ],
        ),
    )
    assert norm["scenes"][0]["camera"] == "push-in"
    assert norm["scenes"][1]["camera"] == "push-in"
    assert norm["scenes"][2]["camera"] == "pulse"
    assert any("卡点缩放" in note for note in norm["director"]["notes"])
    assert "导演统筹已收敛过量技巧" in director_summary(norm)

    norm2 = normalize_spec(
        "social",
        _spec(
            "cinematic",
            [
                {"type": "cover", "title": "封面"},
                {"type": "point", "title": "要点", "bullets": ["甲"], "camera": "pulse"},
                {"type": "outro", "title": "片尾"},
            ],
        ),
    )
    assert norm2["scenes"][1]["camera"] == "static"


def test_deck_template_supports_pulse_and_audio_fade() -> None:
    tsx = Path(__file__).resolve().parents[2].joinpath("app", "templates", "video", "deck_root.tsx").read_text(
        encoding="utf-8"
    )
    assert 'move === "pulse"' in tsx
    assert 'camMode === "pulse"' in tsx
    assert "audioVolume" in tsx
    assert "volume={audioVolume}" in tsx
    assert "SPEC.audio ? <Audio" in tsx


def test_prompt_pack_contains_reference_editing_grammar() -> None:
    packs = {pack.id: pack for pack in prompt_packs.load_packs()}
    body = packs["video-production"].body
    assert len(body) < 3600
    for key in ("参考片剪辑语法", "beat_sync", "pulse", "iris", "关键词 4–8 字", "单素材多镜头", "先做导演，再选技巧"):
        assert key in body


def test_create_video_applies_beat_sync_before_render(monkeypatch, tmp_path: Path) -> None:
    from app.services import media_render
    from app.tools.builtin import video as video_tool

    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    audio_path = _write_click_track(tmp_path / "click_120.wav", bpm=120)
    captured: dict[str, object] = {}

    class _Storage:
        def new_artifact_path(self, filename: str) -> Path:
            return tmp_path / filename

    class _Artifacts:
        items: list[object] = []

        def add(self, item: object) -> None:
            self.items.append(item)

        def list(self, thread_id: str = "", limit: int = 200):
            return self.items[:limit]

    class _Ctx:
        thread_id = "t1"
        run_id = "r1"
        trace_id = "x"
        settings = SimpleNamespace()
        artifacts = _Artifacts()
        storage = _Storage()
        uploads = [SimpleNamespace(path=str(audio_path), filename="click_120.wav", ext="wav", artifact_id="a1")]
        audio_outputs: list[object] = []
        compose_probes: dict[str, object] = {}

        def register_artifact(self, artifact: object) -> None:
            pass

    def fake_render(files: object, *, output_path: Path, assets: object = None, **_kwargs: object) -> object:
        captured["files"] = files
        captured["assets"] = assets
        Path(output_path).write_bytes(b"mp4")
        return SimpleNamespace(
            output_path=Path(output_path),
            width=1080,
            height=1920,
            fps=30,
            duration_in_frames=240,
            duration_sec=8.0,
            elapsed_ms=12,
        )

    monkeypatch.setattr(media_render, "render_composition", fake_render)
    result = video_tool.create_video(
        _Ctx(),
        template="social",
        spec={
            "title": "露营卡点",
            "style": "comic",
            "aspect": "9:16",
            "edit_style": "beat_pulse",
            "audio": "click_120.wav",
            "beat_sync": True,
            "scenes": [
                {"type": "cover", "title": "周末露营", "duration": 2.0},
                {
                    "type": "montage",
                    "title": "装备快剪",
                    "duration": 3.6,
                    "camera": "pulse",
                    "clips": [{"title": "帐篷"}, {"title": "篝火"}, {"title": "回家"}],
                },
                {"type": "outro", "title": "山里见", "duration": 1.6},
            ],
        },
        output_name="beat_sync_demo.mp4",
        allow_defaults=True,
    )
    assert result["ok"] is True, result
    assert result["editing"]["id"] == "beat_pulse"
    assert result["beat_sync"]["enabled"] is True
    assert 118.5 <= result["beat_sync"]["bpm"] <= 121.5
    assert result["beat_sync"]["aligned"][0]["to"] == pytest.approx(4.5, abs=0.05)
    assert "音乐卡点" in result["beat_sync_note"]
    files = captured["files"]
    assert isinstance(files, list) and files
    root_tsx = str(files[0]["content"])
    assert '"duration":4.5' in root_tsx
    assert '"camera":"pulse"' in root_tsx
    # 任务仍保持可解析的 JSON spec（模板嵌入的 __SPEC__ 必须合法）。
    marker = "const SPEC: Spec = "
    start = root_tsx.index(marker) + len(marker)
    end = root_tsx.index(" as any;", start)
    embedded = json.loads(root_tsx[start:end])
    assert embedded["scenes"][1]["duration"] == pytest.approx(4.5, abs=0.05)