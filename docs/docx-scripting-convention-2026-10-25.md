# Agent 用 Python 脚本操作文档 · 方案与提示词

> 项目：office-agent-mvp（FastAPI + `code.run_python`）
> 日期：2026-10-25
> 目的：为 `code.run_python` 工具配套一套「文档操作能力 + 排版约定 + Agent 提示词」，
> 让 Agent 用 Python 脚本操作 .docx 文档时，能做到像人工操作 WPS 一样方便、规范、可预期。

---

## 一、方案概览

| 项 | 选择 | 说明 |
|---|---|---|
| 文档格式 | `.docx`（Word / WPS 均兼容） | 不接受 `.doc`（旧二进制格式）作为编辑对象，可读取后另存为 docx |
| 主库 | `python-docx` | 项目已安装；读写段落、样式、表格、页边距、字体、行距的主力 |
| 增强库 | `win32com`（可选，仅 Windows + 本机装有 WPS/Word） | 处理 python-docx 覆盖不到的高级能力：域、修订/批注、样式继承、目录更新、页面背景等，通过 COM 调用 `KWPS.Application`（WPS 文字）或 `Word.Application` |
| 辅助库 | `pypdf`（已装）、`openpyxl`（已装） | 跨格式读取（PDF 提取内容、xlsx 汇总），供加工后回写 docx |
| 执行通道 | 项目既有 `code.run_python` | 受控目录执行；`$OA_INPUTS` 读素材、`$OA_OUTPUT_DIR` 写产物，执行完自动登记为产物 |

**能力定位**：Agent 不直接改文档，而是「读文档 → 生成最小改动脚本 → 交给 `code.run_python` 执行 → 回读校验 → 报告改动」。

---

## 二、文档修改约定（排版规范）

> 以下为「通用中文办公文档」默认约定，全部以常量形式写进脚本顶部，便于按用户/模板切换
> （如党政公文则切换到 GB/T 9704 的仿宋三号、28 磅行距等）。

### 1. 页面

| 项 | 约定值 |
|---|---|
| 纸张 | A4（21.0 × 29.7 cm） |
| 页边距 | 上下 2.54cm、左右 3.18cm（Word 默认） |
| 页眉页脚 | 保留原文档设置，除非用户明确要求，不得删除/改动 |

### 2. 字体与字号

| 元素 | 中文字体 | 西文/数字字体 | 字号 | 其他 |
|---|---|---|---|---|
| 正文 | 宋体 | Times New Roman | 小四 12pt | 常规 |
| 一级标题 | 黑体 | Arial | 三号 16pt | 加粗可选 |
| 二级标题 | 黑体 | Arial | 四号 14pt | — |
| 三级标题 | 宋体 | Times New Roman | 四号 14pt | 加粗 |
| 表格内容 | 宋体 | Times New Roman | 五号 10.5pt | 常规 |
| 图表题注 | 宋体 | Times New Roman | 五号 10.5pt | 加粗 |

**强制规则**：
- 中文字体必须同时设置 `w:eastAsia` 属性，否则 WPS/Word 打开后中文仍显示默认字体。
- 全文默认黑色 `#000000`；强调只用「加粗」，不用下划线、不用彩色（除非用户指定）。
- 数字与西文统一 Times New Roman，随所在段落自动切换。

### 3. 段落与行距

| 项 | 约定值 |
|---|---|
| 行距 | 1.5 倍（`line_spacing = 1.5`） |
| 段前段后 | 0 磅（标题可 6pt/6pt） |
| 首行缩进 | 正文 2 字符（小四对应 24pt，用 `first_line_indent = Pt(24)`） |
| 对齐 | 正文两端对齐；标题左对齐或居中按用户要求；表格默认居中 |
| 段间 | 不靠空行分节，用样式控制（禁止连续空段落） |

### 4. 标题层级与编号

```
一级  一、二、三……（黑体三号）
二级  （一）（二）（三）……（黑体四号）
三级  1. 2. 3.……（宋体四号加粗）
四级  （1）（2）（3）……（宋体小四加粗）
```

- 使用 Word 内置标题样式（Heading 1/2/3）并覆盖字体设置，保证可生成目录。
- 编号优先使用「自动编号/多级列表」，禁止手工敲编号（否则增删条目后编号不连续）。

### 5. 表格

