"""R81 在线真实 PPT 模板：检索解析、缓存、填充引擎与 doc.generate_report 接入。

单测默认 OFFICE_AGENT_PPT_ONLINE=0（conftest 设置），只有本文件显式打开并 mock 网络/模板，
保证不联网也确定性通过。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pptx import Presentation
from pptx.util import Inches, Pt

from app.core.config import Settings
from app.infra.storage import LocalFileStorage
from app.services import ppt_templates
from app.services.ppt_templates import (
    _choose_font_pt,
    derive_template_queries,
    fill_template_pptx,
    find_template,
    resolve_ypppt_download_urls,
    search_ypppt,
)
from app.tools.builtin.doc import generate_report
from app.tools.spec import ToolContext


# ---------------------------------------------------------------------------
# 合成一份可编辑的小模板：封面/目录/章节/两内容页/结尾/广告页
# ---------------------------------------------------------------------------


def _add_text(slide, text, left, top, width, height, size=16, bold=False, name=None):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    return box


def _make_template(path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    cover = prs.slides.add_slide(blank)
    _add_text(cover, "互联网科技产品介绍模板", 5.5, 1.7, 6.3, 1.6, 38, True, "标题 1")
    _add_text(cover, "互联世界，无惧未来", 8.0, 3.4, 3.8, 0.5, 18, False, "副标题 2")
    _add_text(cover, "汇报人：优品PPT", 8.6, 4.8, 3.2, 0.4, 14)
    _add_text(cover, "银河系创意中心", 9.0, 4.4, 2.7, 0.3, 12)
    _add_text(cover, "https://www.ypppt.com/", 1.0, 6.8, 3.0, 0.3, 9)

    toc = prs.slides.add_slide(blank)
    _add_text(toc, "目录", 1.0, 1.0, 2.0, 0.8, 32, True)
    for i, (zh, en) in enumerate([("项目介绍", "Project intro"), ("团队介绍", "Team intro"), ("产品运营", "Operation"), ("风险管控", "Risk")]):
        top = 1.5 + i * 1.25
        _add_text(toc, zh, 8.5, top, 2.4, 0.5, 24, True)
        _add_text(toc, en, 8.5, top + 0.5, 2.6, 0.3, 11)

    section = prs.slides.add_slide(blank)
    _add_text(section, "PART ONE", 0.3, 3.2, 3.0, 1.0, 60, True)
    _add_text(section, "01", 3.6, 2.5, 3.2, 2.5, 150, True)
    _add_text(section, "项目介绍", 7.7, 2.9, 4.0, 0.7, 40, True)
    _add_text(section, "Project introduction", 7.7, 3.8, 4.5, 0.4, 20)

    content1 = prs.slides.add_slide(blank)
    _add_text(content1, "项目介绍", 1.4, 0.2, 5.1, 0.6, 20, True)
    _add_text(content1, "Project introduction", 1.4, 0.7, 4.3, 0.4, 12)
    for i, (x, label) in enumerate([(1.8, "主产品一"), (5.5, "主产品二"), (9.3, "主产品三")]):
        _add_text(content1, label, x, 4.6, 2.2, 0.5, 24, True)
        _add_text(content1, "请在此输入文本内容请在此输入文本内容请在此输入文本内容", x - 0.4, 5.3, 3.3, 1.1, 16)
    _add_text(content1, "88%", 2.0, 2.1, 2.0, 1.1, 60, True)

    content2 = prs.slides.add_slide(blank)
    _add_text(content2, "项目介绍", 1.4, 0.2, 5.1, 0.6, 20, True)
    _add_text(content2, "Project introduction", 1.4, 0.7, 4.3, 0.4, 12)
    _add_text(content2, "请在此输入文本内容请在此输入文本内容请在此输入文本内容请在此输入文本内容", 1.5, 2.0, 5.2, 2.2, 16)
    _add_text(content2, "关键词", 1.5, 4.6, 2.0, 0.4, 12)

    closing = prs.slides.add_slide(blank)
    _add_text(closing, "Thanks.And Your Slogan Here.", 1.2, 2.8, 6.0, 1.2, 44, True)
    _add_text(closing, "感谢您的聆听", 1.2, 4.2, 4.0, 0.5, 18)

    promo = prs.slides.add_slide(blank)
    _add_text(promo, "更多精品PPT资源尽在优品PPT！", 1.0, 3.0, 8.0, 1.0, 28)

    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))
    return path


def _all_texts(path: Path) -> list[str]:
    prs = Presentation(str(path))
    out: list[str] = []
    for slide in prs.slides:
        for shape in ppt_templates._iter_all_shapes(slide.shapes):
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                out.append(shape.text_frame.text.strip())
    return out


# ---------------------------------------------------------------------------
# 关键词与站点解析
# ---------------------------------------------------------------------------


def test_derive_template_queries_prefers_user_purpose() -> None:
    q = derive_template_queries("新能源 风电", title="某风电场年度复盘")
    assert q[0] == "新能源" and "风电" in q
    # 电商与新能源必须得到不同关键词，不能都落到泛词
    e = derive_template_queries("", title="抖音电商直播年度复盘")
    assert any("电商" in x or "直播" in x for x in e)
    n = derive_template_queries("", title="风光储一体化新能源电站运营复盘")
    assert "新能源" in n
    assert set(e) != set(n)
    assert derive_template_queries("", title="") == ["商务", "工作总结"]


def test_choose_font_pt_shrinks_long_text_inside_box() -> None:
    short_pt = _choose_font_pt(["一页结论"], 5.1, 0.6, 24.0, max_lines=1)
    long_pt = _choose_font_pt(["全年新增装机320MW，超额完成年度目标"], 5.1, 0.6, 24.0, max_lines=1)
    assert short_pt >= 20.0
    assert long_pt < short_pt
    assert long_pt >= 8.0


class _FakeResp:
    def __init__(self, text: str = "", content: bytes | None = None, status_code: int = 200) -> None:
        self.text = text
        self.content = content if content is not None else text.encode("utf-8")
        self.status_code = status_code

    def close(self) -> None:
        pass


class _FakeSession:
    def __init__(self, mapping: dict[str, _FakeResp]) -> None:
        self.mapping = mapping
        self.urls: list[str] = []

    def get(self, url: str, **kwargs):  # noqa: ANN001
        self.urls.append(url)
        for key, resp in self.mapping.items():
            if key in url:
                return resp
        return _FakeResp(status_code=404)


def test_search_ypppt_parses_and_excludes_non_template_entries() -> None:
    html_text = """
    <a href="/article/16362/16362.html" class="p-title"><font color="red">新能源</font>风力发电模板</a>
    <a href="/article/16361/16361.html" class="p-title">新能源风电素材下载</a>
    <a href="/article/16296/16296.html" class="p-title">电动汽车模板</a>
    """
    sess = _FakeSession({"search.php": _FakeResp(html_text)})
    rows = search_ypppt("新能源", session=sess)
    ids = [r["aid"] for r in rows]
    assert "16362" in ids and "16296" in ids
    assert "16361" not in ids  # 素材类不是模板
    assert rows[0]["aid"] == "16362"  # 标题完整命中排在前面
    assert rows[0]["detail_url"].startswith("https://www.ypppt.com/article/")


def test_resolve_ypppt_download_urls_prefers_pptx() -> None:
    page = '<a href="https://down.ypppt.com/uploads/soft/a.zip">zip</a><a href="https://down.ypppt.com/uploads/soft/a.pptx">pptx</a>'
    sess = _FakeSession({"d.php": _FakeResp(page)})
    urls = resolve_ypppt_download_urls("https://www.ypppt.com/article/1/1.html", "1", session=sess)
    assert urls[0].endswith(".pptx") and len(urls) == 2


def test_find_template_reuses_cached_valid_pptx(tmp_path: Path, monkeypatch) -> None:
    cache = tmp_path / "cache"
    _make_template(cache / "ypppt_999.pptx")
    (cache / "ypppt_999.json").write_text(
        '{"aid":"999","title":"缓存的新能源模板","url":"https://www.ypppt.com/article/1/999.html"}',
        encoding="utf-8",
    )

    def fake_search(query: str, **kwargs):  # noqa: ANN001
        return [
            {
                "aid": "999",
                "title": "新能源风电模板",
                "href": "/article/1/999.html",
                "detail_url": "https://www.ypppt.com/article/1/999.html",
                "score": 9,
            }
        ]

    monkeypatch.setattr(ppt_templates, "search_ypppt", fake_search)
    monkeypatch.setattr(ppt_templates, "list_ypppt_category", lambda *a, **k: [])

    def boom(*args, **kwargs):  # noqa: ANN001
        raise AssertionError("命中缓存时不应再解析下载页/联网下载")

    monkeypatch.setattr(ppt_templates, "resolve_ypppt_download_urls", boom)
    info = find_template(["新能源"], cache, timeout=10, min_content_slides=2)
    assert info is not None
    assert info["path"].name == "ypppt_999.pptx"
    assert info["title"] == "缓存的新能源模板"
    assert info["source"] == "优品PPT"


# ---------------------------------------------------------------------------
# 填充引擎
# ---------------------------------------------------------------------------


def test_fill_template_replaces_slots_clears_promo_and_prunes_unused(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path / "tpl.pptx")
    out = tmp_path / "out.pptx"
    pages = [
        {"layout": "cover", "title": "风光储电站年度复盘", "subtitle": "2026 并网效能分析", "meta": "2026-12-18 · 运维部"},
        {"layout": "toc", "title": "目录", "items": ["装机规模", "发电数据", "运维质量", "明年任务"]},
        {"layout": "section", "title": "装机规模", "subtitle": "Construction progress"},
        {"layout": "kpi", "title": "全年新增装机 320MW，超额完成目标", "subtitle": "风电光伏协同并网", "kpis": ["320MW：全年新增并网装机", "96.4%：设备综合可利用率", "48.2GWh：全年清洁发电量"]},
        {"layout": "bullets", "title": "并网消纳能力提升", "subtitle": "调度储能协同发力", "bullets": ["**调度协同**：与省调建立滚动会商机制", "**储能调峰**：午间充电功率提升至 60MW"]},
        {"layout": "closing", "title": "谢谢观看", "subtitle": "恳请批评指正"},
    ]
    stats = fill_template_pptx(tpl, out, pages, deck_title="风光储电站年度复盘")
    assert stats["source"] == "online" and stats["slides"] == 6
    prs = Presentation(str(out))
    assert len(prs.slides) == 6
    texts = _all_texts(out)
    joined = "\n".join(texts)
    # 内容和新封面/结尾写进去了
    assert "风光储电站年度复盘" in joined
    assert "320MW" in joined and "96.4%" in joined
    assert "调度协同" in joined and "与省调建立滚动会商机制" in joined
    assert "谢谢观看" in joined
    # 模板示例文案、水印、广告页、假数字都被清掉
    for bad in ("优品PPT", "ypppt", "请在此输入", "主产品一", "88%", "关键词", "Thanks.And", "更多精品PPT"):
        assert bad not in joined, bad
    # 章节页码/ PART 被重排，TOC 项进目录
    assert "PART ONE" in joined and "01" in texts
    assert "装机规模" in joined and "明年任务" in joined
    # 未用到的模板内容页（content1 有 3 槽位但只填了 1 页 KPI → content1 用了；content2 被删）
    # 输出 6 页 = 封面+目录+章节+2 内容+结尾，说明多余模板页与广告页都被删掉
    assert len(prs.slides) == 6


def test_fill_template_rejects_when_slots_not_enough(tmp_path: Path) -> None:
    tpl = _make_template(tmp_path / "tpl.pptx")
    # 合成模板有 2 个内容页，这里强制给 5 个内容页
    pages = [{"layout": "cover", "title": "标题"}] + [
        {"layout": "bullets", "title": f"第{i}页", "bullets": ["要点"]} for i in range(5)
    ]
    try:
        fill_template_pptx(tpl, tmp_path / "out.pptx", pages, deck_title="标题")
        raise AssertionError("槽位不够应抛 ValueError")
    except ValueError as exc:
        assert "内容页不足" in str(exc)


# ---------------------------------------------------------------------------
# 接入 doc.generate_report
# ---------------------------------------------------------------------------


def _ctx(tmp_path: Path) -> ToolContext:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
        artifact_dir=str(tmp_path / "artifacts"),
        upload_dir=str(tmp_path / "uploads"),
        storage_overrides_file=str(tmp_path / "storage-overrides.json"),
    )
    settings.ensure_dirs()

    class _Repo:
        def __init__(self) -> None:
            self.items: list[object] = []

        def add(self, item: object) -> None:
            self.items.append(item)

        def list(self, thread_id: str = "", limit: int = 200) -> list[object]:
            return self.items[:limit]

    return ToolContext(
        thread_id="th_r81",
        run_id="run_r81",
        trace_id="tr_r81",
        settings=settings,
        artifacts=_Repo(),  # type: ignore[arg-type]
        storage=LocalFileStorage(settings),
        material_text="",
        material_sources=[],
    )


BODY = """## 全年新增装机 320MW，超额完成目标 {kpi}
- 320MW：全年新增并网装机
- 96.4%：设备综合可利用率

