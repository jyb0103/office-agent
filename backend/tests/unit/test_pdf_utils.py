"""pdf_utils 单测：生成 → 读回 → 合并/拆分/旋转/水印，全部走真实 pypdf。

为什么用真实文件而不是 mock：PDF 的坑几乎都在「写出来的东西读不回来」，
mock 掉 pypdf 就等于什么都不验。这里只用 pypdf 能可靠回答的元信息（页数、旋转角、
是否有文本层），不校验中文文本内容 —— CID 字体提取出来是 CID 码，不是汉字。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services import pdf_utils
from pypdf import PdfReader


def _make(tmp_path: Path, pages: int = 2) -> Path:
    blocks: list[dict] = []
    for index in range(pages):
        if index:
            blocks.append({"type": "pagebreak"})
        blocks.append({"type": "h1", "text": f"第 {index + 1} 节"})
        blocks.append({"type": "p", "text": "正文一段，含 & < > 等需要转义的字符。"})
        blocks.append({"type": "table", "rows": [["项目", "值"], ["A", "1"]]})
    out = tmp_path / "demo.pdf"
    pdf_utils.make_pdf(out, "季度报告", blocks, footer_text="内部资料")
    return out


def test_make_pdf_writes_pages_and_footer(tmp_path: Path) -> None:
    out = _make(tmp_path, pages=2)
    assert out.read_bytes().startswith(b"%PDF")
    reader = PdfReader(str(out))
    assert len(reader.pages) == 2
    text = reader.pages[0].extract_text() or ""
    # 页码与页脚是 reportlab 直接画的西文/数字，能稳定读出来
    assert "1" in text


def test_read_report_flags_scanned_and_encrypted(tmp_path: Path) -> None:
    out = _make(tmp_path, pages=1)
    report = pdf_utils.read_report(out)
    assert report["pages"] == 1
    assert report["encrypted"] is False
    assert isinstance(report["metadata"], dict)
    assert report["scanned"] is False

    blank = tmp_path / "blank.pdf"
    pdf_utils.make_pdf(blank, "", [], page_numbers=False)
    blank_report = pdf_utils.read_report(blank)
    assert blank_report["pages"] == 1
    assert blank_report["scanned"] is True
    assert blank_report["empty_pages"] == [1]


def test_merge_split_and_rotate(tmp_path: Path) -> None:
    first = _make(tmp_path, pages=2)
    merged = pdf_utils.merge_pdfs([first, first], tmp_path / "merged.pdf")
    assert merged["pages"] == 4
    assert merged["files"] == ["demo.pdf", "demo.pdf"]

    parts = pdf_utils.split_pdf(merged["out"], tmp_path / "split", every=2)
    assert [Path(item).name for item in parts] == ["merged_p1-2.pdf", "merged_p3-4.pdf"]

    one = pdf_utils.split_pdf(merged["out"], tmp_path / "one", ranges=[(2, 3)])
    assert len(one) == 1
    assert len(PdfReader(one[0]).pages) == 2

    rotated = pdf_utils.rotate_pages(merged["out"], tmp_path / "rot.pdf", [1], 90)
    reader = PdfReader(rotated)
    assert reader.pages[0].get("/Rotate") == 90
    assert reader.pages[1].get("/Rotate") in (None, 0)


def test_watermark_keeps_page_count(tmp_path: Path) -> None:
    src = _make(tmp_path, pages=2)
    out = pdf_utils.watermark(src, tmp_path / "wm.pdf", "内部资料")
    assert len(PdfReader(out).pages) == 2


def test_render_markdown_pdf_handles_tables(tmp_path: Path) -> None:
    md = "# 标题\n\n正文一段\n\n| 列A | 列B |\n| --- | --- |\n| 1 | 2 |\n"
    result = pdf_utils.render_markdown_pdf(md, tmp_path / "md.pdf")
    assert result["blocks"]["table"] == 1
    assert len(PdfReader(result["out"]).pages) >= 1


def test_backup_copies_file(tmp_path: Path) -> None:
    src = _make(tmp_path, pages=1)
    copy = pdf_utils.backup(src, tmp_path / "bak")
    assert Path(copy).is_file()
    assert Path(copy).name == "demo.bak.pdf"
    assert Path(copy).read_bytes() == src.read_bytes()


def test_missing_file_raises() -> None:
    with pytest.raises(FileNotFoundError):
        pdf_utils.read_report("不存在的.pdf")
