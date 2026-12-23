"""pptx_utils.py —— Agent 操作 .pptx 的通用函数库（读 + 生成）。

环境装不了 python-pptx（离线），所以这里直接写 OOXML：`.pptx` 本质是一个
zip 包，里面若干 XML part 用 rels 串起来。生成端只做「标题 + 要点」和
「标题 + 原生表格」两种最稳的版式——版式越花，PowerPoint 报「需要修复」
的概率越高。

生成出来的文件结构（缺一个 part PowerPoint 就会拒开）：

    [Content_Types].xml                    每个 part 的类型声明
    _rels/.rels                            → presentation
    ppt/presentation.xml                   幻灯片尺寸 + 页序
    ppt/_rels/presentation.xml.rels        → master / theme / 各页
    ppt/slideMasters/slideMaster1.xml      母版（含 clrMap）
    ppt/slideMasters/_rels/…rels           → layout / theme
    ppt/slideLayouts/slideLayout1.xml      空白版式
    ppt/slideLayouts/_rels/…rels           → master
    ppt/theme/theme1.xml                   配色 / 字体 / 效果
    ppt/slides/slideN.xml                  每一页
    ppt/slides/_rels/…rels                 → layout
    docProps/core.xml, docProps/app.xml    属性

读取端只取文字（`<a:t>`），按 `<p:sp>` 分组：一个形状一段；表格按行拼成
`a | b`。图片、SmartArt 不做解析，读不到就说读不到。

函数清单见 `__all__`；不确定签名就先 `import pptx_utils; print(pptx_utils.__all__)`。
"""

from __future__ import annotations

import hashlib
import io
import math
import re
import shutil
import zipfile
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

try:  # 脚本工作目录里 *_utils.py 是平铺复制的，没有包结构，只能绝对导入
    from .slide_lexicon import (
        FONT_SIZES,
        MAX_BULLETS_PER_SLIDE,
        SLIDE_SIZES,
        resolve_family,
    )
except ImportError:  # pragma: no cover - 沙箱里平铺运行时走这条
    from slide_lexicon import (  # type: ignore[no-redef]
        FONT_SIZES,
        MAX_BULLETS_PER_SLIDE,
        SLIDE_SIZES,
        resolve_family,
    )

__all__ = [
    "FONT_SIZES",
    "SLIDE_4_3",
    "SLIDE_16_9",
    "backup",
    "deck_text",
    "extract_slides",
    "make_deck",
    "read_report",
    "slide_records",
    "write_deck",
]

#: 幻灯片尺寸（EMU，1 英寸 = 914400 EMU）。默认 16:9。
#: 数字在 `slide_lexicon.SLIDE_SIZES` 里，这里只是给脚本留两个好记的名字。
SLIDE_16_9 = SLIDE_SIZES["16:9"]
SLIDE_4_3 = SLIDE_SIZES["4:3"]

_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"

_FONT = "Microsoft YaHei"
_XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

#: 版式家族 → 正文字体。国风用楷体（Windows 自带 KaiTi），其余沿用微软雅黑。
_FAMILY_FONT = {
    "editorial": _FONT,
    "swiss": _FONT,
    "banner": _FONT,
    "ink": "KaiTi",
}


def _pal_family(pal: dict[str, str]) -> str:
    """取当前调色板绑定的版式家族；直接调单页函数的旧调用没有这个键，按 editorial 走。"""
    fam = str(pal.get("_family") or "editorial")
    return fam if fam in _FAMILY_FONT else "editorial"

#: 版面留白与标题区高度（EMU）。
_MARGIN_X = 838200  # 0.92 英寸
_TITLE_TOP = 457200
_TITLE_H = 900000
_GAP = 180000


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- 读取


def _parse_xml(data: bytes) -> ET.Element:
    """解析上传来的 slide XML。

    这份字节来自用户上传的文件，不能直接当可信输入：
    OOXML 的 slide 里不该出现 DOCTYPE / ENTITY 声明，出现就是有人在做
    实体展开（billion laughs），先拒掉再解析。ElementTree 默认也不加载外部实体。
    """
    head = data[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise ValueError("PPTX 内部 XML 含实体声明，拒绝解析")
    return ET.fromstring(data)  # noqa: S314 - 已在上面拒绝实体声明


def _read_slide_texts(data: bytes) -> list[list[str]]:
    """从单个 slide 的 XML 里按形状取文字。

    按 `<p:sp>` 切而不是按 `<a:t>` 直接抓：一个形状里有多个 run（加粗片段、
    换行）时要拼成一段，否则「本周退款 47 单」会被拆成两条要点。
    """
    root = _parse_xml(data)
    blocks: list[list[str]] = []
    for shape in root.iter(f"{{{_NS_P}}}sp"):
        c_nv_pr = next(shape.iter(f"{{{_NS_P}}}cNvPr"), None)
        if c_nv_pr is not None and str(c_nv_pr.get("name", "")).startswith("Deco"):
            continue
        lines: list[str] = []
        for para in shape.iter(f"{{{_NS_A}}}p"):
            runs = [node.text or "" for node in para.iter(f"{{{_NS_A}}}t")]
            line = "".join(runs).strip()
            if line:
                lines.append(line)
        if lines:
            blocks.append(lines)
    # 表格不是 p:sp，是 p:graphicFrame/a:tbl。不补这一段，刚生成的表在
    # 体检/二次读取时会被当成「空页」——写得出、读不回，是最难查的一类 bug。
    for frame in root.iter(f"{{{_NS_P}}}graphicFrame"):
        for row in frame.iter(f"{{{_NS_A}}}tr"):
            cells: list[str] = []
            for cell in row.iter(f"{{{_NS_A}}}tc"):
                text = "".join(node.text or "" for node in cell.iter(f"{{{_NS_A}}}t")).strip()
                cells.append(text)
            if any(cells):
                blocks.append([" | ".join(cells)])
    return blocks


#: 读取端接受的三种来源：磁盘路径、Path、内存字节。
#: 内存字节这条是给上传解析用的——解析器手上是 `UploadInfo.data`，
#: 为读一份文件先落盘再删，纯属自找麻烦。
Source = str | Path | bytes


def _open_deck(source: Source) -> zipfile.ZipFile:
    if isinstance(source, (bytes, bytearray)):
        return zipfile.ZipFile(io.BytesIO(source))
    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在：{path}")
    return zipfile.ZipFile(path)


def _label(source: Source) -> str:
    """报告里的 path 字段：内存来源没有路径，给个能看懂的占位。"""
    return "<内存中的 pptx>" if isinstance(source, (bytes, bytearray)) else str(source)


def extract_slides(source: Source) -> list[dict[str, Any]]:
    """按页读出幻灯片：`[{index, title, bullets}]`。

    第一段当标题（PPT 里标题框总是第一个形状），其余段落当要点。
    页序按 slideN.xml 的数字排，不按 zip 里的顺序——zip 顺序是按写入来的。
    """
    pages: list[tuple[int, list[list[str]]]] = []
    with _open_deck(source) as archive:
        for name in archive.namelist():
            if not (name.startswith("ppt/slides/slide") and name.endswith(".xml")):
                continue
            digits = "".join(ch for ch in Path(name).stem if ch.isdigit())
            index = int(digits) if digits else len(pages) + 1
            pages.append((index, _read_slide_texts(archive.read(name))))
    pages.sort(key=lambda item: item[0])

    slides: list[dict[str, Any]] = []
    for index, blocks in pages:
        flat = [line for block in blocks for line in block]
        title = blocks[0][0] if blocks and blocks[0] else ""
        bullets = [line for line in flat if line != title]
        slides.append({"index": index, "title": title, "bullets": bullets, "shapes": len(blocks)})
    return slides


def deck_text(source: Source) -> str:
    """整份演示文稿拼成纯文本（一页一段，`【第 N 页】` 打头）。"""
    parts: list[str] = []
    for page in extract_slides(source):
        head = f"【第 {page['index']} 页】{page['title']}".rstrip()
        parts.append("\n".join([head, *page["bullets"]]))
    return "\n\n".join(parts)


def read_report(source: Source) -> dict[str, Any]:
    """体检：页数、每页标题与字数、有没有读不到的东西。

    和 docx_utils.read_report 同一套返回口径（`ok` / `kind` / `pages` 等），
    这样 Agent 换格式时不用改调用方式。
    """
    slides = extract_slides(source)
    chars = sum(len(page["title"]) + sum(len(line) for line in page["bullets"]) for page in slides)
    empty = [page["index"] for page in slides if not page["title"] and not page["bullets"]]
    notes: list[str] = []
    if empty:
        notes.append(f"第 {', '.join(map(str, empty))} 页没有可提取的文字（可能是纯图片页）")
    if not slides:
        notes.append("没有找到幻灯片（文件可能不是 pptx，或结构不完整）")
    return {
        "ok": bool(slides),
        "kind": "pptx",
        "path": _label(source),
        "pages": len(slides),
        "chars": chars,
        "titles": [page["title"] for page in slides],
        "empty_pages": empty,
        "notes": notes,
        "slides": slides,
    }


def slide_records(source: Source) -> list[dict[str, Any]]:
    """压平成记录：`[{page, shape, order, text}]`，便于排序/筛选后再写回。"""
    records: list[dict[str, Any]] = []
    for page in extract_slides(source):
        text_lines = ([page["title"]] if page["title"] else []) + page["bullets"]
        for order, text in enumerate(text_lines):
            records.append(
                {
                    "page": page["index"],
                    "shape": 0 if order == 0 else 1,
                    "order": order,
                    "text": text,
                }
            )
    return records


def backup(path: str | Path, suffix: str = ".bak") -> Path:
    """原文件旁边留一份副本（改写前先备份，和其它 utils 一样）。"""
    path = Path(path)
    target = path.with_name(path.stem + suffix + path.suffix)
    shutil.copy2(path, target)
    return target


# ---------------------------------------------------------------- 生成

_PRESENTATION = """{decl}<p:presentation xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}" saveSubsetFonts="1">
<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>{notes_master_id}
<p:sldIdLst>{slide_ids}</p:sldIdLst>
<p:sldSz cx="{cx}" cy="{cy}"/>
<p:notesSz cx="6858000" cy="9144000"/>
<p:defaultTextStyle><a:defPPr><a:defRPr lang="zh-CN"/></a:defPPr></p:defaultTextStyle>
</p:presentation>
"""

_PRESENTATION_RELS = """{decl}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>
{slide_rels}</Relationships>
"""

_SLIDE_MASTER = """{decl}<p:sldMaster xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
<p:cSld>
<p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>
<p:spTree>{tree_head}</p:spTree>
</p:cSld>
<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
<p:txStyles>
<p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="4000" b="1"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/></a:defRPr></a:lvl1pPr></p:titleStyle>
<p:bodyStyle><a:lvl1pPr><a:defRPr sz="2000"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr></p:bodyStyle>
<p:otherStyle><a:lvl1pPr><a:defRPr lang="zh-CN"/></a:lvl1pPr></p:otherStyle>
</p:txStyles>
</p:sldMaster>
"""

_SLIDE_LAYOUT = """{decl}<p:sldLayout xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}" type="blank" preserve="1">
<p:cSld name="空白"><p:spTree>{tree_head}</p:spTree></p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>
"""

_THEME = """{decl}<a:theme xmlns:a="{a}" name="OA">
<a:themeElements>
<a:clrScheme name="OA">
<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>
<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>
<a:dk2><a:srgbClr val="1F2933"/></a:dk2>
<a:lt2><a:srgbClr val="F3F4F6"/></a:lt2>
<a:accent1><a:srgbClr val="2563EB"/></a:accent1>
<a:accent2><a:srgbClr val="0F766E"/></a:accent2>
<a:accent3><a:srgbClr val="B45309"/></a:accent3>
<a:accent4><a:srgbClr val="7C3AED"/></a:accent4>
<a:accent5><a:srgbClr val="BE123C"/></a:accent5>
<a:accent6><a:srgbClr val="475569"/></a:accent6>
<a:hlink><a:srgbClr val="0563C1"/></a:hlink>
<a:folHlink><a:srgbClr val="954F72"/></a:folHlink>
</a:clrScheme>
<a:fontScheme name="OA">
<a:majorFont><a:latin typeface="{font}"/><a:ea typeface="{font}"/><a:cs typeface=""/></a:majorFont>
<a:minorFont><a:latin typeface="{font}"/><a:ea typeface="{font}"/><a:cs typeface=""/></a:minorFont>
</a:fontScheme>
<a:fmtScheme name="OA">
<a:fillStyleLst>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
</a:fillStyleLst>
<a:lnStyleLst>
<a:ln w="9525" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
<a:ln w="25400" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
<a:ln w="38100" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
</a:lnStyleLst>
<a:effectStyleLst>
<a:effectStyle><a:effectLst/></a:effectStyle>
<a:effectStyle><a:effectLst/></a:effectStyle>
<a:effectStyle><a:effectLst/></a:effectStyle>
</a:effectStyleLst>
<a:bgFillStyleLst>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
</a:bgFillStyleLst>
</a:fmtScheme>
</a:themeElements>
<a:objectDefaults/>
<a:extraClrSchemeLst/>
</a:theme>
"""

_TREE_HEAD = (
    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
)

_SLIDE = """{decl}<p:sld xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
<p:cSld><p:spTree>{tree_head}{shapes}</p:spTree></p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
<p:transition spd="med"><p:fade/></p:transition>
</p:sld>
"""

_PIC = """<p:pic>
<p:nvPicPr><p:cNvPr id="{sid}" name="Picture{sid}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>
<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
<a:ln w="6350"><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>
{shadow}</p:spPr>
</p:pic>
"""

_CHART_FRAME = """<p:graphicFrame>
<p:nvGraphicFramePr><p:cNvPr id="{sid}" name="Chart{sid}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>
<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></p:xfrm>
<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">
<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="{rid}"/>
</a:graphicData></a:graphic>
</p:graphicFrame>
"""

_NOTES_MASTER = """{decl}<p:notesMaster xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>
<p:spTree>{tree_head}</p:spTree></p:cSld>
<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
<p:notesStyle><a:lvl1pPr marL="0" algn="l"><a:defRPr sz="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr></p:notesStyle>
</p:notesMaster>
"""

_NOTES_MASTER_RELS = """{decl}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>
"""

_NOTES_MASTER_CONTENT = 'application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml'
_NOTES_SLIDE_CONTENT = 'application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml'
_CHART_CONTENT = 'application/vnd.openxmlformats-officedocument.drawingml.chart+xml'

_SHAPE = """<p:sp>
<p:nvSpPr><p:cNvPr id="{sid}" name="Shape{sid}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>
<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:noAutofit/></a:bodyPr>
<a:lstStyle/>{paragraphs}</p:txBody>
</p:sp>
"""

_TABLE = """<p:graphicFrame>
<p:nvGraphicFramePr><p:cNvPr id="{sid}" name="Table{sid}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>
<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></p:xfrm>
<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">
<a:tbl><a:tblPr firstRow="1" bandRow="0"/><a:tblGrid>{grid}</a:tblGrid>{rows}</a:tbl>
</a:graphicData></a:graphic>
</p:graphicFrame>
"""

_TABLE_CELL = """<a:tc><a:txBody><a:bodyPr wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" anchor="ctr"><a:normAutofit/></a:bodyPr><a:lstStyle/>
<a:p><a:pPr algn="l"/><a:r><a:rPr lang="zh-CN" sz="{size}" b="{bold}" dirty="0"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="{font}"/><a:ea typeface="{font}"/></a:rPr><a:t>{text}</a:t></a:r></a:p>
</a:txBody><a:tcPr marL="91440" marR="91440" marT="45720" marB="45720" anchor="ctr">
<a:lnL w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="D9D9D9"/></a:solidFill><a:prstDash val="solid"/></a:lnL>
<a:lnR w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="D9D9D9"/></a:solidFill><a:prstDash val="solid"/></a:lnR>
<a:lnT w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="D9D9D9"/></a:solidFill><a:prstDash val="solid"/></a:lnT>
<a:lnB w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="D9D9D9"/></a:solidFill><a:prstDash val="solid"/></a:lnB>
<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill></a:tcPr></a:tc>
"""

_PARAGRAPH = """<a:p><a:pPr marL="{mar_l}" indent="{indent}" algn="l">
<a:lnSpc><a:spcPct val="{line_pct}"/></a:lnSpc>
<a:spcBef><a:spcPts val="{space_before}"/></a:spcBef>{bullet}</a:pPr>
<a:r><a:rPr lang="zh-CN" sz="{size}" b="{bold}" dirty="0">
<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>
<a:latin typeface="{font}"/><a:ea typeface="{font}"/></a:rPr><a:t>{text}</a:t></a:r></a:p>
"""

_CONTENT_TYPES = """{decl}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="jpg" ContentType="image/jpeg"/>
<Default Extension="jpeg" ContentType="image/jpeg"/>
<Default Extension="png" ContentType="image/png"/>
<Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>
<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="{notes_master_content}"/>
{slide_overrides}{extra_overrides}<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>
"""

_ROOT_RELS = """{decl}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>
"""

_MASTER_RELS = """{decl}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>
"""

_LAYOUT_RELS = """{decl}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>
"""

_SLIDE_RELS = """{decl}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
</Relationships>
"""

_CORE = """{decl}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>{title}</dc:title>
<dc:creator>OA Agent</dc:creator>
<cp:lastModifiedBy>OA Agent</cp:lastModifiedBy>
<dcterms:created xsi:type="dcterms:W3CDTF">{stamp}</dcterms:created>
<dcterms:modified xsi:type="dcterms:W3CDTF">{stamp}</dcterms:modified>
</cp:coreProperties>
"""

_APP = """{decl}<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
<Application>OA Agent</Application>
<Slides>{count}</Slides>
</Properties>
"""


def _solid(color: str, alpha: int | None = None) -> str:
    """纯色填充；alpha 是 0–100000 的透明度单位（10000 = 10% 不透明）。"""
    a = f'<a:alpha val="{alpha}"/>' if alpha is not None else ""
    return f'<a:solidFill><a:srgbClr val="{color}">{a}</a:srgbClr></a:solidFill>'


def _hex_rgb(color: str) -> tuple[int, int, int]:
    raw = re.sub(r"[^0-9A-Fa-f]", "", str(color or ""))[:6]
    if len(raw) != 6:
        raw = "64748B"
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def _mix_hex(c1: str, c2: str, ratio: float) -> str:
    """把 c1 按 ratio（0–1）混向 c2，返回 6 位十六进制色值。"""
    ratio = max(0.0, min(1.0, float(ratio)))
    r1, g1, b1 = _hex_rgb(c1)
    r2, g2, b2 = _hex_rgb(c2)
    return f"{round(r1 + (r2 - r1) * ratio):02X}{round(g1 + (g2 - g1) * ratio):02X}{round(b1 + (b2 - b1) * ratio):02X}"


def _grad_stops(stops: Sequence[tuple[int, str, int | None]], ang: int) -> str:
    """多段线性渐变；stops = [(位置0–100000, 颜色, 透明度0–100000|None), ...]。"""
    parts: list[str] = []
    for pos, color, alpha in stops:
        a = f'<a:alpha val="{int(alpha)}"/>' if alpha is not None else ""
        parts.append(f'<a:gs pos="{int(pos)}"><a:srgbClr val="{color}">{a}</a:srgbClr></a:gs>')
    return f'<a:gradFill rotWithShape="1"><a:gsLst>{"".join(parts)}</a:gsLst><a:lin ang="{int(ang)}" scaled="1"/></a:gradFill>'


def _grad(c1: str, c2: str, ang: int) -> str:
    """两段线性渐变。ang 用 OOXML 的 1/60000 度：0 = 从左到右，2700000 = 左上到右下。"""
    return _grad_stops([(0, c1, None), (100000, c2, None)], ang)


def _soft_shadow(color: str = "0F172A", alpha: int = 12000) -> str:
    """卡片下的轻投影；参数很克制，投影只负责把卡片从底色上托起来。"""
    return (
        '<a:effectLst><a:outerShdw blurRad="76200" dist="25400" dir="5400000" '
        'algn="t" rotWithShape="0">'
        f'<a:srgbClr val="{color}"><a:alpha val="{alpha}"/></a:srgbClr>'
        "</a:outerShdw></a:effectLst>"
    )


def _sp_xml(
    sid: int,
    x: int,
    y: int,
    cx: int,
    cy: int,
    *,
    geom: str = "rect",
    adj: int | None = None,
    fill: str = "",
    line: str = "",
    line_w: int = 12700,
    line_alpha: int | None = None,
    shadow: str = "",
    txbody: str = "",
    deco: bool = False,
) -> str:
    """一个形状（可带文字）。`geom` 走 DrawingML 预设：rect / roundRect / ellipse。

    `deco=True` 的形状是页码、序号、引号这类装饰字：成图时照常显示，读取端
    （extract_slides / 预览）按 cNvPr 名字里的 Deco 前缀跳过，不把「01」当要点。
    """
    av = f'<a:gd name="adj" fmla="val {adj}"/>' if adj is not None else ""
    ln = f'<a:ln w="{line_w}">{_solid(line, line_alpha)}</a:ln>' if line else ""
    return (
        "<p:sp>"
        f'<p:nvSpPr><p:cNvPr id="{sid}" name="{"Deco" if deco else "Shape"}{sid}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="{geom}"><a:avLst>{av}</a:avLst></a:prstGeom>{fill}{ln}{shadow}</p:spPr>'
        f"{txbody}</p:sp>"
    )


def _txbody(paragraphs: str, *, anchor: str = "t", left: int = 0, top: int = 0, right: int = 0, bottom: int = 0) -> str:
    return (
        f'<p:txBody><a:bodyPr wrap="square" lIns="{left}" tIns="{top}" rIns="{right}" bIns="{bottom}" '
        f'anchor="{anchor}"><a:noAutofit/></a:bodyPr><a:lstStyle/>{paragraphs}</p:txBody>'
    )


def _runs(text: str, size: int, color: str, *, bold: bool = False) -> str:
    """一段文字 → 若干 run；支持 `**强调**` 片段和普通文字交替。"""
    parts = re.split(r"(\*\*[^*]+\*\*)", text)
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        is_bold = part.startswith("**") and part.endswith("**") and len(part) > 4
        value = part[2:-2] if is_bold else part.replace("**", "")
        if not value:
            continue
        out.append(
            f'<a:r><a:rPr lang="zh-CN" sz="{size}" b="{"1" if (bold or is_bold) else "0"}" dirty="0">'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="{_FONT}"/><a:ea typeface="{_FONT}"/></a:rPr>'
            f"<a:t>{escape(value)}</a:t></a:r>"
        )
    if not out:
        out.append(
            f'<a:r><a:rPr lang="zh-CN" sz="{size}" b="0" dirty="0">'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill></a:rPr><a:t></a:t></a:r>'
        )
    return "".join(out)


def _para(
    text: str,
    size: int,
    color: str,
    *,
    bold: bool = False,
    align: str = "l",
    line_pct: int = 100000,
    space_before: int = 0,
    space_after: int = 0,
    spc: int | None = None,
) -> str:
    """一个段落。size 是 pt×100；line_pct 是行距百分比×1000。"""
    spc_attr = f' spc="{spc}"' if spc is not None else ""
    return (
        f'<a:p><a:pPr algn="{align}"><a:lnSpc><a:spcPct val="{line_pct}"/></a:lnSpc>'
        f'<a:spcBef><a:spcPts val="{space_before}"/></a:spcBef>'
        f'<a:spcAft><a:spcPts val="{space_after}"/></a:spcAft></a:pPr>'
        f"{_runs(text, size, color, bold=bold).replace('<a:rPr ', f'<a:rPr{spc_attr} ', 1)}</a:p>"
    )


def _text_box(
    sid: int,
    x: int,
    y: int,
    cx: int,
    cy: int,
    paragraphs: str,
    *,
    anchor: str = "t",
    fill: str = "",
    line: str = "",
    geom: str = "rect",
    adj: int | None = None,
    left: int = 0,
    top: int = 0,
    right: int = 0,
    bottom: int = 0,
    shadow: str = "",
    deco: bool = False,
) -> str:
    return _sp_xml(
        sid,
        x,
        y,
        cx,
        cy,
        geom=geom,
        adj=adj,
        fill=fill,
        line=line,
        shadow=shadow,
        deco=deco,
        txbody=_txbody(paragraphs, anchor=anchor, left=left, top=top, right=right, bottom=bottom),
    )


def _shape(sid: int, x: int, y: int, cx: int, cy: int, *, geom: str = "rect", adj: int | None = None,
           fill: str = "", line: str = "", line_w: int = 12700, line_alpha: int | None = None,
           shadow: str = "") -> str:
    return _sp_xml(sid, x, y, cx, cy, geom=geom, adj=adj, fill=fill, line=line,
                   line_w=line_w, line_alpha=line_alpha, shadow=shadow)


def _palette(theme: str) -> dict[str, str]:
    from .slide_lexicon import resolve_theme

    raw = resolve_theme(theme)
    defaults = {
        "surface": raw.get("bg", "FFFFFF"),
        "tint": raw.get("bg", "F1F4F8"),
        "accent2": raw.get("accent", "2D5AA9"),
        "muted": raw.get("body", "333333"),
        "line": "D9DEE6",
        "grad_start": raw.get("title", "1F2937"),
        "grad_end": raw.get("accent", "2D5AA9"),
        "grad_ang": "2700000",
        "dark": "0",
    }
    return {**defaults, **raw}


def _clip(text: str, limit: int) -> str:
    value = str(text or "").strip().replace("**", "")
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip("，,。.;； ") + "…"


def _split_label(text: str) -> tuple[str, str]:
    """`标签：说明` → (标签, 说明)；没有冒号就把整句当说明。"""
    value = str(text or "").strip()
    for sep in ("：", ":"):
        if sep in value:
            head, tail = value.split(sep, 1)
            if 0 < len(head.strip()) <= 14 and tail.strip():
                return head.strip(), tail.strip()
    return "", value


def _item_text(item: Any) -> str:
    """卡片/分栏/要点条目归一化为 `标题：说明` 文本，兼容模型传字符串或 dict。"""
    if isinstance(item, dict):
        title = str(item.get("title") or item.get("heading") or item.get("label") or item.get("name") or "").strip()
        desc = str(item.get("desc") or item.get("description") or item.get("text") or item.get("body") or item.get("note") or "").strip()
        if title and desc:
            return f"{title}：{desc}"
        return title or desc
    return str(item or "").strip().replace("**", "")


def _metric_parts(text: str) -> tuple[str, str]:
    """`87% 退款率降到 1.2%` → ('87%', '退款率降到 1.2%')。认不出就返回 ('', 原文)。"""
    value = str(text or "").strip().replace("**", "")
    match = re.match(
        r"^([+\-¥￥$]?\d[\d,.]*\s*(?:个百分点|%|‰|[万亿]?(?:辆|元|台|套|家|个|条|篇|张|份|场|位|名|款|组|轮|周|月|年|日|单|人|天|小时|项|次|倍)|万|亿|元|个|家|套|台|条|篇|张|份|场|位|名|款|组|轮|周|月|年|日|单|人|天|小时|h|分|项|次|倍|x|X|pt|ms|s)?)\s*[，,：:\-—·]?\s*(.+)$",
        value,
    )
    if match:
        return match.group(1).replace(" ", ""), match.group(2).strip()
    return "", value


def _chrome_background(
    sid: int, pal: dict[str, str], width: int, height: int
) -> tuple[list[str], int]:
    """内容页统一底：主题色调三停渐变 + 低饱和光晕/圆环/点阵，保证所有内容页同一套视觉气质。"""
    fam = _pal_family(pal)
    if fam == "swiss":
        return _chrome_swiss(sid, pal, width, height)
    if fam == "banner":
        return _chrome_banner(sid, pal, width, height)
    if fam == "ink":
        return _chrome_ink(sid, pal, width, height)
    dark = str(pal.get("dark") or "0") == "1"
    accent = pal["accent"]
    accent2 = pal.get("accent2") or accent
    tint = pal.get("tint") or pal["bg"]
    c_tl = _mix_hex(pal["bg"], "FFFFFF", 0.30) if not dark else _mix_hex(pal["bg"], pal.get("surface", pal["bg"]), 0.40)
    c_mid = _mix_hex(tint, accent2, 0.16 if dark else 0.09)
    c_br = _mix_hex(tint, accent, 0.24 if dark else 0.10)

    shapes = [
        _shape(
            sid,
            0,
            0,
            width,
            height,
            fill=_grad_stops([(0, c_tl, None), (54000, c_mid, None), (100000, c_br, None)], int(pal.get("grad_ang") or 2700000)),
        )
    ]
    sid += 1
    shapes.append(
        _shape(
            sid,
            width - int(width * 0.34),
            -int(height * 0.2),
            int(width * 0.46),
            int(width * 0.46),
            geom="ellipse",
            fill=_solid(accent2, 15000 if dark else 7000),
        )
    )
    sid += 1
    shapes.append(
        _shape(
            sid,
            width - int(width * 0.27),
            -int(height * 0.26),
            int(width * 0.39),
            int(width * 0.39),
            geom="ellipse",
            fill="",
            line=accent2,
            line_w=16000,
            line_alpha=28000 if dark else 16000,
        )
    )
    sid += 1
    shapes.append(
        _shape(
            sid,
            -int(width * 0.12),
            height - int(height * 0.32),
            int(width * 0.36),
            int(width * 0.36),
            geom="ellipse",
            fill=_solid(accent, 12000 if dark else 4500),
        )
    )
    sid += 1
    # 右下角 2×3 点阵：很淡，只负责打破纯色底，不抢正文
    dot = max(56000, int(width * 0.0085))
    dot_alpha = 42000 if dark else 24000
    for col in range(2):
        for row in range(3):
            shapes.append(
                _shape(
                    sid,
                    width - int(width * 0.108) + col * int(width * 0.024),
                    height - int(height * 0.235) + row * int(height * 0.038),
                    dot,
                    dot,
                    geom="ellipse",
                    fill=_solid(accent2, dot_alpha),
                )
            )
            sid += 1
    shapes.append(
        _shape(
            sid,
            0,
            0,
            int(width * 0.011),
            height,
            fill=_grad(pal["grad_start"], pal["grad_end"], 5400000),
        )
    )
    sid += 1
    return shapes, sid


# --------------------------------------------------------------------------- #
# 版式家族底纹 / 页眉 / 页脚（2026-12-18）：不再是「换一套颜色重画同一张底」
# --------------------------------------------------------------------------- #
#: 通栏海报家族的顶部标题带高度（EMU）。页眉白字、副题、正文起始线都对着它排。
_BANNER_BAND_H = 1_150_000


def _chrome_swiss(sid: int, pal: dict[str, str], width: int, height: int) -> tuple[list[str], int]:
    """瑞士网格底：白纸 + 六栏细分隔线 + 顶墨条 / 底强调条，不用渐变和光斑。"""
    paper = _mix_hex(pal["bg"], "FFFFFF", 0.55)
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes = [_shape(sid, 0, 0, width, height, fill=_solid(paper))]
    sid += 1
    cols = 6
    for k in range(1, cols):
        x = margin_x + k * content_w // cols
        shapes.append(_shape(sid, x, 0, 6350, height, fill=_solid(pal["line"], 58000)))
        sid += 1
    shapes.append(_shape(sid, 0, 0, width, 46000, fill=_solid(pal["title"])))
    sid += 1
    shapes.append(_shape(sid, 0, height - 84000, width, 52000, fill=_solid(pal["accent"])))
    sid += 1
    return shapes, sid


def _chrome_banner(sid: int, pal: dict[str, str], width: int, height: int) -> tuple[list[str], int]:
    """通栏海报底：浅色正文场 + 顶部通栏深色标题带 + 带下强调线 + 底边色条。"""
    shapes = [_shape(sid, 0, 0, width, height, fill=_solid(pal["bg"]))]
    sid += 1
    shapes.append(
        _shape(sid, 0, 0, width, _BANNER_BAND_H, fill=_grad(pal["grad_start"], pal["grad_end"], 0))
    )
    sid += 1
    shapes.append(
        _shape(sid, 0, _BANNER_BAND_H, width, 56000, fill=_solid(pal.get("accent2") or pal["accent"]))
    )
    sid += 1
    shapes.append(_shape(sid, 0, height - 60000, width, 60000, fill=_solid(pal["grad_start"])))
    sid += 1
    return shapes, sid


def _chrome_ink(sid: int, pal: dict[str, str], width: int, height: int) -> tuple[list[str], int]:
    """宣纸国风底：纸色 + 淡墨远山 + 双线边框 + 朱砂小印。"""
    ink = pal["title"]
    shapes = [_shape(sid, 0, 0, width, height, fill=_solid(pal["bg"]))]
    sid += 1
    for fx, fy, fw, alpha in ((0.50, 0.775, 0.54, 7000), (0.65, 0.825, 0.48, 9000), (0.38, 0.865, 0.42, 6000)):
        d = int(width * fw)
        shapes.append(
            _shape(
                sid, int(width * fx), int(height * fy), d, int(d * 0.55), geom="ellipse",
                fill=_solid(pal.get("accent2") or pal["accent"], alpha),
            )
        )
        sid += 1
    shapes.append(
        _shape(sid, 170000, 150000, width - 340000, height - 300000, fill="", line=ink,
               line_w=12700, line_alpha=42000)
    )
    sid += 1
    shapes.append(
        _shape(sid, 260000, 240000, width - 520000, height - 480000, fill="", line=ink,
               line_w=6350, line_alpha=26000)
    )
    sid += 1
    seal = 300000
    sx, sy = width - 250000 - seal, 240000 + 90000
    shapes.append(_shape(sid, sx, sy, seal, seal, fill=_solid(pal["accent"])))
    sid += 1
    shapes.append(
        _shape(sid, sx + 42000, sy + 42000, seal - 84000, seal - 84000, fill="", line="FFFFFF",
               line_w=12700, line_alpha=78000)
    )
    sid += 1
    return shapes, sid


def _infer_cover_motif(*texts: Any) -> str:
    """按主题词推断封面装饰画。命中具体题材时不要退回抽象的柱状图仪表盘。

    目前内置「新能源汽车」场景；其他题材仍走原有 dashboard/editorial，后续可按同样
    方式扩展更多主题插画。用户上传了横向素材图时优先用真实图片，不走这里。
    """
    text = " ".join(str(item or "") for item in texts).strip().lower()
    if not text:
        return ""
    auto_keywords = (
        "新能源汽车", "新能源车", "电动汽车", "电动车", "智能汽车", "汽车行业", "汽车产业",
        "车企", "整车", "车型", "充电桩", "充电站", "动力电池", "智能驾驶", "自动驾驶",
        "汽车", "轿车", "suv", "bev", "phev", "ev",
    )
    if any(keyword in text for keyword in auto_keywords):
        return "auto_ev"
    return ""


def _cover_motif_auto_ev(
    sid: int, pal: dict[str, str], width: int, height: int, *, scale: float = 1.0
) -> tuple[list[str], int]:
    """新能源汽车主题封面插画：右侧珍珠白电动轿跑 + 充电桩 + 地面光影，全矢量可编辑。"""
    accent = pal.get("accent2") or pal["accent"]
    accent2 = pal.get("accent") or accent
    shapes: list[str] = []

    def alpha(value: int) -> int:
        return max(0, int(value * scale))

    # 背景光晕与圆环
    glow = int(width * 0.47)
    shapes.append(
        _shape(sid, int(width * 0.575), int(height * 0.02), glow, glow, geom="ellipse",
               fill=_solid(accent2, alpha(13000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.60), -int(height * 0.20), int(width * 0.52), int(width * 0.52),
               geom="ellipse", fill="", line="FFFFFF", line_w=18000, line_alpha=alpha(14000))
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.84), int(height * 0.09), int(width * 0.23), int(width * 0.23),
               geom="ellipse", fill="", line=accent, line_w=16000, line_alpha=alpha(48000))
    )
    sid += 1

    # 充电桩（右侧细柱 + 屏幕 + 电量闪电）
    px = int(width * 0.912)
    py = int(height * 0.305)
    pw = int(width * 0.020)
    ph = int(height * 0.255)
    shapes.append(
        _shape(sid, px, py, pw, ph, geom="roundRect", adj=22000,
               fill=_solid("FFFFFF", alpha(11000)), line="FFFFFF", line_w=12700,
               line_alpha=alpha(30000), shadow=_soft_shadow("000000", alpha(18000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, px + int(pw * 0.18), py + int(ph * 0.07), int(pw * 0.64), int(ph * 0.24),
               geom="roundRect", adj=16000, fill=_solid(accent, alpha(88000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, px + int(pw * 0.26), py + int(ph * 0.36), int(pw * 0.48), int(ph * 0.30),
               geom="lightningBolt", fill=_solid("FFFFFF", alpha(82000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, px + int(pw * 0.18), py + int(ph * 0.80), int(pw * 0.64), max(30000, int(ph * 0.04)),
               geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(24000)))
    )
    sid += 1

    # 地面：车底柔影 + 道路高光线
    ground = int(height * 0.625)
    car_x = int(width * 0.598)
    car_w = int(width * 0.332)
    car_h = int(car_w * 0.335)
    body_y = ground - car_h
    shapes.append(
        _shape(sid, car_x - int(width * 0.02), ground - int(height * 0.012), car_w + int(width * 0.045),
               int(height * 0.075), geom="ellipse", fill=_solid("000000", alpha(26000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.565), ground + int(height * 0.02), int(width * 0.39), max(32000, int(height * 0.006)),
               geom="roundRect", adj=50000,
               fill=_grad_stops([(0, accent, 0), (22000, accent, alpha(60000)), (78000, accent, alpha(45000)), (100000, accent, 0)], 0))
    )
    sid += 1
    for dash_index, frac in enumerate((0.585, 0.665, 0.75)):
        shapes.append(
            _shape(sid, int(width * frac), ground + int(height * 0.07), int(width * 0.04), max(22000, int(height * 0.003)),
                   geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(20000 + dash_index * 5000)))
        )
        sid += 1

    # 座舱：梯形深色玻璃 + 车顶高光 + B 柱
    cabin_w = int(car_w * 0.57)
    cabin_x = car_x + int(car_w * 0.21)
    cabin_top = body_y - int(car_w * 0.185)
    cabin_h = body_y + int(car_h * 0.18) - cabin_top
    shapes.append(
        _shape(sid, cabin_x, cabin_top, cabin_w, cabin_h, geom="trapezoid",
               fill=_grad_stops([(0, "0A1728", 92000), (100000, "22456C", 82000)], 5400000),
               line="FFFFFF", line_w=12700, line_alpha=alpha(24000))
    )
    sid += 1
    shapes.append(
        _shape(sid, cabin_x + int(cabin_w * 0.16), cabin_top, int(cabin_w * 0.68), max(42000, int(car_w * 0.013)),
               geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(82000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, cabin_x + int(cabin_w * 0.50), cabin_top + int(cabin_h * 0.05), max(36000, int(car_w * 0.009)),
               int(cabin_h * 0.95), geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(44000)))
    )
    sid += 1
    # 挡风玻璃斜向反光
    shapes.append(
        _shape(sid, cabin_x + int(cabin_w * 0.66), cabin_top + int(cabin_h * 0.14), int(cabin_w * 0.08),
               int(cabin_h * 0.62), geom="parallelogram", fill=_solid("DFF4FF", alpha(26000)))
    )
    sid += 1

    # 车身：珍珠白渐变圆角车身 + 侧裙暗影
    shapes.append(
        _shape(sid, car_x, body_y, car_w, car_h, geom="roundRect", adj=24000,
               fill=_grad_stops([(0, "FFFFFF", 95000), (100000, "B9C9DD", 76000)], 5400000),
               line="FFFFFF", line_w=12700, line_alpha=alpha(35000), shadow=_soft_shadow("000000", alpha(22000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.04), ground - int(car_h * 0.13), int(car_w * 0.92), int(car_h * 0.11),
               geom="roundRect", adj=45000, fill=_solid("0B1B30", alpha(18000)))
    )
    sid += 1
    # 车肩高光线
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.05), body_y + int(car_h * 0.12), int(car_w * 0.90), max(28000, int(car_h * 0.035)),
               geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(62000)))
    )
    sid += 1
    # 前灯 / 尾灯
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.895), body_y + int(car_h * 0.21), int(car_w * 0.072), int(car_h * 0.13),
               geom="roundRect", adj=50000, fill=_solid("E8FAFF", alpha(96000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.012), body_y + int(car_h * 0.24), int(car_w * 0.032), int(car_h * 0.12),
               geom="roundRect", adj=50000, fill=_solid(accent, alpha(90000)))
    )
    sid += 1
    # 车门上的电量闪电标识
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.480), body_y + int(car_h * 0.22), int(car_w * 0.052), int(car_h * 0.46),
               geom="lightningBolt", fill=_solid(accent, alpha(82000)))
    )
    sid += 1
    # 门把手细线
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.36), body_y + int(car_h * 0.30), int(car_w * 0.085), max(26000, int(car_h * 0.035)),
               geom="roundRect", adj=50000, fill=_solid("6B7F96", alpha(36000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, car_x + int(car_w * 0.62), body_y + int(car_h * 0.30), int(car_w * 0.085), max(26000, int(car_h * 0.035)),
               geom="roundRect", adj=50000, fill=_solid("6B7F96", alpha(36000)))
    )
    sid += 1

    # 轮毂：深色轮胎 + 银色轮辐 + 主题色中心
    tire_d = int(car_w * 0.176)
    tire_y = ground - int(tire_d * 0.84)
    for wheel_x in (car_x + int(car_w * 0.205), car_x + int(car_w * 0.795)):
        shapes.append(
            _shape(sid, wheel_x - tire_d // 2, tire_y, tire_d, tire_d, geom="ellipse",
                   fill=_solid("081120", alpha(98000)), line="FFFFFF", line_w=12700, line_alpha=alpha(16000))
        )
        sid += 1
        hub_d = int(tire_d * 0.56)
        shapes.append(
            _shape(sid, wheel_x - hub_d // 2, tire_y + (tire_d - hub_d) // 2, hub_d, hub_d, geom="ellipse",
                   fill=_solid("AFC0D4", alpha(90000)))
        )
        sid += 1
        core_d = int(tire_d * 0.24)
        shapes.append(
            _shape(sid, wheel_x - core_d // 2, tire_y + (tire_d - core_d) // 2, core_d, core_d, geom="ellipse",
                   fill=_solid(accent, alpha(95000)))
        )
        sid += 1

    # 右上方能量脉冲小点，增加一点新能源/电流感但不喧宾夺主
    for dot_i, (fx, fy, d) in enumerate((
        (0.585, 0.33, 0.008), (0.575, 0.42, 0.006), (0.952, 0.25, 0.009),
        (0.965, 0.42, 0.006), (0.94, 0.61, 0.007),
    )):
        dd = max(30000, int(width * d))
        shapes.append(
            _shape(sid, int(width * fx), int(height * fy), dd, dd, geom="ellipse",
                   fill=_solid(accent if dot_i % 2 == 0 else "FFFFFF", alpha(45000 if dot_i % 2 == 0 else 28000)))
        )
        sid += 1
    return shapes, sid


