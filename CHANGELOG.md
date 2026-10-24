# Changelog

本文件格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 变更（2026-10-25 第四轮：交互反馈与设置页存储目录）

**hover / 禁用态：任何可交互元素都要有看得见的反馈**

- 新增 `--color-surface-hover`（浅 `#e9edf3` / 深 `#2c2c31`）：全站 18 处 `hover:bg-surface-sunken`
  统一换成它，鼠标划过时底色对比更明显；左栏模板行/会话行/底部导航、右栏空状态虚线框、
  产物卡片、设置分区导航、下拉触发器全部覆盖。
- 新增 `--color-brand-solid` / `--color-brand-solid-hover`：主按钮不再用「文字用 brand」当底色
  （深色下 brand 被提亮，按钮会变成浅白蓝）。实色按钮的 hover 现在是加深而不是提亮。
- 新增 `--color-tooltip` / `--color-tooltip-ink`：Tooltip 原来用 `bg-ink text-surface`，
  暗色主题下 `ink` 是浅色 → 气泡变成一块白底，已修正。
- 发送按钮不再用 `disabled` 表达「还没写内容」：常亮可点，空内容时点它把焦点送回输入框；
  只有运行中/等审批才真正 disable。新增 `Composer.test.tsx` 锁住这条规则。

**页面骨架：导航位置固定**

- `PageShell` 的页面导航改为绝对居中（≥1024 用居中版、768–1023 用行内版），
  各页右侧动作按钮（刷新/保存/导出）宽度不同也不会再把导航推来推去。
- 左栏宽度 `--spacing-rail` 13.75rem → 16.5rem（相对右栏 20rem 不再明显偏窄）。
- 设置页左侧分区导航字号 `text-mini` → `text-regular`，选中态改品牌色。

**设置页：存储目录真的能访问**

- 新增 `GET /storage/paths`、`POST /storage/reveal`（见 `docs/api.md` 1.7.1）：
  返回绝对路径 + 文件数，并能唤起系统文件管理器；只允许 uploads / artifacts 两个固定目录。
- 设置页「数据与路径」：上传目录/产物目录改为「绝对路径 + 打开按钮」，
  删除对用户无意义的「数据库」一行；两个目录的打开失败原因会显示在区块顶部。
- 「保存设置」不再因为「没有改动」而禁用，永远可点（无改动时相当于再保存一次）。
- `GET /settings` 的 `upload_dir` / `artifact_dir` 改为返回绝对路径。

**工作台：回到首页不再自动变成新会话**

- 新增 `state/last-thread.ts`：记住最近打开的会话（`oa:last-thread`），
  回到 `/` 时恢复该会话；只有用户点「新建会话」或删掉当前会话才清记录。
- 挂载时不再有任何自动建线程行为；恢复失败（会话已删/后端重置）静默回到空状态。
  新增 3 条单测锁住「恢复 / 记录失效 / 新建后不恢复」。

**其他**

- 右栏审批 / 产物列表统一限高（`max-h-[13.5rem]`）内部滚动，条目再多也不把框架顶长。
- 模型面板改为单行紧凑布局（每行「模型名 供应商 + 已配置/未配置」），高度从约 440px 降到 ~167px。
- 审计按钮 tooltip 文案改为「查看本次运行的审计记录 / 查看审计用量（先选择一个会话）」。

### 变更（2026-10-24 第三轮：产物格式收敛到 5 种，页面基准缩到 90%）

**产物格式去掉 csv / html**

- 后端 `doc.py` 的 `OUTPUT_FORMATS` 只保留 docx / pdf / xlsx / md / txt，
  连带删除 `render_csv` / `render_html_file` 与不再需要的 `csv` / `io` 导入；
  DOCX 预览用的 `render_preview_html` 保留（那是预览，不是产物格式）。
- 前端 `shared/config/output-formats.ts` 同步收敛，下拉只剩 5 项；
  上传 `.csv` 素材仍可解析，只是产物默认回落到 docx。
