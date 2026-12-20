"""R80 定向修复单测：视频模板素材改写后重建 Root.tsx、still 超时上限、连续渲染失败熔断。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import media_render
from app.services.media_render import RenderError
from app.tools.builtin import video as video_tool


class _FakeStorage:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def new_artifact_path(self, filename: str) -> Path:
        return self.root / filename


class _FakeArtifacts:
    def __init__(self) -> None:
        self.items: list[object] = []

    def add(self, artifact: object) -> None:
        self.items.append(artifact)

    def list(self, thread_id: str = "", limit: int = 200) -> list[object]:
        return [item for item in self.items if getattr(item, "type", "") == "video"][:limit]


def _ctx(tmp_path: Path, *, uploads: list[object] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        thread_id="t1",
        run_id="r1",
        trace_id="x",
        settings=SimpleNamespace(),
        artifacts=_FakeArtifacts(),
        storage=_FakeStorage(tmp_path / "out"),
        uploads=list(uploads or []),
        audio_outputs=[],
        compose_probes={},
        artifact_ids=[],
        video_render_failures=0,
        register_artifact=lambda artifact: artifact,
    )


def _ok_result(output_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        output_path=output_path,
        width=1080,
        height=1920,
        fps=30,
        duration_in_frames=750,
        duration_sec=25.0,
        elapsed_ms=10,
    )


def test_create_video_regenerates_root_tsx_with_resolved_asset_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """素材别名必须在生成 Root.tsx 之前解析成工程文件名，否则 Remotion 会 404。

    复现 2026-12-18 事故：分镜写 asset="ht1"、assets=[{"name":"ht1","source":"..."}]，
    Root.tsx 里仍是 assets/ht1，实际文件叫 ht1.jpg → Error loading image。
    """
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    image = tmp_path / "原图.jpg"
    image.write_bytes(b"\xff\xd8fake")
    upload = SimpleNamespace(
        path=str(image), ext="jpg", filename="原图.jpg", artifact_id="art_demo"
    )
    ctx = _ctx(tmp_path, uploads=[upload])

    captured: dict[str, object] = {}

    def fake_render(files: object, *, output_path: Path, **kwargs: object) -> object:
        captured["files"] = files
        captured["kwargs"] = kwargs
        Path(output_path).write_bytes(b"mp4")
        return _ok_result(Path(output_path))

    monkeypatch.setattr(media_render, "render_composition", fake_render)
    result = video_tool.create_video(
        ctx,
        template="social",
        spec={
            "title": "河南的早晨",
            "style": "cinematic",
            "theme": "暖砂",
            "aspect": "9:16",
            "scenes": [{"type": "cover", "title": "河南的早晨", "asset": "ht1"}],
        },
        assets='[{"name":"ht1","source":"原图.jpg"}]',
        output_name="带素材测试.mp4",
        allow_defaults=True,
    )
    assert result["ok"] is True
    files = captured["files"]
    assert isinstance(files, list) and files
    content = files[0]["content"]
    # Root.tsx 内嵌的 SPEC 里必须是解析后的工程内文件名，而不是别名
    # （模板运行时会自己拼 staticFile("assets/" + scene.asset)）
    assert '"asset":"ht1.jpg"' in content
    assert '"asset":"ht1"' not in content
    assets_arg = captured["kwargs"].get("assets")
    assert assets_arg and assets_arg[0]["path"] == "assets/ht1.jpg"


def test_create_video_still_timeout_is_capped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """单帧 PNG 默认 90 秒上限，模型传 300 也只等 120 秒，避免干等 5 分钟。"""
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    seen: list[int] = []

    def fake_render(_files: object, *, output_path: Path, **kwargs: object) -> object:
        seen.append(int(kwargs.get("timeout_sec") or 0))
        Path(output_path).write_bytes(b"png")
        return _ok_result(Path(output_path))

    monkeypatch.setattr(media_render, "render_composition", fake_render)
    ctx = _ctx(tmp_path)
    result = video_tool.create_video(
        ctx,
        template="data",
        spec={"title": "静帧测试", "style": "minimal", "aspect": "16:9"},
        output_name="帧.png",
        still=True,
        frame=40,
        timeout_sec=300,
        allow_defaults=True,
    )
    assert result["ok"] is True
    assert seen == [video_tool._STILL_MAX_TIMEOUT_SEC]


def test_create_video_circuit_opens_after_consecutive_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """连续两次渲染失败后熔断：第三次调用直接拒绝，不再起渲染进程。"""
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    calls: list[int] = []

    def fail_render(_files: object, *, output_path: Path, **_kwargs: object) -> object:
        calls.append(1)
        Path(output_path).write_bytes(b"partial")
        raise RenderError("渲染浏览器出问题")

    monkeypatch.setattr(media_render, "render_composition", fail_render)
    ctx = _ctx(tmp_path)
    spec = {"title": "熔断测试", "style": "minimal", "aspect": "16:9"}

    first = video_tool.create_video(
        ctx, template="data", spec=spec, output_name="a.mp4", allow_defaults=True
    )
    assert first["ok"] is False and first["code"] == "render_failed"
    assert first["consecutive_failures"] == 1 and first["stop_retrying"] is False

    second = video_tool.create_video(
        ctx, template="data", spec=spec, output_name="b.mp4", allow_defaults=True
    )
    assert second["ok"] is False and second["stop_retrying"] is True

    third = video_tool.create_video(
        ctx, template="data", spec=spec, output_name="c.mp4", allow_defaults=True
    )
    assert third["ok"] is False and third["code"] == "render_circuit_open"
    assert "不要再调用" in third["error"]
    assert len(calls) == 2


def test_create_video_success_resets_failure_counter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))

    def ok_render(_files: object, *, output_path: Path, **_kwargs: object) -> object:
        Path(output_path).write_bytes(b"mp4")
        return _ok_result(Path(output_path))

    monkeypatch.setattr(media_render, "render_composition", ok_render)
    ctx = _ctx(tmp_path)
    ctx.video_render_failures = 1
    result = video_tool.create_video(
        ctx,
        template="data",
        spec={"title": "恢复正常", "style": "minimal", "aspect": "16:9"},
        output_name="ok.mp4",
        allow_defaults=True,
    )
    assert result["ok"] is True
    assert ctx.video_render_failures == 0


# ---- R80 ①：PPT 版式家族（换结构而不是只换颜色） ----

def test_theme_maps_to_distinct_layout_families() -> None:
    from app.services.slide_lexicon import resolve_family

    # 用户实拍：县域电商（松林）与新能源（极简）此前几乎一张脸，现在必须落到不同家族
    assert resolve_family("", "松林") == "editorial"
    assert resolve_family("", "极简") == "swiss"
    assert resolve_family("", "党政红") == "banner"
    assert resolve_family("", "国风") == "ink"
    # 显式点名优先于主题，中文别名也认
    assert resolve_family("网格", "松林") == "swiss"
    assert resolve_family("SWISS", "国风") == "swiss"
    assert resolve_family("宣纸", "极简") == "ink"
    assert resolve_family("", "不存在的主题") == "editorial"


def test_families_change_slide_structure_not_only_color(tmp_path: Path) -> None:
    import zipfile

    from app.services import pptx_utils

    pages = [
        {"layout": "cover", "title": "2026 年县域电商发展简报", "subtitle": "示例口径", "meta": "2026-12-18"},
        {"layout": "bullets", "title": "直播带货成为第一增长渠道", "bullets": ["直播带货：占网销额 42%", "产地直发：冷链覆盖 68%"]},
        {"layout": "cards", "title": "四类主体各有位置", "cards": ["合作社：稳定供货", "返乡青年：做直播", "县域物流：共同配送", "龙头企业：订单农业"]},
        {"layout": "kpi", "title": "四项关键指标", "kpis": ["42%：直播渠道占比", "68%：冷链覆盖率"]},
    ]
    xmls: dict[str, str] = {}
    theme_xmls: dict[str, str] = {}
    for fam, theme in [("editorial", "松林"), ("swiss", "极简"), ("banner", "党政红"), ("ink", "国风")]:
        path = tmp_path / f"{fam}.pptx"
        pptx_utils.write_deck(path, pages, title="县域电商", theme=theme)
        with zipfile.ZipFile(path) as archive:
            xmls[fam] = archive.read("ppt/slides/slide2.xml").decode("utf-8") + archive.read("ppt/slides/slide3.xml").decode("utf-8")
            theme_xmls[fam] = archive.read("ppt/theme/theme1.xml").decode("utf-8")

    # 四个家族的正文页 XML 两两不同（页面结构真的变了，不是只换颜色）
    assert len(set(xmls.values())) == 4
    # 瑞士网格 / 通栏海报：圆角收成直角，卡片无投影；杂志家族保留圆角
    assert "roundRect" in xmls["editorial"]
    assert "roundRect" not in xmls["swiss"]
    assert "roundRect" not in xmls["banner"]
    # 宣纸国风：主题字体换楷体（KaiTi）；瑞士网格仍用默认字体
    assert "KaiTi" in theme_xmls["ink"]
    assert "KaiTi" not in theme_xmls["swiss"]