def _cover_motif(
    sid: int, pal: dict[str, str], width: int, height: int, *, style: str = "dashboard", scale: float = 1.0
) -> tuple[list[str], int]:
    """封面/分节页右侧的主题装饰画：主题插画、抽象数据面板或圆环构图，全部矢量不依赖外部图片。"""
    if style == "auto_ev":
        return _cover_motif_auto_ev(sid, pal, width, height, scale=scale)
    accent2 = pal.get("accent2") or pal["accent"]
    shapes: list[str] = []

    def alpha(value: int) -> int:
        return max(0, int(value * scale))

    shapes.append(
        _shape(sid, int(width * 0.655), -int(height * 0.40), int(width * 0.62), int(width * 0.62),
               geom="ellipse", fill="", line="FFFFFF", line_w=22000, line_alpha=alpha(15000))
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.81), int(height * 0.09), int(width * 0.34), int(width * 0.34),
               geom="ellipse", fill="", line=accent2, line_w=18000, line_alpha=alpha(50000))
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.79), int(height * 0.52), int(width * 0.27), int(width * 0.27),
               geom="ellipse", fill=_solid(accent2, alpha(22000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, -int(width * 0.08), int(height * 0.55), int(width * 0.46), int(width * 0.46),
               geom="ellipse", fill=_solid(pal["accent"], alpha(15000)))
    )
    sid += 1

    if style == "editorial":
        # 杂志编辑风：错落版块 + 大留白比例 + 强对比色块，区别于科技仪表盘
        px, py = int(width * 0.635), int(height * 0.13)
        pw, ph = int(width * 0.285), int(height * 0.72)
        shapes.append(
            _shape(sid, px, py, pw, ph, geom="roundRect", adj=5000,
                   fill=_solid("FFFFFF", alpha(7000)), line="FFFFFF", line_w=12700,
                   line_alpha=alpha(30000), shadow=_soft_shadow("000000", alpha(18000)))
        )
        sid += 1
        shapes.append(
            _shape(sid, px + int(pw * 0.62), py, int(pw * 0.38), ph, geom="roundRect", adj=5000,
                   fill=_solid(accent2, alpha(22000)))
        )
        sid += 1
        shapes.append(
            _shape(sid, px + int(pw * 0.16), py + int(ph * 0.12), int(pw * 0.34), int(pw * 0.34),
                   geom="ellipse", fill=_solid("FFFFFF", alpha(16000)), line="FFFFFF", line_w=12700,
                   line_alpha=alpha(34000))
        )
        sid += 1
        shapes.append(
            _shape(sid, px + int(pw * 0.32), py + int(ph * 0.30), int(pw * 0.24), int(pw * 0.24),
                   geom="ellipse", fill=_solid(accent2, alpha(65000)))
        )
        sid += 1
        # 编辑式柱状排版块
        base = py + int(ph * 0.86)
        for bi, (frac, ratio, fill_color, a) in enumerate((
            (0.16, 0.42, "FFFFFF", 24000),
            (0.38, 0.62, accent2, 72000),
            (0.60, 0.50, "FFFFFF", 36000),
            (0.80, 0.80, accent2, 52000),
        )):
            bar_w = int(pw * 0.115)
            bh = int(ph * 0.32 * frac / 0.16 * ratio * 0.45)
            bx = px + int(pw * 0.07) + bi * int(pw * 0.21)
            shapes.append(
                _shape(sid, bx, base - bh, bar_w, bh, geom="roundRect", adj=30000,
                       fill=_solid(fill_color, alpha(a)))
            )
            sid += 1
        shapes.append(
            _shape(sid, px + int(pw * 0.07), base, int(pw * 0.86), max(7000, int(ph * 0.007)),
                   fill=_solid("FFFFFF", alpha(24000)))
        )
        sid += 1
        # 左下悬浮标签卡
        fx, fy = int(width * 0.545), int(height * 0.60)
        fw, fh = int(width * 0.175), int(height * 0.105)
        shapes.append(
            _shape(sid, fx, fy, fw, fh, geom="roundRect", adj=7000,
                   fill=_solid("FFFFFF", alpha(15000)), line="FFFFFF", line_w=12700,
                   line_alpha=alpha(30000), shadow=_soft_shadow("000000", alpha(14000)))
        )
        sid += 1
        shapes.append(
            _shape(sid, fx + int(fw * 0.10), fy + int(fh * 0.34), int(fw * 0.12), int(fw * 0.12),
                   geom="ellipse", fill=_solid(accent2, alpha(80000)))
        )
        sid += 1
        shapes.append(
            _shape(sid, fx + int(fw * 0.30), fy + int(fh * 0.30), int(fw * 0.52), max(42000, int(fh * 0.13)),
                   geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(30000)))
        )
        sid += 1
        shapes.append(
            _shape(sid, fx + int(fw * 0.30), fy + int(fh * 0.58), int(fw * 0.36), max(34000, int(fh * 0.10)),
                   geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(17000)))
        )
        sid += 1
        return shapes, sid

    if style != "dashboard":
        # 分节页：右侧只留圆环 + 三条悬浮光带，给巨大序号让位
        for index, frac in enumerate((0.62, 0.56, 0.48)):
            shapes.append(
                _shape(
                    sid,
                    int(width * (0.60 + frac * 0.28)),
                    int(height * (0.68 + index * 0.055)),
                    int(width * 0.24),
                    max(52000, int(height * 0.016)),
                    geom="roundRect",
                    adj=50000,
                    fill=_solid("FFFFFF", alpha(22000 - index * 5000)),
                )
            )
            sid += 1
        return shapes, sid

    px, py = int(width * 0.605), int(height * 0.155)
    pw, ph = int(width * 0.315), int(height * 0.61)
    shapes.append(
        _shape(
            sid,
            px,
            py,
            pw,
            ph,
            geom="roundRect",
            adj=4200,
            fill=_solid("FFFFFF", alpha(8000)),
            line="FFFFFF",
            line_w=12700,
            line_alpha=alpha(30000),
            shadow=_soft_shadow("000000", alpha(20000)),
        )
    )
    sid += 1
    # 面板顶栏
    shapes.append(
        _shape(sid, px + int(pw * 0.075), py + int(ph * 0.075), int(pw * 0.34), max(52000, int(ph * 0.035)),
               geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(28000)))
    )
    sid += 1
    dot = max(46000, int(pw * 0.032))
    for index in range(3):
        shapes.append(
            _shape(
                sid,
                px + int(pw * 0.76) + index * int(pw * 0.068),
                py + int(ph * 0.072),
                dot,
                dot,
                geom="ellipse",
                fill=_solid(accent2 if index == 0 else "FFFFFF", alpha(76000 if index == 0 else 26000)),
            )
        )
        sid += 1
    shapes.append(
        _shape(sid, px + int(pw * 0.075), py + int(ph * 0.155), int(pw * 0.85), max(7000, int(ph * 0.008)),
               fill=_solid("FFFFFF", alpha(18000)))
    )
    sid += 1
    # 三个指标骨架块
    for index in range(3):
        bx = px + int(pw * (0.075 + index * 0.285))
        by = py + int(ph * 0.205)
        bw, bh = int(pw * 0.245), int(ph * 0.15)
        shapes.append(
            _shape(sid, bx, by, bw, bh, geom="roundRect", adj=9000,
                   fill=_solid("FFFFFF", alpha(13000)), line="FFFFFF", line_w=6350, line_alpha=alpha(18000))
        )
        sid += 1
        shapes.append(
            _shape(sid, bx + int(bw * 0.16), by + int(bh * 0.22), int(bw * 0.42), max(36000, int(bh * 0.16)),
                   geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(28000)))
        )
        sid += 1
        shapes.append(
            _shape(sid, bx + int(bw * 0.16), by + int(bh * 0.55), int(bw * 0.60), max(30000, int(bh * 0.12)),
                   geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(15000)))
        )
        sid += 1
    # 柱状图
    base_y = py + int(ph * 0.87)
    max_h = int(ph * 0.44)
    bar_w = int(pw * 0.085)
    for index, ratio in enumerate((0.38, 0.52, 0.45, 0.72, 0.90)):
        bx = px + int(pw * 0.085) + index * int(pw * 0.175)
        bh = max(int(max_h * ratio), 90000)
        shapes.append(
            _shape(sid, bx, base_y - bh, bar_w, bh, geom="roundRect", adj=35000,
                   fill=_solid(accent2 if index == 4 else "FFFFFF", alpha(65000 if index == 4 else 21000)))
        )
        sid += 1
    shapes.append(
        _shape(sid, px + int(pw * 0.075), base_y, int(pw * 0.85), max(7000, int(ph * 0.008)),
               fill=_solid("FFFFFF", alpha(21000)))
    )
    sid += 1
    # 左下悬浮小卡，增加层次
    fx, fy = int(width * 0.545), int(height * 0.565)
    fw, fh = int(width * 0.175), int(height * 0.16)
    shapes.append(
        _shape(sid, fx, fy, fw, fh, geom="roundRect", adj=6500,
               fill=_solid("FFFFFF", alpha(15000)), line="FFFFFF", line_w=12700,
               line_alpha=alpha(32000), shadow=_soft_shadow("000000", alpha(16000)))
    )
    sid += 1
    d = max(56000, int(fw * 0.14))
    shapes.append(
        _shape(sid, fx + int(fw * 0.12), fy + int(fh * 0.24), d, d, geom="ellipse",
               fill=_solid(accent2, alpha(80000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, fx + int(fw * 0.32), fy + int(fh * 0.30), int(fw * 0.50), max(42000, int(fh * 0.10)),
               geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(28000)))
    )
    sid += 1
    shapes.append(
        _shape(sid, fx + int(fw * 0.32), fy + int(fh * 0.56), int(fw * 0.38), max(34000, int(fh * 0.085)),
               geom="roundRect", adj=50000, fill=_solid("FFFFFF", alpha(16000)))
    )
    sid += 1
    # 点阵
    dd = max(36000, int(width * 0.0075))
    for col in range(2):
        for row in range(3):
            shapes.append(
                _shape(sid, int(width * 0.59) + col * int(width * 0.023), int(height * 0.80) + row * int(height * 0.034),
                       dd, dd, geom="ellipse", fill=_solid("FFFFFF", alpha(26000)))
            )
            sid += 1
    return shapes, sid


def _cover_backdrop(
    sid: int, pal: dict[str, str], width: int, height: int, *, image_rel: str = "", motif: str = "dashboard"
) -> tuple[list[str], int]:
    """封面/分节/结束页共用底：主题渐变 + 可选素材图 + 渐变压暗蒙版 + 右半主题装饰画。"""
    style = motif if motif in ("dashboard", "rings", "editorial", "auto_ev") else "dashboard"
    grad_start, grad_end = pal["grad_start"], pal["grad_end"]
    shapes: list[str] = [
        _shape(
            sid,
            0,
            0,
            width,
            height,
            fill=_grad_stops(
                [(0, grad_start, None), (100000, _mix_hex(grad_start, grad_end, 0.82), None)],
                int(pal.get("grad_ang") or 2700000),
            ),
        )
    ]
    sid += 1
    if image_rel:
        shapes.append(
            _PIC.format(sid=sid, rid=image_rel, x=0, y=0, cx=width, cy=height,
                        line=grad_start, shadow="")
        )
        sid += 1
        shapes.append(
            _shape(
                sid,
                0,
                0,
                width,
                height,
                fill=_grad_stops(
                    [
                        (0, grad_start, 94000),
                        (14000, grad_start, 89000),
                        (28000, grad_start, 81000),
                        (42000, grad_start, 70000),
                        (56000, grad_start, 58000),
                        (70000, grad_start, 46000),
                        (84000, grad_start, 35000),
                        (100000, grad_start, 27000),
                    ],
                    0,
                ),
            )
        )
        sid += 1
        vignette_h = int(height * 0.56)
        shapes.append(
            _shape(
                sid,
                0,
                height - vignette_h,
                width,
                vignette_h,
                fill=_grad_stops(
                    [(0, grad_start, 0), (32000, grad_start, 11000), (66000, grad_start, 28000), (100000, grad_start, 50000)],
                    5400000,
                ),
            )
        )
        sid += 1
        shapes.append(
            _shape(sid, int(width * 0.66), -int(height * 0.34), int(width * 0.52), int(width * 0.52),
                   geom="ellipse", fill="", line="FFFFFF", line_w=18000, line_alpha=13000)
        )
        sid += 1
        return shapes, sid

    motif_shapes, sid = _cover_motif(sid, pal, width, height, style=style)
    shapes.extend(motif_shapes)
    mask_w = int(width * 0.68)
    shapes.append(
        _shape(
            sid,
            0,
            0,
            mask_w,
            height,
            fill=_grad_stops([(0, grad_start, 76000), (100000, grad_start, 0)], 0),
        )
    )
    sid += 1
    return shapes, sid


def _header(
    sid: int,
    pal: dict[str, str],
    width: int,
    title: str,
    *,
    kicker: str = "",
    subtitle: str = "",
) -> tuple[list[str], int]:
    """内容页页头：小序号 + 标题 + 可选副题。形状顺序固定，标题永远是本页第一个带字的形状。"""
    fam = _pal_family(pal)
    if fam == "swiss":
        return _header_swiss(sid, pal, width, title, kicker=kicker, subtitle=subtitle)
    if fam == "banner":
        return _header_banner(sid, pal, width, title, kicker=kicker, subtitle=subtitle)
    if fam == "ink":
        return _header_ink(sid, pal, width, title, kicker=kicker, subtitle=subtitle)
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes: list[str] = []
    if len(title) <= 16:
        title_size = 3400
    elif len(title) <= 24:
        title_size = 3000
    else:
        title_size = 2700
    # 中文长标题按可用宽度估算行数：优先缩字号保持单行；仍放不下时允许两行，
    # 把副题随之下移，避免副题压在第二行标题上（权重：中文 1.0，西文/数字 0.56）。
    avail_pt = max(content_w / 12700.0 * 0.92, 120.0)
    units = sum(1.0 if ord(ch) > 0x2E80 else 0.56 for ch in title)
    units = max(units, 1.0)
    fit_single = int(avail_pt / units * 100)
    if units * (title_size / 100.0) <= avail_pt:
        title_lines = 1
    elif fit_single >= 2300:
        title_size = min(title_size, fit_single)
        title_lines = 1
    else:
        title_size = max(2200, min(title_size, int(avail_pt * 2 / units * 100)))
        title_lines = max(1, math.ceil(units * (title_size / 100.0) / avail_pt))
    line_h = int(title_size * 127 * 0.98)
    title_box_h = max(780000, title_lines * line_h + 120000)
    kicker_txt = kicker.strip()
    # 标题永远先写：读取端按第一段带字形状认标题，页眉序号只是装饰，不能抢在标题前。
    title_y = int(_TITLE_TOP * 0.92) + (440000 if kicker_txt else 120000)
    shapes.append(
        _text_box(
            sid,
            margin_x,
            title_y,
            content_w,
            title_box_h,
            _para(title, title_size, pal["title"], bold=True, line_pct=98000),
            anchor="t",
        )
    )
    sid += 1
    if kicker_txt:
        shapes.append(
            _shape(sid, margin_x, int(_TITLE_TOP * 0.72) + 300000, 520000, 50000,
                   fill=_solid(pal["accent"]))
        )
        sid += 1
    else:
        shapes.append(
            _shape(sid, margin_x, int(_TITLE_TOP * 0.84), 520000, 50000, fill=_solid(pal["accent"]))
        )
        sid += 1
    if subtitle:
        sub_y = title_y + (690000 if title_lines == 1 else title_lines * line_h + 180000)
        shapes.append(
            _text_box(
                sid,
                margin_x,
                sub_y,
                content_w,
                400000,
                _para(_clip(subtitle, 72), 1350, pal["muted"], line_pct=112000),
                anchor="t",
            )
        )
        sid += 1
    return shapes, sid


def _footer(
    sid: int,
    pal: dict[str, str],
    width: int,
    height: int,
    *,
    page_no: str,
    deck_title: str,
) -> tuple[list[str], int]:
    fam = _pal_family(pal)
    if fam == "swiss":
        return _footer_swiss(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    if fam == "banner":
        return _footer_banner(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    if fam == "ink":
        return _footer_ink(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    margin_x = _MARGIN_X
    shapes: list[str] = []
    if deck_title:
        shapes.append(
            _text_box(
                sid,
                margin_x,
                height - 350000,
                5200000,
                220000,
                _para(_clip(deck_title, 26), 900, pal["muted"]),
                anchor="ctr",
                deco=True,
            )
        )
        sid += 1
    shapes.append(
        _text_box(
            sid,
            width - margin_x - 1500000,
            height - 350000,
            1500000,
            220000,
            _para(page_no, 950, pal["muted"], align="r"),
            anchor="ctr",
            deco=True,
        )
    )
    sid += 1
    return shapes, sid


#: 各家族页眉里「标题字号上限 / 下限」，banner 在通栏色带里排、ink 居中排。
def _header_swiss(
    sid: int, pal: dict[str, str], width: int, title: str, *, kicker: str = "", subtitle: str = ""
) -> tuple[list[str], int]:
    """瑞士网格页眉：左上角主题色小方块 + 序号，左对齐墨色大标题，底部一条细墨线收口。"""
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes: list[str] = []
    if kicker.strip():
        shapes.append(_shape(sid, margin_x, 330000, 150000, 150000, fill=_solid(pal["accent"])))
        sid += 1
        shapes.append(
            _text_box(sid, margin_x + 220000, 295000, 1400000, 220000,
                      _para(kicker.strip().upper(), 1150, pal["accent"], bold=True, spc=120),
                      anchor="ctr", deco=True)
        )
        sid += 1
    if len(title) <= 16:
        title_size = 3200
    elif len(title) <= 24:
        title_size = 2900
    else:
        title_size = 2600
    avail_pt = max(content_w / 12700.0 * 0.94, 120.0)
    units = max(sum(1.0 if ord(ch) > 0x2E80 else 0.56 for ch in title), 1.0)
    fit_single = int(avail_pt / units * 100)
    if units * (title_size / 100.0) <= avail_pt:
        title_lines = 1
    elif fit_single >= 2200:
        title_size = min(title_size, fit_single)
        title_lines = 1
    else:
        title_size = max(2100, min(title_size, int(avail_pt * 2 / units * 100)))
        title_lines = max(1, math.ceil(units * (title_size / 100.0) / avail_pt))
    line_h = int(title_size * 127 * 0.98)
    title_box_h = max(620000, title_lines * line_h + 80000)
    title_y = 560000
    shapes.append(
        _text_box(sid, margin_x, title_y, content_w, title_box_h,
                  _para(title, title_size, pal["title"], bold=True, line_pct=96000), anchor="t")
    )
    sid += 1
    bottom = title_y + title_box_h
    if subtitle:
        sub_y = max(bottom + 40000, 1_150_000)
        shapes.append(
            _text_box(sid, margin_x, sub_y, content_w, 360000,
                      _para(_clip(subtitle, 72), 1300, pal["muted"], line_pct=110000), anchor="t")
        )
        sid += 1
        bottom = sub_y + 360000
    rule_y = min(max(bottom + 110000, 1_820_000), 2_040_000)
    shapes.append(_shape(sid, margin_x, rule_y, content_w, 12700, fill=_solid(pal["title"])))
    sid += 1
    return shapes, sid


def _header_banner(
    sid: int, pal: dict[str, str], width: int, title: str, *, kicker: str = "", subtitle: str = ""
) -> tuple[list[str], int]:
    """通栏海报页眉：标题反白压在顶部深色通栏色带里，副题落在带下浅色区。"""
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    band_h = _BANNER_BAND_H
    shapes: list[str] = []
    soft = _mix_hex("FFFFFF", pal.get("grad_end") or pal["accent"], 0.30)
    has_kicker = bool(kicker.strip())
    title_w = content_w - (1500000 if has_kicker else 0)
    if len(title) <= 16:
        title_size = 3000
    elif len(title) <= 26:
        title_size = 2600
    else:
        title_size = 2300
    lines, title_size = _fit_title_lines(title, title_w, max_size=title_size, min_size=1900)
    title_paras = "".join(
        _para(line, title_size, "FFFFFF", bold=True, line_pct=96000 if len(lines) == 1 else 92000)
        for line in lines
    )
    shapes.append(
        _text_box(sid, margin_x, 110000, title_w, band_h - 190000, title_paras, anchor="ctr")
    )
    sid += 1
    if has_kicker:
        shapes.append(
            _text_box(sid, width - margin_x - 1300000, 150000, 1300000, band_h - 300000,
                      _para(kicker.strip().upper(), 1100, soft, bold=True, align="r", spc=120),
                      anchor="ctr", deco=True)
        )
        sid += 1
    if subtitle:
        shapes.append(_shape(sid, margin_x, band_h + 170000, 160000, 42000, fill=_solid(pal["accent"])))
        sid += 1
        shapes.append(
            _text_box(sid, margin_x + 260000, band_h + 110000, content_w - 260000, 360000,
                      _para(_clip(subtitle, 74), 1300, pal["muted"], line_pct=110000), anchor="ctr")
        )
        sid += 1
    return shapes, sid


def _header_ink(
    sid: int, pal: dict[str, str], width: int, title: str, *, kicker: str = "", subtitle: str = ""
) -> tuple[list[str], int]:
    """宣纸国风页眉：标题居中、上方朱砂「— 01 —」小标、下方一枚朱砂短线。"""
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    text_w = int(content_w * 0.78)
    tx = margin_x + (content_w - text_w) // 2
    shapes: list[str] = []
    if len(title) <= 12:
        title_size = 3400
    elif len(title) <= 20:
        title_size = 3000
    else:
        title_size = 2600
    lines, title_size = _fit_title_lines(title, text_w, max_size=title_size, min_size=2100)
    title_paras = "".join(
        _para(line, title_size, pal["title"], bold=True, align="c", line_pct=98000) for line in lines
    )
    line_h = int(title_size * 127 * 0.98)
    title_h = max(600000, len(lines) * line_h + 100000)
    title_y = 660000
    shapes.append(_text_box(sid, tx, title_y, text_w, title_h, title_paras, anchor="t"))
    sid += 1
    if kicker.strip():
        shapes.append(
            _text_box(sid, tx, 400000, text_w, 240000,
                      _para(f"— {kicker.strip()} —", 1100, pal["accent"], bold=True, align="c", spc=160),
                      anchor="ctr", deco=True)
        )
        sid += 1
    bottom = title_y + title_h
    if subtitle:
        sub_y = bottom + 30000
        shapes.append(
            _text_box(sid, tx, sub_y, text_w, 340000,
                      _para(_clip(subtitle, 60), 1250, pal["muted"], align="c", line_pct=112000), anchor="t")
        )
        sid += 1
        bottom = sub_y + 340000
    orn_y = min(max(bottom + 80000, 1_800_000), 2_040_000)
    shapes.append(_shape(sid, width // 2 - 300000, orn_y, 600000, 22000, fill=_solid(pal["accent"])))
    sid += 1
    return shapes, sid


def _footer_swiss(
    sid: int, pal: dict[str, str], width: int, height: int, *, page_no: str, deck_title: str
) -> tuple[list[str], int]:
    margin_x = _MARGIN_X
    shapes: list[str] = []
    if deck_title:
        shapes.append(
            _text_box(sid, margin_x, height - 430000, 5600000, 240000,
                      _para(_clip(deck_title, 28), 900, pal["muted"]), anchor="ctr", deco=True)
        )
        sid += 1
    shapes.append(
        _text_box(sid, width - margin_x - 1500000, height - 430000, 1500000, 240000,
                  _para(f"— {page_no}", 950, pal["title"], bold=True, align="r"), anchor="ctr", deco=True)
    )
    sid += 1
    return shapes, sid


def _footer_banner(
    sid: int, pal: dict[str, str], width: int, height: int, *, page_no: str, deck_title: str
) -> tuple[list[str], int]:
    margin_x = _MARGIN_X
    shapes: list[str] = []
    if deck_title:
        shapes.append(
            _text_box(sid, margin_x, height - 400000, 5200000, 220000,
                      _para(_clip(deck_title, 26), 900, pal["muted"]), anchor="ctr", deco=True)
        )
        sid += 1
    shapes.append(
        _text_box(sid, width - margin_x - 1500000, height - 400000, 1500000, 220000,
                  _para(page_no, 1000, pal["accent"], bold=True, align="r"), anchor="ctr", deco=True)
    )
    sid += 1
    return shapes, sid


def _footer_ink(
    sid: int, pal: dict[str, str], width: int, height: int, *, page_no: str, deck_title: str
) -> tuple[list[str], int]:
    shapes: list[str] = []
    if deck_title:
        shapes.append(
            _text_box(sid, 420000, height - 500000, 4600000, 240000,
                      _para(_clip(deck_title, 24), 900, pal["muted"]), anchor="ctr", deco=True)
        )
        sid += 1
    shapes.append(
        _text_box(sid, width // 2 - 700000, height - 500000, 1400000, 240000,
                  _para(f"· {page_no} ·", 900, pal["muted"], align="c"), anchor="ctr", deco=True)
    )
    sid += 1
    return shapes, sid


def _cover_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, deck_title: str
) -> str:
    """封面入口：按版式家族分发；带主题插画（auto_ev）的封面沿用杂志家族那套矢量场景。"""
    fam = _pal_family(pal)
    if fam != "editorial":
        image_rel = str(page.get("_cover_rel") or page.get("_cover_image_rel") or "").strip()
        motif = str(page.get("motif") or page.get("cover_style") or "").strip().lower()
        if (not motif or motif == "auto") and not image_rel:
            motif = _infer_cover_motif(deck_title, page.get("title"), page.get("subtitle"), page.get("meta"))
        if not (motif == "auto_ev" and not image_rel):
            if fam == "swiss":
                return _cover_swiss(page, pal, width, height, deck_title=deck_title)
            if fam == "banner":
                return _cover_banner(page, pal, width, height, deck_title=deck_title)
            if fam == "ink":
                return _cover_ink(page, pal, width, height, deck_title=deck_title)
    return _cover_slide_editorial(page, pal, width, height, deck_title=deck_title)


def _cover_slide_editorial(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    image_rel = str(page.get("_cover_rel") or page.get("_cover_image_rel") or "").strip()
    motif = str(page.get("motif") or page.get("cover_style") or "").strip().lower()
    if (not motif or motif == "auto") and not image_rel:
        motif = _infer_cover_motif(deck_title, page.get("title"), page.get("subtitle"), page.get("meta"))
    if motif not in ("dashboard", "rings", "editorial", "auto_ev"):
        motif = "editorial" if pal["dark"] != "1" else "dashboard"
    shapes, sid = _cover_backdrop(2, pal, width, height, image_rel=image_rel, motif=motif)
    shapes.append(
        _shape(sid, margin_x, int(height * 0.225), 620000, 62000, geom="roundRect", adj=50000,
               fill=_solid("FFFFFF", 82000))
    )
    sid += 1
    title = str(page.get("title") or deck_title or "演示文稿").strip()
    title_size = 4600 if len(title) <= 12 else (4100 if len(title) <= 18 else (3600 if len(title) <= 26 else 3200))
    auto_ev = motif == "auto_ev" and not image_rel
    text_w = int(content_w * (0.53 if auto_ev else (0.56 if image_rel else 0.57)))
    if not image_rel and len(title) <= 12:
        # 无封面图时右侧留给主题插画/矢量面板，标题按可用宽度收一档，避免末字单独换行
        title_size = min(title_size, int(5.7 * 72 / max(len(title), 1) * 100))
    # 长标题优先按词义均衡拆两行，避免 PowerPoint 自动折行把「行业」「新能源」劈开
    title_lines, title_size = _fit_title_lines(
        title, text_w, max_size=title_size, min_size=max(2400, title_size - 900)
    )
    title_paras = "".join(
        _para(line, title_size, "FFFFFF", bold=True, line_pct=100000 if len(title_lines) > 1 else 96000)
        for line in title_lines
    )
    shapes.append(
        _text_box(
            sid,
            margin_x,
            int(height * 0.295),
            text_w,
            int(height * 0.29),
            title_paras,
            anchor="b",
        )
    )
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(
                sid,
                margin_x,
                int(height * 0.635),
                int(content_w * (0.50 if auto_ev else 0.60)),
                int(height * 0.12),
                _para(_clip(subtitle, 60), 1800, "EAF2FF", line_pct=112000),
                anchor="t",
            )
        )
        sid += 1
    meta = str(page.get("meta") or "").strip()
    if meta:
        shapes.append(
            _text_box(sid, margin_x, height - 430000, int(content_w * 0.65), 260000,
                      _para(_clip(meta, 60), 1000, "D9E6F8"), anchor="ctr")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _cover_swiss(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, deck_title: str
) -> str:
    """瑞士网格封面：白纸 + 分栏网格，左对齐墨色大标题；右侧 32% 为墨色实块或封面图。"""
    margin_x = _MARGIN_X
    image_rel = str(page.get("_cover_rel") or page.get("_cover_image_rel") or "").strip()
    shapes, sid = _chrome_swiss(2, pal, width, height)
    panel_x = int(width * 0.68)
    if image_rel:
        shapes.append(
            _PIC.format(sid=sid, rid=image_rel, x=panel_x, y=0, cx=width - panel_x, cy=height,
                        line=pal["title"], shadow="")
        )
        sid += 1
    else:
        shapes.append(
            _shape(sid, panel_x, 0, width - panel_x, height,
                   fill=_grad(pal["grad_start"], pal["grad_end"], 5400000))
        )
        sid += 1
        shapes.append(_shape(sid, panel_x + 440000, int(height * 0.24), 560000, 56000,
                             fill=_solid("FFFFFF", 82000)))
        sid += 1
        for k, alpha in enumerate((30000, 19000, 11000)):
            shapes.append(
                _shape(sid, panel_x + 440000, int(height * (0.54 + k * 0.045)),
                       int((width - panel_x) * 0.62), 12700, fill=_solid("FFFFFF", alpha))
            )
            sid += 1
    title = str(page.get("title") or deck_title or "演示文稿").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    meta = str(page.get("meta") or "").strip()
    text_w = int(width * 0.54)
    title_size = 5000 if len(title) <= 10 else (4300 if len(title) <= 16 else (3600 if len(title) <= 24 else 3000))
    lines, title_size = _fit_title_lines(title, text_w, max_size=title_size, min_size=2400)
    line_h = int(title_size * 127 * 0.98)
    title_h = max(700000, len(lines) * line_h + 140000)
    title_y = int(height * 0.30)
    shapes.append(_shape(sid, margin_x, title_y - 180000, 520000, 56000, fill=_solid(pal["accent"])))
    sid += 1
    title_paras = "".join(
        _para(line, title_size, pal["title"], bold=True, line_pct=94000 if len(lines) == 1 else 90000)
        for line in lines
    )
    shapes.append(_text_box(sid, margin_x, title_y, text_w, title_h, title_paras, anchor="t"))
    sid += 1
    cursor = title_y + title_h + 120000
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, cursor, int(width * 0.46), int(height * 0.16),
                      _para(_clip(subtitle, 60), 1700, pal["muted"], line_pct=116000), anchor="t")
        )
        sid += 1
    if meta:
        shapes.append(
            _text_box(sid, margin_x, height - 470000, int(width * 0.5), 260000,
                      _para(_clip(meta, 60), 1000, pal["muted"]), anchor="ctr")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _cover_banner(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, deck_title: str
) -> str:
    """通栏海报封面：全幅深色渐变（或封面图压暗）+ 反白大字 + 底部反白信息带。"""
    margin_x = _MARGIN_X
    image_rel = str(page.get("_cover_rel") or page.get("_cover_image_rel") or "").strip()
    grad_start = pal["grad_start"]
    grad_end = pal["grad_end"]
    shapes: list[str] = []
    sid = 2
    if image_rel:
        shapes.append(
            _PIC.format(sid=sid, rid=image_rel, x=0, y=0, cx=width, cy=height, line=grad_start, shadow="")
        )
        sid += 1
        shapes.append(
            _shape(sid, 0, 0, width, height, fill=_grad_stops(
                [(0, grad_start, 93000), (42000, grad_start, 78000), (76000, grad_start, 62000), (100000, grad_start, 52000)], 0))
        )
        sid += 1
    else:
        shapes.append(_shape(sid, 0, 0, width, height, fill=_grad(grad_start, grad_end, 4500000)))
        sid += 1
    ring = int(width * 0.52)
    shapes.append(
        _shape(sid, width - int(ring * 0.62), -int(ring * 0.34), ring, ring, geom="ellipse",
               fill="", line="FFFFFF", line_w=18000, line_alpha=13000)
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.56), int(height * 0.16), int(width * 0.30), int(width * 0.30),
               geom="ellipse", fill=_solid(pal.get("accent2") or pal["accent"], 12000))
    )
    sid += 1
    band_h = 980000
    shapes.append(_shape(sid, 0, height - band_h, width, band_h, fill=_solid("FFFFFF")))
    sid += 1
    shapes.append(_shape(sid, 0, height - band_h, int(width * 0.16), 64000, fill=_solid(pal["accent"])))
    sid += 1
    title = str(page.get("title") or deck_title or "演示文稿").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    meta = str(page.get("meta") or "").strip()
    title_size = 5400 if len(title) <= 10 else (4600 if len(title) <= 16 else (3900 if len(title) <= 24 else 3180))
    lines, title_size = _fit_title_lines(title, int(width * 0.80), max_size=title_size, min_size=2500)
    title_paras = "".join(
        _para(line, title_size, "FFFFFF", bold=True, line_pct=96000 if len(lines) == 1 else 90000)
        for line in lines
    )
    title_bottom = int(height * 0.62)
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.20), int(width * 0.80), title_bottom - int(height * 0.20),
                  title_paras, anchor="b")
    )
    sid += 1
    shapes.append(_shape(sid, margin_x, int(height * 0.665), 640000, 62000, fill=_solid(pal.get("accent2") or pal["accent"])))
    sid += 1
    soft = _mix_hex("FFFFFF", grad_end, 0.18)
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.70), int(width * 0.72), int(height * 0.10),
                      _para(_clip(subtitle, 60), 1700, soft, line_pct=114000), anchor="t")
        )
        sid += 1
    band_text = meta or deck_title
    if band_text:
        shapes.append(
            _text_box(sid, margin_x, height - band_h, int(width * 0.72), band_h, 
                      _para(_clip(band_text, 64), 1200, pal["grad_start"], bold=True), anchor="ctr")
        )
        sid += 1
    shapes.append(
        _shape(sid, width - margin_x - 260000, height - band_h + (band_h - 260000) // 2, 260000, 260000,
               fill=_solid(pal["accent"]))
    )
    sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _cover_ink(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, deck_title: str
) -> str:
    """宣纸国风封面：双线框 + 右上淡月 + 左侧朱砂竖条 + 墨色大字。"""
    margin_x = _MARGIN_X
    image_rel = str(page.get("_cover_rel") or page.get("_cover_image_rel") or "").strip()
    shapes, sid = _chrome_ink(2, pal, width, height)
    if image_rel:
        shapes.append(
            _PIC.format(sid=sid, rid=image_rel, x=0, y=0, cx=width, cy=height, line=pal["title"], shadow="")
        )
        sid += 1
        shapes.append(_shape(sid, 0, 0, width, height, fill=_solid(pal["bg"], 80000)))
        sid += 1
    moon = int(height * 0.32)
    shapes.append(
        _shape(sid, int(width * 0.72), int(height * 0.16), moon, moon, geom="ellipse",
               fill=_solid(pal["tint"], 85000))
    )
    sid += 1
    shapes.append(
        _shape(sid, int(width * 0.72), int(height * 0.16), moon, moon, geom="ellipse",
               fill="", line=pal["accent"], line_w=12700, line_alpha=32000)
    )
    sid += 1
    title = str(page.get("title") or deck_title or "演示文稿").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    meta = str(page.get("meta") or "").strip()
    text_w = int(width * 0.56)
    title_size = 4800 if len(title) <= 10 else (4200 if len(title) <= 16 else (3600 if len(title) <= 24 else 3000))
    lines, title_size = _fit_title_lines(title, text_w, max_size=title_size, min_size=2400)
    line_h = int(title_size * 127 * 0.98)
    title_h = max(720000, len(lines) * line_h + 140000)
    title_y = int(height * 0.30)
    shapes.append(_shape(sid, margin_x, title_y + 60000, 46000, title_h - 120000, fill=_solid(pal["accent"])))
    sid += 1
    title_paras = "".join(
        _para(line, title_size, pal["title"], bold=True, line_pct=96000 if len(lines) == 1 else 92000)
        for line in lines
    )
    shapes.append(_text_box(sid, margin_x + 180000, title_y, text_w - 180000, title_h, title_paras, anchor="t"))
    sid += 1
    cursor = title_y + title_h + 110000
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x + 180000, cursor, int(width * 0.46), int(height * 0.14),
                      _para(_clip(subtitle, 56), 1650, pal["muted"], line_pct=118000), anchor="t")
        )
        sid += 1
    if meta:
        shapes.append(
            _text_box(sid, margin_x + 180000, height - 560000, int(width * 0.5), 260000,
                      _para(_clip(meta, 60), 1000, pal["muted"]), anchor="ctr")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _section_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    ordinal: str, total: str, deck_title: str
) -> str:
    fam = _pal_family(pal)
    if fam == "swiss":
        return _section_swiss(page, pal, width, height, ordinal=ordinal)
    if fam == "banner":
        return _section_banner(page, pal, width, height, ordinal=ordinal)
    if fam == "ink":
        return _section_ink(page, pal, width, height, ordinal=ordinal)
    margin_x = _MARGIN_X
    shapes, sid = _cover_backdrop(2, pal, width, height, motif="rings")
    shapes.append(
        _shape(sid, margin_x, int(height * 0.285), 560000, 58000, geom="roundRect", adj=50000,
               fill=_solid(pal["accent2"], 85000))
    )
    sid += 1
    title = str(page.get("title") or "").strip()
    shapes.append(
        _text_box(
            sid,
            margin_x,
            int(height * 0.345),
            int(width * 0.64),
            int(height * 0.2),
            _para(_clip(title, 26), 3800, "FFFFFF", bold=True, line_pct=98000),
            anchor="b",
        )
    )
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.57), int(width * 0.56), 480000,
                      _para(_clip(subtitle, 40), 1500, "E6EEFA"), anchor="t")
        )
        sid += 1
    number = ordinal or "01"
    shapes.append(
        _text_box(sid, width - int(width * 0.3) - margin_x, int(height * 0.19), int(width * 0.3), int(height * 0.42),
                  _para(number, 10800, "FFFFFF", bold=True, align="r"), anchor="ctr", deco=True).replace(
            '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>',
            '<a:solidFill><a:srgbClr val="FFFFFF"><a:alpha val="15000"/></a:srgbClr></a:solidFill>',
        )
    )
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _section_swiss(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, ordinal: str
) -> str:
    """瑞士网格章节页：左半巨号序号，右侧竖线分隔放标题与副题。"""
    margin_x = _MARGIN_X
    shapes, sid = _chrome_swiss(2, pal, width, height)
    number = ordinal or "01"
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.22), int(width * 0.34), int(height * 0.5),
                  _para(number, 9000, pal["accent"], bold=True), anchor="ctr")
    )
    sid += 1
    div_x = margin_x + int(width * 0.36)
    shapes.append(_shape(sid, div_x, int(height * 0.26), 16000, int(height * 0.46), fill=_solid(pal["title"])))
    sid += 1
    title = str(page.get("title") or "").strip()
    lines, tsize = _fit_title_lines(title, int(width * 0.50), max_size=3800, min_size=2400)
    tparas = "".join(
        _para(line, tsize, pal["title"], bold=True, line_pct=98000 if len(lines) == 1 else 92000)
        for line in lines
    )
    shapes.append(
        _text_box(sid, div_x + 300000, int(height * 0.26), int(width * 0.50), int(height * 0.30),
                  tparas, anchor="ctr")
    )
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, div_x + 300000, int(height * 0.60), int(width * 0.46), 480000,
                      _para(_clip(subtitle, 44), 1400, pal["muted"]), anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _section_banner(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, ordinal: str
) -> str:
    """通栏海报章节页：整版深色渐变，右侧半透明巨号序号，左侧反白标题 + 强调短线。"""
    margin_x = _MARGIN_X
    grad_start, grad_end = pal["grad_start"], pal["grad_end"]
    shapes: list[str] = [
        _shape(2, 0, 0, width, height, fill=_grad(grad_start, grad_end, 4500000)),
        _shape(3, width - int(width * 0.36), -int(height * 0.14), int(width * 0.5), int(width * 0.5),
               geom="ellipse", fill="", line="FFFFFF", line_w=18000, line_alpha=11000),
    ]
    sid = 4
    number = ordinal or "01"
    shapes.append(
        _text_box(sid, width - int(width * 0.36) - margin_x, int(height * 0.12), int(width * 0.36),
                  int(height * 0.76),
                  _para(number, 11000, _mix_hex("FFFFFF", grad_end, 0.70), bold=True, align="r"),
                  anchor="ctr", deco=True)
    )
    sid += 1
    title = str(page.get("title") or "").strip()
    lines, tsize = _fit_title_lines(title, int(width * 0.56), max_size=3900, min_size=2400)
    tparas = "".join(
        _para(line, tsize, "FFFFFF", bold=True, line_pct=98000 if len(lines) == 1 else 92000)
        for line in lines
    )
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.26), int(width * 0.58), int(height * 0.26), tparas, anchor="b")
    )
    sid += 1
    shapes.append(_shape(sid, margin_x, int(height * 0.55), 760000, 62000, fill=_solid(pal.get("accent2") or pal["accent"])))
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.60), int(width * 0.52), 480000,
                      _para(_clip(subtitle, 44), 1500, _mix_hex("FFFFFF", grad_end, 0.20)), anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _section_ink(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, ordinal: str
) -> str:
    """宣纸国风章节页：居中朱砂序号 + 墨色大字 + 朱砂短线。"""
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _chrome_ink(2, pal, width, height)
    number = ordinal or "01"
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.235), content_w, 300000,
                  _para(f"— {number} —", 1300, pal["accent"], bold=True, align="c", spc=160),
                  anchor="ctr")
    )
    sid += 1
    title = str(page.get("title") or "").strip()
    lines, tsize = _fit_title_lines(title, int(content_w * 0.72), max_size=4000, min_size=2500)
    tparas = "".join(
        _para(line, tsize, pal["title"], bold=True, align="c", line_pct=98000 if len(lines) == 1 else 92000)
        for line in lines
    )
    shapes.append(
        _text_box(sid, margin_x + int(content_w * 0.14), int(height * 0.335), int(content_w * 0.72),
                  int(height * 0.22), tparas, anchor="ctr")
    )
    sid += 1
    shapes.append(_shape(sid, width // 2 - 340000, int(height * 0.585), 680000, 22000, fill=_solid(pal["accent"])))
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x + int(content_w * 0.18), int(height * 0.635), int(content_w * 0.64), 420000,
                      _para(_clip(subtitle, 40), 1400, pal["muted"], align="c"), anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _toc_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _chrome_background(2, pal, width, height)
    head, sid = _header(sid, pal, width, str(page.get("title") or "目录"), kicker="CONTENTS")
    shapes.extend(head)
    items = [str(item).strip() for item in page.get("items") or [] if str(item).strip()][:8]
    if not items:
        items = [str(item).strip() for item in page.get("bullets") or [] if str(item).strip()][:8]
    cols = 2 if len(items) > 4 else 1
    per_col = (len(items) + cols - 1) // cols if items else 1
    col_w = (content_w - (cols - 1) * 520000) // cols
    top = 2100000
    row_h = min(760000, (height - top - 700000) // max(per_col, 1))
    for i, item in enumerate(items):
        col = i // per_col
        row = i % per_col
        x = margin_x + col * (col_w + 520000)
        y = top + row * row_h
        shapes.append(
            _text_box(sid, x, y, 620000, row_h, _para(f"{i + 1:02d}", 1500, pal["accent"], bold=True),
                      anchor="ctr", deco=True)
        )
        sid += 1
        # 目录条目允许均衡两行完整显示，不再把结论式标题截成「……」
        toc_lines, toc_size = _fit_title_lines(item, col_w - 640000, max_size=1500, min_size=1250)
        toc_paras = "".join(
            _para(line, toc_size, pal["title"], bold=True,
                  line_pct=108000 if len(toc_lines) > 1 else 100000)
            for line in toc_lines
        )
        shapes.append(
            _text_box(sid, x + 640000, y, col_w - 640000, row_h, toc_paras, anchor="ctr")
        )
        sid += 1
        if row < per_col - 1:
            shapes.append(_shape(sid, x, y + row_h - 12000, col_w, 10000, fill=_solid(pal["line"])))
            sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _content_frame(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> tuple[list[str], int]:
    shapes, sid = _chrome_background(2, pal, width, height)
    head, sid = _header(
        sid,
        pal,
        width,
        str(page.get("title") or "正文"),
        kicker=str(page.get("kicker") or ""),
        subtitle=str(page.get("subtitle") or ""),
    )
    shapes.extend(head)
    return shapes, sid


def _bullets_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    bullets = [str(item).strip() for item in page.get("bullets") or [] if str(item).strip()]
    n = max(len(bullets), 1)
    top = 2320000 if page.get("subtitle") else 2120000
    bottom = height - 620000
    avail = bottom - top
    gap = 150000
    row_h = min(1180000, max(520000, (avail - gap * max(0, n - 1)) // n))
    total_h = row_h * n + gap * max(0, n - 1)
    start_y = top + (max(0, (avail - total_h) // 2) if total_h < avail else 0)
    variant = str(page.get("variant") or page.get("_variant") or "").strip().lower()
    editorial = variant in ("", "0", "editorial", "cards", "list")
    shadow = _soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                          16000 if pal["dark"] == "1" else 8000)
    fam = _pal_family(pal)
    if fam in ("swiss", "banner", "ink"):
        for i, item in enumerate(bullets):
            y = start_y + i * (row_h + gap)
            label, desc = _split_label(item)
            base_size = 2100 if n <= 3 else (1880 if n <= 5 else 1720)
            if not label and len(item) > 70:
                base_size = max(1560, base_size - 200)
            strong = pal["accent"] if i % 2 == 0 else (pal.get("accent2") or pal["accent"])
            if fam == "swiss":
                # 网格表格式：行顶一条细墨线，左栏大号序号，右栏墨色正文，不铺任何卡片
                shapes.append(_shape(sid, margin_x, y, content_w, 12700, fill=_solid(pal["title"], 55000)))
                sid += 1
                shapes.append(
                    _text_box(sid, margin_x, y + 40000, 920000, row_h - 120000,
                              _para(f"{i + 1:02d}", 2600 if n <= 4 else 2200, pal["accent"], bold=True),
                              anchor="ctr", deco=True)
                )
                sid += 1
                text_x = margin_x + 1_000_000
                text_w = content_w - 1_000_000
            elif fam == "banner":
                # 左侧整块实色序号块 + 右侧浅底正文，直角硬边
                block_w = 1_080_000
                shapes.append(_shape(sid, margin_x, y, block_w, row_h - 90000, fill=_solid(strong)))
                sid += 1
                shapes.append(
                    _text_box(sid, margin_x, y, block_w, row_h - 90000,
                              _para(f"{i + 1:02d}", 2800 if n <= 4 else 2300, "FFFFFF", bold=True, align="c"),
                              anchor="ctr", deco=True)
                )
                sid += 1
                shapes.append(
                    _sp_xml(sid, margin_x + block_w + 60000, y, content_w - block_w - 60000, row_h - 90000,
                            geom="rect", fill=_solid(pal["surface"]))
                )
                sid += 1
                text_x = margin_x + block_w + 320000
                text_w = content_w - block_w - 620000
            else:  # ink
                shapes.append(
                    _shape(sid, margin_x + 40000, y + 150000, 40000, max(200000, row_h - 400000),
                           fill=_solid(pal["accent"]))
                )
                sid += 1
                shapes.append(
                    _text_box(sid, margin_x + 200000, y, 760000, row_h - 90000,
                              _para(f"{i + 1:02d}", 2200, pal["accent"], bold=True), anchor="ctr", deco=True)
                )
                sid += 1
                text_x = margin_x + 980000
                text_w = content_w - 980000
                shapes.append(_shape(sid, margin_x, y + row_h - 40000, content_w, 9525, fill=_solid(pal["line"])))
                sid += 1
            if label:
                desc_size = 1600 if n <= 4 else 1450
                paras = (
                    _para(_clip(label, 22), base_size, pal["title"], bold=True, line_pct=105000)
                    + _para(_clip(desc, 118), desc_size, pal["body"], line_pct=118000, space_before=260)
                )
            else:
                paras = _para(_clip(item, 126), base_size, pal["body"], line_pct=116000)
            shapes.append(_text_box(sid, text_x, y, max(600000, text_w), row_h - 90000, paras, anchor="ctr"))
            sid += 1
        if fam == "swiss":
            shapes.append(
                _shape(sid, margin_x, start_y + total_h - 30000, content_w, 12700,
                       fill=_solid(pal["title"], 55000))
            )
            sid += 1
        foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
        shapes.extend(foot)
        return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                             shapes="".join(shapes))
    for i, item in enumerate(bullets):
        y = start_y + i * (row_h + gap)
        cy = max(380000, row_h - 80000)
        label, desc = _split_label(item)
        base_size = 2100 if n <= 3 else (1880 if n <= 5 else 1720)
        if not label and len(item) > 70:
            base_size = max(1560, base_size - 200)
        card_fill = _solid(_mix_hex(pal["surface"], pal["accent"], 0.065 if i % 2 == 0 else 0.0))
        shapes.append(
            _sp_xml(
                sid, margin_x, y, content_w, row_h - 90000, geom="roundRect", adj=7000,
                fill=card_fill, line=pal["line"], shadow=shadow,
            )
        )
        sid += 1
        strong = pal["accent"] if i % 2 == 0 else (pal.get("accent2") or pal["accent"])
        if editorial:
            shapes.append(_shape(sid, margin_x + 1, y + 160000, 56000,
                                 max(220000, row_h - 410000), fill=_solid(strong)))
            sid += 1
            shapes.append(
                _text_box(
                    sid, margin_x + 260000, y, 920000, row_h - 90000,
                    _para(f"{i + 1:02d}", 2600 if n <= 4 else 2200, strong, bold=True, align="l"),
                    anchor="ctr", deco=True,
                )
            )
            sid += 1
            text_x = margin_x + 1180000
            text_w = content_w - 1180000 - 260000
        else:
            block_w = int(content_w * 0.155)
            shapes.append(
                _shape(sid, margin_x, y, block_w, row_h - 90000, geom="roundRect", adj=7000,
                       fill=_solid(_mix_hex(pal["surface"], strong, 0.14)))
            )
            sid += 1
            shapes.append(
                _text_box(
                    sid, margin_x, y, block_w, row_h - 90000,
                    _para(f"{i + 1:02d}", 3000 if n <= 4 else 2400, strong, bold=True, align="ctr"),
                    anchor="ctr", deco=True,
                )
            )
            sid += 1
            shapes.append(_shape(sid, margin_x + block_w + 220000, y + 160000, 22000,
                                 max(240000, row_h - 400000), fill=_solid(strong)))
            sid += 1
            text_x = margin_x + block_w + 500000
            text_w = content_w - block_w - 780000
        if label:
            desc_size = 1600 if n <= 4 else 1450
            paras = (
                _para(_clip(label, 22), base_size, pal["title"], bold=True, line_pct=105000)
                + _para(_clip(desc, 118), desc_size, pal["body"], line_pct=118000, space_before=260)
            )
        else:
            paras = _para(_clip(item, 126), base_size, pal["body"], line_pct=116000)
        shapes.append(
            _text_box(sid, text_x, y, max(600000, text_w), row_h - 90000, paras, anchor="ctr")
        )
        sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _cards_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    items = [_item_text(item) for item in page.get("cards") or page.get("bullets") or [] if _item_text(item)][:6]
    n = len(items)
    if n == 0:
        foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
        shapes.extend(foot)
        return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                             shapes="".join(shapes))
    cols = 1 if n == 1 else (2 if n in (2, 4) else 3)
    rows = (n + cols - 1) // cols
    gap = 260000
    top = 2320000 if page.get("subtitle") else 2140000
    bottom = height - 660000
    card_w = (content_w - (cols - 1) * gap) // cols
    card_h = max(1300000, (bottom - top - (rows - 1) * gap) // rows)
    if rows == 1:
        card_h = min(card_h, 2800000)
    label_size = 2000 if n <= 4 else 1700
    desc_size = 1520 if n <= 4 else 1300
    fam = _pal_family(pal)
    if fam in ("swiss", "banner", "ink"):
        for i, item in enumerate(items):
            r, c = divmod(i, cols)
            x = margin_x + c * (card_w + gap)
            y = top + r * (card_h + gap)
            card_h_eff = min(card_h, bottom - top)
            accent = pal["accent"] if i % 2 == 0 else (pal.get("accent2") or pal["accent"])
            label, desc = _split_label(item)
            if not label:
                desc = item
            label = label or _clip(desc, 16)
            if fam == "swiss":
                # 直角细边框卡片：顶边墨条 + 左上大号序号，不用圆角、不用阴影、不用彩色圆章
                shapes.append(
                    _sp_xml(sid, x, y, card_w, card_h_eff, geom="rect", fill=_solid(pal["surface"]),
                            line=pal["title"], line_w=12700, line_alpha=38000)
                )
                sid += 1
                shapes.append(_shape(sid, x, y, card_w, 56000, fill=_solid(pal["title"])))
                sid += 1
                shapes.append(
                    _text_box(sid, x + 300000, y + 240000, 760000, 560000,
                              _para(f"{i + 1:02d}", 3000 if n <= 4 else 2400, pal["accent"], bold=True),
                              anchor="t")
                )
                sid += 1
                text_y = y + 900000
                text_h = max(480000, card_h_eff - 1080000)
            elif fam == "banner":
                # 顶部实色标题条放序号，正文压在白色直角块里
                shapes.append(_sp_xml(sid, x, y, card_w, card_h_eff, geom="rect", fill=_solid(pal["surface"])))
                sid += 1
                shapes.append(_shape(sid, x, y, card_w, 640000, fill=_solid(accent)))
                sid += 1
                shapes.append(
                    _text_box(sid, x + 260000, y, 760000, 640000,
                              _para(f"{i + 1:02d}", 2200, "FFFFFF", bold=True), anchor="ctr")
                )
                sid += 1
                text_y = y + 760000
                text_h = max(480000, card_h_eff - 900000)
            else:  # ink
                shapes.append(_shape(sid, x, y, 36000, card_h_eff, fill=_solid(pal["accent"])))
                sid += 1
                shapes.append(_shape(sid, x + 260000, y + 270000, 120000, 120000, fill=_solid(pal["accent"])))
                sid += 1
                shapes.append(
                    _text_box(sid, x + 460000, y + 160000, 700000, 360000,
                              _para(f"{i + 1:02d}", 1400, pal["accent"], bold=True), anchor="ctr")
                )
                sid += 1
                shapes.append(
                    _shape(sid, x + 260000, y + card_h_eff - 160000, card_w - 520000, 9525,
                           fill=_solid(pal["line"]))
                )
                sid += 1
                text_y = y + 580000
                text_h = max(480000, card_h_eff - 720000)
            if not label:
                continue
            body = _para(_clip(label, 20), label_size, pal["title"], bold=True, line_pct=108000)
            if desc and desc != label:
                body += _para(_clip(desc, 96 if n <= 4 else 78), desc_size, pal["body"], line_pct=120000, space_before=560)
            shapes.append(_text_box(sid, x + 280000, text_y, card_w - 560000, text_h, body, anchor="t"))
            sid += 1
        foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
        shapes.extend(foot)
        return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                             shapes="".join(shapes))
    for i, item in enumerate(items):
        r, c = divmod(i, cols)
        x = margin_x + c * (card_w + gap)
        y = top + r * (card_h + gap)
        accent = pal["accent"] if i % 2 == 0 else (pal.get("accent2") or pal["accent"])
        card_h_eff = min(card_h, bottom - top)
        shapes.append(
            _sp_xml(
                sid, x, y, card_w, card_h_eff, geom="roundRect", adj=6000,
                fill=_solid(_mix_hex(pal["surface"], accent, 0.035)),
                line=pal["line"], shadow=_soft_shadow(
                    "000000" if pal["dark"] == "1" else "0F172A", 18000 if pal["dark"] == "1" else 9000
                ),
            )
        )
        sid += 1
        shapes.append(
            _shape(sid, x + 1, y + 1, card_w - 2, 70000, geom="roundRect", adj=40000,
                   fill=_solid(accent))
        )
        sid += 1
        # 左侧细强调条：比整块色卡更克制，多张卡并排仍能点出节奏
        shapes.append(_shape(sid, x + 260000, y + 280000, 420000, 420000, geom="ellipse",
                             fill=_solid(accent, 18000)))
        sid += 1
        shapes.append(
            _sp_xml(
                sid, x + 260000, y + 280000, 420000, 420000, geom="ellipse",
                fill="", deco=True,
                txbody=_txbody(_para(f"{i + 1:02d}", 1050, accent, bold=True, align="ctr"), anchor="ctr"),
            )
        )
        sid += 1
        label, desc = _split_label(item)
        if not label:
            desc = item
        label = label or _clip(desc, 16)
        if not label:
            continue
        body = _para(_clip(label, 20), label_size, pal["title"], bold=True, line_pct=108000)
        if desc and desc != label:
            body += _para(_clip(desc, 96 if n <= 4 else 78), desc_size, pal["body"], line_pct=120000, space_before=560)
        shapes.append(
            _text_box(
                sid, x + 280000, y + 820000, card_w - 560000, max(480000, card_h_eff - 980000),
                body, anchor="t" if card_h_eff >= 2200000 else "ctr",
            )
        )
        sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _kpi_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    raw_items = [item for item in (page.get("kpis") or page.get("bullets") or []) if item][:4]
    metrics: list[tuple[str, str]] = []
    for item in raw_items:
        if isinstance(item, dict):
            value = str(item.get("value") or item.get("stat") or item.get("number") or "").strip()
            label = str(item.get("label") or item.get("title") or item.get("name") or "").strip()
            desc = str(item.get("desc") or item.get("description") or item.get("note") or "").strip()
            if label and desc:
                label = f"{label}：{desc}"
            metrics.append((value, label or desc))
            continue
        text = _item_text(item)
        value, label = _metric_parts(text)
        if value:
            metrics.append((value, label))
        else:
            metrics.append(("", text))
    n = max(len(metrics), 1)
    gap = 260000
    top = 2360000 if page.get("subtitle") else 2140000
    card_h = max(1800000, height - top - 720000)
    card_w = (content_w - (n - 1) * gap) // n
    max_len = max((len(value) for value, _ in metrics if value), default=4)
    if n <= 3:
        value_size = 5600 if max_len <= 4 else (4600 if max_len <= 6 else 4000)
    else:
        value_size = 4400 if max_len <= 4 else (3700 if max_len <= 6 else 3300)
    # 按卡片内宽估算最大数字的视觉宽度（中文 1.0、西文/数字 0.56），四张卡统一字号，
    # 避免「312.6万 / 辆」「18.8万 / 元」这种单位被挤到第二行的情况。
    inner_pt = max(card_w - 600000, 1) / 12700.0 * 0.86
    max_units = max(
        (sum(1.0 if ord(ch) > 0x2E80 else 0.56 for ch in _clip(value, 12)) for value, _ in metrics if value),
        default=4.0,
    )
    fit_size = int(inner_pt / max(max_units, 1.0) * 100)
    value_size = max(2200, min(value_size, fit_size))
    fam = _pal_family(pal)
    if fam in ("swiss", "banner", "ink"):
        for i, (value, label) in enumerate(metrics):
            x = margin_x + i * (card_w + gap)
            accent = pal["accent"] if i % 2 == 0 else (pal.get("accent2") or pal["accent"])
            head_label, note = _split_label(label)
            if fam == "swiss":
                # 网格指标：左侧细竖线分隔 + 顶部主题色短线 + 墨色大数字，不铺卡片
                shapes.append(_shape(sid, x, top, 12700, card_h, fill=_solid(pal["line"])))
                sid += 1
                shapes.append(_shape(sid, x + 240000, top + 320000, 320000, 46000, fill=_solid(accent)))
                sid += 1
                value_color, label_color, note_color = pal["title"], pal["title"], pal["muted"]
                text_x, text_w, text_y = x + 240000, card_w - 340000, top + 400000
            elif fam == "banner":
                # 深色实心指标块：白字数字 + 顶部主题色细条
                shapes.append(
                    _sp_xml(sid, x, top, card_w, card_h, geom="rect",
                            fill=_grad(pal["grad_start"], pal["grad_end"], 5400000))
                )
                sid += 1
                shapes.append(_shape(sid, x, top, card_w, 64000, fill=_solid(pal.get("accent2") or accent)))
                sid += 1
                value_color, label_color = "FFFFFF", "FFFFFF"
                note_color = _mix_hex("FFFFFF", pal["grad_end"], 0.30)
                text_x, text_w, text_y = x + 300000, card_w - 600000, top + 320000
            else:  # ink
                shapes.append(_shape(sid, x, top + 300000, 190000, 190000, fill=_solid(pal["accent"])))
                sid += 1
                shapes.append(_shape(sid, x, top, 9525, card_h, fill=_solid(pal["line"])))
                sid += 1
                value_color, label_color, note_color = pal["accent"], pal["title"], pal["muted"]
                text_x, text_w, text_y = x + 220000, card_w - 320000, top + 300000
            if value:
                paras = _para(_clip(value, 12), value_size, value_color, bold=True, line_pct=96000)
                paras += _para(_clip(head_label or label, 30), 1800 if n <= 3 else 1550, label_color, bold=True,
                               line_pct=115000, space_before=1600)
                if head_label and note:
                    note_size = 1250 if n <= 3 else 1050
                    paras += _para(_clip(note, 62), note_size, note_color, line_pct=120000, space_before=600)
            else:
                paras = _para(_clip(label, 84), 1750, label_color, bold=True, line_pct=122000)
            shapes.append(
                _text_box(sid, text_x, text_y, text_w, max(600000, card_h - 560000), paras, anchor="ctr")
            )
            sid += 1
        foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
        shapes.extend(foot)
        return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                             shapes="".join(shapes))
    for i, (value, label) in enumerate(metrics):
        x = margin_x + i * (card_w + gap)
        accent = pal["accent"] if i % 2 == 0 else (pal.get("accent2") or pal["accent"])
        shapes.append(
            _sp_xml(
                sid, x, top, card_w, card_h, geom="roundRect", adj=6500,
                fill=_solid(_mix_hex(pal["surface"], accent, 0.03)), line=pal["line"],
                shadow=_soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                                    18000 if pal["dark"] == "1" else 9000),
            )
        )
        sid += 1
        shapes.append(_shape(sid, x + 300000, top + 280000, 620000, 62000, geom="roundRect", adj=50000,
                             fill=_solid(accent)))
        sid += 1
        # 右下角装饰性微柱状图：让数字卡更像仪表盘而不是空白色块（全 Deco，不参与正文读取）
        bar_x0 = x + card_w - 300000 - 5 * 110000 + 38000
        for bi, ratio in enumerate((0.22, 0.36, 0.30, 0.52, 0.78)):
            bh = max(60000, int(420000 * ratio))
            shapes.append(
                _shape(sid, bar_x0 + bi * 110000, top + card_h - 220000 - bh, 62000, bh,
                       geom="roundRect", adj=38000,
                       fill=_solid(accent, 18000 if bi < 4 else 46000))
            )
            sid += 1
        head_label, note = _split_label(label)
        if value:
            paras = _para(_clip(value, 12), value_size, accent, bold=True, line_pct=96000)
            paras += _para(_clip(head_label or label, 30), 1800 if n <= 3 else 1550, pal["title"], bold=True,
                           line_pct=115000, space_before=1600)
            if head_label and note:
                note_size = 1250 if n <= 3 else 1050
                paras += _para(_clip(note, 62), note_size, pal["muted"], line_pct=120000, space_before=600)
        else:
            paras = _para(_clip(label, 84), 1750, pal["title"], bold=True, line_pct=122000)
        shapes.append(
            _text_box(sid, x + 300000, top + 460000, card_w - 600000, card_h - 600000,
                      paras, anchor="ctr")
        )
        sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _two_col_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    cols = page.get("columns") or []
    if len(cols) < 2:
        # 没有分栏信息就退回要点页的排法，不硬造两列空标题
        return _bullets_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    cols = cols[:2]
    gap = 300000
    top = 2320000 if page.get("subtitle") else 2120000
    panel_h = height - top - 700000
    panel_w = (content_w - gap) // 2
    # 两栏对比的标题字号统一取较小值，左右卡视觉一致；放不下时用均衡两行而不是省略号
    col_title_fits: list[tuple[list[str], int]] = []
    for col in cols:
        t = str(col.get("title") or "").strip()
        col_title_fits.append(
            _fit_title_lines(t, panel_w - 620000, max_size=1900, min_size=1450) if t else ([], 1900)
        )
    shared_title_size = min((size for lines, size in col_title_fits if lines), default=1900)
    for i, col in enumerate(cols):
        x = margin_x + i * (panel_w + gap)
        accent = pal["accent"] if i == 1 else (pal.get("accent2") or pal["accent"])
        shapes.append(
            _sp_xml(
                sid, x, top, panel_w, panel_h, geom="roundRect", adj=6000,
                fill=_solid(_mix_hex(pal["surface"], accent, 0.035)), line=pal["line"],
                shadow=_soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                                    16000 if pal["dark"] == "1" else 8000),
            )
        )
        sid += 1
        ctitle = str(col.get("title") or "").strip()
        items = [_item_text(item) for item in (col.get("items") or col.get("bullets") or col.get("points") or []) if _item_text(item)][:5]
        if not items and not ctitle:
            continue
        if ctitle:
            band_h = 760000
            right_band = i == 1
            shapes.append(
                _shape(sid, x + 12000, top + 12000, panel_w - 24000, band_h - 12000,
                       geom="roundRect", adj=8000,
                       fill=_solid(accent if right_band else _mix_hex(pal["surface"], accent, 0.16)))
            )
            sid += 1
            # 对比卡标题用预计算结果：两栏同字号，拆两行均衡排版，不再硬截 20 字加省略号
            ctitle_lines = col_title_fits[i][0] or [ctitle]
            ctitle_paras = "".join(
                _para(line, shared_title_size, "FFFFFF" if right_band else pal["title"], bold=True,
                      line_pct=104000 if len(ctitle_lines) > 1 else 100000)
                for line in ctitle_lines
            )
            shapes.append(
                _text_box(sid, x + 320000, top + 110000, panel_w - 620000, band_h - 120000,
                          ctitle_paras, anchor="ctr")
            )
            sid += 1
            shapes.append(_shape(sid, x + 320000, top + band_h + 60000, panel_w - 640000, 10000,
                                 fill=_solid(pal["line"])))
            sid += 1
        if not items:
            continue
        content_top = top + 940000 if ctitle else top + 280000
        content_h = max(400000, panel_h - (1160000 if ctitle else 460000))
        row_h = min(1080000, max(420000, content_h // max(len(items), 1)))
        start_y = content_top + max(0, (content_h - row_h * len(items)) // 2)
        for j, item in enumerate(items):
            y = start_y + j * row_h
            label, desc = _split_label(item)
            dot_size = 100000
            dot_y = y + (row_h - dot_size) // 2
            if not label:
                # 多行条目把圆点对齐首行中心，而不是整行高度中点
                inner_w = panel_w - 840000
                nlines = _wrapped_lines(item, inner_w / ((1520 / 100) * 12700))
                line_h = int((1520 / 100) * 12700 * 1.18)
                top_y = y + max(0, (row_h - line_h * nlines) // 2)
                dot_y = top_y + line_h // 2 - dot_size // 2
            shapes.append(_shape(sid, x + 330000, dot_y, dot_size, dot_size, geom="ellipse",
                                 fill=_solid(accent)))
            sid += 1
            if label:
                paras = _para(_clip(label, 24), 1600, pal["title"], bold=True, line_pct=115000)
                paras += _para(_clip(desc, 68), 1320, pal["body"], line_pct=118000, space_before=260)
            else:
                paras = _para(_clip(item, 78), 1520, pal["body"], line_pct=118000)
            shapes.append(
                _text_box(sid, x + 540000, y, panel_w - 840000, row_h - 26000, paras, anchor="ctr")
            )
            sid += 1
    # 中间 VS 徽章：让双栏对比一眼可读（Deco，不参与文本提取）
    badge = 440000
    bx = margin_x + panel_w + gap // 2 - badge // 2
    by = top + int(panel_h * 0.42)
    shapes.append(
        _sp_xml(
            sid, bx, by, badge, badge, geom="ellipse",
            fill=_solid(pal["accent"]), line=pal["surface"], line_w=38100, deco=True,
            shadow=_soft_shadow("000000", 22000 if pal["dark"] == "1" else 12000),
            txbody=_txbody(_para("VS", 1250, "FFFFFF", bold=True, align="ctr"), anchor="ctr"),
        )
    )
    sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _timeline_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    raw_items = page.get("items") or page.get("bullets") or []
    items: list[dict[str, str]] = []
    for raw in list(raw_items)[:5]:
        if isinstance(raw, dict):
            items.append(
                {
                    "time": str(raw.get("time") or raw.get("date") or "").strip(),
                    "title": str(raw.get("title") or raw.get("label") or "").strip(),
                    "desc": str(raw.get("desc") or raw.get("text") or "").strip(),
                }
            )
        else:
            label, desc = _split_label(str(raw).strip())
            items.append({"time": "", "title": label or str(raw).strip(), "desc": desc})
    if len(items) < 2:
        fallback = {**page, "layout": "bullets", "bullets": page.get("bullets") or [f"{x['title']} {x['desc']}".strip() for x in items]}
        return _bullets_slide(fallback, pal, width, height, page_no=page_no, deck_title=deck_title)

    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    top = 2320000 if page.get("subtitle") else 2120000
    bottom = height - 700000
    area_h = bottom - top
    accent = pal["accent"]
    accent2 = pal.get("accent2", accent)
    n = len(items)
    shadow = _soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                          18000 if pal["dark"] == "1" else 9000)

    if height > width:
        # 竖版：上下时间轴，文字在右
        line_x = margin_x + 190000
        row_h = area_h // n
        shapes.append(_shape(sid, line_x - 12000, top + 190000, 24000, row_h * (n - 1), fill=_solid(pal["line"])))
        sid += 1
        for i, item in enumerate(items):
            y = top + i * row_h
            shapes.append(
                _sp_xml(
                    sid, line_x - 140000, y + 30000, 360000, 360000, geom="ellipse",
                    fill=_solid(accent if i == 0 else pal["surface"]), line=accent,
                    txbody=_txbody(_para(str(i + 1), 1200, pal["bg"] if i == 0 else accent, bold=True, align="ctr"), anchor="ctr"),
                )
            )
            sid += 1
            tx = line_x + 360000
            tw = width - margin_x - tx
            paras = ""
            if item["time"]:
                paras += _para(_clip(item["time"], 18), 1300, accent, bold=True, line_pct=110000)
            paras += _para(_clip(item["title"], 24 if n <= 3 else 20), 1720 if n <= 3 else 1480, pal["title"], bold=True, line_pct=115000, space_before=220)
            if item["desc"]:
                paras += _para(_clip(item["desc"], 72 if n <= 3 else 48), 1250 if n <= 3 else 1080, pal["body"], line_pct=120000, space_before=280)
            shapes.append(_text_box(sid, tx, y, tw, row_h - 80000, paras, anchor="ctr"))
            sid += 1
    else:
        gap = 230000
        col_w = (content_w - gap * (n - 1)) // n
        circle = 360000
        axis_y = top + 170000
        first_cx = margin_x + circle // 2
        last_cx = margin_x + (n - 1) * (col_w + gap) + circle // 2
        shapes.append(_shape(sid, first_cx, axis_y, max(1, last_cx - first_cx), 36000, fill=_solid(pal["line"])))
        sid += 1
        shapes.append(_shape(sid, first_cx, axis_y, max(1, int((last_cx - first_cx) * 0.62)), 36000, fill=_solid(accent)))
        sid += 1
        card_top = top + 520000
        card_h = min(max(1600000, bottom - card_top), 3400000)
        dense = n >= 4
        date_re = re.compile(r"^(?:19|20)\d{2}\s*(?:年|[-/.]|\.)\s*[0-9一二三四五六七八九十]{1,2}(?:\s*[-—~至]\s*[0-9一二三四五六七八九十]{1,2})?\s*(?:月|季度|Q[1-4])?$")
        for i, item in enumerate(items):
            time_txt, title_txt, desc_txt = item["time"], item["title"], item["desc"]
            if not time_txt and title_txt and desc_txt and date_re.match(title_txt):
                time_txt, title_txt = title_txt, ""
            elif time_txt and title_txt and not desc_txt and len(title_txt) > 12:
                # 「- 2026-07：v2.2 发布，遗留 bug 清零…」解析成 time + title，正文放到 desc 完整展示
                title_txt, desc_txt = "", title_txt
            x = margin_x + i * (col_w + gap)
            shapes.append(
                _sp_xml(
                    sid, x, axis_y, circle, circle, geom="ellipse",
                    fill=_solid(accent), shadow=shadow,
                    txbody=_txbody(_para(str(i + 1), 1250, pal["bg"], bold=True, align="ctr"), anchor="ctr"),
                )
            )
            sid += 1
            shapes.append(
                _sp_xml(
                    sid, x, card_top, col_w, card_h, geom="roundRect", adj=6500,
                    fill=_solid(pal["surface"]), line=pal["line"], shadow=shadow,
                )
            )
            sid += 1
            shapes.append(_shape(sid, x + 260000, card_top + 300000, 500000, 56000, geom="roundRect", adj=50000,
                                 fill=_solid(accent2 if i % 2 else accent)))
            sid += 1
            paras = ""
            if time_txt:
                paras += _para(_clip(time_txt, 18), 1250 if dense else 1350, accent, bold=True, line_pct=110000)
            if title_txt:
                paras += _para(_clip(title_txt, 22 if dense else 26), 1500 if dense else 1800, pal["title"], bold=True,
                               line_pct=116000, space_before=220 if dense else 240)
            if desc_txt:
                paras += _para(_clip(desc_txt, 60 if dense else 78), 1150 if dense else 1350,
                               pal["body"], line_pct=124000 if dense else 128000,
                               space_before=240 if (dense and not title_txt) else (280 if dense else 420))
            shapes.append(
                _text_box(sid, x + 230000, card_top + 460000, col_w - 440000, max(400000, card_h - 600000),
                          paras, anchor="ctr")
            )
            sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _matrix_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    raw_cells = page.get("cells") or []
    cells: list[dict[str, Any]] = []
    for raw in list(raw_cells)[:4]:
        if isinstance(raw, dict):
            title = str(raw.get("title") or "").strip()
            items = [str(x).strip() for x in (raw.get("items") or raw.get("bullets") or []) if str(x).strip()]
            if title or items:
                cells.append({"title": title or f"象限 {len(cells) + 1}", "items": items[:4]})
    if len(cells) < 2:
        fallback = {**page, "layout": "bullets", "bullets": page.get("bullets") or [c["title"] for c in cells]}
        return _bullets_slide(fallback, pal, width, height, page_no=page_no, deck_title=deck_title)

    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    top = 2320000 if page.get("subtitle") else 2120000
    bottom = height - 680000
    area_h = bottom - top
    gap = 220000
    shadow = _soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                          18000 if pal["dark"] == "1" else 9000)
    n = len(cells)
    accents = [pal["accent"], pal.get("accent2", pal["accent"])]
    if n == 2:
        col_w = (content_w - gap) // 2
        boxes = [(margin_x, top, col_w, area_h), (margin_x + col_w + gap, top, col_w, area_h)]
    else:
        col_w = (content_w - gap) // 2
        row_h = (area_h - gap) // 2
        boxes = [
            (margin_x, top, col_w, row_h),
            (margin_x + col_w + gap, top, col_w, row_h),
            (margin_x, top + row_h + gap, content_w if n == 3 else col_w, row_h),
        ]
        if n >= 4:
            boxes.append((margin_x + col_w + gap, top + row_h + gap, col_w, row_h))
    for i, cell in enumerate(cells[: len(boxes)]):
        x, y, w, h = boxes[i]
        accent = accents[i % len(accents)]
        shapes.append(
            _sp_xml(
                sid, x, y, w, h, geom="roundRect", adj=6000,
                fill=_solid(pal["surface"]), line=pal["line"], shadow=shadow,
            )
        )
        sid += 1
        shapes.append(_shape(sid, x, y, 160000, h, geom="roundRect", adj=50000, fill=_solid(accent)))
        sid += 1
        shapes.append(
            _sp_xml(
                sid, x + 360000, y + 280000, 520000, 520000, geom="ellipse",
                fill=_solid(accent, 18000), deco=True,
                txbody=_txbody(_para(f"{i + 1:02d}", 1050, accent, bold=True, align="ctr"), anchor="ctr"),
            )
        )
        sid += 1
        shapes.append(
            _text_box(
                sid, x + 1000000, y + 230000, w - 1400000, 580000,
                _para(_clip(cell["title"], 26), 1950 if n <= 2 else 1750, pal["title"], bold=True, line_pct=112000),
                anchor="ctr",
            )
        )
        sid += 1
        items = cell["items"]
        if items:
            paras = ""
            for item in items:
                label, desc = _split_label(item)
                line = f"{label}：{desc}" if label else item
                paras += _para("•  " + _clip(line, 82 if n <= 2 else 64), 1420 if n <= 2 else 1220,
                               pal["body"], line_pct=128000, space_before=340)
            shapes.append(
                _text_box(sid, x + 420000, y + 980000, w - 760000, max(300000, h - 1140000), paras, anchor="t")
            )
            sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _gallery_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    images = list(page.get("_gallery") or [])
    if not images:
        fallback = {**page, "layout": "bullets"}
        if not fallback.get("bullets"):
            fallback["bullets"] = [page.get("subtitle") or page.get("title") or "图片素材缺失"]
        return _bullets_slide(fallback, pal, width, height, page_no=page_no, deck_title=deck_title)
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    top = 2320000 if page.get("subtitle") else 2120000
    bottom = height - 660000
    area_h = bottom - top
    n = min(len(images), 6)
    cols = 1 if n == 1 else (2 if n in (2, 4) else 3)
    rows = (n + cols - 1) // cols
    gap = 200000
    cell_w = (content_w - (cols - 1) * gap) // cols
    cell_h = (area_h - (rows - 1) * gap) // rows
    shadow = _soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                          18000 if pal["dark"] == "1" else 9000)
    # 最后一行不足 cols 张时按整行居中，避免 5 张图出现 3+2 左对齐的缺口
    row_counts: list[int] = []
    remaining = n
    for row in range(rows):
        rows_left = rows - row
        count = min(cols, math.ceil(remaining / rows_left))
        row_counts.append(count)
        remaining -= count
    image_index = 0
    for r, count in enumerate(row_counts):
        row_w = count * cell_w + max(0, count - 1) * gap
        row_x = margin_x + (content_w - row_w) // 2
        y = top + r * (cell_h + gap)
        for c in range(count):
            image = images[image_index]
            image_index += 1
            x = row_x + c * (cell_w + gap)
            shapes.append(
                _sp_xml(
                    sid, x, y, cell_w, cell_h, geom="roundRect", adj=5200,
                    fill=_solid(pal["surface"]), line=pal["line"], shadow=shadow,
                )
            )
            sid += 1
            caption = str(image.get("caption") or "").strip()
            cap_h = 250000 if caption else 0
            pad = 90000
            px, py, pcx, pcy = _fit_box(
                int(image.get("width") or 1600), int(image.get("height") or 900),
                x + pad, y + pad, cell_w - pad * 2, max(100000, cell_h - pad * 2 - cap_h),
            )
            shapes.append(
                _PIC.format(sid=sid, rid=str(image.get("rel") or ""), x=px, y=py, cx=pcx, cy=pcy,
                            line=pal.get("line", "D9DEE6"), shadow="")
            )
            sid += 1
            if caption:
                shapes.append(
                    _text_box(
                        sid, x + 120000, y + cell_h - cap_h - 60000, cell_w - 240000, cap_h,
                        _para(_clip(caption, 34 if cols >= 3 else 52), 1000 if cols >= 3 else 1150,
                              pal["muted"], align="ctr"),
                        anchor="ctr",
                    )
                )
                sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _quote_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    quote = str(page.get("quote") or (page.get("bullets") or [""])[0] or "").strip()
    attribution = str(page.get("attribution") or "").strip()
    top = 2320000 if page.get("subtitle") else 2140000
    card_h = max(2400000, height - top - 680000)
    shapes.append(
        _sp_xml(
            sid, margin_x, top, content_w, card_h, geom="roundRect", adj=5200,
            fill=_solid(pal["surface"]), line=pal["line"],
            shadow=_soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                                16000 if pal["dark"] == "1" else 8000),
        )
    )
    sid += 1
    shapes.append(
        _shape(sid, margin_x, top + 420000, 90000, max(900000, card_h - 840000),
               fill=_grad(pal["grad_start"], pal["grad_end"], 5400000))
    )
    sid += 1
    shapes.append(
        _text_box(sid, margin_x + 440000, top + 250000, 1300000, 760000,
                  _para("“", 7000, pal["accent"], bold=True), anchor="t", deco=True)
    )
    sid += 1
    qsize = 3000 if len(quote) <= 40 else (2300 if len(quote) <= 80 else 1850)
    attr_h = 420000 if attribution else 0
    shapes.append(
        _text_box(
            sid, margin_x + 460000, top + 920000, content_w - 960000,
            max(1000000, card_h - 1180000 - attr_h),
            _para(_clip(quote, 130), qsize, pal["title"], bold=True, line_pct=132000), anchor="ctr",
        )
    )
    sid += 1
    if attribution:
        shapes.append(
            _text_box(sid, margin_x + 500000, top + card_h - 560000, content_w - 960000, 360000,
                      _para(_clip(attribution, 46), 1250, pal["muted"]), anchor="ctr")
        )
        sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _statement_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    text = str(page.get("statement") or (page.get("bullets") or [""])[0] or "").strip()
    size = 3200 if len(text) <= 28 else (2500 if len(text) <= 52 else 1950)
    top = 2320000 if page.get("subtitle") else 2140000
    card_h = max(2200000, height - top - 680000)
    shapes.append(
        _sp_xml(
            sid, margin_x, top, content_w, card_h, geom="roundRect", adj=5200,
            fill=_solid(pal["surface"]), line=pal["line"],
            shadow=_soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                                16000 if pal["dark"] == "1" else 8000),
        )
    )
    sid += 1
    shapes.append(
        _shape(sid, margin_x, top + 460000, 90000, max(800000, card_h - 920000),
               fill=_grad(pal["grad_start"], pal["grad_end"], 5400000))
    )
    sid += 1
    extra = str(page.get("subtitle") or "").strip()
    body_h = card_h - 620000 - (520000 if extra else 0)
    shapes.append(
        _text_box(
            sid, margin_x + 520000, top + 260000, content_w - 1040000, max(1000000, body_h),
            _para(_clip(text, 110), size, pal["title"], bold=True, line_pct=132000), anchor="ctr",
        )
    )
    sid += 1
    if extra:
        shapes.append(
            _text_box(sid, margin_x + 520000, top + card_h - 620000, content_w - 1040000, 420000,
                      _para(_clip(extra, 70), 1350, pal["muted"], line_pct=125000), anchor="ctr")
        )
        sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _closing_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int
) -> str:
    fam = _pal_family(pal)
    if fam == "swiss":
        return _closing_swiss(page, pal, width, height)
    if fam == "banner":
        return _closing_banner(page, pal, width, height)
    if fam == "ink":
        return _closing_ink(page, pal, width, height)
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _cover_backdrop(2, pal, width, height, motif="dashboard")
    shapes.append(_shape(sid, margin_x, int(height * 0.24), 620000, 62000, geom="roundRect", adj=50000,
                         fill=_solid("FFFFFF", 82000)))
    sid += 1
    title = str(page.get("title") or "谢谢").strip()
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.33), int(content_w * 0.56), int(height * 0.22),
                  _para(_clip(title, 24), 4200, "FFFFFF", bold=True, line_pct=98000), anchor="b")
    )
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.59), int(content_w * 0.52), 560000,
                      _para(_clip(subtitle, 56), 1600, "EAF2FF", line_pct=125000), anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _closing_swiss(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int
) -> str:
    margin_x = _MARGIN_X
    shapes, sid = _chrome_swiss(2, pal, width, height)
    shapes.append(_shape(sid, margin_x, int(height * 0.28), 620000, 60000, fill=_solid(pal["accent"])))
    sid += 1
    title = str(page.get("title") or "谢谢").strip()
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.34), int(width * 0.60), int(height * 0.22),
                  _para(_clip(title, 24), 4600, pal["title"], bold=True, line_pct=96000), anchor="b")
    )
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.60), int(width * 0.52), 560000,
                      _para(_clip(subtitle, 56), 1500, pal["muted"], line_pct=122000), anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _closing_banner(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int
) -> str:
    margin_x = _MARGIN_X
    grad_start, grad_end = pal["grad_start"], pal["grad_end"]
    shapes: list[str] = [
        _shape(2, 0, 0, width, height, fill=_grad(grad_start, grad_end, 4500000)),
        _shape(3, int(width * 0.64), -int(height * 0.26), int(width * 0.46), int(width * 0.46),
               geom="ellipse", fill="", line="FFFFFF", line_w=18000, line_alpha=12000),
        _shape(4, 0, height - 980000, width, 980000, fill=_solid("FFFFFF")),
        _shape(5, 0, height - 980000, int(width * 0.16), 64000, fill=_solid(pal["accent"])),
    ]
    sid = 6
    title = str(page.get("title") or "谢谢").strip()
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.26), int(width * 0.66), int(height * 0.26),
                  _para(_clip(title, 24), 4800, "FFFFFF", bold=True, line_pct=96000), anchor="b")
    )
    sid += 1
    shapes.append(_shape(sid, margin_x, int(height * 0.545), 640000, 62000, fill=_solid(pal.get("accent2") or pal["accent"])))
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.59), int(width * 0.56), 520000,
                      _para(_clip(subtitle, 56), 1600, _mix_hex("FFFFFF", grad_end, 0.20), line_pct=118000),
                      anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _closing_ink(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _chrome_ink(2, pal, width, height)
    title = str(page.get("title") or "谢谢").strip()
    shapes.append(
        _text_box(sid, margin_x, int(height * 0.32), content_w, int(height * 0.22),
                  _para(_clip(title, 24), 4600, pal["title"], bold=True, align="c", line_pct=98000), anchor="b")
    )
    sid += 1
    shapes.append(_shape(sid, width // 2 - 340000, int(height * 0.565), 680000, 22000, fill=_solid(pal["accent"])))
    sid += 1
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(sid, margin_x, int(height * 0.61), content_w, 520000,
                      _para(_clip(subtitle, 48), 1500, pal["muted"], align="c", line_pct=118000), anchor="t")
        )
        sid += 1
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _text_units(text: str) -> float:
    """估算文字宽度：中文按 1，英文数字按 0.56。"""
    total = 0.0
    for ch in str(text or ""):
        total += 1.0 if ord(ch) > 0x2E80 else 0.56
    return max(total, 0.1)


def _wrapped_lines(text: str, chars_per_line: float) -> int:
    lines = 0
    for part in str(text or "").splitlines() or [""]:
        lines += max(1, math.ceil(_text_units(part) / max(chars_per_line, 2.0)))
    return max(lines, 1)


#: 排版换行时尽量不拆开的常见双/多字词，避免「新能源汽/车」「行/业复盘」这类断词。
_TITLE_GLUE_WORDS = (
    "新能源", "电动车", "智能车", "行业", "产业", "汽车", "车企", "充电", "电池", "整车",
    "复盘", "报告", "分析", "方案", "总结", "规划", "项目", "系统", "平台", "装置", "年度", "季度",
    "月度", "增长", "市场", "品牌", "示例", "口径", "数据", "运营", "营销", "产品", "用户",
)

#: 标题后半段常见的「主题词」，优先在它们前面断行（「……新能源汽车 / 行业复盘」）。
_TITLE_BREAK_BEFORE = (
    "行业", "产业", "市场", "趋势", "洞察", "观察", "复盘", "报告", "分析", "方案",
    "总结", "规划", "策略", "研究", "调研", "实践", "落地", "方案",
)


def _split_title_two_lines(text: str, max_units: float) -> list[str]:
    """按视觉宽度把长标题拆成语义尽量完整、左右均衡的两行；拆不出时原样返回。"""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    units = _text_units(clean)
    if units <= max_units or len(clean) < 4:
        return [clean]
    target = units / 2.0
    best: tuple[float, int] | None = None
    for pos in range(1, len(clean)):
        left_text, right_text = clean[:pos].rstrip(), clean[pos:].lstrip()
        if not left_text or not right_text:
            continue
        left, right = _text_units(left_text), _text_units(right_text)
        if left > max_units * 1.02 or right > max_units * 1.02:
            continue
        score = abs(left - target)
        prev, nxt = clean[pos - 1], clean[pos]
        if prev in "：:，,；;、":  # 标点后断行最自然
            score -= 2.4
        if nxt in "（(":  # 括号补充说明另起一行
            score -= 2.2
        if prev.isdigit() and nxt.isdigit():
            score += 9.0
        if prev.isascii() and prev.isalpha() and nxt.isascii() and nxt.isalpha():
            score += 7.0
        if nxt in "）)%％、，。；：":
            score += 5.0
        for word in _TITLE_BREAK_BEFORE:
            if clean.startswith(word, pos):
                score -= 2.4
        for word in _TITLE_GLUE_WORDS:
            start = clean.find(word)
            while start != -1:
                if start < pos < start + len(word):
                    score += 4.0
                start = clean.find(word, start + 1)
        if best is None or score < best[0]:
            best = (score, pos)
    if best is None:
        return [clean]
    pos = best[1]
    return [clean[:pos].strip(), clean[pos:].strip()]


def _fit_title_lines(
    text: str, box_w: int, *, max_size: int, min_size: int, max_lines: int = 2, safety: float = 0.94
) -> tuple[list[str], int]:
    """标题自适应：优先单行（必要时等比缩字号），仍放不下再拆成两行均衡排版。

    统一用字号（pt×100）与 EMU 宽度计算，避免 PowerPoint 自动折行把「行业」「新能源」
    这类词从中间劈开，或右侧对比卡标题被粗暴截成省略号。
    """
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return [""], max_size

    def capacity(size: int) -> float:
        return box_w / ((size / 100.0) * 12700.0) * safety

    units = _text_units(clean)
    if units <= capacity(max_size):
        return [clean], max_size
    single_fit = int(box_w * 100.0 * safety / (units * 12700.0))
    if single_fit >= min_size:
        return [clean], max(min_size, min(max_size, (single_fit // 50) * 50))
    if max_lines >= 2:
        for size in (max_size, max(min_size, int((max_size + min_size) / 2)), min_size):
            lines = _split_title_two_lines(clean, capacity(size))
            if len(lines) > 1 and all(_text_units(line) <= capacity(size) * 1.03 for line in lines):
                return lines, size
    return [clean], min_size


_NUMERIC_CELL_RE = re.compile(
    r"^[+\-¥￥$]?\s*\d[\d,]*(?:\.\d+)?\s*(?:%|‰|万|亿|元|万元|人|项|天|小时|h|次|单|pt|ms|s)?$"
)


def _cell_xml(
    text: str,
    *,
    size: int,
    bold: bool,
    color: str,
    fill: str,
    border: str,
    align: str = "l",
    font: str = _FONT,
) -> str:
    return (
        '<a:tc><a:txBody><a:bodyPr wrap="square" lIns="108000" tIns="54000" rIns="108000" bIns="54000" anchor="ctr">'
        "<a:normAutofit/></a:bodyPr><a:lstStyle/>"
        f'<a:p><a:pPr algn="{align}"/><a:r><a:rPr lang="zh-CN" sz="{size}" b="{"1" if bold else "0"}" dirty="0">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="{font}"/><a:ea typeface="{font}"/></a:rPr>'
        f"<a:t>{escape(str(text or ''))}</a:t></a:r></a:p></a:txBody>"
        f'<a:tcPr marL="108000" marR="108000" marT="54000" marB="54000" anchor="ctr">'
        f'<a:lnL w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill><a:prstDash val="solid"/></a:lnL>'
        f'<a:lnR w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill><a:prstDash val="solid"/></a:lnR>'
        f'<a:lnT w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill><a:prstDash val="solid"/></a:lnT>'
        f'<a:lnB w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill><a:prstDash val="solid"/></a:lnB>'
        f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill></a:tcPr></a:tc>'
    )


def _table_xml(
    sid: int,
    header: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    x: int,
    y: int,
    cx: int,
    cy: int,
    pal: dict[str, str] | None = None,
) -> str:
    """原生表格：按字宽分列、按内容折行算行高，数字右对齐、表头主题色。"""
    theme = pal or _palette("商务蓝")
    cols = max(len(header), 1)
    total_rows = len(rows) + 1
    header_size = 1400 if cols <= 5 else 1250
    body_size = 1300 if cols <= 5 else 1200

    # 列宽按「这一列最长文字」的视觉宽度分，别让 4 个字的列和 30 个字的列一样宽
    weights: list[float] = []
    for col in range(cols):
        texts = [str(header[col]) if col < len(header) else ""]
        texts.extend(str(row[col]) if col < len(row) else "" for row in rows)
        longest = max((_text_units(item) for item in texts), default=4.0)
        weights.append(min(24.0, max(4.2, longest)))
    total_w = sum(weights) or 1.0
    min_col = 780000
    grid = [max(min_col, int(cx * weight / total_w)) for weight in weights]
    if sum(grid) > cx:
        scale = cx / sum(grid)
        grid = [int(item * scale) for item in grid]
    diff = cx - sum(grid)
    grid[max(range(cols), key=lambda idx: grid[idx])] += diff

    # 每列对齐：数字列右对齐，短枚举值居中，其余左对齐
    aligns: list[str] = []
    for col in range(cols):
        samples = [str(row[col]).strip() for row in rows if col < len(row) and str(row[col]).strip()]
        numeric = sum(1 for item in samples if _NUMERIC_CELL_RE.match(item))
        if samples and numeric >= max(1, len(samples) * 0.6):
            aligns.append("r")
        elif samples and max(len(item) for item in samples) <= 6:
            aligns.append("ctr")
        else:
            aligns.append("l")

    def row_height(values: Sequence[str], size: int) -> int:
        lines = 1
        for col in range(cols):
            value = str(values[col]) if col < len(values) else ""
            avail = max(2.0, grid[col] / (size * 12700 * 1.08))
            lines = max(lines, _wrapped_lines(value, avail))
        return int(min(650000, max(330000, lines * size * 12700 * 1.45 + 150000)))

    heights = [max(400000, row_height(header, header_size))] + [row_height(row, body_size) for row in rows]
    total_h = sum(heights)
    if total_h > cy and total_h > 0:
        floor_h = 280000 * total_rows
        if cy <= floor_h:
            heights = [cy // total_rows] * total_rows
        else:
            factor = (cy - floor_h) / max(1, total_h - floor_h)
            heights = [int(floor_h / total_rows + max(0, h - 280000) * factor) for h in heights]
        total_h = sum(heights)
    elif 0 < total_h < cy:
        # 行数不多时把可用高度撑满到 94%，避免表格缩在页面上半部留下大片空白
        target_h = int(cy * 0.94)
        extra = target_h - total_h
        if extra > 0:
            weight_sum = sum(heights) or 1
            add = [int(extra * item / weight_sum) for item in heights]
            add[-1] += extra - sum(add)
            heights = [min(1150000, item + inc) for item, inc in zip(heights, add, strict=True)]
            total_h = sum(heights)

    header_cells = [
        _cell_xml(
            str(header[col]) if col < len(header) else "",
            size=header_size,
            bold=True,
            color="FFFFFF",
            fill=theme["accent"],
            border=theme["accent"],
            align="ctr" if aligns[col] != "r" else "r",
        )
        for col in range(cols)
    ]
    body_rows = [f'<a:tr h="{heights[0]}">{"".join(header_cells)}</a:tr>']
    for index, row in enumerate(rows):
        fill = theme["surface"] if index % 2 == 0 else theme["tint"]
        cells: list[str] = []
        for col in range(cols):
            value = str(row[col]) if col < len(row) else ""
            cells.append(
                _cell_xml(
                    value,
                    size=body_size,
                    bold=(col == 0),
                    color=theme["title"] if col == 0 else theme["body"],
                    fill=fill,
                    border=theme["line"],
                    align=aligns[col],
                )
            )
        body_rows.append(f'<a:tr h="{heights[index + 1]}">{"".join(cells)}</a:tr>')
    return _TABLE.format(
        sid=sid,
        x=x,
        y=y,
        cx=cx,
        cy=total_h,
        grid="".join(f'<a:gridCol w="{width}"/>' for width in grid),
        rows="".join(body_rows),
    )


def _table_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    table = _table_payload(page.get("table")) or {"header": [], "rows": []}
    top = 2360000 if page.get("subtitle") else 2140000
    avail = max(height - top - 700000, 900000)
    shapes.append(
        _table_xml(
            sid,
            table["header"],
            table["rows"],
            x=margin_x,
            y=top,
            cx=content_w,
            cy=avail,
            pal=pal,
        )
    )
    sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _image_bytes(value: Any) -> bytes | None:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, str) and value.strip():
        path = Path(value.strip())
        if path.is_file():
            try:
                return path.read_bytes()
            except OSError:
                return None
    return None


def _normalize_image(data: bytes) -> tuple[bytes, str, int, int] | None:
    """把任意图片统一转成 JPEG（保留比例、限长边 1800），返回 (bytes, ext, w, h)。"""
    try:
        from PIL import Image, ImageOps

        img = Image.open(io.BytesIO(data))
        img.load()
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
        if max(img.size) > 1800:
            ratio = 1800 / max(img.size)
            img = img.resize((max(1, int(img.width * ratio)), max(1, int(img.height * ratio))), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=88, optimize=True)
        return out.getvalue(), "jpg", img.width, img.height
    except Exception:
        return None


def _fit_box(iw: int, ih: int, x: int, y: int, bw: int, bh: int) -> tuple[int, int, int, int]:
    iw = max(int(iw), 1)
    ih = max(int(ih), 1)
    ratio = min(bw / iw, bh / ih)
    cx = max(1, int(iw * ratio))
    cy = max(1, int(ih * ratio))
    return x + (bw - cx) // 2, y + (bh - cy) // 2, cx, cy


def _image_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    image = page.get("image") or {}
    rel = str(page.get("_image_rel") or "")
    iw = int(image.get("width") or 1600)
    ih = int(image.get("height") or 900)
    if not rel:
        fallback = {**page, "layout": "bullets"}
        if not fallback.get("bullets") and page.get("subtitle"):
            fallback["bullets"] = [page["subtitle"]]
        return _bullets_slide(fallback, pal, width, height, page_no=page_no, deck_title=deck_title)
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    top = 2320000 if page.get("subtitle") else 2120000
    bottom = height - 650000
    card_h = bottom - top
    bullets = [str(item).strip() for item in page.get("bullets") or [] if str(item).strip()]
    caption = str(image.get("caption") or page.get("caption") or "").strip()
    if caption and caption == str(page.get("title") or "").strip():
        caption = ""
    frame_line = pal.get("line", "D9DEE6")
    shadow = _soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                          22000 if pal["dark"] == "1" else 11000)
    gap = 280000
    image_right = str(page.get("image_side") or "").strip().lower() in ("right", "r", "图右")

    def card_rect(x: int, y: int, cx: int, cy: int, *, tint: bool = False) -> None:
        nonlocal sid
        shapes.append(
            _sp_xml(
                sid, x, y, cx, cy, geom="roundRect", adj=5200,
                fill=_solid(pal["tint"] if tint else pal["surface"]), line=pal["line"], shadow=shadow,
            )
        )
        sid += 1

    if bullets:
        panel_w = int(content_w * 0.34)
        card_w = content_w - panel_w - gap
        if image_right:
            panel_x = margin_x
            card_x = margin_x + panel_w + gap
        else:
            panel_x = margin_x + card_w + gap
            card_x = margin_x
        card_rect(card_x, top, card_w, card_h)
        card_rect(panel_x, top, panel_w, card_h, tint=True)
        items = bullets[:5]
        inner_x = panel_x + 270000
        inner_w = panel_w - 520000
        content_h = max(500000, card_h - 300000)
        row_h = min(920000, max(420000, content_h // max(len(items), 1)))
        start_y = top + 150000 + max(0, (content_h - row_h * len(items)) // 2)
        for i, item in enumerate(items):
            y = start_y + i * row_h
            shapes.append(_shape(sid, inner_x, y + (row_h - 96000) // 2, 96000, 96000, geom="ellipse",
                                 fill=_solid(pal["accent"])))
            sid += 1
            label, desc = _split_label(item)
            if label:
                paras = _para(_clip(label, 26), 1550, pal["title"], bold=True, line_pct=115000)
                if desc:
                    paras += _para(_clip(desc, 64), 1280, pal["body"], line_pct=118000, space_before=240)
            else:
                paras = _para(_clip(item, 56), 1400, pal["body"], line_pct=118000)
            shapes.append(_text_box(sid, inner_x + 210000, y, inner_w - 210000, row_h - 30000, paras, anchor="ctr"))
            sid += 1
        pad = 180000
        cap_h = 300000 if caption else 0
        px, py, pcx, pcy = _fit_box(
            iw, ih, card_x + pad, top + pad, card_w - pad * 2, card_h - pad * 2 - cap_h
        )
        shapes.append(
            _PIC.format(sid=sid, rid=rel, x=px, y=py, cx=pcx, cy=pcy, line=frame_line, shadow="")
        )
        sid += 1
        if caption:
            shapes.append(
                _text_box(sid, card_x + pad, bottom - 330000, card_w - pad * 2, 240000,
                          _para(_clip(caption, 72), 1100, pal["muted"], align="ctr"), anchor="ctr")
            )
            sid += 1
    else:
        side_text = caption or str(page.get("subtitle") or "").strip()
        title_text = str(page.get("title") or "").strip()
        if side_text == title_text:
            side_text = ""
        if side_text:
            side_w = int(content_w * 0.285)
            card_w = content_w - side_w - gap
            if image_right:
                side_x = margin_x
                card_x = margin_x + side_w + gap
            else:
                side_x = margin_x + card_w + gap
                card_x = margin_x
            card_rect(card_x, top, card_w, card_h)
            card_rect(side_x, top, side_w, card_h, tint=True)
            pad = 190000
            px, py, pcx, pcy = _fit_box(iw, ih, card_x + pad, top + pad, card_w - pad * 2, card_h - pad * 2)
            shapes.append(
                _PIC.format(sid=sid, rid=rel, x=px, y=py, cx=pcx, cy=pcy, line=frame_line, shadow="")
            )
            sid += 1
            side_label = str(image.get("label") or page.get("image_label") or "").strip()
            shapes.append(_shape(sid, side_x + 300000, top + 300000, 480000, 48000, geom="roundRect",
                                 adj=50000, fill=_solid(pal["accent"])))
            sid += 1
            if side_label:
                shapes.append(
                    _text_box(sid, side_x + 300000, top + 430000, side_w - 600000, 280000,
                              _para(_clip(side_label, 16), 1050, pal["accent"], bold=True), anchor="t")
                )
                sid += 1
                cap_top, cap_h = top + 760000, card_h - 1040000
            else:
                cap_top, cap_h = top + 500000, card_h - 740000
            cap_size = 1650 if len(side_text) <= 28 else (1450 if len(side_text) <= 56 else 1300)
            shapes.append(
                _text_box(sid, side_x + 300000, cap_top, side_w - 600000, cap_h,
                          _para(_clip(side_text, 96), cap_size, pal["title"], bold=True, line_pct=128000), anchor="ctr")
            )
            sid += 1
        else:
            card_rect(margin_x, top, content_w, card_h)
            pad = 220000
            px, py, pcx, pcy = _fit_box(
                iw, ih, margin_x + pad, top + pad, content_w - pad * 2, card_h - pad * 2
            )
            shapes.append(
                _PIC.format(sid=sid, rid=rel, x=px, y=py, cx=pcx, cy=pcy, line=frame_line, shadow="")
            )
            sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _chart_num(raw: Any) -> tuple[float | None, bool]:
    text = str(raw or "").strip().replace(",", "").replace("，", "")
    if not text or text in {"-", "—", "--", "/", "N/A", "n/a", "无"}:
        return None, False
    pct = text.endswith("%") or text.endswith("％")
    if pct:
        text = text[:-1].strip()
    mult = 1.0
    if text.endswith("万"):
        mult, text = 10000.0, text[:-1].strip()
    elif text.endswith("亿"):
        mult, text = 100000000.0, text[:-1].strip()
    for sym in "¥￥$元":
        text = text.replace(sym, "")
    text = text.strip()
    if not re.match(r"^[+\-]?\d+(?:\.\d+)?$", text):
        return None, pct
    value = float(text) * mult
    if pct:
        value /= 100.0
    return value, pct


def _chart_spec(page: dict[str, Any]) -> dict[str, Any] | None:
    """从 table + 页标题推导图表规格：第一列分类，其余数值列作系列。"""
    table = _table_payload(page.get("table"))
    if not table:
        return None
    header = table["header"]
    rows = table["rows"][:12]
    if len(header) < 2 or len(rows) < 2:
        return None
    categories: list[str] = []
    for row in rows:
        label = str(row[0]).strip() if row else ""
        if not label:
            return None
        categories.append(label)
    series: list[dict[str, Any]] = []
    for col in range(1, min(len(header), 4)):
        parsed = [_chart_num(row[col]) if col < len(row) else (None, False) for row in rows]
        if any(value is None for value, _ in parsed):
            continue
        pct = sum(1 for _, flag in parsed if flag) >= len(parsed) * 0.6
        values = [float(value or 0.0) for value, _ in parsed]
        name = str(header[col]).strip() or f"系列{len(series) + 1}"
        series.append({"name": name, "values": values, "percent": pct})
    if not series:
        return None
    title_text = f"{page.get('title') or ''} {page.get('subtitle') or ''}"
    explicit = str(page.get("chart_type") or "").strip().lower()
    if explicit in ("line", "折线", "折线图", "趋势"):
        chart_type = "line"
    elif explicit in ("pie", "饼", "饼图", "占比"):
        chart_type = "pie"
    elif explicit in ("bar", "column", "柱状", "柱状图", "条形"):
        chart_type = "bar"
    elif any(key in title_text for key in ("趋势", "走势", "变化", "增长", "月度", "每周", "每日")):
        chart_type = "line"
    elif any(key in title_text for key in ("占比", "构成", "分布", "结构", "比例", "份额")):
        chart_type = "pie"
    else:
        chart_type = "bar"
    if chart_type == "pie":
        series = [{**series[0], "values": [max(0.0, value) for value in series[0]["values"]]}]
    return {"categories": categories, "series": series, "type": chart_type}


def _chart_colors(pal: dict[str, str]) -> list[str]:
    raw = [pal["accent"], pal.get("accent2", pal["accent"]), pal.get("grad_end", pal["accent"]),
           pal.get("grad_start", pal["accent"]), pal.get("accent", "2D5AA9"), pal.get("muted", "64748B")]
    colors: list[str] = []
    for color in raw:
        color = re.sub(r"[^0-9A-Fa-f]", "", str(color))[:6].upper() or "2D5AA9"
        if color not in colors:
            colors.append(color)
    extras = ["4C7DF0", "22A699", "F2A93B", "8B5CF6", "E05D6F", "64748B"]
    for color in extras:
        if len(colors) >= 6:
            break
        if color not in colors:
            colors.append(color)
    return colors


def _chart_workbook(spec: dict[str, Any]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.cell(row=1, column=1, value="类别")
    for col, item in enumerate(spec["series"], start=2):
        ws.cell(row=1, column=col, value=item["name"])
    for row_idx, category in enumerate(spec["categories"], start=2):
        ws.cell(row=row_idx, column=1, value=category)
        for col_idx, item in enumerate(spec["series"], start=2):
            cell = ws.cell(row=row_idx, column=col_idx, value=item["values"][row_idx - 2])
            if item.get("percent"):
                cell.number_format = "0.0%"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _chart_txpr(color: str, size: int = 1050) -> str:
    return (
        f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{size}">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'<a:latin typeface="{_FONT}"/><a:ea typeface="{_FONT}"/></a:defRPr></a:pPr>'
        '<a:endParaRPr lang="zh-CN"/></a:p></c:txPr>'
    )


def _chart_xml(spec: dict[str, Any], pal: dict[str, str]) -> str:
    categories = spec["categories"]
    series = spec["series"]
    chart_type = spec["type"]
    colors = _chart_colors(pal)
    n = len(categories)
    cat_cache = (
        f'<c:strCache><c:ptCount val="{n}"/>'
        + "".join(f'<c:pt idx="{i}"><c:v>{escape(str(cat))}</c:v></c:pt>' for i, cat in enumerate(categories))
        + "</c:strCache>"
    )
    title_text_color = pal.get("muted", "64748B")
    grid_color = pal.get("line", "D9DEE6")

    def str_ref(name: str, col_idx: int = 0) -> str:
        col_letter = chr(ord("B") + col_idx)
        return (
            f'<c:tx><c:strRef><c:f>Sheet1!${col_letter}$1</c:f><c:strCache><c:ptCount val="1"/>'
            f'<c:pt idx="0"><c:v>{escape(name)}</c:v></c:pt></c:strCache></c:strRef></c:tx>'
        )

    def value_block(col_idx: int, item: dict[str, Any]) -> str:
        col_letter = chr(ord("B") + col_idx)
        fmt = "0.0%" if item.get("percent") else "General"
        pts = "".join(
            f'<c:pt idx="{i}"><c:v>{value:.6g}</c:v></c:pt>' for i, value in enumerate(item["values"])
        )
        return (
            f'<c:val><c:numRef><c:f>Sheet1!${col_letter}$2:${col_letter}${n + 1}</c:f>'
            f'<c:numCache><c:formatCode>{fmt}</c:formatCode><c:ptCount val="{n}"/>{pts}</c:numCache>'
            "</c:numRef></c:val>"
        )

    def cat_block() -> str:
        return (
            f'<c:cat><c:strRef><c:f>Sheet1!$A$2:$A${n + 1}</c:f>{cat_cache}</c:strRef></c:cat>'
        )

    # 混合单位（如「销量 万辆」+「渗透率 %」）不能让两个系列共用百分比轴：
    # 百分比系列放次坐标轴，避免 88.4 被显示成 8840%。
    mixed = len(series) > 1 and any(item.get("percent") for item in series) and any(not item.get("percent") for item in series)
    primary_series = [item for item in series if not (mixed and item.get("percent"))] if mixed else series
    secondary_series = [item for item in series if mixed and item.get("percent")] if mixed else []
    primary_fmt = "0.0%" if primary_series and all(item.get("percent") for item in primary_series) else "General"
    secondary_fmt = "0.0%" if secondary_series else "General"

    def series_index(item: dict[str, Any]) -> int:
        for i, candidate in enumerate(series):
            if candidate is item:
                return i
        return 0

    ser_xml = ""
    plot_xml = ""
    val_fmt_early = primary_fmt
    if chart_type == "pie":
        item = series[0]
        dpts = "".join(
            f'<c:dPt><c:idx val="{i}"/><c:bubble3D val="0"/><c:spPr><a:solidFill>'
            f'<a:srgbClr val="{colors[i % len(colors)]}"/></a:solidFill>'
            '<a:ln><a:noFill/></a:ln></c:spPr></c:dPt>'
            for i in range(n)
        )
        pie_labels = (
            '<c:dLbls><c:numFmt formatCode="0.0%" sourceLinked="0"/>'
            '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
            '<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="1200" b="1">'
            '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
            '<a:latin typeface="Microsoft YaHei"/></a:defRPr></a:pPr>'
            '<a:endParaRPr lang="zh-CN"/></a:p></c:txPr>'
            '<c:dLblPos val="bestFit"/>'
            '<c:showLegendKey val="0"/><c:showVal val="0"/><c:showCatName val="0"/>'
            '<c:showSerName val="0"/><c:showPercent val="1"/><c:showBubbleSize val="0"/>'
            '</c:dLbls>'
        )
        ser_xml = (
            f'<c:ser><c:idx val="0"/><c:order val="0"/>{str_ref(item["name"], 0)}{dpts}'
            f'{pie_labels}{cat_block()}{value_block(0, item)}</c:ser>'
        )
        plot_xml = (
            '<c:pieChart><c:varyColors val="1"/>'
            f'{ser_xml}'
            '<c:firstSliceAng val="0"/></c:pieChart>'
        )
    elif chart_type == "line":
        def line_group(items: list[dict[str, Any]], ax_cat: int, ax_val: int) -> str:
            parts: list[str] = []
            for item in items:
                idx = series_index(item)
                color = colors[idx % len(colors)]
                parts.append(
                    f'<c:ser><c:idx val="{idx}"/><c:order val="{idx}"/>{str_ref(item["name"], idx)}'
                    f'<c:spPr><a:ln w="28575" cap="rnd"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                    '<a:round/></a:ln></c:spPr>'
                    '<c:marker><c:symbol val="circle"/><c:size val="6"/><c:spPr><a:solidFill>'
                    f'<a:srgbClr val="{color}"/></a:solidFill><a:ln w="12700"><a:solidFill>'
                    f'<a:srgbClr val="{pal["surface"]}"/></a:solidFill></a:ln></c:spPr></c:marker>'
                    f'{cat_block()}{value_block(idx, item)}<c:smooth val="0"/></c:ser>'
                )
            return (
                '<c:lineChart><c:grouping val="standard"/><c:varyColors val="0"/>'
                + "".join(parts)
                + f'<c:marker val="1"/><c:axId val="{ax_cat}"/><c:axId val="{ax_val}"/></c:lineChart>'
            )

        plot_xml = line_group(primary_series, 1001, 1002)
        if secondary_series:
            plot_xml += line_group(secondary_series, 1003, 1004)
    else:
        def bar_group(items: list[dict[str, Any]], ax_cat: int, ax_val: int, labels: bool) -> str:
            parts = []
            for item in items:
                idx = series_index(item)
                color = colors[idx % len(colors)]
                parts.append(
                    f'<c:ser><c:idx val="{idx}"/><c:order val="{idx}"/>{str_ref(item["name"], idx)}'
                    '<c:spPr><a:solidFill>'
                    f'<a:srgbClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln></c:spPr>'
                    f'<c:invertIfNegative val="0"/>{cat_block()}{value_block(idx, item)}</c:ser>'
                )
            bar_labels = ""
            if labels:
                bar_labels = (
                    '<c:dLbls><c:numFmt formatCode="' + primary_fmt + '" sourceLinked="0"/>'
                    '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
                    '<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="1000">'
                    f'<a:solidFill><a:srgbClr val="{pal.get("title", "1F2937")}"/></a:solidFill>'
                    '</a:defRPr></a:pPr><a:endParaRPr lang="zh-CN"/></a:p></c:txPr>'
                    '<c:dLblPos val="outEnd"/><c:showLegendKey val="0"/><c:showVal val="1"/>'
                    '<c:showCatName val="0"/><c:showSerName val="0"/><c:showPercent val="0"/>'
                    '<c:showBubbleSize val="0"/></c:dLbls>'
                )
            return (
                '<c:barChart><c:barDir val="col"/><c:grouping val="clustered"/><c:varyColors val="0"/>'
                + "".join(parts)
                + bar_labels
                + f'<c:gapWidth val="90"/><c:axId val="{ax_cat}"/><c:axId val="{ax_val}"/></c:barChart>'
            )

        plot_xml = bar_group(primary_series, 1001, 1002, len(series) <= 2 and not mixed)
        if secondary_series:
            plot_xml += bar_group(secondary_series, 1003, 1004, False)

    val_fmt = primary_fmt
    axes_xml = ""
    if chart_type != "pie":
        axes_xml = (
            '<c:catAx><c:axId val="1001"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
            '<c:delete val="0"/><c:axPos val="b"/><c:numFmt formatCode="General" sourceLinked="0"/>'
            '<c:majorTickMark val="out"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            f'<c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="{grid_color}"/></a:solidFill></a:ln></c:spPr>'
            f'{_chart_txpr(title_text_color)}'
            '<c:crossAx val="1002"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/>'
            '<c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>'
            '<c:valAx><c:axId val="1002"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
            '<c:delete val="0"/><c:axPos val="l"/>'
            '<c:majorGridlines><c:spPr><a:ln w="6350"><a:solidFill>'
            f'<a:srgbClr val="{grid_color}"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'
            f'<c:numFmt formatCode="{val_fmt}" sourceLinked="0"/>'
            '<c:majorTickMark val="out"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            '<c:spPr><a:ln><a:noFill/></a:ln></c:spPr>'
            f'{_chart_txpr(title_text_color)}'
            '<c:crossAx val="1001"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>'
        )
        if secondary_series:
            axes_xml += (
                '<c:catAx><c:axId val="1003"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
                '<c:delete val="1"/><c:axPos val="b"/><c:numFmt formatCode="General" sourceLinked="0"/>'
                '<c:majorTickMark val="out"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
                '<c:crossAx val="1004"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/>'
                '<c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>'
                '<c:valAx><c:axId val="1004"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
                '<c:delete val="0"/><c:axPos val="r"/>'
                f'<c:numFmt formatCode="{secondary_fmt}" sourceLinked="0"/>'
                '<c:majorTickMark val="out"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
                '<c:spPr><a:ln><a:noFill/></a:ln></c:spPr>'
                f'{_chart_txpr(title_text_color)}'
                '<c:crossAx val="1003"/><c:crosses val="max"/><c:crossBetween val="between"/></c:valAx>'
            )

    return (
        f'{_XML_DECL}<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        f'xmlns:a="{_NS_A}" xmlns:r="{_NS_R}">'
        '<c:date1904 val="0"/><c:lang val="zh-CN"/><c:roundedCorners val="0"/>'
        '<c:chart><c:autoTitleDeleted val="1"/><c:plotArea><c:layout/>'
        f'{plot_xml}{axes_xml}'
        '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr></c:plotArea>'
        '<c:legend><c:legendPos val="b"/><c:overlay val="0"/>'
        f'{_chart_txpr(title_text_color)}</c:legend>'
        '<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
        '<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
        f'{_chart_txpr(title_text_color, 1100)}'
        '<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData>'
        '</c:chartSpace>'
    )


def _fmt_chart_value(value: float, percent: bool = False) -> str:
    if percent:
        return f"{value * 100:.1f}%"
    if abs(value - round(value)) < 1e-9:
        return f"{round(value):,}"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _chart_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    page_no: str, deck_title: str
) -> str:
    spec = page.get("_chart") or _chart_spec(page)
    rel = str(page.get("_chart_rel") or "")
    if not spec or not rel:
        fallback = {**page, "layout": "table" if page.get("table") else "bullets"}
        return _slide_from_page(fallback, pal, width, height, index=int(page_no.split("/")[0]),
                                total=int(page_no.split("/")[1]), deck_title=deck_title)
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes, sid = _content_frame(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    top = 2320000 if page.get("subtitle") else 2120000
    bottom = height - 650000
    card_h = bottom - top
    bullets = [str(item).strip() for item in page.get("bullets") or [] if str(item).strip()]
    shadow = _soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                          18000 if pal["dark"] == "1" else 9000)
    gap = 280000

    def card_rect(x: int, y: int, cx: int, cy: int, *, tint: bool = False) -> None:
        nonlocal sid
        shapes.append(
            _sp_xml(
                sid, x, y, cx, cy, geom="roundRect", adj=5200,
                fill=_solid(pal["tint"] if tint else pal["surface"]), line=pal["line"], shadow=shadow,
            )
        )
        sid += 1

    if bullets:
        panel_w = int(content_w * 0.32)
        chart_w = content_w - panel_w - gap
        panel_x = margin_x + chart_w + gap
        card_rect(panel_x, top, panel_w, card_h, tint=True)
        items = bullets[:5]
        inner_x = panel_x + 260000
        inner_w = panel_w - 500000
        content_h = max(500000, card_h - 300000)
        row_h = min(900000, max(420000, content_h // max(len(items), 1)))
        start_y = top + 150000 + max(0, (content_h - row_h * len(items)) // 2)
        for i, item in enumerate(items):
            y = start_y + i * row_h
            shapes.append(_shape(sid, inner_x, y + (row_h - 96000) // 2, 96000, 96000, geom="ellipse",
                                 fill=_solid(pal["accent"])))
            sid += 1
            label, desc = _split_label(item)
            if label:
                paras = _para(_clip(label, 24), 1500, pal["title"], bold=True, line_pct=115000)
                if desc:
                    paras += _para(_clip(desc, 58), 1250, pal["body"], line_pct=118000, space_before=240)
            else:
                paras = _para(_clip(item, 56), 1380, pal["body"], line_pct=118000)
            shapes.append(_text_box(sid, inner_x + 200000, y, inner_w - 200000, row_h - 30000, paras, anchor="ctr"))
            sid += 1
    elif spec["type"] == "pie" and 2 <= len(spec["categories"]) <= 8:
        series = spec["series"][0]
        cats = spec["categories"]
        series_name = str(series.get("name") or "").strip()
        side_title = str(page.get("chart_side_title") or "").strip()
        if not side_title:
            if series_name and not re.fullmatch(r"系列\d+", series_name):
                side_title = series_name if any(k in series_name for k in ("占比", "构成", "分布")) else f"{series_name}构成"
            else:
                side_title = "各类别占比"
        side_w = int(content_w * 0.30)
        chart_w = content_w - side_w - gap
        side_x = margin_x + chart_w + gap
        card_rect(side_x, top, side_w, card_h, tint=True)
        shapes.append(_shape(sid, side_x + 280000, top + 280000, 440000, 46000, geom="roundRect", adj=50000,
                             fill=_solid(pal["accent"])))
        sid += 1
        shapes.append(
            _text_box(sid, side_x + 280000, top + 390000, side_w - 560000, 280000,
                      _para(_clip(side_title, 14), 1100, pal["accent"], bold=True), anchor="t")
        )
        sid += 1
        total = sum(max(0.0, float(v)) for v in series["values"]) or 1.0
        colors = _chart_colors(pal)
        n = len(cats)
        list_top = top + 790000
        avail = card_h - 1040000
        row_h = min(600000, max(330000, avail // n))
        start_y = list_top + max(0, (avail - row_h * n) // 2)
        for i, cat in enumerate(cats):
            raw_val = float(series["values"][i]) if i < len(series["values"]) else 0.0
            ratio = raw_val if series.get("percent") else max(0.0, raw_val) / total
            y = start_y + i * row_h
            shapes.append(_shape(sid, side_x + 280000, y + (row_h - 90000) // 2, 90000, 90000,
                                 geom="ellipse", fill=_solid(colors[i % len(colors)])))
            sid += 1
            shapes.append(
                _text_box(sid, side_x + 450000, y, int(side_w * 0.45), row_h,
                          _para(_clip(str(cat), 14), 1350, pal["title"], bold=True), anchor="ctr")
            )
            sid += 1
            shapes.append(
                _text_box(sid, side_x + int(side_w * 0.58), y, int(side_w * 0.34), row_h,
                          _para(f"{ratio * 100:.1f}%", 1350, pal["accent"], bold=True, align="r"), anchor="ctr")
            )
            sid += 1
            if not series.get("percent"):
                shapes.append(
                    _text_box(sid, side_x + int(side_w * 0.58), y + row_h - 170000, int(side_w * 0.34), 170000,
                              _para(_fmt_chart_value(raw_val), 950, pal["muted"], align="r"), anchor="t", deco=True)
                )
                sid += 1
    else:
        chart_w = content_w

    card_rect(margin_x, top, chart_w, card_h)
    pad = 150000
    shapes.append(
        _CHART_FRAME.format(sid=sid, rid=rel, x=margin_x + pad, y=top + pad,
                            cx=chart_w - pad * 2, cy=card_h - pad * 2)
    )
    sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _notes_for_page(page: dict[str, Any], *, index: int, total: int, deck_title: str) -> str:
    """按页面实际内容生成演讲备注，不编造页面之外的事实。"""
    layout = str(page.get("layout") or "bullets")
    title = str(page.get("title") or "").strip()
    subtitle = str(page.get("subtitle") or "").strip()
    bullets = [str(item).strip() for item in page.get("bullets") or [] if str(item).strip()]
    lines: list[str] = []
    if layout == "cover":
        lines.append(f"开场问好后介绍主题「{title or deck_title}」。")
        if subtitle:
            lines.append(subtitle)
        meta = [part for part in str(page.get("meta") or "").split() if part]
        if meta:
            lines.append("落款信息：" + " ".join(meta))
    elif layout == "section":
        lines.append(f"下面进入「{title}」。" if title else "进入下一部分。")
        if subtitle:
            lines.append(subtitle)
    elif layout == "toc":
        items = [str(item).strip() for item in page.get("items") or [] if str(item).strip()]
        lines.append(f"这份内容按 {len(items)} 个部分展开：")
        lines.extend(f"{i}. {item}" for i, item in enumerate(items, start=1))
    elif layout == "bullets":
        lines.append(f"这一页要讲清楚的是：{title or deck_title}。")
        if subtitle:
            lines.append(subtitle)
        lines.extend(f"{i}. {item}" for i, item in enumerate(bullets, start=1))
    elif layout == "cards":
        cards = [str(item).strip() for item in page.get("cards") or page.get("bullets") or [] if str(item).strip()]
        lines.append(f"这一页从 {len(cards)} 个方面展开「{title}」。")
        if subtitle:
            lines.append(subtitle)
        lines.extend(f"{i}. {item}" for i, item in enumerate(cards, start=1))
    elif layout == "kpi":
        kpis = [str(item).strip() for item in page.get("kpis") or page.get("bullets") or [] if str(item).strip()]
        lines.append(f"这一页看 {len(kpis)} 个关键数据，对应结论是「{title}」。")
        if subtitle:
            lines.append(subtitle)
        lines.extend(f"- {item}" for item in kpis)
    elif layout == "two_col":
        lines.append(f"这一页分两组对照「{title}」：")
        for col in page.get("columns") or []:
            ctitle = str(col.get("title") or "").strip()
            items = [str(item).strip() for item in col.get("items") or [] if str(item).strip()]
            if ctitle:
                lines.append(f"{ctitle}：")
            lines.extend(f"- {item}" for item in items)
    elif layout == "table":
        table = _table_payload(page.get("table"))
        lines.append(f"这一页用表格说明「{title}」。")
        if subtitle:
            lines.append(subtitle)
        if table:
            lines.append(f"共 {len(table['rows'])} 行，字段包括：" + "、".join(table["header"]) + "。")
            for row in table["rows"][:4]:
                lines.append("；".join(str(cell) for cell in row))
    elif layout == "chart":
        spec = page.get("_chart") or _chart_spec(page)
        lines.append(f"这一页图表围绕「{title}」展开。")
        if subtitle:
            lines.append(subtitle)
        if spec:
            lines.append("横轴为：" + "、".join(str(cat) for cat in spec["categories"]) + "。")
            for item in spec["series"]:
                if item.get("percent"):
                    pairs = "，".join(
                        f"{cat} {val * 100:.1f}%" for cat, val in zip(spec["categories"], item["values"], strict=False)
                    )
                else:
                    pairs = "，".join(
                        f"{cat} {val:.4g}" for cat, val in zip(spec["categories"], item["values"], strict=False)
                    )
                lines.append(f"{item['name']}：{pairs}")
    elif layout in ("quote", "statement"):
        text = str(page.get("quote") or page.get("statement") or "").strip() or subtitle
        lines.append(f"这一页要强调的一句话，围绕「{title}」：" if title else "这一页要强调的一句话：")
        if text:
            lines.append(text)
    elif layout == "closing":
        lines.append(f"最后以「{title or deck_title}」收尾。" if (title or deck_title) else "收尾致谢。")
        if subtitle:
            lines.append(subtitle)
    else:
        lines.append(title or deck_title)
    return "\n".join(line for line in lines if line)[:1600]


def _notes_slide_xml(text: str) -> str:
    paras = "".join(
        _para(_clip(line, 240), 1200, "1F2937", line_pct=125000)
        for line in (text or "").splitlines() or [""]
    )
    return (
        f'{_XML_DECL}<p:notes xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        f'<p:cSld><p:spTree>{_TREE_HEAD}'
        '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Slide Image Placeholder"/><p:cNvSpPr>'
        '<a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Notes Placeholder"/><p:cNvSpPr>'
        '<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/>'
        f'<p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>'
        '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
    )


def _slide_rels_xml(index: int, extra: Sequence[tuple[str, str, str]]) -> str:
    parts = [
        f'{_XML_DECL}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>',
        f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{index}.xml"/>',
    ]
    for rid, rtype, target in extra:
        parts.append(f'<Relationship Id="{rid}" Type="{rtype}" Target="{target}"/>')
    parts.append("</Relationships>")
    return "\n".join(parts)


def _slide_from_page(
    page: dict[str, Any],
    pal: dict[str, str],
    width: int,
    height: int,
    *,
    index: int,
    total: int,
    deck_title: str,
) -> str:
    layout = str(page.get("layout") or "bullets").strip().lower()
    page_no = f"{index:02d} / {total:02d}"
    if layout == "cover":
        return _cover_slide(page, pal, width, height, deck_title=deck_title)
    if layout == "section":
        return _section_slide(
            page, pal, width, height,
            ordinal=str(page.get("kicker") or f"{index - 1:02d}"),
            total=f"{total:02d}", deck_title=deck_title,
        )
    if layout == "closing":
        return _closing_slide(page, pal, width, height)
    if layout == "toc":
        return _toc_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "cards":
        return _cards_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "kpi":
        return _kpi_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "two_col":
        return _two_col_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "table":
        return _table_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "image":
        return _image_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "chart":
        return _chart_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "timeline":
        return _timeline_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "matrix":
        return _matrix_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "gallery":
        return _gallery_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "quote":
        return _quote_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "statement":
        return _statement_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    return _bullets_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)


#: 一张表一页最多放几行数据（不含表头）。再多就拆页，别把字压成蚂蚁。
MAX_TABLE_ROWS_PER_SLIDE = 8


def _table_payload(value: Any) -> dict[str, Any] | None:
    """把外部传来的 table 字段洗成 `{header, rows}`；不合法就当没有表。"""
    if not isinstance(value, dict):
        return None
    header = [str(cell).strip() for cell in (value.get("header") or [])]
    rows: list[list[str]] = []
    for row in value.get("rows") or []:
        cells = [str(cell).strip() for cell in (row or [])]
        if any(cells):
            rows.append(cells)
    if not header or not rows:
        return None
    width = len(header)
    for row in rows:
        row.extend([""] * (width - len(row)))
        del row[width:]
    return {"header": header, "rows": rows}


def _cover_image_from_figures(figures: Sequence[Any]) -> dict[str, Any] | None:
    """从素材图里挑第一张横向产品图/截图，裁成 16:9 作为封面底图；竖图或小图跳过。"""
    for figure in figures:
        raw_data = figure.get("data") or figure.get("path") if isinstance(figure, dict) else figure
        data = _image_bytes(raw_data)
        if not data:
            continue
        norm = _normalize_image(data)
        if not norm:
            continue
        blob, _ext, w, h = norm
        if w < 720 or w < h * 1.15 or w > h * 3.4:
            continue
        try:
            from PIL import Image, ImageOps

            img = Image.open(io.BytesIO(blob))
            img.load()
            img = ImageOps.fit(img.convert("RGB"), (1600, 900), method=Image.LANCZOS, centering=(0.5, 0.45))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=88, optimize=True)
            return {"data": out.getvalue(), "width": 1600, "height": 900}
        except Exception:
            return None
    return None


def _infer_slide_layout(raw: dict[str, Any]) -> str:
    """模型只给了内容字段没写 layout 时，按数据形态选版式，而不是一律堆成 bullets。"""
    if raw.get("cards"):
        return "cards"
    if raw.get("kpis"):
        return "kpi"
    if raw.get("columns"):
        return "two_col"
    if raw.get("cells"):
        return "matrix"
    if raw.get("quote"):
        return "quote"
    if raw.get("statement"):
        return "statement"
    if raw.get("items") and not raw.get("bullets"):
        return "timeline"
    bullets = raw.get("bullets") or []
    n = len(bullets)
    if 3 <= n <= 5:
        timeline_re = re.compile(
            r"^\s*(?:(?:19|20)\d{2}\s*年?|Q[1-4]|[一二三四五六七八九十]+月|\d{1,2}\s*月|"
            r"第[一二三四五六七八九十\d]+(?:阶段|步|章|期)|阶段\s*[一二三四五六七八九十\d]+)"
        )
        hits = sum(1 for item in bullets if timeline_re.search(str(item)))
        if hits >= max(3, int(n * 0.6)):
            raw["items"] = list(bullets)
            return "timeline"
    if 2 <= n <= 4:
        metric_hits = sum(1 for item in bullets if _metric_parts(str(item))[0])
        if metric_hits == n:
            return "kpi"
    if 2 <= n <= 6:
        label_hits = sum(1 for item in bullets if _split_label(str(item))[0])
        if label_hits >= max(2, int(n * 0.6)):
            return "cards"
    return "table" if raw.get("table") else "bullets"


def _normalize_bullet_variant(page: dict[str, Any]) -> str:
    raw = str(page.get("variant") or page.get("_variant") or "").strip().lower()
    if raw in ("split", "index", "分栏", "1"):
        return "split"
    if raw in ("editorial", "list", "cards", "杂志", "0", ""):
        return "editorial"
    return "editorial"


_TRANSITION_BY_LAYOUT: dict[str, str] = {
    "cover": '<p:fade/>',
    "toc": '<p:fade/>',
    "section": '<p:push dir="u"/>',
    "bullets": '<p:fade/>',
    "quote": '<p:fade/>',
    "statement": '<p:push dir="u"/>',
    "closing": '<p:fade/>',
    "cards": '<p:push dir="u"/>',
    "kpi": '<p:push dir="u"/>',
    "two_col": '<p:push dir="l"/>',
    "timeline": '<p:push dir="l"/>',
    "matrix": '<p:push dir="l"/>',
    "table": '<p:wipe dir="l"/>',
    "chart": '<p:wipe dir="u"/>',
    "image": '<p:wipe dir="l"/>',
    "gallery": '<p:wipe dir="u"/>',
}

_ANIM_TARGET_RE = re.compile(r"<p:(sp|pic|graphicFrame)>(.*?)</p:\1>", re.S)


def _animation_targets(slide_xml: str, width: int, height: int) -> list[int]:
    """挑出适合做“常用淡入”的内容形状（文字框/图片/图表/表格/卡片）。

    跳过 Deco 装饰、整页背景、页脚进度条与无字形状；按阅读顺序（先上后下、同行左到右）
    取前 8 个，避免整页几十个元素一起动显得杂乱。
    """
    found: list[tuple[int, int, int]] = []
    for match in _ANIM_TARGET_RE.finditer(slide_xml):
        tag, body = match.group(1), match.group(2)
        nv = re.search(r'<p:cNvPr id="(\d+)" name="([^"]*)"', body)
        xf = re.search(
            r'<a:off x="(-?\d+)" y="(-?\d+)"/><a:ext cx="(\d+)" cy="(\d+)"/>', body
        )
        if not nv or not xf:
            continue
        sid = int(nv.group(1))
        name = nv.group(2)
        if name.startswith("Deco"):
            continue
        x, y, cx, cy = (int(v) for v in xf.groups())
        if cx <= 0 or cy <= 0:
            continue
        if x < -120000 or y < -120000:
            continue
        if cx >= width * 0.9 or cy >= height * 0.86 or cx * cy > width * height * 0.55:
            continue
        if y + cy > height - 60000 and cy < 260000:
            # 页脚、进度条等贴底小元素不参与动画
            continue
        if tag == "sp":
            has_text = bool(re.search(r"<a:t>\s*[^<\s]", body))
            if not has_text:
                continue
        elif tag == "graphicFrame":
            if "<a:tbl>" not in body and "drawingml/2006/chart" not in body:
                continue
        found.append((sid, x, y))
    found.sort(key=lambda item: (item[2] // 260000, item[1]))
    return [sid for sid, _x, _y in found[:8]]


def _timing_xml(shape_ids: list[int]) -> str:
    """给形状生成依次淡入的入场动画（PowerPoint 原生 timing，常见轻量效果）。"""
    if not shape_ids:
        return ""
    pars: list[str] = []
    next_id = 3
    for idx, sid in enumerate(shape_ids):
        outer, inner, effect, set_id, fade_id = range(next_id, next_id + 5)
        next_id += 5
        node_type = "afterEffect" if idx > 0 else "afterEffect"
        pars.append(
            f'<p:par><p:cTn id="{outer}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{inner}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{effect}" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" grpId="0" nodeType="{node_type}">'
            f'<p:stCondLst><p:cond delay="{0 if idx == 0 else 90}"/></p:stCondLst><p:childTnLst>'
            f'<p:set><p:cBhvr><p:cTn id="{set_id}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>'
            f'<p:tgtEl><p:spTgt spid="{sid}"/></p:tgtEl>'
            f'<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
            f'<p:to><p:strVal val="visible"/></p:to></p:set>'
            f'<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="{fade_id}" dur="360"/>'
            f'<p:tgtEl><p:spTgt spid="{sid}"/></p:tgtEl></p:cBhvr></p:animEffect>'
            f'</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>'
        )
    return (
        "<p:timing><p:tnLst><p:par>"
        '<p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
        '<p:seq concurrent="1" nextAc="seek">'
        '<p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
        + "".join(pars)
        + "</p:childTnLst></p:cTn>"
        '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
        "</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>"
    )


def _apply_slide_motion(slide_xml: str, layout: str, width: int, height: int) -> str:
    """按版式替换页切换，并给内容形状注入常规淡入动画。"""
    transition = _TRANSITION_BY_LAYOUT.get(str(layout or "").lower(), "<p:fade/>")
    slide_xml = re.sub(
        r"<p:transition[^>]*>.*?</p:transition>",
        f'<p:transition spd="med">{transition}</p:transition>',
        slide_xml,
        count=1,
        flags=re.S,
    )
    targets = _animation_targets(slide_xml, width, height)
    if targets:
        slide_xml = slide_xml.replace("</p:sld>", _timing_xml(targets) + "</p:sld>")
    return slide_xml


_ROUND_RECT_RE = re.compile(
    r'<a:prstGeom prst="roundRect"><a:avLst>(?:<a:gd name="adj" fmla="val \d+"/>)?</a:avLst></a:prstGeom>'
)
_SHADOW_RE = re.compile(r"<a:effectLst>.*?</a:effectLst>", re.S)


def _family_postprocess(slide_xml: str, pal: dict[str, str]) -> str:
    """版式家族统一收口：直角 / 去阴影 / 换字体这类样式改写，一次作用在这一页全部形状上。

    - swiss / banner：圆角收成直角、卡片不再带投影（平、硬、像印刷网格）；
    - ink：字体换楷体，同样去投影；
    - editorial：保持原样（圆角浮卡 + 轻投影）。
    """
    fam = _pal_family(pal)
    if fam in ("swiss", "banner"):
        slide_xml = _ROUND_RECT_RE.sub('<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>', slide_xml)
        slide_xml = _SHADOW_RE.sub("", slide_xml)
    elif fam == "ink":
        slide_xml = slide_xml.replace(f'typeface="{_FONT}"', f'typeface="{_FAMILY_FONT["ink"]}"')
        slide_xml = _SHADOW_RE.sub("", slide_xml)
    return slide_xml


def write_deck(
    path: str | Path,
    slides: Iterable[dict[str, Any]],
    *,
    size: tuple[int, int] = SLIDE_16_9,
    title: str = "",
    theme: str = "",
    family: str = "",
    figures: Iterable[Any] | None = None,
) -> Path:
    """写一份 .pptx。

    `slides` 每项一个 dict：`title` 是页标题，`layout` 是版式名——cover / section /
    toc / bullets / cards / kpi / two_col / table / chart / image / quote /
    statement / closing。不同版式读不同字段：`bullets`、`cards`、`kpis`、
    `columns`、`table={header, rows}`、`chart_type`（bar/line/pie）、
    `image={data|path, caption}`、`quote`、`statement`、`subtitle`、`kicker`、
    `meta`、`items`。每页自动配演讲备注与淡入切换。
    `theme` 是主题名（商务蓝 / 极光 / 海盐 / 松林 / 暮霞 / 莓紫 / 暖砂 / 暗夜 / 极简 /
    党政红 / 赤金 / 深色 / 学术 / 国风 / 像素 / 霓虹）。
    `family` 是版式家族：editorial（杂志光斑）/ swiss（瑞士网格）/ banner（通栏海报）/
    ink（宣纸国风），不传就按主题自动落一套（见 slide_lexicon.THEME_FAMILY）——
    家族换的是整套页面结构而不只是配色。
    `figures`（`{data|path, caption}` 列表）在正文末尾、收尾页之前自动补成图文页。
    返回写好的路径。
    """
    path = Path(path)
    width, height = size
    pal = _palette(theme)
    pal["_family"] = resolve_family(family, theme)
    drafted: list[dict[str, Any]] = []
    for index, page in enumerate(slides):
        raw = dict(page)
        raw["title"] = str(raw.get("title") or "").strip()
        raw["layout"] = str(raw.get("layout") or "").strip().lower()
        raw["bullets"] = [str(item).strip() for item in (raw.get("bullets") or []) if str(item).strip()]
        raw["subtitle"] = str(raw.get("subtitle") or "").strip()
        raw["table"] = _table_payload(raw.get("table"))
        if not raw["layout"]:
            has_content = bool(
                raw["bullets"] or raw["table"] or raw.get("cards") or raw.get("kpis") or raw.get("columns")
                or raw.get("image") or raw.get("images") or raw.get("items") or raw.get("cells")
            )
            if raw.get("image"):
                raw["layout"] = "image"
            elif raw.get("images"):
                raw["layout"] = "gallery"
            elif index == 0 and not has_content:
                raw["layout"] = "cover"
            else:
                raw["layout"] = _infer_slide_layout(raw)
        drafted.append(raw)

    pages: list[dict[str, Any]] = []
    for page in drafted:
        layout = page["layout"]
        table = page.get("table")
        if layout == "image":
            image = page.get("image") if isinstance(page.get("image"), dict) else None
            raw_data = _image_bytes(image.get("data") or image.get("path")) if image else None
            norm = _normalize_image(raw_data) if raw_data else None
            if not norm:
                page = {**page, "layout": "table" if table else "bullets"}
                if page["layout"] == "bullets" and not page["bullets"]:
                    page["bullets"] = [page["subtitle"] or page["title"] or "图片未能载入"]
                layout = page["layout"]
            else:
                pages.append(
                    {
                        **page,
                        "image": {
                            **image,
                            "data": norm[0],
                            "width": norm[2],
                            "height": norm[3],
                            "ext": norm[1],
                        },
                    }
                )
                continue
        if layout == "chart":
            spec = _chart_spec(page)
            if spec:
                pages.append({**page, "_chart": spec})
                continue
            page = {**page, "layout": "table" if table else "bullets"}
            if page["layout"] == "bullets" and not page["bullets"]:
                page["bullets"] = [page["subtitle"] or page["title"] or "暂无图表数据"]
            layout = page["layout"]
        if layout == "gallery":
            raw_images = page.get("images") or []
            gallery: list[dict[str, Any]] = []
            seen_gallery: set[str] = set()
            for item in raw_images if isinstance(raw_images, list) else []:
                if isinstance(item, dict):
                    raw_data = _image_bytes(item.get("data") or item.get("path"))
                    caption = str(item.get("caption") or item.get("title") or "").strip()
                else:
                    raw_data, caption = _image_bytes(item), ""
                norm = _normalize_image(raw_data) if raw_data else None
                if not norm:
                    continue
                digest = hashlib.sha256(norm[0]).hexdigest()
                if digest in seen_gallery:
                    continue
                seen_gallery.add(digest)
                gallery.append(
                    {
                        "data": norm[0],
                        "width": norm[2],
                        "height": norm[3],
                        "ext": norm[1],
                        "caption": caption,
                    }
                )
                if len(gallery) >= 6:
                    break
            if gallery:
                pages.append({**page, "layout": "gallery", "_gallery": gallery})
                continue
            page = {**page, "layout": "bullets"}
            if not page["bullets"]:
                page["bullets"] = [page["subtitle"] or page["title"] or "图片未能载入"]
            layout = page["layout"]
        if layout == "timeline":
            raw_items = page.get("items") or page.get("bullets") or []
            if len([x for x in raw_items if x]) < 2:
                page = {**page, "layout": "bullets"}
                if not page["bullets"]:
                    page["bullets"] = [page["subtitle"] or page["title"] or "暂无时间线数据"]
                pages.append(page)
                continue
        if layout == "matrix":
            raw_cells = page.get("cells") or []
            if len([x for x in raw_cells if x]) < 2:
                page = {**page, "layout": "bullets"}
                if not page["bullets"]:
                    page["bullets"] = [page["subtitle"] or page["title"] or "暂无矩阵数据"]
                pages.append(page)
                continue
        if layout == "table" and table:
            rows = table["rows"]
            for start in range(0, len(rows), MAX_TABLE_ROWS_PER_SLIDE):
                title_text = page["title"] if start == 0 else f"{page['title']}（续）"
                pages.append(
                    {
                        **page,
                        "title": title_text,
                        "bullets": [],
                        "subtitle": page["subtitle"] if start == 0 else "",
                        "table": {
                            "header": table["header"],
                            "rows": rows[start : start + MAX_TABLE_ROWS_PER_SLIDE],
                        },
                    }
                )
            continue
        if layout in ("cards", "kpi"):
            limit = 4 if layout == "kpi" else 6
            key = "kpis" if layout == "kpi" else "cards"
            items = [str(item).strip() for item in (page.get(key) or page["bullets"]) if str(item).strip()]
            if not items:
                page = {**page, "layout": "bullets"}
                if not page["bullets"]:
                    page["bullets"] = [page["subtitle"] or page["title"] or "暂无内容"]
                pages.append(page)
                continue
            if len(items) > limit:
                for start in range(0, len(items), limit):
                    pages.append(
                        {
                            **page,
                            "title": page["title"] if start == 0 else f"{page['title']}（续）",
                            key: items[start : start + limit],
                            "subtitle": page["subtitle"] if start == 0 else "",
                        }
                    )
                continue
        if layout == "bullets" and len(page["bullets"]) > MAX_BULLETS_PER_SLIDE:
            bullets = page["bullets"]
            for start in range(0, len(bullets), MAX_BULLETS_PER_SLIDE):
                pages.append(
                    {
                        **page,
                        "title": page["title"] if start == 0 else f"{page['title']}（续）",
                        "bullets": bullets[start : start + MAX_BULLETS_PER_SLIDE],
                        "subtitle": page["subtitle"] if start == 0 else "",
                    }
                )
            continue
        if layout == "two_col":
            cols = page.get("columns") or []
            if len(cols) < 2 and page["bullets"]:
                half = (len(page["bullets"]) + 1) // 2
                page = {
                    **page,
                    "columns": [
                        {"title": "", "items": page["bullets"][:half]},
                        {"title": "", "items": page["bullets"][half:]},
                    ],
                }
            elif len(cols) < 2:
                page = {**page, "layout": "bullets"}
        pages.append(page)
    if not pages:
        raise ValueError("至少要有一页")

    figure_list = list(figures or [])
    # 素材图片：正文没有显式图片页时，在收尾页前补图文页
    if figure_list:
        figure_pages: list[dict[str, Any]] = []
        seen: set[str] = set()
        has_image_page = any(item.get("layout") in ("image", "gallery") for item in pages)
        if not has_image_page:
            for figure in figure_list:
                if isinstance(figure, dict):
                    raw_data = figure.get("data") or figure.get("path")
                    caption = str(figure.get("caption") or figure.get("title") or "").strip()
                else:
                    raw_data, caption = figure, ""
                data = _image_bytes(raw_data)
                norm = _normalize_image(data) if data else None
                if not norm:
                    continue
                digest = hashlib.sha256(norm[0]).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                img_title = _clip(caption, 22) if caption else f"关键图表 {len(figure_pages) + 1}"
                figure_pages.append(
                    {
                        "layout": "image",
                        "title": img_title,
                        "subtitle": "",
                        "bullets": [],
                        "kicker": "",
                        "image": {
                            "data": norm[0],
                            "width": norm[2],
                            "height": norm[3],
                            "ext": norm[1],
                            "caption": caption if caption != img_title else "",
                        },
                    }
                )
        if figure_pages:
            insert_at = len(pages)
            if pages and pages[-1].get("layout") == "closing":
                insert_at -= 1
            pages[insert_at:insert_at] = figure_pages

    # 封面：有横向素材图时用作主题背景图（叠加渐变压暗蒙版）；没有则走主题矢量装饰画
    if pages and pages[0].get("layout") == "cover" and figure_list:
        cover_image = _cover_image_from_figures(figure_list)
        if cover_image:
            pages[0] = {**pages[0], "_cover_image": cover_image}

    # 同一版式连续出现时自动交替视觉变体，避免整份演示文稿千页一面；用户传 variant 时尊重用户
    variant_counters: dict[str, int] = {}
    for page in pages:
        layout_key = str(page.get("layout") or "")
        if layout_key == "bullets":
            occ = variant_counters.get("bullets", 0)
            variant_counters["bullets"] = occ + 1
            if not page.get("variant"):
                page["_variant"] = "split" if occ % 2 == 1 else "editorial"
            page["_variant"] = _normalize_bullet_variant(page)

    # 封面页之后的内容页补齐序号（kicker），供页眉和分节页大数字用
    content_no = 0
    for page in pages:
        if page["layout"] in ("cover", "closing", "toc"):
            continue
        content_no += 1
        if not page.get("kicker"):
            page["kicker"] = f"{content_no:02d}"
    deck_title = title or pages[0].get("title") or ""
    count = len(pages)

    image_rel_type = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
    chart_rel_type = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
    media_parts: dict[str, bytes] = {}
    charts: list[tuple[int, dict[str, Any]]] = []
    media_count = 0
    chart_count = 0
    for page in pages:
        extra: list[tuple[str, str, str]] = []
        if page["layout"] == "cover" and page.get("_cover_image"):
            cover_image = page["_cover_image"]
            media_count += 1
            media_name = f"image{media_count}.jpg"
            media_parts[media_name] = cover_image["data"]
            page["_cover_rel"] = "rId3"
            extra.append(("rId3", image_rel_type, f"../media/{media_name}"))
        elif page["layout"] == "image":
            image = page.get("image") or {}
            media_count += 1
            media_name = f"image{media_count}.jpg"
            media_parts[media_name] = image["data"]
            page["_image_rel"] = "rId3"
            extra.append(("rId3", image_rel_type, f"../media/{media_name}"))
        elif page["layout"] == "chart":
            spec = page.get("_chart") or _chart_spec(page)
            if spec:
                chart_count += 1
                page["_chart"] = spec
                page["_chart_rel"] = "rId3"
                page["_chart_no"] = chart_count
                charts.append((chart_count, spec))
                extra.append(("rId3", chart_rel_type, f"../charts/chart{chart_count}.xml"))
        elif page["layout"] == "gallery":
            for g_index, image in enumerate(page.get("_gallery") or []):
                media_count += 1
                media_name = f"image{media_count}.jpg"
                media_parts[media_name] = image["data"]
                rid = f"rId{3 + g_index}"
                image["rel"] = rid
                extra.append((rid, image_rel_type, f"../media/{media_name}"))
        page["_extra_rels"] = extra

    slide_overrides = "".join(
        f'<Override PartName="/ppt/slides/slide{index}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>\n'
        for index in range(1, count + 1)
    )
    extra_overrides = "".join(
        f'<Override PartName="/ppt/notesSlides/notesSlide{index}.xml" ContentType="{_NOTES_SLIDE_CONTENT}"/>\n'
        for index in range(1, count + 1)
    ) + "".join(
        f'<Override PartName="/ppt/charts/chart{chart_no}.xml" ContentType="{_CHART_CONTENT}"/>\n'
        for chart_no, _ in charts
    )
    slide_ids = "".join(
        f'<p:sldId id="{255 + index}" r:id="rId{2 + index}"/>' for index in range(1, count + 1)
    )
    notes_master_rid = f"rId{count + 3}"
    slide_rels = "".join(
        f'<Relationship Id="rId{2 + index}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
        f'Target="slides/slide{index}.xml"/>\n'
        for index in range(1, count + 1)
    ) + (
        f'<Relationship Id="{notes_master_rid}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" '
        'Target="notesMasters/notesMaster1.xml"/>\n'
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            _CONTENT_TYPES.format(
                decl=_XML_DECL,
                notes_master_content=_NOTES_MASTER_CONTENT,
                slide_overrides=slide_overrides,
                extra_overrides=extra_overrides,
            ),
        )
        archive.writestr("_rels/.rels", _ROOT_RELS.format(decl=_XML_DECL))
        archive.writestr(
            "ppt/presentation.xml",
            _PRESENTATION.format(
                decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, slide_ids=slide_ids,
                notes_master_id=f'<p:notesMasterIdLst><p:notesMasterId r:id="{notes_master_rid}"/></p:notesMasterIdLst>',
                cx=width, cy=height,
            ),
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            _PRESENTATION_RELS.format(decl=_XML_DECL, slide_rels=slide_rels),
        )
        archive.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            _SLIDE_MASTER.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD),
        )
        archive.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels", _MASTER_RELS.format(decl=_XML_DECL)
        )
        archive.writestr(
            "ppt/slideLayouts/slideLayout1.xml",
            _SLIDE_LAYOUT.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD),
        )
        archive.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels", _LAYOUT_RELS.format(decl=_XML_DECL)
        )
        archive.writestr(
            "ppt/theme/theme1.xml",
            _THEME.format(decl=_XML_DECL, a=_NS_A, font=_FAMILY_FONT.get(pal["_family"], _FONT))
            .replace('val="2563EB"', f'val="{pal["accent"]}"')
            .replace('val="0F766E"', f'val="{pal.get("accent2", pal["accent"])}"'),
        )
        archive.writestr(
            "ppt/notesMasters/notesMaster1.xml",
            _NOTES_MASTER.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD),
        )
        archive.writestr(
            "ppt/notesMasters/_rels/notesMaster1.xml.rels", _NOTES_MASTER_RELS.format(decl=_XML_DECL)
        )
        for index, page in enumerate(pages, start=1):
            slide_xml = _slide_from_page(
                page, pal, width, height, index=index, total=count, deck_title=deck_title
            )
            slide_xml = _family_postprocess(slide_xml, pal)
            if page.get("animate") is not False:
                slide_xml = _apply_slide_motion(slide_xml, str(page.get("layout") or ""), width, height)
            archive.writestr(f"ppt/slides/slide{index}.xml", slide_xml)
            archive.writestr(
                f"ppt/slides/_rels/slide{index}.xml.rels",
                _slide_rels_xml(index, page.get("_extra_rels") or []),
            )
            notes_text = _notes_for_page(page, index=index, total=count, deck_title=deck_title)
            archive.writestr(f"ppt/notesSlides/notesSlide{index}.xml", _notes_slide_xml(notes_text))
            archive.writestr(
                f"ppt/notesSlides/_rels/notesSlide{index}.xml.rels",
                f'{_XML_DECL}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>\n'
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{index}.xml"/>\n'
                "</Relationships>",
            )
        for name, data in media_parts.items():
            archive.writestr(f"ppt/media/{name}", data)
        for chart_no, spec in charts:
            archive.writestr(f"ppt/charts/chart{chart_no}.xml", _chart_xml(spec, pal))
            archive.writestr(
                f"ppt/charts/_rels/chart{chart_no}.xml.rels",
                f'{_XML_DECL}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/package" '
                f'Target="../embeddings/Microsoft_Excel_Sheet{chart_no}.xlsx"/>\n'
                "</Relationships>",
            )
            archive.writestr(
                f"ppt/embeddings/Microsoft_Excel_Sheet{chart_no}.xlsx", _chart_workbook(spec)
            )
        archive.writestr(
            "docProps/core.xml",
            _CORE.format(
                decl=_XML_DECL, title=escape(title or pages[0]["title"] or "演示文稿"), stamp=_now()
            ),
        )
        archive.writestr("docProps/app.xml", _APP.format(decl=_XML_DECL, count=count))
    return path


#: `make_deck` 与 `write_deck` 同义——脚本里两种写法都常见，留个别名免得模型猜错。
make_deck = write_deck
