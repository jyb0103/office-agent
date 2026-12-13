#!/usr/bin/env python
"""从 GitHub 同步开源技能到技能库。

上游是 anthropics/skills（Apache-2.0，每个技能目录自带 LICENSE.txt）——目前
工程化程度最高的办公文档技能集：docx / xlsx / pptx / pdf 四件套，外加写作协作、
内部沟通、品牌规范、主题工厂、前端设计等。

不能直接搬，三个原因：

1. **上游假设 agent 有终端。** 它靠 `python scripts/…`、`qpdf`、`pdftoppm`、
   `soffice` 做校验和转图。本项目沙箱禁 subprocess，这些一行都跑不了——
   落盘前统一改写成本项目的工具（`doc.generate_report` / `code.run_python`）。
2. **上游的 scripts/ 本身就是死代码。** 跑不了还占地方，装进去只会让 agent
   照着找不存在的文件 → 只留 SKILL.md 与参考文档。
3. **上游 frontmatter 全英文。** 补中文标题、触发词、分类、图标、来源角标，
   正文前面加一段中文提要，让 agent 知道它是干什么的。

改写规则与 GitHub 导入通道共用 `app.services.skill_importer.rewrite_commands`，
两边行为一致——从界面上「从 GitHub 导入」拿到的也是改写过的版本。

用法：
    python backend/scripts/sync_open_skills.py            # 同步到 skills_catalog/
    python backend/scripts/sync_open_skills.py --install  # 顺带装进 skills/
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import sys
import tarfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.services.skill_importer import rewrite_commands  # noqa: E402

CATALOG_DIR = ROOT / "backend" / "app" / "skills_catalog"
INSTALL_DIR = ROOT / "backend" / "app" / "skills"
CACHE_DIR = ROOT / "backend" / "scripts" / "_skill_cache"

REPO = "anthropics/skills"
REF = "main"


# ---------------------------------------------------------------------------
# 技能清单
# ---------------------------------------------------------------------------


@dataclass
class SkillSpec:
    """一个要同步的开源技能。"""

    upstream: str
    """上游目录名（anthropics/skills/skills/<upstream>）。"""

    slug: str
    """本地目录名。"""

    title: str
    description: str
    category: str
    icon: str
    triggers: list[str]

    summary: str = ""
    """中文提要，写在正文最前面，让 agent 先知道这技能管什么。"""

    compatibility: str = ""
    """「哪些能用、哪些不能」：上游正文里的工具前提与本环境不一致时必须点破。"""

    drop_sections: list[str] = field(default_factory=list)
    """要整节删掉的上游小节标题（不含 ## 前缀）。

    删的是「工具绑定」的部分：上游 docx-js / pptxgenjs 的 API 细节、
    上游脚本清单、依赖清单。这些在本环境一行都跑不了，留着只会误导 agent
    去写跑不动的代码。删掉的原则由 compatibility 里补回来。
    """

    keep_sections: list[str] = field(default_factory=list)
    """只保留这些小节，其余全删。

    上游有一批小节的散文本身就是围绕那些上游脚本写的——逐句改写命令，
    句子还在，但「XX 脚本会把 Y 合并掉」这种话对我们没有意义，
    改出来是重复的、读不懂的说明。这种小节整节留，比半改半留更干净。
    """

    line_fixes: list[tuple[str, str]] = field(default_factory=list)
    """正文里的定点修正：(正则, 替换)。

    改写器只能把命令本身换掉，句子还在——像「见 gotchas below」「见
    [Converting to Images]」这种指向上游章节的指引，章节删了就变成死链，
    得手工收尾。
    """

    drop_lines: list[str] = field(default_factory=list)
    """整行删掉的正则（讲上游工具细节、删掉就没意义的句子）。"""

    merge_files: list[str] = field(default_factory=list)
    """要合并进正文的资源文件（相对该技能自己的目录）。

    上游有些技能把实质内容放在 `examples/`、`themes/` 里，正文只说
    「去那个目录里读」。我们只发 SKILL.md，那些目录不存在——所以把内容
    并进正文，并把「去那个目录里读」改写成「下面就是模板」。
    """

    landing: str = ""
    """「本环境落地」一节：上游的每个步骤在本项目对应怎么做。"""

    install: bool = False
    """是否默认装上（进运行时提示词）。"""


_COMPAT_PPTX = """
## 先读这一段：哪些能用，哪些不能

