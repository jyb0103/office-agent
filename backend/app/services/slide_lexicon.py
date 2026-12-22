"""slide_lexicon.py —— PPT 的词表（唯一真相）。

`doc_lexicon` 管 Word 的字号字体，这里管幻灯片的那一套：画幅、版式、每页装多少、
字号多大、用什么配色。为什么要单开一份——幻灯片的「大」和文档的「大」不是一个量级：
文档正文 12pt 是常态，幻灯片正文 12pt 投影到墙上等于没写。两套刻度塞一张表里，
迟早有人照着文档的字号去排 PPT。

**怎么加。**
- 加画幅：`SLIDE_SIZES["16:10"] = (12192000, 7620000)`（EMU，1 英寸 = 914400）。
- 加版式：`SLIDE_LAYOUTS["timeline"] = {...}`，再把口语名塞进 `SLIDE_TYPES`。
- 加配色：`THEMES["党政红"] = {...}` 四个色值都给（底/标题/正文/强调），少给一个就花。
- 加规则：`MAX_*` 那几行是硬约束，`pptx_utils` 生成时按它们截断。

**约定。** 一页六条要点、一条不超过 42 个字符、标题不超过 22 个字符。
超了就拆页——投影出来没人读得完十二条，那不是信息多，那是没想清楚要说什么。
"""

from __future__ import annotations

__all__ = [
    "FONT_SIZES",
    "MAX_BULLETS_PER_SLIDE",
    "MAX_BULLET_CHARS",
    "MAX_TITLE_CHARS",
    "SLIDE_LAYOUTS",
    "SLIDE_SIZES",
    "SLIDE_TYPES",
    "THEMES",
    "THEME_NAMES",
    "DESIGN_FAMILIES",
    "FAMILY_NAMES",
    "THEME_FAMILY",
    "layout_spec",
    "resolve_layout",
    "resolve_theme",
    "resolve_family",
    "explain_family",
    "infer_theme",
    "explain_theme",
    "slide_size",
]

# --------------------------------------------------------------------------- #
# 一、画幅（EMU）
# --------------------------------------------------------------------------- #
#: 画幅名 → (宽, 高)。EMU 是 PowerPoint 的原生单位，别换算成 cm 再换回来，
#: 来回一除就有几百 EMU 的误差，页边距会一页一个样。
SLIDE_SIZES: dict[str, tuple[int, int]] = {
    "16:9": (12192000, 6858000),  # 默认：投影、线上分享都是这个
    "4:3": (9144000, 6858000),  # 老会议室、打印讲义
    "16:10": (12192000, 7620000),  # 笔记本全屏演示
    "a4横": (11203200, 7930025),  # 要打印成 A4 讲义时用（21×29.7cm 横放）
    "竖版": (6858000, 12192000),  # 手机端阅读、信息长图
}

#: 画幅的口语写法 → 上表的键。
_SIZE_ALIASES: dict[str, str] = {
    "宽屏": "16:9",
    "宽屏16:9": "16:9",
    "169": "16:9",
    "default": "16:9",
    "标准": "4:3",
    "43": "4:3",
    "a4": "a4横",
    "a4横向": "a4横",
    "手机": "竖版",
    "长图": "竖版",
    "vertical": "竖版",
}


def slide_size(name: str | None) -> tuple[int, int]:
    """画幅名 → (宽, 高) EMU。认不出给 16:9——这是投影仪的事实标准。"""
    key = str(name or "16:9").strip().lower().replace(" ", "")
    key = _SIZE_ALIASES.get(key, key)
    return SLIDE_SIZES.get(key, SLIDE_SIZES["16:9"])


# --------------------------------------------------------------------------- #
# 二、版式：一页只干一件事
# --------------------------------------------------------------------------- #
#: 版式名 → 这一页装什么、几条要点、什么对齐。
#: `bullets` 是这一页能装几条，`align` 是正文对齐，`hero` 表示「大字版」（少字大字号）。
SLIDE_LAYOUTS: dict[str, dict[str, object]] = {
    # 封面：标题 + 一行副标题（谁、什么时候、给谁看）。不要放要点。
    "cover": {"bullets": 0, "align": "center", "hero": True},
    # 目录：三到六条，一条一个词，不要句子
    "toc": {"bullets": 6, "align": "left", "hero": False},
    # 章节页：整页只写「一、进展」这种，用来换气
    "section": {"bullets": 0, "align": "left", "hero": True},
    # 标准要点页：这是绝大多数页的形态
    "bullets": {"bullets": 6, "align": "left", "hero": False},
    # 两栏对照：现状 / 目标、方案 A / 方案 B
    "two_col": {"bullets": 4, "align": "left", "hero": False},
    # 数据页：三到五个大数字 + 口径，别放表
    "data": {"bullets": 5, "align": "center", "hero": True},
    # 表格页：最多 5 列 × 6 行，超了就拆
    "table": {"bullets": 6, "align": "left", "hero": False},
    # 引用页：一句原话 + 出处
    "quote": {"bullets": 1, "align": "center", "hero": True},
    # 结论 / 收尾：一行结论 + 要他做的一件事
    "closing": {"bullets": 3, "align": "left", "hero": True},
    # 图文页：一张实拍/截图 + 图注，可配 3–4 条解读；无文字时整页大图
    "image": {"bullets": 4, "align": "left", "hero": False},
    # 图表页：第一列是分类，其余数值列做原生柱/折线/饼图
    "chart": {"bullets": 3, "align": "left", "hero": False},
    # 时间线：3–5 个阶段/里程碑，每个一条短说明；适合发展历程、实施计划
    "timeline": {"bullets": 5, "align": "left", "hero": False},
    # 矩阵：2×2 四象限（SWOT/优先级/用户分层），每格 2–4 条短句
    "matrix": {"bullets": 4, "align": "left", "hero": False},
    # 图集：2–6 张图并排展示，每张一句图注；适合案例集、产品多角度、活动回顾
    "gallery": {"bullets": 6, "align": "left", "hero": False},
}

