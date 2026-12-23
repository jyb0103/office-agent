"""内置成片模板：把「标题 + 分镜 JSON」变成可直接渲染的 Remotion 工程。

为什么要有这一层：让模型每次从零手写 TSX，结果高度依赖临场发挥，题材也容易
滑向「彩色卡片 + 弹跳文字」的儿童教学动画风格。这里提供若干常见片型预设作为
起点，同时接受任意片型描述与组合即时生成元数据，不把片型/风格锁进白名单：
- 版式、字号、动效、配色、进度条、字幕安全区全部统一；
- 模型只负责内容与分镜（每镜头的标题、要点、数字、图片/视频素材）；
- 模板只生成 `Root.tsx`，图片/视频/音频由 `media_render` 的 assets 通道
  复制到项目 `public/assets/`，用 `staticFile('assets/序号.ext')` 本地读取。

模板内配色通过连续特征与主题解析即时推导，并叠加视觉特征 token
（颗粒/宽银幕/纸感/霓虹/像素/排版密度等）；特征可由任意风格词、词组合或未知词
哈希投射生成，不把风格、片型、内容题材锁进封闭清单。
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from .slide_lexicon import THEMES, explain_theme, infer_theme_choice, resolve_theme
from .video_director import apply_director_guard, apply_pacing_guard, director_summary, pacing_summary
from .video_editing import beat_sync_summary, editing_summary, resolve_editing_profile

_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "video" / "deck_root.tsx"
_EDITORIAL_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "video" / "editorial_root.tsx"

__all__ = [
    "DEFAULT_TEMPLATE",
    "VIDEO_TEMPLATES",
    "VideoTemplateError",
    "beat_sync_summary",
    "build_template_project",
    "director_summary",
    "editing_summary",
    "normalize_template",
    "normalize_spec",
    "preflight_defaults",
    "render_template_files",
    "resolve_video_style",
    "style_catalog",
    "template_catalog",
]

DEFAULT_TEMPLATE = "promo"

#: 示例片型预设只用于目录展示和常见语义归类；normalize_template 接受任意非空片型文本，
#: 未命中预设时会即时生成 gen:<原文> 元数据，不会报「没有这个模板」。

#: 兼容命名的示例标签只用于目录展示与 id 归类；视觉表现全部由连续特征原子计算，
#: 不要求输入必须命中这份列表，也不要求必须在列表内选一个。
_STYLE_LABELS: tuple[tuple[str, str], ...] = (
    ("cinematic", "宽画幅叙事"),
    ("realistic", "实景写实"),
    ("documentary", "纪实观察"),
    ("pixel", "像素块面"),
    ("ancient", "纸墨东方"),
    ("comic", "网点波普"),
    ("anime", "柔和卡通"),
    ("watercolor", "水彩手绘"),
    ("vintage", "胶片颗粒"),
    ("cyberpunk", "霓虹未来"),
    ("minimal", "极简留白"),
    ("editorial", "版式排版"),
    ("editorial_dark", "深色版式排版"),
    ("motion", "动态图形"),
    ("children", "圆角轻趣"),
)

_STYLE_ANCHOR_TERMS: dict[str, str] = {label: key for key, label in _STYLE_LABELS}

#: 风格 token 维度。前 12 个是 deck_root / editorial_root 直接消费的皮肤参数，
#: type_led / darkness 是内部连续特征，供调色、剪辑与配乐继续借用（前端忽略未知键）。
STYLE_TOKEN_KEYS: tuple[str, ...] = (
    "grain", "vignette", "letterbox", "leak", "halftone", "scanlines",
    "paper", "neon", "sepia", "soft", "flicker", "pixel", "type_led", "darkness",
)
_STYLE_BOOL_KEYS = {"letterbox", "pixel"}
_STYLE_BASE_TOKENS: dict[str, float] = {
    "grain": 0.03, "vignette": 0.06, "letterbox": 0.0, "leak": 0.0,
    "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.0,
    "sepia": 0.0, "soft": 0.02, "flicker": 0.0, "pixel": 0.0,
    "type_led": 0.12, "darkness": 0.18,
}

#: 特征原子：每一组只描述一种可独立叠加的视觉特征（如颗粒、纸感、霓虹、学术排版），
#: 不是成品风格包。任意组合词会把这些增量相加后归一化；完全没见过的词用哈希生成特征。
_STYLE_CUES: tuple[dict[str, Any], ...] = (
    {"label": "胶片复古", "canonical": "vintage",
     "words": ("胶片", "复古", "怀旧", "年代", "老照片", "老电影", "底片", "film", "retro", "vintage", "nostalgic", "analog"),
     "deltas": {"grain": 0.24, "vignette": 0.34, "letterbox": 0.42, "leak": 0.12, "sepia": 0.30, "flicker": 0.08, "soft": 0.02},
     "fonts": {"serif": 0.7, "sans": 0.2}},
    {"label": "宽画幅叙事", "canonical": "cinematic",
     "words": ("电影", "大片", "预告", "宽银幕", "影视", "史诗", "cinematic", "movie", "film", "trailer", "widescreen"),
     "deltas": {"grain": 0.10, "vignette": 0.28, "letterbox": 0.62, "leak": 0.16, "soft": 0.02, "darkness": 0.28},
     "fonts": {"sans": 0.8, "serif": 0.4}},
    {"label": "纪实实拍", "canonical": "realistic",
     "words": ("写实", "实拍", "真实", "真人", "live-action", "liveaction", "realistic", "real"),
     "deltas": {"grain": 0.07, "vignette": 0.14, "leak": 0.05, "sepia": 0.06, "soft": 0.02},
     "fonts": {"sans": 0.9}},
    {"label": "纪实观察", "canonical": "documentary",
     "words": ("纪实", "纪录片", "访谈", "新闻", "记录", "documentary", "docu", "verite", "raw"),
     "deltas": {"grain": 0.08, "vignette": 0.16, "leak": 0.05, "sepia": 0.10, "soft": 0.02, "type_led": 0.08},
     "fonts": {"sans": 0.9}},
    {"label": "像素块面", "canonical": "pixel",
     "words": ("像素", "8bit", "8-bit", "街机", "点阵", "pixel", "chiptune", "arcade"),
     "deltas": {"pixel": 0.95, "scanlines": 0.24, "neon": 0.06, "grain": 0.02},
     "fonts": {"mono": 1.0}},
    {"label": "纸墨东方", "canonical": "ancient",
     "words": ("古风", "国风", "中国风", "水墨", "宣纸", "东方", "古典", "chinese", "ancient", "ink", "oriental"),
     "deltas": {"paper": 0.30, "sepia": 0.16, "soft": 0.10, "grain": 0.07, "vignette": 0.18, "type_led": 0.05},
     "fonts": {"kai": 1.0, "serif": 0.4}},
    {"label": "网点漫画", "canonical": "comic",
     "words": ("漫画", "波普", "网点", "comic", "pop", "halftone"),
     "deltas": {"halftone": 0.24, "grain": 0.03},
     "fonts": {"heavy": 1.0}},
    {"label": "二次元动画", "canonical": "anime",
     "words": ("动漫", "二次元", "卡通", "动画感", "anime", "cartoon", "animation"),
     "deltas": {"soft": 0.22, "leak": 0.10, "neon": 0.04},
     "fonts": {"rounded": 0.6, "sans": 0.5, "serif": 0.2}},
    {"label": "水彩手绘", "canonical": "watercolor",
     "words": ("水彩", "手绘", "插画", "水粉", "watercolor", "painting"),
     "deltas": {"paper": 0.22, "soft": 0.16, "grain": 0.06, "leak": 0.08},
     "fonts": {"serif": 0.5, "rounded": 0.4}},
    {"label": "赛博未来", "canonical": "cyberpunk",
     "words": ("赛博", "朋克", "霓虹", "蒸汽波", "未来", "科幻", "cyber", "cyberpunk", "neon", "synth", "future", "futuristic"),
     "deltas": {"neon": 0.30, "scanlines": 0.16, "vignette": 0.22, "letterbox": 0.30, "flicker": 0.06, "darkness": 0.55},
     "fonts": {"mono": 0.8, "sans": 0.3}},
    {"label": "科技数字", "canonical": "",
     "words": ("科技", "数字", "智能", "ai", "tech", "digital"),
     "deltas": {"scanlines": 0.07, "neon": 0.12, "letterbox": 0.10, "soft": 0.02, "darkness": 0.20},
     "fonts": {"sans": 0.8, "mono": 0.4}},
    {"label": "极简留白", "canonical": "minimal",
     "words": ("极简", "简约", "干净", "留白", "克制", "现代", "minimal", "minimalist", "clean", "simple"),
     "deltas": {"soft": 0.02, "vignette": -0.03, "type_led": 0.20, "darkness": -0.05},
     "fonts": {"sans": 0.9}},
    {"label": "版式排版", "canonical": "editorial",
     "words": ("版式", "排版", "杂志", "刊物", "内页", "专栏", "图文", "editorial", "magazine", "layout", "typography", "typeset"),
     "deltas": {"type_led": 0.72, "paper": 0.12, "sepia": 0.05, "soft": 0.03, "darkness": -0.12},
     "fonts": {"serif": 0.8, "sans": 0.4}},
    {"label": "深色排版", "canonical": "editorial_dark",
     "words": ("深色版式", "深色排版", "暗色版式", "暗色排版", "dark-editorial", "editorial_dark", "dark_editorial"),
     "deltas": {"type_led": 0.68, "paper": 0.04, "vignette": 0.12, "neon": 0.08, "grain": 0.02, "darkness": 0.78},
     "fonts": {"serif": 0.7, "sans": 0.5}},
    {"label": "动态图形", "canonical": "motion",
     "words": ("动态图形", "信息图", "扁平", "图形动效", "motion", "infographic", "flat", "mg"),
     "deltas": {"neon": 0.10, "type_led": 0.35, "scanlines": 0.03},
     "fonts": {"sans": 1.0}},
    {"label": "圆角轻趣", "canonical": "children",
     "words": ("儿童", "少儿", "亲子", "童趣", "可爱", "儿歌", "绘本动画", "children", "kids", "cute"),
     "deltas": {"soft": 0.18, "leak": 0.08, "vignette": -0.02},
     "fonts": {"rounded": 1.0}},
    {"label": "暗夜宇宙", "canonical": "",
     "words": ("夜晚", "星空", "宇宙", "太空", "暗调", "暗色", "深色", "noir", "night", "dark", "space", "cosmic"),
     "deltas": {"vignette": 0.30, "grain": 0.10, "flicker": 0.03, "leak": 0.06, "darkness": 0.62},
     "fonts": {"sans": 0.5, "mono": 0.3}},
    {"label": "明亮通透", "canonical": "",
     "words": ("明亮", "亮调", "通透", "阳光", "清新", "airy", "bright", "fresh"),
     "deltas": {"vignette": -0.10, "soft": 0.12, "leak": 0.08, "darkness": -0.15},
     "fonts": {"sans": 0.6, "rounded": 0.3}},
    {"label": "工业粗粝", "canonical": "",
     "words": ("工业", "机械", "金属", "水泥", "厂房", "粗粝", "硬朗", "industrial", "metal", "grunge"),
     "deltas": {"grain": 0.20, "vignette": 0.24, "halftone": 0.10, "sepia": 0.05, "darkness": 0.35},
     "fonts": {"mono": 0.7, "heavy": 0.4}},
    {"label": "外景柔光", "canonical": "",
     "words": ("外景", "户外", "实景", "外拍", "outdoor", "location", "field"),
     "deltas": {"soft": 0.10, "leak": 0.14, "vignette": 0.05, "darkness": -0.08},
     "fonts": {"rounded": 0.4, "sans": 0.6}},
    {"label": "节庆热烈", "canonical": "",
     "words": ("喜庆", "节庆", "新年", "热烈", "festival", "celebration", "lunar"),
     "deltas": {"leak": 0.10, "soft": 0.08, "sepia": 0.08},
     "fonts": {"serif": 0.6, "sans": 0.5}},
    {"label": "精致正式", "canonical": "",
     "words": ("商务", "正式", "高端", "奢华", "精致", "优雅", "premium", "luxury", "formal", "elegant"),
     "deltas": {"vignette": 0.14, "letterbox": 0.22, "type_led": 0.35, "grain": 0.03, "soft": 0.03, "darkness": 0.22},
     "fonts": {"serif": 0.6, "sans": 0.7}},
    {"label": "海洋水色", "canonical": "",
     "words": ("海洋", "海边", "水面", "湖泊", "ocean", "sea", "water", "blue"),
     "deltas": {"soft": 0.14, "leak": 0.12, "neon": 0.03, "vignette": 0.04, "darkness": 0.05},
     "fonts": {"sans": 0.7}},
    {"label": "森林自然", "canonical": "",
     "words": ("森林", "植物", "山野", "自然", "green", "forest", "nature", "mountain"),
     "deltas": {"paper": 0.10, "soft": 0.10, "grain": 0.07, "leak": 0.04, "darkness": 0.05},
     "fonts": {"serif": 0.5, "sans": 0.6}},
    {"label": "运动高能", "canonical": "",
     "words": ("运动", "活力", "快节奏", "动感", "卡点", "高能", "燃", "energetic", "sport", "lively", "hype", "punchy"),
     "deltas": {"scanlines": 0.05, "neon": 0.12, "flicker": 0.06, "darkness": 0.08},
     "fonts": {"sans": 0.8, "heavy": 0.3}},
)

#: 修饰词：只叠加强度，不绑定任何固定主题或成品风格。
_MODIFIER_CUES: tuple[tuple[tuple[str, ...], dict[str, float], str], ...] = (
    (("暖调", "暖色", "暖感", "warm", "amber", "golden"), {"leak": 0.12, "sepia": 0.12, "soft": 0.04}, "暖调"),
    (("冷调", "冷色", "冷感", "cool", "cold"), {"leak": -0.05, "sepia": -0.08, "neon": 0.06, "darkness": 0.08}, "冷调"),
    (("高对比", "强对比", "对比度", "contrast", "hard"), {"vignette": 0.10, "halftone": 0.06}, "高对比"),
    (("低饱和", "素雅", "muted", "desaturated", "faded"), {"sepia": 0.06, "soft": 0.08}, "低饱和"),
    (("高饱和", "鲜艳", "浓烈", "vivid", "vibrant", "saturated"), {"neon": 0.14, "halftone": 0.04}, "高饱和"),
    (("暗调", "暗色", "深色", "低照度", "moody", "dark", "noir"), {"vignette": 0.15, "grain": 0.08, "darkness": 0.45}, "暗调"),
    (("颗粒", "颗粒感", "grain", "grainy"), {"grain": 0.14}, "颗粒"),
    (("霓虹", "neon", "荧光"), {"neon": 0.22, "scanlines": 0.10, "darkness": 0.25}, "霓虹"),
    (("宣纸", "纸张", "纸感", "paper", "xuan"), {"paper": 0.20, "sepia": 0.08}, "纸感"),
    (("扫描线", "scanline", "crt", "显像管"), {"scanlines": 0.15, "flicker": 0.04}, "扫描线"),
    (("极简", "留白", "干净", "minimal", "clean", "simple"), {"halftone": -0.10, "leak": -0.06, "paper": -0.06, "soft": 0.02, "type_led": 0.12}, "极简"),
    (("柔光", "梦幻", "朦胧", "soft", "dreamy", "hazy", "ethereal"), {"soft": 0.16, "leak": 0.08, "vignette": -0.05}, "柔光"),
    (("粗描边", "描边", "outline", "bold-line"), {"halftone": 0.14}, "粗描边"),
    (("宽银幕", "cinemascope", "letterbox", "widescreen"), {"letterbox": 0.9, "grain": 0.05, "vignette": 0.10}, "宽银幕"),
    (("故障", "glitch", "色散"), {"scanlines": 0.14, "neon": 0.10, "flicker": 0.14}, "故障"),
    (("高级灰", "灰调", "desat", "muted-gray"), {"sepia": 0.04, "soft": 0.08, "vignette": 0.06}, "高级灰"),
    (("像素", "8bit", "8-bit", "pixel", "块状"), {"pixel": 1.0, "scanlines": 0.14}, "像素"),
    (("胶片", "复古", "怀旧", "retro", "vintage"), {"grain": 0.12, "vignette": 0.10, "sepia": 0.14}, "胶片"),
)

#: 结构种子目录：只提供可选的结构起点（节奏系数、默认画幅、一个色彩基底）。
#: `match_words` 是兼容用的示例语义锚点，不是封闭白名单；任意其他片型描述都会
#: 由连续文本特征 + 稳定哈希即时生成结构元数据，并可与多个种子混合。
VIDEO_TEMPLATES: dict[str, dict[str, Any]] = {
    "promo": {
        "name": "高能推进型",
        "match_words": ("宣传", "发布", "产品", "新品", "品牌", "广告", "路演", "promo", "launch", "brand", "ad"),
        "theme": "暗夜",
        "style": "cinematic",
        "aspect": "16:9",
        "pace": 1.0,
        "desc": "结构种子：16:9、节奏系数 1.0、暗色基底；强化开场钩子与分段推进，可叠加任意其他结构特征。",
    },
    "story": {
        "name": "叙事流动型",
        "match_words": ("故事", "回顾", "相册", "纪录", "vlog", "story", "travel"),
        "theme": "暖砂",
        "style": "cinematic",
        "aspect": "16:9",
        "pace": 1.0,
        "desc": "结构种子：16:9、节奏系数 1.0、暖色基底；强调连续叙事与呼吸感，可叠加任意其他结构特征。",
    },
    "data": {
        "name": "信息结构型",
        "match_words": ("数据", "汇报", "报告", "分析", "解读", "信息", "科普", "周报", "月报", "data", "report", "explainer"),
        "theme": "极光",
        "style": "minimal",
        "aspect": "16:9",
        "pace": 1.05,
        "desc": "结构种子：16:9、节奏系数 1.05、冷色基底；偏重信息层级与对比，可叠加任意其他结构特征。",
    },
    "social": {
        "name": "竖屏快节奏型",
        "match_words": ("竖屏", "竖版", "短视频", "快闪", "social", "short", "vertical", "reel"),
        "theme": "暮霞",
        "style": "motion",
        "aspect": "9:16",
        "pace": 0.72,
        "desc": "结构种子：9:16、节奏系数 0.72、高对比基底；适合短镜头高频切换，可叠加任意其他结构特征。",
    },
    "tutorial": {
        "name": "步骤引导型",
        "match_words": ("教程", "讲解", "培训", "演示", "步骤", "操作", "教学", "tutorial", "course", "howto", "guide"),
        "theme": "海盐",
        "style": "minimal",
        "aspect": "16:9",
        "pace": 1.15,
        "desc": "结构种子：16:9、节奏系数 1.15、浅色基底；偏重清晰停留与步骤可读性，可叠加任意其他结构特征。",
    },
}

_SCENE_ALIASES: dict[str, str] = {
    "cover": "cover",
    "intro": "cover",
    "title": "cover",
    "opening": "cover",
    "封面": "cover",
    "片头": "cover",
    "point": "point",
    "points": "point",
    "bullets": "point",
    "bullet": "point",
    "text": "point",
    "content": "point",
    "section": "point",
    "要点": "point",
    "观点": "point",
    "stat": "stat",
    "stats": "stat",
    "kpi": "stat",
    "number": "stat",
    "metric": "stat",
    "数据": "stat",
    "数字": "stat",
    "chart": "chart",
    "graph": "chart",
    "bars": "chart",
    "bar": "chart",
    "pie": "chart",
    "图表": "chart",
    "柱状图": "chart",
    "image": "image",
    "photo": "image",
    "picture": "image",
    "gallery": "image",
    "图片": "image",
    "实拍": "image",
    "video": "video",
    "clip": "video",
    "footage": "video",
    "视频": "video",
    "compare": "compare",
    "comparison": "compare",
    "versus": "compare",
    "vs": "compare",
    "two_col": "compare",
    "对比": "compare",
    "timeline": "timeline",
    "process": "timeline",
    "steps": "timeline",
    "roadmap": "timeline",
    "milestones": "timeline",
    "时间线": "timeline",
    "流程": "timeline",
    "步骤": "timeline",
    "statement": "statement",
    "claim": "statement",
    "conclusion": "statement",
    "关键结论": "statement",
    "金句页": "statement",
    "chapter": "chapter",
    "part": "chapter",
    "章节": "chapter",
    "过渡": "chapter",
    "plot": "plot",
    "curve": "plot",
    "function": "plot",
    "step_response": "plot",
    "曲线": "plot",
    "响应曲线": "plot",
    "函数图": "plot",
    "quote": "quote",
    "testimonial": "quote",
    "引用": "quote",
    "金句": "quote",
    "outro": "outro",
    "end": "outro",
    "ending": "outro",
    "closing": "outro",
    "cta": "outro",
    "结尾": "outro",
    "片尾": "outro",
    "montage": "montage",
    "quickcut": "montage",
    "quick-cut": "montage",
    "fast-cut": "montage",
    "sequence": "montage",
    "collage": "montage",
    "快剪": "montage",
    "混剪": "montage",
    "蒙太奇": "montage",
    "卡点": "montage",
    "镜头组": "montage",
    "多镜头": "montage",
    "split": "split",
    "split_screen": "split",
    "split-screen": "split",
    "duo": "split",
    "diptych": "split",
    "双屏": "split",
    "分屏": "split",
    "双画面": "split",
    "对比分屏": "split",
    "左右分屏": "split",
    "画中画": "split",
}

_ASPECTS: dict[str, tuple[str, int, int]] = {
    "16:9": ("16:9", 1920, 1080),
    "横屏": ("16:9", 1920, 1080),
    "landscape": ("16:9", 1920, 1080),
    "1920x1080": ("16:9", 1920, 1080),
    "9:16": ("9:16", 1080, 1920),
    "竖屏": ("9:16", 1080, 1920),
    "vertical": ("9:16", 1080, 1920),
    "1080x1920": ("9:16", 1080, 1920),
    "1:1": ("1:1", 1080, 1080),
    "方形": ("1:1", 1080, 1080),
    "square": ("1:1", 1080, 1080),
}

#: 各镜头默认时长（秒），模板 pace 会整体缩放。
_SCENE_SECONDS: dict[str, float] = {
    "cover": 4.2,
    "point": 5.2,
    "stat": 4.6,
    "chart": 6.2,
    "image": 4.8,
    "video": 5.2,
    "compare": 5.4,
    "timeline": 6.4,
    "quote": 4.8,
    "chapter": 3.4,
    "statement": 4.8,
    "plot": 8.0,
    "montage": 8.4,
    "split": 6.0,
    "outro": 4.2,
}

_VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv"}
_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

#: 镜头转场：支持运镜/切镜语义，TSX 按帧驱动真正的滑入、甩镜、擦除、缩放、硬切，
#: 以及翻转/旋转/模糊穿越/故障/闪白/对角擦除/整屏推挤等复杂转场。
_KEY_TRANSITIONS = {
    "fade", "zoom", "slide-left", "slide-right", "slide-up", "slide-down",
    "whip-left", "whip-right", "wipe-left", "wipe-up", "iris", "cut", "auto",
    "flip", "spin", "zoom-blur", "glitch", "blinds", "flash", "diagonal",
    "push-left", "push-right", "push-up", "push-down",
}
_TRANSITION_ALIASES: dict[str, str] = {
    "淡入淡出": "fade",
    "淡入": "fade",
    "dissolve": "fade",
    "推近": "zoom",
    "缩放": "zoom",
    "punch": "zoom",
    "push-in": "zoom",
    "左滑": "slide-left",
    "右滑": "slide-right",
    "上滑": "slide-up",
    "下滑": "slide-down",
    "左推": "push-left",
    "右推": "push-right",
    "上推": "push-up",
    "下推": "push-down",
    "整屏左推": "push-left",
    "整屏右推": "push-right",
    "整屏上推": "push-up",
    "整屏下推": "push-down",
    "push": "push-left",
    "甩镜": "whip-left",
    "甩入": "whip-left",
    "whip": "whip-left",
    "甩右": "whip-right",
    "擦除": "wipe-left",
    "wipe": "wipe-left",
    "上擦": "wipe-up",
    "圆形展开": "iris",
    "圆形": "iris",
    "circle": "iris",
    "硬切": "cut",
    "无转场": "cut",
    "翻转": "flip",
    "翻页": "flip",
    "3d翻转": "flip",
    "3d翻页": "flip",
    "flip-x": "flip",
    "flip-y": "flip",
    "page-turn": "flip",
    "旋转": "spin",
    "旋转转场": "spin",
    "rotate": "spin",
    "zoomblur": "zoom-blur",
    "模糊穿越": "zoom-blur",
    "穿梭": "zoom-blur",
    "warp": "zoom-blur",
    "速度感穿越": "zoom-blur",
    "故障": "glitch",
    "故障风": "glitch",
    "故障闪切": "glitch",
    "glitch-cut": "glitch",
    "百叶窗": "blinds",
    "blinds": "blinds",
    "shutter": "blinds",
    "闪白": "flash",
    "闪切": "flash",
    "白闪": "flash",
    "对角擦除": "diagonal",
    "对角线擦除": "diagonal",
    "斜切": "diagonal",
    "diagonal-wipe": "diagonal",
}

#: 运镜（镜头内摄像机运动）与景别；不写时 TSX 按片型/场景自动安排，写了按指定执行。
_CAMERA_MOVES = {"push-in", "pull-out", "pan-left", "pan-right", "tilt-up", "tilt-down", "handheld", "orbit", "pulse", "static", "auto"}
_CAMERA_ALIASES: dict[str, str] = {
    "pulse": "pulse", "卡点缩放": "pulse", "节拍缩放": "pulse", "beat-pulse": "pulse", "zoom-pulse": "pulse",
    "push-in": "push-in", "推近": "push-in", "推进": "push-in", "slow-push": "push-in", "zoom-in": "push-in",
    "pull-out": "pull-out", "拉远": "pull-out", "后拉": "pull-out", "zoom-out": "pull-out", "reveal": "pull-out",
    "pan-left": "pan-left", "左摇": "pan-left", "左移": "pan-left", "panleft": "pan-left",
    "pan-right": "pan-right", "右摇": "pan-right", "右移": "pan-right", "panright": "pan-right",
    "tilt-up": "tilt-up", "上摇": "tilt-up", "升镜": "tilt-up", "crane-up": "tilt-up",
    "tilt-down": "tilt-down", "下摇": "tilt-down", "降镜": "tilt-down", "crane-down": "tilt-down",
    "handheld": "handheld", "手持": "handheld", "手持感": "handheld", "shaky": "handheld", "呼吸感": "handheld",
    "orbit": "orbit", "环绕": "orbit", "旋转运镜": "orbit", "arc": "orbit",
    "static": "static", "固定": "static", "固定镜头": "static", "still": "static",
    "auto": "auto", "自动": "auto",
}
_SHOT_SIZES = {"wide", "medium", "close-up", "extreme-close", "aerial", "low-angle", "high-angle", "macro", "auto"}
_SHOT_ALIASES: dict[str, str] = {
    "wide": "wide", "远景": "wide", "大远景": "wide", "全景": "wide",
    "medium": "medium", "中景": "medium", "标准景": "medium",
    "close-up": "close-up", "closeup": "close-up", "近景": "close-up", "特写": "close-up",
    "extreme-close": "extreme-close", "大特写": "extreme-close", "细节": "extreme-close", "微距": "macro", "macro": "macro",
    "aerial": "aerial", "航拍": "aerial", "俯拍": "aerial", "鸟瞰": "aerial",
    "low-angle": "low-angle", "仰拍": "low-angle", "仰角": "low-angle",
    "high-angle": "high-angle", "俯角": "high-angle", "高机位": "high-angle",
    "auto": "auto", "自动": "auto",
}

#: 镜头内版式变体：模板提供默认，但模型/用户可按内容选 editorial/cards/grid/split/column/donut 等，避免千片一面。
_VARIANTS = {"editorial", "spotlight", "cards", "grid", "list", "stack", "split", "full", "ring", "plain", "bar", "column", "donut"}
_VARIANT_ALIASES: dict[str, str] = {
    "杂志": "editorial",
    "杂志感": "editorial",
    "聚焦": "editorial",
    "卡片": "cards",
    "网格": "grid",
    "列表": "list",
    "分栏": "split",
    "左右分栏": "split",
    "全屏": "full",
    "环形": "ring",
    "简洁": "plain",
    "柱状": "column",
    "柱状图": "column",
    "columns": "column",
    "环形图": "donut",
    "饼图": "donut",
    "pie": "donut",
}
_CHART_MODE_ALIASES: dict[str, str] = {
    "bar": "bar",
    "bars": "bar",
    "hbar": "bar",
    "column": "column",
    "columns": "column",
    "柱状": "column",
    "柱状图": "column",
    "line": "bar",
    "donut": "donut",
    "doughnut": "donut",
    "pie": "donut",
    "环形": "donut",
    "环形图": "donut",
    "饼图": "donut",
}


class VideoTemplateError(ValueError):
    """模板入参不合法：错误信息直接给模型看，便于它改参数重试。"""


def _matched_template_bases(text: str) -> list[str]:
    """按出现顺序找出文本里提到的结构种子（支持任意组合）；未命中返回空列表。"""
    low = text.lower()
    hits: list[tuple[int, str]] = []
    for tid, item in VIDEO_TEMPLATES.items():
        pos = low.find(tid.lower())
        if pos >= 0:
            hits.append((pos, tid))
        for word in item.get("match_words") or ():
            w = str(word).lower()
            if not w:
                continue
            pos = low.find(w)
            while pos >= 0:
                hits.append((pos, tid))
                pos = low.find(w, pos + len(w))
    hits.sort(key=lambda item: item[0])
    ordered: list[str] = []
    for _, tid in hits:
        if tid not in ordered:
            ordered.append(tid)
    return ordered


def _template_text_traits(text: str) -> dict[str, Any]:
    """从任意片型描述里抽取连续节奏/画幅倾向；未命中任何语义词时由视觉特征与哈希决定。"""
    raw = str(text or "").strip()
    low = raw.lower()
    seed = int(hashlib.md5(low.encode("utf-8")).hexdigest()[:8], 16)
    # 这里只识别结构/节奏形容词，不绑定具体内容类别。
    fast_words = ("快", "短", "紧凑", "快闪", "卡点", "高能", "短促", "short", "fast", "quick", "rapid", "hype")
    slow_words = ("慢", "长", "舒缓", "沉稳", "展开", "详", "慢节奏", "slow", "calm", "long", "detailed")
    fast = sum(1 for w in fast_words if w in low)
    slow = sum(1 for w in slow_words if w in low)
    dna = resolve_style_dna(raw) if raw else {}
    energy = float(dna.get("energy_score") or 0.35)
    pace = 1.06 - (energy - 0.35) * 0.38 + 0.07 * slow - 0.07 * fast
    pace += (((seed % 21) - 10) / 100.0) * 0.10
    pace = round(max(0.68, min(1.38, pace)), 3)
    aspect = _detect_aspect(low) or ("9:16" if ("竖" in low or "portrait" in low) else "16:9")
    return {"pace": pace, "aspect": aspect, "seed": seed, "fast": fast, "slow": slow}


def normalize_template(name: str | None) -> str:
    """把任意片型文本归一成结构种子 id / 种子组合 / 动态生成 id。

    预设只是可选起点：完全没见过的片型会返回 `gen:<quoted-text>`，照样能被解析和渲染。
    """
    raw = str(name or "").strip()
    if not raw:
        return ""
    key = raw.lower().replace(" ", "")
    if raw in VIDEO_TEMPLATES:
        return raw
    if key in VIDEO_TEMPLATES:
        return key
    bases = _matched_template_bases(raw)
    if len(bases) == 1:
        return bases[0]
    if len(bases) > 1:
        return "mix:" + "+".join(bases)
    return "gen:" + quote(raw, safe="")


def _template_meta(template_id: str) -> dict[str, Any]:
    """片型元数据：预设直接取表；组合按权重融合；未知文本即时生成连续特征元数据。"""
    if template_id in VIDEO_TEMPLATES:
        item = dict(VIDEO_TEMPLATES[template_id])
        item["base_ids"] = [template_id]
        return item
    if template_id.startswith("mix:"):
        raw_parts = [unquote(part) for part in template_id[4:].split("+") if part]
        bases = [part for part in raw_parts if part in VIDEO_TEMPLATES]
        if bases:
            weights = [max(0.4, 1.0 - i * 0.2) for i in range(len(bases))]
            total = sum(weights)
            primary = VIDEO_TEMPLATES[bases[0]]
            return {
                "name": " × ".join(str(VIDEO_TEMPLATES[item]["name"]) for item in bases),
                "theme": primary["theme"],
                "style": primary.get("style", "cinematic"),
                "style_prompt": primary.get("style", "cinematic"),
                "aspect": "9:16" if any(VIDEO_TEMPLATES[item].get("aspect") == "9:16" for item in bases) else primary["aspect"],
                "pace": round(sum(float(VIDEO_TEMPLATES[item].get("pace", 1.0)) * w for item, w in zip(bases, weights)) / total, 3),
                "desc": "；".join(str(VIDEO_TEMPLATES[item].get("desc") or "") for item in bases),
                "base_ids": bases,
                "preset_mix": True,
            }
        # 组合里全是未知种子：按未知文本同样走连续特征生成，绝不返回空元数据。
        raw = " + ".join(raw_parts) or template_id
        template_id = "gen:" + quote(raw, safe="")
    if template_id.startswith("gen:"):
        raw = unquote(template_id[4:])
        bases = _matched_template_bases(raw)
        traits = _template_text_traits(raw)
        if bases:
            # 文本里夹带了结构种子词：借用种子节奏/画幅作为基线，再叠加文本自身的连续偏移。
            weights = [max(0.4, 1.0 - i * 0.2) for i in range(len(bases))]
            total = sum(weights)
            primary = VIDEO_TEMPLATES[bases[0]]
            base_pace = sum(float(VIDEO_TEMPLATES[item].get("pace", 1.0)) * w for item, w in zip(bases, weights)) / total
            aspect = _detect_aspect(raw) or primary["aspect"]
            return {
                "name": raw + "（动态融合：" + " × ".join(VIDEO_TEMPLATES[item]["name"] for item in bases) + "）",
                "theme": primary["theme"],
                "style": primary.get("style", "cinematic"),
                "style_prompt": raw,
                "aspect": aspect,
                "pace": round(max(0.68, min(1.38, base_pace * 0.86 + traits["pace"] * 0.14)), 3),
                "desc": f"由任意片型描述「{raw}」即时生成，借用 {'、'.join(VIDEO_TEMPLATES[item]['name'] for item in bases)} 的结构特征，可按需继续叠加。",
                "base_ids": bases,
                "generated": True,
                "gen_signature": traits,
            }
        # 完全新片型：不报错，按文本连续特征 + 稳定哈希生成节奏/画幅/默认风格提示。
        style_dna = resolve_style_dna(raw)
        return {
            "name": raw + "（动态生成片型）",
            "theme": "",
            "style": style_dna.get("id") or "cinematic",
            "style_prompt": raw,
            "aspect": traits["aspect"],
            "pace": traits["pace"],
            "desc": f"由任意片型描述「{raw}」即时生成：节奏系数 {traits['pace']:.2f}，默认画幅 {traits['aspect']}；未命中任何内置预设，仍可完整渲染。",
            "base_ids": [],
            "generated": True,
            "gen_signature": traits,
        }
    return {
        "name": template_id + "（动态生成片型）",
        "theme": "",
        "style": resolve_style_dna(template_id).get("id") or "cinematic",
        "style_prompt": template_id,
        "aspect": _template_text_traits(template_id)["aspect"],
        "pace": _template_text_traits(template_id)["pace"],
        "desc": "由任意片型描述即时生成，未命中任何内置预设，仍可完整渲染。",
        "base_ids": [],
        "generated": True,
    }


def template_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": key,
            "name": item["name"],
            "aspect": item["aspect"],
            "theme": item["theme"],
            "style": item.get("style", "cinematic"),
            "desc": item["desc"],
        }
        for key, item in VIDEO_TEMPLATES.items()
    ]


def style_catalog() -> list[dict[str, Any]]:
    """目录只展示示例锚点；resolve_style_dna 接受任意描述、组合词和未知词。"""
    out: list[dict[str, Any]] = []
    for key, label in _STYLE_LABELS:
        dna = resolve_style_dna(label)
        out.append({
            "id": str(dna.get("id") or key),
            "example_id": key,
            "name": str(dna.get("name") or label),
            "theme": str(dna.get("theme") or "动态调色"),
            "font": str(dna.get("font") or "sans"),
            "desc": str(dna.get("desc") or ""),
        })
    return out


def _split_style_terms(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"[+＋×*\/／,，、|｜&＆\s]+", text) if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def _term_cues(term: str) -> tuple[list[dict[str, Any]], list[str]]:
    """返回该词命中的特征原子与修饰词标签；两者可同时命中并可任意叠加。"""
    low = term.lower()
    cues = [cue for cue in _STYLE_CUES if any(word.lower() in low for word in cue["words"])]
    modifiers: list[str] = []
    for words, _deltas, label in _MODIFIER_CUES:
        if any(word.lower() in low for word in words):
            modifiers.append(label)
    return cues, modifiers


def _unknown_term_tokens(term: str) -> dict[str, float]:
    """没见过的词不是回退到固定风格，而是用稳定哈希投射出一组低幅连续特征。"""
    digest = hashlib.md5(term.lower().encode("utf-8")).hexdigest()
    nums = [int(digest[i:i + 2], 16) / 255.0 for i in range(0, 30, 2)]
    vec = dict(_STYLE_BASE_TOKENS)
    vec["grain"] += 0.04 + 0.16 * nums[0]
    vec["vignette"] += 0.04 + 0.20 * nums[1]
    vec["leak"] += 0.12 * nums[2]
    vec["halftone"] += 0.18 * nums[3] if nums[3] > 0.72 else 0.02 * nums[3]
    vec["paper"] += 0.18 * nums[4] if nums[4] > 0.74 else 0.0
    vec["neon"] += 0.20 * nums[5] if nums[5] > 0.68 else 0.02 * nums[5]
    vec["sepia"] += 0.20 * nums[6] if nums[6] > 0.62 else 0.02 * nums[6]
    vec["soft"] += 0.18 * nums[7]
    vec["scanlines"] += 0.14 * nums[8] if nums[8] > 0.8 else 0.0
    vec["flicker"] += 0.06 * nums[9] if nums[9] > 0.85 else 0.0
    vec["type_led"] += 0.35 * nums[10]
    vec["darkness"] += 0.25 * nums[11]
    vec["letterbox"] += 0.75 if nums[12] > 0.82 else 0.0
    vec["pixel"] += 0.90 if nums[13] > 0.90 else 0.0
    return vec


def _cue_vector(cue: dict[str, Any]) -> dict[str, float]:
    vec = dict(_STYLE_BASE_TOKENS)
    for key, value in cue.get("deltas", {}).items():
        vec[key] = float(vec.get(key, 0.0)) + float(value)
    return vec


def _clamp_tokens(vec: dict[str, float]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in STYLE_TOKEN_KEYS:
        value = float(vec.get(key, _STYLE_BASE_TOKENS[key]))
        value = max(0.0, min(1.0, value))
        if key in _STYLE_BOOL_KEYS:
            # 融合时强特征不应因为与弱特征平均而完全消失：像素/宽银幕保留较低触发阈值。
            threshold = 0.25 if key == "pixel" else 0.30
            out[key] = bool(value >= threshold)
        else:
            out[key] = round(value, 3)
    return out


def _hsl_hex(h: float, s: float, l: float) -> str:
    import colorsys

    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return "#{:02X}{:02X}{:02X}".format(int(r * 255), int(g * 255), int(b * 255))


def _palette_from_tokens(tokens: dict[str, Any], seed_text: str) -> dict[str, Any]:
    """由连续特征即时推导调色板，不依赖固定主题表。"""
    seed = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    paper = float(tokens.get("paper") or 0)
    neon = float(tokens.get("neon") or 0)
    sepia = float(tokens.get("sepia") or 0)
    soft = float(tokens.get("soft") or 0)
    halftone = float(tokens.get("halftone") or 0)
    darkness = float(tokens.get("darkness") or 0)
    pixel = bool(tokens.get("pixel"))
    dark = darkness >= 0.5 or (neon >= 0.27 and soft < 0.14)
    base_hue = ((seed % 360) / 360.0)
    # 特征轻推色相：纸感/暖褐往暖色拉，霓虹往青蓝/品红拉，柔光降低饱和。
    hue = (base_hue + 0.42 * paper + 0.16 * sepia - 0.26 * neon + 0.08 * soft) % 1.0
    if paper > 0.2:
        hue = (0.055 + 0.04 * (seed % 5) / 5.0 + 0.05 * sepia) % 1.0
    elif neon > 0.2:
        hue = (0.53 + 0.28 * ((seed % 7) / 7.0) + 0.10 * halftone) % 1.0
    sat = max(0.16, min(0.86, 0.26 + 0.42 * neon + 0.20 * halftone + 0.16 * sepia + (0.18 if pixel else 0.0)))
    accent_hue = ((0.992 + 0.018 * ((seed % 5) / 5.0)) % 1.0) if paper > 0.2 else hue
    accent_l = 0.46 if dark else 0.42
    if dark:
        bg_l = max(0.055, 0.10 - 0.03 * soft + 0.02 * paper)
        bg = _hsl_hex(hue, max(0.14, sat * 0.55), bg_l)
        bg2 = _hsl_hex((hue + 0.03) % 1.0, max(0.12, sat * 0.50), bg_l + 0.055)
        card = _hsl_hex(hue, max(0.10, sat * 0.35), bg_l + 0.075)
        line = _hsl_hex(hue, max(0.10, sat * 0.32), bg_l + 0.16)
        fg = _hsl_hex((hue + 0.10) % 1.0, 0.10, 0.94)
        muted = _hsl_hex((hue + 0.08) % 1.0, 0.12, 0.68)
        accent = _hsl_hex(accent_hue, min(0.92, sat + 0.12), accent_l)
        accent2 = _hsl_hex((hue + 0.36) % 1.0, min(0.80, sat + 0.06), 0.58)
    else:
        bg_l = min(0.975, 0.955 - 0.03 * paper + 0.01 * soft)
        bg = _hsl_hex(hue, max(0.10, sat * 0.35), bg_l)
        bg2 = _hsl_hex(hue, max(0.12, sat * 0.42), bg_l - 0.04)
        card = _hsl_hex(hue, max(0.10, sat * 0.30), 0.985)
        line = _hsl_hex(hue, max(0.12, sat * 0.38), 0.80)
        fg = _hsl_hex(hue, 0.18, 0.13)
        muted = _hsl_hex(hue, 0.14, 0.42)
        accent = _hsl_hex(accent_hue, min(0.84, sat + 0.18), accent_l)
        accent2 = _hsl_hex((hue + 0.34) % 1.0, min(0.72, sat + 0.12), 0.40)
    return {
        "bg": bg, "bg2": bg2, "fg": fg, "muted": muted,
        "accent": accent, "accent2": accent2, "card": card, "line": line, "dark": dark,
    }


def _describe_tokens(tokens: dict[str, Any], font: str, palette: dict[str, Any]) -> str:
    traits: list[str] = []
    thresholds = (
        ("grain", 0.12, "颗粒"), ("vignette", 0.20, "暗角"), ("leak", 0.10, "漏光"),
        ("halftone", 0.12, "网点"), ("scanlines", 0.12, "扫描线"), ("paper", 0.12, "纸感"),
        ("neon", 0.12, "霓虹"), ("sepia", 0.16, "暖褐"), ("soft", 0.13, "柔光"),
        ("flicker", 0.08, "闪烁"), ("type_led", 0.45, "信息排版"),
    )
    for key, threshold, label in thresholds:
        if float(tokens.get(key) or 0) >= threshold:
            traits.append(f"{label}{float(tokens.get(key) or 0):.2f}")
    if tokens.get("pixel"):
        traits.append("像素块")
    if tokens.get("letterbox"):
        traits.append("宽银幕")
    if not traits:
        traits.append("低装饰干净基底")
    mode = "暗色" if palette.get("dark") else "亮色"
    return f"连续特征即时合成（{mode}，字体 {font}，主色 {palette.get('accent')}）：" + "、".join(traits)


def _style_energy_from_tokens(tokens: dict[str, Any], font: str) -> float:
    """风格能量从连续特征推导，任意组合/未知词都适用。"""
    hint = (
        0.17
        + 0.18 * float(tokens.get("grain") or 0)
        + 0.10 * float(tokens.get("vignette") or 0)
        + 0.20 * float(tokens.get("leak") or 0)
        + 1.35 * float(tokens.get("halftone") or 0)
        + 0.55 * float(tokens.get("scanlines") or 0)
        + 0.55 * float(tokens.get("neon") or 0)
        + 0.50 * float(tokens.get("flicker") or 0)
        + 0.30 * float(tokens.get("soft") or 0)
        - 0.10 * float(tokens.get("type_led") or 0)
    )
    if tokens.get("pixel"):
        hint += 0.30
    if font in ("heavy", "rounded"):
        hint += 0.12
    if tokens.get("letterbox"):
        hint -= 0.04
    return round(max(0.05, min(0.98, hint)), 3)


def resolve_style_dna(raw: str | None) -> dict[str, Any]:
    """把任意风格描述解析成连续特征 DNA（不设白名单）。

    - `电影感+像素`：两个特征原子加权融合；
    - `古风 冷调 胶片颗粒`：古风/胶片原子叠加冷调、颗粒修饰；
    - 完全不认识的词：用稳定哈希生成连续特征，仍返回可渲染 DNA，不返回空。
    """
    text = str(raw or "").strip()
    if not text:
        return {}
    terms = _split_style_terms(text)
    base_terms: list[str] = []
    modifier_labels: list[str] = []
    base_vectors: list[tuple[dict[str, float], float, dict[str, float], list[str], bool]] = []
    canonical_ids: list[str] = []
    font_votes: dict[str, float] = {}

    for index, term in enumerate(terms):
        anchor_key = _STYLE_ANCHOR_TERMS.get(term)
        if anchor_key:
            # 目录里的锚点名是整词语义（如「像素复古」只代表像素，「儿童绘本动画」只代表儿童绘本），
            # 不做子串拆分；用户自己写的自由组合文本仍走下方逐原子叠加。
            cues = [cue for cue in _STYLE_CUES if cue.get("canonical") == anchor_key][:1]
            mods: list[str] = []
            if not cues:
                cues, mods = _term_cues(term)
        else:
            cues, mods = _term_cues(term)
        # 防止「暖调」这类纯修饰词被当成独立基底；若同时命中原子（如「极简」）则两者都保留。
        modifier_labels.extend(label for label in mods if label not in modifier_labels)
        if not cues:
            if mods:
                continue
            # 未命中任何特征词：仍然作为基底，由哈希生成连续特征。
            base_terms.append(term)
            weight = max(0.45, 1.0 - index * 0.16)
            base_vectors.append((_unknown_term_tokens(term), weight, {}, [], True))
            continue
        base_terms.append(term)
        weight = max(0.45, 1.0 - index * 0.16)
        # 该词内多个原子取平均后作为这个词的向量（避免一个长句里同义词重复叠加到爆表）。
        vec: dict[str, float] = {}
        fonts: dict[str, float] = {}
        for key in STYLE_TOKEN_KEYS:
            vals = [float(_cue_vector(cue).get(key, _STYLE_BASE_TOKENS[key])) for cue in cues]
            vec[key] = sum(vals) / len(vals)
        for cue in cues:
            canonical = str(cue.get("canonical") or "")
            if canonical and canonical not in canonical_ids:
                canonical_ids.append(canonical)
            for fname, fscore in (cue.get("fonts") or {}).items():
                fonts[fname] = fonts.get(fname, 0.0) + float(fscore)
        base_vectors.append((vec, weight, fonts, [str(cue.get("label") or "") for cue in cues], False))

    # 合并所有基底向量
    acc = dict(_STYLE_BASE_TOKENS)
    total_weight = sum(weight for _, weight, _, _, _ in base_vectors)
    if base_vectors and total_weight > 0:
        for key in STYLE_TOKEN_KEYS:
            acc[key] = sum(float(vec.get(key, _STYLE_BASE_TOKENS[key])) * weight for vec, weight, _, _, _ in base_vectors) / total_weight
        for vec, weight, fonts, labels, unknown in base_vectors:
            for fname, fscore in fonts.items():
                font_votes[fname] = font_votes.get(fname, 0.0) + fscore * weight / total_weight
    else:
        # 只有修饰词（如「暖调 柔光」）：从中性基底出发叠加，不借用任何固定风格。
        acc = dict(_STYLE_BASE_TOKENS)

    # 修饰词按全句扫描叠加（可多处出现，不重复叠加同一标签）
    # 若修饰词本身同时是视觉原子的核心词（如「像素」「胶片」「极简」），它已经进入
    # 基底 token，不再重复列作修饰词标签，避免名称里出现「像素 · 像素」重复。
    base_cue_words = {str(word).lower() for cue in _STYLE_CUES for word in cue["words"]}
    mod_seen: set[str] = set()
    for words, changes, label in _MODIFIER_CUES:
        low = text.lower()
        if label in mod_seen:
            continue
        matched_words = [str(word) for word in words if str(word).lower() in low]
        non_base_words = [word for word in matched_words if word.lower() not in base_cue_words]
        if matched_words and (non_base_words or label not in base_cue_words):
            mod_seen.add(label)
            if label not in modifier_labels:
                modifier_labels.append(label)
            for key, value in changes.items():
                acc[key] = float(acc.get(key, 0.0)) + float(value)
    # 上面已经算过 per-term modifiers 列表，清掉其中与已跳过修饰重复的项
    modifier_labels = [label for label in dict.fromkeys(modifier_labels) if label in mod_seen]

    tokens = _clamp_tokens(acc)
    # 字体：特征投票 + 皮肤补充投票
    votes: dict[str, float] = dict(font_votes)
    votes["sans"] = votes.get("sans", 0.0) + 0.12
    if float(tokens.get("pixel") or 0) or float(tokens.get("scanlines") or 0) > 0.34:
        votes["mono"] = votes.get("mono", 0.0) + 0.8
    if float(tokens.get("paper") or 0) > 0.18 or float(tokens.get("sepia") or 0) > 0.26:
        votes["serif"] = votes.get("serif", 0.0) + 0.5
    if float(tokens.get("halftone") or 0) > 0.18:
        votes["heavy"] = votes.get("heavy", 0.0) + 0.7
    if float(tokens.get("soft") or 0) > 0.18 and "heavy" not in votes:
        votes["rounded"] = votes.get("rounded", 0.0) + 0.45
    if float(tokens.get("neon") or 0) > 0.26:
        votes["mono"] = votes.get("mono", 0.0) + 0.35
    font_order = ("sans", "serif", "kai", "mono", "heavy", "rounded")
    font = max(votes.items(), key=lambda item: (item[1], -font_order.index(item[0]) if item[0] in font_order else 0))[0] if votes else "sans"

    seed_text = "|".join(base_terms) + "|" + "|".join(sorted(mod_seen))
    palette = _palette_from_tokens(tokens, seed_text or text)
    if palette["dark"]:
        tokens["darkness"] = max(float(tokens.get("darkness") or 0), 0.55)
    hue = int(palette["accent"][1:3], 16) / 255.0
    theme_label = ("暖红" if hue < 0.12 or hue > 0.9 else "金橙" if hue < 0.22 else "黄绿" if hue < 0.40 else "青绿" if hue < 0.52 else "冷蓝" if hue < 0.72 else "紫罗兰" if hue < 0.88 else "玫红")
    theme_label = ("暗夜 · " if palette["dark"] else "明亮 · ") + theme_label + "调"

    # id：命中的兼容锚点 id；多个即 mix；未知/纯修饰词生成 gen 稳定 id
    if canonical_ids:
        unique_ids = list(dict.fromkeys(canonical_ids))
        atom_id = unique_ids[0] if len(unique_ids) == 1 else "mix:" + "+".join(unique_ids)
        label_lookup = dict(_STYLE_LABELS)
        base_name = " × ".join(label_lookup.get(cid, cid) for cid in unique_ids)
        primary_id = unique_ids[0]
    else:
        digest = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
        slug = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "-", text).strip("-")[:16] or "custom"
        atom_id = f"gen:{slug}-{digest}"
        base_name = "自定义融合：" + " × ".join(base_terms or modifier_labels or [text[:16]])
        primary_id = atom_id
    name = base_name + ((" · " + " / ".join(modifier_labels[:4])) if modifier_labels else "")
    desc = _describe_tokens(tokens, font, palette)
    if base_terms:
        desc += "；基底输入=" + "、".join(base_terms[:6])
    if modifier_labels:
        desc += "；修饰=" + "、".join(modifier_labels[:6])
    if any(is_unknown for _, _, _, _, is_unknown in base_vectors):
        desc += "；包含未知词，已由哈希投射为连续特征"
    energy = _style_energy_from_tokens(tokens, font)
    return {
        "id": atom_id,
        "name": name,
        "desc": desc,
        "theme": theme_label,
        "font": font,
        "base_id": primary_id,
        "base_ids": list(dict.fromkeys(canonical_ids)) if canonical_ids else [],
        "base_atoms": list(dict.fromkeys(canonical_ids)) if canonical_ids else [primary_id],
        "base_terms": list(base_terms),
        "weights": [round(weight / total_weight, 3) for _, weight, _, _, _ in base_vectors] if total_weight > 0 else [],
        "modifiers": list(dict.fromkeys(modifier_labels)),
        "tokens": tokens,
        "palette": palette,
        "energy_score": energy,
        "unknown_terms": [term for term, item in zip(base_terms, [b for b in base_vectors if b[4]])] if base_vectors else [],
        "generated": not bool(canonical_ids),
    }


def resolve_video_style(raw: str | None) -> str:
    """任意非空风格文本都能解析成非空 id；未知输入走 gen id，不再返回空串。"""
    dna = resolve_style_dna(raw)
    return str(dna.get("id") or "") if dna else ""


def _spec_dict(spec: Any) -> dict[str, Any]:
    if isinstance(spec, dict):
        return spec
    if isinstance(spec, str) and spec.strip():
        try:
            parsed = json.loads(spec)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _declared_style_text(raw: dict[str, Any]) -> str:
    parts = [
        str(raw.get(key) or "").strip()
        for key in ("style", "visual_style", "visual", "look", "mood", "tone", "design_style")
    ]
    return " ".join(part for part in parts if part)


def _detect_aspect(raw: str | None) -> str:
    text = str(raw or "").strip().lower().replace(" ", "")
    if text in _ASPECTS:
        return _ASPECTS[text][0]
    if any(token in text for token in ("9:16", "竖屏", "竖版", "竖构图", "vertical", "portrait", "1080x1920", "2160x3840")):
        return "9:16"
    if any(token in text for token in ("16:9", "横屏", "横版", "横构图", "landscape", "1920x1080", "宽屏")):
        return "16:9"
    if any(token in text for token in ("1:1", "方形", "square", "1080x1080")):
        return "1:1"
    return ""


def preflight_defaults(template: str | None, spec: Any) -> dict[str, Any]:
    """检查视频的关键创作方向是否由用户/调用方明确给出。

    片型(template)、视觉风格(style)、画幅(aspect) 任一缺失时返回结构化追问信息；
    调用方只有拿到用户明确同意（allow_defaults=True）或补齐字段后才应继续渲染。
    """
    raw = _spec_dict(spec)
    template_id = normalize_template(template)
    style_id = resolve_video_style(_declared_style_text(raw))
    aspect = _detect_aspect(str(raw.get("aspect") or raw.get("ratio") or ""))
    missing: list[str] = []
    if not template_id:
        missing.append("template")
    if not style_id:
        missing.append("style")
    if not aspect:
        missing.append("aspect")
    if not missing:
        return {"missing": [], "template": template_id, "style": style_id, "aspect": aspect}

    default_template = template_id or DEFAULT_TEMPLATE
    tpl = _template_meta(default_template)
    default_style = str(tpl.get("style_prompt") or tpl.get("style") or "cinematic")
    style_info = resolve_style_dna(default_style) or resolve_style_dna("cinematic")
    default_aspect = aspect or str(tpl["aspect"])
    parts: list[str] = []
    if "template" in missing:
        parts.append(f"片型未定（建议 {default_template}·{tpl['name']}）")
    if "style" in missing:
        parts.append(f"视觉风格未定（建议 {style_info.get('name') or default_style}）")
    if "aspect" in missing:
        parts.append(f"画幅未定（建议 {default_aspect}）")
    first_style = _STYLE_LABELS[0][1] if _STYLE_LABELS else "写实"
    second_style = _STYLE_LABELS[1][1] if len(_STYLE_LABELS) > 1 else first_style
    modifier_names = [label for _, _, label in _MODIFIER_CUES[:3]] or ["暖调"]
    combo_a = f"{first_style}+{second_style} {modifier_names[0]}"
    combo_b = f"{_STYLE_LABELS[-1][1]}+{_STYLE_LABELS[-2][1]}" if len(_STYLE_LABELS) > 2 else f"{second_style}+自定义词"
    question = (
        "这支视频的创作方向还没明确：" + "；".join(parts)
        + f"。要按这组建议来做吗？也可以直接描述任意风格或组合，如「{combo_a}」「{combo_b}」，或指定画幅 9:16 / 16:9 / 1:1。"
        + "另外声音方案想怎么做：要人声旁白、背景音乐，还是保持无声/现场声？（声音和画面是一起设计的）"
    )
    return {
        "missing": missing,
        "template": template_id,
        "style": style_id,
        "aspect": aspect,
        "defaults": {
            "template": default_template,
            "template_name": tpl.get("name") or default_template,
            "style": default_style,
            "style_name": style_info.get("name") or default_style,
            "aspect": default_aspect,
            "theme": style_info.get("theme") if "style" in missing else (resolve_style_dna(style_id) or style_info).get("theme"),
        },
        "question": question,
        "options": {
            "templates": [
                {"id": key, "name": item["name"]} for key, item in VIDEO_TEMPLATES.items()
            ],
            "styles": style_catalog(),
            "aspects": [
                {"value": "16:9", "label": "横屏 16:9（1920×1080）"},
                {"value": "9:16", "label": "竖屏 9:16（1080×1920）"},
                {"value": "1:1", "label": "方形 1:1（1080×1080）"},
            ],
        },
    }


def _strip_markdown_spec(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("**", "").replace("__", "").replace("`", "")
    if isinstance(value, list):
        return [_strip_markdown_spec(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_strip_markdown_spec(item) for item in value)
    if isinstance(value, dict):
        return {key: _strip_markdown_spec(item) for key, item in value.items()}
    return value


def _clip_text(value: Any, limit: int = 180) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _clip_list(values: Any, *, limit: int = 6, char_limit: int = 160) -> list[str]:
    if isinstance(values, str):
        values = [line.strip(" -•·\t") for line in values.splitlines() if line.strip()]
    if not isinstance(values, list):
        return []
    result: list[str] = []
    for item in values:
        if isinstance(item, dict):
            text = item.get("text") or item.get("label") or item.get("title") or ""
            desc = item.get("desc") or item.get("description") or ""
            if text and desc and str(desc) not in str(text):
                text = f"{text}：{desc}"
        else:
            text = str(item or "")
        text = _clip_text(text, char_limit)
        if text:
            result.append(text)
        if len(result) >= limit:
            break
    return result


def _split_time_title(text: str) -> dict[str, str]:
    for sep in ("｜", "|", "：", ": ", " - ", "—"):
        if sep in text:
            head, tail = text.split(sep, 1)
            if head.strip() and tail.strip() and len(head.strip()) <= 16:
                return {"time": head.strip(), "title": tail.strip(), "desc": ""}
    return {"time": "", "title": text.strip(), "desc": ""}


def _normalize_items(raw: Any, *, limit: int = 6) -> list[dict[str, Any]]:
    if isinstance(raw, str):
        raw = [line.strip(" -•·\t") for line in raw.splitlines() if line.strip()]
    if not isinstance(raw, list):
        return []
    items: list[dict[str, Any]] = []
    for entry in raw:
        if isinstance(entry, dict):
            item = {
                "label": _clip_text(entry.get("label") or entry.get("name") or entry.get("title") or "", 48),
                "value": entry.get("value") if entry.get("value") is not None else entry.get("stat", ""),
                "text": _clip_text(entry.get("text") or entry.get("desc") or "", 120),
                "time": _clip_text(entry.get("time") or entry.get("date") or "", 24),
                "title": _clip_text(entry.get("title") or "", 60),
                "desc": _clip_text(entry.get("desc") or entry.get("description") or entry.get("text") or "", 140),
            }
            if isinstance(item["value"], (int, float)):
                item["value"] = f"{item['value']:,}" if float(item["value"]).is_integer() else str(item["value"])
            else:
                item["value"] = _clip_text(item["value"], 32)
            if item["label"] or item["title"] or item["text"] or item["value"] != "":
                items.append(item)
        else:
            text = _clip_text(entry, 120)
            if not text:
                continue
            split = _split_time_title(text)
            items.append({"label": text, "value": "", "text": "", **split})
        if len(items) >= limit:
            break
    return items


def _normalize_scene(raw: Any, *, index: int) -> dict[str, Any] | None:
    if isinstance(raw, str):
        raw = {"type": "point", "title": raw}
    if not isinstance(raw, dict):
        return None
    raw_type = str(raw.get("type") or raw.get("kind") or raw.get("layout") or "point").strip()
    kind = _SCENE_ALIASES.get(raw_type.lower(), "") or _SCENE_ALIASES.get(raw_type, "point")
    asset = str(raw.get("asset") or raw.get("image") or raw.get("video") or "").strip()
    suffix = Path(asset).suffix.lower() if asset else ""
    if kind == "image" and suffix in _VIDEO_EXT:
        kind = "video"
    if kind == "point" and suffix in _VIDEO_EXT and not raw.get("bullets"):
        kind = "video"
    if kind == "point" and suffix in _IMAGE_EXT and not raw.get("bullets"):
        kind = "image"

    scene: dict[str, Any] = {
        "type": kind,
        "title": _clip_text(raw.get("title") or raw.get("heading") or "", 80),
        "subtitle": _clip_text(raw.get("subtitle") or raw.get("sub") or raw.get("caption") or "", 160),
        "eyebrow": _clip_text(raw.get("eyebrow") or raw.get("kicker") or "", 32),
    }
    raw_variant = str(
        raw.get("variant")
        or raw.get("style")
        or raw.get("design")
        or (raw.get("layout") if raw.get("type") or raw.get("kind") else "")
        or ""
    ).strip().lower()
    variant = _VARIANT_ALIASES.get(raw_variant, raw_variant if raw_variant in _VARIANTS else "")
    if variant:
        scene["variant"] = variant
    raw_transition = str(raw.get("transition") or raw.get("cut") or "").strip().lower()
    transition = _TRANSITION_ALIASES.get(raw_transition, raw_transition if raw_transition in _KEY_TRANSITIONS else "")
    if transition and transition != "auto":
        scene["transition"] = transition
    raw_camera = str(raw.get("camera") or raw.get("camera_move") or raw.get("move") or raw.get("motion") or raw.get("运镜") or "").strip().lower()
    camera = _CAMERA_ALIASES.get(raw_camera, raw_camera if raw_camera in _CAMERA_MOVES else "")
    if camera and camera != "auto":
        scene["camera"] = camera
    raw_shot = str(raw.get("shot") or raw.get("shot_size") or raw.get("framing") or raw.get("景别") or "").strip().lower()
    shot = _SHOT_ALIASES.get(raw_shot, raw_shot if raw_shot in _SHOT_SIZES else "")
    if shot and shot != "auto":
        scene["shot"] = shot
    if raw.get("duration") is not None:
        try:
            duration = float(raw.get("duration"))
            # 1.0–15s 都算模型的显式节奏意图（快剪短片里封面/片尾常写 1.0–1.4s）；
            # 旧下限 1.5 会把这些短镜头静默丢弃并按模板默认 3s+ 放大，导致 6–8s 的 brief 被拉到 9–13s。
            if 1.0 <= duration <= 15:
                scene["duration"] = round(duration, 2)
        except (TypeError, ValueError):
            pass

    bullets = _clip_list(raw.get("bullets") or raw.get("points") or raw.get("items") if kind == "point" else raw.get("bullets"), limit=6)
    if kind == "point":
        if not scene["title"] and bullets:
            scene["title"] = bullets.pop(0)
        if bullets:
            scene["bullets"] = bullets
    elif kind == "cover":
        if asset:
            scene["asset"] = asset
        if not scene["title"]:
            scene["title"] = _clip_text(raw.get("quote") or "", 80)
    elif kind == "stat":
        scene["stat"] = _clip_text(raw.get("stat") or raw.get("value") or raw.get("number") or "", 24)
        scene["label"] = _clip_text(raw.get("label") or raw.get("desc") or "", 120)
        extra = _normalize_items(raw.get("items") or raw.get("stats") or [], limit=4)
        if extra:
            scene["items"] = extra
        if not scene["stat"] and extra:
            scene["stat"] = str(extra[0].get("value") or "")
    elif kind == "chart":
        raw_chart = raw.get("chart")
        items = _normalize_items(raw.get("items") or raw.get("data") or (raw_chart if not isinstance(raw_chart, str) else []), limit=6)
        if not items:
            return None
        scene["items"] = items
        chart_mode = str(
            raw.get("chart_type")
            or raw.get("chart_style")
            or (raw_chart if isinstance(raw_chart, str) else "")
            or (raw.get("variant") if str(raw.get("variant") or "").lower() in {"column", "donut", "bar"} else "")
            or ""
        ).strip().lower()
        if chart_mode:
            scene["chart_type"] = _CHART_MODE_ALIASES.get(chart_mode, chart_mode)
        footnote = _clip_text(raw.get("footnote") or raw.get("source") or "", 80)
        if footnote:
            scene["footnote"] = footnote
    elif kind == "compare":
        left = raw.get("left") or raw.get("before") or {}
        right = raw.get("right") or raw.get("after") or {}
        if isinstance(left, list):
            left = {"title": "左侧", "items": left}
        if isinstance(right, list):
            right = {"title": "右侧", "items": right}
        left_list = _clip_list(left.get("items") or left.get("bullets") if isinstance(left, dict) else [], limit=4, char_limit=90)
        right_list = _clip_list(right.get("items") or right.get("bullets") if isinstance(right, dict) else [], limit=4, char_limit=90)
        if not left_list and not right_list and raw.get("items"):
            flat = _clip_list(raw.get("items"), limit=6, char_limit=90)
            half = (len(flat) + 1) // 2
            left_list, right_list = flat[:half], flat[half:]
        if not left_list and not right_list:
            return None
        scene["left"] = {
            "title": _clip_text((left or {}).get("title") if isinstance(left, dict) else "", 24) or "左侧",
            "items": left_list or ["—"],
        }
        scene["right"] = {
            "title": _clip_text((right or {}).get("title") if isinstance(right, dict) else "", 24) or "右侧",
            "items": right_list or ["—"],
        }
    elif kind == "timeline":
        items = _normalize_items(raw.get("items") or raw.get("steps") or raw.get("milestones"), limit=5)
        if len(items) < 2:
            return None
        scene["items"] = items
    elif kind == "chapter":
        if not scene["title"]:
            return None
        num = raw.get("number") or raw.get("index") or ""
        if num:
            scene["number"] = _clip_text(num, 6)
    elif kind == "statement":
        if not scene["title"]:
            scene["title"] = _clip_text(raw.get("text") or raw.get("quote") or "", 120)
        if not scene["title"]:
            return None
        bullets = _clip_list(raw.get("bullets") or raw.get("points") or [], limit=4, char_limit=70)
        if bullets:
            scene["bullets"] = bullets
    elif kind == "plot":
        raw_plot = raw.get("plot") if isinstance(raw.get("plot"), dict) else {}
        source = {**raw, **raw_plot}
        plot_kind = str(source.get("plot_kind") or source.get("fn") or source.get("kind") or "curve").strip().lower()
        raw_series = source.get("series") or source.get("curves") or source.get("zetas") or []
        if isinstance(raw_series, (int, float, str)):
            raw_series = [raw_series]
        series: list[dict[str, Any]] = []
        if isinstance(raw_series, list):
            for entry in raw_series[:6]:
                if isinstance(entry, (int, float, str)):
                    try:
                        z = float(entry)
                    except (TypeError, ValueError):
                        continue
                    series.append({"zeta": z, "label": f"ζ={z:g}"})
                elif isinstance(entry, dict):
                    item: dict[str, Any] = {}
                    if entry.get("zeta") not in (None, ""):
                        try:
                            z = float(entry.get("zeta"))
                            item["zeta"] = z
                            item["label"] = _clip_text(entry.get("label") or f"ζ={z:g}", 30)
                        except (TypeError, ValueError):
                            pass
                    elif isinstance(entry.get("points"), list) and len(entry.get("points") or []) > 1:
                        pts = []
                        for pair in entry.get("points")[:200]:
                            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                                try:
                                    pts.append([float(pair[0]), float(pair[1])])
                                except (TypeError, ValueError):
                                    continue
                        if len(pts) > 1:
                            item["points"] = pts
                            item["label"] = _clip_text(entry.get("label") or entry.get("name") or f"曲线 {len(series) + 1}", 30)
                    if item:
                        series.append(item)
        if not series:
            return None
        scene["plot"] = {
            "kind": plot_kind or "curve",
            "series": series,
            "x_max": float(source.get("x_max") or 20),
            "x_label": _clip_text(source.get("x_label") or "x", 24),
            "y_label": _clip_text(source.get("y_label") or "y", 24),
            "note": _clip_text(source.get("note") or source.get("footnote") or "", 80),
        }
        if not scene["title"]:
            scene["title"] = _clip_text(source.get("plot_title") or "曲线图", 40)
        bullets = _clip_list(raw.get("bullets") or raw.get("points") or raw.get("insights") or [], limit=4, char_limit=70)
        if bullets:
            scene["bullets"] = bullets
    elif kind == "quote":
        scene["quote"] = _clip_text(raw.get("quote") or raw.get("text") or raw.get("title") or "", 220)
        scene["author"] = _clip_text(raw.get("author") or raw.get("source") or raw.get("subtitle") or "", 50)
        if not scene["quote"]:
            return None
    elif kind in ("image", "video"):
        if asset:
            scene["asset"] = asset
        if not scene["title"]:
            scene["title"] = _clip_text(raw.get("caption") or "", 80)
        chips = _clip_list(raw.get("bullets") or raw.get("chips") or [], limit=4, char_limit=40)
        if chips:
            scene["bullets"] = chips
    elif kind == "outro":
        if not scene["title"]:
            return None
        cta = _clip_text(raw.get("cta") or raw.get("action") or "", 40)
        if cta:
            scene["cta"] = cta
    elif kind == "montage":
        raw_clips = raw.get("clips") or raw.get("shots") or raw.get("segments") or raw.get("items") or []
        if isinstance(raw_clips, str):
            raw_clips = [line.strip() for line in raw_clips.splitlines() if line.strip()]
        clips: list[dict[str, str]] = []
        if isinstance(raw_clips, list):
            for entry in raw_clips[:6]:
                if isinstance(entry, dict):
                    clip_asset = str(entry.get("asset") or entry.get("image") or entry.get("video") or entry.get("src") or "").strip()
                    clip_title = _clip_text(entry.get("title") or entry.get("label") or "", 40)
                    clip_caption = _clip_text(entry.get("caption") or entry.get("subtitle") or entry.get("desc") or "", 80)
                    clip_cut = str(entry.get("transition") or entry.get("cut") or "").strip().lower()
                    clip_transition = _TRANSITION_ALIASES.get(clip_cut, clip_cut if clip_cut in _KEY_TRANSITIONS else "")
                else:
                    text = _clip_text(entry, 80)
                    clip_asset = text if Path(text).suffix.lower() in (_VIDEO_EXT | _IMAGE_EXT) else ""
                    clip_title = "" if clip_asset else text
                    clip_caption = ""
                    clip_transition = ""
                clip: dict[str, str] = {}
                if clip_asset:
                    clip["asset"] = clip_asset
                if clip_title:
                    clip["title"] = clip_title
                if clip_caption:
                    clip["caption"] = clip_caption
                if clip_transition and clip_transition != "auto":
                    clip["transition"] = clip_transition
                if clip_asset or clip_title or clip_caption:
                    clips.append(clip)
        if not clips:
            return None
        scene["clips"] = clips
        scene["notes"] = _clip_list(raw.get("bullets") or raw.get("chips") or [], limit=4, char_limit=40)
        if not scene["notes"]:
            scene.pop("notes", None)
    elif kind == "split":
        def _panel(value: Any, fallback_title: str) -> dict[str, str]:
            if isinstance(value, dict):
                panel_asset = str(value.get("asset") or value.get("image") or value.get("video") or "").strip()
                panel_title = _clip_text(value.get("title") or value.get("label") or value.get("stat") or "", 28) or fallback_title
                panel_caption = _clip_text(value.get("caption") or value.get("subtitle") or value.get("desc") or "", 90)
            else:
                panel_asset = str(value or "").strip()
                if Path(panel_asset).suffix.lower() in (_VIDEO_EXT | _IMAGE_EXT):
                    panel_title, panel_caption = fallback_title, ""
                else:
                    panel_title, panel_caption = _clip_text(panel_asset, 28) or fallback_title, ""
                    panel_asset = ""
            panel: dict[str, str] = {"title": panel_title}
            if panel_asset:
                panel["asset"] = panel_asset
            if panel_caption:
                panel["caption"] = panel_caption
            return panel

        raw_left = raw.get("left") or raw.get("before")
        raw_right = raw.get("right") or raw.get("after")
        panels = raw.get("panels") if isinstance(raw.get("panels"), list) else []
        if len(panels) >= 2 and raw_left is None and raw_right is None:
            raw_left, raw_right = panels[0], panels[1]
        if raw_left is None and raw.get("left_asset"):
            raw_left = {"asset": raw.get("left_asset"), "title": raw.get("left_title") or "画面 A", "caption": raw.get("left_caption") or ""}
        if raw_right is None and raw.get("right_asset"):
            raw_right = {"asset": raw.get("right_asset"), "title": raw.get("right_title") or "画面 B", "caption": raw.get("right_caption") or ""}
        if raw_left is None and asset and raw_right is not None:
            raw_left = {"asset": asset, "title": raw.get("left_title") or scene["title"] or "画面 A"}
        left_panel = _panel(raw_left, "A")
        right_panel = _panel(raw_right, "B")
        if not any(left_panel.get(k) for k in ("asset", "caption")) and not any(right_panel.get(k) for k in ("asset", "caption")) and left_panel["title"] in ("A", "") and right_panel["title"] in ("B", ""):
            return None
        scene["left"] = left_panel
        scene["right"] = right_panel
        divider = _clip_text(raw.get("divider") or raw.get("label") or raw.get("vs") or "", 12)
        if divider:
            scene["divider"] = divider

    if not any(scene.get(key) for key in ("title", "quote", "stat", "clips", "left", "right", "plot")) and not scene.get("items"):
        return None
    return scene


def _build_palette(theme_name: str) -> dict[str, Any]:
    theme = resolve_theme(theme_name)
    dark = str(theme.get("dark") or "0") == "1"
    if dark:
        bg, bg2 = theme["grad_start"], theme["grad_end"]
        fg, muted = theme["title"], theme["body"]
        card = theme["surface"]
        line = theme["line"]
    else:
        bg, bg2 = theme["bg"], theme["tint"]
        fg, muted = theme["title"], theme["body"]
        card = theme["surface"]
        line = theme["line"]

    def hexed(value: str) -> str:
        return value if str(value).startswith("#") else f"#{value}"

    return {
        "bg": hexed(bg),
        "bg2": hexed(bg2),
        "fg": hexed(fg),
        "muted": hexed(theme.get("muted") or muted),
        "accent": hexed(theme["accent"]),
        "accent2": hexed(theme.get("accent2") or theme["accent"]),
        "card": hexed(card),
        "line": hexed(line),
        "dark": dark,
    }


def _resolve_palette(theme_name: str, template: str, dna_palette: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = str(theme_name or "").strip()
    if not raw and isinstance(dna_palette, dict) and dna_palette:
        return dict(dna_palette)
    if not raw:
        meta = _template_meta(template)
        raw = str(meta.get("theme") or "")
    if not raw:
        style_dna = resolve_style_dna(template) or {}
        if style_dna.get("palette"):
            return dict(style_dna["palette"])
        # 连模板与风格都没有时，用中性连续特征即时生成调色板，不回落到某个固定主题名。
        return _palette_from_tokens(dict(_STYLE_BASE_TOKENS), "neutral")
    return _build_palette(raw)


def normalize_spec(
    template: str,
    spec: Any,
) -> dict[str, Any]:
    """把模型给的分镜 JSON 洗成模板可吃的结构；不合法时抛 VideoTemplateError。"""
    template_id = normalize_template(template)
    if not template_id:
        available = "、".join(f"{key}（{item['name']}）" for key, item in VIDEO_TEMPLATES.items())
        raise VideoTemplateError(
            f"片型不能为空。可选结构种子如 {available}，也可以用 + 任意组合多个描述或直接写未知片型；未知输入会即时生成结构并完整渲染。"
        )
    if isinstance(spec, str):
        text = spec.strip()
        if not text:
            raise VideoTemplateError("spec 不能为空，需要给标题和 scenes 分镜")
        try:
            spec = json.loads(text)
        except json.JSONDecodeError as exc:
            raise VideoTemplateError(f"spec 不是合法 JSON：{exc}") from exc
    if not isinstance(spec, dict):
        raise VideoTemplateError("spec 需要是对象：{title, scenes:[...]}")
    # 模型常在卡片文案里写 Markdown 强调（**风电**），模板是纯文本渲染，
    # 统一在上游剥掉星号/下划线/反引号，避免成片里露出「**」。
    spec = _strip_markdown_spec(spec)

    meta = _template_meta(template_id)
    title = _clip_text(spec.get("title") or spec.get("name") or "", 90) or "未命名视频"
    subtitle = _clip_text(spec.get("subtitle") or spec.get("tagline") or "", 180)
    brand = _clip_text(spec.get("brand") or spec.get("logo_text") or "", 36)

    raw_scenes = spec.get("scenes") or spec.get("shots") or spec.get("storyboard") or []
    if isinstance(raw_scenes, str):
        raw_scenes = [line.strip() for line in raw_scenes.splitlines() if line.strip()]
    if not isinstance(raw_scenes, list):
        raise VideoTemplateError("scenes 需要是数组，每个镜头一个对象（type/title/bullets/stat/items/asset）")
    scenes: list[dict[str, Any]] = []
    for index, item in enumerate(raw_scenes[:14]):
        scene = _normalize_scene(item, index=index)
        if scene is not None:
            scenes.append(scene)
    if not scenes:
        # 只给标题/要点时兜底成一支可播的短片，不让一次调用空手而归。
        # 不再补片尾：固定「谢谢观看 / 完」那一帧是用户明确要求去掉的套路环节。
        bullets = _clip_list(spec.get("bullets") or spec.get("points") or [], limit=5)
        scenes = [{"type": "cover", "title": title, "subtitle": subtitle}]
        if bullets:
            scenes.append({"type": "point", "title": "核心要点", "bullets": bullets})
    if scenes[0]["type"] != "cover":
        scenes.insert(0, {"type": "cover", "title": title, "subtitle": subtitle})
    # 2026-12-18 用户要求：不要每支片子都用同一个「片尾 / 完」环节收场——
    # 「封面→要点→快剪→片尾」这套流程一眼就能猜到结尾，也把最后一帧固定成一张丑卡片。
    # 现在只在分镜里显式写了 outro 才会有片尾；没写就让内容自己收尾。

    # 素材继承：模型经常只在封面或第一段给 asset，后面的要点/快剪/双屏默认沿用同一份素材，
    # 否则无素材的分镜会退化成空渐变背景（快剪/双屏半边空白），看起来像渲染坏了。
    base_asset = str(
        spec.get("asset") or spec.get("image") or spec.get("background") or spec.get("cover_asset") or ""
    ).strip()
    if not base_asset:
        for item in scenes:
            if item.get("asset"):
                base_asset = str(item["asset"]).strip()
                break
            for clip in item.get("clips") or []:
                if isinstance(clip, dict) and clip.get("asset"):
                    base_asset = str(clip["asset"]).strip()
                    break
            if base_asset:
                break
            for side in ("left", "right"):
                panel = item.get(side)
                if isinstance(panel, dict) and panel.get("asset"):
                    base_asset = str(panel["asset"]).strip()
                    break
            if base_asset:
                break
    if base_asset:
        for item in scenes:
            kind = item.get("type")
            if kind == "montage":
                for clip in item.get("clips") or []:
                    if isinstance(clip, dict) and not clip.get("asset"):
                        clip["asset"] = base_asset
            elif kind == "split":
                for side in ("left", "right"):
                    panel = item.get(side)
                    if not isinstance(panel, dict):
                        panel = {}
                    if not panel.get("asset"):
                        panel["asset"] = base_asset
                    item[side] = panel
            elif kind in {"outro", "cover", "image", "video"}:
                # R86：要点/时间线/对比等信息页不再继承封面图，改用干净渐变版式，
                # 避免一张图在封面、要点、时间线里反复露出造成视觉疲劳。
                if not item.get("asset"):
                    item["asset"] = base_asset

    pace = float(meta.get("pace") or 1.0)
    explicit_durations = [float(item["duration"]) if item.get("duration") else None for item in scenes]
    default_durations = [
        round(max(2.0, min(12.0, _SCENE_SECONDS.get(item["type"], 4.8) * pace)), 2)
        for item in scenes
    ]
    # 顶层 duration（总时长）必须真正生效：模型常写 {"duration": 8, "scenes":[...]}，但每条分镜
    # 没写 duration 时，模板会按默认 4.5~6 秒逐镜累加，8 秒的 brief 被渲染成 16.5 秒。
    target_total: float | None = None
    for key in ("duration", "total_duration", "duration_sec"):
        raw_total = spec.get(key)
        if raw_total is None or isinstance(raw_total, bool):
            continue
        try:
            value = float(raw_total)
        except (TypeError, ValueError):
            continue
        if 4.0 <= value <= 180.0:
            target_total = value
            break
    if target_total is not None and scenes:
        weights = [
            explicit_durations[i] if explicit_durations[i] else max(1.0, default_durations[i])
            for i in range(len(scenes))
        ]
        floor = min(1.2, max(0.8, target_total / max(1, len(scenes)) * 0.6))
        minimum = max(0.8, min(1.5, floor))
        target = max(target_total, minimum * len(scenes))
        total_weight = sum(weights) or float(len(scenes))
        durations = [max(minimum, min(15.0, target * weight / total_weight)) for weight in weights]
        for _ in range(5):
            diff = target - sum(durations)
            if abs(diff) < 0.03:
                break
            flexible = [
                i
                for i, dur in enumerate(durations)
                if (diff > 0 and dur < 15.0) or (diff < 0 and dur > minimum)
            ]
            if not flexible:
                break
            share = diff / len(flexible)
            for i in flexible:
                durations[i] = max(minimum, min(15.0, durations[i] + share))
        for item, dur in zip(scenes, durations):
            item["duration"] = round(dur, 2)
    else:
        for item, dur in zip(scenes, default_durations):
            if not item.get("duration"):
                item["duration"] = dur

    aspect_key = str(spec.get("aspect") or spec.get("ratio") or "").strip().lower()
    if aspect_key in _ASPECTS:
        aspect, width, height = _ASPECTS[aspect_key]
    else:
        aspect = str(meta["aspect"])
        aspect, width, height = _ASPECTS[aspect]

    try:
        fps = int(spec.get("fps") or 30)
    except (TypeError, ValueError):
        fps = 30
    fps = max(24, min(60, fps))

    audio = str(spec.get("audio") or spec.get("bgm") or "").strip()
    raw_theme = str(spec.get("theme") or spec.get("palette") or "").strip()
    declared_style = _declared_style_text(spec)
    dna = resolve_style_dna(declared_style) if declared_style else {}
    if not dna:
        # 未显式给风格时继承片型自带的气质；动态片型把自己的描述词作为风格种子，
        # 不再按 tutorial 等字符串分支硬指定 editorial。
        fallback_prompt = str(meta.get("style_prompt") or meta.get("style") or template_id or "cinematic")
        dna = resolve_style_dna(fallback_prompt) or resolve_style_dna("cinematic")
    style_key = str(dna.get("id") or "")
    style_id = str(dna.get("base_id") or style_key or "custom")
    # 配色优先级：显式 theme > 风格 DNA 即时调色板 > 模板默认主题兜底
    if raw_theme:
        palette = _build_palette(raw_theme)
    elif dna.get("palette"):
        palette = dict(dna["palette"])
    else:
        palette = _resolve_palette("", template_id)
    style_tokens = dict(dna.get("tokens") or {})
    style_energy_score = float(dna.get("energy_score") or 0.3)
    style_base_ids = list(dna.get("base_ids") or ([style_id] if style_id else []))
    normalized: dict[str, Any] = {
        "id": "main",
        "template": template_id,
        "template_name": meta.get("name") or template_id,
        "template_mix": {
            "id": template_id,
            "name": meta.get("name") or template_id,
            "base_ids": list(meta.get("base_ids") or []),
            "pace": float(meta.get("pace") or 1.0),
            "aspect": str(meta.get("aspect") or "16:9"),
            "generated": bool(meta.get("generated")),
        },
        "title": title,
        "subtitle": subtitle,
        "brand": brand,
        "aspect": aspect,
        "width": width,
        "height": height,
        "fps": fps,
        "style": style_id,
        "style_id": style_key,
        "style_base_ids": style_base_ids,
        "style_terms": list(dna.get("base_terms") or []),
        "style_modifiers": list(dna.get("modifiers") or []),
        "style_mix": {
            "id": style_key,
            "name": dna.get("name") or style_id,
            "base_ids": style_base_ids,
            "base_atoms": list(dna.get("base_atoms") or [style_id]),
            "base_terms": list(dna.get("base_terms") or []),
            "weights": list(dna.get("weights") or []),
            "modifiers": list(dna.get("modifiers") or []),
            "energy_score": style_energy_score,
            "generated": bool(dna.get("generated")),
            "desc": str(dna.get("desc") or ""),
        },
        "dark": bool(palette.get("dark")),
        "style_name": dna.get("name") or style_id,
        "style_font": dna.get("font") or "sans",
        "style_tokens": style_tokens,
        "style_energy_score": style_energy_score,
        "palette": palette,
        "scenes": scenes,
    }
    raw_transition = str(spec.get("transition") or spec.get("cut_style") or "").strip().lower()
    root_transition = _TRANSITION_ALIASES.get(raw_transition, raw_transition if raw_transition in _KEY_TRANSITIONS else "")
    if root_transition and root_transition != "auto":
        normalized["transition"] = root_transition
    if audio:
        normalized["audio"] = audio
    if spec.get("text_only") is not None:
        normalized["text_only"] = bool(spec.get("text_only"))
    # 剪辑风格档位：把参考片里可复用的剪辑语法（镜头呼吸、文字密度、声音策略）
    # 挂到 spec["editing"]，供工具展示与模型下一轮参考；不写 edit_style 时按片型保守推断。
    normalized["editing"] = resolve_editing_profile(
        {**spec, "scenes": scenes},
        template=template_id,
        style_id=style_key,
        style_profile=dna,
        template_profile=meta,
    )
    # 音乐卡点请求先原样带下去，等素材解析拿到音频路径后由 create_video 对齐节拍。
    raw_bpm = spec.get("bpm")
    if raw_bpm not in (None, ""):
        try:
            bpm_value = float(raw_bpm)
            if 40.0 <= bpm_value <= 220.0:
                normalized["bpm"] = bpm_value
        except (TypeError, ValueError):
            pass
    if spec.get("beat_sync") is not None:
        normalized["beat_sync"] = spec.get("beat_sync")
    # 节奏保护：过短的镜头托到可读停留之上，快剪仍保持全片最快，但不允许 0.8s 一闪而过。
    # 结果写入 normalized["pacing"]，被抬过时长的镜头在 pacing.notes 里逐条说明。
    apply_pacing_guard(normalized)
    # 导演统筹：技巧是标点不是装饰。收敛过量的炫技转场与信息页强运镜，
    # 结果写入 normalized["director"]（notes 可透传给模型/工具结果）。
    apply_director_guard(normalized, template=template_id, style_id=style_key, style_profile=dna, template_profile=meta)
    total = sum(float(scene.get("duration") or 0) for scene in scenes)
    if total > 150:
        raise VideoTemplateError(f"分镜总时长 {total:.0f} 秒太长了（上限 150 秒）；请合并镜头或缩短单镜头 duration")
    if total < 6:
        extra = 6 - total
        normalized["scenes"][0]["duration"] = round(float(normalized["scenes"][0]["duration"]) + extra, 2)
        pacing = normalized.get("pacing")
        if isinstance(pacing, dict):
            durations = [float(scene.get("duration") or 0) for scene in scenes]
            pacing["rhythm"] = [round(value, 2) for value in durations]
            pacing["total_seconds"] = round(sum(durations), 2)
    return normalized


def _render_root_tsx(spec: dict[str, Any]) -> str:
    # 按连续特征选择版式渲染器：排版密度高的组合走版式模板，其余走通用 deck；
    # 不再按某个风格 id 名二选一，任意组合只要排版特征足够高都能进入版式模板。
    tokens = spec.get("style_tokens") if isinstance(spec.get("style_tokens"), dict) else {}
    try:
        type_density = float(tokens.get("type_led") or 0.0)
        paper = float(tokens.get("paper") or 0.0)
        darkness = float(tokens.get("darkness") or 0.0)
    except (TypeError, ValueError):
        type_density, paper, darkness = 0.0, 0.0, 0.0
    editorial_layout = type_density >= 0.58 and (paper >= 0.06 or darkness >= 0.45 or type_density >= 0.72)
    template_path = _EDITORIAL_TEMPLATE_PATH if editorial_layout else _TEMPLATE_PATH
    source = template_path.read_text(encoding="utf-8")
    if "__SPEC__" not in source:
        raise VideoTemplateError("视频模板文件损坏：缺少 __SPEC__ 占位符")
    embedded = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return source.replace("__SPEC__", embedded, 1)


def render_template_files(spec: dict[str, Any]) -> list[dict[str, str]]:
    """按已归一化的 spec 重写 Root.tsx（节拍对齐改时长后重新生成工程用）。"""
    try:
        content = _render_root_tsx(spec)
    except OSError as exc:
        raise VideoTemplateError(f"读取视频模板失败：{exc}") from exc
    return [{"path": "Root.tsx", "content": content}]


def build_template_project(template: str, spec: Any) -> dict[str, Any]:
    """生成 Remotion 工程源码与归一化后的 spec。"""
    normalized = normalize_spec(template, spec)
    try:
        content = _render_root_tsx(normalized)
    except OSError as exc:
        raise VideoTemplateError(f"读取视频模板失败：{exc}") from exc
    return {
        "template": normalized["template"],
        "spec": normalized,
        "files": [{"path": "Root.tsx", "content": content}],
    }