这份规范的正则来自 anthropics/skills。它有两部分：一部分是**设计方法**
（配色、版式、QA）——那部分跟工具无关，照做；另一部分是**pptxgenjs 的 API 细节**
和「解包改 XML 再打包」的工作流——本环境走不了，已经删掉了。

本项目做 PPT 的实际情况：

| 能力 | 本环境怎么做 |
|---|---|
| 生成 | `doc.generate_report(format="pptx")`，或 `code.run_python` + `pptx_utils.write_deck` |
| 读取 | 只能取文字（`<a:t>`），按 `<p:sp>` 分组；图片、表格、SmartArt 不解析，读不到就说读不到 |
| 改现有 PPT | 能力有限：上游那套「解包 → 改 `slideN.xml` → 打包」本环境不提供 |

**为什么不用 python-pptx**：本机离线装不上，生成端直接写 OOXML。所以
「用 python-pptx 复制幻灯片」「`text_frame.text = …` 会压掉格式」这类经验
在本项目用不上；`pptx_utils` 只支持「标题 + 要点」这一种最稳的版式——
版式越花，PowerPoint 报「需要修复」的概率越高。

下面这些是**跟工具无关的设计原则**，照做：

- **画布尺寸先定好再放东西。** 坐标超出边界不会被裁掉，只会做出一个
  「不在页面上」的元素。
- **列表不要手打 `•`。** 用列表样式，否则会渲染出两个项目符号。
- **文字框自带内边距**，文字要跟图形、线条、图标对齐时把内边距归零。
- **图表保持原生**，别退化成贴一张图片；原生图表默认很素，要自己给标题、
  数据标签和配色。
- **演讲者备注放备注区**，不要塞进页面上的文本框。
- **结构操作先做，内容后改。** 加页、删页、排序都在改内容之前做完。
- **复制的页仍然引用源页的图表与嵌入对象**，改一个会连带另一个。

版式细节（字号、层级、编号、配色）以本项目的 `ppt-layout` 技能为准。
""".strip()



_COMPAT_DOCX = """
## 先读这一段：哪些能用，哪些不能

这份规范的正则来自 anthropics/skills。它有两部分：一部分是**Word 本身的规矩**
（标题样式、目录域、修订与批注的 OOXML 结构）——那部分跟用什么库无关，照做；
另一部分是**docx-js 的 API 细节**和「解包改 XML 再打包」的工作流——本环境
走不了，已经删掉了。

本项目做 Word 的实际情况：

| 能力 | 本环境怎么做 |
|---|---|
| 生成 | `doc.generate_report(format="docx")`，或 `code.run_python` + `docx_utils`（包 python-docx，字号字体行距取自 `doc_lexicon`） |
| 改现有文档 | `code.run_python` 里用 python-docx 的对象模型直接读写，不需要解包 |
| 版式规范 | 以 `doc-layout` 技能为准（中文办公文档的层级、编号、缩进已定过） |

下面这些是**跟工具无关的原则**，照做：

- **每一级标题都要用内置标题样式**（`Heading 1/2/3`），目录域只认内置样式；
  自定义样式的标题不进目录。
- **表格不要拿来当分隔线**，用段落下边框。
- **换行用独立的段落，不要用 `\n`。**
- **表格列宽要显式给**：既给列宽，也给每个单元格的宽度，两者都要给。
- **Word 把一句话拆进很多 `<w:r>` run**（修订标记、拼写检查标记都占 run），
  所以「看得见的词」在 XML 里常常不是一段连续字符串——做全文检索前，
  先把相邻同样式的 run 合并。
- **修订（tracked changes）**：改动必须被 `<w:ins>` / `<w:del>` 包住，
  否则接受修订之后就看不出改过。`<w:del>` 里的文本元素是 `<w:delText>`，
  不是 `<w:t>`。删掉段落标记（`<w:pPr><w:rPr><w:del …/></w:rPr></w:pPr>`）
  的含义是「跟下一段合并」；要直接删掉一个段落，等于这个再加给每个 run 包
  `<w:del>`。`<w:del/>` 必须排在 rPr 其他子元素前面——顺序是 schema 强制的。
  删掉的段落标记被接受后，空段落会残留，编号列表里看起来像一个空项目符号，
  那是视图的产物，不是文档的缺陷。
