"""提示词增强：把输入框里随手写的一句话，补成「模型能照着做」的指令。

两种来源，对调用方是同一个形状（`{text, source, model, note}`）：

- ``model``：当前配了真实模型，让模型改写；
- ``rules``：演示模式 / 没配 Key / 模型这次没调通，用本地规则补出结构骨架。

R86 新增「运行期自动增强」（`auto_brief_for_run`）：
真实用户不会写长篇制作指令，只会写「帮我做个 XX 主题宣传PPT」「做个 XX 主题宣传视频」。
run_service 在装配上下文时自动把这类短需求补全成包含内容主线、页数自适应、卡片饱满度、
图片匹配去重、整页动画、事实核查与动态主题提示的制作 brief（不规定固定页序骨架，也不假设
题材类别），用户不必先手动点「增强提示词」按钮；但用户原话与主题、明确提出的页数/风格仍优先。
手动按钮（`enhance_prompt`）复用同一套规则与更完整的 `_SYSTEM_PROMPT`。
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from ..core.logging import get_logger
from ..domain.formats import FORMAT_LABELS

logger = get_logger("app.services.prompt_enhancer")

MAX_INPUT_CHARS = 4000
MAX_OUTPUT_CHARS = 1800
MAX_AUTO_BRIEF_CHARS = 3200
TIMEOUT_SECONDS = 20.0
# 太短的改写等于没改（模型常回一句「请描述你的需求」），直接判无效
MIN_OUTPUT_CHARS = 12

# 明显是「在解释自己 / 在向我提问」而不是给改写结果
_REJECT_HINTS = ("无法", "抱歉", "作为", "助手", "请提供", "请描述", "需要你")

_PREFIX_PATTERN = re.compile(
    r"^\s*(?:以下是|下面是)?\s*(?:改写|增强|优化|润色)(?:后|过)?的?\s*(?:提示词|prompt|指令)[:：]?\s*",
    re.IGNORECASE,
)

_PPT_HINTS = ("ppt", "幻灯片", "演示文稿", "演示", "slides", "slide", "课件", "powerpoint")
_PPT_STRONG_HINTS = ("ppt", "幻灯片", "演示文稿", "slides", "slide", "课件", "powerpoint")
_VIDEO_HINTS = (
    "视频", "短片", "宣传片", "短视频", "微电影", "vlog", "mv", "剪个", "剪辑", "成片",
)
_VIDEO_WEAK_HINTS = ("动画",)
_CREATE_HINTS = ("做", "制作", "生成", "设计", "策划", "写", "来", "出", "剪", "拍", "整理", "准备")
_REVISION_HINTS = (
    "改一下", "改成", "修改", "调整", "优化", "换掉", "换一", "删掉", "删除", "去掉",
    "第二页", "第三页", "第2页", "第3页", "上一版", "这一版", "这版", "当前版本", "继续改",
)
_QUESTION_HINTS = ("怎么", "如何", "为什么", "能不能", "可以吗", "？", "?")

_SYSTEM_PROMPT = (
    "你是中文办公场景的提示词改写助手。用户会给你一句需求，可能还带上下文"
    "（会话标题、已上传的素材文件名、期望产物格式）。请把它改写成模型能照着做、"
    "用户看完也认可的指令。\n"
    "硬规则：\n"
    "1. 第一行固定写「任务：<用户原句>」——原句保留，只去掉「帮我」「那个」这类口水词，"
    "不许改写成另一个任务，也不许替换掉用户说的对象；\n"
    "2. 之后按格式补条目，每条以「- 」开头：\n"
    "   - 普通文档/表格：最多补 5 条，全文不超过 300 字；只补对象、交付、结构、约束；\n"
    "   - PPT：补到 6–9 条、全文不超过 900 字，只写这次主题真正用得上的做法，不要输出通用模板清单："
    "内容主线与信息取舍（先写这个主题有哪几块核心信息、哪些适合做成大图/图文卡/时间线/图表/对照表）、"
    "页数与页序由内容决定（不套固定骨架，不强制目录/KPI/图表/结语页，相邻页构图不同）、"
    "每页结论式标题与副题、视觉（彻底去模板化：图文题材每个内容节写 ![图注](img:具体中文检索词) 让引擎在线找真实图片，但图片不齐时宁可纯排版，禁止深色纯色占位块；检索词用 2–4 个具体名词，禁止泛词、教材扫描图；同页不重复、不拉伸；正文/卡片说明≥15pt、卡片标题≥18pt、标题 28–36pt，单页留白不超过 30%，卡片必须写满「短标题 + 至少两行具体说明」，禁止重复副题凑数，卡片、KPI、四象限、占比行内部必须嵌入图片或图标，不能只摆文字和数字，不硬凑无关图）、"
    "动画（按内容块混用擦除/缩放/飞入/淡入，标题、卡片底板、图片都要有对应效果；页面切换用淡入/擦除/推入/缩放/溶解/覆盖轮换，禁止全册只用淡入淡出，也不给网格线和装饰小条逐条加动画）、"
    "事实（年份/头衔/排名/数字必须官网、政府或权威媒体核实，查不到不写，禁止编造）；\n"
    "   - 视频：补到 6–8 条、全文不超过 650 字：先按题材定视觉风格与制作路线（动画/动态图形/品牌宣传/知识讲解/插画/像素/UI 动效用 media.render_video 手写多文件 TSX 逐帧绘制，不默认找图轮播；只在写实/电影/纪实实拍混剪时才用 media.create_video 配真实素材）、"
    "原创分镜与时长（按内容设计，不套 cover→point→outro 固定骨架；讲解/宣传片先按场景写 5–9 句口语旁白，先合成拿真实时长再排场景；不默认片尾「谢谢观看」）、每镜画面与字幕（函数曲线用解析图形或自定义 TSX 绘制，不用截图）、"
    "声音（成片绝不能静音：讲解/宣传优先旁白，默认晓晓女声或云希男声、语速 -2～0，不用新闻播报腔赶节奏；配乐只做极轻铺底，用户要纯人声时关闭配乐）、素材来源（实拍素材用官方/权威媒体无水印直链，不重复同一张；原创矢量动画不硬塞实拍）、文字只淡入+一次性轻微上浮、事实核查、交付 mp4；\n"
    "3. 用户已经写清楚的维度不要复述，宁可少补一条；\n"
    "4. 不要在改写里替用户编造具体数字、年份、排名或头衔；不确定的事实只写「需核实」；\n"
    "5. 不写「以下是」、不解释、不反问、不加引号、不包代码块；\n"
    "6. 用户原话若已经很完整，也只补缺少的硬规则，不换掉他的说法。"
)


#: 按产物格式给的「结构要求」：规则版与模型版的共同事实源，避免两处说法打架。
_FORMAT_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "docx": (
        "结构：按「标题 — 小标题 — 正文」三级组织，小标题加粗",
        "正文：结论先行，一段一个意思，单段不超过 4 行",
        "数据：需要对比的数字放表格，不要用长句罗列",
    ),
    "pdf": (
        "结构：按「标题 — 小标题 — 正文」组织，注意分页处不要切断表格",
        "正文：结论先行，一段一个意思",
        "数据：需要对比的数字放表格",
    ),
    "xlsx": (
        "结构：第一行是表头，一列一个字段，不合并单元格",
        "数值：数值列标明单位，汇总行放最后并加粗",
        "统计：需要分组时给出「分组列 + 汇总列」，不要只给一个总数",
    ),
    "pptx": (
        "结构：页数、页序、每页版式都由内容决定，任何情况下不套固定骨架（也不套固定版式）——先按主题梳理核心信息块，每块配最合适的承载方式（大图、图文卡片、时间线、数据图表、对照表、四象限、两栏），信息少就并页或少做几页，不强行凑目录/KPI/图表/结语页；相邻两页不得用同一种构图（如连续两页 4 卡网格）；用户指定页数时从其要求",
        "文案：每页结论式标题（≤16 字）+ 一句副题（≤28 字），3–5 条要点或 2–4 张卡；写具体名称、事实、数字，不写空话套话与「待补充/占位」；时间线 3–5 个节点用真实年份/阶段，不重复「现在」",
        "版式与饱满度：调用 doc.generate_report(format=\"pptx\") 生成；先做设计调研再定版式：不同主题按本次输入内容与配图现场决定页面几何与构图，禁止所有主题套同一套「标题+圆角卡片网格」；信息页、图表页、流程页、大图页按内容各自设计，相邻页不得复用同一骨架；页面由大图、表格、图示、时间线等填满，底部和右侧不允许超过 30% 留白，不能只摆文字和数字、不硬凑无关图；标题 28–36pt、页面主标题≥24pt、正文≥15pt（硬下限 14pt）、卡片标题≥18pt、卡片说明≥15pt 且至少两行具体内容、表格≥14pt、图注/页脚≥11pt，禁止 7–12pt 小字、空卡片或深色纯色空占位块",
        "图片与图示规范：适合视觉呈现的页面写 ![图注](img:检索词)（检索词由当前主题与页面内容动态给出 2–4 个具体中文名词，禁止泛词），引擎在线检索并过滤教材扫描图/公式表截图，同页不重复；图片数量不齐时改纯排版不硬配图，禁止按题材预设图库或固定配图规则",
        "动画：按页按元素角色混用多种入场（标题用擦除/缩放/飞入、图片用缩放/飞入、卡片底板与标题用擦除/缩放/飞入、正文用淡入或交替擦除），只给有意义的内容块加动画，不给坐标网格/分隔线等装饰小条单独加动画；页面切换在淡入/擦除/推入/缩放/溶解/覆盖之间轮换；禁止全册只用单一淡入淡出",
        "事实：年份、头衔、排名、具体数字、典故先用官方/权威公开信息核实（web_search / web_fetch 只查文字即可）；查不到就改成定性描述或删掉，严禁凭记忆编造，也不得把其他对象/其他主题的数据套到当前主题",
    ),
    "video": (
        "风格与制作路线（先定风格再选工具，禁止全部压成同一种模板）：原创动态图形/品牌宣传片/知识讲解/科普原理动画/像素风/手绘水彩/UI 演示/创意片头 → 用 media.render_video 手写 Remotion 多文件 TSX（Root 排时间线、kit 放共享视觉、每场景独立文件），每个题材从零设计，不默认图片轮播；写实/电影感/纪实实拍混剪才用 media.create_video 配真实素材与剪辑模板；",
        "画幅与时长：按发布场景选 16:9 / 9:16 / 1:1；时长由内容定（通常 20–60 秒，讲解可到 75 秒）；不强行套固定镜头数",
        "分镜与时间轴：先写导演构思（观众记住的一句话、情绪曲线、每镜画面），分镜顺序随内容设计，不套 cover→point→outro；不默认加片尾和「谢谢观看」；讲解/宣传片先拆 5–9 句口语旁白并逐段合成拿真实时长，再定场景边界、总帧数与每句起点，每段旁白结束前留 0.3–1.0 秒画面余量",
        "画面与动效：保留统一背景/光晕/粒子/顶栏/进度条等连续元素；每场至少两层信息，元素按旁白节奏逐层出现；相邻场景透明度交叉淡化；文字只做一次性淡入+轻微上浮/缩放（≤24px，clamp 锁死），禁止 spring 弹跳、逐帧持续位移、随机抖动或整层运镜；长文案显式分行避免断词",
        "实拍素材（仅写实/纪实路线需要）：web_search 找官方/权威媒体无水印直链 → media_fetch_asset 下载；相邻镜头不复用同图；不用水印图、无关库存图；原创矢量动画路线不需要找实拍照片",
        "声音自然（成片绝不能静音）：讲解/宣传优先旁白，默认用 media.synthesize_voice 的 female（晓晓）或 male（云希），rate 取 -2～0，pitch 默认 0，不用 male2 新闻播报腔、不用 +8% 赶时长；文案用口语短句+清晰标点，按场景分段合成后用 media.dub_video 混音，配乐只做极轻铺底，用户要纯人声时 music=\"none\"；无旁白时系统自动合成原创配乐兜底",
        "工具与交付：一句话需求直接开工不反问；先用 media.render_video(still=true, frame=场景中段) 逐场出静帧核对溢出/遮挡/空帧/对齐，再渲整片并抽帧检查转场与片尾；交付 mp4 并说明时长、画幅、路线、核心视觉、声音方案与素材来源；只有用户明确要真实数据却未提供资料时才问",
        "事实：数字、年份、机构名以权威来源为准，不编造、不夸大「第一/领先」",
    ),
    "txt": (
        "结构：纯文本分段，段间空一行，不用 Markdown 标记",
        "正文：结论先行，一段一个意思",
    ),
}

_COMMON_REQUIREMENTS = (
    "约束：只使用我提供的素材；素材里没有的写「素材未提及」，不要编造数字与结论",
    "约束：不确定的地方先列出来问我，不要自己补",
)

# 对当前输入现场抽取主体，生成通用事实核查提醒；不保存任何题材/机构静态事实卡。
_FACT_REQUEST_RE = re.compile(
    r"^(?:请|麻烦|帮我|帮忙|给我|替我|我想|我要|需要)?\s*(?:做|制作|生成|写|出|设计|搞|来|整理)?\s*"
    r"(?:一个|一份|一张|一套|个|份|张|套)?\s*(?:关于|有关)?\s*"
)
_FACT_FORMAT_RE = re.compile(
    r"(?:的)?(?:招生宣传|招生简章|招生|招聘|宣传片|宣传稿|宣传|推广|推介|介绍|展示|汇报|报告|方案|策划|"
    r"演示文稿|幻灯片|模板|设计稿|设计|课件|答辩|申报|总结|复盘|规划|提案|案例分析|PPT|Ppt|ppt|pdf)+$"
)


def _extract_fact_subject(raw: str) -> str:
    s = re.sub(r"[\s\u3000·—\-_/\\|，,。.；;：:!?！？\"'“”‘’（）()\[\]【】《》]+", " ", raw).strip()
    s = _FACT_REQUEST_RE.sub("", s, count=1).strip()
    # 长提示词里交付形态词后面常跟具体要求，先截到第一个交付形态词为止。
    cut = re.match(
        r"^(.*?)(?:的)?(?:招生宣传|招生简章|招生|招聘|宣传片|宣传稿|宣传|推广|推介|介绍|展示|汇报|报告|方案|策划|"
        r"演示文稿|幻灯片|模板|设计稿|设计|课件|答辩|申报|总结|复盘|规划|提案|案例分析|视频|PPT|Ppt|ppt|pdf)"
        r"(?=$|[\s，,。；;!?！？])",
        s,
    )
    if cut and cut.group(1).strip():
        s = cut.group(1).strip()
    prev = None
    while s and s != prev:
        prev = s
        s = _FACT_FORMAT_RE.sub("", s).strip(" 的")
    s = re.sub(r"\s+", " ", s).strip()
    return s[:24]


def topic_fact_card(text: str) -> str:
    """按当前输入动态生成通用事实核查提醒（任意主题都适用，不分类、不内置固定事实）。"""
    raw = str(text or "")
    if not raw.strip():
        return ""
    subject = _extract_fact_subject(raw) or re.sub(r"\s+", " ", raw).strip()[:24]
    return (
        f"动态主题事实提醒（对象：{subject}）：年份、人物、头衔、排名、数量、典故、"
        "成就等具体信息必须以官方、权威媒体或公开统计口径为准；"
        "查不到就不写具体数字或头衔，不得凭记忆编造，也不得把其他对象的数据套到当前主题。"
    )


def detect_requested_format(text: str, default_format: str | None = None) -> str | None:
    """从一句中文需求里判断用户到底要 PPT 还是视频（只做强信号识别）。"""
    raw = (text or "").strip()
    lowered = raw.lower()
    # 括号里的「（PPT/Excel/文档生成）」往往是视频要展示的功能点，不是要交付 PPT；
    # 判断 PPT 强请求时先剥掉括号补充说明，再按视频优先。
    outside = re.sub(r"[（(][^）)]*[）)]", "", raw).lower()
    has_ppt = any(h in lowered for h in _PPT_HINTS)
    has_ppt_strong = any(h in outside for h in _PPT_STRONG_HINTS)
    has_video = any(h in lowered for h in _VIDEO_HINTS)
    if not has_video and not has_ppt and any(h in lowered for h in _VIDEO_WEAK_HINTS):
        has_video = True
    # R88：「演示短片 / 演示视频」里的「演示」只是描述用途，真实交付是视频；
    # 只有括号外出现 ppt/幻灯片/演示文稿等强 PPT 词时才按 PPT 处理。
    if has_video and not has_ppt_strong:
        return "video"
    if has_ppt:
        return "pptx"
    fmt = (default_format or "").strip().lower() or None
    return fmt


def _is_revision(text: str) -> bool:
    return any(h in text for h in _REVISION_HINTS)


def is_simple_creation(text: str, *, output_format: str | None = None) -> bool:
    """是否为「一句简短的新建需求」：自动增强只服务这类消息，不干扰修改/追问。"""
    raw = (text or "").strip()
    if not raw or len(raw) > 180:
        return False
    if _is_revision(raw):
        return False
    if any(h in raw for h in _QUESTION_HINTS):
        return False
    if not any(h in raw for h in _CREATE_HINTS):
        return False
    return detect_requested_format(raw, output_format) in ("pptx", "video")


def _additions(output_format: str | None) -> list[str]:
    """这次增强补了哪些维度：前端拿它说一句「补了什么」，比只说「已增强」有用。"""
    items = []
    key = (output_format or "").strip().lower()
    if FORMAT_LABELS.get(key):
        items.append("输出格式")
    if key == "pptx":
        items.extend(["内容主线", "页数自适应", "版式与饱满度", "图片匹配与去重", "整页动画", "事实核查", "约束"])
    elif key == "video":
        items.extend(["结构", "时长", "镜头", "素材", "交付", "事实核查", "约束"])
    else:
        items.extend(["结构", "篇幅", "约束"])
    return items


def _strip_fence(text: str) -> str:
    """模型爱把结果包进 ``` 代码块；围栏不是提示词的一部分。"""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def clean_enhanced(raw: str) -> str:
    """把模型输出收拾成可以直接放进输入框的文本；不合格返回空串。"""
    text = _strip_fence(raw or "")
    if not text:
        return ""
    text = _PREFIX_PATTERN.sub("", text, count=1).strip()
    if len(text) >= 2 and text[0] in "「“\"'《" and text[-1] in "」”\"'》":
        text = text[1:-1].strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if not text:
        return ""
    if len(text) < MIN_OUTPUT_CHARS:
        return ""
    head = text.splitlines()[0]
    if any(hint in head for hint in _REJECT_HINTS):
        return ""
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS].rstrip() + "…"
    return text


def _target_length(text: str) -> str:
    """从原话里捡「600 字」「约 800 字」这类篇幅要求，捡不到就不写，别硬塞一个数。"""
    match = re.search(r"(\d{2,5})\s*(?:字|词|words?)", text, re.IGNORECASE)
    return f"约 {match.group(1)} 字" if match else "按内容长短自适应"


def _target_pages(text: str) -> str:
    m = re.search(r"(\d{1,2})\s*(?:到|至|-|—|~|～)\s*(\d{1,2})\s*页", text)
    if m:
        return f"{m.group(1)}–{m.group(2)} 页（按用户指定）"
    m = re.search(r"(\d{1,2})\s*页", text)
    if m:
        return f"{m.group(1)} 页（按用户指定）"
    return "按内容自适应（不预设固定页数：核心信息每块给足 1–2 页，常见 8–12 页）"


def rule_based_prompt(
    text: str, output_format: str | None = None, context: dict[str, Any] | None = None
) -> str:
    """本地规则增强：只补「怎么干」，不替用户编内容。"""
    source = (text or "").strip()
    key = (output_format or "").strip().lower()
    hint = detect_requested_format(source)
    # 前端默认格式常是 docx；用户原话明确说 PPT/视频时以原话为准
    if hint in ("pptx", "video") and key in ("", "docx"):
        key = hint
    lines = [f"任务：{source}"]
    label = FORMAT_LABELS.get(key)
    if label:
        lines.append(f"输出格式：{label}")
    files = [str(name).strip() for name in (context or {}).get("files", []) if str(name).strip()]
    if files:
        shown = "、".join(files[:6])
        more = f" 等 {len(files)} 个" if len(files) > 6 else ""
        lines.append(f"素材：{shown}{more}（只依据这些素材）")
    if key == "pptx":
        lines.append(f"页数：{_target_pages(source)}")
    elif key == "video":
        lines.append("目标时长：默认 30–45 秒（竖屏 15–30 秒）")
    else:
        lines.append(f"目标篇幅：{_target_length(source)}")
    requirements = _FORMAT_REQUIREMENTS.get(key)
    if requirements:
        lines.extend(requirements)
    else:
        lines.append("结构：结论先行，分点分段，小标题加粗")
    facts = topic_fact_card(source)
    if facts:
        lines.append(facts)
    if key in ("pptx", "video"):
        lines.append("约束：用户已给素材时以素材为准；未给素材时检索官网/政府/权威公开来源并标注来源，不编造；不确定处如实说明")
    else:
        lines.extend(_COMMON_REQUIREMENTS)
    return "\n".join(lines)


def auto_brief_for_run(
    text: str,
    *,
    output_format: str | None = None,
    context: dict[str, Any] | None = None,
) -> str:
    """运行期自动增强：用户只写一句，也能让模型拿到完整可执行的制作 brief。

    返回空串表示这轮不需要增强（普通文档/表格、修改指令、追问等）。
    长提示词不重写结构，但仍补「动画/图片去重/事实核查 + 主题事实卡」硬规则，
    避免用户手动增强后的长指令在运行期丢失这些约束。
    """
    raw = (text or "").strip()
    if not raw or _is_revision(raw):
        return ""
    fmt = detect_requested_format(raw, output_format)
    if fmt not in ("pptx", "video"):
        return ""
    if is_simple_creation(raw, output_format=output_format):
        brief = rule_based_prompt(raw, output_format=fmt, context=context)
        compiled = (
            "# 本轮自动补全的制作指令（由系统把用户的一句话补全为可执行 brief；"
            "用户原话、主题与明确提出的页数/风格/禁止项优先，不得换题）\n"
            f"{brief}"
        )
    else:
        # 长提示词：不重复结构，只补硬规则 + 事实卡
        rules = _FORMAT_REQUIREMENTS[fmt]
        lines = [f"任务：{raw}", *rules]
        facts = topic_fact_card(raw)
        if facts:
            lines.append(facts)
        compiled = "# 本轮制作硬规则（与用户原话冲突时以用户明确要求优先）\n" + "\n".join(lines)
    return compiled[:MAX_AUTO_BRIEF_CHARS]


def _same_as_source(result: str, source: str) -> bool:
    def squash(value: str) -> str:
        return re.sub(r"\s+", "", value)

    return squash(result) == squash(source)


async def enhance_prompt(
    router: Any,
    settings: Any,
    text: str,
    *,
    output_format: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """改写一句需求；任何失败都退回规则版，并把原因写进 note。"""
    source = (text or "").strip()[:MAX_INPUT_CHARS]
    effective_format = output_format
    hint = detect_requested_format(source)
    if hint in ("pptx", "video") and (effective_format or "").strip().lower() in ("", "docx"):
        effective_format = hint
    additions = _additions(effective_format)
    if not source:
        return {
            "text": "",
            "source": "rules",
            "model": "",
            "note": "先写一句需求，再点增强",
            "additions": [],
        }

    rules_text = rule_based_prompt(source, effective_format, context)
    unavailable_note = "现在没有可用的模型（演示模式或还没配 Key），已按通用结构补全"

    if router is None or not getattr(settings, "real_model_configured", False):
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": unavailable_note,
            "additions": additions,
        }

    material = f"原需求：{source}"
    label = FORMAT_LABELS.get((effective_format or "").strip().lower())
    if label:
        material += f"\n期望产物格式：{label}"
    title = str((context or {}).get("title") or "").strip()
    if title:
        material += f"\n当前会话：{title[:60]}"
    files = [str(name).strip() for name in (context or {}).get("files", []) if str(name).strip()]
    if files:
        material += f"\n已上传素材：{'、'.join(files[:8])}"
    try:
        result = await asyncio.wait_for(
            router.chat_with_tools(
                [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": material},
                ],
                tools=None,
                temperature=0.35,
                max_tokens=1300,
                purpose="enhance",
            ),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:  # 网络 / 超时 / 未配置都不该让按钮变成错误
        logger.info("提示词增强失败，退回本地规则：%s", exc)
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型这次没调通，已按通用结构补全",
            "additions": additions,
        }

    enhanced = clean_enhanced(getattr(result, "text", "") or "")
    if not enhanced or _same_as_source(enhanced, source):
        logger.info(
            "提示词增强结果不可用，退回本地规则：%r", (getattr(result, "text", "") or "")[:80]
        )
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型的改写结果不理想，已按通用结构补全",
            "additions": additions,
        }

    return {
        "text": enhanced,
        "source": "model",
        "model": getattr(result, "model", "") or "",
        "note": "",
        "additions": additions,
    }


__all__ = [
    "MAX_AUTO_BRIEF_CHARS",
    "MAX_INPUT_CHARS",
    "MAX_OUTPUT_CHARS",
    "auto_brief_for_run",
    "clean_enhanced",
    "detect_requested_format",
    "enhance_prompt",
    "is_simple_creation",
    "rule_based_prompt",
    "topic_fact_card",
]