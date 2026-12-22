"""sheet_lexicon.py —— Excel 版式与基础格式常量（唯一真相）。

这里只保留两类东西：
1. 显式可选的格式/版式原语（数字格式串、字体字号、框线、行高、三档通用预设）；
2. 与业务无关的视图开关解析（冻结、筛选、表头开关）。

不再保存任何「列名 → 金额/日期/编号」的猜测表，也不保存按业务命名的表类型表。
列宽与格式由调用方显式指定，列宽缺省时由 `sheet_render` 按真实内容估算；
未知的表类型、未知的版式名都返回中性配置，绝不偷偷套用某种业务表的规则。

默认版式遵循「框线 + 文字」：白底黑字、表头不加粗、不填底色、不强制居中。
只有调用方显式传入加粗/底色/居中需求时才强化表头。
"""

from __future__ import annotations

import re

__all__ = [
    "BORDERS",
    "HEADER_COLOR",
    "HEADER_FILL",
    "MAX_COLS_HINT",
    "MAX_ROWS_HINT",
    "NUMBER_FORMATS",
    "ROW_HEIGHTS",
    "SHEET_FONTS",
    "SHEET_PRESETS",
    "SHEET_PRESET_ALIASES",
    "SHEET_SIZES",
    "SHEET_TYPES",
    "looks_like_id",
    "resolve_preset",
    "resolve_sheet_type",
]

#: 语义名 → Excel 自定义格式串。仅供调用方显式指定，不做任何自动推断。
NUMBER_FORMATS: dict[str, str] = {
    "货币": "¥#,##0.00",
    "金额": "¥#,##0.00",
    "金额整": "¥#,##0",
    "千分位": "#,##0",
    "两位小数": "0.00",
    "一位小数": "0.0",
    "整数": "0",
    "百分比": "0.0%",
    "百分比整": "0%",
    "日期": "yyyy-mm-dd",
    "月": "yyyy-mm",
    "日期时间": "yyyy-mm-dd hh:mm",
    "时间": "hh:mm",
    "文本": "@",
    "科学计数": "0.00E+00",
    "工时": "0.0",
    "里程": "0.0",
}

#: 白底黑字极简默认：表头不填色、不加粗，只用细框线与文字排版；强调由用户显式要求。
HEADER_FILL = "FFFFFF"

#: 建议的规模上限：超过就别再单表硬塞，拆 sheet 或拆文件。
MAX_ROWS_HINT = 200_000
MAX_COLS_HINT = 30

# --------------------------------------------------------------------------- #
# 一、视图行为：只描述结构开关，不绑定任何业务表名称
# --------------------------------------------------------------------------- #
#: 结构模式 → 视图参数。freeze: header / first_col / corner / None；header 为是否保留表头行。
SHEET_TYPES: dict[str, dict[str, object]] = {
    "plain": {"freeze": "header", "filter": False, "header": True},
    "filter": {"freeze": "header", "filter": True, "header": True},
    "first_col": {"freeze": "first_col", "filter": False, "header": True},
    "grid": {"freeze": "corner", "filter": False, "header": True},
    "free": {"freeze": None, "filter": False, "header": True},
    "no_header": {"freeze": "header", "filter": False, "header": False},
}

#: 通用开关别名 → 结构模式；只放结构词，不出现业务表名称。
_TYPE_ALIASES: dict[str, str] = {
    "default": "plain",
    "neutral": "plain",
    "默认": "plain",
    "通用": "plain",
    "basic": "plain",
    "auto_filter": "filter",
    "autofilter": "filter",
    "筛选": "filter",
    "过滤": "filter",
    "冻结首列": "first_col",
    "首列冻结": "first_col",
    "freeze_col": "first_col",
    "freeze_first_col": "first_col",
    "二维": "grid",
    "网格": "grid",
    "矩阵": "grid",
    "matrix": "grid",
    "不冻结": "free",
    "freeze_none": "free",
    "无表头": "no_header",
    "隐藏表头": "no_header",
    "noheader": "no_header",
    "no_header": "no_header",
}


def resolve_sheet_type(name: str | None) -> dict[str, object]:
    """把任意结构描述解析成视图参数；未知输入返回中性配置（冻结首行、不筛选、保留表头）。"""
    raw = str(name or "").strip()
    if not raw:
        return dict(SHEET_TYPES["plain"])
    key = raw.lower().replace(" ", "_").replace("-", "_")
    alias = _TYPE_ALIASES.get(raw) or _TYPE_ALIASES.get(key)
    if alias and alias in SHEET_TYPES:
        return dict(SHEET_TYPES[alias])
    if raw in SHEET_TYPES:
        return dict(SHEET_TYPES[raw])
    # 未直接命中时，按结构开关语义词组合解析，支持「冻结首列 + 筛选」这类任意描述。
    low = raw.lower()
    result = dict(SHEET_TYPES["plain"])
    if any(token in low for token in ("筛选", "过滤", "filter", "search")):
        result["filter"] = True
    if any(token in low for token in ("首列", "first_col", "freeze_col", "first column")):
        result["freeze"] = "first_col"
    if any(token in low for token in ("网格", "二维", "矩阵", "grid", "matrix", "corner")):
        result["freeze"] = "corner"
    if any(token in low for token in ("不冻结", "无冻结", "freeze_none", "no_freeze", "free")):
        result["freeze"] = None
    if any(token in low for token in ("无表头", "隐藏表头", "no_header", "noheader", "no header")):
        result["header"] = False
    return result