- **批注**要写六个互相引用的文件（`comments.xml`、`commentsExtended.xml`、
  `commentsIds.xml`、`commentsExtensible.xml`，加上关系与内容类型），还要在正文里
  插 `<w:commentRangeStart>` / `<w:commentRangeEnd>` / `<w:commentReference>`
  三种标记，否则批注存在但不显示。本环境不支持往 docx 写批注，
  改成本环境能做的：批注意图写进正文，或单独出一份「修订说明」。

版式细节（字号、层级、编号）以本项目的 `doc-layout` 技能为准。
""".strip()



_SHARED_LANDING = """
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
""".strip()


SKILL_MAP: dict[str, SkillSpec] = {
    # 已下线的开源技能：同步时跳过，技能库里不再保留。
    #
    # docx / xlsx / pptx 讲的是 Word / Excel / PPT 的版式与工程规范，和本项目自研的
    # doc-layout / sheet-layout / ppt-layout 是同一件事；上游自己在「本环境落地」里
    # 也写着「版式细节以本项目自己的布局技能为准」。它们真正独有的那几条工具无关原则
    # （结果写成公式而不是死数、反 AI 味版式与三道成稿自检、交付前看渲染图）早已并进
    # 对应的自研技能，留在技能库里只会让同一件事出现两条规范。
    # frontend-design 与 ui-ux-pro-max 同为界面设计方法，保留更全的后者。
    # 需要恢复时把对应条目从 RETIRED 里拿掉再跑一次同步。
    "docx": SkillSpec(
        upstream="docx",
        slug="docx",
        title="Word 文档工程规范",
        description="开源规范：Word 文档的目录域、页眉页脚、修订批注、样式复用与成稿自检",
        category="办公文档",
        icon="doc",
        triggers=["word", "docx", "word文档", "目录域", "页眉页脚", "批注", "修订"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），是 Word 文档生成里工程化"
            "程度最高的一套规范：怎么用样式而不是硬编码、怎么插目录域和页码、怎么留"
            "修订与批注、怎么在交付前自检。下面保留它的原始正文，本项目怎么落地见"
            "最后一节。"
        ),
        compatibility=_COMPAT_DOCX,
        keep_sections=["Verify the output"],
        drop_lines=[
            r"^`?pdftoppm`? zero-pads page numbers",
        ],
        landing="""
### 上游步骤 → 本环境

| 上游做法 | 本环境怎么做 |
|---|---|
| `python scripts/office/validate.py out.docx` | 调 `doc.generate_report` 出稿后，按 `doc-qc` 技能逐项自检（标题层级、表格、占位符、数字一致、格式规范） |
| `python scripts/office/soffice.py … --convert-to pdf` | 用 `doc.generate_report` 的 `format=pdf` 出 PDF 版 |
| `pdftoppm …` | 用 `code.run_python` 把 PDF 转成图，再肉眼核查排版 |
| `python scripts/comment.py`（写批注） | 本环境不支持往 docx 写批注；批注意图写进正文，或单独出一份「修订说明」 |
| `python scripts/merge_runs.py`（合并碎片 run） | 用 `code.run_python` 的 python-docx 直接读写，不需要手工解包 OOXML |
""".strip(),
    ),
    "xlsx": SkillSpec(
        upstream="xlsx",
        slug="xlsx",
        title="Excel 表格工程规范",
        description="开源规范：公式而非硬编码结果、单元格样式约定、假设可追溯、交付前重算校验",
        category="表格数据",
        icon="sheet",
        triggers=["excel", "xlsx", "表格公式", "公式重算", "单元格格式", "数据表"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），讲的是「能交付给老板改的"
            "表格」该怎么写：计算结果必须写成真公式而不是 Python 算好的死数、每个"
            "假设单独占一格、每个公式自己带 number_format、硬编码的输入要用蓝色字"
            "标出来。下面是它的原始正文，本环境怎么落地见最后一节。"
        ),
        line_fixes=[
            (
                r"\s*·\s*LibreOffice \(`soffice`[^)]*\)",
                "",
            ),
        ],
        landing="""