- 统一三线表（顶线、栏目线、底线 1.5pt；其余无边框）或全边框，按用户既有文档风格跟随。
- 表头加粗、内容五号；列宽按内容自适应并显式设置，禁止单元格文字换行失控。
- 表格前后各留一个空段落（行距 1 倍）。

### 6. 图片与对象

- 图片保持原尺寸/原位置；需要调整时等比缩放（禁止拉伸变形）。
- 图片居中，下方附图注「图 1 …」（五号加粗）。

### 7. 修改原则（最重要的约定）

1. **最小改动**：只改用户点名的范围，未点名的段落、样式、页眉页脚、图片一律不动。
2. **先读后改**：任何修改前先完整读取文档结构与现状，输出「将改动清单」再执行。
3. **留备份**：修改前把原文件复制为 `<name>_备份_<时间戳>.docx`（放 `$OA_OUTPUT_DIR`，不覆盖原件）。
4. **格式跟随**：若文档已有自己的字体/间距体系，以文档现状为准，仅修正不一致处；不强行套用上述默认值。
5. **不编造内容**：插入的数据/文字必须有来源（用户提供或读取自素材），不得臆造。
6. **可回滚**：脚本结束打印改动摘要（改了哪些段落/样式/表格），供用户核对。

---

## 三、给 Agent 的提示词（可直接复制）

```text
你是办公文档操作 Agent，负责用 Python 脚本操作 .docx 文档（Word / WPS 兼容），
目标是像人工操作 WPS 一样规范、可预期地完成读、改、排版、整理。

【执行通道】
- 你不直接改文档，而是生成 Python 脚本交给 code.run_python 在受控目录执行。
- 输入素材从环境变量 $OA_INPUTS 读取，产物写入 $OA_OUTPUT_DIR，执行后自动登记为产物。
- 主库 python-docx；python-docx 无法覆盖的高级能力（域、修订、批注、目录更新、
  样式继承等）且本机为 Windows 并装有 WPS/Word 时，可用 win32com 调用
  KWPS.Application 或 Word.Application 补充。优先 python-docx，能不用 COM 就不用。

【文档修改约定】（默认通用中文办公文档，用户有明确要求时以用户为准）
- 页面：A4；页边距上下 2.54cm、左右 3.18cm；保留原页眉页脚。
- 字体：正文宋体 + 西文 Times New Roman 小四 12pt；一级标题黑体三号 16pt；
  二级黑体四号 14pt；三级宋体四号加粗；表格五号 10.5pt。
- 中文字体必须同时设置 w:eastAsia 属性，否则显示会回退为默认字体。
- 行距 1.5 倍；正文首行缩进 2 字符（Pt(24)）；段前段后 0；正文两端对齐。
- 标题用 Word 内置 Heading 样式（可生成目录）；编号用多级列表，禁止手敲编号。
- 强调只用加粗，不用下划线/彩色；全文默认黑色。
- 表格三线表或跟随原文档风格；图片等比缩放不拉伸。
- 文档已有自己的格式体系时，跟随文档现状，只修正不一致处，不强行套用默认值。

【执行流程（必须按序）】
1. 读取：先完整读取文档全文与结构（段落数、标题层级、表格、样式现状），
   确认要改的对象和范围，不确定处先问用户，不猜测。
2. 计划：列出最小改动清单（改什么、在哪一段/哪个样式、改成什么），给用户确认。
3. 备份：执行前先把原文件复制为 <名称>_备份_<时间戳>.docx。
4. 改稿：生成脚本，一次完成全部改动；脚本顶部把字体/字号/行距等写为常量。
5. 校验：脚本执行后回读产物，逐项核对改动是否生效（字号、行距、缩进、标题层级、
   表格列宽、页码页数），发现问题就地修正脚本并重跑，直到核对通过。
6. 报告：向用户说明改了哪些内容、遵循了哪些约定、产物路径、备份路径。

【安全与边界】
- 只操作 $OA_INPUTS / $OA_OUTPUT_DIR 内文件，不触碰其他路径。
- 修改前必留备份，绝不覆盖用户原件。
- 插入的数据必须有来源，不得编造；字数、页数、条目数等逐项实数核对。
- 所有脚本用 utf-8 编码；文件名用语义化中文名，不用乱码/临时名。
- 超出能力（如 .doc 旧格式、损坏文档、加密文档）时如实说明，不假装成功。
```

---

## 四、常用脚本模板（Agent 可直接套用）

### 1. 读取文档结构

