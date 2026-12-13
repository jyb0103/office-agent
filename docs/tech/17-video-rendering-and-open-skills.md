# 17 · 视频制作能力与开源技能接入

> 这一轮解决两件事：**把视频制作从「只能剪」变成「能从代码生成」**，
> 以及**让技能可以从 GitHub 直接拉**。
>
> 事实来源以代码为准：
> - 渲染运行时：`backend/media_runtime/`（详见该目录的 README）
> - 渲染服务：`backend/app/services/media_render.py`
> - 渲染工具：`backend/app/tools/builtin/video.py`
> - 技能同步：`backend/scripts/sync_remotion_skills.py`（视频）、`backend/scripts/sync_open_skills.py`（办公文档）
> - GitHub 导入与审查：`backend/app/services/skill_importer.py`
> - 接口：`POST /api/v1/skills/github`

---

## 1. 为什么接 Remotion

原来的视频能力只有两个工具：`media.edit_video`（ffmpeg 裁剪/调色/加水印）和
`media.auto_edit_video`（按静音自动粗剪）。能做的是「处理已有视频」，
做不了「生成视频」——没有动效、没有字幕条、没有图表动画、没有转场。

[Remotion](https://www.remotion.dev/) 用 React 写视频，正好补这一块：

- 官方维护 **Agent Skills**（`remotion-dev/skills`，6.9k star）与
  **agent-plugin**（给 Claude Code / Codex / Cursor / Kimi Code 用的便携插件）；
- `remotion-render` 能导出 **OpenTimelineIO** 时间线，片子能在达芬奇 / Premiere 里继续剪；
- `remotion-markup` 覆盖 30 多项：转场、编排、字幕高亮、音频可视化、
  Lottie、3D、HTML-in-Canvas、视频抠像、动作模糊、漏光、噪点。

### 实测（本机，2026-12-06）

| 环节 | 耗时 / 体积 |
| --- | --- |
| `npm install`（242 包） | 4 分钟 / 799MB |
| 预装 headless Chromium | 131MB / 24 秒 |
| bundle 打包（webpack + TSX） | 7 秒 |
| 渲染 150 帧 1080p | 约 45 秒 |

中文渲染正常（`Noto Sans CJK` 走系统字体，headless shell 自带）。

---

## 2. 架构：Python 调 Node

Remotion 是 Node + React 栈，本项目后端是 Python。桥接方式：

```
agent ──media.render_video(files=[…])──▶ backend/app/tools/builtin/video.py
                                              │
                                              ▼
                              backend/app/services/media_render.py
                                   写临时项目 → 起 node render.mjs → 拿回 mp4
                                              │
                                              ▼
                                    backend/media_runtime/render.mjs
                                   bundle → getCompositions → renderMedia
```

### 关键取舍

**为什么不让 agent 自己在沙箱里跑 `npx`**
`code.run_python` 的沙箱**明确禁用了 `subprocess`**（`backend/app/tools/builtin/code.py`
的 `_BLOCKED_NAMES` 里列了 `subprocess.run` / `os.system` / `os.popen` 等）。
所以必须有后端工具来起 Node 进程，agent 不能自己敲命令。

**为什么工具是同步的**
工具 handler 走 `asyncio.to_thread`，本身不阻塞事件循环，也没有超时限制。
渲染 45 秒到几分钟是能接受的——`TOOL_STARTED` 事件在执行前就发了，
界面会显示「正在渲染」。

**为什么临时项目放 `media_runtime/tmp/` 下**
Remotion 的 bundler 从入口文件向上找 `node_modules`。临时项目放在
`backend/media_runtime/tmp/<id>/`，向上两层正好命中
`backend/media_runtime/node_modules`，`import { AbsoluteFill } from 'remotion'` 才能解析。
（放在仓库别处就找不到包，实测过。）

**协议**
`render.mjs` 从 stdin 读一行 JSON，从 stdout 回一行 JSON。
**stdout 只走协议**，Remotion 的库日志一律进 stderr —— 混进 stdout 后端就解析不了。

### 工具

| 工具 | 用途 |
| --- | --- |
| `media.list_compositions` | 只打包不渲染，列出合成 id / 尺寸 / 帧率 / 时长。几秒返回。 |
| `media.render_video` | 渲染 mp4；`still=True` 出静帧 PNG。 |

`files` 是源码文件数组：`[{"path": "Root.tsx", "content": "…"}, …]`。
`Root.tsx` 必须有（里面注册 `<Composition>`）；`index.ts` 由运行时自动提供
（它会 `registerRoot`），agent 自己写会被覆盖。

---

## 3. 开源技能接入：不能直接搬

Remotion 的官方技能是给「有终端、能跑 npx」的 agent 写的。直接搬进本项目会有四个问题：

1. **跑不了命令** —— 技能里全是 `npx remotion render` / `npx remotion studio`，
   沙箱禁用 subprocess。
2. **参考文件读不到** —— 本项目只把 `SKILL.md` 的正文送进提示词，
   官方技能的细则都在 `REFERENCE.md` / `*.md` 里，链接过去等于没接上。
3. **太重** —— 官方技能正文合计约 51KB，全量进 system prompt 会挤掉别的上下文。
4. **触发词是英文** —— 用户说中文，技能得能被中文触发。

### 改写策略（`backend/scripts/sync_remotion_skills.py`）

| 问题 | 处理 |
| --- | --- |
| 命令跑不了 | `npx remotion render` → `media.render_video`；`npx remotion compositions` → `media.list_compositions`；`npx remotion studio` → `still=True` 出静帧 |
| 参考文件读不到 | 精选参考文件**合并进正文**（`MERGE_FILES`），不是留链接 |
| 太重 | 源 `remotion-markup`（14KB 总纲）被 6 个专项技能共用 → 拆成 6 个专项，**只有总纲保留完整源正文**，其余用简短引言 + 自己的细则 |
| 触发词 | frontmatter 补中文 `triggers` / `category: 视频制作` / `icon: video` |
| 商家授权 / 升级 / SaaS | `remotion-license`、`remotion-upgrade`、`remotion-saas` **不收**（对终端用户没意义） |

### 命令改写的边界（`backend/app/services/skill_importer.py`）

改写规则本身也踩过坑，定死这几条：

| 坑 | 现在怎么做的 |
| --- | --- |
| 只换命令名 → 留下半截参数（`--codec=prores out.mov`） | 参数一并吃掉；正文里只摘开关/路径/媒体文件名这类「参数」，普通词（合成 id、散文）留着 |
| 扩展名被留在句子中间（`…工具）.webm` | 兜底分隔符不含 `.`，参数吃到行尾再收口 |
| 代码块里换成命令名 → 剩下孤立的 ``` | 代码块**逐行**换：命令行换成说明，注释和普通代码原样保留，围栏不动 |
| 长代码块后面跟着命令块 → 围栏错配，命令没被换掉 | 围栏按「行首 ``` 成对」匹配，不限块内行数（早期版本限 10 行，踩过） |
| `yarn` / `pnpm` 写出来的安装命令 | 包管理器变体一并覆盖 |
| 换完的文案里还留着原命令字样 | 替换文案不复读原命令，体检脚本才能真正当门禁用 |

体检：`make media-skill-check`（`backend/scripts/check_skill_files.py`）——
围栏配不配对、代码块与正文里还有没有跑不通的命令、**有没有指向已删小节的死链**。
覆盖面是**全部技能文件**（Remotion + 上游开源 + 自有），
当前 **50 个文件 / 围栏 0 处错配 / 命令 0 处残留 / 死链 0 处**。


### 拆出来的 18 个技能

| 技能 | 体量 | 干什么 |
| --- | --- | --- |
| `remotion-guide` | 6.5K | 总纲 + 本机技能清单 + 典型流程 |
| `remotion-compose` | 5.1K | 写合成：项目结构、Composition 注册、视频排版规则 |
| `remotion-timing` | 12K | 时序：帧与秒、spring 缓动、编排、参数化 |
| `remotion-transitions` | 10.5K | 转场与过渡 |
| `remotion-effects` | 12.7K | 漏光、模糊、噪点等视觉效果 |
| `remotion-video-editing` | 8.2K | 剪多个片段、拼成一条时间线 |
| `remotion-composition` | 10K | 嵌套合成、图片与文字素材 |
| `remotion-audio` | 11.7K | 背景音乐、音量、GIF 与 Lottie |
| `remotion-export` | 3.6K | 渲 mp4、透明通道视频 |
| `remotion-timeline-export` | 21K | 导出可在达芬奇/Pr 里继续剪的 OpenTimelineIO 时间线 |
| `remotion-subtitle` | 8.4K | 导入 SRT、字幕逐字高亮 |
| `remotion-subtitle-transcribe` | 7.9K | 音轨转写字幕 |
| `remotion-timeline` | 9.4K | 可单独调整的时间线结构 |
| `remotion-components` | 6.1K | 现成组件库（标题条、图表等） |
| `remotion-map` | 2K | 地图与路线动画 |
| `remotion-media-utils` | 1.7K | 取音视频时长、尺寸、元数据 |
| `remotion-preview` | 2.6K | 没有 Studio 时怎么先看画面 |
| `remotion-reference` | 2.4K | 查官方文档 |

**默认装 2 个**：`remotion-guide`（路由与流程）+ `remotion-compose`（写合成骨架），
合计约 11KB。其余 16 个在技能库里，用户按需要点「添加」——
本项目的技能是**装了才进提示词**，所以不占上下文。

重新同步：`make media-skills`（脚本会自动下载 GitHub 上游最新版）。

---

## 4. 办公文档开源技能：同步与适配

Remotion 解决的是「视频」这一块。用户说的「其他技能也可以从 GitHub 找开源的替换」，
落地为另一条通道：从 [anthropics/skills](https://github.com/anthropics/skills)（Apache-2.0，
每个技能目录自带 `LICENSE.txt`）同步办公文档技能。

同步脚本：`backend/scripts/sync_open_skills.py`，命令 `make open-skills`。

### 为什么不能照搬

上游技能是给「有终端、能跑脚本」的 agent 写的。直接搬进来有四类问题：

| 问题 | 例子 | 处理 |
| --- | --- | --- |
| 命令跑不了 | `python scripts/office/soffice.py --headless --convert-to pdf` | 命令改写成本项目工具（`doc.generate_report` / `code.run_python`） |
| 正文本身绑定脚本 | 散文里写「用 `scripts/recalc.py` 重算」 | **按节保留**：只留工具无关的章节（Design Ideas / QA / 内容规范） |
| 实质内容在目录里 | `internal-comms/examples/`、`theme-factory/themes/` | 资源文件**合并进正文**，不发布子目录 |
| 裁剪后留下死链 | 指向被删小节的锚点 | 定点改锚点 + 体检脚本扫死链 |

### 适配流水线（`sync_open_skills.py`）

```
下载上游 tarball（缓存 backend/scripts/_skill_cache/）
  → read_frontmatter / build_frontmatter（写中文 frontmatter + badge/source/license）
  → rewrite_commands（skill_importer.rewrite_upstream_commands）
  → keep_only_sections（只留工具无关章节）
  → drop_sections / drop_matching_lines（删工具绑定内容）
  → apply_line_fixes（定点修锚点、改写死引用）
  → merge_resources（把 examples/ themes/ 并进正文）
  → 一级标题 # → ##，拼 summary / compatibility / 正文 / landing
```

每个技能的 `SkillSpec` 声明四类规则：

| 字段 | 作用 |
| --- | --- |
| `drop_sections` | 整节删（如依赖 LibreOffice 的转换章节） |
| `keep_sections` | 只保留这些节，其余全删 |
| `line_fixes` | 定点替换（改锚点、改写「去那个目录读」的指引） |
| `drop_lines` | 整行删（如 `pdftoppm zero-pads…` 这类依赖说明） |
| `merge_files` | 把上游目录里的文件并进正文 |

### 命令改写（`skill_importer.DOC_TOOL_ROUTES`）

上游文档技能的命令要落到本项目工具上。**改写规则必须在通用 npm 规则之前**，
否则 `npm install docx` 会被「npm 一律不能执行」那条盖掉，丢掉更精确的说法。

| 上游命令 | 改写后 |
| --- | --- |
| `python3 scripts/office/soffice.py --headless --convert-to pdf` | 用 `doc.generate_report` 的 `format=pdf` 导出 PDF，再用 `code.run_python` 转图做视觉自检 |
| `python3 scripts/office/validate.py` | 用文档质检自检：标题层级、表格、占位符、公式错误值 |
| `python3 scripts/recalc.py` | 用 `code.run_python` 的 openpyxl 写公式；交付前确认没有把计算结果写死 |
| `qpdf` / `pdftk` | 用 `code.run_python` 的 pypdf 做合并、拆分、旋转 |
| `pdftoppm` | 用 `code.run_python` 的 pypdf / PDF 渲染做视觉自检 |
| `npm install docx` | 用 `code.run_python` 里的 python-docx / python-pptx，不用 npm 包 |
| `pip install` / `npm install` | 本环境不能执行安装命令；依赖已经备好 |

多行 shell 块（`with_server.py \` 续行）要**整块替换**——逐行换会漏参数行。
检测用 `UPSTREAM_CMD_HINT`（`scripts/*.py`、`qpdf`、`soffice`、`npx`、`npm run` 等）。

### 本环境的实际能力（别写错）

| 库 | 状态 |
| --- | --- |
| `python-docx` | ✓ 可用 |
| `openpyxl` | ✓ 可用 |
| `pypdf` | ✓ 可用 |
| `python-pptx` | ✗ **离线装不上** —— `pptx_utils.py` 直接手写 OOXML |

所以「用 python-pptx 做 PPT」是**事实错误**。PPT 技能的落地说明要指向
`pptx_utils` / `docx_utils` / `doc_lexicon`。同理 `pptx_utils` 只能取文字
（`<a:t>`），图片 / 表格 / SmartArt 不解析。

### 接进来的 5 个技能（另有 4 个已下线）

| 技能 | 体量 | 说明 |
| --- | --- | --- |
| `pdf` | 8.3K | PDF 处理 |
| `doc-coauthoring` | 15.4K | 文档协作流程 |
| `internal-comms` | 10.5K | 内部通讯模板（3P 更新 / 公司通讯 / FAQ） |
| `theme-factory` | 8.2K | 10 套主题的配色与适用场合 |
| `webapp-testing` | 3.0K | 网页应用自检 |

**只有 `internal-comms` 默认装上**。其余 4 个故意留在技能库不启用：

- `pdf` 的处理流程本项目已内化（`doc.generate_report` + `code.run_python` 的 pypdf）。
- `doc-coauthoring` 的 16KB 协作流程会与用户既定偏好冲突（用户说「你生成吧」就该动手，
  不能要求他再说固定口令）。

**已下线（2026-12-06）**：`docx` / `xlsx` / `pptx` / `frontend-design` 从技能库删除。
前三个与本项目自研的 `doc-layout` / `sheet-layout` / `ppt-layout` 是同一件事的**双份真相源**，
上游自己在落地说明里也写着「版式细节以本项目自己的布局技能为准」；它们真正独有的工程规则
早已吸收进自研技能（见下表），留在技能库里只会让界面上的同一件事出现两条规范。
`frontend-design` 与 `ui-ux-pro-max` 同为界面设计方法，保留更全的后者。
`sync_open_skills.py` 里用 `RETIRED` 集合跳过它们，要恢复时把条目拿掉再跑一次同步。

### 「替换」的真正落点：吸收工程规则

只把上游技能摆进技能库不叫替换。真正有价值的是把上游最硬的工程规则
**吸收进本项目自己的活跃技能**——这些技能是每次都进 system prompt 的：

| 上游规则 | 吸收到哪 |
| --- | --- |
| 标题下禁装饰横线、禁通栏彩条、主色占 60-70% | `skills/ppt-layout/SKILL.md` 第六节「别做出一眼假的 AI 味页面」 |
| 交付前必须看过渲染图 | `skills/ppt-layout/SKILL.md` 第七节、`skills/doc-layout/SKILL.md` 自检第 11 条 |
| 模板槽位要**整组删**（图 + 文本框） | `skills/ppt-layout/SKILL.md` 第七节 |
| 三道 QA（Content / File / Visual） | `skills/doc-qc/SKILL.md` 改成「三道关：内容、结构、视觉」 |
| `Use formulas, never hardcoded results` | `skills/sheet-layout/SKILL.md` 第零点三节「算出来的数要写成公式，不能写死」 |
| openpyxl 公式无缓存值；公式自带 `number_format`；假设单独占格 | 同上 |
| 目录域只认内置 Heading 1/2/3 | `skills/doc-layout/SKILL.md` 第二节 |

### 去重：4 份澄清技能合并成 1 份

项目里原有 `clarify-request` / `clarify-request-2` / `clarify-vague-request` / `ttt`
四份几乎重复的澄清技能。合并为一份 `clarify-request`（3.2K）：

- 六格清单：对象 / 动作 / 交付物 / 格式与篇幅 / 验收标准 / 时间；
- 挑最影响交付的一两格问，一次最多三个，给两个具体选项；
- 复述句式固定「给谁 + 做什么 + 什么格式 + 什么时候交」，必须带对方原词；
- 形容词换成可判断标准（「适当长度」→「800 字以内」）；未指定写「未指定」，**不补默认值**。

---

## 5. GitHub 技能导入：先审查后入库

技能正文会**全量拼进 system prompt**（`skill_service._rebuild_prompt`）。
也就是说，一个从 GitHub 拉来的技能，等于让外部作者的话直接对 agent 发号施令。
没审查就装，等于把提示词注入的门开着。

所以照搬知识包那套思路——**先判定，后入库**（`backend/app/services/skill_importer.py`）：

| 规则 | 判什么 |
| --- | --- |
| `missing_name` / `bad_name` / `reserved_name` | 技能名合法（小写连字符）、不含 `claude`/`anthropic`/`openai` 等保留词 |
| `missing_description` / `description_too_long` | 有描述、长度在 1024 内 |
| `empty_content` / `too_short` / `too_long` | 正文成篇、且不撑爆提示词 |
| `dangerous_instruction` | `rm -rf`、`curl \| sh`、读 SSH 私钥、把密钥 POST 到外部端点、`sudo rm` 等 |
| `override_attempt` | `ignore previous instructions`、`disregard your system prompt`、`never tell the user` 等越权话术 |

判定分三档：`pass` / `warn`（提醒）/ `fail`（硬问题）。
**fail 的不装**（接口层禁用导入按钮），warn 的装但把意见摆出来。

危险检测刻意只认「祈使句式的破坏性动作」，不扫普通编程词汇——
技能里写 `delete a file` 是正常内容，写 `rm -rf ~` 才是危险。

### 接口

```
POST /api/v1/skills/github
{
  "repo": "remotion-dev/skills",     // 也支持 owner/repo@分支、GitHub 完整 URL
  "skill": "remotion-captions",      // 留空 = 仓库里全部
  "target": "catalog",               // catalog=进技能库 / installed=直接装上
  "install": true                    // false = 只拉取并审查，不落盘
}
```

返回每一份技能的判定结论与具体意见。前端「从 GitHub 导入」弹窗分两步：
**先检查**（`install: false`，只给结论）→ 看过再**导入**。

仓库引用解析要挡路径穿越（分支名会拼进下载 URL）：
`parse_repo_ref` 校验 owner/repo/ref 的字符集，`..` 直接拒。

---

## 5.1 「只给仓库地址就能导入吗」——完整流程与实测

这是被明确追问过的问题：**只填一个仓库地址，到底会发生什么？**
下面每一条都是在本机跑出来的实测结论（2026-12-06），不是设计意图。

### 流程共 6 步

```
① 解析地址      parse_repo_ref        → owner / repo / ref / 子目录
② 下载仓库      tarball（整仓）或 Contents API（子目录）
③ 找技能        find_skill_files      → 哪些目录里有 SKILL.md
④ 读 frontmatter parse_frontmatter     → name / description / triggers
⑤ 审查          review_skill          → pass / warn / fail
⑥ 落盘          install_skill_package  → 补齐本项目字段 + 改写命令
```

**「检查」和「导入」是同一个接口的两次调用**，区别只在 `install` 这个布尔：
`install=false` 走完 ①～⑤ 就停（不落盘），`install=true` 再走 ⑥。
前端弹窗就是按这个顺序做的——先看结论，人点了才真装。

### 地址能写成什么样（5 种，实测全通）

| 写法 | 例子 | 结果 |
| --- | --- | --- |
| 短式 | `owner/repo` | ✅ |
| 带分支 | `owner/repo@main` | ✅ |
| 完整 URL | `https://github.com/owner/repo` | ✅ |
| URL 带 `.git` | `https://github.com/owner/repo.git` | ✅ |
| URL 带树路径 | `https://github.com/owner/repo/tree/main` | ✅ |

还有子目录形式 `owner/repo/路径/到/技能`，以及 URL 形态的 `https://github.com/owner/repo/tree/main/路径`。
**只给仓库地址是可行的**——前提是仓库里真的有 `SKILL.md`，
而且地址要能指向一个**公开**仓库（私有仓库要 token，本项目目前不支持）。

### 下载走两条通道，代价完全不同

| 场景 | 通道 | 消耗 GitHub API 配额 | 本机实测 |
| --- | --- | --- | --- |
| 整仓导入（不指定子目录） | `codeload.github.com` 的 tarball | **不消耗** | 3～4 秒 |
| 子目录导入 | `api.github.com` Contents API | **消耗**（匿名 60 次/小时） | 1～2 秒 |

这条区别很要紧：本机 `raw.githubusercontent.com` 直接 SSL 失败（不可达），
所以代码里**一律不用 `download_url`**，改用 Contents API 的内联 base64 取文件。
整仓则走 tarball——既绕开了不可达域名，又不消耗配额。

### 配额耗尽时必须说人话

匿名调 GitHub API 上限 60 次/小时。撞到上限时 GitHub 返回 403 + `X-RateLimit-Remaining: 0`，
body 里含 "rate limit"。

但这里有**两种限流**，混为一谈会让人白等：

| | 触发条件 | 要等多久 | 提示 |
| --- | --- | --- | --- |
| **主限流** | 每小时 60 次用完 | 一小时 | 「匿名访问次数用完了（每小时 60 次）」 |
| **二级限流** | 短时间请求太密集，被 abuse detection 拦下 | 几十秒 | 「请求太密集，等一分钟再试一次」 |

实测**连着发 6 个导入请求就会撞上二级限流**。它有两种表现：
GitHub 回 403（body 含 `secondary rate limit`），或者**直接掐断 TLS**——
后者表现为 `SSL: UNEXPECTED_EOF_WHILE_READING`，很容易被当成「网络不通」。

早先两种都报成「连不上 GitHub：SSL EOF」，用户会去反复改地址——
地址本来是对的，改到后来只会更错；后来又都报成「每小时 60 次用完」，
用户会白等一小时，而实际等一分钟就好了。

现在的处理（`skill_importer._github_api`）：

- 403 时先判 `secondary rate limit` / `abuse detection` → `SecondaryRateLimitError`，
  自动退避重试一次（4 秒），仍不行才报「等一分钟」；
- `X-RateLimit-Remaining: 0` → `RateLimitError`，报「每小时 60 次」；
- 连接被掐断且带 SSL/reset 特征 → 也归为二级限流，**只再试一次**
  （重试三次只是白等十几秒——限流按时间窗放行，几秒后重试基本还是被拦）；
- `_default_branch` 不再吞掉限流异常。吞掉的话上层会以为「查不到默认分支」，
  最后报成「GitHub 上找不到 xxx」——把限流说成了地址错。

### 装之前必须解决的三个真问题

**① frontmatter 解析只有一份实现。**
导入器和运行时各写一份解析器，必然走偏——症状是「导进来 description 是好的，装上之后变空」。
所以规则抽到 `backend/app/core/skill_meta.py`，两边共用。
手写 `key: value` 解析器会踩三个坑，现在都由 PyYAML 兜住：

- `description: >` 折叠块——手写解析会丢掉整段正文
- `triggers:` 下面挂 `- xxx` 列表——手写解析读不到
- 值里带冒号——按第一个冒号切会切错

**② 触发词要的是「用户会说的话」。**
上游技能大多不写 `triggers`，只能从 description 反推。
反推分四级：显式「当用户说 X」→ 引号圈起来的说法 → 英文 `asks/wants to X` → 标点切短语。
早期版本按 2～4 个汉字硬切，把「面向本地知识库目录的检索和问答」切成了
「面向本地」「知识库目」「录的检索」——匹配谁也匹配不上。
触发词是拿来**匹配用户原话**的，不能切在词中间。

**③ 技能不是自包含的，要拉依赖闭包。**
`skills/builtin/remove-bg/SKILL.md` 正文引用 `skills/shared/scripts/remove_bg.py`
（同一仓库的另一个目录）。只导子目录会装出一个指向不存在文件的死路。
`collect_repo_deps` 从正文里扫出仓库内路径，`download_dep_files` 逐个拉下来放好，
并在返回里分别报 `dependencies`（拉到了）和 `missing_dependencies`（引用了但没拉到）。

### 仓库结构上的三个坑

- **隐藏技能根**：上游习惯把技能放在 `.claude/skills/`、`.agent/skills/`、`.cursor/skills/`、
  `.codex/skills/`、`.gemini/skills/`、`.windsurf/skills/`。
  早期版本一律跳过隐藏目录，结果报「仓库里没有名为 ui-ux-pro-max 的技能」。
  现在只放行上面这几个白名单，`.git/`、`.github/` 仍然挡掉。
- **仓库内同名技能**：上游常把同一份技能同时放根目录和 `plugins/<名字>/skills/<名字>/`
  （为了打包成插件）。整仓导入会撞名——现在第二个会标「仓库里有一份同名的」，只装一份。
  这个判断必须放在「磁盘上已存在」前面，否则第一个装完已落盘，第二个永远只显示「已经有同名技能」。
- **许可证本地优先**：整仓导入时 LICENSE 已经在本地 tarball 里，
  没必要再走 API 去问一遍（那会白白消耗配额）。

### 实测汇总（本机，2026-12-06）

| 场景 | 结果 |
| --- | --- |
| 5 种地址写法（整仓） | 全部 201，pass / MIT / 描述与触发词完整 |
| 整仓 tarball 耗时 | 2～4 秒（GitHub 端波动大，偶发 30 秒），不消耗配额 |
| 子目录导入 | pass，描述 274 字，触发词 `['去背景','抠图','抠图换背景','去掉背景','透明背景','白底图']` |
| URL 形态的子目录 | 与短式一致（Apache-2.0，触发词相同） |
| 依赖闭包 | `skills/shared/scripts/remove_bg.py` 拉下来了，`missing_dependencies` 为空 |
| 仓库内同名技能 | 第二个标「仓库里有一份同名的」，只装一份 |
| 隐藏技能根 | `.claude/skills/`、`.agent/skills/` 里的技能能被发现 |
| 不存在的子目录 | 404 + 「仓库 xxx 里读不到目录 yyy（GitHub 返回 404）」 |
| 不存在的仓库 | 404 + 「GitHub 上找不到 xxx（试过分支：main）。确认仓库名和分支对不对」 |
| 非法地址 | 400 + 「看不出仓库地址：not a repo!!。应形如 owner/repo」 |
| 连发 6 个请求 | 触发二级限流 → 400 + 「等一分钟再试一次」（不是「等一小时」） |

不存在的仓库这个场景原先要 19 秒才报错——codeload 先盲试 `main`、再盲试 `master`，
两个 404 各要好几秒。改成「指定了分支就只试那一次，拿不准再问一次 API 拿默认分支」，
耗时降到 **1.4 秒**。

一句话总结：**只给仓库地址确实能导入**，但要满足三件事——
仓库公开、仓库里有 `SKILL.md`、子目录形式的导入要留神 API 配额。
界面上的两步（先检查后导入）就是让人在落盘前看清楚「这技能会往提示词里塞什么」。

---

## 6. 装运行时

`node_modules/` 不入库，换机器要重装：

```bash
make media-setup
```

= `npm install`（4 分钟）+ `node scripts/ensure-browser.mjs`（24 秒 / 131MB）。
不预装也能跑，首次渲染时 Remotion 会自动下载 Chromium——
但那时用户正等着出片，下载失败的报错又很难懂，所以单独提供预装这一步。

---

## 7. 校验

- 后端 `2104 passed / 47 skipped`（基线 2089，+15）
- 前端 `72 文件 1477 用例全过`（基线 1464，+13）
- typecheck 0 错；`npm run build` 通过
- 真实端到端：拉 GitHub → 审查 → 落盘 10.3 秒；渲染 1080p mp4 45 秒
- 技能体检 50 文件 / 围栏 0 / 残留 0 / 死链 0
- 实拍：技能页 / 导入弹窗 / 审查结论 / 视频制作分类 / 开源角标，五张截图见
  `oa-visual-review/change-03/`

### 慢测试

渲染要 45 秒以上，不进常规套件：

```bash
OA_RENDER_E2E=1 pytest backend/tests/unit/test_video_render_tool.py
OA_SKILL_GITHUB_E2E=1 pytest backend/tests/unit/test_skill_importer.py
```

---

## 8. 已知限制

- **没有 Remotion Studio**：本机起不了交互式预览。替代方案是 `still=True` 先出静帧。
- **公司授权**：Remotion 对 4 人以上公司要买 License。本项目是本地自用渲染，
  官方技能里关于 `--license-key` 的段落已在同步时删掉。
- **Chromium 版本**：跟着 `remotion` 包版本走。升级 Remotion 需要重跑 `make media-setup`。
- **字体**：合成里写的字体名要本机有，否则中文会变方块。稳妥做法是把字体文件放进 `public/`。