#: 版式的口语写法。模型和用户会写「封面页」「目录页」「分节页」「对比页」。
SLIDE_TYPES: dict[str, str] = {
    "cover": "cover",
    "封面": "cover",
    "封面页": "cover",
    "首页": "cover",
    "标题页": "cover",
    "toc": "toc",
    "目录": "toc",
    "目录页": "toc",
    "大纲": "toc",
    "agenda": "toc",
    "section": "section",
    "章节页": "section",
    "分节页": "section",
    "过渡页": "section",
    "bullets": "bullets",
    "要点": "bullets",
    "要点页": "bullets",
    "正文页": "bullets",
    "列表": "bullets",
    "two_col": "two_col",
    "两栏": "two_col",
    "对比": "two_col",
    "对照": "two_col",
    "data": "data",
    "数据": "data",
    "数据页": "data",
    "数字": "data",
    "table": "table",
    "表格": "table",
    "表格页": "table",
    "quote": "quote",
    "引用": "quote",
    "引语": "quote",
    "closing": "closing",
    "结尾": "closing",
    "收尾": "closing",
    "谢谢": "closing",
    "结论": "closing",
    # 同一页在不同人嘴里叫法不同：写 PPT 的人说「扉页 / 转场 / 金句页」，
    # 汇报的人说「封底 / 问答」，产品的人说「KPI 页」
    "title": "cover",
    "titlepage": "cover",
    "扉页": "cover",
    "封面图": "cover",
    "大标题页": "cover",
    "contents": "toc",
    "outline": "toc",
    "提纲": "toc",
    "议程": "toc",
    "chapter": "section",
    "章节": "section",
    "转场": "section",
    "分节": "section",
    "content": "bullets",
    "内容页": "bullets",
    "文字页": "bullets",
    "要点列表": "bullets",
    "双栏": "two_col",
    "并列": "two_col",
    "对比页": "two_col",
    "左图右文": "two_col",
    "comparison": "two_col",
    "指标": "data",
    "指标页": "data",
    "kpi": "data",
    "metrics": "data",
    "图表页": "data",
    "数据表": "table",
    "明细表": "table",
    "金句": "quote",
    "名言": "quote",
    "语录": "quote",
    "致谢": "closing",
    "封底": "closing",
    "结束页": "closing",
    "问答": "closing",
    "q&a": "closing",
    "thanks": "closing",
    "thankyou": "closing",
    "image": "image",
    "picture": "image",
    "photo": "image",
    "figure": "image",
    "图片": "image",
    "图片页": "image",
    "图文": "image",
    "图文页": "image",
    "实拍": "image",
    "chart": "chart",
    "graph": "chart",
    "图表": "chart",
    "统计图": "chart",
    "走势图": "chart",
    "柱状图": "chart",
    "折线图": "chart",
    "饼图": "chart",
    "timeline": "timeline",
    "process": "timeline",
    "roadmap": "timeline",
    "steps": "timeline",
    "时间线": "timeline",
    "时间轴": "timeline",
    "发展历程": "timeline",
    "里程碑": "timeline",
    "路线图": "timeline",
    "实施计划": "timeline",
    "推进计划": "timeline",
    "流程": "timeline",
    "matrix": "matrix",
    "quadrant": "matrix",
    "quadrants": "matrix",
    "swot": "matrix",
    "四象限": "matrix",
    "矩阵": "matrix",
    "象限": "matrix",
    "态势分析": "matrix",
    "gallery": "gallery",
    "多图": "gallery",
    "图集": "gallery",
    "图片墙": "gallery",
    "画廊": "gallery",
    "案例集": "gallery",
}


def resolve_layout(name: str | None) -> str:
    """版式名 → 正名；认不出按要点页处理（大多数页本来就是要点页）。"""
    key = str(name or "bullets").strip().lower()
    return SLIDE_TYPES.get(key, "bullets")


