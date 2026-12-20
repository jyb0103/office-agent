"""R82 开源 3D 图标库：从 GitHub microsoft/fluentui-emoji（MIT）打包的 PNG，
按页面文字关键词给真实模板的槽位标题旁补充图标，不改变模板本身的设计语言。

设计要点：
- 图标全部随仓库本地打包，运行时不访问 GitHub；
- 选图按「标题/正文关键词 → 图标」打分，一页内尽量不重复；
- 插入位置优先原标题文字右侧，其次左侧/标题框右侧，并做占位碰撞检测；
  无法安全放置时宁可不放，绝不遮挡模板文字、图片或装饰。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"

# 图标 slug -> microsoft/fluentui-emoji 仓库内路径（用于来源追溯）
ICON_ASSETS: dict[str, str] = {
    "graduation_cap": "assets/Graduation cap/3D/graduation_cap_3d.png",
    "school": "assets/School/3D/school_3d.png",
    "classical_building": "assets/Classical building/3D/classical_building_3d.png",
    "books": "assets/Books/3D/books_3d.png",
    "microscope": "assets/Microscope/3D/microscope_3d.png",
    "backpack": "assets/Backpack/3D/backpack_3d.png",
    "pencil": "assets/Pencil/3D/pencil_3d.png",
    "laptop": "assets/Laptop/3D/laptop_3d.png",
    "globe": "assets/Globe showing asia-australia/3D/globe_showing_asia-australia_3d.png",
    "trophy": "assets/Trophy/3D/trophy_3d.png",
    "rocket": "assets/Rocket/3D/rocket_3d.png",
    "light_bulb": "assets/Light bulb/3D/light_bulb_3d.png",
    "chart_increasing": "assets/Chart increasing/3D/chart_increasing_3d.png",
    "handshake": "assets/Handshake/3D/handshake_3d.png",
    "star": "assets/Star/3D/star_3d.png",
    "calendar": "assets/Calendar/3D/calendar_3d.png",
    "pushpin": "assets/Pushpin/3D/pushpin_3d.png",
    "dumpling": "assets/Dumpling/3D/dumpling_3d.png",
    "steaming_bowl": "assets/Steaming bowl/3D/steaming_bowl_3d.png",
    "pot_of_food": "assets/Pot of food/3D/pot_of_food_3d.png",
    "spaghetti": "assets/Spaghetti/3D/spaghetti_3d.png",
    "cut_of_meat": "assets/Cut of meat/3D/cut_of_meat_3d.png",
    "poultry_leg": "assets/Poultry leg/3D/poultry_leg_3d.png",
    "hot_pepper": "assets/Hot pepper/3D/hot_pepper_3d.png",
    "cooking": "assets/Cooking/3D/cooking_3d.png",
    "chopsticks": "assets/Chopsticks/3D/chopsticks_3d.png",
    "fork_and_knife_with_plate": "assets/Fork and knife with plate/3D/fork_and_knife_with_plate_3d.png",
    "fire": "assets/Fire/3D/fire_3d.png",
    "sparkles": "assets/Sparkles/3D/sparkles_3d.png",
    "herb": "assets/Herb/3D/herb_3d.png",
}

# 关键词 → 图标。只放语义明确的中文/英文词，避免「面」「汤」这类单字误伤。
_ICON_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("graduation_cap", ("毕业", "学位", "学士", "硕士", "录取", "招生", "新生", "开学", "教师", "师资", "教职工", "队伍", "graduation")),
    ("school", ("师范", "学院", "大学", "学校", "校园", "办学", "校风", "学风", "育人", "师院", "campus", "university")),
    ("classical_building", ("历史", "沿革", "建校", "始建于", "起源", "传统", "文化", "古都", "场馆", "地标", "书院", "heritage")),
    ("books", ("藏书", "图书", "课程", "专业", "学科", "教学", "课堂", "教材", "阅读", "书香", "认证", "一流本科")),
    ("microscope", ("科研", "实验室", "实验", "研发", "技术", "重点建设", "硕士点", "科研平台", "仪器", "设备", "总值", "创新")),
    ("backpack", ("学生", "在校生", "学子", "成长", "社团", "实践", "双创", "创新创业", "基地")),
    ("pencil", ("培养", "实训", "技能", "作业", "考试", "练习", "训练")),
    ("laptop", ("智慧校园", "信息化", "人工智能", "计算机", "软件", "网络", "数字化", "科技", "互联网", "电子信息", "仪器设备")),
    ("globe", ("国际化", "开放", "合作", "交流", "世界", "全球", "地图", "版图", "地市", "区域")),
    ("trophy", ("一流", "特色专业", "优势", "荣誉", "获奖", "成果", "业绩", "排名", "50强", "奖项", "称号", "团队", "职称", "国家级")),
    ("rocket", ("发展", "跃升", "未来", "起航", "目标", "规划", "升级", "提速", "增长", "突破")),
    ("light_bulb", ("理念", "思路", "为什么", "亮点", "启示", "智慧", "创新", "策划", "方案")),
    ("chart_increasing", ("数据", "增长", "趋势", "成效", "指标", "统计", "产值", "规模", "比例", "占比", "万元", "亿元")),
    ("handshake", ("合作", "协同", "共建", "支持计划", "帮扶", "产教融合", "校企", "交流", "双师", "双能")),
    ("star", ("亮点", "名片", "推荐", "代表", "必吃", "招牌", "经典", "魅力", "特色")),
    ("calendar", ("1973", "2002", "2021", "2026", "周年", "时间", "阶段", "年份", "北宋", "唐代", "今天", "如今")),
    ("pushpin", ("区位", "位置", "交通", "高铁", "高速", "地址", "路线", "打卡", "寻味", "城市")),
    ("dumpling", ("灌汤包", "小笼包", "蒸饺", "包子", "饺子", "烧麦", "水煎包", "dumpling")),
    ("steaming_bowl", ("烩面", "面条", "拉面", "面食", "焖饼", "牛肉汤", "羊肉汤", "喝汤", "汤馆", "汤鲜", "白汤")),
    ("pot_of_food", ("胡辣汤", "炖菜", "鹅块", "南湾鱼", "炖", "煲", "锅", "卤味", "卤")),
    ("spaghetti", ("面食", "面条", "面片", "手工面", "拉面", "炒面")),
    ("cut_of_meat", ("牛肉", "羊肉", "猪肉", "肉食", "五花", "坛子肉", "牛肉汤", "羊肉汤")),
    ("poultry_leg", ("烧鸡", "桶子鸡", "道口烧鸡", "鸡", "鹅", "鸭", "卤鸡")),
    ("hot_pepper", ("辣", "胡椒", "香辣", "麻辣", "酸辣", "辛香", "香料", "胡辣")),
    ("cooking", ("非遗", "烹饪", "技艺", "制作", "工艺", "厨师", "传承", "老字号", "宴席", "水席", "名菜", "豫菜")),
    ("chopsticks", ("美食", "饮食", "味道", "味觉", "中餐", "吃", "寻味", "烟火", "舌尖", "中原")),
    ("fork_and_knife_with_plate", ("宴席", "全席", "水席", "菜品", "菜式", "凉菜", "热菜", "招牌菜", "名吃")),
    ("fire", ("烟火", "夜市", "人气", "热门", "热度", "爆款", "火爆")),
    ("sparkles", ("亮点", "特色", "魅力", "推荐", "名片", "必吃", "惊艳", "颜值")),
    ("herb", ("食材", "香料", "药材", "原产地", "特产", "小麦", "面粉", "黄花菜", "粉条", "木耳", "萝卜", "种植", "农业")),
]

_THEME_FALLBACKS: dict[str, tuple[str, ...]] = {
    "school": ("graduation_cap", "school", "books", "trophy", "light_bulb", "rocket", "microscope", "handshake"),
    "food": ("dumpling", "steaming_bowl", "pot_of_food", "hot_pepper", "cooking", "chopsticks", "sparkles", "fire"),
    "business": ("chart_increasing", "light_bulb", "handshake", "star", "rocket", "trophy"),
    "general": ("star", "light_bulb", "chart_increasing", "sparkles", "handshake", "rocket"),
}

_FOOD_DETECT = ("美食", "餐饮", "菜", "面条", "烩面", "胡辣汤", "灌汤包", "水席", "烧鸡", "小吃", "味道", "烹饪", "食材")
_SCHOOL_DETECT = ("师范", "学院", "大学", "学校", "校园", "招生", "专业", "在校生", "教职工", "育人")


def detect_theme(*texts: str) -> str:
    """根据整份 PPT 的标题/正文猜主题，用于无关键词命中时的兜底图标序列。"""
    hay = "\n".join(str(t or "") for t in texts)
    food_hits = sum(1 for k in _FOOD_DETECT if k in hay)
    school_hits = sum(1 for k in _SCHOOL_DETECT if k in hay)
    if food_hits >= 2 and food_hits >= school_hits:
        return "food"
    if school_hits >= 1:
        return "school"
    if any(k in hay for k in ("营销", "电商", "公司", "项目", "汇报", "方案", "品牌")):
        return "business"
    return "general"


def icon_path(slug: str) -> Path | None:
    p = ICON_DIR / f"{slug}.png"
    return p if p.is_file() else None


def pick_icon(*texts: str, theme: str = "general", used: set[str] | None = None) -> str | None:
    """按文本关键词打分选一个图标；尽量避开 used，返回存在的图标 slug。"""
    used = used or set()
    hay = "\n".join(str(t or "") for t in texts)
    scores: list[tuple[float, str]] = []
    for slug, keywords in _ICON_KEYWORDS:
        if icon_path(slug) is None:
            continue
        score = 0.0
        for kw in keywords:
            low = kw.lower()
            cnt = hay.lower().count(low)
            if cnt:
                score += 1.8 + min(len(kw), 6) * 0.25 + (cnt - 1) * 0.3
        if score > 0:
            scores.append((score, slug))
    scores.sort(key=lambda x: (-x[0], x[1]))
    for _, slug in scores:
        if slug not in used:
            return slug
    for slug in _THEME_FALLBACKS.get(theme, _THEME_FALLBACKS["general"]):
        if slug not in used and icon_path(slug) is not None:
            return slug
    for slug, _ in scores:
        if slug not in used:
            return slug
    return None


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw <= bx - pad
        or bx + bw <= ax - pad
        or ay + ah <= by - pad
        or by + bh <= ay - pad
    )


def _overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return x * y


def _inside(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return (
        ix >= ox - pad
        and iy >= oy - pad
        and ix + iw <= ox + ow + pad
        and iy + ih <= oy + oh + pad
    )


def _estimate_text_width(text: str, pt: float) -> float:
    total = 0.0
    for ch in str(text or ""):
        if ch in " \t":
            total += 0.35
        elif ord(ch) < 128:
            total += 0.62 if ch.isdigit() or ch.isupper() else 0.56
        else:
            total += 1.05
    return total * max(pt, 10.0) / 72.0 * 1.05


def _text_start_x(shape: Any, box_left: float, box_w: float, text_w: float) -> float:
    align = None
    try:
        for p in shape.text_frame.paragraphs:
            if p.alignment is not None:
                align = str(p.alignment).upper()
                break
    except Exception:  # noqa: BLE001
        align = None
    if align and "CENTER" in align:
        return box_left + max(0.0, (box_w - text_w) / 2.0)
    if align and "RIGHT" in align:
        return box_left + max(0.0, box_w - text_w)
    return box_left


def _candidate_ok(
    cand: tuple[float, float, float, float],
    *,
    slide_w: float,
    slide_h: float,
    heading: dict[str, Any],
    body: dict[str, Any],
    leaf_shapes: list[tuple[Any, float, float, float, float]],
    placed: list[tuple[float, float, float, float]],
) -> bool:
    x, y, w, h = cand
    if x < 0.22 or y < 0.15 or x + w > slide_w - 0.22 or y + h > slide_h - 0.15:
        return False
    for p in placed:
        if _rects_overlap(cand, p, pad=0.04):
            return False
    h_shape = heading.get("shape")
    b_shape = body.get("shape")
    h_box = (float(heading["left"]), float(heading["top"]), float(heading["width"]), float(heading["height"]))
    b_box = (float(body["left"]), float(body["top"]), float(body["width"]), float(body["height"]))
    h_center = (h_box[0] + h_box[2] / 2.0, h_box[1] + h_box[3] / 2.0)
    area = max(w * h, 1e-6)
    for sh, al, at, aw, ah in leaf_shapes:
        if sh is h_shape or sh is b_shape:
            continue
        try:
            el = sh._element  # noqa: SLF001
        except Exception:  # noqa: BLE001
            el = None
        if el is not None and (el is getattr(h_shape, "_element", None) or el is getattr(b_shape, "_element", None)):
            continue
        bbox = (al, at, aw, ah)
        if not _rects_overlap(cand, bbox):
            continue
        # 文本形状：除标题/正文外，任何非空文字都不能压
        try:
            has_text = bool(getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip())
        except Exception:  # noqa: BLE001
            has_text = False
        if has_text:
            return False
        # 线条/箭头/图片/图表/表格一律不可压
        try:
            st_name = str(sh.shape_type).upper()
        except Exception:  # noqa: BLE001
            st_name = ""
        try:
            has_pic = bool(getattr(sh, "has_chart", False) or getattr(sh, "has_table", False))
        except Exception:  # noqa: BLE001
            has_pic = False
        if has_pic or any(tag in st_name for tag in ("PICTURE", "CHART", "TABLE", "LINE", "FREEFORM", "GROUP")):
            return False
        # 装饰矩形/卡片底：只有当它完整包住候选图标且也包住标题中心时才视作容器底允许叠放
        container = _inside(bbox, cand, pad=0.03) and (
            bbox[0] - 0.02 <= h_center[0] <= bbox[0] + bbox[2] + 0.02
            and bbox[1] - 0.02 <= h_center[1] <= bbox[1] + bbox[3] + 0.02
        )
        if container:
            continue
        if _overlap_area(cand, bbox) / area > 0.12:
            return False
    return True


def inject_slot_icons(
    slide: Any,
    slot_texts: list[tuple[dict[str, Any], str, str]],
    leaf_shapes: list[tuple[Any, float, float, float, float]],
    *,
    slide_w: float,
    slide_h: float,
    theme: str = "general",
    page_title: str = "",
    max_icons: int = 6,
) -> list[str]:
    """给已填充的「小标题 + 正文」槽位标题旁插入开源 3D 图标。

    `slot_texts`: [(slot, head_text, body_text)]，slot 为 `_analyze_content_slide` 的槽位字典。
    返回成功插入的图标 slug 列表（供统计/测试）。
    """
    placed: list[tuple[float, float, float, float]] = []
    used: set[str] = set()
    added: list[str] = []
    try:
        from pptx.util import Inches
    except Exception:  # noqa: BLE001
        return added

    for slot, head_text, body_text in slot_texts:
        if len(added) >= max_icons:
            break
        h = slot.get("h")
        b = slot.get("b")
        if not h or not b:
            continue
        head = str(head_text or "").strip()
        if not head:
            continue
        slug = pick_icon(head, body_text, theme=theme, used=used)
        if not slug:
            continue
        path = icon_path(slug)
        if path is None:
            continue
        h_top = float(h["top"])
        h_left = float(h["left"])
        h_w = float(h["width"])
        h_h = max(float(h["height"]), 0.28)
        b_top = float(b["top"])
        gap = (b_top - h_top) if b_top > h_top else h_h
        size = min(0.44, max(0.26, min(h_h * 0.95, gap - 0.03)))
        pt = float(h.get("size") or 0.0)
        if pt <= 0 or pt < 12:
            pt = 20.0 if len(head) <= 8 else 18.0
        text_w = min(max(_estimate_text_width(head, pt), 0.25), max(h_w, 0.4) + 0.6)
        start_x = _text_start_x(h["shape"], h_left, h_w, text_w)
        y = h_top + max(0.0, (min(h_h, gap) - size) / 2.0)
        # 依次尝试：标题文字右侧 → 左侧 → 标题框右侧
        candidates = [
            (start_x + text_w + 0.10, y),
            (start_x - size - 0.10, y),
            (h_left + h_w + 0.08, h_top + max(0.0, (h_h - size) / 2.0)),
        ]
        chosen = None
        for cx, cy in candidates:
            cand = (round(cx, 3), round(cy, 3), round(size, 3), round(size, 3))
            if _candidate_ok(
                cand,
                slide_w=slide_w,
                slide_h=slide_h,
                heading=h,
                body=b,
                leaf_shapes=leaf_shapes,
                placed=placed,
            ):
                chosen = cand
                break
        if chosen is None:
            continue
        try:
            pic = slide.shapes.add_picture(
                str(path), Inches(chosen[0]), Inches(chosen[1]), Inches(chosen[2]), Inches(chosen[3])
            )
            try:
                pic.name = f"oa_icon_{slug}"
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            logger.info("ppt icon insert failed slide=%s slug=%s err=%s", page_title, slug, exc)
            continue
        placed.append(chosen)
        used.add(slug)
        added.append(slug)
    return added