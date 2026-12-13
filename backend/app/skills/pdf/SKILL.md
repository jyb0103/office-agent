---
name: pdf
title: PDF 处理工程规范
description: 开源规范：PDF 合并拆分、表单填充、OCR、抽取与校验的做法与坑
triggers: [pdf, 合并pdf, 拆分pdf, pdf表单, ocr, pdf提取]
category: 文件处理
icon: pdf
enabled: true
source: anthropics/skills
license: Apache-2.0
badge: 开源
stars: 205651
---

这份技能来自 anthropics/skills（Apache-2.0），讲 PDF 的合并、拆分、页面操作、表单填充与 OCR 扫描件转可搜索文本的具体做法和坑。下面是它的原始正文，本环境怎么落地见最后一节。

## PDF Processing Guide

## Overview

This guide covers essential PDF processing operations using Python libraries and command-line tools. For advanced features, JavaScript libraries, and detailed examples, see REFERENCE.md. If you need to fill out a PDF form, read FORMS.md and follow its instructions.

## Quick Start

```python
from pypdf import PdfReader, PdfWriter

## Read a PDF
reader = PdfReader("document.pdf")
print(f"Pages: {len(reader.pages)}")

## Extract text
text = ""
for page in reader.pages:
    text += page.extract_text()
```

## Python Libraries

### pypdf - Basic Operations

#### Merge PDFs
```python
from pypdf import PdfWriter, PdfReader

writer = PdfWriter()
for pdf_file in ["doc1.pdf", "doc2.pdf", "doc3.pdf"]:
    reader = PdfReader(pdf_file)
    for page in reader.pages:
        writer.add_page(page)

with open("merged.pdf", "wb") as output:
    writer.write(output)
```

#### Split PDF
```python
reader = PdfReader("input.pdf")
for i, page in enumerate(reader.pages):
    writer = PdfWriter()
    writer.add_page(page)
    with open(f"page_{i+1}.pdf", "wb") as output:
        writer.write(output)
```

#### Extract Metadata
```python
reader = PdfReader("document.pdf")
meta = reader.metadata
print(f"Title: {meta.title}")
print(f"Author: {meta.author}")
print(f"Subject: {meta.subject}")
print(f"Creator: {meta.creator}")
```

#### Rotate Pages
```python
reader = PdfReader("input.pdf")
writer = PdfWriter()

page = reader.pages[0]
page.rotate(90)  # Rotate 90 degrees clockwise
writer.add_page(page)

with open("rotated.pdf", "wb") as output:
    writer.write(output)
```

### pdfplumber - Text and Table Extraction

#### Extract Text with Layout
```python
import pdfplumber

with pdfplumber.open("document.pdf") as pdf:
    for page in pdf.pages:
        text = page.extract_text()
        print(text)
```

#### Extract Tables
```python
with pdfplumber.open("document.pdf") as pdf:
    for i, page in enumerate(pdf.pages):
        tables = page.extract_tables()
        for j, table in enumerate(tables):
            print(f"Table {j+1} on page {i+1}:")
            for row in table:
                print(row)
```

#### Advanced Table Extraction
```python
import pandas as pd

with pdfplumber.open("document.pdf") as pdf:
    all_tables = []
    for page in pdf.pages:
        tables = page.extract_tables()
        for table in tables:
            if table:  # Check if table is not empty
                df = pd.DataFrame(table[1:], columns=table[0])
                all_tables.append(df)

## Combine all tables
if all_tables:
    combined_df = pd.concat(all_tables, ignore_index=True)
    combined_df.to_excel("extracted_tables.xlsx", index=False)
```

### reportlab - Create PDFs

#### Basic PDF Creation
```python
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

c = canvas.Canvas("hello.pdf", pagesize=letter)
width, height = letter

## Add text
c.drawString(100, height - 100, "Hello World!")
c.drawString(100, height - 120, "This is a PDF created with reportlab")

## Add a line
c.line(100, height - 140, 400, height - 140)

## Save
c.save()
```

#### Create PDF with Multiple Pages
```python
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet

doc = SimpleDocTemplate("report.pdf", pagesize=letter)
styles = getSampleStyleSheet()
story = []

## Add content
title = Paragraph("Report Title", styles['Title'])
story.append(title)
story.append(Spacer(1, 12))

body = Paragraph("This is the body of the report. " * 20, styles['Normal'])
story.append(body)
story.append(PageBreak())

## Page 2
story.append(Paragraph("Page 2", styles['Heading1']))
story.append(Paragraph("Content for page 2", styles['Normal']))

## Build PDF
doc.build(story)
```

#### Subscripts and Superscripts

**IMPORTANT**: Never use Unicode subscript/superscript characters (₀₁₂₃₄₅₆₇₈₉, ⁰¹²³⁴⁵⁶⁷⁸⁹) in ReportLab PDFs. The built-in fonts do not include these glyphs, causing them to render as solid black boxes.

Instead, use ReportLab's XML markup tags in Paragraph objects:
```python
from reportlab.platypus import Paragraph
from reportlab.lib.styles import getSampleStyleSheet

styles = getSampleStyleSheet()

## Subscripts: use <sub> tag
chemical = Paragraph("H<sub>2</sub>O", styles['Normal'])

## Superscripts: use <super> tag
squared = Paragraph("x<super>2</super> + y<super>2</super>", styles['Normal'])
```

