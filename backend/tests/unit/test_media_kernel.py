"""媒体内核回归：视频模板、PPT 新版式/主题推断、图片 provider、多模态故事板、MCP HTTP、提示词包。"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.services import image_edit_provider as iep  # noqa: E402
from backend.app.services import prompt_packs  # noqa: E402
from backend.app.services import slide_lexicon  # noqa: E402
from backend.app.services.media_context import _contact_sheet, build_media_payload  # noqa: E402
from backend.app.services.video_templates import (  # noqa: E402
    VIDEO_TEMPLATES,
    VideoTemplateError,
    build_template_project,
    normalize_spec,
    normalize_template,
    template_catalog,
)


# ---------------- 视频模板 ----------------


def test_video_templates_catalog_and_aliases() -> None:
    ids = [item["id"] for item in template_catalog()]
    assert ids == ["promo", "story", "data", "social", "tutorial"]
    assert normalize_template("宣传片") == "promo"
    assert normalize_template("竖屏") == "social"
    assert normalize_template("教程") == "tutorial"
    # 未知片型不再判空，而是稳定生成动态 id；预设组合也能混合。
    unknown = normalize_template("不存在")
    assert unknown.startswith("gen:") and unknown == normalize_template("不存在")
    assert normalize_template("宣传+竖屏") == "mix:promo+social"


def test_video_spec_normalizes_scenes_and_palette() -> None:
    spec = normalize_spec(
        "social",
        {
            "title": "新品上市",
            "subtitle": "更快更轻",
            "scenes": [
                {"type": "point", "title": "三个卖点", "bullets": ["轻 30%", "续航 2 天", "现货"]},
                {"type": "stat", "stat": "87%", "label": "用户复购"},
                {"type": "chart", "title": "增长", "items": [{"label": "Q1", "value": 12}, {"label": "Q2", "value": 30}]},
                {"type": "timeline", "title": "路线", "items": ["Q1：内测", "Q2：上线"]},
                {"type": "compare", "left": {"title": "旧款", "items": ["重"]}, "right": {"title": "新款", "items": ["轻"]}},
                {"type": "quote", "quote": "把复杂留给自己", "author": "产品团队"},
                {"type": "image", "asset": "demo.png", "title": "实拍"},
            ],
        },
    )
    assert spec["template"] == "social"
    assert spec["width"] == 1080 and spec["height"] == 1920
    types = [scene["type"] for scene in spec["scenes"]]
    # 2026-12-18 起不再自动补片尾：分镜没写 outro 就停在最后一个内容镜头。
    assert types[0] == "cover" and "outro" not in types
    assert "point" in types and "stat" in types and "chart" in types and "timeline" in types
    assert spec["palette"]["accent"].startswith("#")
    assert sum(scene["duration"] for scene in spec["scenes"]) >= 6
    # 封面镜头也要保留素材字段，视频素材由前端按扩展名切换到 OffthreadVideo
    cover_spec = normalize_spec(
        "promo",
        {"title": "开场", "scenes": [{"type": "cover", "title": "开场", "asset": "intro.mp4"}, {"type": "point", "title": "要点"}]},
    )
    assert cover_spec["scenes"][0]["asset"] == "intro.mp4"


def test_video_spec_limits_and_errors() -> None:
    dynamic = normalize_spec("unknown", {"title": "x"})
    assert dynamic["template"].startswith("gen:") and dynamic["scenes"]
    with pytest.raises(VideoTemplateError):
        normalize_spec("promo", "{not json")
    with pytest.raises(VideoTemplateError):
        normalize_spec("promo", {"title": "x", "scenes": [{"type": "point", "title": "a", "duration": 15}] * 11})
    # 只给标题/要点时兜底为可播短片
    fallback = normalize_spec("promo", {"title": "一句话", "bullets": ["甲", "乙"]})
    assert [scene["type"] for scene in fallback["scenes"]] == ["cover", "point"]


def test_build_template_project_embeds_spec() -> None:
    project = build_template_project("宣传片", {"title": "品牌片", "scenes": [{"type": "point", "title": "开场"}]})
    assert project["template"] == "promo"
    content = project["files"][0]["content"]
    assert project["files"][0]["path"] == "Root.tsx"
    assert "品牌片" in content
    assert "__SPEC__" not in content
    assert "SPEC" in content


# ---------------- PPT 主题与版式 ----------------


def test_pptx_theme_inference() -> None:
    assert slide_lexicon.explain_theme("做一个红色党建学习PPT")[0] == "党政红"
    assert slide_lexicon.explain_theme("新品发布会 科技感 深蓝")[0] == "暗夜"
    assert slide_lexicon.explain_theme("品牌营销创意提案")[0] == "莓紫"
    assert slide_lexicon.explain_theme("毕业论文答辩")[0] == "学术"
    assert slide_lexicon.explain_theme("年度总结汇报")[0] == "暖砂"
    assert slide_lexicon.explain_theme("随便什么")[0] == "商务蓝"


def test_pptx_new_layout_pages_from_markdown() -> None:
    from backend.app.tools.builtin.doc import _pptx_pages_from_markdown

    body = "\n".join(
        [
            "## 品牌发展历程 {timeline}",
            "- 2024年：品牌成立，完成首轮融资",
            "- 2025年：产品上线，覆盖 12 座城市",
            "- 2026年：用户突破 100 万",
            "## 战略四象限 {matrix}",
            "### 优势",
            "- 供应链稳定",
            "- 成本领先",
            "### 机会",
            "- 海外市场",
            "### 劣势",
            "- 品牌知名度低",
            "### 威胁",
            "- 竞品降价",
            "## 项目案例图集 {gallery}",
            "![项目一](figure:1)",
            "![项目二](figure:2)",
            "![项目三](figure:3)",
        ]
    )
    pages = _pptx_pages_from_markdown("年度汇报", "2026", body)
    layouts = [page["layout"] for page in pages]
    assert "timeline" in layouts and "matrix" in layouts and "gallery" in layouts
    timeline = next(page for page in pages if page["layout"] == "timeline")
    assert len(timeline.get("nodes") or timeline.get("items") or timeline.get("steps") or []) >= 3
    matrix = next(page for page in pages if page["layout"] == "matrix")
    assert len(matrix.get("quadrants") or matrix.get("cells") or matrix.get("items") or []) == 4
    gallery = next(page for page in pages if page["layout"] == "gallery")
    assert len(gallery.get("images") or gallery.get("figures") or []) == 3


def test_pptx_matrix_without_subheads_splits_short_labels() -> None:
    """{matrix} 小节没有 ### 子块时，bullet 的「短标题：说明」要拆成格子标题与要点。"""
    from backend.app.tools.builtin.doc import _pptx_pages_from_markdown

    body = "\n".join(
        [
            "## 核心竞争力 {matrix}",
            "- 产品力：交付稳定可靠",
            "- 服务力：响应迅速",
            "- 生态力：伙伴资源丰富",
            "- 成本力：规模效应明显",
        ]
    )
    pages = _pptx_pages_from_markdown("年度汇报", "2026", body)
    matrix = next(page for page in pages if page["layout"] == "matrix")
    cells = matrix.get("cells") or []
    assert len(cells) == 4
    assert cells[0]["title"] == "产品力"
    assert cells[0]["items"] == ["交付稳定可靠"]


