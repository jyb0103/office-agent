"""工具注册表 / 子智能体 / 技能 / 文档小节抽取 单元测试。"""

from __future__ import annotations

from pathlib import Path

from app.agents.runtime import load_skills
from app.core.config import Settings
from app.domain.entities import Artifact
from app.infra.storage import LocalFileStorage
from app.services.docx_utils import strip_inline_citations_from_docx
from app.subagents.registry import REGISTRY as SUBAGENTS
from app.tools.builtin.doc import (
    _build_sections,
    _data_points,
    _split_sections,
    _strip_source_notes,
    artifact_stem,
    doc_title_for,
    generate_report,
)
from app.tools.registry import REGISTRY, build_schema
from app.tools.spec import ToolContext
from docx import Document

BASE_TOOLS = {
    "file.list",
    "file.read",
    "file.search",
    "file.delete",
    "doc.analyze_material",
    "doc.generate_report",
    "code.run_python",
    "todo.write",
    "todo.list",
}

# 高风险工具：执行前需人工审批
HIGH_RISK_TOOLS = {"doc.generate_report", "file.delete", "code.run_python"}


def test_base_tools_registered_with_risk():
    assert set(REGISTRY.names()) >= BASE_TOOLS
    assert REGISTRY.get("doc.generate_report") is not None
    assert REGISTRY.get("doc.generate_report").risk.value == "high"
    assert REGISTRY.get("file.read").risk.value == "low"
    assert REGISTRY.get("file.delete").risk.value == "high"


def test_analyze_material_is_read_only_so_no_approval():
    """素材体检只读、不写盘，不该每次都拦一道审批。"""
    spec = REGISTRY.get("doc.analyze_material")
    assert spec is not None
    assert spec.risk.value == "low"
    assert spec.requires_approval_default is False


def test_high_risk_tools_require_approval_by_default():
    """高风险工具的 requires_approval_default 必须为 True。"""
    for name in HIGH_RISK_TOOLS:
        spec = REGISTRY.get(name)
        assert spec is not None, f"{name} 未注册"
        assert spec.requires_approval_default is True, f"{name} 应默认需要审批"


def test_add_tool_without_touching_core():
    def echo(ctx, text: str, times: int = 1) -> dict:
        return {"text": text * times, "_summary": "已回显"}

    REGISTRY.register("test.echo", "回显文本（扩展点测试）", risk="low")(echo)
    try:
        spec = REGISTRY.get("test.echo")
        assert spec is not None
        properties = spec.schema["properties"]
        assert properties["text"] == {"type": "string"}
        assert properties["times"]["type"] == "integer"
        assert spec.schema["required"] == ["text"]
        assert "ctx" not in properties
    finally:
        REGISTRY.remove("test.echo")
    assert "test.echo" not in REGISTRY.names()


def test_schema_infers_types_from_future_annotations():
    def sample(ctx, text: str, count: int, flag: bool = False) -> dict:
        return {}

    schema = build_schema(sample)
    assert schema["properties"]["count"]["type"] == "integer"
    assert schema["properties"]["flag"]["type"] == "boolean"
    assert schema["required"] == ["text", "count"]


def test_approval_rules_intersect_high_risk():
    assert REGISTRY.approval_tools({"doc.generate_report"}) == ["doc.generate_report"]
    assert REGISTRY.approval_tools({"file.read"}) == []
    assert REGISTRY.approval_tools(set()) == []


def test_subagents_one_impl_two_placeholders():
    names = {spec.name: spec for spec in SUBAGENTS.all()}
    assert names["doc_agent"].status == "implemented"
    assert names["doc_agent"].tools == ["file.read", "doc.generate_report"]
    for name in ("sheet_agent", "research_agent"):
        assert names[name].status == "placeholder"
        assert names[name].tools == []


def test_skills_loaded_with_frontmatter():
    skills = load_skills()
    assert "weekly-report" in skills
    skill = skills["weekly-report"]
    assert skill.enabled is True
    assert "周报" in skill.triggers
    # 周报技能已换成 genoffice 的开源版本；来源和星标要能追溯，不能只剩一个内部标题
    assert "weekly-report specialist" in skill.content
    assert skill.source == "genspark-ai/genoffice"
    assert skill.stars == 13467
    assert skill.badge == "开源"


# ---------- 文档小节抽取 ----------
WEEKLY = """会议记录
时间：2026-10-20 14:00
参会人员：张三、李四
一、本周进展
工作台原型完成三栏布局与 SSE 流式渲染。
Agent 主链路联调通过，覆盖 12 个接口。
二、关键数据
周报生成耗时 1.1 秒，DOCX 平均 37KB。
三、风险与问题
前端在 1024px 以下右栏抽屉有闪烁风险。
四、下周计划
完成真实模型错误降级验证。"""


def sections(text: str, template: str = "weekly") -> dict[str, list[str]]:
    return {
        section["heading"]: section["paragraphs"]
        for section in _build_sections(
            template, text, [{"filename": "会议记录.docx", "text": text}], ""
        )
    }


def test_split_numbering_variants():
    variants = [
        WEEKLY,
        "1. 本周进展\n完成登录联调。\n2. 关键数据\n覆盖 12 个接口。\n3. 风险与问题\n延期 2 天。\n4. 下周计划\n完成压测。",
        "（一）本周进展\n完成登录联调。\n（二）关键数据\n覆盖 12 个接口。\n（三）风险与问题\n延期 2 天。\n（四）下周计划\n完成压测。",
        "## 一、本周进展\n完成登录联调。\n## 二、关键数据\n覆盖 12 个接口。\n## 三、风险与问题\n延期 2 天。\n## 四、下周计划\n完成压测。",
    ]
    for text in variants:
        parts, _preamble = _split_sections(text)
        assert {"progress", "data", "risk", "plan"} <= set(parts)
        assert "完成" in parts["progress"]


def test_weekly_sections_do_not_bleed():
    parsed = sections(WEEKLY)
    progress = parsed["本周进展"]
    plan = parsed["下周计划"]
    data = parsed["关键数据"]
    assert any("工作台原型" in line for line in progress)
    assert not any("完成真实模型错误降级验证" in line for line in progress)
    assert any("完成真实模型错误降级验证" in line for line in plan)
    assert not any("工作台原型" in line for line in plan)
    assert any("37KB" in line for line in data)
    assert not any("时间" in line or "参会" in line for line in data)