- 契约快照与生成类型重新导出；`RunRequestIn.output_format` 的说明文本、`docs/api.md`、
  两个 README 的格式清单同步。
- 新增用例：`POST /runs/stream` 传 `output_format=csv|html` 必须 400，且报错文案里不再列出这两个格式。

**整页缩到 90% 基准（对齐浏览器 90% 缩放的观感）**

- `tokens.css` 增加 `html { font-size: 90% }`：Tailwind 的字号/间距/圆角全走 rem，
  改一处即整体缩小，字距与留白比例不变。
- 布局里写死的 px 也换成 rem，避免「字小了、容器没小」：`--spacing-rail` 220px→13.75rem、
  `--spacing-panel` 320px→20rem，以及会话流/输入区/空状态/导航/快捷气泡的
  `max-w-[780px]`、`max-w-[820px]`、`max-w-[460px]`、`min-h-[44px]`、`w-[128px]` 等。
- 右栏「窄面板转下拉」阈值随之从 300px 调到 270px，否则默认宽度（288px）会被误判成窄面板、
  把三个区块收进下拉。

**空状态首屏不再被裁切**

- 垂直节奏改为随视口高度伸缩（`clamp(...vh...)`）：矮窗口自动压缩，高窗口保持原留白。
- `max-height: 700px` 时图标与标题并排、隐藏与输入区重复的底部说明，省下约 60px。
- 空状态不再自动滚到底（原先 `scrollTop = scrollHeight` 会把图标和标题顶出可视区）；
  内容用 `my-auto` 居中——空间富余时居中，空间不足时自动退化为顶部对齐。
- 实测 1080×545：内容 319px / 可视 319px（改前 463/309，溢出 154px）；
  1280×860：上下各余 104px。

### 变更（2026-10-24 第二轮：下线发邮件能力，审批前移到写盘）

邮件在本产品里始终只是「演示高风险动作」的载体：既没有真实投递价值，又拖着一整套
连接器抽象（`MailConnector` / mock / imap）与配置项（`MAIL_TO` / `OUTBOX_DIR`）。
本轮整体删除，并把审批演示换到语义更自然的位置。

**删除**

- 工具层：`tools/builtin/mail.py`（`mail.draft` / `mail.send`）。
- 连接器层：`connectors/`（`base.py` / `registry.py` / `mail_mock.py` / `mail_imap.py`）
  与 `infra/mail/` 整目录下线；`domain/ports.py` 的 `MailConnector` 协议、
  `ToolContext.mail`、`RunContext.mail` 一并移除。
- 配置层：`MAIL_TO` / `OUTBOX_DIR` 环境变量与 `Settings.outbox_path`、设置页「邮件草稿收件人」
  字段、`SettingsOut/UpdateIn.mail_to`、`settings_service` 白名单与 env 提示。
- 文档与脚本：README 架构图/目录树/扩展点（12→11）、`docs/api.md`、`docs/events.md`、
  `docs/demo.md`、`docs/acceptance.md`（#22 标记为已随能力下线移除）、
  `docs/adr/0002-mock-first.md`、`docker-compose.yml`、`Makefile`、`.env.example`。

**审批演示改到「写入产物目录」**

- `doc.generate_report` 的 `risk` 由 `low` 提到 `high`，默认 `APPROVAL_RULES` 改为
  `doc.generate_report,file.delete`：调用顺序由「先生成 → 再审批发信」改为
  **「先审批 → 批准后才写盘」**，拒绝时零写入、零产物。
- mock / real 引擎同步改流程：`approval.required(doc.generate_report)` 前置，
  计划模板 4 步减为 3 步；拒绝分支只发 `tool.finished(skipped=true)`，不再产出 `artifact.ready`。
- 前端时间线、审批卡预览（新增「标题 / 格式」两行）、工具中文名映射
  （`mail.*` → `doc.generate_report` / `file.delete`）与全部文案同步。
