"""R73：用户直接上传的图片必须进入 PPT 配图池，figure:1 图文页不得退化为纯文字。"""
from types import SimpleNamespace

from backend.app.services import pptx_utils as _pptx_utils  # noqa: F401  (避免 tools 包循环导入)
from backend.app.tools.builtin.doc import (
    _image_figures_from_uploads,
    _pptx_pages_from_markdown,
    _resolve_pptx_figures,
)

# 1x1 透明 PNG
_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf"
    b"\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_uploaded_image_enters_figure_pool(tmp_path):
    img = tmp_path / "tea_hero.png"
    img.write_bytes(_PNG)
    upload = SimpleNamespace(path=str(img), ext="png", filename="tea_hero.png")
    figs = _image_figures_from_uploads([upload])
    assert len(figs) == 1
    assert figs[0]["caption"] == "tea_hero"
    assert figs[0]["data"] == _PNG


def test_uploaded_image_resolves_figure_reference(tmp_path):
    img = tmp_path / "tea_hero.png"
    img.write_bytes(_PNG)
    upload = SimpleNamespace(path=str(img), ext="png", filename="tea_hero.png")
    figs = _image_figures_from_uploads([upload])
    body = "## 一壶新茶，就是诗里的空山 {image=right}\n\n![山居意象示意](figure:1)\n\n- 远山只剩轮廓\n- 光落在桌面上\n"
    pages = _pptx_pages_from_markdown("古风诗词课", "", body)
    resolved = _resolve_pptx_figures(pages, figs)
    image_pages = [p for p in resolved if p.get("layout") == "image"]
    assert len(image_pages) == 1
    assert image_pages[0]["image"]["data"] == _PNG
    assert image_pages[0]["image"]["caption"] == "山居意象示意"
    assert image_pages[0]["image_side"] == "right"