def test_summary_uses_first_two_progress_sentences():
    summary = sections(WEEKLY)["摘要"][0]
    assert "工作台原型" in summary
    assert "Agent 主链路" in summary
    assert "真实模型错误降级验证" not in summary
    assert "。；" not in summary


def test_meeting_sections():
    text = (
        "会议纪要\n时间：2026-10-20\n一、议题与讨论\n讨论周报模板与审批流程。\n"
        "二、结论与待办\n下周一评审周报模板。"
    )
    parsed = sections(text, "meeting")
    assert any("周报模板" in line for line in parsed["议题与讨论"])
    assert not any("下周一评审" in line for line in parsed["议题与讨论"])
    assert any("下周一评审" in line for line in parsed["结论与待办"])


def test_no_headings_keeps_global_fallback():
    text = "本周完成登录联调，覆盖 12 个接口。\n风险：支付延期 2 天。\n下周计划完成压测。"
    assert _split_sections(text)[0] == {}
    parsed = sections(text)
    assert any("登录联调" in line for line in parsed["本周进展"])
    assert any("支付延期" in line for line in parsed["风险与问题"])
    assert any("压测" in line for line in parsed["下周计划"])


def test_sections_follow_the_material_not_the_template():
    """素材自己分了小节，就照它的标题与顺序排——不换成模板词。

    以前「二、退款率复盘」会被归成「关键数据」，用户在自己的文档里找不到自己写的那节。
    """
    text = (
        "退款率复盘\n"
        "一、这周做了什么\n把退款率口径从支付时间改成下单时间，覆盖 3 个渠道。\n"
        "二、退款率复盘\n口径切换后一周 1.2%，比原来的 1.5% 低。\n"
        "三、附：联系人\n财务张三负责对账，产品李四负责口径。\n"
    )
    parsed = sections(text)

    assert "这周做了什么" in parsed
    assert "退款率复盘" in parsed
    assert "附：联系人" in parsed  # 词表里没有的中文序号小节也认
    # 模板词不该出现：这些话素材里没有
    assert "本周进展" not in parsed
    assert "关键数据" not in parsed


def test_missing_section_is_not_fabricated():
    """素材没写风险就不出现「风险与问题」，也不写一句「素材里没有」。"""
    text = "一、本周进展\n完成登录联调，覆盖 12 个接口。"
    parsed = sections(text)

    assert "风险与问题" not in parsed
    assert "下周计划" not in parsed
    assert not any("素材里没有" in line for lines in parsed.values() for line in lines)


def test_title_comes_from_the_material_first_line():
    """素材首行是标题就用它；首行是栏目行或通用词时退回「素材名 · 类型」。"""
    from app.tools.builtin.doc import title_from_material

    sources = [{"filename": "素材.docx"}]
    assert title_from_material(
        "summary", sources, "退款率复盘\n一、口径\n改成下单时间。"
    ).startswith("退款率复盘 · ")
    # 首行是栏目行 → 不是标题
    assert title_from_material(
        "meeting", sources, "时间：2026-11-07\n一、议题\n讨论模板。"
    ).startswith("素材 · ")
    # 首行是通用词「工作周报」→ 没有信息量，退回素材名
    assert title_from_material("weekly", sources, "工作周报\n一、进展\n联调完成。").startswith(
        "素材 · "
    )


def test_data_points_skip_headers():
    assert _data_points("时间：2030-01-01 14:00\n参会人员：3 人\n周报耗时 1.1 秒。") == [
        "周报耗时 1.1 秒。"
    ]


def test_data_points_skip_figure_captions():
    """图注里的数字不是「关键数据」，别再出现「图1 杉道晴光」这种条目。"""
    assert _data_points("图1 杉道晴光\n【素材.docx】\n2026 年 10 月完成 3 个需求。") == [
        "2026 年 10 月完成 3 个需求。"
    ]


def test_script_facts_go_into_data_section():
    facts = {
        "totals": {"files": 1, "paragraphs": 7, "chars": 742, "images": 2, "tables": 1},
        "files": [{"figures": ["图1 杉道晴光", "图2 檐下望秋"]}],
    }
    parsed = {
        section["heading"]: section["paragraphs"]
        for section in _build_sections(
            "weekly", WEEKLY, [{"filename": "周报.docx", "text": WEEKLY}], "", facts
        )
    }
    data = parsed["关键数据"]
    assert any("742" in line and "7 段" in line for line in data)
    assert any("内嵌图片 2 张" in line for line in data)
    assert any("图1 杉道晴光" in line for line in data)
    # 真实数据排在前面，正文里的数字点跟在后面
    assert "742" in data[0]


def test_summary_template_uses_original_text_not_defaults():
    essay = "走观秋\n图1 杉道晴光\n秋日午后，我取完快递往回走，路旁的水杉不知什么时候就黄了。阳光从枝桠间漏下来。"
    parsed = {
        section["heading"]: section["paragraphs"]
        for section in _build_sections(
            "summary", essay, [{"filename": "走观秋.docx", "text": essay}], ""
        )
    }
    assert "水杉" in parsed["摘要"][0]
    assert "本周进展" not in parsed
    assert "完成了本周既定任务的梳理与交付" not in "\n".join(
        line for lines in parsed.values() for line in lines
    )


def test_todo_write_empty_plan_is_not_error():
    from types import SimpleNamespace

    ctx = SimpleNamespace(todos=[{"id": "t1", "content": "x", "status": "pending"}])
    result = REGISTRY.get("todo.write").handler(ctx, [])
    assert result["ok"] is True
    assert result["_summary"] == "计划为空，已忽略"
    assert result["todos"] == ctx.todos


# ---------- 产物文件名：同一天多份也得一眼分得清 ----------


class _ArtifactRepo:
    def __init__(self) -> None:
        self.items: list[Artifact] = []

    def add(self, artifact: Artifact) -> Artifact:
        self.items.append(artifact)
        return artifact


