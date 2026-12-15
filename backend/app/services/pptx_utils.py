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

import io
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
    )
except ImportError:  # pragma: no cover - 沙箱里平铺运行时走这条
    from slide_lexicon import (  # type: ignore[no-redef]
        FONT_SIZES,
        MAX_BULLETS_PER_SLIDE,
        SLIDE_SIZES,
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
<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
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
</p:sld>
"""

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
<a:tbl><a:tblPr firstRow="1" bandRow="1"/><a:tblGrid>{grid}</a:tblGrid>{rows}</a:tbl>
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
<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
{slide_overrides}<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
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


def _grad(c1: str, c2: str, ang: int) -> str:
    """两段线性渐变。ang 用 OOXML 的 1/60000 度：0 = 从左到右，2700000 = 左上到右下。"""
    return (
        '<a:gradFill rotWithShape="1"><a:gsLst>'
        f'<a:gs pos="0"><a:srgbClr val="{c1}"/></a:gs>'
        f'<a:gs pos="100000"><a:srgbClr val="{c2}"/></a:gs>'
        f'</a:gsLst><a:lin ang="{int(ang)}" scaled="1"/></a:gradFill>'
    )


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
    shadow: str = "",
    txbody: str = "",
    deco: bool = False,
) -> str:
    """一个形状（可带文字）。`geom` 走 DrawingML 预设：rect / roundRect / ellipse。

    `deco=True` 的形状是页码、序号、引号这类装饰字：成图时照常显示，读取端
    （extract_slides / 预览）按 cNvPr 名字里的 Deco 前缀跳过，不把「01」当要点。
    """
    av = f'<a:gd name="adj" fmla="val {adj}"/>' if adj is not None else ""
    ln = (
        f'<a:ln w="{line_w}"><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>'
        if line
        else ""
    )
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
           fill: str = "", line: str = "") -> str:
    return _sp_xml(sid, x, y, cx, cy, geom=geom, adj=adj, fill=fill, line=line)


def _palette(theme: str) -> dict[str, str]:
    from .slide_lexicon import resolve_theme

    raw = resolve_theme(theme)
    defaults = {
        "surface": raw.get("bg", "FFFFFF"),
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


def _metric_parts(text: str) -> tuple[str, str]:
    """`87% 退款率降到 1.2%` → ('87%', '退款率降到 1.2%')。认不出就返回 ('', 原文)。"""
    value = str(text or "").strip().replace("**", "")
    match = re.match(
        r"^([+\-¥￥$]?\d[\d,.]*\s*(?:%|‰|万|亿|元|万元|单|人|天|小时|h|分|项|次|倍|x|X|pt|ms|s)?)\s*[，,：:\-—·]?\s*(.+)$",
        value,
    )
    if match:
        return match.group(1).replace(" ", ""), match.group(2).strip()
    return "", value


def _chrome_background(
    sid: int, pal: dict[str, str], width: int, height: int
) -> tuple[list[str], int]:
    """内容页统一底：底色 + 左上角一条品牌渐变 + 右下角淡色圆。返回 (形状, 下一个 id)。"""
    shapes = [_shape(sid, 0, 0, width, height, fill=_solid(pal["bg"]))]
    sid += 1
    shapes.append(
        _shape(
            sid,
            0,
            0,
            int(width * 0.022),
            height,
            fill=_grad(pal["grad_start"], pal["grad_end"], 5400000),
        )
    )
    sid += 1
    shapes.append(
        _shape(
            sid,
            width - int(width * 0.24),
            height - int(height * 0.3),
            int(width * 0.3),
            int(height * 0.42),
            geom="ellipse",
            fill=_solid(pal["accent2"], 5000),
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
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes: list[str] = []
    title_size = 3000 if len(title) <= 18 else 2600
    kicker_txt = kicker.strip()
    # 标题永远先写：读取端按第一段带字形状认标题，页眉序号只是装饰，不能抢在标题前。
    title_y = int(_TITLE_TOP * 0.96) + (420000 if kicker_txt else 110000)
    shapes.append(
        _text_box(
            sid,
            margin_x,
            title_y,
            content_w,
            760000,
            _para(title, title_size, pal["title"], bold=True, line_pct=98000),
            anchor="t",
        )
    )
    sid += 1
    if kicker_txt:
        # 只画一根短强调条，不印「01」这类序号字：读取端把每段文字都当要点，序号会混进正文
        shapes.append(
            _shape(sid, margin_x, int(_TITLE_TOP * 0.76) + 310000, 470000, 46000,
                   fill=_solid(pal["accent"]))
        )
        sid += 1
    else:
        shapes.append(
            _shape(sid, margin_x, int(_TITLE_TOP * 0.86), 470000, 46000, fill=_solid(pal["accent"]))
        )
        sid += 1
    if subtitle:
        shapes.append(
            _text_box(
                sid,
                margin_x,
                title_y + 800000,
                content_w,
                360000,
                _para(_clip(subtitle, 60), 1250, pal["muted"]),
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


def _cover_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes: list[str] = []
    shapes.append(_shape(2, 0, 0, width, height, fill=_grad(pal["grad_start"], pal["grad_end"], int(pal["grad_ang"]))))
    shapes.append(_shape(3, width - int(width * 0.3), -int(height * 0.26), int(width * 0.4), int(width * 0.4),
                         geom="ellipse", fill=_solid("FFFFFF", 11000)))
    shapes.append(_shape(4, width - int(width * 0.12), height - int(height * 0.2), int(width * 0.24), int(width * 0.24),
                         geom="ellipse", fill=_solid(pal["accent2"], 30000)))
    shapes.append(_shape(5, margin_x, int(height * 0.2), 620000, 62000, geom="roundRect", adj=50000,
                         fill=_solid("FFFFFF", 80000)))
    title = str(page.get("title") or deck_title or "演示文稿").strip()
    title_size = 4400 if len(title) <= 14 else (3800 if len(title) <= 22 else 3200)
    shapes.append(
        _text_box(
            6,
            margin_x,
            int(height * 0.26),
            int(content_w * 0.82),
            int(height * 0.3),
            _para(title, title_size, "FFFFFF", bold=True, line_pct=96000),
            anchor="b",
        )
    )
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(
                7,
                margin_x,
                int(height * 0.62),
                int(content_w * 0.72),
                620000,
                _para(_clip(subtitle, 60), 1800, "FFFFFF").replace('<a:rPr lang="zh-CN"', '<a:rPr lang="zh-CN"'),
                anchor="t",
            )
        )
    meta = str(page.get("meta") or "").strip()
    if meta:
        shapes.append(
            _text_box(8, margin_x, height - 430000, int(content_w * 0.72), 260000,
                      _para(_clip(meta, 60), 1000, "D5E2F5"), anchor="ctr")
        )
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _section_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int, *,
    ordinal: str, total: str, deck_title: str
) -> str:
    margin_x = _MARGIN_X
    shapes: list[str] = []
    shapes.append(_shape(2, 0, 0, width, height, fill=_grad(pal["grad_start"], pal["grad_end"], int(pal["grad_ang"]))))
    shapes.append(_shape(3, width - int(width * 0.36), -int(height * 0.2), int(width * 0.46), int(width * 0.46),
                         geom="ellipse", fill=_solid("FFFFFF", 7000)))
    shapes.append(_shape(4, width - int(width * 0.15), height - int(height * 0.32), 260000, 62000,
                         geom="roundRect", adj=50000, fill=_solid(pal["accent2"], 80000)))
    title = str(page.get("title") or "").strip()
    shapes.append(
        _text_box(
            5,
            margin_x,
            int(height * 0.34),
            int(width * 0.66),
            int(height * 0.2),
            _para(_clip(title, 26), 3800, "FFFFFF", bold=True, line_pct=98000),
            anchor="b",
        )
    )
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(6, margin_x, int(height * 0.56), int(width * 0.6), 480000,
                      _para(_clip(subtitle, 40), 1500, "E6EEFA"), anchor="t")
        )
    number = ordinal or "01"
    shapes.append(
        _text_box(7, width - int(width * 0.3) - margin_x, int(height * 0.18), int(width * 0.3), int(height * 0.42),
                  _para(number, 10800, "FFFFFF", bold=True, align="r"), anchor="ctr", deco=True).replace(
            '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>',
            '<a:solidFill><a:srgbClr val="FFFFFF"><a:alpha val="14000"/></a:srgbClr></a:solidFill>',
        )
    )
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
        shapes.append(
            _text_box(sid, x + 640000, y, col_w - 640000, row_h,
                      _para(_clip(item, 22), 1500, pal["title"], bold=True), anchor="ctr")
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
    top = 2180000
    bottom = height - 620000
    row_h = min(800000, (bottom - top) // n)
    text_size = 1650 if n <= 4 else (1500 if n <= 6 else 1300)
    for i, item in enumerate(bullets):
        y = top + i * row_h
        cy = row_h - 140000
        shapes.append(
            _shape(sid, margin_x, y + 150000, 130000, 130000, geom="ellipse",
                   fill=_solid(pal["accent"]))
        )
        sid += 1
        label, desc = _split_label(item)
        if label:
            paras = (
                _para(label, text_size, pal["title"], bold=True, line_pct=105000)
                + _para(_clip(desc, 96), int(text_size * 0.82), pal["body"], line_pct=115000, space_before=200)
            )
        else:
            paras = _para(_clip(item, 84), text_size, pal["body"], line_pct=112000)
        shapes.append(
            _text_box(sid, margin_x + 640000, y - 20000, content_w - 640000, cy, paras, anchor="ctr")
        )
        sid += 1
        if i < n - 1:
            shapes.append(
                _shape(sid, margin_x + 640000, y + row_h - 36000, content_w - 640000, 9000,
                       fill=_solid(pal["line"]))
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
    items = [str(item).strip() for item in page.get("cards") or page.get("bullets") or [] if str(item).strip()][:6]
    n = len(items)
    if n == 0:
        foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
        shapes.extend(foot)
        return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                             shapes="".join(shapes))
    cols = 1 if n == 1 else (2 if n in (2, 4) else 3)
    rows = (n + cols - 1) // cols
    gap = 260000
    top = 2100000
    bottom = height - 700000
    card_w = (content_w - (cols - 1) * gap) // cols
    card_h = (bottom - top - (rows - 1) * gap) // rows
    card_h = min(card_h, 2850000 if rows == 1 else 3300000)
    label_size = 1750 if n <= 4 else 1500
    desc_size = 1150 if n <= 4 else 1050
    for i, item in enumerate(items):
        r, c = divmod(i, cols)
        x = margin_x + c * (card_w + gap)
        y = top + r * (card_h + gap)
        shapes.append(
            _sp_xml(
                sid, x, y, card_w, card_h, geom="roundRect", adj=6000,
                fill=_solid(pal["surface"]), line=pal["line"], shadow=_soft_shadow(
                    "000000" if pal["dark"] == "1" else "0F172A", 18000 if pal["dark"] == "1" else 9000
                ),
            )
        )
        sid += 1
        shapes.append(
            _sp_xml(
                sid, x + 270000, y + 250000, 430000, 430000, geom="ellipse",
                fill=_solid(pal["accent"], 16000), deco=True,
                txbody=_txbody(_para(f"{i + 1:02d}", 1000, pal["accent"], bold=True, align="ctr"), anchor="ctr"),
            )
        )
        sid += 1
        label, desc = _split_label(item)
        if not label:
            desc = item
        label = label or _clip(desc, 16)
        if not label:
            continue
        body = _para(_clip(label, 18), label_size, pal["title"], bold=True, line_pct=108000)
        if desc and desc != label:
            body += _para(_clip(desc, 64), desc_size, pal["body"], line_pct=122000, space_before=600)
        shapes.append(
            _text_box(sid, x + 270000, y + 820000, card_w - 540000, card_h - 980000, body, anchor="t")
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
    raw_items = [str(item).strip() for item in page.get("kpis") or page.get("bullets") or [] if str(item).strip()][:4]
    metrics: list[tuple[str, str]] = []
    for item in raw_items:
        value, label = _metric_parts(item)
        if value:
            metrics.append((value, label))
    if not metrics:
        metrics = [("", item) for item in raw_items]
    n = max(len(metrics), 1)
    gap = 260000
    top = 2280000
    card_h = min(2900000, height - top - 800000)
    card_w = (content_w - (n - 1) * gap) // n
    for i, (value, label) in enumerate(metrics):
        x = margin_x + i * (card_w + gap)
        shapes.append(
            _sp_xml(
                sid, x, top, card_w, card_h, geom="roundRect", adj=6500,
                fill=_solid(pal["surface"]), line=pal["line"],
                shadow=_soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                                    18000 if pal["dark"] == "1" else 9000),
            )
        )
        sid += 1
        shapes.append(_shape(sid, x + 300000, top + 300000, 520000, 58000, geom="roundRect", adj=50000,
                             fill=_solid(pal["accent"])))
        sid += 1
        head_label, note = _split_label(label)
        paras = ""
        if value:
            paras += _para(_clip(value, 10), 4400 if n <= 3 else 3400, pal["accent"], bold=True, line_pct=96000)
            paras += _para(_clip(head_label or label, 26), 1400 if n <= 3 else 1200, pal["title"], bold=True,
                           line_pct=115000, space_before=1200)
            if head_label and note:
                paras += _para(_clip(note, 48), 1050, pal["muted"], line_pct=118000, space_before=500)
        else:
            paras += _para(_clip(label, 70), 1400, pal["title"], bold=True, line_pct=122000)
        shapes.append(
            _text_box(sid, x + 300000, top + 420000, card_w - 600000, card_h - 560000,
                      _para(_clip(value, 10), 4400 if n <= 3 else 3400, pal["accent"], bold=True, line_pct=96000)
                      + _para(_clip(head_label or label, 26), 1400 if n <= 3 else 1200, pal["title"], bold=True,
                              line_pct=115000, space_before=1200)
                      + (
                          _para(_clip(note, 48), 1050, pal["muted"], line_pct=118000, space_before=500)
                          if head_label and note
                          else ""
                      ) if value else _para(_clip(label, 70), 1400, pal["title"], bold=True, line_pct=122000),
                      anchor="ctr")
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
    top = 2120000
    panel_h = height - top - 720000
    panel_w = (content_w - gap) // 2
    for i, col in enumerate(cols):
        x = margin_x + i * (panel_w + gap)
        shapes.append(
            _sp_xml(
                sid, x, top, panel_w, panel_h, geom="roundRect", adj=6000,
                fill=_solid(pal["surface"]), line=pal["line"],
                shadow=_soft_shadow("000000" if pal["dark"] == "1" else "0F172A",
                                    16000 if pal["dark"] == "1" else 8000),
            )
        )
        sid += 1
        ctitle = str(col.get("title") or "").strip() or ("要点一" if i == 0 else "要点二")
        shapes.append(
            _text_box(sid, x + 320000, top + 250000, panel_w - 640000, 430000,
                      _para(_clip(ctitle, 18), 1650, pal["title"], bold=True), anchor="ctr")
        )
        sid += 1
        shapes.append(_shape(sid, x + 320000, top + 760000, panel_w - 640000, 12000, fill=_solid(pal["line"])))
        sid += 1
        items = [str(item).strip() for item in col.get("items") or [] if str(item).strip()][:5]
        if not items:
            continue
        row_h = min(680000, (panel_h - 980000) // max(len(items), 1))
        for j, item in enumerate(items):
            y = top + 900000 + j * row_h
            shapes.append(_shape(sid, x + 330000, y + 165000, 110000, 110000, geom="ellipse",
                                 fill=_solid(pal["accent"])))
            sid += 1
            label, desc = _split_label(item)
            paras = _para(_clip(label or item, 24), 1250, pal["body"], bold=bool(label), line_pct=118000)
            if label and desc:
                paras += _para(_clip(desc, 44), 1080, pal["muted"], line_pct=118000, space_before=200)
            shapes.append(
                _text_box(sid, x + 560000, y, panel_w - 880000, row_h - 40000, paras, anchor="t")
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
    shapes.append(_shape(sid, margin_x, 2400000, 90000, 1750000,
                         fill=_grad(pal["grad_start"], pal["grad_end"], 5400000)))
    sid += 1
    shapes.append(
        _text_box(sid, margin_x + 430000, 1980000, 1300000, 900000,
                  _para("“", 7200, pal["accent"], bold=True), anchor="t", deco=True)
    )
    sid += 1
    qsize = 2800 if len(quote) <= 40 else (2200 if len(quote) <= 80 else 1800)
    shapes.append(
        _text_box(sid, margin_x + 430000, 2700000, content_w - 800000, 1900000,
                  _para(_clip(quote, 130), qsize, pal["title"], bold=True, line_pct=135000), anchor="t")
    )
    sid += 1
    if attribution:
        shapes.append(
            _text_box(sid, margin_x + 430000, 4680000, content_w - 800000, 420000,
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
    size = 3000 if len(text) <= 28 else (2400 if len(text) <= 52 else 1900)
    shapes.append(
        _text_box(
            sid, margin_x, 2400000, int(content_w * 0.86), 2100000,
            _para(_clip(text, 110), size, pal["title"], bold=True, line_pct=132000), anchor="t",
        )
    )
    sid += 1
    extra = str(page.get("subtitle") or "").strip()
    if extra:
        shapes.append(
            _text_box(sid, margin_x, 4700000, int(content_w * 0.78), 560000,
                      _para(_clip(extra, 70), 1350, pal["muted"], line_pct=125000), anchor="t")
        )
        sid += 1
    foot, sid = _footer(sid, pal, width, height, page_no=page_no, deck_title=deck_title)
    shapes.extend(foot)
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


def _closing_slide(
    page: dict[str, Any], pal: dict[str, str], width: int, height: int
) -> str:
    margin_x = _MARGIN_X
    content_w = width - margin_x * 2
    shapes: list[str] = []
    shapes.append(_shape(2, 0, 0, width, height, fill=_grad(pal["grad_start"], pal["grad_end"], int(pal["grad_ang"]))))
    shapes.append(_shape(3, -int(width * 0.14), height - int(height * 0.36), int(width * 0.38), int(width * 0.38),
                         geom="ellipse", fill=_solid("FFFFFF", 9000)))
    shapes.append(_shape(4, width - int(width * 0.22), -int(height * 0.2), int(width * 0.34), int(width * 0.34),
                         geom="ellipse", fill=_solid(pal["accent2"], 28000)))
    shapes.append(_shape(5, margin_x, int(height * 0.24), 620000, 62000, geom="roundRect", adj=50000,
                         fill=_solid("FFFFFF", 80000)))
    title = str(page.get("title") or "谢谢").strip()
    shapes.append(
        _text_box(6, margin_x, int(height * 0.33), int(content_w * 0.84), int(height * 0.22),
                  _para(_clip(title, 24), 4200, "FFFFFF", bold=True, line_pct=98000), anchor="b")
    )
    subtitle = str(page.get("subtitle") or "").strip()
    if subtitle:
        shapes.append(
            _text_box(7, margin_x, int(height * 0.58), int(content_w * 0.74), 560000,
                      _para(_clip(subtitle, 56), 1600, "E6EEFA", line_pct=125000), anchor="t")
        )
    return _SLIDE.format(decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, tree_head=_TREE_HEAD,
                         shapes="".join(shapes))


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
    """一张原生表格：主题色表头、隔行底色、按内容长度分列宽。"""
    theme = pal or _palette("商务蓝")
    cols = max(len(header), 1)
    total_rows = len(rows) + 1
    row_h = max(300000, min(500000, cy // max(total_rows, 1)))
    weights: list[int] = []
    for col in range(cols):
        texts = [str(header[col]) if col < len(header) else ""]
        texts.extend(str(row[col]) if col < len(row) else "" for row in rows)
        weights.append(max(4, min(22, max(len(item) for item in texts))))
    total_w = sum(weights) or 1
    grid = [max(720000, int(cx * weight / total_w)) for weight in weights]
    # 缩放/补齐到精确总宽
    diff = cx - sum(grid)
    grid[max(range(cols), key=lambda idx: grid[idx])] += diff
    alt = "F7F9FC" if theme["dark"] != "1" else "1E293B"
    body_rows: list[str] = []
    header_cells: list[str] = []
    for col in range(cols):
        value = str(header[col]) if col < len(header) else ""
        header_cells.append(
            _TABLE_CELL.format(
                size=1250, bold="1", color="FFFFFF", font=_FONT, text=escape(value),
                fill=theme["accent"],
            )
        )
    body_rows.append(
        f'<a:tr h="{row_h}">{"".join(header_cells)}</a:tr>'.replace(
            'w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="D9D9D9"/>',
            f'w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="{theme["line"]}"/>',
        )
    )
    for index, row in enumerate(rows):
        cells: list[str] = []
        for col in range(cols):
            value = str(row[col]) if col < len(row) else ""
            cells.append(
                _TABLE_CELL.format(
                    size=1150,
                    bold="1" if col == 0 else "0",
                    color=theme["title"] if col == 0 else theme["body"],
                    font=_FONT,
                    text=escape(value),
                    fill=theme["surface"] if index % 2 else alt,
                ).replace(
                    'w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="D9D9D9"/>',
                    f'w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:srgbClr val="{theme["line"]}"/>',
                )
            )
        body_rows.append(f'<a:tr h="{row_h}">{"".join(cells)}</a:tr>')
    return _TABLE.format(
        sid=sid,
        x=x,
        y=y,
        cx=cx,
        cy=row_h * total_rows,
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
    top = 2220000 if page.get("subtitle") else 2080000
    avail = max(height - top - 680000, 900000)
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
    if layout == "quote":
        return _quote_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    if layout == "statement":
        return _statement_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)
    return _bullets_slide(page, pal, width, height, page_no=page_no, deck_title=deck_title)


#: 一张表一页最多放几行数据（不含表头）。再多就拆页，别把字压成蚂蚁。
MAX_TABLE_ROWS_PER_SLIDE = 6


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


def write_deck(
    path: str | Path,
    slides: Iterable[dict[str, Any]],
    *,
    size: tuple[int, int] = SLIDE_16_9,
    title: str = "",
    theme: str = "",
) -> Path:
    """写一份 .pptx。

    `slides` 每项一个 dict：`title` 是页标题，`layout` 是版式名——cover / section /
    toc / bullets / cards / kpi / two_col / table / quote / statement / closing。
    不同版式读不同的字段：`bullets`（要点）、`cards`（`标签：说明` 列表）、
    `kpis`、`columns`（两栏，每栏 `{title, items}`）、`table={header, rows}`、
    `quote`、`statement`、`subtitle`、`kicker`、`meta`、`items`（目录项）。
    `theme` 是主题名（商务蓝 / 极光 / 海盐 / 松林 / 暮霞 / 莓紫 / 暖砂 / 暗夜 / 极简 / 党政红 / 赤金 / 深色 / 学术）。
    返回写好的路径。
    """
    path = Path(path)
    width, height = size
    pal = _palette(theme)
    drafted: list[dict[str, Any]] = []
    for index, page in enumerate(slides):
        raw = dict(page)
        raw["title"] = str(raw.get("title") or "").strip()
        raw["layout"] = str(raw.get("layout") or "").strip().lower()
        raw["bullets"] = [str(item).strip() for item in (raw.get("bullets") or []) if str(item).strip()]
        raw["subtitle"] = str(raw.get("subtitle") or "").strip()
        raw["table"] = _table_payload(raw.get("table"))
        if not raw["layout"]:
            # 老调用只传 {title, subtitle}：第一页没有正文就当封面，其余按要点页
            has_content = bool(
                raw["bullets"] or raw["table"] or raw.get("cards") or raw.get("kpis") or raw.get("columns")
            )
            raw["layout"] = "cover" if (index == 0 and not has_content) else ("table" if raw["table"] else "bullets")
        drafted.append(raw)

    pages: list[dict[str, Any]] = []
    for page in drafted:
        layout = page["layout"]
        table = page.get("table")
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
            # 卡片 / 数据卡一页最多 6 张（KPI 4 张）；超出的部分拆成续页
            limit = 4 if layout == "kpi" else 6
            key = "kpis" if layout == "kpi" else "cards"
            items = [str(item).strip() for item in (page.get(key) or page["bullets"]) if str(item).strip()]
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
    slide_overrides = "".join(
        f'<Override PartName="/ppt/slides/slide{index}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>\n'
        for index in range(1, count + 1)
    )
    slide_ids = "".join(
        f'<p:sldId id="{255 + index}" r:id="rId{2 + index}"/>' for index in range(1, count + 1)
    )
    slide_rels = "".join(
        f'<Relationship Id="rId{2 + index}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
        f'Target="slides/slide{index}.xml"/>\n'
        for index in range(1, count + 1)
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            _CONTENT_TYPES.format(decl=_XML_DECL, slide_overrides=slide_overrides),
        )
        archive.writestr("_rels/.rels", _ROOT_RELS.format(decl=_XML_DECL))
        archive.writestr(
            "ppt/presentation.xml",
            _PRESENTATION.format(
                decl=_XML_DECL, a=_NS_A, r=_NS_R, p=_NS_P, slide_ids=slide_ids, cx=width, cy=height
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
            _THEME.format(decl=_XML_DECL, a=_NS_A, font=_FONT).replace(
                'val="2563EB"', f'val="{pal["accent"]}"'
            ),
        )
        for index, page in enumerate(pages, start=1):
            archive.writestr(
                f"ppt/slides/slide{index}.xml",
                _slide_from_page(
                    page, pal, width, height, index=index, total=count, deck_title=deck_title
                ),
            )
            archive.writestr(f"ppt/slides/_rels/slide{index}.xml.rels", _SLIDE_RELS.format(decl=_XML_DECL))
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
