"""论文排版冒烟测试：封面、分节页码、目录域、正文编号、参考文献都要在。"""

from __future__ import annotations

from pathlib import Path

from app.services.thesis_render import ThesisMeta, render_thesis
from docx import Document


def test_thesis_has_cover_front_matter_body_and_references(tmp_path: Path) -> None:
    path = tmp_path / "thesis.docx"
    meta = ThesisMeta(
        title="智慧能源系统研究",
        author="敬一博",
        student_id="202416320112",
        college="物理与电信工程学院",
        major="智慧能源",
        advisor="张老师",
        date="2026年12月",
        abstract="本文研究智慧能源系统的优化调度问题。",
        keywords="智慧能源；优化调度",
        english_title="Research on Smart Energy System",
        english_abstract="This paper studies smart energy systems.",
        english_keywords="smart energy; scheduling",
        citation_style="GB/T 7714-2015",
        references=["王小明. 智慧能源系统优化[M]. 北京: 科学出版社, 2024."],
    )
    result = render_thesis(
        path,
        meta=meta,
        body="## 绪论\n智慧能源系统是...\n\n### 研究背景\n随着双碳目标推进...",
    )
    assert path.exists() and path.stat().st_size > 0
    assert result["sections"] == 2
    assert result["references"] == 1

    document = Document(str(path))
    assert len(document.sections) == 3
    assert any("智慧能源系统研究" in paragraph.text for paragraph in document.paragraphs)
    assert any("TOC" in paragraph._p.xml for paragraph in document.paragraphs)
    assert any("参考文献" in paragraph.text for paragraph in document.paragraphs)
    assert [p.text for p in document.paragraphs if p.style.name.startswith("Heading")][:1] == [
        "1. 绪论"
    ]