def layout_spec(name: str | None) -> dict[str, object]:
    """版式名 → 这一页的参数（几条、怎么对齐、是不是大字版）。"""
    return SLIDE_LAYOUTS[resolve_layout(name)]


# --------------------------------------------------------------------------- #
# 三、字号（pt，随画幅与版式走）
# --------------------------------------------------------------------------- #
#: 角色 → pt。幻灯片字号比文档大一档是常识：投影出来再看，18pt 只相当于文档的 10pt。
#: 括号里是 `pptx_utils` 写进 XML 的 `sz` 值（1/100 pt）。
FONT_SIZES: dict[str, float] = {
    "cover_title": 40.0,  # 封面主标题：一页只有它，可以很大
    "cover_sub": 20.0,  # 封面副标题：谁/何时/给谁看
    "section": 36.0,  # 章节页的「一、进展」（和封面标题同档，换气用）
    "title": 36.0,  # 内页标题：投影时后排也能一眼扫到
    "subtitle": 20.0,  # 标题下的一句结论
    "body": 20.0,  # 正文与要点：一页六条时 20pt 正好
    "bullet": 20.0,
    "data": 40.0,  # 数据页的大数字
    "table": 14.0,  # 表格：再大就装不下
    "note": 12.0,  # 图注、口径、来源
    "page_no": 10.0,
}

#: 一页最多几条要点。超过六条，后排就不看了。
MAX_BULLETS_PER_SLIDE = 6
#: 一条要点最多多少字符（中文按字算）。一行放不下就要读两行，读两行就不叫要点了。
MAX_BULLET_CHARS = 42
#: 页标题最多多少字符。标题一长，字号只能缩，缩到正文大小就没了层级。
MAX_TITLE_CHARS = 22

