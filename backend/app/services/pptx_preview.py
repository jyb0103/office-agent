"""PPTX 只读预览：把每页幻灯片按形状坐标还原成 HTML/CSS。

为什么自己转 HTML，而不是找 LibreOffice / PowerPoint：
- 部署机器上不一定装了 Office；预览只读，不应该为了看一眼就拉起重量级进程；
- python-pptx 已经能读出形状几何、文字、颜色、图片与表格，足够还原到「和原稿九成以上相似」；
- 尺寸全部按幻灯片宽高的百分比定位，字号按容器查询单位（cqw）等比缩放，
  右栏内嵌与大窗预览都能自适应，不出现横向滚动条。

安全边界：所有文本都经过 html.escape；颜色只输出标准 #rrggbb；图片只接受常见位图类型并转
data URL；不输出 script/style/iframe/svg。前端还会再过一遍 sanitizeHtml。
"""

from __future__ import annotations

import base64
import html
import math
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

_FONT_FALLBACK = "'Microsoft YaHei','PingFang SC','Segoe UI',sans-serif"
_MAX_IMAGE_BYTES = 4 * 1024 * 1024
_MAX_TOTAL_IMAGE_BYTES = 24 * 1024 * 1024
_ALLOWED_IMAGE_MIME = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/gif": "image/gif",
    "image/webp": "image/webp",
    "image/bmp": "image/bmp",
}
_ALIGN_MAP = {
    PP_ALIGN.LEFT: "left",
    PP_ALIGN.CENTER: "center",
    PP_ALIGN.RIGHT: "right",
    PP_ALIGN.JUSTIFY: "justify",
    PP_ALIGN.DISTRIBUTE: "justify",
}


class PptxPreviewError(Exception):
    """PPTX 解析失败：由调用方转成 FILE_PARSE_ERROR。"""


def render_pptx_preview(path: Path, filename: str = "") -> str:
    """把一个 .pptx 渲染成可注入页面的 HTML（含页头与逐页幻灯片）。"""
    try:
        presentation = Presentation(str(path))
    except Exception as exc:  # noqa: BLE001 - 第三方库的异常类型不稳定
        raise PptxPreviewError(f"PPTX 预览失败：{exc}") from exc

    slide_w = int(presentation.slide_width or 12_192_000)
    slide_h = int(presentation.slide_height or 6_858_000)
    slides = list(presentation.slides)
    ratio = _ratio_label(slide_w, slide_h)
    title = html.escape(filename or path.name)
    budget = [0]

    cards: list[str] = []
    for index, slide in enumerate(slides, start=1):
        bg = _slide_background(slide) or "#ffffff"
        body = _slide_shapes(slide, slide_w, slide_h, bg, budget)
        cards.append(
            f'<section class="ppt-slide-card" data-slide="{index}">'
            f'<div class="ppt-slide" style="position:relative;width:100%;'
            f"aspect-ratio:{slide_w} / {slide_h};overflow:hidden;"
            f'container-type:inline-size;background:{bg};">{body}</div>'
            f'<div class="ppt-slide-card__caption"><span>第 {index} 页</span>'
            f'<span>{len(slides)} 页中的第 {index} 页</span></div>'
            f"</section>"
        )

    return (
        f'<article class="ppt-preview" data-ppt-slides="{len(slides)}">'
        f'<header class="ppt-preview__head"><div class="ppt-preview__title">'
        f"<strong>{title}</strong>"
        f"<span>PPT 演示文稿 · {len(slides)} 页 · {ratio}</span></div>"
        f'<span class="ppt-preview__hint">只读预览 · 本机解析</span></header>'
        f'<div class="ppt-preview__stack">{"".join(cards)}</div>'
        f"</article>"
    )


def _ratio_label(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "16:9"
    value = width / height
    for label, target in (("16:9", 16 / 9), ("4:3", 4 / 3), ("16:10", 1.6)):
        if abs(value - target) < 0.03:
            return label
    return f"{value:.2f}:1"


def _rgb_hex(color: Any) -> str | None:
    """RGBColor → #rrggbb；主题色/空色直接返回 None（不猜）。"""
    try:
        raw = str(color.rgb).strip().lstrip("#")
    except Exception:  # noqa: BLE001
        return None
    if len(raw) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in raw):
        return f"#{raw.lower()}"
    return None


