"""图片 / 视频工具单元测试：看懂尺寸、按参数改一版、产出可用的新文件。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from app.core.config import Settings
from app.domain.entities import Artifact, UploadInfo
from app.infra.storage import LocalFileStorage
from app.tools.builtin.media import (
    auto_edit_video,
    edit_image,
    edit_image_ai,
    edit_image_nl,
    edit_video,
    inspect_media,
)
from app.tools.spec import ToolContext


class _ArtifactRepo:
    def __init__(self) -> None:
        self.items: list[Artifact] = []

    def add(self, artifact: Artifact) -> Artifact:
        self.items.append(artifact)
        return artifact


def _context(tmp_path: Path, uploads: list[UploadInfo]) -> ToolContext:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
        artifact_dir=str(tmp_path / "artifacts"),
        upload_dir=str(tmp_path / "uploads"),
    )
    settings.ensure_dirs()
    return ToolContext(
        thread_id="th_media",
        run_id="run_media",
        trace_id="tr_media",
        settings=settings,
        artifacts=_ArtifactRepo(),  # type: ignore[arg-type]
        storage=LocalFileStorage(settings),
        uploads=uploads,
    )


def _image_upload(tmp_path: Path) -> UploadInfo:
    from PIL import Image

    path = tmp_path / "screen.png"
    image = Image.new("RGB", (320, 200), (40, 44, 52))
    for x in range(60, 120):
        for y in range(50, 110):
            image.putpixel((x, y), (230, 230, 230))
    image.save(path)
    return UploadInfo(
        artifact_id="art_img",
        filename="screen.png",
        path=str(path),
        ext="png",
        chars=0,
        parsed=True,
    )


def test_inspect_image_reports_size_and_brightness(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    result = inspect_media(ctx)
    assert result["ok"] is True
    assert result["width"] == 320
    assert result["height"] == 200
    assert 0 <= result["brightness"] <= 100
    assert result["palette"][0].startswith("#")


def test_edit_image_crops_brightens_and_adds_watermark(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    result = edit_image(
        ctx,
        source="screen.png",
        crop="0,0,80,100",
        brightness=1.2,
        contrast=1.05,
        watermark="内部预览",
        output_name="screen_edit.png",
    )
    assert result["ok"] is True, result
    assert result["width"] == 256
    assert result["height"] == 200
    artifact = ctx.artifacts.items[0]  # type: ignore[attr-defined]
    assert artifact.type.value == "image"
    assert Path(artifact.path).exists()
    assert artifact.extra["source"] == "screen.png"
    assert "裁剪" in "".join(artifact.extra["operations"])


def test_edit_image_without_operations_is_rejected(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    result = edit_image(ctx, source="screen.png")
    assert result["ok"] is False
    assert "没有给出任何修改项" in result["error"]


def test_edit_video_can_extract_a_frame(tmp_path: Path) -> None:
    imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    video = tmp_path / "clip.mp4"
    subprocess.run(  # noqa: S603 - 测试固定调用本机 ffmpeg，无 shell
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=0x20242b:s=320x200:d=1",
            "-pix_fmt", "yuv420p", str(video),
        ],
        check=True,
        capture_output=True,
    )
    upload = UploadInfo(
        artifact_id="art_vid",
        filename="clip.mp4",
        path=str(video),
        ext="mp4",
        chars=0,
        parsed=True,
    )
    ctx = _context(tmp_path, [upload])
    stats = inspect_media(ctx)
    assert stats["ok"] is True
    assert stats["kind"] == "video"
    assert stats["duration_seconds"] >= 0.8

    result = edit_video(ctx, source="clip.mp4", extract_frame_at=0.4, output_name="clip_frame.png")
    assert result["ok"] is True, result
    assert Path(result["path"]).exists()
    assert result["filename"].endswith(".png")


def test_edit_video_refuses_self_check_frame(tmp_path: Path) -> None:
    """自用的检查帧不落盘、不登记：2026-12-18 那轮它污染了产物仓库，还被写进最终回复。"""
    imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    video = tmp_path / "clip.mp4"
    subprocess.run(  # noqa: S603 - 测试固定调用本机 ffmpeg，无 shell
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=0x20242b:s=320x200:d=1",
            "-pix_fmt", "yuv420p", str(video),
        ],
        check=True,
        capture_output=True,
    )
    upload = UploadInfo(
        artifact_id="art_vid",
        filename="clip.mp4",
        path=str(video),
        ext="mp4",
        chars=0,
        parsed=True,
    )
    ctx = _context(tmp_path, [upload])
    result = edit_video(
        ctx, source="clip.mp4", extract_frame_at=0.4, output_name="_probe_c_2s_frame.png"
    )
    assert result["ok"] is False and result["code"] == "debug_frame_refused"
    assert "media.inspect" in result["error"]
    assert ctx.artifacts.items == []  # type: ignore[attr-defined]


def test_edit_image_nl_applies_local_style(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    result = edit_image_nl(
        ctx,
        source="screen.png",
        instruction="改成复古胶片风格，降低饱和度，加一点暗角",
        strength=0.8,
        output_name="retro.png",
    )
    assert result["ok"] is True, result
    assert result["engine"] == "local_style"
    assert "复古胶片" in "".join(result["operations"])
    assert "降低饱和度" in result["operations"]
    assert "提高饱和度" not in result["operations"]
    assert Path(result["path"]).exists()
    assert ctx.artifacts.items[0].extra["engine"] == "local_style"


def test_edit_image_nl_refuses_semantic_rewrite(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    result = edit_image_nl(ctx, source="screen.png", instruction="把背景换成海边")
    assert result["ok"] is False
    assert result["code"] == "unsupported_instruction"
    assert result["fallback"] == "media.edit_image_ai"


def test_edit_image_ai_reports_missing_provider(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    result = edit_image_ai(ctx, source="screen.png", instruction="把背景换成海边")
    assert result["ok"] is False
    assert result["code"] == "image_edit_provider_unavailable"
    assert result["fallback"] == "media.edit_image_nl"


def test_edit_image_ai_saves_provider_result(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _context(tmp_path, [_image_upload(tmp_path)])
    from app.services import image_edit_provider as provider

    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (64, 48), (20, 80, 160)).save(buffer, format="PNG")
    monkeypatch.setattr(
        provider,
        "provider_status",
        lambda: {"configured": True, "provider": "fake", "model": "fake-edit", "has_key": True},
    )
    monkeypatch.setattr(provider, "edit_image_bytes", lambda *_args, **_kwargs: buffer.getvalue())
    result = edit_image_ai(ctx, source="screen.png", instruction="把背景换成海边")
    assert result["ok"] is True, result
    assert result["engine"] == "image_edit_provider"
    assert Path(result["path"]).exists()


def test_auto_edit_video_trims_head_and_tail_silence(tmp_path: Path) -> None:
    imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    video = tmp_path / "speech.mp4"
    subprocess.run(  # noqa: S603 - 测试固定调用本机 ffmpeg，无 shell
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x20242b:s=320x200:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-filter_complex",
            "[1:a]adelay=1000|1000,apad=pad_dur=1[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-t",
            "3",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        check=True,
        capture_output=True,
    )
    upload = UploadInfo(
        artifact_id="art_speech",
        filename="speech.mp4",
        path=str(video),
        ext="mp4",
        chars=0,
        parsed=True,
    )
    ctx = _context(tmp_path, [upload])
    plan = auto_edit_video(ctx, source="speech.mp4", dry_run=True)
    assert plan["ok"] is True, plan
    assert plan["changed"] is True
    assert 0 < plan["plan"]["kept"][0] < 1.2
    assert 1.8 < plan["plan"]["kept"][1] < 3
    result = auto_edit_video(ctx, source="speech.mp4", padding=0.1)
    assert result["ok"] is True, result
    assert result["changed"] is True
    assert Path(result["path"]).exists()
    assert result["rollback"]["artifact_id"] == "art_speech"


def test_auto_edit_video_reports_no_audio(tmp_path: Path) -> None:
    imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    video = tmp_path / "silent.mp4"
    subprocess.run(  # noqa: S603 - 测试固定调用本机 ffmpeg，无 shell
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=0x20242b:s=160x120:d=1",
            "-pix_fmt", "yuv420p", str(video),
        ],
        check=True,
        capture_output=True,
    )
    upload = UploadInfo(
        artifact_id="art_silent",
        filename="silent.mp4",
        path=str(video),
        ext="mp4",
        chars=0,
        parsed=True,
    )
    ctx = _context(tmp_path, [upload])
    result = auto_edit_video(ctx, source="silent.mp4", dry_run=True)
    assert result["ok"] is False
    assert result["code"] == "no_audio"