# --------------------------------------------------------------------------- #
# 四、配色
# --------------------------------------------------------------------------- #
#: 主题名 → 一套完整色板。除老四色（bg/title/body/accent）外，多了做版式要用的
#: surface（卡片底）/ accent2（渐变收尾与次强调）/ muted（注释）/ line（细描边）/
#: grad_start + grad_end + grad_ang（封面色带的方向，OOXML 角度，2700000 = 右下 45°）。
#: 配色思路参考渐变社区（uigradients / grabient / color5）里的常见组合：
#: 深蓝→青、紫→薰衣草、橙粉→紫、墨绿→薄荷、藏蓝→米金，都是同色相渐变或近似色过渡，
#: 不用三原色硬碰硬；深色主题统一把底色压到近黑、文字提亮，保证投影可读。
THEMES: dict[str, dict[str, str]] = {
    # 商务蓝：最稳，不需要选的时候用它
    "商务蓝": {
        "bg": "F7F9FC", "title": "13233F", "body": "33415A", "accent": "2B5CA8",
        "surface": "FFFFFF", "tint": "EAF0F8", "accent2": "5C85C6", "muted": "5D6B82",
        "line": "D8E0EC", "grad_start": "14294A", "grad_end": "2F5F9E", "grad_ang": "2700000", "dark": "0",
    },
    # 极简黑白：报告、评审，不想让颜色抢话
    "极简": {
        "bg": "FBFBFD", "title": "111418", "body": "3F444B", "accent": "1F2937",
        "surface": "FFFFFF", "tint": "F1F4F8", "accent2": "64748B", "muted": "6B7280",
        "line": "E3E6EB", "grad_start": "1C2530", "grad_end": "475569", "grad_ang": "2700000", "dark": "0",
    },
    # 科技深色：产品发布、技术分享
    "深色": {
        "bg": "0B1220", "title": "F5F8FD", "body": "D2DBE8", "accent": "38BDF8",
        "surface": "152033", "tint": "1B2A41", "accent2": "818CF8", "muted": "9AA8BD",
        "line": "2A3850", "grad_start": "08101D", "grad_end": "1C3C62", "grad_ang": "2700000", "dark": "1",
    },
    # 党政红：党建、政务汇报
    "党政红": {
        "bg": "FCF8F5", "title": "7A1616", "body": "3A2A26", "accent": "B3261E",
        "surface": "FFFFFF", "tint": "F8ECE8", "accent2": "C0953F", "muted": "7A6258",
        "line": "E8DAD0", "grad_start": "6E1212", "grad_end": "B72A21", "grad_ang": "2700000", "dark": "0",
    },
    # 学术灰绿：论文答辩、研究报告
    "学术": {
        "bg": "F7F9F7", "title": "1D2E28", "body": "394A43", "accent": "2C6B5A",
        "surface": "FFFFFF", "tint": "EAF2ED", "accent2": "87683C", "muted": "5F6F68",
        "line": "D9E2DD", "grad_start": "1E4037", "grad_end": "3F7D6A", "grad_ang": "2700000", "dark": "0",
    },
    # 极光：藏蓝 → 靛蓝 → 青绿（color5 默认色的那类冷色渐变）
    "极光": {
        "bg": "F4F7FC", "title": "0C1B31", "body": "30425B", "accent": "2D6BE0",
        "surface": "FFFFFF", "tint": "E9F1FC", "accent2": "19A7A0", "muted": "5D6C84",
        "line": "D7E0ED", "grad_start": "122766", "grad_end": "2B8FA8", "grad_ang": "2700000", "dark": "0",
    },
    # 海盐：深海蓝 → 青蓝，清透，适合产品/技术方案
    "海盐": {
        "bg": "F4FAFB", "title": "0B2835", "body": "2C4653", "accent": "0D7D9A",
        "surface": "FFFFFF", "tint": "E5F3F6", "accent2": "E8954A", "muted": "5A707C",
        "line": "D4E3E9", "grad_start": "0E3F66", "grad_end": "2FA9BC", "grad_ang": "2700000", "dark": "0",
    },
    # 松林：墨绿 → 薄荷，off-white 底，配一点陶土橙做次强调
    "松林": {
        "bg": "F6F9F3", "title": "123026", "body": "31473C", "accent": "1F7A5C",
        "surface": "FFFFFF", "tint": "EAF4EE", "accent2": "C96A45", "muted": "5E7167",
        "line": "D8E3D8", "grad_start": "123F35", "grad_end": "2F8E6C", "grad_ang": "2700000", "dark": "0",
    },
    # 暮霞：橙红 → 紫（grabient 上的 vivid orange/pink/purple 组合），暖底
    "暮霞": {
        "bg": "FFF8F4", "title": "2B1B2F", "body": "4A3A44", "accent": "D9553D",
        "surface": "FFFFFF", "tint": "FCECE5", "accent2": "7448CF", "muted": "7A6A72",
        "line": "EDDDD5", "grad_start": "E2553D", "grad_end": "6D42C7", "grad_ang": "2700000", "dark": "0",
    },
    # 莓紫：深紫 → 薰衣草，适合创意／营销／复盘
    "莓紫": {
        "bg": "F8F5FC", "title": "231733", "body": "413454", "accent": "6C3BB4",
        "surface": "FFFFFF", "tint": "F1E9F9", "accent2": "BC5698", "muted": "6F6482",
        "line": "E3D9EE", "grad_start": "2F1A63", "grad_end": "9B62DC", "grad_ang": "2700000", "dark": "0",
    },
    # 暖砂：藏蓝 + 米金，report 感强，适合总结汇报
    "暖砂": {
        "bg": "FAF6EF", "title": "1C2434", "body": "414A5A", "accent": "274470",
        "surface": "FFFFFF", "tint": "F2ECE0", "accent2": "B98548", "muted": "6F6A60",
        "line": "E7DED0", "grad_start": "1F3557", "grad_end": "B98A55", "grad_ang": "2700000", "dark": "0",
    },
    # 暗夜：深蓝黑 + 亮蓝，发布会/技术分享的深色版
    "暗夜": {
        "bg": "0B111D", "title": "EFF3FA", "body": "C8D1E0", "accent": "67A6FF",
        "surface": "141F31", "tint": "1A2A42", "accent2": "F0B264", "muted": "93A2B8",
        "line": "26354C", "grad_start": "070D19", "grad_end": "203F79", "grad_ang": "2700000", "dark": "1",
    },
    # 赤金：深红 → 朱红，金色做次强调，比「党政红」更浓烈，适合年会/动员
    "赤金": {
        "bg": "FDF7F2", "title": "3A120E", "body": "4A2E28", "accent": "B3261E",
        "surface": "FFFFFF", "tint": "F9ECE3", "accent2": "C0913C", "muted": "7C655B",
        "line": "EBD9CD", "grad_start": "7A1512", "grad_end": "D0452E", "grad_ang": "2700000", "dark": "0",
    },
    # 国风：宣纸米白 + 朱砂 + 松绿，传统/古风/新中式题材，避免硬落商务蓝
    "国风": {
        "bg": "F7F1E6", "title": "2B2118", "body": "4A3A2C", "accent": "9E2F24",
        "surface": "FFFBF2", "tint": "F1E5D0", "accent2": "2F5D50", "muted": "7A6A58",
        "line": "E2D4BE", "grad_start": "3D2B1F", "grad_end": "8C3A2B", "grad_ang": "2700000", "dark": "0",
    },
    # 像素：8-bit 复古游戏盘，深底高饱和撞色，像素/街机/独立游戏题材
    "像素": {
        "bg": "10131C", "title": "F8F8F2", "body": "D8E0F0", "accent": "FFD43B",
        "surface": "1B2233", "tint": "232D45", "accent2": "4DD4FF", "muted": "9AA6C0",
        "line": "36415E", "grad_start": "1B2A6B", "grad_end": "7A3FC4", "grad_ang": "2700000", "dark": "1",
    },
    # 霓虹：近黑底 + 品红/青色霓虹，赛博朋克/电音/潮酷发布
    "霓虹": {
        "bg": "090A12", "title": "F8F5FF", "body": "D9D4EE", "accent": "FF3CAC",
        "surface": "161428", "tint": "211B3D", "accent2": "2DE2E6", "muted": "A39CC4",
        "line": "36305A", "grad_start": "140B2E", "grad_end": "C81E8C", "grad_ang": "2700000", "dark": "1",
    },
}

