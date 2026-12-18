"""媒体内核加固回归：真实兼容路径、异常清理、PPT 归档完整性、MCP 会话/大响应。

这些用例刻意避开「只跑正常路径」：覆盖 HTTP 重试、超大响应、会话过期重连、
同名素材冲突、非法参数、失败残留清理、OOXML 关系完整性与版式几何边界。
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.mcp import client as mcp_client  # noqa: E402
from backend.app.services import image_edit_provider as iep  # noqa: E402
from backend.app.services import media_render, pptx_utils, slide_lexicon  # noqa: E402
from backend.app.services.media_render import RenderError, _copy_public_assets  # noqa: E402
from backend.app.services.video_templates import VIDEO_TEMPLATES, normalize_spec  # noqa: E402
from backend.app.tools.builtin import video as video_tool  # noqa: E402


# ---------------- 图片 provider：重试、压缩、OpenAI 兼容 ----------------


class _RecordingClient:
    def __init__(self, responses: list[object]):
        self.responses = list(responses)
        self.calls: list[dict[str, object]] = []

    def __enter__(self) -> _RecordingClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def request(self, method: str, url: str, **kwargs: object) -> httpx.Response:
        self.calls.append({"method": method, "url": url, **kwargs})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]


def _image_settings(**overrides: object) -> SimpleNamespace:
    base = {
        "image_edit_timeout_seconds": 5.0,
        "image_edit_max_retries": 2,
        "image_edit_retry_backoff_seconds": 0.01,
        "https_proxy": "",
        "http_proxy": "",
        "no_proxy": "",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_openai_image_edit_omits_unsupported_response_format(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    image_path = tmp_path / "small.png"
    Image.new("RGB", (16, 16), (120, 30, 30)).save(image_path)
    payload = base64.b64encode(b"RESULT").decode()
    client = _RecordingClient([httpx.Response(200, json={"data": [{"b64_json": payload}]})])
    monkeypatch.setattr(iep, "build_sync_client", lambda **_kwargs: client)
    result = iep._edit_openai_compatible(
        image_path,
        base_url="https://api.openai.com",
        api_key="k",
        model="gpt-image-1",
        prompt="换背景",
        size="512x512",
        settings=_image_settings(),
    )
    assert result == b"RESULT"
    call = client.calls[0]
    assert call["url"] == "https://api.openai.com/v1/images/edits"
    data = call["data"]
    assert isinstance(data, dict)
    # gpt-image-1 不接受 response_format，且只接受固定尺寸；512x512 回退为 1024x1024
    assert "response_format" not in data
    assert data["size"] == "1024x1024"
    files = call["files"]
    assert isinstance(files, dict)
    filename, content, mime = files["image"]
    assert filename.endswith(".png") and mime == "image/png" and content


def test_image_provider_retries_429_and_503_then_succeeds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    image_path = tmp_path / "src.png"
    Image.new("RGB", (16, 16), (20, 80, 160)).save(image_path)
    encoded = base64.b64encode(b"OK").decode()
    client = _RecordingClient(
        [
            httpx.Response(429, headers={"Retry-After": "0"}, text="rate limit"),
            httpx.Response(503, text="busy"),
            httpx.Response(200, json={"data": [{"b64_json": encoded}]}),
        ]
    )
    sleeps: list[float] = []
    monkeypatch.setattr(iep, "build_sync_client", lambda **_kwargs: client)
    monkeypatch.setattr(iep, "_SLEEP", sleeps.append)
    result = iep._edit_volcengine(
        image_path,
        base_url="https://ark.example.com/api/v3",
        api_key="k",
        model="doubao-seedream-4-0",
        prompt="改成水彩",
        size="1024x1024",
        settings=_image_settings(),
    )
    assert result == b"OK"
    assert len(client.calls) == 3
    assert sleeps == [0.0, 0.02]


def test_image_provider_exhausts_retries_and_reports_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    image_path = tmp_path / "src.png"
    Image.new("RGB", (16, 16), (20, 80, 160)).save(image_path)
    client = _RecordingClient([httpx.Response(503, text="busy")] * 3)
    sleeps: list[float] = []
    monkeypatch.setattr(iep, "build_sync_client", lambda **_kwargs: client)
    monkeypatch.setattr(iep, "_SLEEP", sleeps.append)
    with pytest.raises(RuntimeError, match="503"):
        iep._edit_volcengine(
            image_path,
            base_url="https://ark.example.com/api/v3",
            api_key="k",
            model="m",
            prompt="p",
            size="1024x1024",
            settings=_image_settings(image_edit_max_retries=2),
        )
    assert len(client.calls) == 3 and len(sleeps) == 2


def test_image_provider_compresses_large_upload(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    image_path = tmp_path / "huge.png"
    # 噪声图 PNG 压缩率低，确保触发尺寸/字节限制
    noise = Image.effect_noise((1200, 900), 100).convert("RGB")
    noise.save(image_path)
    monkeypatch.setattr(iep, "_MAX_UPLOAD_DIMENSION", 300)
    monkeypatch.setattr(iep, "_MAX_UPLOAD_BYTES", 40 * 1024)
    data, mime = iep._image_bytes_and_mime(image_path)
    assert mime == "image/jpeg"
    assert len(data) <= 40 * 1024
    with Image.open(io.BytesIO(data)) as result:
        assert max(result.size) <= 300
    small = tmp_path / "small.png"
    Image.new("RGB", (16, 16), (1, 2, 3)).save(small)
    raw, small_mime = iep._image_bytes_and_mime(small)
    assert small_mime == "image/png" and raw == small.read_bytes()


# ---------------- 视频工具：参数校验、失败清理、素材解析 ----------------


class _FakeStorage:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def new_artifact_path(self, filename: str) -> Path:
        return self.root / filename


class _FakeArtifacts:
    def __init__(self, items: list[object] | None = None):
        self.items = list(items or [])

    def list(self, thread_id: str = "", limit: int = 200) -> list[object]:
        return self.items[:limit]


def _fake_context(tmp_path: Path, *, uploads: list[object] | None = None, audio_outputs: list[str] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        thread_id="t1",
        run_id="r1",
        trace_id="x",
        settings=SimpleNamespace(),
        artifacts=_FakeArtifacts(),
        storage=_FakeStorage(tmp_path / "out"),
        uploads=list(uploads or []),
        audio_outputs=list(audio_outputs or []),
        compose_probes={},
    )


def test_create_video_rejects_bad_numeric_args_without_crashing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    ctx = _fake_context(tmp_path)
    bad_frame = video_tool.create_video(ctx, template="promo", spec={"title": "T"}, frame="abc")
    assert bad_frame["ok"] is False and bad_frame["code"] == "invalid_video_spec"
    assert "frame" in bad_frame["error"]
    bad_timeout = video_tool.create_video(ctx, template="promo", spec={"title": "T"}, timeout_sec="NaNs")
    assert bad_timeout["ok"] is False and "timeout_sec" in bad_timeout["error"]
    bad_render = video_tool.render_video(ctx, files=[], frame="oops")
    assert bad_render["ok"] is False and bad_render["code"] == "invalid_params"


def test_create_video_cleans_partial_output_on_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))

    def fail_render(_files: object, *, output_path: Path, **_kwargs: object) -> object:
        Path(output_path).write_bytes(b"half-rendered")
        raise RenderError("编码器中途退出")

    monkeypatch.setattr(media_render, "render_composition", fail_render)
    ctx = _fake_context(tmp_path)
    # 用 data 片型：宣传片没有画面素材会被 no_media 门禁直接拦下，走不到渲染那一步。
    result = video_tool.create_video(
        ctx, template="data", spec={"title": "清理测试"}, output_name="broken.mp4", allow_defaults=True
    )
    assert result["ok"] is False and result["code"] == "render_failed"
    target = tmp_path / "out" / "broken.mp4"
    assert not target.exists()

    def crash_render(_files: object, *, output_path: Path, **_kwargs: object) -> object:
        Path(output_path).write_bytes(b"partial")
        raise RuntimeError("意外异常")

    monkeypatch.setattr(media_render, "render_composition", crash_render)
    second = video_tool.create_video(
        ctx, template="data", spec={"title": "清理测试2"}, output_name="broken2.mp4", allow_defaults=True
    )
    assert second["ok"] is False and second["code"] == "render_failed"
    assert not (tmp_path / "out" / "broken2.mp4").exists()


def test_create_video_refuses_text_only_footage_film(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """宣传片 / 故事片 / 竖屏短视频没有画面素材时不许渲染成纯文字片。

    2026-12-18 用户原话：「河南美食宣传片完全压根就没法看，纯文字」。提示词里的
    「没有素材不要做纯文字片」是软约束，模型拿不到素材时会退而求其次做纯文字片，
    然后回复「做好了」——这里补成硬约束。
    """
    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))
    calls: list[Path] = []

    def fake_render(_files: object, *, output_path: Path, **_kwargs: object) -> object:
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
    ctx = _fake_context(tmp_path)
    for template in ("promo", "story", "social"):
        refused = video_tool.create_video(
            ctx, template=template, spec={"title": "纯文字片"}, output_name=f"{template}.mp4",
            allow_defaults=True,
        )
        assert refused["ok"] is False and refused["code"] == "no_media", template
        assert "纯文字片" in refused["error"]
    assert calls == []


def test_media_candidates_support_tts_audio_and_reject_ambiguous_names(tmp_path: Path) -> None:
    first = tmp_path / "a.jpg"
    second = tmp_path / "sub" / "a.png"
    second.parent.mkdir()
    Image.new("RGB", (20, 20), (1, 1, 1)).save(first)
    Image.new("RGB", (20, 20), (2, 2, 2)).save(second)
    tts = tmp_path / "voice.wav"
    tts.write_bytes(b"RIFF" + b"\0" * 100)
    uploads = [
        SimpleNamespace(filename="a.jpg", ext=".jpg", path=str(first), artifact_id="u1"),
        SimpleNamespace(filename="a.png", ext=".png", path=str(second), artifact_id="u2"),
    ]
    ctx = _fake_context(tmp_path, uploads=uploads, audio_outputs=[str(tts)])
    candidates, ambiguous = video_tool._media_candidates(ctx)
    assert candidates["a.jpg"] == first and candidates["a.png"] == second
    assert "a" in ambiguous and len(ambiguous["a"]) == 2
    with pytest.raises(ValueError, match="同名"):
        video_tool._resolve_explicit_assets(ctx, {"封面": "a"})
    files, mapping = video_tool._resolve_explicit_assets(ctx, {"封面": "a.jpg"})
    assert files and mapping["封面"] == "封面.jpg"
    assert mapping["a.jpg"] == "封面.jpg"

    spec = {"scenes": [{"type": "point", "title": "要点"}], "audio": "voice.wav"}
    render_assets, manifest = video_tool._prepare_template_assets(ctx, spec, None)
    assert spec["audio"] == "voice.wav"
    assert any(item["source"] == "voice.wav" for item in manifest)
    assert any(item["path"] == "assets/voice.wav" for item in render_assets)


def test_video_templates_no_auto_outro() -> None:
    """2026-12-18 用户要求：不要每支片子都用同一个「片尾 / 完」环节收场。

    分镜里没写 outro，就不该凭空多出一张固定片尾卡——流程一眼能猜到，
    最后一帧也永远长一个样。只有显式写了 outro 才保留。
    """
    for template in VIDEO_TEMPLATES:
        spec = normalize_spec(template, {"title": "标题", "scenes": [{"type": "point", "title": "要点"}]})
        types = [scene["type"] for scene in spec["scenes"]]
        assert types[0] == "cover" and "outro" not in types, template
    explicit = normalize_spec(
        "story", {"title": "标题", "scenes": [{"type": "point", "title": "要点"}, {"type": "outro", "title": "山里见"}]}
    )
    assert explicit["scenes"][-1]["type"] == "outro"
    assert explicit["scenes"][-1]["title"] == "山里见"


# ---------------- PPT：主题扩展、五图居中、归档关系与几何边界 ----------------


def test_pptx_theme_inference_broader_prompts() -> None:
    assert slide_lexicon.infer_theme("2026 年第四季度经营复盘") == "暖砂"
    assert slide_lexicon.infer_theme("校招新人培训方案") == "松林"
    assert slide_lexicon.infer_theme("项目里程碑排期与实施计划") == "海盐"
    assert slide_lexicon.infer_theme("人工智能芯片产品发布会") == "深色"
    assert slide_lexicon.infer_theme("minimal blue tech pitch") in {"极光", "极简"}
    assert slide_lexicon.infer_theme("年度个人述职报告") == "暖砂"


def test_gallery_five_images_center_second_row() -> None:
    pal = pptx_utils._palette("极光")
    images = [
        {"rel": f"rId{i}", "width": 1600, "height": 900, "caption": f"图 {i}"} for i in range(1, 6)
    ]
    xml = pptx_utils._gallery_slide(
        {"layout": "gallery", "title": "五图", "_gallery": images},
        pal,
        pptx_utils.SLIDE_16_9[0],
        pptx_utils.SLIDE_16_9[1],
        page_no="2",
        deck_title="图集",
    )
    pics = re.findall(r"<p:pic>.*?<a:off x=\"(\d+)\" y=\"(\d+)\"/><a:ext cx=\"(\d+)\" cy=\"(\d+)\"/>", xml, re.S)
    assert len(pics) == 5
    rectangles = [tuple(map(int, item)) for item in pics]
    rows: dict[int, list[tuple[int, int, int, int]]] = {}
    for item in rectangles:
        rows.setdefault(item[1], []).append(item)
    top_y = min(rows)
    bottom_y = max(rows)
    top_row, bottom_row = rows[top_y], rows[bottom_y]
    assert len(top_row) == 3 and len(bottom_row) == 2
    top_centers = sorted(x + cx / 2 for x, _, cx, _ in top_row)
    bottom_centers = sorted(x + cx / 2 for x, _, cx, _ in bottom_row)
    assert abs((top_centers[0] + top_centers[-1]) / 2 - (bottom_centers[0] + bottom_centers[-1]) / 2) <= 2


def test_pptx_layout_archive_relationships_and_bounds(tmp_path: Path) -> None:
    images = []
    for index in range(5):
        path = tmp_path / f"pic{index}.png"
        Image.new("RGB", (640, 360), (30 + index * 35, 80, 160)).save(path)
        images.append({"path": str(path), "caption": f"图 {index + 1}"})
    long_items = [
        {
            "time": f"202{index} 年",
            "title": f"第 {index} 阶段关键里程碑与交付验收",
            "desc": "这是一段故意写得很长的阶段说明，用来验证五张时间线卡片在极端文案下不会溢出卡片边界，并且所有形状都保持在页面范围内。",
        }
        for index in range(5)
    ]
    pages = [
        {"layout": "cover", "title": "媒体内核验收", "subtitle": "2026 年 12 月"},
        {"layout": "timeline", "title": "五阶段里程碑", "items": long_items},
        {"layout": "gallery", "title": "五图图集", "images": images},
        {
            "layout": "matrix",
            "title": "四象限",
            "cells": [{"title": f"象限 {i}", "items": ["要点一", "要点二"]} for i in range(4)],
        },
    ]
    path = tmp_path / "hardening.pptx"
    pptx_utils.write_deck(path, pages, title="验收", theme="极光")
    width, height = pptx_utils.SLIDE_16_9
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        names = set(archive.namelist())
        xml_names = [name for name in names if name.endswith((".xml", ".rels"))]
        for name in xml_names:
            ET.fromstring(archive.read(name))
        # 所有内部关系目标都必须在 zip 里真实存在（含 gallery 的 5 张图片关系）
        for rels_name in [name for name in names if name.endswith(".rels")]:
            parent = Path(rels_name).parent
            source_dir = parent.parent if parent.name == "_rels" else parent
            root = ET.fromstring(archive.read(rels_name))
            for rel in root:
                if rel.attrib.get("TargetMode") == "External":
                    continue
                target = rel.attrib.get("Target", "")
                resolved = os.path.normpath(str(source_dir / target)).replace("\\", "/")
                assert resolved in names, f"{rels_name} -> {target} 不存在"
        gallery_rels = archive.read("ppt/slides/_rels/slide3.xml.rels").decode("utf-8")
        assert gallery_rels.count("image") >= 5
        # 时间线页与四象限页的正文形状都在页面边界内（页面装饰圆允许超出画布裁切）
        ns_p = "http://schemas.openxmlformats.org/presentationml/2006/main"
        ns_a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        for slide_index in (2, 4):
            root = ET.fromstring(archive.read(f"ppt/slides/slide{slide_index}.xml"))
            for shape in root.iter(f"{{{ns_p}}}sp"):
                nv = next(shape.iter(f"{{{ns_p}}}cNvPr"), None)
                if nv is not None and str(nv.get("name", "")).startswith("Deco"):
                    continue
                tx_body = shape.find(f"{{{ns_p}}}txBody")
                if tx_body is None or not any((node.text or "").strip() for node in tx_body.iter(f"{{{ns_a}}}t")):
                    # 纯装饰圆/线允许超出画布由幻灯片裁切
                    continue
                off = next(shape.iter(f"{{{ns_a}}}off"), None)
                ext = next(shape.iter(f"{{{ns_a}}}ext"), None)
                if off is None or ext is None:
                    continue
                x, y = int(off.get("x", "0")), int(off.get("y", "0"))
                cx, cy = int(ext.get("cx", "0")), int(ext.get("cy", "0"))
                assert x >= 0 and y >= 0, f"slide{slide_index} 负坐标：{x},{y}"
                assert x + cx <= width + 2 and y + cy <= height + 2, (
                    f"slide{slide_index} 超界：({x},{y},{cx},{cy}) vs ({width},{height})"
                )


# ---------------- 媒体工程素材复制防护 ----------------


def test_copy_public_assets_rejects_escape_missing_and_oversize(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workdir = tmp_path / "project"
    source = tmp_path / "cover.png"
    source.write_bytes(b"PNGDATA")
    _copy_public_assets([{"path": "assets/cover.png", "source": str(source)}], workdir)
    assert (workdir / "public" / "assets" / "cover.png").read_bytes() == b"PNGDATA"
    with pytest.raises(RenderError, match="不合法|越界"):
        _copy_public_assets([{"path": "../evil.png", "source": str(source)}], workdir)
    with pytest.raises(RenderError, match="不合法|越界"):
        _copy_public_assets([{"path": "/tmp/evil.png", "source": str(source)}], workdir)
    with pytest.raises(RenderError, match="不存在"):
        _copy_public_assets([{"path": "assets/missing.png", "source": str(tmp_path / "missing.png")}], workdir)
    monkeypatch.setattr(media_render, "_MAX_ASSET_BYTES", 4)
    with pytest.raises(RenderError, match="无法放进渲染工程"):
        _copy_public_assets([{"path": "assets/big.png", "source": str(source)}], workdir)


# ---------------- MCP：SSE 多消息、错误、限长、会话过期重连 ----------------


def _mcp_client_with_handler(
    monkeypatch: pytest.MonkeyPatch, handler: object, *, max_body: int | None = None
) -> mcp_client.McpClient:
    if max_body is not None:
        monkeypatch.setattr(mcp_client, "_HTTP_MAX_BODY", max_body)
    monkeypatch.setattr(mcp_client, "validate_outbound_url", lambda url: url)
    monkeypatch.setattr(
        mcp_client,
        "build_sync_client",
        lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(handler), headers=kwargs.get("headers"), follow_redirects=False
        ),
    )
    config = mcp_client.McpServerConfig(
        name="demo", transport="http", url="https://mcp.example.com/mcp", timeout=5
    )
    return mcp_client.McpClient(config)


def test_mcp_sse_multiple_messages_and_parse_edge_cases() -> None:
    body = (
        ": keep-alive\r\n"
        "event: message\r\n"
        "data: {\"jsonrpc\":\"2.0\",\"method\":\"notifications/progress\",\"params\":{}}\r\n"
        "\r\n"
        "event: message\r\n"
        "data: {\"jsonrpc\":\"2.0\",\"id\":1,\r\n"
        "data:  \"result\":{\"tools\":[{\"name\":\"echo\"}]}}\r\n\r\n"
        "data: {broken json}\n\n"
        "data: [{\"jsonrpc\":\"2.0\",\"id\":2,\"result\":{}}]\n\n"
    )
    messages = mcp_client._parse_sse_messages(body)
    assert any(msg.get("method") == "notifications/progress" for msg in messages)
    assert any(msg.get("id") == 1 for msg in messages)
    assert any(msg.get("id") == 2 for msg in messages)


def test_mcp_http_sse_session_expiry_reinitializes(monkeypatch: pytest.MonkeyPatch) -> None:
    state: dict[str, object] = {"inits": 0, "calls": []}

    def handler(request: httpx.Request) -> httpx.Response:
        message = json.loads(request.content.decode("utf-8"))
        method = message.get("method")
        session = request.headers.get("mcp-session-id")
        state["calls"].append((method, session))  # type: ignore[union-attr]
        if method == "initialize":
            state["inits"] = int(state["inits"]) + 1
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json", "Mcp-Session-Id": f"s{state['inits']}"},
                json={"jsonrpc": "2.0", "id": message["id"], "result": {"protocolVersion": "2024-11-05"}},
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            if session == "s1":
                return httpx.Response(404, text="session expired")
            sse = (
                "event: message\n"
                "data: {\"jsonrpc\":\"2.0\",\"method\":\"notifications/progress\",\"params\":{}}\n\n"
                "data: {\"jsonrpc\":\"2.0\",\"id\":" + str(message["id"]) + ",\"result\":{\"tools\":[{\"name\":\"echo\"}]}}\n\n"
            )
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=sse)
        return httpx.Response(500, text="unexpected")

    client = _mcp_client_with_handler(monkeypatch, handler)
    with client:
        tools = client.list_tools()
    assert tools == [{"name": "echo"}]
    assert state["inits"] == 2
    calls = state["calls"]
    assert ("tools/list", "s1") in calls and ("tools/list", "s2") in calls


def test_mcp_http_error_and_oversize_response(monkeypatch: pytest.MonkeyPatch) -> None:
    def error_handler(request: httpx.Request) -> httpx.Response:
        message = json.loads(request.content.decode("utf-8"))
        if message.get("method") == "initialize":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"jsonrpc": "2.0", "id": message["id"], "result": {}},
            )
        if message.get("method") == "notifications/initialized":
            return httpx.Response(202)
        return httpx.Response(500, text="backend exploded")

    client = _mcp_client_with_handler(monkeypatch, error_handler)
    with client:
        with pytest.raises(mcp_client.McpError, match="HTTP 500"):
            client.list_tools()

    def big_handler(request: httpx.Request) -> httpx.Response:
        message = json.loads(request.content.decode("utf-8"))
        if message.get("method") == "initialize":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"jsonrpc": "2.0", "id": message["id"], "result": {}},
            )
        if message.get("method") == "notifications/initialized":
            return httpx.Response(202)
        return httpx.Response(200, headers={"Content-Type": "application/json"}, content=b"x" * 600)

    big_client = _mcp_client_with_handler(monkeypatch, big_handler, max_body=512)
    with big_client:
        with pytest.raises(mcp_client.McpError, match="响应过大"):
            big_client.list_tools()


# ---------------- 结果图下载重试 & 自然语言 prompt pack 路由 ----------------


class _StreamResponseCtx:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response

    def __enter__(self) -> httpx.Response:
        return self.response

    def __exit__(self, *_exc: object) -> None:
        return None


class _DownloadClient:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = list(responses)
        self.calls: list[str] = []

    def __enter__(self) -> _DownloadClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def stream(self, method: str, url: str, **_kwargs: object) -> _StreamResponseCtx:
        self.calls.append(f"{method} {url}")
        return _StreamResponseCtx(self.responses.pop(0))


def test_result_download_retries_transient_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _DownloadClient(
        [
            httpx.Response(429, headers={"Retry-After": "0"}, text="slow down"),
            httpx.Response(503, text="busy"),
            httpx.Response(200, content=b"PNGDATA"),
        ]
    )
    sleeps: list[float] = []
    monkeypatch.setattr(iep, "build_sync_client", lambda **_kwargs: client)
    monkeypatch.setattr(iep, "validate_outbound_url", lambda url: url)
    monkeypatch.setattr(iep, "_SLEEP", sleeps.append)
    data = iep._download_result_image(
        "https://cdn.example.com/result.png",
        _image_settings(image_edit_retry_backoff_seconds=0.05),
    )
    assert data == b"PNGDATA"
    assert len(client.calls) == 3
    assert sleeps == [0.0, 0.1]


def test_multimodal_prompt_pack_matches_natural_video_sentence() -> None:
    from app.services.prompt_packs import PromptPackService

    picked = [pack.id for pack in PromptPackService().select("这段视频帮我分析一下内容")]
    assert "multimodal-analysis" in picked