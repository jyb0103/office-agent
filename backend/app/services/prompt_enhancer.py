"""提示词增强：把输入框里随手写的一句话，补成「模型能照着做」的指令。

两种来源，对调用方是同一个形状（`{text, source, model, note}`）：

- ``model``：当前配了真实模型，让模型读着用户的素材改写；
- ``rules``：演示模式 / 没配 Key / 模型这次没调通，用本地规则补出可执行的指令。

改写刻意不套模板：以前固定输出「任务：/对象：/交付：/约束：」四行，用户点两次拿到的
东西一模一样，跟素材也没关系。现在把素材正文的开头一段一起交给模型，让它按这次的材料
（小标题、数字、字段、主题）和用户自己的说法，写一条贴着这份活的指令；任务的形态不同，
写出来的形态也不同——问一张图可能就是一句话，出周报才会分段分点。

两件事刻意不做：
1. 不写库、不改运行期状态。用户点一下只是换掉输入框里的字，不满意可以再点、也可以直接改；
2. 不追加历史。每次都只以「当前输入框内容 + 本次素材摘要」为起点，连点两次不会越滚越长。
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from ..core.logging import get_logger
from ..domain.formats import FORMAT_LABELS

logger = get_logger("app.services.prompt_enhancer")

MAX_INPUT_CHARS = 4000
MAX_OUTPUT_CHARS = 1500
MAX_AUTO_BRIEF_CHARS = 3200
TIMEOUT_SECONDS = 20.0
# 太短的改写等于没改（模型常回一句「请描述你的需求」），直接判无效
MIN_OUTPUT_CHARS = 12
#: 一次最多带几份素材、每份带多少字进改写请求（总预算约 1800 字，够看清主题）
MAX_MATERIAL_FILES = 3
MATERIAL_EXCERPT_CHARS = 600

# 明显是「在解释自己 / 在向我提问」而不是给改写结果
_REJECT_HINTS = ("无法", "抱歉", "作为", "助手", "请提供", "请描述", "需要你")

_PREFIX_PATTERN = re.compile(
    r"^\s*(?:以下是|下面是)?\s*(?:改写|增强|优化|润色)(?:后|过)?的?\s*(?:提示词|prompt|指令)[:：]?\s*",
    re.IGNORECASE,
)

#: 模板腔的痕迹：「任务：」「- 对象：」这种分节标签。命中就再要一版。
_TEMPLATE_LINE = re.compile(
    r"^\s*(?:[-*·]\s*)?(?:任务|要求|对象|交付|约束|目标|输出格式|结构|篇幅|素材|背景|步骤)\s*[:：]"
)
_BULLET_LINE = re.compile(r"^\s*[-*·]\s+")

_SYSTEM_PROMPT = (
    "你是办公室里那位很会替人补话的资深助理：同事随口说一句「把这个整理成周报」，"
    "你会替他把这句话补成一条照着就能干完的指令。\n"
    "用户会给你：他的原话、想交付的格式、当前会话，以及已上传素材的开头一段。\n"
    "请据此写一条新的指令，要求：\n"
    "1. 用他自己的口吻把话补完整，像同一个人把没说清的部分想清楚了再说一遍；"
    "不要写成模板，不要固定小节标题，不要「任务：」「要求：」「约束：」这类标签，"
    "也不要每条都以「对象/交付/约束」开头；\n"
    "2. 必须用上素材里的具体信息——主题、小标题、字段、数字、时间、人名、地点等，"
    "让人一读就知道你说的是这份材料；素材里没写的绝不替它编；\n"
    "3. 只补他确实没说、且会影响结果的部分：交付什么、覆盖哪些内容、怎么组织、多长、"
    "哪些不能编。他已经说清楚的不要换个说法再讲一遍；\n"
    "4. 形态跟着任务走：一句话能交代清楚的就写成一句话（比如问一张图里写了什么、"
    "把录音转成文字）；要出文档、表格、汇报的，才展开成分点或短段落，一般不超过 250 字，"
    "材料多、步骤多时可以到 300 字；\n"
    "5. 不写「以下是」、不解释、不反问、不加引号、不包代码块；\n"
    "6. 只输出这一条指令本身，不要标题，不要落款。"
)

#: 上一版还是模板腔时的补充要求（只重试一次，不为难用户多等）。
_ANTI_TEMPLATE_HINT = (
    "上一版用了「任务：」「要求：」这类小节标签和整齐的条目，读起来像填空模板。"
    "请改写成一段自然的话，必要的分点也只能是内容本身的分点，不要每项都套同一个标签。"
)


#: 规则版把该补的结构要求揉成一句话（不摆成条目，读起来像人说的话）。
_FORMAT_SENTENCES: dict[str, str] = {
    "docx": "成品是一份 Word 文档：标题、小标题、正文分好层，小标题加粗，"
    "每段先给结论，需要对比的数字放进表格而不是写成一大段。",
    "pdf": "成品导出成 PDF：标题、小标题、正文分好层，段首先给结论，"
    "需要对比的数字用表格，注意别把表格切在分页处。",
    "xlsx": "成品是一份 Excel 表格：第一行表头、一列一个字段、不合并单元格，"
    "数值列标好单位，合计放最后一行；要分组的话给出分组列和汇总列，不要只给一个总数。",
    "pptx": "成品是一套幻灯片：每页只讲一个观点，标题写这一页的结论，"
    "每页最多 6 条要点、一条不超过 20 字，首尾分别是封面和结论页。",
    "txt": "成品是纯文本：分段写、段间空一行，不用 Markdown 标记，每段先说结论。",
}


# ---------------------------------------------------------------------------
# R86–R122：运行期自动制作 brief（一句「做个 XX 宣传视频/PPT」也能直接开工）
# 手动「增强提示词」按钮走上面的自然语言改写；这里只负责在 run_service 装配
# 上下文时给 PPT / 视频补制作规范与事实核查，不覆盖用户原话。
# ---------------------------------------------------------------------------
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

_FORMAT_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "pptx": (
        "结构：页数、页序、每页版式都由内容决定，不套固定骨架（也不套固定版式）——先按主题梳理核心信息块，"
        "每块配最合适的承载方式（大图、图文卡片、时间线、数据图表、对照表、四象限、两栏），"
        "信息少就并页或少做几页，不强行凑目录/KPI/图表/结语页；相邻两页不得用同一种构图；用户指定页数时从其要求",
        "文案：每页结论式标题（≤16 字）+ 一句副题（≤28 字），3–5 条要点或 2–4 张卡；写具体名称、事实、数字，"
        "不写空话套话与「待补充/占位」；时间线 3–5 个节点用真实年份/阶段，不重复「现在」",
        "版式与饱满度：调用 doc.generate_report(format=\"pptx\") 生成；先做设计调研再定版式，不同主题按本次输入内容与配图"
        "现场决定页面几何与构图，不套同一套「标题+圆角卡片网格」；页面由大图、表格、图示、时间线等填满，"
        "底部和右侧不允许超过 30% 留白；标题 28–36pt、正文≥15pt（硬下限 14pt）、卡片标题≥18pt、"
        "卡片说明≥15pt 且至少两行具体内容、表格≥14pt、图注/页脚≥11pt，禁止 7–12pt 小字、空卡片或深色纯色空占位块",
        "图片与图示规范：适合视觉呈现的页面写 ![图注](img:检索词)（检索词由当前主题与页面内容动态给出 2–4 个具体中文名词，"
        "禁止泛词），引擎在线检索并过滤教材扫描图/公式表截图，同页不重复；图片数量不齐时改纯排版不硬配图，"
        "禁止按题材预设图库或固定配图规则",
        "动画：按页按元素角色混用多种入场，只给有意义的内容块加动画，不给坐标网格/分隔线等装饰小条单独加动画；"
        "页面切换在淡入/擦除/推入/缩放/溶解/覆盖之间轮换；禁止全册只用单一淡入淡出",
        "事实：年份、头衔、排名、具体数字、典故先用官方/权威公开信息核实（web_search / web_fetch 只查文字即可）；"
        "查不到就改成定性描述或删掉，严禁凭记忆编造，也不得把其他对象/其他主题的数据套到当前主题",
    ),
    "video": (
        "风格与制作路线（先定风格再选工具，禁止全部压成同一种模板）：原创动态图形/品牌宣传片/知识讲解/科普原理动画/"
        "像素风/手绘水彩/UI 演示/创意片头 → 用 media.render_video 手写 Remotion 多文件 TSX（Root 排时间线、"
        "kit 放共享视觉、每场景独立文件），每个题材从零设计，不默认图片轮播；写实/电影感/纪实实拍混剪才用 "
        "media.create_video 配真实素材与剪辑模板",
        "画幅与时长：按发布场景选 16:9 / 9:16 / 1:1；时长由内容定（通常 20–60 秒，讲解可到 75 秒，宣传片可 65–90 秒）；"
        "不强行套固定镜头数",
        "分镜与时间轴：先写导演构思（观众记住的一句话、情绪曲线、每镜画面），分镜顺序随内容设计，不套固定骨架；"
        "不默认加片尾和「谢谢观看」；讲解/宣传片先拆 5–9 句口语旁白并逐段合成拿真实时长，再定场景边界、总帧数"
        "与每句起点，每段旁白结束前留 0.3–1.0 秒画面余量",
        "画面与动效：保留统一背景/光晕/粒子/顶栏/进度条等连续元素；每场至少两层信息，元素按旁白节奏逐层出现；"
        "相邻场景透明度交叉淡化；文字只做一次性淡入+轻微上浮/缩放（≤24px，clamp 锁死），禁止 spring 弹跳、"
        "逐帧持续位移、随机抖动或整层运镜；长文案显式分行避免断词",
        "实拍素材（仅写实/纪实路线需要）：web_search 找官方/权威媒体无水印直链 → media_fetch_asset 下载；"
        "相邻镜头不复用同图；不用水印图、无关库存图；原创矢量动画路线不需要找实拍照片",
        "声音自然（成片绝不能静音）：讲解/宣传优先旁白，默认用 media.synthesize_voice 的女声（晓晓）或男声（云希），"
        "rate 取 -2～0，pitch 默认 0，不用新闻播报腔、不赶时长；文案用口语短句+清晰标点，按场景分段合成后用 "
        "media.dub_video 混音，配乐只做极轻铺底，用户要纯人声时 music=\"none\"；成片配 BGM 用 media.add_bgm，mood 默认 auto 按内容自动挑，只有用户明确指定配乐风格时才写具体 mood；无旁白时系统自动合成原创配乐兜底",
        "工具与交付：一句话需求直接开工不反问；先用 media.render_video(still=true, frame=场景中段) 逐场出静帧核对"
        "溢出/遮挡/空帧/对齐，再渲整片并抽帧检查转场与片尾；交付 mp4 并说明时长、画幅、路线、核心视觉、声音方案"
        "与素材来源；只有用户明确要真实数据却未提供资料时才问",
        "事实：数字、年份、机构名以权威来源为准，不编造、不夸大「第一/领先」",
    ),
}

_COMMON_REQUIREMENTS = (
    "约束：只使用我提供的素材；素材里没有的写「素材未提及」，不要编造数字与结论",
    "约束：不确定的地方先列出来问我，不要自己补",
)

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
    outside = re.sub(r"[（(][^）)]*[）)]", "", raw).lower()
    has_ppt = any(h in lowered for h in _PPT_HINTS)
    has_ppt_strong = any(h in outside for h in _PPT_STRONG_HINTS)
    has_video = any(h in lowered for h in _VIDEO_HINTS)
    if not has_video and not has_ppt and any(h in lowered for h in _VIDEO_WEAK_HINTS):
        has_video = True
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


def _target_pages(text: str) -> str:
    m = re.search(r"(\d{1,2})\s*(?:到|至|-|—|~|～)\s*(\d{1,2})\s*页", text)
    if m:
        return f"{m.group(1)}–{m.group(2)} 页（按用户指定）"
    m = re.search(r"(\d{1,2})\s*页", text)
    if m:
        return f"{m.group(1)} 页（按用户指定）"
    return "按内容自适应（不预设固定页数：核心信息每块给足 1–2 页，常见 8–12 页）"


def auto_brief_for_run(
    text: str,
    *,
    output_format: str | None = None,
    context: dict[str, Any] | None = None,
) -> str:
    """运行期自动增强：用户只写一句，也能让模型拿到完整可执行的制作 brief。

    返回空串表示这轮不需要增强（普通文档/表格、修改指令、追问等）。
    长提示词不重写结构，但仍补硬规则 + 主题事实卡，避免丢失制作约束。
    """
    raw = (text or "").strip()
    if not raw or _is_revision(raw):
        return ""
    fmt = detect_requested_format(raw, output_format)
    if fmt not in ("pptx", "video"):
        return ""
    if is_simple_creation(raw, output_format=output_format):
        lines = [f"任务：{raw}"]
        label = FORMAT_LABELS.get(fmt)
        if label:
            lines.append(f"输出格式：{label}")
        files = [str(name).strip() for name in (context or {}).get("files", []) if str(name).strip()]
        if files:
            shown = "、".join(files[:6])
            more = f" 等 {len(files)} 个" if len(files) > 6 else ""
            lines.append(f"素材：{shown}{more}（只依据这些素材）")
        if fmt == "pptx":
            lines.append(f"页数：{_target_pages(raw)}")
        else:
            lines.append("目标时长：默认 30–45 秒（竖屏 15–30 秒）")
        lines.extend(_FORMAT_REQUIREMENTS[fmt])
        facts = topic_fact_card(raw)
        if facts:
            lines.append(facts)
        lines.append("约束：用户已给素材时以素材为准；未给素材时检索官网/政府/权威公开来源并标注来源，不编造；不确定处如实说明")
        compiled = (
            "# 本轮自动补全的制作指令（由系统把用户的一句话补全为可执行 brief；"
            "用户原话、主题与明确提出的页数/风格/禁止项优先，不得换题）\n"
            + "\n".join(lines)
        )
    else:
        rules = _FORMAT_REQUIREMENTS[fmt]
        lines = [f"任务：{raw}", *rules]
        facts = topic_fact_card(raw)
        if facts:
            lines.append(facts)
        compiled = "# 本轮制作硬规则（与用户原话冲突时以用户明确要求优先）\n" + "\n".join(lines)
    return compiled[:MAX_AUTO_BRIEF_CHARS]



def _additions(output_format: str | None, has_material: bool = False) -> list[str]:
    """这次增强补了哪些维度：前端拿它说一句「补了什么」，比只说「已增强」有用。"""
    items = []
    if has_material:
        items.append("素材要点")
    if FORMAT_LABELS.get((output_format or "").strip().lower()):
        items.append("输出格式")
    items.extend(["结构", "篇幅", "约束"])
    return items


def _strip_fence(text: str) -> str:
    """模型爱把结果包进 ``` 代码块；围栏不是提示词的一部分。"""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def looks_templated(text: str) -> bool:
    """判断这一版是不是又落回「任务：/要求：」的填空模板。"""
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    labels = sum(1 for line in lines if _TEMPLATE_LINE.match(line))
    bullets = sum(1 for line in lines if _BULLET_LINE.match(line))
    if labels >= 2:
        return True
    return len(lines) >= 3 and bullets >= 3 and labels >= 1


def clean_enhanced(raw: str) -> str:
    """把模型输出收拾成可以直接放进输入框的文本；不合格返回空串。

    判不合格的三种情况：空的、去掉「以下是改写后的提示词：」这类前缀后仍为空、
    或者干脆是在向我提问（「请提供更多信息」）。
    """
    text = _strip_fence(raw or "")
    if not text:
        return ""
    text = _PREFIX_PATTERN.sub("", text, count=1).strip()
    # 只剩一个「任务：」标签的残留：标签不是内容，去掉更自然
    text = re.sub(r"^(?:任务|要求)\s*[:：]\s*", "", text, count=1).strip()
    # 整段被引号/书名号包住时去掉外层（模型喜欢「」包住整段）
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


def _materials(context: dict[str, Any] | None) -> list[dict[str, Any]]:
    """取这次要参考的素材摘要（最多 3 份），字段缺失的丢掉。"""
    items: list[dict[str, Any]] = []
    for raw in list((context or {}).get("materials") or [])[:MAX_MATERIAL_FILES]:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("filename") or "").strip()
        if not name:
            continue
        items.append(
            {
                "filename": name,
                "ext": str(raw.get("ext") or ""),
                "chars": int(raw.get("chars") or 0),
                "excerpt": str(raw.get("excerpt") or "").strip()[:MATERIAL_EXCERPT_CHARS],
            }
        )
    return items


def _headings(excerpt: str, limit: int = 3) -> list[str]:
    """从素材开头挑出像小标题的行：短、不是整段正文，用来告诉模型「这份材料有哪些块」。"""
    picks: list[str] = []
    for line in excerpt.splitlines():
        text = line.strip().lstrip("#").strip()
        if not text or len(text) < 2 or len(text) > 24:
            continue
        if text.endswith(("。", "；", ";", "，", ",")):
            continue
        if text in picks:
            continue
        picks.append(text)
        if len(picks) >= limit:
            break
    return picks


def rule_based_prompt(
    text: str, output_format: str | None = None, context: dict[str, Any] | None = None
) -> str:
    """本地规则增强：只补「怎么干」，不替用户编内容。

    写出来是一段话而不是填空表：先说清拿哪些材料做到什么，再按产物格式给一句结构建议，
    最后一句篇幅。素材有小标题就点出来，让指令贴着这份材料，而不是换一份文件也照样能用。
    """
    source = (text or "").strip().rstrip("。.！!？?")
    key = (output_format or "").strip().lower()
    materials = _materials(context)
    names = [item["filename"] for item in materials]
    sentences: list[str] = []

    if names:
        shown = "、".join(f"《{name}》" for name in names[:3])
        sentences.append(f"{source}，材料用{shown}。")
    else:
        sentences.append(f"{source}。")

    headings: list[str] = []
    for item in materials:
        headings.extend(_headings(item["excerpt"]))
    headings = list(dict.fromkeys(headings))[:4]
    if headings:
        quoted = "、".join(f"「{name}」" for name in headings)
        sentences.append(f"素材里{quoted}这些部分都要覆盖到，没提到的不要自己补。")
    elif names:
        sentences.append("只依据上传的素材写，素材里没有的内容不要补。")

    structure = _FORMAT_SENTENCES.get(key)
    if structure:
        sentences.append(structure)

    sentences.append(f"篇幅{_target_length(source)}。")
    return "".join(sentences)


def _same_as_source(result: str, source: str) -> bool:
    def squash(value: str) -> str:
        return re.sub(r"\s+", "", value)

    return squash(result) == squash(source)


def _material_block(materials: list[dict[str, Any]]) -> str:
    if not materials:
        return "这次没有上传素材：只按他这句话写，不要编造文件名、数字或结论。"
    lines = [f"已上传素材（共 {len(materials)} 份，只给了开头一段）："]
    for index, item in enumerate(materials, start=1):
        meta = " · ".join(
            part
            for part in (
                item["ext"],
                f"{item['chars']} 字" if item["chars"] else "",
            )
            if part
        )
        lines.append(f"{index}. {item['filename']}{f'（{meta}）' if meta else ''}")
        excerpt = re.sub(r"\n{2,}", "\n", item["excerpt"]).strip()
        if excerpt:
            lines.append(f"   开头：{excerpt}")
    return "\n".join(lines)


def _request_material(source: str, output_format: str | None, context: dict[str, Any]) -> str:
    parts = [f"原需求：{source}"]
    label = FORMAT_LABELS.get((output_format or "").strip().lower())
    if label:
        parts.append(f"期望产物：{label}")
    title = str(context.get("title") or "").strip()
    if title:
        parts.append(f"当前会话：{title[:60]}")
    parts.append(_material_block(_materials(context)))
    return "\n".join(parts)


async def enhance_prompt(
    router: Any,
    settings: Any,
    text: str,
    *,
    output_format: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """改写一句需求；任何失败都退回规则版，并把原因写进 note。

    ``context`` 是当前会话的可公开信息（标题、已上传素材名与正文开头），只用来让改写
    更贴题，不读消息正文：用户点一下「增强」，不该顺带把整轮对话发给模型。
    """
    source = (text or "").strip()[:MAX_INPUT_CHARS]
    context = context or {}
    effective_format = output_format
    hint = detect_requested_format(source)
    if hint in ("pptx", "video") and (effective_format or "").strip().lower() in ("", "docx"):
        effective_format = hint
    materials = _materials(context)
    additions = _additions(effective_format, bool(materials))
    if not source:
        return {
            "text": "",
            "source": "rules",
            "model": "",
            "note": "先写一句需求，再点增强",
            "additions": [],
        }

    rules_text = rule_based_prompt(source, effective_format, context)
    unavailable_note = "现在没有可用的模型（演示模式或还没配 Key），已按素材与需求补全"

    if router is None or not getattr(settings, "real_model_configured", False):
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": unavailable_note,
            "additions": additions,
        }

    material = _request_material(source, effective_format, context)

    async def ask(system: str, user: str) -> Any:
        return await asyncio.wait_for(
            router.chat_with_tools(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                tools=None,
                temperature=0.6,
                max_tokens=900,
                purpose="enhance",
            ),
            timeout=TIMEOUT_SECONDS,
        )

    try:
        result = await ask(_SYSTEM_PROMPT, material)
    except Exception as exc:  # 网络 / 超时 / 未配置都不该让按钮变成错误
        logger.info("提示词增强失败，退回本地规则：%s", exc)
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型这次没调通，已按素材与需求补全",
            "additions": additions,
        }

    enhanced = clean_enhanced(getattr(result, "text", "") or "")
    # 又落回「任务：/要求：」的填空模板：带上补充要求再要一版，仍不行就用这一版
    if enhanced and looks_templated(enhanced):
        logger.info("提示词增强结果偏模板腔，重试一次")
        try:
            retry = await ask(_SYSTEM_PROMPT, f"{material}\n\n{_ANTI_TEMPLATE_HINT}")
            again = clean_enhanced(getattr(retry, "text", "") or "")
            if again and not _same_as_source(again, source):
                enhanced = again
                result = retry
        except Exception as exc:  # 重试失败就用上一版，不再打扰用户
            logger.info("提示词增强重试失败，沿用上一版：%s", exc)

    if not enhanced or _same_as_source(enhanced, source):
        logger.info(
            "提示词增强结果不可用，退回本地规则：%r", (getattr(result, "text", "") or "")[:80]
        )
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型的改写结果不理想，已按素材与需求补全",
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
    "MATERIAL_EXCERPT_CHARS",
    "MAX_AUTO_BRIEF_CHARS",
    "MAX_INPUT_CHARS",
    "MAX_MATERIAL_FILES",
    "MAX_OUTPUT_CHARS",
    "auto_brief_for_run",
    "clean_enhanced",
    "detect_requested_format",
    "enhance_prompt",
    "is_simple_creation",
    "looks_templated",
    "rule_based_prompt",
    "topic_fact_card",
]