- smoke 用例 smoke-06/07、后端 `test_pipeline` / `test_tools` / `test_real_engine*`
  按新事件顺序重写。

**验证**

- 后端 190 passed / 1 skipped，ruff 干净；前端 30 文件 / 792 用例通过，
  `tsc -b`、eslint、prettier 干净；Playwright 13/13。

### 修复（2026-10-24）

- **产物批量删除返回 405**：不是代码缺陷，而是 8000 端口上跑的后端进程来自主检出
  `E:/opencode/office-agent-mvp`，该仓库停在旧提交、没有 `POST /artifacts/batch-delete`，
  请求被 `GET /artifacts/{artifact_id}` 部分匹配成 405。已把 `master` 快进合并到本分支
  （`git merge --ff-only`），重启后端即生效。

### 优化（2026-10-24）

- **产物格式选择器改为自绘下拉**：原生 `<select>` 的展开弹层由 Windows/Chromium 系统绘制，
  选项高亮是直角深灰块、CSS 无法圆角化。改为 `button` + `createPortal` 的 listbox
  （`OutputFormatSelect.tsx`）：面板 `rounded-2xl`、选项 `rounded-xl` 圆角浅底 + 品牌色勾选，
  带 `aria-haspopup/expanded`、方向键/Esc/Enter 键盘导航、空间不足自动上翻、滚动/缩放收起；
  原本挂在触发器上的 hover 说明改为弹层底部一行提示，避免与展开的列表互相遮挡。
- **左栏底部导航提示改用统一气泡**：4 个导航项原先用原生 `title`（系统绘制的方角提示），
  改为复用 `Tooltip`（深色圆角小卡片、`side="top"`、未上线项追加「（即将上线）」）。

### 评审整改（code-review-suggestions-2026-10-24）

本轮按评审文档逐条整改，本节记录已完成项；未完成项见 `KNOWN_ISSUES.md`。

**P0 / P1**

- **P0-1 认证缺失**：compose 端口改为回环绑定（`127.0.0.1:8000` / `127.0.0.1:8080`）；
  新增可选 API Token 中间件（`X-API-Token`，默认关闭，纯 ASGI 实现以免缓冲 SSE）。
- **P0-2 SSE 被缓冲**：Nginx 改为 envsubst 模板，用一条正则 location 覆盖
  `/api` 与 `/api/v1` 两个前缀下的三个 SSE 端点（此前只有旧别名路径生效，
  前端实际走的 `/api/v1/...` 仍被缓冲 120s）。
- **P1-3 SSRF**：新增 `core/net_guard.py`，出站 URL 做 DNS 解析 + 私网黑名单 + 域名白名单。
- **P1-4 压缩炸弹**：上传改为「解压后总大小 / 条目数 / 压缩比」三重限制，PDF 页数与解析文本长度上限。
- **P1-5 file.delete**：补齐此前配置里声明但未实现的高风险工具（软删到回收站 + 审批门禁）。
- **P1-6 依赖锁**：pip-tools 生成 `deploy/requirements.lock.txt`（36 个包全 `==` 锁定），
  新增 `scripts/check_requirements_sync.py` 校验三处依赖清单一致（已发现并修掉 `pyyaml` 漏声明）。
- **P1-7 前端覆盖率**：**8.61% → 72.05%**（28 个测试文件 / 774 条用例），
  超过 DoD 第 13 条的 60% 目标；`vitest.config.ts` 门槛已从 40% 提到 **60%**（四项同时卡），CI 强制校验。
  补测重点：workbench reducer（90%）、`useWorkbench` 控制器（97%）、`sse.ts`（98%）、
  `mock-run` 事件脚本（78%）、五个 feature 的 `api.ts`、`primitives.tsx` / `Icons.tsx` /
  `AreaChart.tsx`、工作台全部展示组件（气泡/思考块/流容器/状态栏/空态/运行摘要/用量卡/快捷入口）、
  产物卡与 docx 预览弹窗（含 mammoth 失败、pdf/xlsx 引导下载、HTML 清洗）。

