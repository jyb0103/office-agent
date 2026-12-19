"""PPTX 内嵌预览渲染器：结构、转义与容错。"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from app.services.pptx_preview import PptxPreviewError, render_pptx_preview
from pptx import Presentation
from pptx.util import Inches

_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z2S8AAAAASUVORK5CYII="
)


def _build_deck(path: Path) -> Path:
    presentation = Presentation()
    presentation.slide_width = Inches(13.333)
    presentation.slide_height = Inches(7.5)

    first = presentation.slides.add_slide(presentation.slide_layouts[6])
    box = first.shapes.add_textbox(Inches(0.6), Inches(0.6), Inches(9), Inches(1.2))
    box.text_frame.text = "函数 <script>alert(1)</script> & 图像"

    image = path.with_suffix(".png")
    image.write_bytes(_PNG_1X1)
    first.shapes.add_picture(str(image), Inches(0.6), Inches(2.2), Inches(1), Inches(1))

    second = presentation.slides.add_slide(presentation.slide_layouts[6])
    table = second.shapes.add_table(2, 2, Inches(0.6), Inches(0.6), Inches(6), Inches(2)).table
    table.cell(0, 0).text = "x"
    table.cell(0, 1).text = "y"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "2"

    presentation.save(str(path))
    return path


def test_render_pptx_preview_emits_safe_self_contained_html(tmp_path: Path) -> None:
    deck = _build_deck(tmp_path / "sample.pptx")
    rendered = render_pptx_preview(deck, "演示 <稿>.pptx")

    assert rendered.startswith('<article class="ppt-preview"')
    assert 'data-ppt-slides="2"' in rendered
    assert rendered.count('class="ppt-slide-card"') == 2
    assert "演示 &lt;稿&gt;.pptx" in rendered
    assert "函数 &lt;script&gt;alert(1)&lt;/script&gt; &amp; 图像" in rendered
    assert "<script" not in rendered.lower()
    assert "<iframe" not in rendered.lower()
    assert "<svg" not in rendered.lower()
    assert "data:image/png;base64," in rendered
    assert ">x</td>" in rendered and ">2</td>" in rendered
    assert "aspect-ratio:13.333" in rendered or "aspect-ratio:" in rendered


def test_render_pptx_preview_rejects_corrupt_file(tmp_path: Path) -> None:
    broken = tmp_path / "broken.pptx"
    broken.write_bytes(b"not a pptx")
    with pytest.raises(PptxPreviewError):
        render_pptx_preview(broken)