#: 主题的口语写法。
_THEME_ALIASES: dict[str, str] = {
    "blue": "商务蓝",
    "business": "商务蓝",
    "默认": "商务蓝",
    "简约": "极简",
    "minimal": "极简",
    "dark": "深色",
    "科技": "深色",
    "红": "党政红",
    "党建": "党政红",
    "政务": "党政红",
    "学术": "学术",
    "绿色": "学术",
    # 「蓝色」「蓝白」「稳重一点」都是指同一套配色，不必让用户猜正名
    "蓝": "商务蓝",
    "蓝色": "商务蓝",
    "蓝白": "商务蓝",
    "商务": "商务蓝",
    "稳重": "商务蓝",
    "黑白": "极简",
    "浅色": "极简",
    "干净": "极简",
    "light": "极简",
    "简洁": "极简",
    "深色系": "深色",
    "暗色": "深色",
    "tech": "深色",
    "红色": "党政红",
    "党政风": "党政红",
    "红金": "党政红",
    "学术风": "学术",
    "绿": "学术",
    "青色": "学术",
    "aurora": "极光",
    "极光蓝": "极光",
    "ocean": "海盐",
    "海蓝": "海盐",
    "forest": "松林",
    "森林": "松林",
    "sunset": "暮霞",
    "晚霞": "暮霞",
    "berry": "莓紫",
    "紫色": "莓紫",
    "紫": "莓紫",
    "lavender": "莓紫",
    "sand": "暖砂",
    "米色": "暖砂",
    "藏蓝": "暖砂",
    "midnight": "暗夜",
    "暗夜蓝": "暗夜",
    "黑金": "暗夜",
    "crimson": "赤金",
    "gold": "赤金",
    "国风": "国风",
    "中国风": "国风",
    "古风": "国风",
    "水墨": "国风",
    "水墨风": "国风",
    "新中式": "国风",
    "宋韵": "国风",
    "古韵": "国风",
    "像素": "像素",
    "像素风": "像素",
    "8bit": "像素",
    "8-bit": "像素",
    "pixel": "像素",
    "街机": "像素",
    "霓虹": "霓虹",
    "霓虹风": "霓虹",
    "赛博": "霓虹",
    "赛博朋克": "霓虹",
    "cyberpunk": "霓虹",
    "neon": "霓虹",
    "蒸汽波": "霓虹",
}


def resolve_theme(name: str | None) -> dict[str, str]:
    """主题名 → 四个色值。认不出给商务蓝（最不容易出错的一套）。"""
    key = str(name or "商务蓝").strip()
    key = _THEME_ALIASES.get(key, key)
    return dict(THEMES.get(key, THEMES["商务蓝"]))


#: 配色方案的名字清单，给提示词用。
THEME_NAMES: tuple[str, ...] = tuple(THEMES)


# --------------------------------------------------------------------------- #
# 五、按提示词推断主题
# --------------------------------------------------------------------------- #
#: 明确点名主题色/主题名时优先级最高（用户说「用红色」「要深色科技风」）。
#: 长词放前面，避免「蓝」先命中「藏蓝」之类的误判。
_THEME_EXPLICIT_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("赛博朋克", "霓虹"),
    ("蒸汽波", "霓虹"),
    ("新中式", "国风"),
    ("中国风", "国风"),
    ("水墨风", "国风"),
    ("国风", "国风"),
    ("古风", "国风"),
    ("水墨", "国风"),
    ("宋韵", "国风"),
    ("像素风", "像素"),
    ("像素", "像素"),
    ("8-bit", "像素"),
    ("8bit", "像素"),
    ("霓虹", "霓虹"),
    ("赛博", "霓虹"),
    ("藏蓝", "暖砂"),
    ("米金", "暖砂"),
    ("红金", "党政红"),
    ("黑金", "暗夜"),
    ("暗夜", "暗夜"),
    ("赤金", "赤金"),
    ("党政红", "党政红"),
    ("商务蓝", "商务蓝"),
    ("极光", "极光"),
    ("海盐", "海盐"),
    ("松林", "松林"),
    ("暮霞", "暮霞"),
    ("莓紫", "莓紫"),
    ("暖砂", "暖砂"),
    ("极简", "极简"),
    ("深色", "深色"),
    ("暗色", "深色"),
    ("学术", "学术"),
    ("紫色", "莓紫"),
    ("紫调", "莓紫"),
    ("紫色系", "莓紫"),
    ("深蓝", "暗夜"),
    ("海军蓝", "暗夜"),
    ("渐变蓝", "极光"),
    ("青蓝", "海盐"),
    ("墨绿", "松林"),
    ("绿色", "松林"),
    ("清新", "松林"),
    ("黑白", "极简"),
    ("极简风", "极简"),
    ("简洁", "极简"),
    ("蓝色", "极光"),
    ("红色", "党政红"),
    ("中国红", "党政红"),
    ("党建红", "党政红"),
    ("金色", "赤金"),
    ("暖色", "暖砂"),
    ("米色", "暖砂"),
    ("莫兰迪", "暖砂"),
    ("粉紫", "莓紫"),
    ("活力", "暮霞"),
    ("橙红", "暮霞"),
    # 英文/中英混排提示词
    ("red", "党政红"),
    ("crimson", "党政红"),
    ("navy", "暗夜"),
    ("dark", "深色"),
    ("black", "暗夜"),
    ("monochrome", "极简"),
    ("minimal", "极简"),
    ("white", "极简"),
    ("purple", "莓紫"),
    ("berry", "莓紫"),
    ("pink", "莓紫"),
    ("green", "松林"),
    ("forest", "松林"),
    ("ocean", "海盐"),
    ("blue", "极光"),
    ("gradient", "极光"),
    ("gold", "赤金"),
    ("warm", "暖砂"),
    ("sand", "暖砂"),
    ("sunset", "暮霞"),
)

