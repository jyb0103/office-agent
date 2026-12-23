"""R125 回归：防止 Agent 多次失败后“换一种思路”降级（模板/静态/机械音/简化画面）。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.agents.real_engine import _failure_guard_note, tool_failure_line
from app.services import media_render
from app.tools.builtin import media as media_mod
from app.tools.builtin import voice as voice_mod
from app.tools.builtin.video import create_video, render_video


def _root() -> str:
    return """
import React from 'react';
import { Composition } from 'remotion';
import { SceneA } from './scene_a';
export const RemotionRoot: React.FC = () => (
  <Composition id="Promo" component={SceneA} durationInFrames={48} fps={24} width={1280} height={720} />
);
export default () => null;
""".strip()


def _scene() -> str:
    return """
import React from 'react';
import { AbsoluteFill } from 'remotion';
export const SceneA: React.FC = () => <AbsoluteFill>第一幕</AbsoluteFill>;
""".strip()


class _Ctx:
    def __init__(self, tmp_path: Path) -> None:
        from app.core.config import Settings
        from app.infra.storage import LocalFileStorage

        settings = Settings(
            database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
            artifact_dir=str(tmp_path / "artifacts"),
            upload_dir=str(tmp_path / "uploads"),
        )
        settings.ensure_dirs()
        self.thread_id = "th_r125"
        self.run_id = "run_r125"
        self.trace_id = "tr_r125"
        self.settings = settings
        self.storage = LocalFileStorage(settings)
        self.artifacts = SimpleNamespace(list=lambda **_: [])
        self.artifact_ids: set[str] = set()
        self.uploads: list[Any] = []

    def register_artifact(self, artifact: Any) -> None:
        self.artifact_ids.add(artifact.id)


def _fake_ok_render(monkeypatch: pytest.MonkeyPatch, calls: list[dict[str, Any]]) -> None:
    def render_composition(files: list[dict[str, Any]], **kwargs: Any) -> SimpleNamespace:
        calls.append({"files": files, **kwargs})
        out = Path(kwargs["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fake-png" if kwargs.get("still") else b"fake-mp4")
        return SimpleNamespace(
            output_path=out,
            composition_id=kwargs.get("composition_id") or "Promo",
            width=1280,
            height=720,
            fps=24,
            duration_in_frames=48,
            duration_sec=2.0,
            elapsed_ms=12,
            available=[],
        )

    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    monkeypatch.setattr(media_render, "render_composition", render_composition)
    monkeypatch.setattr(media_mod, "_save_artifact", lambda ctx, **kwargs: SimpleNamespace(id="art_1"))


def test_render_video_repeat_blocked_and_blocks_template_downgrade(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        media_render,
        "render_composition",
        lambda *a, **k: calls.append({"called": True}),
    )
    ctx = _Ctx(tmp_path)
    broken = [{"path": "Root.tsx", "content": "export const Wrong = 1;"}]

    first = render_video(ctx, files=broken, project="草稿", still=True, frame=1)
    assert first["ok"] is False and first["code"] == "preflight_failed"
    assert first["route"] == "custom"
    assert first["stop_retrying"] is False
    assert "不要改用 media.create_video" in first["repair_hint"]
    assert ctx.video_custom_route_active is True
    assert ctx.video_custom_render_failures == 1

    second = render_video(ctx, project="草稿", still=True, frame=1)
    assert second["code"] == "preflight_failed"
    assert second["same_error_streak"] == 2
    assert second["stop_retrying"] is True

    third = render_video(ctx, project="草稿", still=True, frame=1)
    assert third["ok"] is False and third["code"] == "render_repeat_blocked"
    assert "不要改用 media.create_video" in third["error"]
    assert calls == []

    downgrade = create_video(
        ctx,
        template="data",
        spec={"title": "别降级", "style": "minimal", "aspect": "16:9"},
        output_name="降级.mp4",
        allow_defaults=True,
    )
    assert downgrade["ok"] is False and downgrade["code"] == "route_downgrade_blocked"
    assert "不要改用模板成片" in downgrade["error"]
    assert calls == []


def test_render_video_success_clears_custom_route_guard(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[dict[str, Any]] = []
    _fake_ok_render(monkeypatch, calls)
    monkeypatch.setattr(
        "app.services.video_audio.ensure_video_audio",
        lambda *a, **k: {"has_audio": True, "added": False},
    )
    ctx = _Ctx(tmp_path)

    first = render_video(
        ctx,
        files=[
            {"path": "Root.tsx", "content": _root()},
            {"path": "scene_a.tsx", "content": _scene()},
        ],
        project="成片",
        still=True,
        frame=12,
    )
    assert first["ok"] is True, first.get("error")
    # 静帧只算预览，还没拿到成片：仍不能降级去用模板成片
    assert ctx.video_custom_route_active is True
    assert ctx.video_custom_completed is False

    final = render_video(ctx, project="成片")
    assert final["ok"] is True, final.get("error")
    assert ctx.video_custom_completed is True
    assert ctx.video_custom_route_active is False


def test_render_video_failure_tracks_same_error_streak(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from app.services.media_render import RenderError

    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    calls: list[dict[str, Any]] = []

    def fail_render(files: list[dict[str, Any]], **kwargs: Any) -> SimpleNamespace:
        calls.append({"files": files, **kwargs})
        raise RenderError("FFmpeg quit with code 1 while piping frame 78")

    monkeypatch.setattr(media_render, "render_composition", fail_render)
    ctx = _Ctx(tmp_path)
    files = [
        {"path": "Root.tsx", "content": _root()},
        {"path": "scene_a.tsx", "content": _scene()},
    ]

    first = render_video(ctx, files=files, project="坏片", still=False)
    assert first["ok"] is False and first["code"] == "render_failed"
    assert first["same_error_streak"] == 1 and first["stop_retrying"] is False
    assert "不要改用 media.create_video" in first["repair_hint"]

    second = render_video(ctx, project="坏片", still=False)
    assert second["code"] == "render_failed"
    assert second["same_error_streak"] == 2 and second["stop_retrying"] is True

    third = render_video(ctx, project="坏片", still=False)
    assert third["code"] == "render_repeat_blocked"
    assert len(calls) == 2


def test_still_timeout_uses_non_degrading_message_and_wider_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert media_render.STILL_MAX_TIMEOUT_SEC >= 240
    assert media_render.MAX_RENDER_TIMEOUT_SEC >= 900
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))

    def timeout_run(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd="node", timeout=10)

    monkeypatch.setattr(media_render, "run_with_tree_kill", timeout_run)
    with pytest.raises(media_render.RenderError) as err:
        media_render._run_node({}, 10)
    message = str(err.value)
    assert "不要删减画面层次" in message
    assert "把动画做简单些" not in message


def test_dub_video_rejects_sapi_mechanical_voice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    video = tmp_path / "demo.mp4"
    video.write_bytes(b"fake")
    wav = tmp_path / "voice_sapi.wav"
    wav.write_bytes(b"0" * 2048)
    voice_mod._write_voice_meta(wav, {"engine": "sapi", "voice": "Microsoft Huihui Desktop"})
    monkeypatch.setattr(voice_mod, "_public_dir", lambda: tmp_path)
    monkeypatch.setattr(voice_mod, "_media_dir", lambda: tmp_path)
    monkeypatch.setattr(
        media_mod,
        "_resolve_upload",
        lambda ctx, video, kinds=None: SimpleNamespace(path=str(tmp_path / "demo.mp4")),
    )
    ctx = SimpleNamespace(
        thread_id="t1",
        run_id="r1",
        storage=SimpleNamespace(new_artifact_path=lambda name: tmp_path / name),
    )
    result = voice_mod.dub_video(
        ctx,
        clips=json.dumps([{"file": "voice_sapi.wav", "at": 0}]),
        video="demo.mp4",
    )
    assert result["ok"] is False
    assert result["code"] == "mechanical_voice_rejected"
    assert result["retryable"] is True
    assert result["clips"] == ["voice_sapi.wav"]
    assert "edge-tts" in result["error"]


def test_failure_guard_note_and_tool_failure_line_do_not_push_downgrade() -> None:
    line = tool_failure_line("media.render_video", "渲染超过 120 秒还没结束")
    assert "换一种方式" not in line
    assert "修同一方案" in line or "按错误" in line

    note = _failure_guard_note("media.render_video", 2)
    assert "已连续失败 2 次" in note
    assert "不要改用 media.create_video" in note
    assert _failure_guard_note("web.fetch", 1) == ""


def test_prompt_pack_documents_r125_anti_downgrade() -> None:
    root = Path(__file__).resolve().parents[2] / "app" / "prompts"
    pack = (root / "packs" / "video-production.md").read_text(encoding="utf-8")
    assert len(pack) < 3600, f"video-production pack 超过 3600 字符：{len(pack)}"
    assert "别降级成简化/模板/轮播" in pack
    assert "超时调大 `timeout_sec` 重试" in pack
    system = (root / "system.md").read_text(encoding="utf-8")
    assert "media_dub_video` 会拒绝 sapi 机械音" in system