**P2**

- 生产环境关闭 `/docs` `/redoc` `openapi.json`；补齐安全响应头（CSP / Referrer-Policy / Permissions-Policy）。
- 上传大小限制由 `MAX_UPLOAD_MB` 经 envsubst 注入 Nginx，前端 `MAX_UPLOAD_BYTES` 与后端默认值对齐。
- `APP_ENV` 此前被静默忽略（字段名不匹配），改为 `AliasChoices` 兼容；`.env.example` 清理幻影变量。
- 模型 `temperature` / token 预算改为可配置；`.gitignore` 补齐测试残留目录。
- **P2-12 启动命令统一**：Makefile 的 `api` / `mock-api` 改为仓库根执行
  `python -m uvicorn backend.app.main:app`，与 README、Dockerfile `CMD`、`tests/conftest.py` 完全一致
  （此前 Makefile 走 `cd backend && app.main:app`，三处写法并存，文档与实现容易漂移）。
- **P2-15 分页下推 SQL**：`/threads`、`/runs`、`/artifacts` 三个列表接口此前是
  `list(limit=1000/2000)` + 内存过滤切片，超过上限的数据永远翻不到，且每次翻页都把整段历史读进内存。
  现在改为 `COUNT(*)` 取总数 + `LIMIT/OFFSET` 只取当前页，`status` / `type` / 关键词过滤全部下推到 SQL；
  排序补 `id` 作为兜底，翻页不再出现重复或漏项。审计导出改成按 200 为一批迭代线程与 run，
  去掉原先 `1000 线程 × 500 runs` 的截断与一次性载入。
- **P2-16 工作区残留**：已核实 `git status` 洁净（此前记录的 ` D tmpmopmgbv4` 删除项已不在工作区），
  CI 的「工作区洁净」断言可正常使用。
- **P2-14 前端大文件拆分（行为不变）**：
  - `state/workbench.ts` 1005 → 392 行，按职责拆成 `types.ts`（状态/action/初始态）、
    `helpers.ts`（timeline 与收尾纯函数）、`run-events.ts`（SSE 事件分支）、
    `selectors.ts`（派生查询）；入口用 `export *` 保持原有导入路径与 API 不变。
  - `useWorkbench.ts` 780 → 680 行，把 6 个「后端 DTO → 视图模型」纯映射
    （标题摘要 / 运行模式归一 / 历史消息 / 产物素材 / 审批记录 / 错误信息）抽到 `state/mappers.ts`，
    并补 8 条直测（此前这些分支埋在 hook 里只能间接覆盖）。
  - `SettingsPage.tsx` 733 → 498 行，抽出 `components/KeyRefModal.tsx`（添加 Key 弹窗）、
    `components/ModelListCard.tsx`（模型与 Key 状态列表）、`keys.ts`（默认环境变量名 + 掩码）。
  - 验证：`tsc -b` / eslint 干净，Playwright 13/13（含设置页保存、添加 Key 两条）。

### 新增

- **产物中心支持多选批量删除**：每张产物卡新增勾选框，「全选本页 / 已选 N 项 / 删除选中」
  常驻筛选栏；选择集只覆盖当前页，翻页或切换筛选自动清空（避免误删看不见的项）。
  配套新增 `POST /api/v1/artifacts/batch-delete`（单次上限 200、自动去重、**部分成功**语义：
  失败的 ID 逐条返回原因，不阻断其余；仍是软删入 `data/trash`，保留审计记录）。

### 修复

- 设置页「添加 Key」只能登记环境变量名、无法粘贴供应商 Key → 新增
  `PUT /api/v1/models/{id}/key`，可直接粘贴 Key（落本机 `.env`，权限 600，响应仅回掩码）。