#: 没明确说配色时，按内容题材推断气质；靠前的先匹配。
#: 每条是 (题材关键词, 主题名, 推断理由)。
_THEME_CONTENT_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (
        ("党建", "党课", "党支部", "党委", "团课", "政务", "政府工作", "乡村振兴", "主题教育", "抗战", "党史", "红色教育", "检察", "法院", "纪委", "政协", "人大", "思想教育"),
        "党政红",
        "党建/政务题材 → 党政红，庄重、对比强、投影稳",
    ),
    (
        ("年会", "表彰", "颁奖", "动员", "誓师", "庆典", "校庆", "盛典", "答谢", "周年", "团建", "入职", "毕业典礼", "迎新"),
        "赤金",
        "庆典/表彰题材 → 赤金，热烈但有秩序",
    ),
    (
        ("微积分", "高等数学", "数学分析", "线性代数", "概率论", "解析几何", "一次函数", "二次函数", "反比例函数", "函数图像", "数学", "导数", "积分", "极限", "几何", "代数"),
        "学术",
        "数学/大学理科课程 → 学术，克制、板书清楚",
    ),
    (
        ("答辩", "开题", "文献综述", "毕业论文", "学位论文", "课题", "科研", "学术报告", "研究报告", "论文", "文献汇报", "实验报告", "课程论文", "说课"),
        "学术",
        "学术/答辩题材 → 学术灰绿，克制耐读",
    ),
    (
        ("发布会", "产品发布", "新品发布", "技术分享", "架构", "大模型", "人工智能", "芯片", "自动驾驶", "科技", "未来", "赛博", "黑客松", "开发者", "AI", "算法", "黑科技", "软件", "云计算", "大数据"),
        "深色",
        "科技/发布题材 → 深色科技，暗底 + 冷色高亮",
    ),
    (
        ("品牌", "营销", "创意", "时尚", "美妆", "设计", "艺术", "文化", "传播", "种草", "社交媒体", "品牌升级", "广告", "文创", "传媒", "影视"),
        "莓紫",
        "品牌/创意题材 → 莓紫，有个性但不闹",
    ),
    (
        ("环保", "生态", "碳中和", "医疗", "健康", "校园", "教育", "教学", "农业", "绿色", "公益", "志愿者", "林业", "水利", "教案", "培训", "课程", "课件", "学生", "学校", "高校", "心理健康", "护理", "医院", "康复"),
        "松林",
        "生态/健康/教育题材 → 松林，低饱和、耐看",
    ),
    (
        ("产品方案", "技术方案", "解决方案", "系统设计", "平台建设", "工程", "运维", "网络安全", "数字化转型", "信息化", "项目计划", "项目排期", "里程碑", "进度计划", "实施方案", "技术路线", "需求评审", "测试方案", "立项方案"),
        "海盐",
        "方案/技术汇报 → 海盐，清透专业",
    ),
    (
        ("互联网", "数据", "数字化", "智能", "云", "增长", "运营", "创新", "大屏", "数据分析", "指标", "转化", "用户研究", "软件产品", "平台运营"),
        "极光",
        "数据/互联网题材 → 极光，冷色渐变、现代",
    ),
    (
        ("年度总结", "年终总结", "述职", "经营分析", "财务", "季度", "月报", "周报", "周会", "月会", "例会", "汇报", "复盘", "总结报告", "工作计划", "项目进展", "工作报告", "年度计划", "个人总结", "运营报告", "销售报告", "业绩", "预算", "工作汇报", "经营复盘", "阶段汇报"),
        "暖砂",
        "总结/经营汇报 → 暖砂，藏蓝米金、汇报感强",
    ),
    (
        ("评审", "立项", "评审会", "技术审计", "论文评阅", "内部评审", "方案评审", "极简"),
        "极简",
        "评审/立项 → 极简黑白，让内容说话",
    ),
    (
        ("高端", "沉浸", "影像", "摄影", "电影", "发布会主视觉", "旗舰", "主视觉", "时尚大片", "沉浸式"),
        "暗夜",
        "影像/高端定位 → 暗夜，电影感暗底",
    ),
    (
        ("通用", "企业介绍", "公司简介", "制度", "手册", "操作指南"),
        "商务蓝",
        "通用商务/制度介绍 → 商务蓝，稳妥专业",
    ),
    (
        ("古风", "国风", "中国风", "水墨", "诗词", "唐诗", "宋词", "汉字", "书法", "国画", "非遗", "传统节日", "清明", "端午", "中秋", "春节", "元宵", "重阳", "茶文化", "香道", "汉服", "新中式", "宋韵", "古建筑", "古建", "皇家", "明清", "天安门", "故宫", "长城", "颐和园", "园林", "历史", "朝代", "明朝", "宋朝", "唐朝", "汉朝", "文化传承", "民俗", "二十四节气"),
        "国风",
        "传统文化/古风题材 → 国风，宣纸米白 + 朱砂 + 松绿",
    ),
    (
        ("像素", "8bit", "8-bit", "老爷机", "红白机", "街机", "独立游戏", "游戏关卡", "游戏设计", "游戏开发", "复古游戏", "像素画", "我的世界", "Minecraft", "俄罗斯方块", "马里奥"),
        "像素",
        "像素/游戏题材 → 像素，深底撞色 + 8-bit 复古感",
    ),
    (
        ("霓虹", "赛博朋克", "赛博", "蒸汽波", "电音", "电子音乐", "夜店", "潮酷", "未来都市", "全息", "虚拟偶像", "合成器浪潮", "synthwave", "cyberpunk", "neon"),
        "霓虹",
        "霓虹/赛博题材 → 霓虹，近黑底 + 品红青蓝高对比",
    ),
)