For canvas-drawn text (not Paragraph objects), manually adjust font the size and position rather than using Unicode subscripts/superscripts.

## Command-Line Tools

### pdftotext (poppler-utils)
```bash
## Extract text
pdftotext input.pdf output.txt

## Extract text preserving layout
pdftotext -layout input.pdf output.txt

## Extract specific pages
pdftotext -f 1 -l 5 input.pdf output.txt  # Pages 1-5
```

### 本环境用 code.run_python 的 pypdf 做合并、拆分、旋转```
（本环境不能执行上游脚本；对应做法见本技能的「本环境落地」一节）
```

### 本环境用 code.run_python 的 pypdf 做合并、拆分、旋转
```
（本环境不能执行上游脚本；对应做法见本技能的「本环境落地」一节）
```

## Common Tasks

### Extract Text from Scanned PDFs
```python
## Requires: 本环境不能执行安装命令；依赖已经备好
import pytesseract
from pdf2image import convert_from_path

## Convert PDF to images
images = convert_from_path('scanned.pdf')

## OCR each page
text = ""
for i, image in enumerate(images):
    text += f"Page {i+1}:\n"
    text += pytesseract.image_to_string(image)
    text += "\n\n"

print(text)
```

### Add Watermark
```python
from pypdf import PdfReader, PdfWriter

## Create watermark (or load existing)
watermark = PdfReader("watermark.pdf").pages[0]

## Apply to all pages
reader = PdfReader("document.pdf")
writer = PdfWriter()

for page in reader.pages:
    page.merge_page(watermark)
    writer.add_page(page)

with open("watermarked.pdf", "wb") as output:
    writer.write(output)
```

### Extract Images
```bash
## Using pdfimages (poppler-utils)
pdfimages -j input.pdf output_prefix

## This extracts all images as output_prefix-000.jpg, output_prefix-001.jpg, etc.
```

### Password Protection
```python
from pypdf import PdfReader, PdfWriter

reader = PdfReader("input.pdf")
writer = PdfWriter()

for page in reader.pages:
    writer.add_page(page)

## Add password
writer.encrypt("userpassword", "ownerpassword")

with open("encrypted.pdf", "wb") as output:
    writer.write(output)
```

## Quick Reference

| Task | Best Tool | Command/Code |
|------|-----------|--------------|
| Merge PDFs | pypdf | `writer.add_page(page)` |
| Split PDFs | pypdf | One page per file |
| Extract text | pdfplumber | `page.extract_text()` |
| Extract tables | pdfplumber | `page.extract_tables()` |
| Create PDFs | reportlab | Canvas or Platypus |
| Command line merge | 本环境用 code.run_python 的 pypdf 做合并、拆分、旋转`本环境用 code.run_python 的 pypdf 做合并、拆分、旋转` |
| OCR scanned PDFs | pytesseract | Convert to image first |
| Fill PDF forms | pdf-lib or pypdf (see FORMS.md) | See FORMS.md |

## Next Steps

- For advanced pypdfium2 usage, see REFERENCE.md
- For JavaScript libraries (pdf-lib), see REFERENCE.md
- If you need to fill out a PDF form, follow the instructions in FORMS.md
- For troubleshooting guides, see REFERENCE.md

## 本环境落地

上游那套流程是给「有终端的 agent」写的：靠自带的脚本和命令行工具做校验、转图、
重算。**本项目沙箱禁用 subprocess，那些脚本一行都跑不了**，所以下面给出的每一步
都换成了本项目自己的工具：

| 本项目能力 | 干什么 |
|---|---|
| `doc.generate_report` | 按会话素材出报告文件，`format` 支持 docx / pdf / xlsx / md 等 |
| `code.run_python` | 在受控目录跑 Python，用 python-docx / openpyxl / python-pptx / pypdf 精修成品 |
| `doc.analyze_material` | 读素材的真实结构（段落数、字数、标题层级、表格、图注） |
| `doc.format_thesis` | 按学位论文版式出 DOCX（封面、摘要、目录域、参考文献、分节页码） |

另外，上游的 Word/PPT 技能走的是 npm 包（在 Node 里生成文件）；**本环境不走这条
路**——做 Word/PPT 用 `code.run_python` 里的 python-docx / python-pptx。

版式细节以本项目自己的布局技能为准：`doc-layout`（Word）、`sheet-layout`（表格）、
`ppt-layout`（幻灯片）、`text-layout`（纯文本）——它们已经按中文办公文档的
实际规范（GB/T 9704、层级缩进、一篇只用一套编号）定过，比上游通用规则更贴合。

### 上游步骤 → 本环境

| 上游做法 | 本环境怎么做 |
|---|---|
| `qpdf …`（合并/拆分/旋转） | 用 `code.run_python` 的 pypdf 做：`PdfWriter` 合并、`PdfReader` 按页拆、`page.rotate(90)` 旋转 |
| `pdftoppm …` | 用 `code.run_python` 把页面渲染成图，再肉眼核查 |
| `python scripts/fill_pdf_form*.py` | 本环境不支持填 PDF 表单域；改成本环境能做的：抽文字后在 Word/表格里重做成可填的版本 |
| `python scripts/convert_pdf_to_images.py` | 同「pdftoppm」那行 |
