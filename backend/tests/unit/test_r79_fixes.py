"""R79 定向修复的回归用例。

守的是 2026-12-18 那轮真跑验收里翻车的四件事：

- **联网找素材**：`web.fetch` 抓图片搜索页必须把 `murl` 原图直链交出来，
  否则模型只能凭记忆猜文件名，下载 404；
- **纯文字片**：宣传片 / 故事片 / 竖屏短视频没有画面素材时不许渲染；
- **同名重渲**：会话里已经有同名成片就复用，别再烧二十万 token 重做一遍；
- **调试帧**：模型自用的检查帧不许进产物仓库。

外加 PPT 双目录页——模型自己写过目录页，渲染层就别再自动补一页。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx

from app.core.config import Settings
from app.infra.storage import LocalFileStorage
from app.services import media_render
from app.tools.builtin import media as media_tool
from app.tools.builtin import video as video_tool
from app.tools.builtin import web as web_tools
from app.tools.builtin.doc import _pptx_pages_from_markdown
from app.tools.spec import ToolContext

BING_IMAGE_PAGE = """
<html><head><title>粽子 - 必应图片</title></head><body>
<div id="mmComponent_images_1">
  <a class="iusc" m="{&quot;murl&quot;:&quot;https://upload.wikimedia.org/wikipedia/commons/3/3a/Zongzi.jpg&quot;,&quot;turl&quot;:&quot;https://tse.example.com/th?id=OIP.abc&quot;,&quot;purl&quot;:&quot;https://commons.wikimedia.org/wiki/File:Zongzi.jpg&quot;}">
    <img src="https://tse.example.com/th?id=OIP.abc" alt="粽子">
  </a>
</div>
</body></html>
"""


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_web_fetch_returns_image_direct_links(monkeypatch) -> None:
    """图片搜索页里的 `murl` 是原图直链，必须交给模型。"""
    monkeypatch.setattr(web_tools, "validate_outbound_url", lambda url, **_: url)
    client = _mock_client(
        lambda request: httpx.Response(
            200,
            text=BING_IMAGE_PAGE,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )

    result = web_tools.web_fetch(
        SimpleNamespace(), "https://www.bing.com/images/search?q=粽子", _client=client
    )

    assert result["ok"] is True
    assert "https://upload.wikimedia.org/wikipedia/commons/3/3a/Zongzi.jpg" in result["image_links"]
    assert "图片直链" in result["_summary"]


def test_web_fetch_image_page_without_body_still_returns_links(monkeypatch) -> None:
    """图片搜索页几乎没有正文：不能只回一句「页面正文为空」就把模型打发了。"""
    monkeypatch.setattr(web_tools, "validate_outbound_url", lambda url, **_: url)
    client = _mock_client(
        lambda request: httpx.Response(
            200,
            text=BING_IMAGE_PAGE,
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )

    result = web_tools.web_fetch(
        SimpleNamespace(), "https://www.bing.com/images/search?q=粽子", _client=client
    )

    assert result["ok"] is True
    assert result["empty"] is True
    assert result["image_links"]
    assert "media.fetch_asset" in result["notice"]


def test_debug_frame_names_are_recognised() -> None:
    assert media_tool._is_debug_frame("_probe_c_2s_frame.png") is True
    assert media_tool._is_debug_frame("结尾检查_frame.png") is True
    assert media_tool._is_debug_frame("第3秒画面_frame.png") is False
    assert media_tool._is_debug_frame("封面_frame.png") is False


def _ctx(tmp_path: Path) -> ToolContext:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
        artifact_dir=str(tmp_path / "artifacts"),
        upload_dir=str(tmp_path / "uploads"),
    )
    settings.ensure_dirs()

    class _Repo:
        def __init__(self) -> None:
            self.items: list[object] = []

        def add(self, item: object) -> None:
            self.items.append(item)

        def list(self, thread_id=None, run_id=None, type=None, limit=200, offset=0, **_kw):
            items = self.items
            if type:
                items = [item for item in items if getattr(item, "type", None) == type]
            return items[offset : offset + limit]

    return ToolContext(
        thread_id="th_r79",
        run_id="run_r79",
        trace_id="tr_r79",
        settings=settings,
        artifacts=_Repo(),  # type: ignore[arg-type]
        storage=LocalFileStorage(settings),
        material_text="",
        material_sources=[],
    )


def test_create_video_reuses_existing_same_name_video(monkeypatch, tmp_path: Path) -> None:
    """会话里已经有同名成片就别再渲染一遍。"""
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    # R92 起复用前会检查历史成片是否有音轨；测试里的虚拟产物没有落盘 mp4，直接放行音轨探测。
    from app.services import video_audio

    monkeypatch.setattr(video_audio, "has_audio_stream", lambda _path: True)

    def boom(*_args, **_kwargs):
        raise AssertionError("同名成片不该重新渲染")

    monkeypatch.setattr(media_render, "render_composition", boom)

    ctx = _ctx(tmp_path)
    existing = SimpleNamespace(
        id="art_old",
        filename="春季校运会.mp4",
        path=str(tmp_path / "春季校运会.mp4"),
        type="video",
    )
    ctx.artifacts.add(existing)  # type: ignore[attr-defined]

    result = video_tool.create_video(
        ctx,
        template="data",
        spec={"title": "春季校运会"},
        output_name="春季校运会.mp4",
        allow_defaults=True,
    )

    assert result["ok"] is True and result["reused"] is True
    assert result["artifact_id"] == "art_old"
    assert "art_old" in ctx.artifact_ids


def test_create_video_still_renders_when_overwrite_requested(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    calls: list[Path] = []

    def fake_render(_files, *, output_path: Path, **_kwargs):
        calls.append(Path(output_path))
        Path(output_path).write_bytes(b"mp4")
        return SimpleNamespace(
            output_path=Path(output_path),
            width=1920,
            height=1080,
            fps=30,
            duration_in_frames=450,
            duration_sec=15.0,
            elapsed_ms=12,
        )

    monkeypatch.setattr(media_render, "render_composition", fake_render)

    ctx = _ctx(tmp_path)
    ctx.artifacts.add(  # type: ignore[attr-defined]
        SimpleNamespace(
            id="art_old",
            filename="春季校运会.mp4",
            path=str(tmp_path / "春季校运会.mp4"),
            type="video",
        )
    )

    result = video_tool.create_video(
        ctx,
        template="data",
        spec={"title": "春季校运会"},
        output_name="春季校运会.mp4",
        allow_defaults=True,
        overwrite=True,
    )

    assert result["ok"] is True and calls, result


def test_pptx_pages_do_not_duplicate_toc() -> None:
    """模型自己写过目录页，渲染层就不要再自动补一页。"""
    body = "\n".join(
        [
            "## 目录 {toc}",
            "- 一、背景",
            "- 二、现状",
            "- 三、问题",
            "- 四、建议",
            "- 五、计划",
            "",
            "## 一、背景 {bullets}",
            "- 背景要点一",
            "",
            "## 二、现状 {bullets}",
            "- 现状要点一",
            "",
            "## 三、问题 {bullets}",
            "- 问题要点一",
            "",
            "## 四、建议 {bullets}",
            "- 建议要点一",
            "",
            "## 五、计划 {bullets}",
            "- 计划要点一",
        ]
    )

    pages = _pptx_pages_from_markdown("县域电商发展简报", "", body)
    toc_pages = [page for page in pages if page.get("layout") == "toc"]

    assert len(toc_pages) == 1, [page.get("title") for page in pages]