def _score_theme_rules(raw: str) -> tuple[str, str, int] | None:
    """对题材规则评分：命中多个/更长关键词的规则胜出，避免第一条规则一刀切。"""
    lowered = raw.lower()
    best: tuple[int, str, str] | None = None
    for keywords, theme, reason in _THEME_CONTENT_RULES:
        score = 0
        hits: list[str] = []
        for keyword in keywords:
            kw = keyword.lower()
            if kw and kw in lowered:
                score += max(2, min(len(kw), 6))
                hits.append(keyword)
        if score <= 0:
            continue
        if best is None or score > best[0]:
            best = (score, theme, f"{reason}（依据：{'、'.join(hits[:3])}）")
    if best is None:
        return None
    return best[1], best[2], best[0]


def _match_theme(raw: str) -> tuple[str, str] | None:
    lowered = raw.lower()
    for keyword, theme in _THEME_EXPLICIT_KEYWORDS:
        if keyword.lower() in lowered:
            return theme, f"提示词点名「{keyword}」→ {theme}"
    scored = _score_theme_rules(raw)
    if scored:
        return scored[0], scored[1]
    return None


def infer_theme(text: str | None) -> str:
    """按用户提示词/标题正文推断一套主题色；没有任何线索时回商务蓝（仅兼容旧调用，
    新流程请用 infer_theme_choice，未确定时应先向用户确认）。"""
    raw = str(text or "")
    if not raw.strip():
        return "商务蓝"
    matched = _match_theme(raw)
    return matched[0] if matched else "商务蓝"


def explain_theme(text: str | None) -> tuple[str, str]:
    """返回 (主题名, 推断理由)，用于工具结果里告诉模型「为什么是这套配色」。"""
    raw = str(text or "")
    if not raw.strip():
        return "商务蓝", "未指定风格 → 默认商务蓝"
    matched = _match_theme(raw)
    if matched:
        return matched
    return "商务蓝", "未命中特定题材 → 默认商务蓝（需先向用户确认配色）"


def infer_theme_choice(text: str | None) -> dict[str, object]:
    """面向新流程的主题推断结果：包含 confidence 与是否需要先询问用户。

    - 用户点名颜色/风格 → confident=True；
    - 标题/正文命中题材规则且得分足够 → confident=True；
    - 抽象标题或线索太少 → confident=False，theme 只是一个“建议方向”，不得静默采用。
    """
    raw = str(text or "").strip()
    if not raw:
        return {
            "theme": "",
            "reason": "未提供标题、正文或配色线索，无法判断配色方向",
            "confident": False,
            "suggested": "国风",
        }
    matched = _match_theme(raw)
    if matched:
        # 区分“点名配色”和“题材弱命中”：题材命中至少 2 分；_score_theme_rules 已保证 >=2
        return {
            "theme": matched[0],
            "reason": matched[1],
            "confident": True,
            "suggested": matched[0],
        }
    return {
        "theme": "",
        "reason": "标题/正文偏抽象，未命中明确题材或配色线索，不能直接套用默认商务蓝",
        "confident": False,
        "suggested": "极简",
    }