## 并网消纳能力提升 {bullets}
- **调度协同**：与省调建立滚动会商机制
- **储能调峰**：午间充电功率提升至 60MW
"""


def test_generate_report_uses_online_template_without_theme_gate(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OFFICE_AGENT_PPT_ONLINE", "1")
    tpl = _make_template(tmp_path / "tpl.pptx")

    def fake_find(queries, cache_dir, **kwargs):  # noqa: ANN001
        return {
            "path": tpl,
            "title": "新能源风电模板",
            "source": "优品PPT",
            "site": "ypppt",
            "aid": "123",
            "url": "https://www.ypppt.com/article/1/123.html",
            "detail_url": "https://www.ypppt.com/article/1/123.html",
            "queries": list(queries),
            "stats": {"slides": 8, "text_slides": 5},
        }

    monkeypatch.setattr(ppt_templates, "find_template", fake_find)
    ctx = _ctx(tmp_path)
    res = generate_report(
        ctx,
        title="2026 启航",
        body=BODY,
        format="pptx",
        template_query="新能源 风电",
    )
    assert res.get("ok") is not False, res
    art = ctx.artifacts.items[-1]  # type: ignore[attr-defined]
    extra = art.extra
    assert extra["template_source"] == "online"
    assert extra["template_site"] == "优品PPT"
    assert extra["template_title"] == "新能源风电模板"
    assert "新能源" in extra["template_queries"]
    assert extra["family"] == "online_template"
    # 生成的文件确实是模板填充稿
    texts = "\n".join(_all_texts(Path(art.path)))
    assert "新能源风电模板" not in texts or "2026 启航" in texts
    assert "2026 启航" in texts
    assert "优品PPT" not in texts


def test_generate_report_falls_back_to_builtin_when_template_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OFFICE_AGENT_PPT_ONLINE", "1")
    monkeypatch.setattr(ppt_templates, "find_template", lambda *a, **k: None)
    ctx = _ctx(tmp_path)
    blocked = generate_report(ctx, title="2026 启航", body=BODY, format="pptx", template_query="新能源")
    assert blocked["ok"] is False and blocked["code"] == "needs_confirmation"
    # 有明确主题时回退内置引擎，并在 extra 标注来源
    ok = generate_report(ctx, title="2026 启航", body=BODY, format="pptx", theme="国风")
    assert ok.get("ok") is not False
    extra = ctx.artifacts.items[-1].extra  # type: ignore[attr-defined]
    assert extra["template_source"] == "builtin"
    assert extra["theme"] == "国风"
    assert extra["family"] == "ink"