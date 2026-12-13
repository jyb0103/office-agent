---
name: webapp-testing
title: Web 应用验收测试
description: 开源方法：跑起来看、截图、对照检查的验收流程（Playwright 驱动）
triggers: [web测试, 页面验收, 截图检查, playwright, 前端验收]
category: 文件处理
icon: check
enabled: true
source: anthropics/skills
license: Apache-2.0
badge: 开源
stars: 205651
---

这份技能来自 anthropics/skills（Apache-2.0），讲 Web 产出的验收流程：真的把它跑起来、截图、逐项对照检查，而不是只看代码就宣布完成。下面保留的是方法论（先侦察再动手、常见坑）；上游那套脚本和示例本环境没有带，已经删掉了。

## Web Application Testing

To test local web applications, write native Python Playwright scripts.

**Helper Scripts Available**:
- `上游脚本本环境不附带；对应做法见本技能的「本环境落地」一节` - Manages server lifecycle (supports multiple servers)

**Always run scripts with `--help` first** to see usage. DO NOT read the source until you try running the script first and find that a customized solution is abslutely necessary. These scripts can be very large and thus pollute your context window. They exist to be called directly as black-box scripts rather than ingested into your context window.

## Decision Tree: Choosing Your Approach

```
（本环境不能执行上游脚本；对应做法见本技能的「本环境落地」一节）
```

## Example: Using with_server.py

To start a server, run `--help` first, then use the helper:

**Single server:**
```
（本环境不能执行上游脚本；对应做法见本技能的「本环境落地」一节）
```

**Multiple servers (e.g., backend + frontend):**
```
（本环境不能执行上游脚本；对应做法见本技能的「本环境落地」一节）
```

To create an automation script, include only Playwright logic (servers are managed automatically):
```python
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True) # Always launch chromium in headless mode
    page = browser.new_page()
    page.goto('http://localhost:5173') # Server already running and ready
    page.wait_for_load_state('networkidle') # CRITICAL: Wait for JS to execute
    # ... your automation logic
    browser.close()
```

## Reconnaissance-Then-Action Pattern

1. **Inspect rendered DOM**:
   ```python
   page.screenshot(path='/tmp/inspect.png', full_page=True)
   content = page.content()
   page.locator('button').all()
   ```

2. **Identify selectors** from inspection results

3. **Execute actions** using discovered selectors

## Common Pitfall

❌ **Don't** inspect the DOM before waiting for `networkidle` on dynamic apps
✅ **Do** wait for `page.wait_for_load_state('networkidle')` before inspection

## Best Practices

- Use `sync_playwright()` for synchronous scripts
- Always close the browser when done
- Use descriptive selectors: `text=`, `role=`, CSS selectors, or IDs
- Add appropriate waits: `page.wait_for_selector()` or `page.wait_for_timeout()`


- **examples/** - Examples showing common patterns:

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
