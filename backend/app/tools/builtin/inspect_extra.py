"""扩展体检工具：text.stats / table.profile / doc.headings / image.batch_inspect。

四个都是**只读**能力，不产生文件、不改素材：先把「这东西到底是什么形状」
量清楚，再决定用哪条加工线。之前这些判断都塞在 code.run_python 里，
每量一次就要跑一段一次性脚本——脚本写错、路径拼错都是常见翻车点。

参数统一用 `files`（素材文件名列表），不传就是本轮全部上传素材。
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from pathlib import Path
from typing import Any

from ...core.utils import count_chars
from ..spec import ToolContext, tool

# 中文按 2–4 字块粗分：不引第三方分词库，胜在零依赖、结果稳定。
# 只是为了看「这份材料反复在讲什么」，不是做语言学分析。
_CN_CHUNK = re.compile(r"[\u4e00-\u9fa5]{2,4}")
_EN_WORD = re.compile(r"[A-Za-z][A-Za-z'-]{1,}")
_SENTENCE = re.compile(r"[。！？!?；;\n]+")

# 这些词在任何办公材料里都高频，排进高频词只会挡路。
_STOPWORDS = {
    "我们",
    "可以",
    "需要",
    "如果",
    "这个",
    "那个",
    "以及",
    "进行",
    "相关",
    "通过",
    "根据",
    "对于",
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
}


def _text_of(ctx: ToolContext, upload: Any) -> str:
    """取素材正文：优先解析后的纯文本，没有再退回原文件读。"""
    text = ""
    if getattr(upload, "text_path", "") and ctx.storage.exists(upload.text_path):
        text = ctx.storage.read_text(upload.text_path)
    return text or ""


def _pick(ctx: ToolContext, files: list[str] | None) -> list[Any]:
    return ctx.find_uploads(files)


@tool(
    "text.stats",
    "统计素材正文的规模与用词：字数、段落数、句子数、平均句长、高频词。"
    "用户问「这份材料多长」「主要在讲什么」「是不是太啰嗦」时先用它，"
    "不要靠肉眼估。只读，不改文件。",
    risk="low",
)
def text_stats(
    ctx: ToolContext, files: list[str] | None = None, top: int = 12
) -> dict[str, Any]:
    uploads = _pick(ctx, files)
    if not uploads:
        # 名字对不上和「这一轮真没有素材」是两回事：模型常把刚生成的产物名
        # 当成素材名传进来（2026-12-15 真跑：统计
        # meeting_notes_产品周会摘要….docx），回「没有素材」会让它以为上传丢了。
        wanted = [name for name in (files or []) if str(name).strip()]
        available = [item.filename for item in ctx.uploads]
        if wanted and available:
            note = (
                f"没找到这些素材：{'、'.join(wanted)}。"
                f"本轮可统计的是：{'、'.join(available)}；"
                "刚生成的产物不是素材，要量它请直接看文件。"
            )
        elif wanted:
            note = (
                f"没找到这些素材：{'、'.join(wanted)}；本轮也没有上传任何文件。"
            )
        else:
            note = "这一轮没有可读的素材：先让用户上传文件，或指名要统计哪一份。"
        return {"ok": False, "note": note}
    limit = max(3, min(int(top or 12), 30))
    items: list[dict[str, Any]] = []
    for upload in uploads:
        text = _text_of(ctx, upload)
        if not text.strip():
            items.append({"filename": upload.filename, "readable": False, "note": "没有解析出正文"})
            continue
        paragraphs = [line.strip() for line in text.split("\n") if line.strip()]
        sentences = [piece.strip() for piece in _SENTENCE.split(text) if piece.strip()]
        words = Counter(
            token.lower() for token in _EN_WORD.findall(text) if token.lower() not in _STOPWORDS
        )
        words.update(
            token
            for token in _CN_CHUNK.findall(text)
            if token not in _STOPWORDS and len(token) >= 2
        )
        items.append(
            {
                "filename": upload.filename,
                "readable": True,
                "chars": count_chars(text),
                "paragraphs": len(paragraphs),
                "sentences": len(sentences),
                "avgSentenceChars": round(len(text) / max(1, len(sentences)), 1),
                "topWords": [{"word": word, "count": count} for word, count in words.most_common(limit)],
            }
        )
    return {"ok": True, "files": items, "note": "高频词按 2–4 字中文块与英文单词粗分，用来判断主题，不是分词结果。"}


@tool(
    "table.profile",
    "体检表格文件（xlsx / csv）：工作表名、行数、列名、每列的空值率与类型倾向。"
    "要汇总、去重或做透视之前先跑一遍，别把「这一列其实是文本」当成数字去算。只读。",
    risk="low",
)
def table_profile(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    uploads = _pick(ctx, files)
    if not uploads:
        return {"ok": False, "note": "没有可体检的表格：先确认用户上传的是 xlsx 或 csv。"}
    results: list[dict[str, Any]] = []
    for upload in uploads:
        ext = (upload.ext or "").lower().lstrip(".")
        try:
            if ext == "csv":
                raw = Path(upload.path).read_bytes().decode("utf-8-sig", errors="replace")
                rows = list(csv.reader(io.StringIO(raw)))
                header = rows[0] if rows else []
                body = rows[1:]
                profile = _column_profile(header, body)
                results.append(
                    {
                        "filename": upload.filename,
                        "sheet": "(csv)",
                        "rowCount": len(body),
                        "columns": profile,
                        "truncated": False,
                    }
                )
            elif ext in ("xlsx", "xlsm"):
                from openpyxl import load_workbook

                workbook = load_workbook(io.BytesIO(Path(upload.path).read_bytes()), read_only=True, data_only=True)
                sheets: list[dict[str, Any]] = []
                for sheet in workbook.worksheets[:5]:
                    rows: list[list[Any]] = []
                    for index, row in enumerate(sheet.iter_rows(values_only=True)):
                        if index >= 500:
                            break
                        rows.append(list(row))
                    header = [str(value) if value is not None else "" for value in (rows[0] if rows else [])]
                    body = [[cell for cell in row] for row in rows[1:]]
                    sheets.append(
                        {
                            "sheet": sheet.title,
                            "rowCount": sheet.max_row - 1 if sheet.max_row else 0,
                            "columns": _column_profile(header, body),
                            "truncated": (sheet.max_row or 0) > len(rows),
                        }
                    )
                results.append({"filename": upload.filename, "sheets": sheets})
            else:
                results.append({"filename": upload.filename, "ok": False, "note": f"{ext or '未知格式'} 不是表格文件"})
        except Exception as reason:  # 坏文件不该把整个调用打挂
            results.append({"filename": upload.filename, "ok": False, "note": f"读不出来：{reason}"})
    return {"ok": True, "files": results}


def _column_profile(header: list[str], body: list[list[Any]]) -> list[dict[str, Any]]:
    columns: list[dict[str, Any]] = []
    width = max([len(header)] + [len(row) for row in body]) if (header or body) else 0
    for index in range(width):
        name = header[index] if index < len(header) and header[index] else f"第 {index + 1} 列"
        values = [row[index] for row in body if index < len(row)]
        filled = [value for value in values if value not in (None, "")]
        numeric = 0
        for value in filled:
            if isinstance(value, (int, float)):
                numeric += 1
            elif isinstance(value, str) and re.fullmatch(r"-?\d+(\.\d+)?", value.strip()):
                numeric += 1
        columns.append(
            {
                "name": name,
                "empty": len(values) - len(filled),
                "emptyRate": round((len(values) - len(filled)) / max(1, len(values)), 3),
                "type": "number" if filled and numeric == len(filled) else ("mixed" if numeric else "text"),
                "sample": [str(value) for value in filled[:3]],
            }
        )
    return columns


@tool(
    "doc.headings",
    "抽出文档的标题层级（docx 的 heading、Markdown 的 # 行）：几级标题、每级几条、顺序对不对。"
    "写长文或检查别人的稿子时先看骨架，别在正文里猜结构。只读。",
    risk="low",
)
def doc_headings(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    uploads = _pick(ctx, files)
    if not uploads:
        return {"ok": False, "note": "没有可读的文档：先确认用户上传了 docx 或 md。"}
    results: list[dict[str, Any]] = []
    for upload in uploads:
        ext = (upload.ext or "").lower().lstrip(".")
        headings: list[dict[str, Any]] = []
        try:
            if ext == "docx":
                from docx import Document

                document = Document(io.BytesIO(Path(upload.path).read_bytes()))
                for paragraph in document.paragraphs:
                    style = (paragraph.style.name or "") if paragraph.style is not None else ""
                    text = (paragraph.text or "").strip()
                    if not text:
                        continue
                    match = re.search(r"(\d)", style)
                    if style.lower().startswith("heading") and match:
                        headings.append({"level": int(match.group(1)), "text": text})
                    elif style.lower() in ("title", "标题"):
                        headings.append({"level": 0, "text": text})
            elif ext in ("md", "markdown", "txt"):
                text = _text_of(ctx, upload) or Path(upload.path).read_bytes().decode("utf-8", errors="replace")
                for line in text.split("\n"):
                    hit = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
                    if hit:
                        headings.append({"level": len(hit.group(1)), "text": hit.group(2).strip()})
            else:
                results.append({"filename": upload.filename, "ok": False, "note": f"{ext or '未知格式'} 不抽标题"})
                continue
            levels = Counter(item["level"] for item in headings)
            results.append(
                {
                    "filename": upload.filename,
                    "ok": True,
                    "headings": headings[:80],
                    "total": len(headings),
                    "byLevel": {str(level): count for level, count in sorted(levels.items())},
                }
            )
        except Exception as reason:
            results.append({"filename": upload.filename, "ok": False, "note": f"读不出来：{reason}"})
    return {"ok": True, "files": results}


@tool(
    "image.batch_inspect",
    "一次量多张图：格式、像素尺寸、色彩模式、DPI、是否带透明通道，并按尺寸给出「够不够印」的判断。"
    "做封面、排图或批量压缩前先跑，别把 72dpi 截图当印刷素材。只读。",
    risk="low",
)
def image_batch_inspect(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    uploads = _pick(ctx, files)
    if not uploads:
        return {"ok": False, "note": "没有图片：先确认用户上传了图片素材。"}
    from PIL import Image

    items: list[dict[str, Any]] = []
    for upload in uploads:
        ext = (upload.ext or "").lower().lstrip(".")
        if ext not in ("png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff"):
            items.append({"filename": upload.filename, "ok": False, "note": f"{ext or '未知格式'} 不是图片"})
            continue
        try:
            with Image.open(io.BytesIO(Path(upload.path).read_bytes())) as image:
                width, height = image.size
                dpi = image.info.get("dpi")
                items.append(
                    {
                        "filename": upload.filename,
                        "ok": True,
                        "format": image.format,
                        "width": width,
                        "height": height,
                        "mode": image.mode,
                        "hasAlpha": image.mode in ("RGBA", "LA") or "transparency" in image.info,
                        "dpi": [round(float(value)) for value in dpi] if isinstance(dpi, tuple) else None,
                        "printableAt300dpi": f"{round(width / 300 * 2.54, 1)}×{round(height / 300 * 2.54, 1)} cm",
                    }
                )
        except Exception as reason:
            items.append({"filename": upload.filename, "ok": False, "note": f"读不出来：{reason}"})
    return {
        "ok": True,
        "images": items,
        "note": "printableAt300dpi 是按 300dpi 折算的可打印尺寸，只是判断够不够印，不代表必须印这么大。",
    }