def _luminance(hex_color: str) -> float:
    raw = hex_color.lstrip("#")
    if len(raw) != 6:
        return 1.0
    try:
        r, g, b = (int(raw[i : i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return 1.0

    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def _slide_background(slide: Any) -> str | None:
    try:
        fill = slide.background.fill
        if int(fill.type or 0) == 1:  # MSO_FILL.SOLID
            return _rgb_hex(fill.fore_color)
        if int(fill.type or 0) == 3:  # MSO_FILL.GRADIENT
            stops = list(fill.gradient_stops)
            if stops:
                return _rgb_hex(stops[0].color)
    except Exception:  # noqa: BLE001 - 无背景/主题背景走默认
        pass
    return None


def _slide_shapes(slide: Any, slide_w: int, slide_h: int, bg: str, budget: list[int]) -> str:
    parts: list[str] = []
    for shape in slide.shapes:
        try:
            parts.append(_shape_html(shape, slide_w, slide_h, bg, budget))
        except Exception:  # noqa: BLE001 - 单个形状异常不能拖垮整页
            continue
    return "".join(part for part in parts if part)


def _pct(value: float, total: float) -> str:
    if total <= 0:
        return "0%"
    return f"{value / total * 100:.3f}%"


def _cqw(value_emu: float, slide_w: int) -> str:
    """EMU 长度转 cqw（容器宽度百分比）：1cqw = 幻灯片宽度的 1%。"""
    if slide_w <= 0:
        return "0cqw"
    return f"{max(0.0, value_emu) / slide_w * 100:.3f}cqw"


def _shape_html(shape: Any, slide_w: int, slide_h: int, bg: str, budget: list[int]) -> str:
    shape_type = shape.shape_type
    if shape_type == MSO_SHAPE_TYPE.LINE:
        return _line_html(shape, slide_w, slide_h)
    if shape_type == MSO_SHAPE_TYPE.PICTURE:
        return _picture_html(shape, slide_w, slide_h, budget)
    if getattr(shape, "has_table", False) and shape.has_table:
        return _table_html(shape, slide_w, slide_h, bg)

    if shape.has_text_frame or _has_fill(shape) or _line_style(shape):
        return _box_html(shape, slide_w, slide_h, bg)
    return ""


def _position_style(shape: Any, slide_w: int, slide_h: int) -> str:
    left = float(shape.left or 0)
    top = float(shape.top or 0)
    width = float(shape.width or 0)
    height = float(shape.height or 0)
    style = (
        f"position:absolute;left:{_pct(left, slide_w)};top:{_pct(top, slide_h)};"
        f"width:{_pct(width, slide_w)};height:{_pct(height, slide_h)};box-sizing:border-box;"
    )
    rotation = float(getattr(shape, "rotation", 0.0) or 0.0)
    if abs(rotation) > 0.01:
        style += f"transform:rotate({rotation:.2f}deg);"
    return style


def _has_fill(shape: Any) -> bool:
    try:
        fill_type = int(shape.fill.type or 0)
        return fill_type in (1, 3, 2)
    except Exception:  # noqa: BLE001
        return False


def _shape_fill(shape: Any) -> str | None:
    try:
        fill = shape.fill
        fill_type = int(fill.type or 0)
        if fill_type == 1:
            return _rgb_hex(fill.fore_color)
        if fill_type == 3:
            stops = list(fill.gradient_stops)
            if stops:
                return _rgb_hex(stops[0].color)
    except Exception:  # noqa: BLE001
        pass
    return None


def _line_style(shape: Any) -> tuple[str, float] | None:
    """返回 (颜色, 宽度 EMU)；无描边/背景色返回 None。"""
    try:
        line = shape.line
        color = _rgb_hex(line.color)
        if color is None:
            return None
        width = float(line.width or 0)
        if width <= 0:
            width = 12_700.0
        return color, width
    except Exception:  # noqa: BLE001
        return None


def _border_radius(shape: Any) -> str:
    try:
        kind = str(shape.auto_shape_type or "")
    except Exception:  # noqa: BLE001
        kind = ""
    upper = kind.upper()
    if "ROUNDED" in upper:
        return "1.04cqw"
    if "OVAL" in upper or "ELLIPSE" in upper:
        return "50%"
    return "0"


def _box_html(shape: Any, slide_w: int, slide_h: int, bg: str) -> str:
    style = _position_style(shape, slide_w, slide_h)
    fill = _shape_fill(shape)
    line = _line_style(shape)
    if fill:
        style += f"background:{fill};"
    if line:
        color, width = line
        thickness = max(0.08, width / 12700.0 / (slide_w / 12700.0) * 100)
        style += f"border:{thickness:.3f}cqw solid {color};"
    radius = _border_radius(shape)
    if radius != "0":
        style += f"border-radius:{radius};"
    if not shape.has_text_frame:
        return f'<div style="{style}"></div>'

    frame = shape.text_frame
    text_html = _text_frame_html(frame, slide_w, bg)
    if not text_html:
        return f'<div style="{style}"></div>'

    # 文本框边距与垂直对齐：按 PowerPoint 的 text frame 属性还原。
    margin_left = float(getattr(frame, "margin_left", 0) or 0)
    margin_right = float(getattr(frame, "margin_right", 0) or 0)
    margin_top = float(getattr(frame, "margin_top", 0) or 0)
    margin_bottom = float(getattr(frame, "margin_bottom", 0) or 0)
    style += (
        f"padding:{_cqw(margin_top, slide_w)} {_cqw(margin_right, slide_w)} "
        f"{_cqw(margin_bottom, slide_w)} {_cqw(margin_left, slide_w)};"
        "display:flex;flex-direction:column;overflow:hidden;"
    )
    anchor = frame.vertical_anchor
    if anchor == MSO_ANCHOR.MIDDLE:
        style += "justify-content:center;"
    elif anchor == MSO_ANCHOR.BOTTOM:
        style += "justify-content:flex-end;"
    else:
        style += "justify-content:flex-start;"
    return f'<div style="{style}">{text_html}</div>'


def _text_frame_html(frame: Any, slide_w: int, bg: str) -> str:
    slide_width_pt = max(1.0, slide_w / 12700.0)
    default_color = "#111827" if _luminance(bg) > 0.45 else "#ffffff"
    paragraphs: list[str] = []
    for paragraph in frame.paragraphs:
        runs_html, plain = _paragraph_runs(
            paragraph, slide_width_pt, default_color
        )
        text = (plain or "").strip()
        if not text and not runs_html.strip():
            continue
        align = _ALIGN_MAP.get(paragraph.alignment, "left")
        style = f"margin:0;text-align:{align};word-break:break-word;overflow-wrap:anywhere;"
        space_before = _spacing_pt(paragraph.space_before)
        space_after = _spacing_pt(paragraph.space_after)
        if space_before:
            style += f"margin-top:{space_before / slide_width_pt * 100:.3f}cqw;"
        if space_after:
            style += f"margin-bottom:{space_after / slide_width_pt * 100:.3f}cqw;"
        line_spacing = paragraph.line_spacing
        if isinstance(line_spacing, float) and line_spacing > 0:
            style += f"line-height:{max(1.0, line_spacing):.2f};"
        elif line_spacing is not None and hasattr(line_spacing, "pt"):
            # 固定行距：折算成相对字号的行高，避免不同字号互相挤压。
            first_size = _paragraph_font_pt(paragraph)
            ratio = max(1.0, float(line_spacing.pt) / max(1.0, first_size)) if first_size else 1.2
            style += f"line-height:{ratio:.2f};"
        else:
            style += "line-height:1.3;"
        paragraphs.append(f'<p style="{style}">{runs_html or html.escape(text)}</p>')
    return "".join(paragraphs)


def _paragraph_font_pt(paragraph: Any) -> float | None:
    for run in paragraph.runs:
        size = getattr(run.font, "size", None)
        if size is not None:
            return float(size.pt)
    size = getattr(paragraph.font, "size", None)
    return float(size.pt) if size is not None else None


def _spacing_pt(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        return max(0.0, float(value.pt))
    except Exception:  # noqa: BLE001
        return 0.0


def _paragraph_runs(
    paragraph: Any, slide_width_pt: float, default_color: str
) -> tuple[str, str]:
    parts: list[str] = []
    plain: list[str] = []
    # 段落级默认字号：run 没写时继承它；再没有就按 18pt。
    fallback_pt = _paragraph_font_pt(paragraph) or 18.0
    for run in paragraph.runs:
        text = run.text or ""
        plain.append(text)
        if not text:
            continue
        parts.append(_run_html(run, fallback_pt, slide_width_pt, default_color))
    if not parts and getattr(paragraph, "text", ""):
        text = paragraph.text
        plain.append(text)
        size_cqw = fallback_pt / slide_width_pt * 100
        parts.append(
            f'<span style="font-size:{size_cqw:.3f}cqw;color:{default_color};">'
            f"{html.escape(text)}</span>"
        )
    return "".join(parts), "".join(plain)


def _run_html(run: Any, fallback_pt: float, slide_width_pt: float, default_color: str) -> str:
    font = run.font
    size = getattr(font, "size", None)
    size_pt = float(size.pt) if size is not None else fallback_pt
    color = _rgb_hex(font.color) or default_color
    style = f"font-size:{size_pt / slide_width_pt * 100:.3f}cqw;color:{color};"
    if font.bold is True:
        style += "font-weight:700;"
    elif font.bold is False:
        style += "font-weight:400;"
    if font.italic:
        style += "font-style:italic;"
    if font.underline:
        style += "text-decoration:underline;"
    family = str(font.name or "").strip()
    if family:
        safe_family = family.replace("'", "").replace('"', "").replace(";", "")[:64]
        if any(token in safe_family.lower() for token in ("math", "cambria", "times")):
            style += f"font-family:'{safe_family}',{_FONT_FALLBACK};"
        else:
            style += f"font-family:'{safe_family}',{_FONT_FALLBACK};"
    # 文本里的换行在 PowerPoint 里是软换行；转成 <br/> 才能保住行。
    pieces: list[str] = []
    for line_index, line in enumerate(str(run.text or "").split("\n")):
        if line_index:
            pieces.append("<br/>")
        pieces.append(html.escape(line))
    return f'<span style="{style}">{"".join(pieces)}</span>'


def _line_html(shape: Any, slide_w: int, slide_h: int) -> str:
    left = float(shape.left or 0)
    top = float(shape.top or 0)
    width = float(shape.width or 0)
    height = float(shape.height or 0)
    if width <= 0 and height <= 0:
        return ""
    xfrm = None
    try:
        xfrm = shape._element.spPr.xfrm  # noqa: SLF001 - python-pptx 未暴露翻转属性
    except Exception:  # noqa: BLE001
        xfrm = None
    flip_h = bool(xfrm is not None and str(xfrm.get("flipH")) in ("1", "true", "True"))
    flip_v = bool(xfrm is not None and str(xfrm.get("flipV")) in ("1", "true", "True"))
    x1, x2 = (left + width, left) if flip_h else (left, left + width)
    y1, y2 = (top + height, top) if flip_v else (top, top + height)
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length <= 0:
        return ""
    angle = math.degrees(math.atan2(dy, dx))
    color, width_emu = _line_style(shape) or ("#111827", 12_700.0)
    thickness = max(0.08, width_emu / 12700.0 / (slide_w / 12700.0) * 100)
    style = (
        f"position:absolute;left:{_pct(x1, slide_w)};top:{_pct(y1, slide_h)};"
        f"width:{_pct(length, slide_w)};height:0;box-sizing:border-box;"
        f"border-top:{thickness:.3f}cqw solid {color};"
        f"transform:rotate({angle:.3f}deg);transform-origin:0 0;"
    )
    return f'<div style="{style}"></div>'


def _picture_html(shape: Any, slide_w: int, slide_h: int, budget: list[int]) -> str:
    style = _position_style(shape, slide_w, slide_h) + "object-fit:fill;display:block;"
    try:
        image = shape.image
        raw_mime = str(image.content_type or "").lower().strip()
        mime = _ALLOWED_IMAGE_MIME.get(raw_mime)
        blob = image.blob
        if (
            mime is None
            or not blob
            or len(blob) > _MAX_IMAGE_BYTES
            or budget[0] + len(blob) > _MAX_TOTAL_IMAGE_BYTES
        ):
            return _image_placeholder(shape, slide_w, slide_h)
        budget[0] += len(blob)
        data = base64.b64encode(blob).decode("ascii")
        src = f"data:{mime};base64,{data}"
        return f'<img src="{src}" alt="" style="{style}" draggable="false"/>'
    except Exception:  # noqa: BLE001 - 图片损坏/不支持格式不拖垮整页
        return _image_placeholder(shape, slide_w, slide_h)


def _image_placeholder(shape: Any, slide_w: int, slide_h: int) -> str:
    style = (
        _position_style(shape, slide_w, slide_h)
        + "border:1px dashed rgba(148,163,184,.55);display:flex;align-items:center;"
        "justify-content:center;color:rgba(148,163,184,.9);font-size:1.2cqw;"
    )
    return f'<div style="{style}">图片</div>'


def _table_html(shape: Any, slide_w: int, slide_h: int, bg: str) -> str:
    table = shape.table
    col_widths: list[float] = []
    for column in table.columns:
        try:
            col_widths.append(float(column.width or 0))
        except Exception:  # noqa: BLE001
            col_widths.append(0.0)
    total_width = sum(col_widths) or float(shape.width or 1)
    style = _position_style(shape, slide_w, slide_h) + "overflow:hidden;"
    rows_html: list[str] = []
    slide_width_pt = max(1.0, slide_w / 12700.0)
    default_color = "#111827" if _luminance(bg) > 0.45 else "#ffffff"

    for row in table.rows:
        cells_html: list[str] = []
        for col_index, cell in enumerate(row.cells):
            if getattr(cell, "is_spanned", False):
                continue
            rowspan = int(getattr(cell, "span_height", 1) or 1) if getattr(cell, "is_merge_origin", False) else 1
            colspan = int(getattr(cell, "span_width", 1) or 1) if getattr(cell, "is_merge_origin", False) else 1
            fill = "#ffffff"
            try:
                if int(cell.fill.type or 0) == 1:
                    fill = _rgb_hex(cell.fill.fore_color) or fill
            except Exception:  # noqa: BLE001
                pass
            text_color = default_color
            bold = False
            body_parts: list[str] = []
            for paragraph in cell.text_frame.paragraphs:
                run_bits: list[str] = []
                for run in paragraph.runs:
                    if not run.text:
                        continue
                    run_color = _rgb_hex(run.font.color)
                    if run_color:
                        text_color = run_color
                    if run.font.bold is True:
                        bold = True
                    run_bits.append(html.escape(run.text))
                line = "".join(run_bits) or html.escape(paragraph.text or "")
                if line:
                    body_parts.append(line)
            align = _ALIGN_MAP.get(
                cell.text_frame.paragraphs[0].alignment if cell.text_frame.paragraphs else None,
                "left",
            )
            cell_style = (
                f"border:0.12cqw solid rgba(128,128,128,.38);padding:0.45cqw 0.6cqw;"
                f"background:{fill};color:{text_color};text-align:{align};vertical-align:middle;"
                f"font-size:{1.35:.2f}cqw;line-height:1.3;overflow-wrap:anywhere;"
                + ("font-weight:700;" if bold else "")
            )
            spans = (
                (f' rowspan="{rowspan}"' if rowspan > 1 else "")
                + (f' colspan="{colspan}"' if colspan > 1 else "")
            )
            cells_html.append(
                f'<td{spans} style="{cell_style}">{"<br/>".join(body_parts)}</td>'
            )
        rows_html.append(f"<tr>{''.join(cells_html)}</tr>")

    colgroup = "".join(
        f'<col style="width:{max(0.0, width) / total_width * 100:.2f}%"/>'
        for width in col_widths
    )
    table_style = (
        "width:100%;height:100%;border-collapse:collapse;table-layout:fixed;"
        f"font-family:{_FONT_FALLBACK};"
    )
    return (
        f'<div style="{style}"><table style="{table_style}">'
        f"<colgroup>{colgroup}</colgroup><tbody>{''.join(rows_html)}</tbody></table></div>"
    )


__all__ = ["PptxPreviewError", "render_pptx_preview"]