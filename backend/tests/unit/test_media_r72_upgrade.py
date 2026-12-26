"""R72 媒体内核：主题门禁、常规图文排版与常用动画、视频多风格/复杂转场/默认确认门禁。"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from types import SimpleNamespace

from app.core.config import Settings
from app.infra.storage import LocalFileStorage
from app.services import pptx_utils, slide_lexicon, video_templates
from app.tools.builtin.doc import _pptx_pages_from_markdown, generate_report
from app.tools.spec import ToolContext


def _ctx(tmp_path: Path, message: str = "") -> ToolContext:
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

        def list(self, thread_id: str = "", limit: int = 200) -> list[object]:
            return self.items[:limit]

    ctx = ToolContext(
        thread_id="th_r72",
        run_id="run_r72",
        trace_id="tr_r72",
        settings=settings,
        artifacts=_Repo(),  # type: ignore[arg-type]
        storage=LocalFileStorage(settings),
        material_text="",
        material_sources=[],
    )
    ctx.message = message  # type: ignore[attr-defined]
    return ctx


# ---------------- 主题：评分、置信与默认确认门禁 ----------------


def test_theme_choice_recognizes_new_genres_and_abstract_titles() -> None:
    assert slide_lexicon.infer_theme_choice("古风诗词鉴赏")["theme"] == "国风"
    assert slide_lexicon.infer_theme_choice("8-bit 像素游戏发布会")["theme"] == "像素"
    assert slide_lexicon.infer_theme_choice("赛博朋克电音派对")["theme"] == "霓虹"
    assert slide_lexicon.infer_theme_choice("赛博朋克霓虹城市摄影")["theme"] == "霓虹"
    abstract = slide_lexicon.infer_theme_choice("2026 启航")
    assert abstract["theme"] == "" and abstract["confident"] is False
    assert abstract["suggested"]
    blank = slide_lexicon.infer_theme_choice("")
    assert blank["theme"] == "" and blank["confident"] is False


def test_ppt_theme_gate_asks_instead_of_silent_default(tmp_path: Path) -> None:
    # R106 起：简单需求不反问配色，未命中题材规则时按内容气质自动回退建议主题。
    ctx = _ctx(tmp_path)
    res = generate_report(
        ctx,
        title="2026 启航",
        body="## 新的开始\n- 先把第一步走稳\n",
        format="pptx",
    )
    assert res.get("ok") is not False
    auto_extra = ctx.artifacts.items[-1].extra  # type: ignore[attr-defined]
    assert auto_extra["theme"] == "极简"
    assert "自动匹配" in auto_extra["theme_reason"]

    explicit = generate_report(
        ctx,
        title="2026 启航",
        body="## 新的开始\n- 先把第一步走稳\n",
        format="pptx",
        theme="国风",
    )
    assert explicit.get("ok") is not False
    assert ctx.artifacts.items[-1].extra["theme"] == "国风"  # type: ignore[attr-defined]

    accepted = generate_report(
        ctx,
        title="2026 启航",
        body="## 新的开始\n- 先把第一步走稳\n",
        format="pptx",
        allow_defaults=True,
    )
    assert accepted.get("ok") is not False
    extra = ctx.artifacts.items[-1].extra  # type: ignore[attr-defined]
    assert extra["theme"] == "极简" and "自动匹配" in extra["theme_reason"]


def test_ppt_abstract_title_uses_prompt_theme_hints(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, message="做一份古风诗词课程的演示文稿")
    res = generate_report(ctx, title="2026 启航", body="## 第一讲\n- 山居秋暝\n", format="pptx")
    assert res.get("ok") is not False
    assert ctx.artifacts.items[-1].extra["theme"] == "国风"  # type: ignore[attr-defined]


# ---------------- PPT 图文左右版式与常用动画 ----------------


def test_markdown_image_side_hints_parse_and_alternate() -> None:
    pages = _pptx_pages_from_markdown(
        "测试",
        "",
        "## 左文右图 {image=right}\n![系统架构](figure:1)\n- **解耦**：读写分离\n\n"
        "## 多图交替\n![图一](figure:1)\n![图二](figure:2)\n",
    )
    image_pages = [p for p in pages if p["layout"] == "image"]
    assert image_pages[0]["image_side"] == "right"
    assert image_pages[1]["image_side"] == "left"
    assert image_pages[2]["image_side"] == "right"


def test_pptx_slides_have_valid_timing_and_layout_transitions(tmp_path: Path) -> None:
    from PIL import Image

    img = tmp_path / "fig.png"
    Image.new("RGB", (480, 320), (30, 80, 160)).save(img)
    path = tmp_path / "motion.pptx"
    pages = [
        {"layout": "cover", "title": "测试封面", "subtitle": "副题"},
        {
            "layout": "image",
            "title": "图文页标题",
            "bullets": ["**要点**：说明", "**动作**：下一步"],
            "image": {"path": str(img), "caption": "图注"},
            "image_side": "right",
        },
        {"layout": "bullets", "title": "要点", "bullets": ["第一条", "第二条"]},
    ]
    pptx_utils.write_deck(path, pages, title="测试", theme="极光", figures=[])
    with zipfile.ZipFile(path) as zf:
        names = sorted(n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
        assert len(names) >= 3
        first = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        second = zf.read("ppt/slides/slide2.xml").decode("utf-8")
        assert "<p:transition" in first and "<p:fade" in first
    assert "presetID=\"10\"" in first and "animEffect" in first
    ids = set(re.findall(r'<p:cNvPr id="(\d+)"', second))
    targets = set(re.findall(r'spid="(\d+)"', second))
    assert targets and targets <= ids
    assert "<p:wipe" in second

    no_anim = tmp_path / "plain.pptx"
    pptx_utils.write_deck(
        no_anim, [{**p, "animate": False} for p in pages], title="测试", theme="极光", figures=[]
    )
    with zipfile.ZipFile(no_anim) as zf:
        xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
    assert "<p:timing" not in xml


def test_motion_off_from_doc_tool(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    res = generate_report(
        ctx, title="无动画测试", body="## 一页\n- 要点\n", format="pptx", theme="极简", animate=False
    )
    assert res.get("ok") is not False
    with zipfile.ZipFile(Path(res["path"])) as zf:
        xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
    assert "<p:timing" not in xml


# ---------------- 视频：多风格、运镜景别、复杂转场、montage / split ----------------


def test_video_style_catalog_and_aliases() -> None:
    styles = {item["id"] for item in video_templates.style_catalog()}
    assert {"cinematic", "realistic", "documentary", "pixel", "ancient", "comic", "cyberpunk", "children"} <= styles
    assert video_templates.resolve_video_style("像素风") == "pixel"
    assert video_templates.resolve_video_style("古风") == "ancient"
    assert video_templates.resolve_video_style("漫画") == "comic"
    assert video_templates.resolve_video_style("电影感") == "cinematic"
    unknown = video_templates.resolve_video_style("完全不认识的词xyz")
    assert unknown.startswith("gen:") and unknown == video_templates.resolve_video_style("完全不认识的词xyz")
    assert video_templates.resolve_video_style("") == ""


def test_preflight_defaults_requires_explicit_choices() -> None:
    full = video_templates.preflight_defaults("", {})
    assert set(full["missing"]) == {"template", "style", "aspect"}
    assert full["defaults"]["template"] == "promo"
    assert full["options"]["templates"] and full["options"]["styles"] and full["options"]["aspects"]

    partial = video_templates.preflight_defaults("promo", {"style": "像素风", "aspect": "9:16"})
    assert partial["missing"] == []
    assert partial["style"] == "pixel" and partial["aspect"] == "9:16"

    unknown = video_templates.preflight_defaults("promo", {"style": "不存在的风格", "aspect": "16:9"})
    # 未知风格不再判定为缺失：系统会生成动态 DNA，不逼用户回去改词。
    assert unknown["missing"] == []
    assert unknown["style"].startswith("gen:")


def test_spec_normalizes_style_camera_shot_transition_and_scenes() -> None:
    spec = {
        "title": "测试片",
        "style": "古风",
        "aspect": "9:16",
        "transition": "模糊穿越",
        "scenes": [
            {
                "type": "montage",
                "camera": "推近",
                "shot": "特写",
                "clips": [
                    {"title": "一", "asset": "a.jpg"},
                    {"title": "二", "transition": "闪白"},
                ],
            },
            {
                "type": "split",
                "left": {"title": "左", "asset": "a.jpg"},
                "right": {"title": "右", "asset": "b.jpg"},
                "divider": "VS",
            },
        ],
    }
    normalized = video_templates.normalize_spec("promo", spec)
    assert normalized["style"] == "ancient"
    assert normalized["style_font"] == "kai"
    assert normalized["style_tokens"]["paper"] > 0
    # 调色板由 DNA 即时生成，不锁死某个固定主题的十六进制值；纸感 token 仍在。
    assert normalized["palette"]["accent"].startswith("#") and len(normalized["palette"]["accent"]) == 7
    assert normalized["width"] == 1080 and normalized["height"] == 1920
    # R74 起顶层复杂转场只保留给全片一个高潮镜头，不再全片套用
    assert "transition" not in normalized
    by_type = {scene["type"]: scene for scene in normalized["scenes"]}
    montage = by_type["montage"]
    assert montage.get("transition") == "zoom-blur"
    assert montage["camera"] == "push-in" and montage["shot"] == "close-up"
    assert len(montage["clips"]) == 2 and "transition" not in montage["clips"][1]
    assert normalized["director"]["adjusted"] is True
    split = by_type["split"]
    assert split["left"]["asset"] == "a.jpg" and split["right"]["asset"] == "b.jpg"
    assert split["divider"] == "VS"


def test_video_transition_aliases_include_complex_ones() -> None:
    tokens = {"翻转": "flip", "旋转": "spin", "模糊穿越": "zoom-blur", "故障": "glitch",
              "百叶窗": "blinds", "闪白": "flash", "对角擦除": "diagonal",
              "左推": "push-left", "右推": "push-right", "上推": "push-up", "下推": "push-down"}
    for zh, en in tokens.items():
        # 必须给一个正文镜头：不再自动补片尾后，单镜头片子没有「高潮段落」可落点，
        # 顶层复杂转场会被直接丢弃（这是对的——把花活套在唯一的封面上毫无意义）。
        spec = video_templates.normalize_spec(
            "promo",
            {
                "style": "realistic",
                "aspect": "16:9",
                "transition": zh,
                "scenes": [{"type": "point", "title": "要点"}],
            },
        )
        # 别名仍可识别：复杂顶层转场被导演统筹落到一个高潮镜头，而不是丢弃或全片套用
        assert "transition" not in spec
        assert spec["scenes"][-1].get("transition") == en, zh
        assert any(en in item for item in spec["director"]["kept"]), zh


def test_video_single_scene_drops_flashy_root_transition() -> None:
    """只有一个封面镜头时，复杂顶层转场不硬塞给封面——没有高潮段落就不该有花活。"""
    spec = video_templates.normalize_spec(
        "promo", {"style": "realistic", "aspect": "16:9", "transition": "翻转"}
    )
    assert "transition" not in spec
    assert [scene["type"] for scene in spec["scenes"]] == ["cover"]
    assert "cover" not in {scene.get("transition") for scene in spec["scenes"]}


# ---------------- media.create_video 默认确认门禁 ----------------


def test_create_video_gate_and_allow_defaults(monkeypatch, tmp_path: Path) -> None:
    from app.services import media_render
    from app.tools.builtin import video as video_tool

    monkeypatch.setattr(media_render, "runtime_ready", lambda: (True, ""))

    class _Storage:
        def __init__(self, root: Path):
            self.root = root
            self.root.mkdir(parents=True, exist_ok=True)

        def new_artifact_path(self, filename: str) -> Path:
            return self.root / filename

    class _Artifacts:
        items: list[object] = []

        def add(self, item: object) -> None:
            self.items.append(item)

        def list(self, thread_id: str = "", limit: int = 200):
            return self.items[:limit]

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
    saved: list[object] = []

    class _Ctx:
        thread_id = "t1"
        run_id = "r1"
        trace_id = "x"
        settings = SimpleNamespace()
        artifacts = _Artifacts()
        storage = _Storage(tmp_path / "out")
        uploads: list[object] = []
        audio_outputs: list[object] = []
        compose_probes: dict[str, object] = {}

        def register_artifact(self, artifact: object) -> None:
            saved.append(artifact)

    ctx = _Ctx()
    blocked = video_tool.create_video(ctx, template="promo", spec={"title": "门禁测试"})
    assert blocked["ok"] is False and blocked["code"] == "needs_confirmation"
    assert blocked["field"] == "video_defaults"
    assert set(blocked["missing"]) == {"style", "aspect"}
    assert calls == []

    monkeypatch.setattr(video_tool, "_media_candidates", lambda *_a, **_k: ({}, []))
    # 宣传片没有画面素材：新的 no_media 门禁直接拦下，不渲染。
    refused = video_tool.create_video(
        ctx, template="promo", spec={"title": "门禁测试"}, output_name="gate_ok.mp4", allow_defaults=True
    )
    assert refused["ok"] is False and refused["code"] == "no_media"
    assert calls == []

    # 数据汇报片本来就靠文字与图表，没有素材照常渲染。
    allowed = video_tool.create_video(
        ctx, template="data", spec={"title": "门禁测试"}, output_name="gate_ok.mp4", allow_defaults=True
    )
    assert allowed.get("ok") is True and calls and saved, allowed