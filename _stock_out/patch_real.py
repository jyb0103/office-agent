# -*- coding: utf-8 -*-
"""把展示页内嵌的 5 段演示视频换成「真实使用本项目录制」的画面。

- docs / knowledge / audit / flow  -> 本轮用 Playwright 在 https://127.0.0.1:8000 实录的界面片段
- video -> 保留原有项目渲染成片《太阳为什么东升西落》（GLM 余额不足，本轮无法重跑模型生成新片）
- hero  -> 保留原有（页面未引用）
文案与 welcome-i18n.js 本轮不改，只替换 MEDIA 里的视频。

产出：
  - _stock_out/welcome.real.html          替换后的展示页（待用户确认后再覆盖 frontend/public/welcome.html）
  - <chat>/展示页-真实录屏-预览.html        独立可打开的预览（内联 i18n 字典）
"""
import base64
import json
import os
import re
import sys

ROOT = r"C:\Users\Lenovo\office-agent"
SRC_HTML = os.path.join(ROOT, "frontend", "public", "welcome.html")
SRC_I18N = os.path.join(ROOT, "frontend", "public", "welcome-i18n.js")
OUT = os.path.join(ROOT, "_stock_out")
REC = os.path.join(OUT, "rec")
ORIG = os.path.join(OUT, "orig")
PREVIEW = r"C:\Users\Lenovo\Doubao\chats\2026-12-16\new-chat\展示页-真实录屏-预览.html"

html = open(SRC_HTML, encoding="utf-8").read()

m = re.search(r"  var MEDIA = \{.*?\};\n", html, re.S)
assert m, "MEDIA block not found"
old_block = m.group(0)

media_files = {
    "docs": os.path.join(REC, "clip_docs.mp4"),
    "video": os.path.join(ORIG, "video.mp4"),
    "knowledge": os.path.join(REC, "clip_knowledge.mp4"),
    "audit": os.path.join(REC, "clip_audit.mp4"),
    "hero": os.path.join(ORIG, "hero.mp4"),
    "flow": os.path.join(REC, "clip_flow.mp4"),
}
media_obj = {}
for k, p in media_files.items():
    raw = open(p, "rb").read()
    media_obj[k] = "data:video/mp4;base64," + base64.b64encode(raw).decode("ascii")
    print(f"  media {k:9s}: {len(raw):>10,} bytes  <- {os.path.basename(p)}")

media_line = "  var MEDIA = " + json.dumps(media_obj, ensure_ascii=False, separators=(",", ":")) + ";\n"
new_html = html[:m.start()] + media_line + html[m.end():]
print("old html len", len(html), "-> new", len(new_html))

# 确认除 MEDIA 外正文原样
assert new_html[:m.start()] == html[:m.start()]
assert new_html[m.start() + len(media_line):] == html[m.end():]

open(os.path.join(OUT, "welcome.real.html"), "w", encoding="utf-8").write(new_html)

# 独立预览：内联原版中英字典
js = open(SRC_I18N, encoding="utf-8").read()
tag = '<script src="/welcome-i18n.js"></script>'
assert new_html.count(tag) == 1, "welcome-i18n script tag not found"
preview = new_html.replace(tag, "<script>\n" + js + "\n</script>")
os.makedirs(os.path.dirname(PREVIEW), exist_ok=True)
open(PREVIEW, "w", encoding="utf-8").write(preview)
print("preview:", PREVIEW, f"{len(preview):,} chars")