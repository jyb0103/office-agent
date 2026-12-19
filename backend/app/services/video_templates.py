"""内置成片模板：把「标题 + 分镜 JSON」变成可直接渲染的 Remotion 工程。

为什么要有这一层：让模型每次从零手写 TSX，结果高度依赖临场发挥，题材也容易
滑向「彩色卡片 + 弹跳文字」的儿童教学动画风格。这里把商业宣传、图文故事、
数据播报、竖屏短视频、教程讲解五类常见片型的镜头语言收敛成一套可复用模板：
- 版式、字号、动效、配色、进度条、字幕安全区全部统一；
- 模型只负责内容与分镜（每镜头的标题、要点、数字、图片/视频素材）；
- 模板只生成 `Root.tsx`，图片/视频/音频由 `media_render` 的 assets 通道
  复制到项目 `public/assets/`，用 `staticFile('assets/序号.ext')` 本地读取。

模板内的配色沿用 slide_lexicon 的主题（含国风/像素/霓虹等 16 套），并叠加风格皮肤
（电影感/实拍/纪实/像素/古风/漫画/水彩/胶片/赛博/极简/动态图形/儿童绘本），
保证 PPT 与视频的视觉语言一致而又不把风格写死。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .slide_lexicon import THEMES, explain_theme, infer_theme_choice, resolve_theme
from .video_director import apply_director_guard, apply_pacing_guard, director_summary, pacing_summary
from .video_editing import beat_sync_summary, editing_summary, resolve_editing_profile

_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "video" / "deck_root.tsx"
_EDITORIAL_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "video" / "editorial_root.tsx"

__all__ = [
    "DEFAULT_TEMPLATE",
    "VIDEO_TEMPLATES",
    "VIDEO_STYLES",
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

#: 视频视觉风格库。不是封闭枚举——模型仍可传自定义 style 文本，但会先匹配这里的
#: 预设皮肤；未命中时需向用户确认或由用户明确给出方向。tokens 交给 deck_root.tsx 渲染。
VIDEO_STYLES: dict[str, dict[str, Any]] = {
    "cinematic": {
        "name": "电影感",
        "theme": "暗夜",
        "desc": "宽银幕电影质感：胶片颗粒、暗角、暖冷对比调色、光晕与镜头运动，适合品牌片/预告片/发布会。",
        "font": "sans",
        "tokens": {"grain": 0.16, "vignette": 0.4, "letterbox": True, "leak": 0.24, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.0, "sepia": 0.0, "soft": 0.06, "flicker": 0.0, "pixel": False},
    },
    "realistic": {
        "name": "写实实拍",
        "theme": "暖砂",
        "desc": "克制自然光、低对比真实调色，适合纪实、人物、产品实拍素材为主的项目。",
        "font": "sans",
        "tokens": {"grain": 0.06, "vignette": 0.2, "letterbox": False, "leak": 0.08, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.0, "sepia": 0.04, "soft": 0.02, "flicker": 0.0, "pixel": False},
    },
    "documentary": {
        "name": "纪录片",
        "theme": "暖砂",
        "desc": "纪实字幕条、轻颗粒、低饱和暖调，适合人物访谈、城市观察、公益与品牌故事。",
        "font": "sans",
        "tokens": {"grain": 0.12, "vignette": 0.26, "letterbox": True, "leak": 0.12, "halftone": 0.0, "scanlines": 0.0, "paper": 0.06, "neon": 0.0, "sepia": 0.16, "soft": 0.04, "flicker": 0.02, "pixel": False},
    },
    "pixel": {
        "name": "像素复古",
        "theme": "像素",
        "desc": "8-bit 像素游戏风：扫描线、高饱和撞色、等宽像素字体与块状装饰，适合游戏/怀旧/极客主题。",
        "font": "mono",
        "tokens": {"grain": 0.04, "vignette": 0.16, "letterbox": False, "leak": 0.0, "halftone": 0.0, "scanlines": 0.3, "paper": 0.0, "neon": 0.1, "sepia": 0.0, "soft": 0.0, "flicker": 0.0, "pixel": True},
    },
    "ancient": {
        "name": "古风国韵",
        "theme": "国风",
        "desc": "宣纸纹理、水墨晕染、朱砂印章与楷体字，适合传统文化、诗词、历史、非遗、节气主题。",
        "font": "kai",
        "tokens": {"grain": 0.1, "vignette": 0.24, "letterbox": False, "leak": 0.0, "halftone": 0.0, "scanlines": 0.0, "paper": 0.34, "neon": 0.0, "sepia": 0.2, "soft": 0.12, "flicker": 0.0, "pixel": False},
    },
    "comic": {
        "name": "漫画波普",
        "theme": "暮霞",
        "desc": "网点半调、粗描边、撞色分镜框与拟声标签，适合美漫/条漫/潮流活动/轻科普。",
        "font": "heavy",
        "tokens": {"grain": 0.06, "vignette": 0.12, "letterbox": False, "leak": 0.0, "halftone": 0.2, "scanlines": 0.0, "paper": 0.04, "neon": 0.0, "sepia": 0.0, "soft": 0.0, "flicker": 0.0, "pixel": False},
    },
    "anime": {
        "name": "日系动画",
        "theme": "极光",
        "desc": "清透柔光、明亮高饱和渐变与轻盈转场，适合二次元、校园、治愈系故事。",
        "font": "sans",
        "tokens": {"grain": 0.03, "vignette": 0.1, "letterbox": False, "leak": 0.14, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.05, "sepia": 0.0, "soft": 0.24, "flicker": 0.0, "pixel": False},
    },
    "watercolor": {
        "name": "水彩手绘",
        "theme": "松林",
        "desc": "手绘纸张肌理、柔和晕染与低饱和水彩色，适合绘本、自然、人文与教育内容。",
        "font": "serif",
        "tokens": {"grain": 0.08, "vignette": 0.14, "letterbox": False, "leak": 0.08, "halftone": 0.0, "scanlines": 0.0, "paper": 0.24, "neon": 0.0, "sepia": 0.08, "soft": 0.18, "flicker": 0.0, "pixel": False},
    },
    "vintage": {
        "name": "复古胶片",
        "theme": "暖砂",
        "desc": "暖褐色偏、重颗粒、暗角与轻微闪烁，适合怀旧、年代、回忆与音乐短片。",
        "font": "serif",
        "tokens": {"grain": 0.3, "vignette": 0.44, "letterbox": True, "leak": 0.2, "halftone": 0.0, "scanlines": 0.0, "paper": 0.1, "neon": 0.0, "sepia": 0.4, "soft": 0.04, "flicker": 0.12, "pixel": False},
    },
    "cyberpunk": {
        "name": "赛博朋克",
        "theme": "霓虹",
        "desc": "霓虹品红/青蓝、扫描线、故障色散与未来都市氛围，适合科技潮牌、电音、游戏发布。",
        "font": "mono",
        "tokens": {"grain": 0.1, "vignette": 0.32, "letterbox": True, "leak": 0.18, "halftone": 0.0, "scanlines": 0.18, "paper": 0.0, "neon": 0.34, "sepia": 0.0, "soft": 0.04, "flicker": 0.04, "pixel": False},
    },
    "minimal": {
        "name": "极简现代",
        "theme": "极简",
        "desc": "干净留白、细线网格、低装饰，适合数据汇报、教程讲解与商务提案。",
        "font": "sans",
        "tokens": {"grain": 0.02, "vignette": 0.05, "letterbox": False, "leak": 0.0, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.0, "sepia": 0.0, "soft": 0.0, "flicker": 0.0, "pixel": False},
    },
    "editorial": {
        "name": "学术杂志",
        "theme": "极简",
        "desc": "米白纸张、墨色衬线大字、朱砂强调与细分隔线；曲线/公式/要点用解析图呈现，文字零位移零抖动，适合知识讲解、原理科普与课堂讲解。",
        "font": "serif",
        "tokens": {"grain": 0.0, "vignette": 0.0, "letterbox": False, "leak": 0.0, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.0, "sepia": 0.0, "soft": 0.0, "flicker": 0.0, "pixel": False},
    },
    "editorial_dark": {
        "name": "深色科技杂志",
        "theme": "暗夜",
        "desc": "继承学术杂志版式的细分隔线、衬线大字与编辑式网格，改为深色底、暖白字与橙红强调；文字零位移零抖动，适合产品演示、项目宣传与科技发布短片。",
        "font": "serif",
        "tokens": {"grain": 0.0, "vignette": 0.0, "letterbox": False, "leak": 0.0, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.0, "sepia": 0.0, "soft": 0.0, "flicker": 0.0, "pixel": False},
    },
    "motion": {
        "name": "动态图形",
        "theme": "极光",
        "desc": "几何色块、快节奏描边与弹性图形动效，适合信息图、社媒短视频与产品功能演示。",
        "font": "sans",
        "tokens": {"grain": 0.0, "vignette": 0.08, "letterbox": False, "leak": 0.0, "halftone": 0.0, "scanlines": 0.0, "paper": 0.0, "neon": 0.08, "sepia": 0.0, "soft": 0.02, "flicker": 0.0, "pixel": False},
    },
    "children": {
        "name": "儿童绘本动画",
        "theme": "暮霞",
        "desc": "圆润色块、明快柔和配色与弹性入场，适合低龄教学、儿歌与亲子内容（不再作为唯一默认）。",
        "font": "rounded",
        "tokens": {"grain": 0.02, "vignette": 0.06, "letterbox": False, "leak": 0.06, "halftone": 0.0, "scanlines": 0.0, "paper": 0.04, "neon": 0.0, "sepia": 0.0, "soft": 0.22, "flicker": 0.0, "pixel": False},
    },
}

_STYLE_ALIASES: dict[str, str] = {
    "cinematic": "cinematic", "film": "cinematic", "movie": "cinematic", "电影": "cinematic", "电影感": "cinematic",
    "大片": "cinematic", "预告片": "cinematic", "宽银幕": "cinematic", "影视": "cinematic",
    "realistic": "realistic", "real": "realistic", "live-action": "realistic", "liveaction": "realistic",
    "写实": "realistic", "实拍": "realistic", "真实": "realistic", "真实感": "realistic", "真人": "realistic",
    "documentary": "documentary", "docu": "documentary", "纪实": "documentary", "纪录片": "documentary",
    "访谈": "documentary", "新闻": "documentary",
    "pixel": "pixel", "8bit": "pixel", "8-bit": "pixel", "retro-game": "pixel", "像素": "pixel", "像素风": "pixel",
    "复古游戏": "pixel", "街机": "pixel", "游戏": "pixel", "红白机": "pixel", "mc": "pixel",
    "ancient": "ancient", "chinese": "ancient", "guofeng": "ancient", "古风": "ancient", "国风": "ancient",
    "中国风": "ancient", "水墨": "ancient", "古典": "ancient", "汉服": "ancient", "宋韵": "ancient",
    "comic": "comic", "manga": "comic", "comicbook": "comic", "漫画": "comic", "美漫": "comic", "日漫": "comic",
    "漫改": "comic", "波普": "comic", "网点": "comic",
    "anime": "anime", "cartoon": "anime", "二次元": "anime", "动漫": "anime", "日系": "anime", "动画": "anime",
    "watercolor": "watercolor", "手绘": "watercolor", "水彩": "watercolor", "插画": "watercolor", "绘本": "watercolor",
    "vintage": "vintage", "retro": "vintage", "复古": "vintage", "胶片": "vintage", "怀旧": "vintage", "年代": "vintage",
    "cyberpunk": "cyberpunk", "cyber": "cyberpunk", "neon": "cyberpunk", "赛博": "cyberpunk", "赛博朋克": "cyberpunk",
    "霓虹": "cyberpunk", "蒸汽波": "cyberpunk", "科技感": "cyberpunk", "未来感": "cyberpunk",
    "minimal": "minimal", "minimalist": "minimal", "极简": "minimal", "简约": "minimal", "干净": "minimal",
    "editorial": "editorial", "academic": "editorial", "paper": "editorial", "magazine": "editorial",
    "editorial_dark": "editorial_dark", "dark-editorial": "editorial_dark", "dark_editorial": "editorial_dark",
    "科技杂志": "editorial_dark", "深色杂志": "editorial_dark", "产品杂志": "editorial_dark", "暗色杂志": "editorial_dark",
    "学术": "editorial", "学术杂志": "editorial", "科普": "editorial", "知识讲解": "editorial", "讲解": "editorial",
    "杂志": "editorial", "课堂": "editorial", "课程": "editorial", "原理": "editorial",
    "motion": "motion", "motiongraphics": "motion", "动态图形": "motion", "信息图": "motion", "扁平": "motion",
    "mg": "motion", "图形动效": "motion",
    "children": "children", "kids": "children", "儿童": "children", "少儿": "children", "亲子": "children",
    "绘本动画": "children", "教学动画": "children",
}

_STYLE_INFER_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("像素", "8bit", "8-bit", "红白机", "街机", "复古游戏", "独立游戏"), "pixel"),
    (("古风", "国风", "中国风", "水墨", "宣纸", "诗词", "汉服", "宋韵", "非遗", "节气"), "ancient"),
    (("漫画", "美漫", "日漫", "网点", "波普"), "comic"),
    (("二次元", "日系", "动漫", "治愈系"), "anime"),
    (("水彩", "手绘", "插画", "绘本"), "watercolor"),
    (("复古", "胶片", "怀旧", "年代"), "vintage"),
    (("赛博", "朋克", "霓虹", "电音", "蒸汽波"), "cyberpunk"),
    (("纪实", "纪录片", "访谈", "新闻"), "documentary"),
    (("实拍", "真实", "写实", "真人"), "realistic"),
    (("知识讲解", "科普", "学术", "原理", "课堂", "课程", "讲解", "讲解视频", "纸质", "杂志"), "editorial"),
    (("极简", "简约", "留白"), "minimal"),
    (("动态图形", "信息图", "扁平"), "motion"),
    (("儿童", "少儿", "亲子", "儿歌"), "children"),
    (("电影", "大片", "银幕", "预告片", "影视"), "cinematic"),
)

#: 模板目录。`theme` 是默认色彩气质，`aspect` 是默认画幅，`pace` 控制单镜头节奏。
VIDEO_TEMPLATES: dict[str, dict[str, Any]] = {
    "promo": {
        "name": "商业宣传片 / 产品发布",
        "theme": "暗夜",
        "style": "cinematic",
        "aspect": "16:9",
        "pace": 1.0,
        "desc": "电影感叙事：品牌片头、卖点卡、关键数字、图表、实拍镜头、行动号召；适合企业宣传、产品发布、项目路演。",
    },
    "story": {
        "name": "图文故事 / 活动回顾",
        "theme": "暖砂",
        "style": "cinematic",
        "aspect": "16:9",
        "pace": 1.0,
        "desc": "暖调叙事感：大图 Ken Burns 推拉、图注字幕、时间线、引用、双屏/快剪；适合旅行记录、活动回顾、品牌故事、相册。",
    },
    "data": {
        "name": "数据汇报 / 信息解读",
        "theme": "极光",
        "style": "minimal",
        "aspect": "16:9",
        "pace": 1.05,
        "desc": "清爽信息设计：结论标题、大数字滚动、横向数据条、对比卡、时间线；适合周报月报、经营分析、科普解读。",
    },
    "social": {
        "name": "竖屏短视频",
        "theme": "暮霞",
        "style": "motion",
        "aspect": "9:16",
        "pace": 0.72,
        "desc": "9:16 快节奏：强钩子封面、大字号要点、快剪/双屏、三步卡片、结尾 CTA；适合抖音/视频号/小红书短视频。",
    },
    "tutorial": {
        "name": "教程讲解 / 培训演示",
        "theme": "海盐",
        "style": "minimal",
        "aspect": "16:9",
        "pace": 1.15,
        "desc": "浅色专业讲解：章节标题、步骤编号、截图素材、分屏对照、要点总结；适合软件教程、课程讲解、操作演示。",
    },
}

_ALIASES: dict[str, str] = {
    "promo": "promo",
    "ad": "promo",
    "brand": "promo",
    "launch": "promo",
    "product": "promo",
    "宣传片": "promo",
    "企业宣传": "promo",
    "品牌宣传": "promo",
    "产品发布": "promo",
    "发布会": "promo",
    "路演": "promo",
    "story": "story",
    "vlog": "story",
    "reel": "story",
    "回顾": "story",
    "故事": "story",
    "活动回顾": "story",
    "旅行": "story",
    "相册": "story",
    "data": "data",
    "report": "data",
    "explainer": "data",
    "数据": "data",
    "数据汇报": "data",
    "汇报": "data",
    "科普": "data",
    "信息图": "data",
    "social": "social",
    "short": "social",
    "vertical": "social",
    "竖屏": "social",
    "短视频": "social",
    "抖音": "social",
    "小红书": "social",
    "tutorial": "tutorial",
    "course": "tutorial",
    "howto": "tutorial",
    "教程": "tutorial",
    "讲解": "tutorial",
    "培训": "tutorial",
    "演示": "tutorial",
    "课程": "tutorial",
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


def normalize_template(name: str | None) -> str:
    raw = str(name or "").strip()
    key = raw.lower().replace(" ", "")
    return _ALIASES.get(raw, _ALIASES.get(key, ""))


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
    return [
        {
            "id": key,
            "name": item["name"],
            "theme": item["theme"],
            "font": item.get("font", "sans"),
            "desc": item["desc"],
        }
        for key, item in VIDEO_STYLES.items()
    ]


def resolve_video_style(raw: str | None) -> str:
    """把中文/英文风格词解析成风格 id；匹配不到返回空串（由调用方决定是否追问用户）。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    low = text.lower()
    compact = re.sub(r"[\s_]+", "-", low)
    for candidate in (text, low, compact):
        if candidate in VIDEO_STYLES:
            return candidate
        if candidate in _STYLE_ALIASES:
            return _STYLE_ALIASES[candidate]
    for alias in sorted(_STYLE_ALIASES, key=len, reverse=True):
        if alias.lower() in low:
            return _STYLE_ALIASES[alias]
    for keywords, style in _STYLE_INFER_RULES:
        if any(keyword.lower() in low for keyword in keywords):
            return style
    return ""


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
    if any(token in text for token in ("9:16", "竖屏", "vertical", "抖音", "小红书", "1080x1920")):
        return "9:16"
    if any(token in text for token in ("16:9", "横屏", "landscape", "1920x1080", "宽屏")):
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
    tpl = VIDEO_TEMPLATES[default_template]
    default_style = str(tpl.get("style") or "cinematic")
    style_info = VIDEO_STYLES.get(default_style, VIDEO_STYLES["cinematic"])
    default_aspect = aspect or str(tpl["aspect"])
    parts: list[str] = []
    if "template" in missing:
        parts.append(f"片型未定（建议 {default_template}·{tpl['name']}）")
    if "style" in missing:
        parts.append(f"视觉风格未定（建议 {style_info['name']}）")
    if "aspect" in missing:
        parts.append(f"画幅未定（建议 {default_aspect}）")
    question = (
        "这支视频的创作方向还没明确：" + "；".join(parts)
        + "。要按这组建议来做吗？也可以直接告诉我想要的方向，比如像素/古风/漫画/赛博朋克，或竖屏 9:16。"
        + "另外声音方案想怎么做：要人声旁白、背景音乐，还是保持无声/现场声？（声音和画面是一起设计的）"
    )
    return {
        "missing": missing,
        "template": template_id,
        "style": style_id,
        "aspect": aspect,
        "defaults": {
            "template": default_template,
            "template_name": tpl["name"],
            "style": default_style,
            "style_name": style_info["name"],
            "aspect": default_aspect,
            "theme": tpl["theme"] if "style" in missing else VIDEO_STYLES[style_id]["theme"],
        },
        "question": question,
        "options": {
            "templates": [
                {"id": key, "name": item["name"]} for key, item in VIDEO_TEMPLATES.items()
            ],
            "styles": [
                {"id": key, "name": item["name"], "desc": item["desc"]}
                for key, item in VIDEO_STYLES.items()
            ],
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


def _zeta_cn(z: float) -> str:
    if z <= 0.02:
        return "无阻尼"
    if z < 0.995:
        return "欠阻尼"
    if abs(z - 1) < 0.02:
        return "临界阻尼"
    return "过阻尼"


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
            left = {"title": "现状", "items": left}
        if isinstance(right, list):
            right = {"title": "目标", "items": right}
        left_list = _clip_list(left.get("items") or left.get("bullets") if isinstance(left, dict) else [], limit=4, char_limit=90)
        right_list = _clip_list(right.get("items") or right.get("bullets") if isinstance(right, dict) else [], limit=4, char_limit=90)
        if not left_list and not right_list and raw.get("items"):
            flat = _clip_list(raw.get("items"), limit=6, char_limit=90)
            half = (len(flat) + 1) // 2
            left_list, right_list = flat[:half], flat[half:]
        if not left_list and not right_list:
            return None
        scene["left"] = {
            "title": _clip_text((left or {}).get("title") if isinstance(left, dict) else "", 24) or "现状",
            "items": left_list or ["—"],
        }
        scene["right"] = {
            "title": _clip_text((right or {}).get("title") if isinstance(right, dict) else "", 24) or "目标",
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
        plot_kind = str(source.get("plot_kind") or source.get("kind") or source.get("fn") or "step_response").strip().lower()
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
                    series.append({"zeta": z, "label": f"ζ={z:g} {_zeta_cn(z)}"})
                elif isinstance(entry, dict):
                    item: dict[str, Any] = {}
                    if entry.get("zeta") not in (None, ""):
                        try:
                            z = float(entry.get("zeta"))
                            item["zeta"] = z
                            item["label"] = _clip_text(entry.get("label") or f"ζ={z:g} {_zeta_cn(z)}", 30)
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
                            item["label"] = _clip_text(entry.get("label") or entry.get("name") or "曲线", 30)
                    if item:
                        series.append(item)
        if not series:
            return None
        scene["plot"] = {
            "kind": plot_kind or "step_response",
            "series": series,
            "x_max": float(source.get("x_max") or 20),
            "x_label": _clip_text(source.get("x_label") or "时间 t (s)", 24),
            "y_label": _clip_text(source.get("y_label") or "输出 y(t)", 24),
            "note": _clip_text(source.get("note") or source.get("footnote") or "", 80),
        }
        if not scene["title"]:
            scene["title"] = _clip_text(source.get("plot_title") or "响应曲线", 40)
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
            scene["title"] = "谢谢观看"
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


def _resolve_palette(theme_name: str, template: str) -> dict[str, Any]:
    raw = str(theme_name or "").strip()
    if not raw:
        raw = VIDEO_TEMPLATES[template]["theme"]
    return _build_palette(raw)


def normalize_spec(
    template: str,
    spec: Any,
) -> dict[str, Any]:
    """把模型给的分镜 JSON 洗成模板可吃的结构；不合法时抛 VideoTemplateError。"""
    template_id = normalize_template(template)
    if not template_id:
        available = "、".join(f"{key}（{item['name']}）" for key, item in VIDEO_TEMPLATES.items())
        raise VideoTemplateError(f"没有这个视频模板「{template}」。可用模板：{available}")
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

    meta = VIDEO_TEMPLATES[template_id]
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
    detected_style = resolve_video_style(declared_style)
    style_id = detected_style or str(meta.get("style") or "cinematic")
    if template_id == "tutorial" and not detected_style and not declared_style:
        style_id = "editorial"
    if style_id not in VIDEO_STYLES:
        style_id = "cinematic"
    style_info = VIDEO_STYLES[style_id]
    # 配色优先级：显式 theme > 显式风格自带主题 > 模板默认主题
    if not raw_theme:
        if detected_style:
            raw_theme = str(style_info.get("theme") or "")
        elif declared_style:
            style_text = " ".join(
                str(spec.get(key) or "") for key in ("style", "mood", "look", "tone", "prompt", "brief")
            ).strip()
            if style_text:
                inferred_theme, reason = explain_theme(style_text)
                if "未命中" not in reason:
                    raw_theme = inferred_theme
    palette = _resolve_palette(raw_theme, template_id)
    if style_id == "editorial":
        palette = {
            "bg": "#F4EFE6", "bg2": "#EAE2D3", "fg": "#1A222C", "muted": "#5E6670",
            "accent": "#B4432D", "accent2": "#2A6B66", "card": "#FBF7EF", "line": "#D3C9B8", "dark": False,
        }
    elif style_id == "editorial_dark":
        palette = {
            "bg": "#0D1117", "bg2": "#161C25", "fg": "#F2F0EA", "muted": "#8A95A5",
            "accent": "#FF5A36", "accent2": "#3FB8A8", "card": "#161C25", "line": "#28313D", "dark": True,
        }
    normalized: dict[str, Any] = {
        "id": "main",
        "template": template_id,
        "title": title,
        "subtitle": subtitle,
        "brand": brand,
        "aspect": aspect,
        "width": width,
        "height": height,
        "fps": fps,
        "style": style_id,
        "dark": style_id == "editorial_dark",
        "style_name": style_info["name"],
        "style_font": style_info.get("font", "sans"),
        "style_tokens": dict(style_info.get("tokens") or {}),
        "palette": palette,
        "scenes": scenes,
    }
    raw_transition = str(spec.get("transition") or spec.get("cut_style") or "").strip().lower()
    root_transition = _TRANSITION_ALIASES.get(raw_transition, raw_transition if raw_transition in _KEY_TRANSITIONS else "")
    if root_transition and root_transition != "auto":
        normalized["transition"] = root_transition
    if audio:
        normalized["audio"] = audio
    # 剪辑风格档位：把参考片里可复用的剪辑语法（镜头呼吸、文字密度、声音策略）
    # 挂到 spec["editing"]，供工具展示与模型下一轮参考；不写 edit_style 时按片型保守推断。
    normalized["editing"] = resolve_editing_profile(spec, template=template_id, style_id=style_id)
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
    apply_director_guard(normalized, template=template_id, style_id=style_id)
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
    _style = str(spec.get("style") or "")
    template_path = _EDITORIAL_TEMPLATE_PATH if _style in ("editorial", "editorial_dark") else _TEMPLATE_PATH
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