### 上游步骤 → 本环境

| 上游做法 | 本环境怎么做 |
|---|---|
| `python scripts/recalc.py output.xlsx`（重算缓存值） | 本环境没有 LibreOffice 可重算；用 `code.run_python` 的 openpyxl 写公式，**交付前自己核对每个公式的取值**（openpyxl 写的公式没有缓存值，别人打开前是空的） |
| `data_only=True` 读取 | 同一条铁律在 openpyxl 上依然成立：`data_only=True` 读到的是缓存值且**没有公式**，用它保存会把公式永久替换成字面值 |
| `openpyxl` 读写 | 同样用 `code.run_python`；表格样式与口径常量在 `sheet_lexicon` |
| 格式与命名 | 表格的表结构、列规范、数字格式、公式与命名以 `sheet-layout` 技能为准 |
""".strip(),
    ),
    "pptx": SkillSpec(
        upstream="pptx",
        slug="pptx",
        title="PPT 幻灯片工程规范",
        description="开源规范：反 AI 味版式、配色权重、安全字体、模板槽位处理、三道成稿自检",
        category="办公文档",
        icon="ppt",
        triggers=["ppt", "pptx", "幻灯片", "演示文稿", "幻灯片排版", "配色"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），是治「AI 味 PPT」最狠的一"
            "套规则：标题下不画装饰横线、配色要有主次权重、只用跨机器不出框的安全"
            "字体、模板槽位要整组删、交付前必须过内容/结构/视觉三道自检。下面是它的"
            "原始正文，本环境怎么落地见最后一节。"
        ),
        compatibility=_COMPAT_PPTX,
        keep_sections=[
            "Deck content and flow",
            "Design Ideas",
            "QA (Required)",
        ],
        line_fixes=[
            (
                r"Write a `pptxgenjs` script — see gotchas below — and build it as a "
                r"\[structured deck\]\(#structured-decks\) unless the user asks for a quick throwaway",
                "用 python-pptx 写；内容与结构搭法见「Deck content and flow」",
            ),
            (
                r"unpack → edit `ppt/slides/slideN\.xml` → zip",
                "用 python-pptx 直接打开改",
            ),
            (
                r"\(see \[Converting to Images\]\(#converting-to-images\)\)",
                "（转图办法见「本环境落地」）",
            ),
        ],
        landing="""
### 上游步骤 → 本环境

| 上游做法 | 本环境怎么做 |
|---|---|
| `python scripts/office/validate.py output.pptx` | 用 `code.run_python` 的 python-pptx 打开成品做结构自检，再按 `ppt-layout` 技能逐项核对层级与字号 |
| `python scripts/slide_text.py output.pptx`（抽文字） | 用 `code.run_python` 遍历 shape 的 text_frame，把每页文字抽出来扫占位符（`xxx`、`lorem`、`TODO`、`[insert`） |
| `python scripts/office/soffice.py … --convert-to pdf` + `pdftoppm` | 用 `code.run_python` 的 python-pptx 逐页导出 PNG（每页一个），再肉眼核查每一页 |
| `python scripts/add_slide.py` / `clean.py` | 用 python-pptx 的 `slides.add_slide()` 与删除 API 完成；删完记得清掉该页的 `<p:timing>` 动画节点，否则 PowerPoint 会提示修复 |
""".strip(),
    ),
    "pdf": SkillSpec(
        upstream="pdf",
        slug="pdf",
        title="PDF 处理工程规范",
        description="开源规范：PDF 合并拆分、表单填充、OCR、抽取与校验的做法与坑",
        category="文件处理",
        icon="pdf",
        triggers=["pdf", "合并pdf", "拆分pdf", "pdf表单", "ocr", "pdf提取"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），讲 PDF 的合并、拆分、页面"
            "操作、表单填充与 OCR 扫描件转可搜索文本的具体做法和坑。下面是它的原始"
            "正文，本环境怎么落地见最后一节。"
        ),
        landing="""
### 上游步骤 → 本环境