# ---------------- 图片编辑 provider ----------------


def test_image_provider_status_and_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_settings(**kwargs: object) -> SimpleNamespace:
        base = dict(
            image_edit_provider="openai",
            image_edit_base_url="",
            image_edit_api_key="",
            image_edit_model="",
            image_edit_timeout_seconds=120.0,
        )
        base.update(kwargs)
        return SimpleNamespace(**base)

    monkeypatch.setattr(iep, "_settings", lambda: fake_settings(image_edit_provider="volcengine", image_edit_api_key="k", image_edit_model="doubao-seedream-4-0"))
    status = iep.provider_status()
    assert status["configured"] is True and status["provider"] == "volcengine"
    assert status["base_url"].startswith("https://ark.cn-beijing.volces.com")
    assert "gemini" in status["supported"]

    monkeypatch.setattr(iep, "_settings", lambda: fake_settings(image_edit_provider="openai", image_edit_api_key="k", image_edit_model="gpt-image-1"))
    assert iep.provider_status()["configured"] is False

    monkeypatch.setattr(iep, "_settings", lambda: fake_settings(image_edit_provider="Gemini", image_edit_api_key="k", image_edit_model="gemini-2.5-flash-image"))
    status = iep.provider_status()
    assert status["configured"] is True and status["provider"] == "gemini"
    assert status["base_url"].startswith("https://generativelanguage.googleapis.com")

    assert iep._openai_endpoint("https://api.openai.com") == "https://api.openai.com/v1/images/edits"
    assert iep._openai_endpoint("https://api.openai.com/v1") == "https://api.openai.com/v1/images/edits"
    assert iep._volcengine_endpoint("https://ark.cn-beijing.volces.com/api/v3") == "https://ark.cn-beijing.volces.com/api/v3/images/generations"
    assert iep._gemini_endpoint("https://generativelanguage.googleapis.com/v1beta", "m") == (
        "https://generativelanguage.googleapis.com/v1beta/models/m:generateContent"
    )