- 顶栏 hover 提示被视口裁切 / 贴边只露一半 → Tooltip 改为 portal + `fixed` 定位，
  按实测宽度二次夹取，空间不足自动翻面，滚动/缩放时收起。
- 右栏无用的「素材」区块移除，只保留审批与产物。
- 切换会话时详情加载失败的提示看不见 → `thread/selected` 会用初始状态重建（notice 归 null），
  原先「先 notify 再 dispatch」导致错误提示刚发出就被抹掉；改为先 dispatch 再 notify。
- **`.gitignore` 误吞源码目录**（本轮排查发现的历史遗留问题）：`artifacts/` 规则没有前导 `/`，
  git 会匹配任意层级的同名目录，导致 `frontend/src/features/artifacts/`（整个产物中心 feature，
  含页面、卡片、api 层）**从未入库**。已将 `outbox/` `uploads/` `artifacts/` 三条运行时目录规则
  锚定为 `/outbox/` `/uploads/` `/artifacts/`；`data/artifacts/` 仍由 `data/*` 正常忽略。

## [0.2.0] - 2026-10-23

V2.1 标准化版本（B0–B5 分批落地）。本版目标：从「毛胚」升级为
「可日常自用、可持续演进的标准骨架」——规范可执行、契约可校验、扩展可证明。

### Added（B0 工程地基）

- 仓库根规范文件：`.editorconfig`、`.pre-commit-config.yaml`、`LICENSE`（MIT）、
  `CONTRIBUTING.md`、`CODEOWNERS`、`CHANGELOG.md`。
- `.github/`：PR 模板、Bug/Feature Issue 模板、Issue 模板配置。
- CI 六道门禁骨架：`backend-lint`、`backend-test`、`frontend-quality`、
  `contract`、`build`、`security`（文件未就绪时输出明确错误，不空跑成功）。
- `.env.example` 增加多模型供应商变量（DeepSeek / 通义千问 / GLM，仅占位与引用，
  不含真实 Key）、模型路由/步数/日志/特性开关配置。
- `.gitignore` 加固：测试残留目录（`oam_*`、`pip-*`、`pytest-of-*`）、覆盖率、
  构建产物、contracts 生成临时文件。
- `Makefile` 增加 `setup` / `dev` / `test` / `verify` / `docker` 目标。
- `README` 增加「V2.1 架构与开发规范」骨架与目标目录树。
- 测试进程清理 `NO_PROXY`（Windows `[::1]` 导致 httpx `Invalid port` 的环境问题）。

### Added（B1 后端分层与契约）

- `backend/app/` 分层（api / core / domain / services / agents / tools / infra）。
- SQLAlchemy 2.0 + Alembic 数据层，8 张表迁移。
- `/api/v1` 版本化接口与 OpenAPI / 事件 JSON Schema 快照入库。

### Added（B2 前端标准化）

- `frontend/src/features/` 目录、ESLint/Prettier、生成式类型、Vitest/RTL 测试骨架。

### Added（B3 基础功能 P0 / B4 内核升级）

- 设置中心、会话管理、运行管理、产物中心、上传增强、模板/技能、审计与用量、错误体验。
- ModelProvider 多供应商路由、真实 ReAct 循环、工具 schema 化、断线重连。

### Added（B5 测试/验收/文档）

- 契约快照：`scripts/export_openapi.py` + `contracts/openapi.v1.json`（32 paths / 40 ops）+
  `contracts/events.v1.schema.json`（12 类事件，JSON Schema draft-07），CI `contract` 门禁（diff 为空 + 前端生成类型一致性）。
- 根目录 30 条黑盒 smoke（`tests/`）：health/旧接口兼容、会话 CRUD/搜索/分页、6 格式上传与非法类型、
  SSE 批准/拒绝/取消/超时、断线重放（JSON + Last-Event-ID SSE）、产物中心（列表/筛选/删除/重新生成）、
  设置热更新、模型探测（脱敏）、模板、审计与用量导出、旧 `/api` 全链路。
