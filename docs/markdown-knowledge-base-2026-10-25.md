# Markdown 处理知识库（.md）

> 项目：office-agent-mvp ｜ 对应工具库：`backend/app/services/text_utils.py`
> 依赖：标准库 + `python-docx`（导出 Word 时需要）。

---

## 〇、能力边界

| 能做 | 做法 |
|---|---|
| 读文件（UTF-8 / GBK / UTF-16 自动识别）、统一换行 | `read_text` |
| 看结构：标题层级、跳级 | `heading_tree` |
| 规范化：标题空格、表格补分隔行、空行收拢 | `normalize_markdown` |
| 生成对齐的 Markdown 表格 | `md_table` |
| 按章节切分 | `split_by_heading` |
| 排成 Word（标题/列表/表格/加粗） | `md_to_docx` |
| 排成 PDF | `pdf_utils.render_markdown_pdf` |

| 不能做 | 说明 |
|---|---|
| 完整 CommonMark（脚注、定义列表、HTML 块、嵌套引用） | 只识别常见写法；其余按正文原样保留，不假装渲染 |
| 双向无损转换（md ↔ docx） | docx 的样式信息带不回 md；转换后需人工看一眼 |
| 图片/链接资源打包 | 只保留文本语法，不下载、不嵌入图片 |

---

## 一、识别与规范化（动手前必做）

```python
from text_utils import *

doc = read_text(path)          # -> {file, encoding, text, chars, lines}
tree = heading_tree(doc["text"])
print(doc["encoding"], [ (t["level"], t["text"], t["skipped"]) for t in tree ])

fixed = normalize_markdown(doc["text"])   # -> {text, fixed_headings, fixed_tables, chars}
```

`normalize_markdown` 只改三类问题，不改内容：
1. `#标题` → `# 标题`（缺空格，很多渲染器不认）；
2. 表格缺分隔行 → 自动补 `| --- | --- |`；
3. 连续 3 个以上空行 → 收成 1 个空行（Markdown 里多余空行不影响渲染，但会让人以为内容丢了）。

标题跳级（h1 → h3）不自动改（会改变文档语义），只在 `heading_tree` 里标 `skipped=True` 提醒。

---

## 二、场景库

| 需求 | 做法 |
|---|---|
| 把会议记录整理成结构化周报 | 读 → `heading_tree` → 按「本周完成/问题/下周计划」重写，用 `md_table` 出进度表 |
| Markdown 转 Word 交付 | `md_to_docx(text, out, title=...)`，再用 `docx_utils` 套版式 |
| Markdown 转 PDF | `render_markdown_pdf(text, out)` |
| 修一份别人写的 README 格式 | `normalize_markdown` → 回写（先 backup） |
| 只改某一章 | `split_by_heading(text, level=1)` → 改目标章 → 拼接 |
| 生成进度表 | `md_table([["A","80%"]], headers=["项目","进度"])`，中文自动按 2 宽对齐 |
| 检查文档结构 | `heading_tree`，报「共 N 级标题，第 X 行跳级」 |

---

## 三、函数表

```python
read_text(path, encoding=None)        # -> {file, encoding, text, chars, lines}
write_text(path, text, encoding="utf-8")   # 统一 LF，返回 {out, chars, lines}
heading_tree(text)                    # -> [{line, level, text, skipped}]
normalize_markdown(text)              # -> {text, fixed_headings, fixed_tables, chars}
md_table(rows, headers=None)          # -> 对齐的 markdown 表格字符串
split_by_heading(text, level=1)       # -> [{title, content}]
md_to_docx(md_text, out_path, title="", page_preset="default")
txt_stats(text) / txt_wrap(text, width=40)   # txt 用（同库）
```

`md_to_docx` 支持的语法：`#`~`####` 标题、`-`/`*` 无序列表、`1.` 有序列表、`|` 表格（第一行表头）、`**加粗**`、空行分段。
其余（图片、引用块、代码围栏）按正文段落写入 —— 代码块里的缩进会保留为普通段落。

---

## 四、Agent 提示词

```text
处理 Markdown 时遵守：
1. 先 read_text 确认编码；若返回 gb18030 说明这份来自 Windows 老工具，回写时沿用该编码或明确告知改成 UTF-8。
2. 先 heading_tree 看结构并报告标题层级；标题跳级只在结论里指出，不擅自改层级。
3. 只修结构性问题用 normalize_markdown（缺空格、缺表格分隔行、空行过多），并在结论里报修了几处。
4. 需要交付 Word 用 md_to_docx（或直接 doc.generate_report），不要手写 python-docx 循环。
5. 生成表格用 md_table，保证列对齐、分隔行合法；不要用制表符拼表。
6. 改写既有 md 先 backup，只动用户点名的章节（split_by_heading 定位），不要全文重写。
```

---

## 五、常见坑

1. **BOM 导致的「\ufeff」**：`read_text` 已剥离；自己读文件时要 `encoding="utf-8-sig"`。
2. **GBK 文件用 utf-8 读成乱码**：编码探测顺序 utf-8 → gb18030，读不到就 `errors="replace"` 并报告 encoding。
3. **CRLF 混 CR**：统一转 `\n` 再处理，否则按行切分会把两行算成一行。
4. **表格分隔行不是 `---`**：`|---|:--:|` 合法但容易写错列数；用 `md_table` 生成。
5. **标题里带 `#`**：`# C# 入门` 会被解析为标题「C# 入门」，这是正确的；正文行首 `#` 要加空格才安全。
6. **代码块里的 `#`**：`heading_tree` 会跳过围栏代码块，别自己 grep 井号。
7. **md → docx 标题变正文**：必须用 `document.add_heading`，别用加粗+大字号的普通段落假装标题（导航窗格会空）。
8. **转 PDF 后中文丢**：交给 `render_markdown_pdf`（内置 STSong-Light），不要自己写 reportlab。
9. **文件末尾没有换行**：`write_text` 会补；diff 工具才不会报「\ No newline」。

---

## 六、校验清单

- [ ] 编码与换行统一（无 `\r`、无 `\ufeff`）
- [ ] 标题层级连续，表格分隔行列数匹配
- [ ] 表格在渲染器里能正常显示（分隔行存在）
- [ ] 转出的 docx 标题在导航窗格里可见，表格是真正的 Word 表格
- [ ] 原有内容未丢失（字符数差异能解释）
- [ ] 结论写清：改了哪些章节、修了几处格式、产物路径