# --------------------------------------------------------------------------- #
# 六、版式家族（2026-12-18）
# --------------------------------------------------------------------------- #
#: 版式家族 ≠ 主题配色。主题只换颜色；家族换的是整套页面结构：底纹怎么铺、
#: 页眉页脚怎么排、标题放哪、卡片是圆角浮卡还是直角网格、封面怎么构图。
#: 同一家族可以搭任意主题色，但「县域电商」与「新能源」这类不同题材的稿子
#: 不应只差一个色相——所以默认按主题落到不同的家族上（见 THEME_FAMILY）。
DESIGN_FAMILIES: dict[str, dict[str, str]] = {
    "editorial": {
        "label": "杂志光斑",
        "desc": "渐变底 + 光斑圆环 + 左侧色条 + 圆角浮卡，带一点编辑杂志的柔和气",
    },
    "swiss": {
        "label": "瑞士网格",
        "desc": "白纸直角 + 细分栏网格线 + 细线页眉 + 大号序号，克制、评审感强",
    },
    "banner": {
        "label": "通栏海报",
        "desc": "深色通栏标题带 + 实色块卡片 + 底部反白信息带，发布会/动员/科技感强",
    },
    "ink": {
        "label": "宣纸国风",
        "desc": "宣纸底 + 双线边框 + 朱砂印 + 淡墨远山 + 楷体，传统/文化题材专用",
    },
}

FAMILY_NAMES: tuple[str, ...] = tuple(DESIGN_FAMILIES)

#: 中文/口语写法 → 家族 id。
_FAMILY_ALIASES: dict[str, str] = {
    "杂志": "editorial",
    "杂志感": "editorial",
    "光斑": "editorial",
    "柔和": "editorial",
    "网格": "swiss",
    "瑞士": "swiss",
    "瑞士网格": "swiss",
    "极简网格": "swiss",
    "期刊": "swiss",
    "评审": "swiss",
    "海报": "banner",
    "通栏": "banner",
    "通栏海报": "banner",
    "发布": "banner",
    "发布会": "banner",
    "科技": "banner",
    "动员": "banner",
    "国风": "ink",
    "宣纸": "ink",
    "水墨": "ink",
    "中式": "ink",
    "古风": "ink",
}

#: 主题 → 默认家族。刻意让常见的两类稿子拉开差距：
#: 极简/学术/商务蓝（评审、复盘、答辩）走瑞士网格；深色/党政红/赤金/霓虹/像素（发布、动员）走通栏海报；
#: 国风走宣纸国风；松林/海盐/暖砂/极光/暮霞/莓紫等偏温润的汇报题材保留杂志光斑。
THEME_FAMILY: dict[str, str] = {
    "极简": "swiss",
    "学术": "swiss",
    "商务蓝": "swiss",
    "深色": "banner",
    "暗夜": "banner",
    "党政红": "banner",
    "赤金": "banner",
    "霓虹": "banner",
    "像素": "banner",
    "国风": "ink",
    "松林": "editorial",
    "海盐": "editorial",
    "暖砂": "editorial",
    "极光": "editorial",
    "暮霞": "editorial",
    "莓紫": "editorial",
}


def resolve_family(name: str | None = None, theme: str | None = None) -> str:
    """家族名（可中文）→ 家族 id。

    1. 明确点名（`swiss` / `网格` / `国风` …）优先；
    2. 没点名就按主题查 `THEME_FAMILY`；
    3. 主题也认不出时落回 `editorial`（与历史版本一致）。
    """
    raw = str(name or "").strip()
    if raw:
        low = raw.lower()
        if low in DESIGN_FAMILIES:
            return low
        if raw in _FAMILY_ALIASES:
            return _FAMILY_ALIASES[raw]
        if low in _FAMILY_ALIASES:
            return _FAMILY_ALIASES[low]
    theme_key = str(theme or "").strip()
    theme_key = _THEME_ALIASES.get(theme_key, theme_key)
    return THEME_FAMILY.get(theme_key, "editorial")


def explain_family(family: str | None, theme: str | None = None) -> str:
    """一句人能看懂的话：这份稿子为什么用了这个版式家族。"""
    raw = str(family or "").strip()
    key = resolve_family(family, theme)
    label = DESIGN_FAMILIES.get(key, {}).get("label", key)
    theme_key = str(theme or "").strip()
    theme_key = _THEME_ALIASES.get(theme_key, theme_key)
    if raw and (raw.lower() in DESIGN_FAMILIES or raw in _FAMILY_ALIASES or raw.lower() in _FAMILY_ALIASES):
        return f"指定版式家族「{label}」"
    if theme_key in THEME_FAMILY:
        return f"主题「{theme_key}」配默认版式家族「{label}」"
    return f"默认版式家族「{label}」"