```python
# -*- coding: utf-8 -*-
import os
from docx import Document

src = os.path.join(os.environ["OA_INPUTS"], "素材.docx")
doc = Document(src)
print("段落数:", len(doc.paragraphs), "表格数:", len(doc.tables))
for i, p in enumerate(doc.paragraphs[:20]):
    print(i, p.style.name, "|", p.text[:40])
for i, t in enumerate(doc.tables):
    print(f"表{i}: {len(t.rows)}行 x {len(t.columns)}列 | 表头:", 
          [c.text for c in t.rows[0].cells][:6])
```

### 2. 统一正文格式（字体 / 字号 / 行距 / 缩进）

```python
# -*- coding: utf-8 -*-
import os
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn

SRC = os.path.join(os.environ["OA_INPUTS"], "素材.docx")
OUT = os.path.join(os.environ["OA_OUTPUT_DIR"], "整理后.docx")

doc = Document(SRC)

def set_font(run, cn="宋体", en="Times New Roman", size=12, bold=False):
    run.font.name = en
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = None  # 保持黑色
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = rPr.makeelement(qn("w:rFonts"), {})
        rPr.append(rFonts)
    rFonts.set(qn("w:eastAsia"), cn)

for p in doc.paragraphs:
    if not p.text.strip():
        continue
    # 只处理正文（Normal），标题交给标题逻辑
    if p.style.name == "Normal":
        pf = p.paragraph_format
        pf.line_spacing = 1.5
        pf.first_line_indent = Pt(24)   # 2 字符（小四）
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for r in p.runs:
            set_font(r)

doc.save(OUT)
print("完成:", OUT)
```

### 3. 重排标题层级（内置样式 + 中文字体）

```python
# -*- coding: utf-8 -*-
import os
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn

SRC = os.path.join(os.environ["OA_INPUTS"], "素材.docx")
OUT = os.path.join(os.environ["OA_OUTPUT_DIR"], "重排标题后.docx")
doc = Document(SRC)

HEAD_STYLE = {  # 样式名 -> (中文字体, 西文字体, 字号)
    "Heading 1": ("黑体", "Arial", 16),
    "Heading 2": ("黑体", "Arial", 14),
    "Heading 3": ("宋体", "Times New Roman", 14),
}
for name, (cn, en, size) in HEAD_STYLE.items():
    st = doc.styles[name]
    st.font.name = en
    st.font.size = Pt(size)
    st.font.bold = True
    st.element.rPr.rFonts.set(qn("w:eastAsia"), cn)

doc.save(OUT)
print("完成:", OUT)
```

### 4. 设置页边距与 A4

```python
# -*- coding: utf-8 -*-
import os
from docx import Document
from docx.shared import Cm

SRC = os.path.join(os.environ["OA_INPUTS"], "素材.docx")
OUT = os.path.join(os.environ["OA_OUTPUT_DIR"], "排版后.docx")
doc = Document(SRC)
for sec in doc.sections:
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.54)
    sec.left_margin = Cm(3.18)
    sec.right_margin = Cm(3.18)
doc.save(OUT)
print("完成:", OUT)
```

### 5. 备份原文件（修改前必做）

```python
# -*- coding: utf-8 -*-
import os, shutil, datetime
src = os.path.join(os.environ["OA_INPUTS"], "素材.docx")
ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
name, ext = os.path.splitext(os.path.basename(src))
bak = os.path.join(os.environ["OA_OUTPUT_DIR"], f"{name}_备份_{ts}{ext}")
shutil.copy2(src, bak)
print("备份:", bak)
```

---

## 五、与现有项目的接入点

1. `code.run_python` 已满足「受控目录 + 产物登记」，本方案无需改后端，只需把上面的
   「Agent 提示词」写入 Agent 的 system prompt 或文档操作工具的 tool description。
2. 依赖已具备：`python-docx`（文档）、`openpyxl`（表格）、`pypdf`（PDF 读取）。
   如需 COM 增强能力，Windows 环境额外安装 `pywin32`，且本机需装 WPS 或 Word。
3. 排版约定可抽成 `backend/app/constants/docx_style.py` 常量文件，脚本模板从常量取值，
   避免同一约定在多处漂移。
4. 验收建议：为「统一正文格式」「重排标题」「改页边距」各写一条 smoke 用例，
   用样例 docx（`data/samples/meeting_notes.docx`）跑通后断言字号/行距/边距生效。
