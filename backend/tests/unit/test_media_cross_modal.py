"""跨模态清单：每个文件一条，通道与缺失说明要能被模型直接引用。"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.services.media_context import build_media_payload  # noqa: E402


def _upload(**kwargs: object) -> SimpleNamespace:
    base = {
        "filename": "memo.png",
        "ext": ".png",
        "path": "",
        "text_path": "",
        "status": "ready",
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_image_carries_manifest_and_cross_modal_rules(tmp_path: Path) -> None:
    image_path = tmp_path / "memo.png"
    Image.new("RGB", (80, 40), (240, 240, 240)).save(image_path)
    text_path = tmp_path / "memo.txt"
    text_path.write_text("第一行：会议时间 3 月 2 日", encoding="utf-8")

    payload = build_media_payload(
        [_upload(path=str(image_path), text_path=str(text_path))]
    )

    assert payload.image_count == 1
    assert any(part.get("type") == "image_url" for part in payload.parts)
    assert payload.manifest[0]["file"] == "memo.png"
    assert "OCR" in payload.manifest[0]["channels"]
    assert "跨模态对照规则" in payload.notes
    assert "以画面为准" in payload.notes


def test_audio_without_visual_does_not_claim_scene(tmp_path: Path) -> None:
    text_path = tmp_path / "meeting.txt"
    text_path.write_text("[00:12] 张伟：先过一下预算\n[00:30] 李娜：同意", encoding="utf-8")

    payload = build_media_payload(
        [_upload(filename="meeting.mp3", ext=".mp3", path="", text_path=str(text_path))]
    )

    assert payload.image_count == 0
    assert payload.manifest[0]["channels"] == ["转写"]
    assert "时间戳" in payload.manifest[0]["coverage"]
    assert "只有音频/转写" in payload.notes