def _doc_context(tmp_path: Path, text: str, sources: list[str]) -> ToolContext:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
        artifact_dir=str(tmp_path / "artifacts"),
        upload_dir=str(tmp_path / "uploads"),
    )
    settings.ensure_dirs()
    return ToolContext(
        thread_id="th_1",
        run_id="run_1",
        trace_id="tr_1",
        settings=settings,
        artifacts=_ArtifactRepo(),  # type: ignore[arg-type]
        storage=LocalFileStorage(settings),
        material_text=text,
        material_sources=[{"filename": name, "text": text} for name in sources],
    )


ESSAY = "走观秋\n秋日午后，路旁的水杉不知什么时候就黄了。\n图1 杉道晴光"


def test_report_numbering_follows_the_document_type(tmp_path: Path) -> None:
    """标题写着「周报」就按周报排（一、），写着「技术方案」就按方案排（1.1.1）。

    编号是唯一一个「按文档类型换」的维度：判错一档，代价只是编号款式不对，
    字号行距不受影响——所以它敢从标题里猜，猜错了也不至于毁掉整份稿子。
    """
    body = "## 本周概况\n\n正文。\n\n### 采集节点\n\n正文。\n"
    cases = (
        ("W46 周报", ["一、本周概况", "（一）采集节点"]),
        ("支付技术方案", ["1. 本周概况", "1.1 采集节点"]),
        ("会议纪要", ["本周概况", "采集节点"]),
    )
    for index, (title, expected) in enumerate(cases):
        root = tmp_path / f"num{index}"
        root.mkdir(parents=True, exist_ok=True)
        ctx = _doc_context(root, "素材正文", ["素材.docx"])
        result = generate_report(ctx, title=title, body=body, format="docx")
        headings = [
            p.text
            for p in Document(result["path"]).paragraphs
            if p.style.name.startswith("Heading") and p.text.strip()
        ]
        assert headings == expected, title


def test_other_formats_keep_the_material_structure(tmp_path: Path):
    """txt / pptx / xlsx 走的是同一份 sections：素材小节名换了，三种产物一起换。"""
    ctx = _doc_context(tmp_path, REFUND, ["退款率复盘.docx"])
    generate_report(ctx, template="weekly", format="txt")

    path = Path(ctx.artifacts.items[0].path)  # type: ignore[attr-defined]
    text = path.read_text(encoding="utf-8")
    # 纯文本用【】分层，标记来自 text_lexicon
    assert "【这周做了什么】" in text
    assert "【退款率复盘】" in text
    assert "【本周进展】" not in text

    from app.services import pptx_utils

    ctx2 = _doc_context(tmp_path, REFUND, ["退款率复盘.docx"])
    generate_report(ctx2, template="weekly", format="pptx", allow_defaults=True)
    pages = pptx_utils.extract_slides(Path(ctx2.artifacts.items[0].path))  # type: ignore[attr-defined]
    titles = [page["title"] for page in pages]
    assert "这周做了什么" in titles
    assert "本周进展" not in titles


def test_from_source_renders_material_verbatim_without_body(tmp_path: Path):
    """长素材「按原文整理」：不用模型重打 body，内核直接按标题/段落/表格整篇排版。"""
    lines = ["语法大全", "前言", "这是一段说明文字。"]
    for index in range(1, 6):
        lines += [
            f"第{index}章 主题{index}",
            f"{index}.1 小节{index}",
            f"这是第{index}章正文，只陈述原文内容。",
            "项目 | 说明",
            f"规则{index} | 用法说明{index}",
        ]
    text = "\n".join(lines)
    ctx = _doc_context(tmp_path, text, ["语法大全.docx"])
    result = generate_report(ctx, title="语法大全", format="pdf", from_source=True)
    assert result["filename"].endswith(".pdf")
    assert result["size"] > 1000
    # 预览文本里能看见各章标题与表尾内容，说明没有丢节、没丢表
    artifact = ctx.artifacts.items[0]  # type: ignore[attr-defined]
    preview = Path(artifact.extra["text_path"]).read_text(encoding="utf-8")
    assert "第1章 主题1" in preview
    assert "第5章 主题5" in preview
    assert "规则5" in preview
    assert "用法说明5" in preview


REFUND = (
    "退款率复盘\n"
    "一、这周做了什么\n把退款率口径从支付时间改成下单时间，覆盖 3 个渠道。\n"
    "二、退款率复盘\n口径切换后一周 1.2%，比原来的 1.5% 低。\n"
)


def test_no_material_leaves_a_clean_skeleton(tmp_path: Path):
    """没素材时给干净的空架子，不是每节各写一句「素材里没有…」。"""
    ctx = _doc_context(tmp_path, "", [])
    generate_report(ctx)

    document = Document(ctx.artifacts.items[0].path)  # type: ignore[attr-defined]
    texts = [paragraph.text for paragraph in document.paragraphs]
    assert not any("素材里没有" in text for text in texts)
    # 标题下面一行说明「这是框架、等素材」，比正文里五句「没有」有用
    assert any("待补素材" in text for text in texts)
    assert any("摘要" in text for text in texts)


def test_body_markdown_decides_the_structure(tmp_path: Path):
    """给了 body 就按它排版：标题层级、表格、列表都如实还原，不再套六节骨架。"""
    ctx = _doc_context(tmp_path, ESSAY, ["随笔.docx"])
    body = (
        "## 一句话结论\n这周的活干完了。\n\n"
        "## 进度\n\n| 事项 | 结果 |\n|---|---|\n| 联调 | 完成 |\n\n"
        "## 风险与问题\n1. 接口总数未提供。\n"
    )
    generate_report(ctx, body=body)

    document = Document(ctx.artifacts.items[0].path)  # type: ignore[attr-defined]
    texts = [paragraph.text for paragraph in document.paragraphs]
    assert "一、一句话结论" in texts
    assert "二、进度" in texts
    assert len(document.tables) == 1
    # 骨架里的「本周进展」「关键数据」不该再出现
    assert not any("关键数据" in text for text in texts)