#: 纯数字串（含前导零）看起来像编号：`00123` 一进 Excel 就变 123。
_NUMERIC_ID = re.compile(r"^0\d+$")


def looks_like_id(value: object) -> bool:
    """判断一个值是不是「带前导零的编号」——这种值必须按文本写。"""
    return bool(_NUMERIC_ID.match(str(value or "").strip()))


# --------------------------------------------------------------------------- #
# 二、版式原语：字体 / 字号 / 框线 / 行高
# --------------------------------------------------------------------------- #
SHEET_FONTS: dict[str, str] = {
    "标题": "黑体",
    "表头": "宋体",
    "正文": "宋体",
}

SHEET_SIZES: dict[str, float] = {
    "标题": 14.0,
    "表头": 10.5,
    "正文": 10.5,
    "密排": 9.0,
}

BORDERS: dict[str, tuple[str, str]] = {
    "细": ("hair", "FF000000"),
    "中": ("thin", "FF000000"),
    "无": ("", ""),
}

ROW_HEIGHTS: dict[str, float] = {
    "标题": 30.0,
    "表头": 24.0,
    "数据": 20.0,
    "网格": 32.0,
    "密排": 16.0,
}

HEADER_COLOR = "000000"

# --------------------------------------------------------------------------- #
# 三、版式预设：三档通用结构，不按业务命名
# --------------------------------------------------------------------------- #
SHEET_PRESETS: dict[str, dict[str, object]] = {
    "default": {
        "font": "正文",
        "title_size": "标题",
        "header_size": "表头",
        "body_size": "正文",
        "border": "细",
        "header_fill": HEADER_FILL,
        "header_color": HEADER_COLOR,
        "header_bold": False,
        "header_align": "left",
        "body_align": "left",
        "number_align": "right",
        "wrap": False,
        "freeze": "header",
        "filter": False,
        "title_height": "标题",
        "header_height": "表头",
        "row_height": "数据",
        "landscape": False,
        "fit_width": True,
        "max_width": 42.0,
    },
    "grid": {
        "font": "正文",
        "title_size": "标题",
        "header_size": "表头",
        "body_size": "正文",
        "border": "细",
        "header_fill": HEADER_FILL,
        "header_color": HEADER_COLOR,
        "header_bold": False,
        "header_align": "left",
        "body_align": "left",
        "number_align": "right",
        "wrap": True,
        "freeze": "corner",
        "filter": False,
        "title_height": "标题",
        "header_height": "表头",
        "row_height": "网格",
        "landscape": True,
        "fit_width": True,
        # 双维网格会自动换行，过宽会把整张表横向摊散；18 约容纳九个汉字。
        "max_width": 18.0,
    },
    "compact": {
        "font": "正文",
        "title_size": "表头",
        "header_size": "正文",
        "body_size": "密排",
        "border": "细",
        "header_fill": HEADER_FILL,
        "header_color": HEADER_COLOR,
        "header_bold": False,
        "header_align": "left",
        "body_align": "left",
        "number_align": "right",
        "wrap": False,
        "freeze": "header",
        "filter": False,
        "title_height": "表头",
        "header_height": "数据",
        "row_height": "密排",
        "landscape": False,
        "fit_width": True,
        "max_width": 42.0,
    },
}

#: 版式口语别名 → 预设名；只保留通用结构描述。
SHEET_PRESET_ALIASES: dict[str, str] = {
    "默认": "default",
    "通用": "default",
    "plain": "default",
    "表格": "default",
    "网格": "grid",
    "二维": "grid",
    "矩阵": "grid",
    "grid": "grid",
    "紧凑": "compact",
    "密排": "compact",
    "紧凑型": "compact",
    "compact": "compact",
}


def resolve_preset(name: str | None) -> dict[str, object]:
    """版式名 → 参数；支持任意描述里的结构词，认不出按 `default` 处理。"""
    raw = str(name or "default").strip()
    key = SHEET_PRESET_ALIASES.get(raw) or SHEET_PRESET_ALIASES.get(raw.lower()) or raw
    if key in SHEET_PRESETS:
        return dict(SHEET_PRESETS[key])
    low = raw.lower()
    if any(token in low for token in ("紧凑", "密排", "compact", "dense")):
        return dict(SHEET_PRESETS["compact"])
    if any(token in low for token in ("网格", "二维", "矩阵", "grid", "matrix")):
        return dict(SHEET_PRESETS["grid"])
    return dict(SHEET_PRESETS["default"])