| 上游做法 | 本环境怎么做 |
|---|---|
| `qpdf …`（合并/拆分/旋转） | 用 `code.run_python` 的 pypdf 做：`PdfWriter` 合并、`PdfReader` 按页拆、`page.rotate(90)` 旋转 |
| `pdftoppm …` | 用 `code.run_python` 把页面渲染成图，再肉眼核查 |
| `python scripts/fill_pdf_form*.py` | 本环境不支持填 PDF 表单域；改成本环境能做的：抽文字后在 Word/表格里重做成可填的版本 |
| `python scripts/convert_pdf_to_images.py` | 同「pdftoppm」那行 |
""".strip(),
    ),
    "doc-coauthoring": SkillSpec(
        upstream="doc-coauthoring",
        slug="doc-coauthoring",
        title="文档协作撰写流程",
        description="开源方法：结构化文档的共创流程——先摸清读者、再搭骨架、再逐段打磨",
        category="内容写作",
        icon="pen",
        triggers=["共创", "协作撰写", "写方案", "技术规格", "提案", "决策文档"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），讲的是「人和 AI 一起写"
            "一份正式文档」的流程：先问清读者是谁、搭骨架、逐段补内容、最后用读者"
            "视角验收。它不依赖任何脚本，可以直接用。"
        ),
        install=True,
    ),
    "internal-comms": SkillSpec(
        upstream="internal-comms",
        slug="internal-comms",
        title="内部沟通模板集",
        description="开源模板：公告、FAQ、领导简报、项目状态更新、内部沟通的写法与配比",
        category="会议协作",
        icon="chat",
        triggers=["公告", "faq", "领导简报", "状态更新", "内部沟通", "通知"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），给的是内部沟通的几类成"
            "品模板（公告、FAQ、领导简报、项目状态更新）和它们的写法要求——比如领"
            "导简报要把「发生了什么、对我们有什么影响、需要对方做什么」写清楚。它"
            "不依赖任何脚本，可以直接用。"
        ),
        install=True,
        merge_files=[
            "examples/3p-updates.md",
            "examples/company-newsletter.md",
            "examples/faq-answers.md",
            "examples/general-comms.md",
        ],
        line_fixes=[
            (
                r"Load the appropriate guideline file from the `examples/` directory:",
                "下面就是对应的模板（已按类型分好）：",
            ),
            (
                r"\s*- `examples/[a-z0-9-]+\.md` - [^\n]+",
                "",
            ),
        ],
    ),
    "theme-factory": SkillSpec(
        upstream="theme-factory",
        slug="theme-factory",
        title="主题工厂：批量产出一致主题",
        description="开源方法：给一组产出物做统一配色/字号/间距主题，并保证跨产物一致",
        category="内容写作",
        icon="palette",
        triggers=["主题", "theme", "统一风格", "配色方案", "批量生成"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），讲怎么为一批产出物定义"
            "一套统一主题（配色、字号阶梯、间距、图形语言），并保证它们看起来出自"
            "同一套系统。下面附了 10 套现成主题的配色与字体搭配，可以直接挑一套用。"
        ),
        merge_files=[
            "themes/ocean-depths.md",
            "themes/sunset-boulevard.md",
            "themes/forest-canopy.md",
            "themes/modern-minimalist.md",
            "themes/golden-hour.md",
            "themes/arctic-frost.md",
            "themes/desert-rose.md",
            "themes/tech-innovation.md",
            "themes/botanical-garden.md",
            "themes/midnight-galaxy.md",
        ],
        line_fixes=[
            (
                r"Display the `theme-showcase\.pdf` file to allow users to see all available themes visually\. Do not make any modifications to it; simply show the file for viewing\.",
                "把下面 10 套主题的配色和适用场合列给用户挑（不要让用户凭空想象风格）。",
            ),
            (
                r"Read the corresponding theme file from the `themes/` directory",
                "取用户选中那套的配色与字体（见下）",
            ),
            (
                r"each showcased in `theme-showcase\.pdf`",
                "",
            ),
        ],
    ),
    "frontend-design": SkillSpec(
        upstream="frontend-design",
        slug="frontend-design",
        title="前端界面设计方法",
        description="开源方法：生成有辨识度的界面——排版层级、配色、留白、避免模板感",
        category="内容写作",
        icon="layout",
        triggers=["界面设计", "前端设计", "ui设计", "网页设计", "界面风格"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），讲怎么生成不像模板套出来"
            "的界面：先用排版层级建立视觉重心，配色克制，强调对比与留白，避免"
            "「渐变堆料」的廉价感。不依赖脚本，可以直接用。"
        ),
    ),
    "webapp-testing": SkillSpec(
        upstream="webapp-testing",
        slug="webapp-testing",
        title="Web 应用验收测试",
        description="开源方法：跑起来看、截图、对照检查的验收流程（Playwright 驱动）",
        category="文件处理",
        icon="check",
        triggers=["web测试", "页面验收", "截图检查", "playwright", "前端验收"],
        summary=(
            "这份技能来自 anthropics/skills（Apache-2.0），讲 Web 产出的验收流程："
            "真的把它跑起来、截图、逐项对照检查，而不是只看代码就宣布完成。"
            "下面保留的是方法论（先侦察再动手、常见坑）；上游那套脚本和示例本环境"
            "没有带，已经删掉了。"
        ),
        drop_lines=[
            r"^- \*\*Use bundled scripts as black boxes\*\*",
            r"^- `examples/",
            r"^  - `",
            r"^## Reference Files",
        ],
    ),
}


RETIRED: frozenset[str] = frozenset({"docx", "xlsx", "pptx", "frontend-design"})


# ---------------------------------------------------------------------------
# 下载与解析
# ---------------------------------------------------------------------------


def download_repo() -> Path:
    """拉取上游仓库快照，返回解包后的根目录。"""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"{REPO.replace('/', '_')}-{REF}.tar.gz"
    if not cache.exists():
        url = f"https://codeload.github.com/{REPO}/tar.gz/refs/heads/{REF}"
        request = urllib.request.Request(
            url, headers={"User-Agent": "office-agent-sync-open-skills"}
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            cache.write_bytes(response.read())
    target = CACHE_DIR / f"{REPO.replace('/', '_')}-{REF}"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(cache, mode="r:gz") as archive:
        archive.extractall(target, filter="data")
    roots = [item for item in target.iterdir() if item.is_dir()]
    if not roots:
        raise RuntimeError("上游仓库解包后是空的")
    return roots[0]


def read_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """拆出 YAML frontmatter 和正文。"""
    if not raw.startswith("---"):
        return {}, raw
    parts = raw.split("---", 2)
    if len(parts) < 3:
        return {}, raw
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip()
    return meta, parts[2].strip()


def build_frontmatter(spec: SkillSpec) -> str:
    triggers = ", ".join(spec.triggers)
    return (
        "---\n"
        f"name: {spec.slug}\n"
        f"title: {spec.title}\n"
        f"description: {spec.description}\n"
        f"triggers: [{triggers}]\n"
        f"category: {spec.category}\n"
        f"icon: {spec.icon}\n"
        f"badge: 开源\n"
        "enabled: true\n"
        "source: anthropics/skills\n"
        "license: Apache-2.0\n"
        "---\n"
    )


def drop_sections(text: str, titles: list[str]) -> str:
    """删掉指定的上游小节（连标题带正文）。

    按二级标题切段，匹配到的整段丢掉。匹配用「标题文字完全相同」，
    避免误伤同名开头的小节。
    """
    if not titles:
        return text
    wanted = {t.strip().lower() for t in titles}
    parts = re.split(r"(?m)^(## .*)$", text)
    kept = [parts[0]]
    for index in range(1, len(parts), 2):
        title = parts[index].strip()
        body = parts[index + 1]
        if title.lstrip("# ").strip().lower() in wanted:
            continue
        kept.extend([title, body])
    return "".join(kept)


def keep_only_sections(text: str, titles: list[str]) -> str:
    """只保留指定的小节，其余整节删掉（连同它们的正文）。"""
    if not titles:
        return text
    wanted = {t.strip().lower() for t in titles}
    parts = re.split(r"(?m)^(## .*)$", text)
    kept = [parts[0]]
    for index in range(1, len(parts), 2):
        title = parts[index].strip()
        body = parts[index + 1]
        if title.lstrip("# ").strip().lower() in wanted:
            kept.extend([title, body])
    return "".join(kept)


def apply_line_fixes(text: str, fixes: list[tuple[str, str]]) -> str:
    """按 (正则, 替换) 定点修正正文。"""
    for pattern, replacement in fixes:
        text = re.sub(pattern, replacement, text)
    return text


def drop_matching_lines(text: str, patterns: list[str]) -> str:
    """删掉命中任一正则的整行。"""
    if not patterns:
        return text
    compiled = [re.compile(p) for p in patterns]
    kept = [
        line
        for line in text.splitlines()
        if not any(c.search(line) for c in compiled)
    ]
    return "\n".join(kept)


def merge_resources(base: Path, spec: SkillSpec) -> str:
    """把上游放在 examples/、themes/ 里的实质内容并进正文。"""
    chunks: list[str] = []
    for rel in spec.merge_files:
        path = base / rel
        if not path.exists():
            continue
        body = path.read_text(encoding="utf-8", errors="replace").strip()
        if not body:
            continue
        body = rewrite_commands(body)
        chunks.append(f"### {Path(rel).stem}\n\n{body}")
    return "\n\n".join(chunks)


def build_skill(base: Path, spec: SkillSpec) -> str:
    """一个技能的上游目录 → 落盘的 SKILL.md 正文。"""
    raw = (base / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    _, body = read_frontmatter(raw)
    rewritten = rewrite_commands(body)
    # 改写过说明上游有跑不通的命令 → 才需要补「本环境落地」。
    # 纯方法论技能（写作协作、内部沟通那些）一句命令都没有，
    # 给它们塞一张工具对照表纯属噪音。
    needs_tooling = rewritten != body
    # 砍掉工具绑定的小节（上游 npm 包的 API 细节、脚本清单、依赖清单）。
    rewritten = keep_only_sections(rewritten, spec.keep_sections)
    rewritten = drop_sections(rewritten, spec.drop_sections)
    rewritten = drop_matching_lines(rewritten, spec.drop_lines)
    rewritten = apply_line_fixes(rewritten, spec.line_fixes)
    # 上游正文的标题与本项目的层级约定对齐：一级用「##」。
    rewritten = re.sub(r"(?m)^#\s+", "## ", rewritten)

    parts: list[str] = []
    if spec.summary:
        parts.append(spec.summary)
    if spec.compatibility:
        parts.append(spec.compatibility)
    parts.append(rewritten)
    resources = merge_resources(base, spec)
    if resources:
        parts.append(resources)
    if needs_tooling:
        parts.append(_SHARED_LANDING)
    if spec.landing:
        parts.append(spec.landing)
    return "\n\n".join(parts).strip() + "\n"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description="同步开源技能到技能库")
    parser.add_argument(
        "--install",
        action="store_true",
        help="同时把标了 install 的技能装进 skills/（进运行时提示词）",
    )
    args = parser.parse_args()

    print(f"拉取 {REPO}@{REF} …")
    root = download_repo()
    upstream_base = root / "skills"
    if not upstream_base.exists():
        print(f"上游结构不对：{upstream_base} 不存在", file=sys.stderr)
        return 1

    CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    for spec in SKILL_MAP.values():
        if spec.slug in RETIRED:
            print(f"  跳过 {spec.slug}：已下线（自研技能已覆盖，见 RETIRED 注释）")
            continue
        base = upstream_base / spec.upstream
        if not (base / "SKILL.md").exists():
            print(f"  跳过 {spec.upstream}：上游没有这个技能")
            continue
        body = build_skill(base, spec)
        target = CATALOG_DIR / spec.slug
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        (target / "SKILL.md").write_text(
            build_frontmatter(spec) + "\n" + body, encoding="utf-8"
        )
        print(f"  ✓ {spec.slug:<20} {len(body):>6} B")
        if args.install and spec.install:
            dst = INSTALL_DIR / spec.slug
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(target, dst)
            installed.append(spec.slug)

    if installed:
        print(f"已装上：{'、'.join(installed)}")
    print(f"技能库现有 {len(list(CATALOG_DIR.glob('*/SKILL.md')))} 个技能")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