def test_body_markdown_drives_every_output_format(tmp_path: Path):
    """body 是同一份，txt/pdf/xlsx/pptx 不能各自退回素材骨架。

    2026-12-15 的缺口：docx 认 body，其余格式只认素材抽出来的 sections，
    模型写的正文和表格在 PDF / Excel / PPT / txt 里直接消失。
    """
    body = (
        "## 一句话结论\n这周的活干完了。\n\n"
        "## 进度\n\n| 事项 | 结果 |\n|---|---|\n| 联调 | 完成 |\n\n"
        "## 风险与问题\n1. 接口总数未提供。\n"
    )

    ctx = _doc_context(tmp_path / "txt", ESSAY, ["随笔.docx"])
    (tmp_path / "txt").mkdir(parents=True, exist_ok=True)
    txt = generate_report(ctx, body=body, format="txt")
    text = Path(txt["path"]).read_text(encoding="utf-8")
    assert "【进度】" in text
    assert "联调 | 完成" in text
    assert "退款率复盘" not in text

    from app.services import pdf_utils

    ctx = _doc_context(tmp_path / "pdf", ESSAY, ["随笔.docx"])
    (tmp_path / "pdf").mkdir(parents=True, exist_ok=True)
    pdf = generate_report(ctx, body=body, format="pdf")
    pages = pdf_utils.extract_pages(pdf["path"])
    pdf_text = "\n".join(page["text"] for page in pages)
    assert "进度" in pdf_text
    assert "联调" in pdf_text and "完成" in pdf_text

    from openpyxl import load_workbook

    ctx = _doc_context(tmp_path / "xlsx", ESSAY, ["随笔.docx"])
    (tmp_path / "xlsx").mkdir(parents=True, exist_ok=True)
    xlsx = generate_report(ctx, body=body, format="xlsx")
    workbook = load_workbook(xlsx["path"])
    assert "概览" in workbook.sheetnames
    assert "进度" in workbook.sheetnames
    sheet = workbook["进度"]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=1, max_row=14, max_col=2)]
    assert ["事项", "结果"] in rows
    assert ["联调", "完成"] in rows

    from app.services import pptx_utils

    ctx = _doc_context(tmp_path / "pptx", ESSAY, ["随笔.docx"])
    (tmp_path / "pptx").mkdir(parents=True, exist_ok=True)
    pptx = generate_report(ctx, body=body, format="pptx", allow_defaults=True)
    pages = pptx_utils.extract_slides(pptx["path"])
    titles = [page["title"] for page in pages]
    assert "进度" in titles
    flat = " ".join(item for page in pages for item in page["bullets"])
    assert "事项 | 结果" in flat and "联调 | 完成" in flat
    assert "事项：联调" not in flat


def test_pptx_can_be_made_from_prompt_only_with_layout_hints(tmp_path: Path):
    """用户只给一段需求、没有上传素材时，也能按 body 的版式提示从零做一份 PPT。"""
    from app.services import pptx_utils

    ctx = _doc_context(tmp_path, "", [])
    body = (
        "## 本周三件事 {cards}\n"
        "- **联调完成**：登录与订单接口通过回归\n"
        "- **转化回升**：新客首单转化提升到 34%\n"
        "- **风险收敛**：支付回调超时已进入灰度\n\n"
        "## 核心数据 {kpi}\n- 87% 接口联调完成率\n- +12% 新客转化环比\n\n"
        "## 当前进度\n| 事项 | 状态 |\n|---|---|\n| 登录联调 | 已完成 |\n"
    )
    res = generate_report(ctx, title="产品周会进展", subtitle="第 51 周", body=body, format="pptx", theme="极光")
    pages = pptx_utils.extract_slides(res["path"])
    titles = [page["title"] for page in pages]
    assert titles[0] == "产品周会进展"
    assert "本周三件事" in titles and "核心数据" in titles and "当前进度" in titles
    flat = " ".join(item for page in pages for item in page["bullets"])
    assert "87%" in flat and "登录联调 | 已完成" in flat
    # 卡片页不会把「**短标题**：说明」原样留着 **
    assert "**" not in flat


def test_xlsx_from_prompt_splits_sheets_by_intent(tmp_path: Path):
    """Excel 按 `##` 的业务名拆工作表：概览导航 + 排期 + 指标，并自动套格式。"""
    from openpyxl import load_workbook

    ctx = _doc_context(tmp_path, "", [])
    body = (
        "本周三条主线按期交付。\n"
        "- **联调**：登录与订单接口通过回归\n\n"
        "## 下周排期\n\n"
        "| 事项 | 负责人 | 状态 | 截止日期 | 工作量 |\n"
        "|---|---|---|---|---|\n"
        "| 支付回调重试 | 敬一博 | 进行中 | 2026-12-21 | 2 |\n"
        "| 灰度验收 | 王敏 | 待办 | 2026-12-23 | 1 |\n\n"
        "## 核心指标\n\n"
        "| 指标 | 本周 | 上周 | 环比 |\n"
        "|---|---|---|---|\n"
        "| 新客首单转化率 | 34.0% | 30.4% | 11.8% |\n"
        "| 接口联调完成率 | 87.0% | 72.0% | 15.0% |\n"
    )
    res = generate_report(ctx, title="产品周会进展", subtitle="第 51 周", body=body, format="xlsx", theme="海盐")
    workbook = load_workbook(res["path"])
    assert workbook.sheetnames == ["概览", "下周排期", "核心指标"]

    schedule = workbook["下周排期"]
    rows = [[cell.value for cell in row] for row in schedule.iter_rows(min_row=1, max_row=16, max_col=5)]
    assert ["事项", "负责人", "状态", "截止日期", "工作量"] in rows
    from datetime import datetime

    assert ["支付回调重试", "敬一博", "进行中", datetime(2026, 12, 21), 2] in rows
    # 能求和的列有合计公式；状态列只保留常规文本（不再上语义底色），但有下拉验证
    assert any(isinstance(value, str) and value.startswith("=SUM(") for row in rows for value in row)
    status_cells = [cell for row in schedule.iter_rows(max_col=5) for cell in row if cell.value == "待办"]
    assert status_cells and (status_cells[0].fill.fill_type or "none") == "none"
    validations = schedule.data_validations.dataValidation
    assert any(dv.type == "list" and "待办" in (dv.formula1 or "") for dv in validations)

    metrics = workbook["核心指标"]
    percent_cells = [
        cell for row in metrics.iter_rows(max_col=4) for cell in row if cell.number_format.endswith("%")
    ]
    assert percent_cells and percent_cells[0].value == 0.34