def test_image_provider_payloads_and_response_decoding(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    image_path = tmp_path / "src.png"
    Image.new("RGB", (16, 16), (200, 30, 30)).save(image_path)
    settings = SimpleNamespace(image_edit_timeout_seconds=30.0, https_proxy="", http_proxy="", no_proxy="")
    captured: dict[str, object] = {}

    def fake_post_json(url: str, *, payload: dict, headers: dict, settings: object, timeout: float) -> httpx.Response:
        captured["url"] = url
        captured["payload"] = payload
        captured["headers"] = headers
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(b"IMG").decode()}]})

    monkeypatch.setattr(iep, "_post_json", fake_post_json)
    result = iep._edit_volcengine(
        image_path, base_url="https://ark.example.com/api/v3", api_key="k", model="m", prompt="换背景", size="1024x1024", settings=settings
    )
    assert result == b"IMG"
    assert captured["url"] == "https://ark.example.com/api/v3/images/generations"
    payload = captured["payload"]
    assert payload["image"].startswith("data:image/png;base64,")
    assert "size" not in payload
    assert payload["watermark"] is False

    def fake_gemini_post(url: str, *, payload: dict, headers: dict, settings: object, timeout: float) -> httpx.Response:
        captured["url"] = url
        captured["payload"] = payload
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"GEM").decode()}}]}}]},
        )

    monkeypatch.setattr(iep, "_post_json", fake_gemini_post)
    result = iep._edit_gemini(
        image_path, base_url="https://generativelanguage.googleapis.com/v1beta", api_key="k", model="gemini-2.5-flash-image", prompt="改图", size="1024x1024", settings=settings
    )
    assert result == b"GEM"
    assert captured["url"].endswith("/models/gemini-2.5-flash-image:generateContent")
    assert captured["payload"]["contents"][0]["parts"][1]["inlineData"]["data"]
    assert captured["payload"]["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/png"

    response = httpx.Response(200, json={"data": [{"url": ""}]})
    with pytest.raises(RuntimeError):
        iep._decode_response(response, settings=settings)
    error_response = httpx.Response(400, text="bad request")
    with pytest.raises(RuntimeError):
        iep._decode_response(error_response, settings=settings)


# ---------------- 多模态故事板 ----------------


def test_contact_sheet_and_storyboard_payload(tmp_path: Path) -> None:
    frames = [(i * 3.0, Image.new("RGB", (320, 180), (20 * i, 80, 120))) for i in range(4)]
    sheet = _contact_sheet(frames)
    assert sheet.size[0] > 1200 and sheet.size[1] > 700

    video_path = tmp_path / "demo.mp4"
    try:
        import av
    except Exception:
        pytest.skip("PyAV 未安装")
    container = av.open(str(video_path), mode="w")
    stream = container.add_stream("mpeg4", rate=8)
    stream.width = 160
    stream.height = 90
    stream.pix_fmt = "yuv420p"
    for index in range(40):
        frame = av.VideoFrame.from_image(Image.new("RGB", (160, 90), ((index * 6) % 255, 90, 160)))
        container.mux(stream.encode(frame))
    container.mux(stream.encode())
    container.close()

    text_path = tmp_path / "demo.txt"
    text_path.write_text("[00:00] 开场\n[00:03] 重点内容", encoding="utf-8")
    upload = SimpleNamespace(filename="demo.mp4", ext=".mp4", path=str(video_path), text_path=str(text_path), status="ready")
    payload = build_media_payload([upload])
    image_parts = [part for part in payload.parts if part.get("type") == "image_url"]
    assert len(image_parts) == 1
    assert payload.video_count == 1 and payload.has_visual
    captions = [part["text"] for part in payload.parts if part.get("type") == "text"]
    assert any("视频故事板" in caption for caption in captions)
    assert "故事板" in payload.manifest[0]["coverage"]
    assert "跨模态对照规则" in payload.notes


def test_media_context_image_budget_overflow_is_recorded(tmp_path: Path) -> None:
    uploads = []
    for index in range(5):
        path = tmp_path / f"pic{index}.png"
        Image.new("RGB", (40, 30), (index * 40, 80, 120)).save(path)
        text_path = tmp_path / f"pic{index}.txt"
        text_path.write_text(f"OCR-{index}", encoding="utf-8")
        uploads.append(
            SimpleNamespace(filename=f"pic{index}.png", ext=".png", path=str(path), text_path=str(text_path), status="ready")
        )
    payload = build_media_payload(uploads)
    assert payload.image_count == 4
    assert len(payload.manifest) == 5
    assert payload.manifest[4]["file"] == "pic4.png"
    assert "超出画面预算" in payload.manifest[4]["coverage"]
    assert "pic4.png" in payload.notes and "超出本轮画面预算" in payload.notes


# ---------------- MCP stdio/http ----------------


def test_mcp_config_env_expand_and_http_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.mcp import client as mcp_client

    monkeypatch.setenv("TEST_MCP_TOKEN", "secret-token")

    def fail_if_called(url: str) -> str:
        raise AssertionError(f"配置加载阶段不应做 DNS/公网解析：{url}")

    monkeypatch.setattr(mcp_client, "validate_outbound_url", fail_if_called)
    settings = SimpleNamespace(
        mcp_servers=json.dumps(
            [
                {
                    "name": "remote",
                    "transport": "http",
                    "url": "https://mcp.example.com/mcp?token=secret-url-token",
                    "headers": {"Authorization": "Bearer ${TEST_MCP_TOKEN}"},
                    "timeout": 12,
                },
                {"name": "local", "command": "python", "args": ["server.py"], "env": {"KEY": "${TEST_MCP_TOKEN}"}},
                {"name": "bad", "transport": "http", "url": "ftp://x"},
            ]
        ),
        mcp_allowed_commands="python,node",
        mcp_timeout_seconds=10,
    )
    configs = {item.name: item for item in mcp_client.load_server_configs(settings)}
    assert set(configs) == {"remote", "local"}
    assert configs["remote"].transport == "http"
    assert configs["remote"].headers["Authorization"] == "Bearer secret-token"
    assert "token=secret-url-token" not in configs["remote"].to_dict()["url"]
    assert configs["remote"].to_dict()["url"].endswith("?***")
    assert configs["local"].env["KEY"] == "secret-token"


def test_mcp_http_streamable_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.mcp import client as mcp_client

    recorded: dict[str, object] = {"headers": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: object) -> None:
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            message = json.loads(self.rfile.read(length).decode("utf-8"))
            recorded["headers"].append(dict(self.headers))
            method = message.get("method")
            request_id = message.get("id")
            if method == "notifications/initialized":
                self.send_response(202)
                self.send_header("Mcp-Session-Id", "sess-42")
                self.end_headers()
                return
            if method == "initialize":
                body = (
                    'event: message\ndata: {"jsonrpc":"2.0","id":%d,"result":{"protocolVersion":"2024-11-05",'
                    '"capabilities":{"tools":{},"resources":{}},"serverInfo":{"name":"fake","version":"1"}}}\n\n' % request_id
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Mcp-Session-Id", "sess-42")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if method == "tools/list":
                result = {"tools": [{"name": "echo", "description": "回显", "inputSchema": {}}]}
            elif method == "resources/list":
                result = {"resources": [{"uri": "doc://readme", "name": "readme", "mimeType": "text/plain"}]}
            elif method == "resources/templates/list":
                result = {"resourceTemplates": []}
            elif method == "resources/read":
                result = {"contents": [{"uri": "doc://readme", "mimeType": "text/plain", "text": "hello resource"}]}
            else:
                result = {}
            body = json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setattr(mcp_client, "validate_outbound_url", lambda url: url)
        # 测试服务器在 127.0.0.1，跳过生产环境的连接期公网 IP 钉住，只验证协议流程
        monkeypatch.setattr(
            mcp_client,
            "build_sync_client",
            lambda **kwargs: httpx.Client(
                timeout=kwargs.get("timeout", 5), headers=kwargs.get("headers"), follow_redirects=False
            ),
        )
        config = mcp_client.McpServerConfig(
            name="fake-http",
            transport="http",
            url=f"http://127.0.0.1:{server.server_port}/mcp",
            timeout=5,
        )
        with mcp_client.McpClient(config) as client:
            assert client.list_tools()[0]["name"] == "echo"
            assert client.list_resources()["resources"][0]["uri"] == "doc://readme"
            assert client.read_resource("doc://readme")["contents"][0]["text"] == "hello resource"
        # 初始化之后的请求必须带 Mcp-Session-Id
        assert recorded["headers"]
        assert any("Mcp-Session-Id" in headers for headers in recorded["headers"])
    finally:
        server.shutdown()
        server.server_close()


# ---------------- 提示词包 ----------------


def test_media_prompt_packs_select_and_render() -> None:
    packs = {pack.id: pack for pack in prompt_packs.load_packs()}
    for pack_id in ("ppt-design", "video-production", "media-sources", "multimodal-analysis", "mcp-tools"):
        assert pack_id in packs
        assert packs[pack_id].keywords
        assert len(packs[pack_id].body) < 3600
    service = prompt_packs.PromptPackService()
    ppt = service.select("帮我做一个红色党建主题的PPT幻灯片")
    assert ppt and ppt[0].id == "ppt-design"
    video = service.select("做一段15秒产品宣传片短视频，配字幕和配乐")
    assert video and video[0].id == "video-production"
    sources = service.select("帮我找免费可商用的图片素材，注意版权授权")
    assert sources and sources[0].id == "media-sources"
    # 关键词不能把普通 Word 汇报/素材分析误判成 PPT 或视频制作
    report = [pack.id for pack in service.select("帮我写一份工作汇报")]
    assert "ppt-design" not in report
    analyze = [pack.id for pack in service.select("帮我分析这张视频截图里的画面")]
    assert analyze and analyze[0] == "multimodal-analysis"
    assert "video-production" not in analyze
    subtitle = [pack.id for pack in service.select("把这张视频截图里的字幕提取出来")]
    assert "video-production" not in subtitle and "multimodal-analysis" in subtitle
    plain = [pack.id for pack in service.select("根据这份素材写一份报告")]
    assert "media-sources" not in plain
    rendered = service.render("帮我做一个新产品发布宣传片PPT")
    assert len(rendered) <= prompt_packs.MAX_INJECT_CHARS + 120
    assert "用户明确要求优先" in rendered


def test_video_prompt_pack_reflects_director_and_single_asset_rules() -> None:
    """R74 反思落盘：导演统筹之外，单素材多镜头必须先衍生不同景别，不能全片原样复用同一张图。"""
    packs = {pack.id: pack for pack in prompt_packs.load_packs()}
    body = packs["video-production"].body
    assert "先做导演，再选技巧" in body
    assert "单素材多镜头" in body
    assert "不原样重复同一张" in body
    assert len(body) < 3600