- 真实模型 smoke（`tests/test_real_smoke.py`，默认跳过）：真实 DeepSeek 单次运行 PASS（含 approval + DOCX，
  tokens≈14.8k / 成本≈¥0.036；证据 `backend/tests/evidence/real_deepseek*.json`）。
- Playwright 6 条（`frontend/e2e/smoke.spec.ts`，B3 5 条 + QA 新增审计导出 1 条）。
- `docs/api.md` 升级为 V2.1 实际契约（v1 + 旧别名）；`docs/events.md` 升级 v1.1（tool.started /
  run.cancelled / 心跳 / Last-Event-ID / run.completed 扩展字段）；`docs/demo.md` 扩为 8 分钟脚本；
  `docs/acceptance.md` 按 DoD 30 条如实勾选；ADR 0004（monorepo 布局）、0005（模型路由）。
- `Makefile` 增加 `setup/api/mock-api/smoke/e2e/coverage/lint/contract/build/security/verify/clean` 等真实目标；
  `scripts/check_commit_msg.py`（Conventional Commits，pre-commit commit-msg 钩子）。
- `deploy/requirements.api.txt` 同步 pyproject 依赖；`Dockerfile.api` 适配 `backend.app.main:app`；
  compose 增加 `ENGINE` 与多供应商 Key 注入；CI 增加 smoke 步骤与 nightly Playwright job。

### Verified（本版实测证据）

- 后端：`pytest` → **117 passed, 1 skipped**；覆盖率 **84.70%**（门槛 70%；core 88%）。
- 30 条 smoke：**30 passed, 1 skipped**（直连 mock 8004；真实模型用例默认跳过）。
- 真实模型 smoke：**1 passed**（8000 真实 DeepSeek；artifact + approval + DOCX 校验）。
- 前端：`vitest` 25 passed；**覆盖率 8.61%（未达 60% 目标，如实记录）**；eslint/prettier/tsc 0 error。
- Playwright：**6 passed**（本机 Chrome，8000 + 5173）。
- 后端 lint：ruff check / ruff format --check / mypy 全部通过；bandit 无 medium/high 问题。
- Alembic：SQLite 从零执行 `upgrade head` 成功（0001→0002，8 张业务表 + alembic_version）。

### Known Issues（详见 KNOWN_ISSUES.md）

- 本机无 Docker：镜像/Compose 未实测（仅静态校验）；无 GNU make（Makefile 命令以原始命令等价执行）。
- `backend/pyproject.toml` 缺 `uv.lock`：依赖版本仍不可完全复现（pyyaml 已由 Lead 补入依赖）。
- 前端生成类型已与契约快照同步（task-14 重新生成，归一化 banner 后 diff 为空）；
  `pip-audit` 本机因缓存目录权限无法运行（CI 执行）。
- Playwright E2E 依赖本机 Chrome（`channel: 'chrome'`），CI 侧跑在 nightly。

## [0.1.0] - 2026-10-22

### Added

- V2.0 毛胚版首版交付：FastAPI + 进程内确定性 mock Agent + React 工作台。
- 主链路：建会话 → 上传素材 → SSE 事件流（计划/工具/审批/产物）→ 审批批准/拒绝 →
  DOCX 产物下载 → 审计。
- mock 模式（无 Key、断网可演示）、mock 邮件发件箱（绝不真实外发）、审批挂起与超时。
- 10 条黑盒 smoke、Docker Compose（web + api）、Nginx 反代（SSE 不缓冲）、
  PostgreSQL 迁移脚本、导出/样例脚本、ADR 0001–0003、KNOWN_ISSUES。

[Unreleased]: https://example.com/office-agent-mvp/compare/v0.1.0...HEAD
[0.2.0]: https://example.com/office-agent-mvp/releases/tag/v0.2.0
[0.1.0]: https://example.com/office-agent-mvp/releases/tag/v0.1.0