def test_xlsx_clean_monochrome_with_formulas_and_validation(tmp_path: Path):
    """Excel 固定白底黑字、无任何底纹，并把公式、验证、跨表导航做实。"""
    from openpyxl import load_workbook

    ctx = _doc_context(tmp_path, "", [])
    body = (
        "## 预算执行\n\n"
        "| 项目 | 状态 | 优先级 | 开始日期 | 结束日期 | 预算(万元) | 实际支出(万元) |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 支付回调重试 | 进行中 | 高 | 2026-12-15 | 2026-12-21 | 120 | 98 |\n"
        "| 灰度验收 | 待办 | 中 | 2026-12-18 | 2026-12-23 | 60 | 45 |\n\n"
        "## 采购明细\n\n"
        "| 物品 | 单价 | 数量 | 状态 |\n"
        "|---|---|---|---|\n"
        "| 测试服务器 | ¥12,000.00 | 2 | 已完成 |\n"
        "| 显示设备 | 3500元 | 4 | 进行中 |\n"
    )
    res = generate_report(ctx, title="预算复盘", body=body, format="xlsx", theme="极光")
    workbook = load_workbook(res["path"])
    assert workbook.sheetnames == ["概览", "预算执行", "采购明细"]
    assert workbook.calculation.fullCalcOnLoad is True

    budget = workbook["预算执行"]
    assert budget.freeze_panes and budget.auto_filter.ref
    header_cell = next(cell for row in budget.iter_rows() for cell in row if cell.value == "项目")
    assert header_cell.fill.fill_type in (None, "none")
    assert header_cell.font.bold is True
    assert header_cell.font.color.rgb.endswith("000000")
    values = [cell.value for row in budget.iter_rows() for cell in row]
    assert any(isinstance(v, str) and v.startswith("=IFERROR(") and "-" in v for v in values)
    assert any(isinstance(v, str) and v.startswith("=IFERROR(") and "/" in v for v in values)
    assert any(isinstance(v, str) and v.startswith("=SUM(") for v in values)
    assert any(isinstance(v, str) and "AVERAGE(" in v for v in values)
    assert any(isinstance(v, str) and v.startswith("=COUNTA(") for v in values)
    assert "工期(天)" in values
    assert len(budget.data_validations.dataValidation) >= 2

    purchase = workbook["采购明细"]
    p_values = [cell.value for row in purchase.iter_rows() for cell in row]
    assert "金额" in p_values
    assert any(isinstance(v, str) and v.startswith("=IFERROR(") and "*" in v for v in p_values)

    overview = workbook["概览"]
    o_values = [cell.value for row in overview.iter_rows() for cell in row]
    assert any(isinstance(v, str) and "COUNTA(" in v for v in o_values)
    assert any(isinstance(v, str) and "SUM(" in v for v in o_values)
    links = [
        (cell.hyperlink.target or "") + (cell.hyperlink.location or "")
        for row in overview.iter_rows()
        for cell in row
        if cell.hyperlink
    ]
    assert any("预算执行" in (loc or "") for loc in links)
    all_cells = [cell for ws in workbook.worksheets for row in ws.iter_rows() for cell in row if cell.value is not None]
    assert all((cell.fill.fill_type or "none") == "none" for cell in all_cells)
    assert all(cell.font.color is None or str(cell.font.color.rgb).upper().endswith("000000") for cell in all_cells)


