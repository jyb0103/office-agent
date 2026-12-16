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
    "layout_spec",
    "resolve_layout",
    "resolve_theme",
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
}


def resolve_theme(name: str | None) -> dict[str, str]:
    """主题名 → 四个色值。认不出给商务蓝（最不容易出错的一套）。"""
    key = str(name or "商务蓝").strip()
    key = _THEME_ALIASES.get(key, key)
    return dict(THEMES.get(key, THEMES["商务蓝"]))


#: 配色方案的名字清单，给提示词用。
THEME_NAMES: tuple[str, ...] = tuple(THEMES)