def test_xlsx_unifies_money_units_symbols_and_overview_alignment(tmp_path: Path):
    """金额统一换算为元并用 ¥；概览工作表名与合计值居中；异质指标不硬凑合计。"""
    from openpyxl import load_workbook

    ctx = _doc_context(tmp_path, "", [])
    body = (
        "## 预算执行\n\n"
        "| 项目 | 状态 | 预算(万元) | 实际支出(万元) |\n"
        "|---|---|---|---|\n"
        "| 支付回调重试 | 进行中 | 120 | 98 |\n"
        "| 灰度验收 | 待办 | 60 | 45 |\n\n"
        "## 采购明细\n\n"
        "| 物品 | 单价 | 数量 | 状态 |\n"
        "|---|---|---|---|\n"
        "| 测试服务器 | ¥12,000.00 | 2 | 已完成 |\n"
        "| 显示设备 | 3500元 | 4 | 进行中 |\n\n"
        "## 核心指标\n\n"
        "| 指标 | 目标 | 实际 |\n"
        "|---|---|---|\n"
        "| 接口联调完成数 | 100 | 87 |\n"
        "| 交付周期(天) | 12 | 9 |\n"
    )
    res = generate_report(ctx, title="预算复盘", body=body, format="xlsx")
    wb = load_workbook(res["path"])
    money_fmt = "¥#,##0.00;-¥#,##0.00"

    def header_row(ws, first: str) -> int:
        return next(cell.row for row in ws.iter_rows() for cell in row if cell.value == first)

    budget = wb["预算执行"]
    b_row = header_row(budget, "项目")
    b_headers = [cell.value for cell in budget[b_row]]
    assert "预算" in b_headers and "实际支出" in b_headers
    assert "预算(万元)" not in b_headers
    b_col = b_headers.index("预算") + 1
    b_cell = budget.cell(row=b_row + 1, column=b_col)
    assert b_cell.value == 1200000
    assert b_cell.number_format == money_fmt
    assert b_cell.alignment.horizontal == "center"
    for cell in budget[b_row]:
        bottom = cell.border.bottom
        assert bottom.style == "hair"
        assert str(bottom.color.rgb).endswith("000000")
    for row in budget.iter_rows(min_row=b_row, max_row=budget.max_row):
        for cell in row:
            if cell.value is None:
                continue
            for side in (cell.border.left, cell.border.right, cell.border.top, cell.border.bottom):
                assert side.style == "hair"
                assert str(side.color.rgb).endswith("000000")

    purchase = wb["采购明细"]
    p_row = header_row(purchase, "物品")
    p_headers = [cell.value for cell in purchase[p_row]]
    u_col = p_headers.index("单价") + 1
    assert purchase.cell(row=p_row + 1, column=u_col).value == 12000
    assert purchase.cell(row=p_row + 2, column=u_col).value == 3500
    assert purchase.cell(row=p_row + 1, column=u_col).number_format == money_fmt
    assert purchase.cell(row=p_row + 1, column=u_col).alignment.horizontal == "center"
    assert "金额" in p_headers
    sum_cell = next(
        cell for row in purchase.iter_rows(min_row=p_row + 1) for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=SUM(")
    )
    assert sum_cell.alignment.horizontal == "center"
    avg_cell = next(
        cell for row in purchase.iter_rows(min_row=p_row + 1) for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=IFERROR(AVERAGE(")
    )
    assert avg_cell.alignment.horizontal == "center"
    count_row = next(
        row[0].row for row in purchase.iter_rows(min_row=p_row + 1) if row[0].value == "记录数"
    )
    assert purchase.cell(row=count_row, column=2).alignment.horizontal == "center"

    metrics = wb["核心指标"]
    m_row = header_row(metrics, "指标")
    m_values = [cell.value for row in metrics.iter_rows(min_row=m_row + 1) for cell in row]
    assert "合计" not in m_values and "平均" not in m_values
    assert "记录数" in m_values

    overview = wb["概览"]
    o_row = header_row(overview, "工作表")
    headers = {cell.value: cell.column for cell in overview[o_row]}
    rows_by_name = {
        overview.cell(row=r, column=headers["工作表"]).value: r
        for r in range(o_row + 1, o_row + 1 + 3)
    }
    for name, row in rows_by_name.items():
        name_cell = overview.cell(row=row, column=headers["工作表"])
        total_cell = overview.cell(row=row, column=headers["合计值"])
        assert name_cell.alignment.horizontal == "center"
        assert total_cell.alignment.horizontal == "center"
        if name in ("预算执行", "采购明细"):
            assert total_cell.number_format == money_fmt
            assert isinstance(total_cell.value, str) and total_cell.value.startswith("=IFERROR(SUM(")
        if name == "预算执行":
            assert overview.cell(row=row, column=headers["主要数值列"]).value == "预算"
        if name == "采购明细":
            assert overview.cell(row=row, column=headers["主要数值列"]).value == "金额"
        if name == "核心指标":
            assert total_cell.value == "—"
    budget_total = overview.cell(row=rows_by_name["预算执行"], column=headers["合计值"]).value
    assert "SUM('预算执行'!C" in budget_total


def test_artifact_filename_follows_agent_title(tmp_path: Path):
    """产物直接按 Agent 起的标题命名：不叠素材前缀、不追加类型/日期/周次。"""
    ctx = _doc_context(tmp_path, ESSAY, ["meeting_notes.docx"])

    result = generate_report(
        ctx,
        title="产品周会摘要（2026-W43）",
        files=["meeting_notes.docx"],
        body="## 本周进展\n\n主链路已经打通。",
        template="summary",
    )

    assert result["filename"] == "产品周会摘要（2026-W43）.docx"
    assert "meeting_notes" not in result["filename"]
    assert "_2026-W" not in result["filename"]


def test_artifact_filename_falls_back_to_material_title(tmp_path: Path):
    """没传 title 时取素材首行标题当文件名，不再拼「_文件摘要_日期」。"""
    ctx = _doc_context(tmp_path, ESSAY, ["随笔.docx"])
    result = generate_report(ctx, template="summary")

    assert result["filename"] == "走观秋.docx"


def test_artifact_filename_generic_material_title_falls_back_to_source(tmp_path: Path):
    """素材首行只是「工作周报」这类通用词时，退回素材名。"""
    text = "工作周报\n\n本周完成了接口联调。\n"
    ctx = _doc_context(tmp_path, text, ["随笔.docx"])
    result = generate_report(ctx, template="summary")

    assert result["filename"] == "随笔.docx"


def test_artifact_stem_type_date_fallback():
    """无标题、无素材时才退回「类型（日期/周次）」。"""
    assert artifact_stem("", "summary", [], "", today="2026-10-26") == "文件摘要（2026-10-26）"
    assert artifact_stem("", "weekly", [], "", today="2026-10-26").startswith("工作周报（2026-W")


def test_summary_without_material_does_not_create_empty_file(tmp_path: Path):
    """没有素材、也没写正文：不生成「文件摘要」空壳，免得被当成交付物。"""
    ctx = _doc_context(tmp_path, "", [])

    result = generate_report(ctx, template="summary")

    assert result["ok"] is False
    assert result["_summary"] == "没有可摘要的素材，未生成文件"
    assert ctx.artifacts.items == []  # type: ignore[attr-defined]


def test_body_doc_filename_follows_title(tmp_path: Path):
    """模型自己写了正文：文件名只跟标题走，不叠素材名、也不叫「工作周报」。"""
    ctx = _doc_context(tmp_path, ESSAY, ["meeting_notes.docx"])

    result = generate_report(
        ctx,
        title="2026 年寒假放假通知",
        files=["meeting_notes.docx"],
        body="## 放假安排\n\n具体时间以学校通知为准。",
        doc_type="通知",
    )

    assert result["filename"] == "2026 年寒假放假通知.docx"
    assert "meeting_notes" not in result["filename"]


def test_source_name_drops_date_tail_and_keeps_brackets_whole(tmp_path: Path):
    """没有首行标题时退回素材名：去掉日期尾巴，截断时不把括号切成半截。"""
    long_line = "秋日午后，我取完快递往回走，无意间抬头，路旁的水杉不知什么时候就黄了。"
    ctx = _doc_context(tmp_path, long_line, ["24级软件工程（智慧能源）2026-10-26.docx"])
    result = generate_report(ctx, template="summary")
    artifact = ctx.artifacts.items[0]  # type: ignore[attr-defined]

    assert result["filename"] == "24级软件工程（智慧能源）.docx"
    assert artifact.filename == result["filename"]


def test_doc_title_uses_source_name():
    """文档标题也带素材名，不再是千人一面的「素材摘要（日期）」。"""
    assert doc_title_for("summary", [{"filename": "随笔.docx"}]) == "随笔 · 文件摘要"
    # 没有素材时才退回「类型（日期）」
    assert doc_title_for("summary", []).startswith("文件摘要（")
    assert doc_title_for("weekly", [{"filename": "周报.docx"}]).startswith("周报 · 工作周报（")


def test_artifact_filename_dedupes_with_number(tmp_path: Path):
    """同一份素材同一天再生成一次：第二名用 (2)，不用随机串。"""
    ctx = _doc_context(tmp_path, ESSAY, ["随笔.docx"])
    first = generate_report(ctx, template="summary")
    ctx2 = _doc_context(tmp_path, ESSAY, ["随笔.docx"])
    ctx2.storage = ctx.storage  # 同一个产物目录
    second = generate_report(ctx2, template="summary")

    assert first["filename"] != second["filename"]
    assert "(2).docx" in second["filename"]


def test_artifact_records_sources_for_right_panel(tmp_path: Path):
    """产物 extra 里留素材来源：右栏提示要说明「这份从哪来」。"""
    ctx = _doc_context(tmp_path, ESSAY, ["随笔.docx", "周记.docx"])
    generate_report(ctx, template="summary")
    artifact = ctx.artifacts.items[0]  # type: ignore[attr-defined]

    assert artifact.extra["sources"] == ["随笔.docx", "周记.docx"]
    # 素材来源留在 extra 给右栏提示，不再往文件名里塞「等2份」。
    assert artifact.filename == "走观秋.docx"


# ---------- 文件摘要：按结构成文，不再「取前两句」 ----------

ESSAY_FULL = (
    "走观秋\n"
    "照片《杉道晴光》感悟\n"
    "图1 杉道晴光\n"
    "秋日午后，我取完快递往回走，无意间抬头，路旁的水杉不知什么时候就黄了。"
    "阳光从枝桠间漏下来，在路面洒下一片光影。其实不用特意去找，校园的秋天，走着走着就撞见了。\n"
    "照片《檐下望秋》感悟\n"
    "图2 檐下望秋\n"
    "下课铃一响，我无意间瞥见窗外，扇形的窗缝里露出一树金黄的叶子，亮得像一团暖光。"
    "恰逢单人独坐，我随之拿出手机拍摄。我在窗边站了一会儿，只觉得秋天这样，也挺好。"
)


def _summary_sections(text: str, names: list[str] | None = None) -> dict[str, list[str]]:
    sources = [{"filename": name, "text": text} for name in (names or ["走观秋.docx"])]
    return {
        section["heading"]: section["paragraphs"]
        for section in _build_sections("summary", text, sources, "")
    }


def test_summary_covers_every_figure_group_not_just_the_opening():
    """摘要要覆盖全文结构：以前取正文前两句，第二组照片与作者感受整段丢失。"""
    parsed = _summary_sections(ESSAY_FULL)
    overview = parsed["摘要"][0]
    assert "图1 杉道晴光" in overview
    assert "图2 檐下望秋" in overview
    assert "2 组" in overview
    assert "水杉" in overview and "金黄" in overview


def test_summary_points_follow_groups_and_do_not_repeat_the_overview():
    """要点按图注分组，取每组的落点句；同一句不能在摘要与要点里各出现一次。"""
    parsed = _summary_sections(ESSAY_FULL)
    overview = parsed["摘要"][0]
    points = parsed["要点"]
    assert len(points) == 2
    assert points[0].startswith("图1 杉道晴光：")
    assert points[1].startswith("图2 檐下望秋：")
    for point in points:
        body = point.split("：", 1)[1]
        assert body not in overview


def test_summary_has_no_source_citation_section():
    """成稿不再挂「来源引用」：那份出处清单是给写稿人核对的，读者用不到。

    用户 2026-11-09 明确要求去掉；同一份稿子传两次也不再需要「去重引用」的逻辑。
    """
    parsed = _summary_sections(ESSAY_FULL, ["走观秋.docx", "走观秋(2).docx"])
    assert "来源引用" not in parsed
    flat = "".join(text for paragraphs in parsed.values() for text in paragraphs)
    assert "第 1 段" not in flat and "走观秋.docx · " not in flat


def test_summary_structure_counts_deduped_paragraphs():
    """素材构成按去重后的真实结构计数，并说明重复了几份。"""
    parsed = _summary_sections(ESSAY_FULL, ["走观秋.docx", "走观秋(2).docx"])
    line = parsed["素材构成"][0]
    assert "素材 2 份" in line
    assert "1 份内容重复" in line
    assert "正文 2 段" in line
    assert "图注：图1 杉道晴光、图2 檐下望秋" in "".join(parsed["素材构成"])


def test_outline_from_model_overrides_extracted_summary(tmp_path: Path):
    """读过全文的模型给的摘要/要点优先，章节骨架仍由模板决定。"""
    ctx = _doc_context(tmp_path, ESSAY_FULL, ["走观秋.docx"])
    generate_report(
        ctx,
        template="summary",
        outline={"摘要": "这是一份校园秋景摄影随笔。", "要点": ["图1：午后水杉", "图2：窗外金黄"]},
    )
    document = Document(ctx.artifacts.items[0].path)  # type: ignore[attr-defined]
    texts = [paragraph.text for paragraph in document.paragraphs]
    assert "这是一份校园秋景摄影随笔。" in texts
    assert "图1：午后水杉" in texts
    # 成稿里不再有「来源引用」小节（一级标题会被自动编号，所以按包含判断）
    assert not any("来源引用" in text for text in texts)


def test_strip_source_notes_drops_citation_section_and_credit_line():
    """模型写的正文里带「来源引用」小节或「来源：…」落款时，成稿要摘干净。"""
    body = (
        "## 摘要\n\n这是一份校园秋景摄影随笔。\n\n"
        "## 来源引用\n\n走观秋.docx · 第 1 段：秋日午后……\n"
        "走观秋.docx · 第 2 段：下课铃一响……\n\n"
        "## 风险与问题\n\n- 时间戳对不上。\n\n"
        "来源：走观秋.docx（本周）\n"
    )
    cleaned = _strip_source_notes(body)
    assert "来源引用" not in cleaned
    assert "第 1 段" not in cleaned
    assert not cleaned.strip().endswith("）")
    # 正文与后面的小节都还在
    assert "这是一份校园秋景摄影随笔。" in cleaned
    assert "## 风险与问题" in cleaned and "时间戳对不上。" in cleaned


def test_strip_source_notes_drops_numbered_index_section_and_credit():
    """带编号的「关键文件索引」和「依据《x》整理」也要拦（用户 2026-11-10 点名）。"""
    body = (
        "## 一、总览\n\n一次请求走完的链路。\n\n"
        "## 六、关键文件索引\n\n"
        "- services/artifact_service.py：产物预览\n"
        "- infra/parsing.py：文本解析\n\n"
        "## 七、收尾\n\n结论写在这里。\n\n"
        "依据《后端三块核心源码提取.md》整理，代码位置沿用该文件的标注\n"
    )
    cleaned = _strip_source_notes(body)
    assert "关键文件索引" not in cleaned
    assert "artifact_service.py" not in cleaned
    assert "依据《" not in cleaned
    assert "一次请求走完的链路。" in cleaned
    assert "结论写在这里。" in cleaned


def test_strip_source_notes_keeps_sentences_that_mention_sources():
    """正文里顺带提到「来源」的句子不动——只删整节出处与落款行。"""
    body = "这一段的数据来源是车间台账，口径按月初统一。\n来源：车间台账.xlsx（本周）\n"
    cleaned = _strip_source_notes(body)
    assert "数据来源是车间台账" in cleaned
    assert not any(line.startswith("来源：") for line in cleaned.splitlines())


def test_strip_source_notes_drops_inline_citation_markers():
    """句末 [S3] / [K...] 只留在思考里，不进用户文档（用户 2026-12-05 明确要求）。

    同时不能误删正文里正常写到的书名《…》，也不能把「数据来源」这句话删掉。
    """
    body = (
        "## 摘要\n\n退款率降到 1.2%[S3]，本周完成联调[Kca98ea95ba35]，"
        "官方口径见 [W1]。\n\n"
        "## 依据\n\n数据来源是车间台账（来源：台账.xlsx）。\n\n"
        "《车间台账》里记着这条口径。\n"
    )
    cleaned = _strip_source_notes(body)
    assert "[S3]" not in cleaned
    assert "[Kca98ea95ba35]" not in cleaned
    assert "[W1]" not in cleaned
    assert "退款率降到 1.2%" in cleaned
    assert "本周完成联调" in cleaned
    assert "数据来源是车间台账" in cleaned
    assert "《车间台账》里记着这条口径。" in cleaned


def test_generated_document_drops_inline_citations(tmp_path: Path):
    """成稿链路也走同一层清洗：不能只清洗工具函数，生成的 docx 里仍带 [S3]。"""
    ctx = _doc_context(tmp_path, ESSAY_FULL, ["走观秋.docx"])
    generate_report(
        ctx,
        template="summary",
        title="秋景速查",
        body="## 摘要\n\n校园秋景的观察记录[S3]，重点在水杉与窗景[Kca98ea95ba35]。\n",
    )
    document = Document(ctx.artifacts.items[0].path)  # type: ignore[attr-defined]
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "[S3]" not in text
    assert "[Kca98ea95ba35]" not in text
    assert "校园秋景的观察记录" in text


def test_docx_inline_citations_are_removed_in_place(tmp_path: Path):
    """代码直接改 docx 时也要清掉行内引用，且不动正文与既有格式。"""
    target = tmp_path / "改稿.docx"
    document = Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run("校园秋景的观察记录[S3]，水杉与窗景[Kca98ea95ba35]")
    run.bold = True
    document.save(target)

    changed = strip_inline_citations_from_docx(target)
    assert changed == 1  # 同一段 run 里两个标记一次替换
    reopened = Document(target)
    text = reopened.paragraphs[0].text
    assert text == "校园秋景的观察记录，水杉与窗景"
    assert reopened.paragraphs[0].runs[0].bold is True


def test_summary_carries_source_photos_into_the_product(tmp_path: Path):
    """源文档里的照片要跟着摘要一起走：否则预览里只剩文字，与原件对不上。"""
    from PIL import Image

    photo = tmp_path / "shot.png"
    Image.new("RGB", (320, 200), (206, 184, 128)).save(photo)

    document = Document()
    document.add_heading("走观秋", level=0)
    document.add_paragraph("照片《杉道晴光》感悟", style="Heading 2")
    document.add_picture(str(photo))
    document.add_paragraph("图1 杉道晴光", style="Caption")
    document.add_paragraph("秋日午后，路旁的水杉不知什么时候就黄了。阳光从枝桠间漏下来。")
    source_path = tmp_path / "走观秋.docx"
    document.save(source_path)

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
        artifact_dir=str(tmp_path / "artifacts"),
        upload_dir=str(tmp_path / "uploads"),
    )
    settings.ensure_dirs()
    ctx = ToolContext(
        thread_id="th_1",
        run_id="run_1",
        trace_id="tr_1",
        settings=settings,
        artifacts=_ArtifactRepo(),  # type: ignore[arg-type]
        storage=LocalFileStorage(settings),
        material_text="走观秋\n图1 杉道晴光\n秋日午后，路旁的水杉不知什么时候就黄了。",
        material_sources=[
            {
                "filename": "走观秋.docx",
                "text": "走观秋\n图1 杉道晴光\n水杉黄了。",
                "path": str(source_path),
            }
        ],
    )
    result = generate_report(ctx, template="summary")
    assert "图文对照" in result["sections"]

    produced = Document(ctx.artifacts.items[0].path)  # type: ignore[attr-defined]
    assert len(produced.inline_shapes) == 1
    texts = [paragraph.text for paragraph in produced.paragraphs]
    assert "图1 杉道晴光" in texts


def test_summary_ignores_material_header_lines():
    """file.read 拼进来的「【文件名】」不是文档标题，不能被写成《【…docx】》。"""
    parsed = _summary_sections("【走观秋.docx】\n" + ESSAY_FULL, ["走观秋.docx"])
    assert parsed["摘要"][0].startswith("《走观秋》")
    assert "【" not in parsed["摘要"][0]


def test_text_stats_names_the_missing_file_and_available_uploads():
    """模型拿产物名当素材名时，要说清「哪些没找到、本来有哪些」。"""
    from types import SimpleNamespace

    from app.tools.builtin.inspect_extra import text_stats

    ctx = SimpleNamespace(
        uploads=[SimpleNamespace(filename="meeting_notes.docx")],
        find_uploads=lambda names=None: [],
    )

    result = text_stats(ctx, files=["meeting_notes_产品周会摘要.docx"])

    assert result["ok"] is False
    assert "没找到这些素材" in result["note"]
    assert "meeting_notes.docx" in result["note"]
