# Changelog

本文件格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 修复（2026-10-29 第五十八轮：旧构建提示认错了人——分清「界面没重建」和「进程没重启」）

**现象**：界面弹出「这个窗口跑的是旧版界面 · 前端构建 8195a64，服务端已经是 1daa671」，
让人去 `npm run build`。可实际上前端是最新的，**后端是一个 10-28 19:28 启动、
加载着 1daa671 代码的老进程**（跨了一整天的提交还在跑）。照着提示做当然没用。

**根因**：`/api/v1/health` 只报一个 `git_sha`，而它是**进程启动那一刻的快照**；
前端只能判断「两边 sha 相不相等」，无法知道是界面落后还是进程落后，于是默认
把锅甩给界面。

**改动**

- 后端 `health()` 增加 `git_sha_live`：每次请求现读仓库 HEAD。`git_sha` 保持「进程载入的
  版本」语义不变，两个字段一对比就能看出进程是不是老的（`schemas.HealthOut` 同步，
  `contracts/openapi.v1.json` 重新导出）；
- 前端 `build-info.ts`：`isStaleBuild`（布尔）换成 `classifyBuildMismatch`，返回
  `frontend | backend | both` 三态；界面与仓库一致、进程落后 → `backend`；
  老后端不报 `git_sha_live` 时退回原来的保守判断，不会突然不提示；
- `StaleBuildBanner` 按三态换文案与按钮：界面旧 → 「重新 `npm run build`」+ 刷新；
  进程旧 → 「关掉启动窗口再双击启动器」+「重新检查」（不再让人白重建）；
  两边都旧 → 先说清两件事，再给刷新；
- 设置 → 关于的「前端构建」徽标同步：落后于仓库 / 后端进程仍是 X。

**验证**：用 Playwright 拦 `/health` 造三种不一致（前端旧 / 后端旧 / 两边旧）+ 一种一致：
文案与按钮各自正确，一致时不出提示条；vitest 1207 passed；后端 unit 309 passed；
e2e 38 passed；`export_openapi.py --check` 一致。

### 修复（2026-10-29 第五十七轮：收起态不再渲染会话条目）

**问题**：左栏收起成 52px 图标条后，会话条目仍以一列「文件图标 + 竖向滚动条」渲染。
图标分不清是哪个会话，滚动条还把这条窄条切出一条灰边——纯属多余内容。

**改动**

- `features/sessions/components/SessionList.tsx` 收起分支删掉会话图标块（含它与导航之间的
  那条分组分隔线），只留 品牌 / 新建 / 展开 / 导航图标；不留占位、不留空块；
- 展开态的结构、文案、样式、交互一律未动（会话搜索、批量清理、⋮ 菜单、分页原样）；
- 收起/展开的过渡仍由 `WorkbenchPage` 外层 `transition-[width]` 承担，切换只是 DOM 换一套，
  没有额外动画与布局位移。

**取舍**：收起态不再提供「图标直达某条会话」的快捷入口，要先展开再选——这与收起态本身
「只留导航、靠悬停浮层解释」的定位一致。

**测试**：`SessionList.test.tsx` 新增收起态 2 条（无 `session-list`、无会话标题、无滚动容器；
展开态照旧）；e2e 收起用例补断言收起态侧栏内不存在 `overflow-y: auto/scroll` 容器。

### 修复（2026-10-29 第五十六轮：本地看到旧界面 / 文字发虚的排查与防护）

**问题**：本地跑起来看到的界面比预览旧一版（底部还挂着已删掉的身份卡、项目区没有折叠箭头），
观感上像「清晰度、尺寸、裁剪都坏了」。根因不是样式，是**跑的产物不是这份代码**。

**1. 构建指纹（让「旧构建」自己暴露）**

- `vite.config.ts` 注入 `__BUILD_ID__ = <git 短 sha>-<构建时间>`，首屏在控制台打一行；
- 新增 `shared/lib/build-info.ts`：拿 `/api/v1/health` 的 `git_sha` 与前端构建比对，
  不一致时广播 `office-agent:stale-build`；`dev` / `nogit` / 后端 `mock` 一律不报（避免误报）；
- 新增 `shared/ui/StaleBuildBanner.tsx`：顶部提示「这个窗口跑的是旧版界面」+ 两边 sha + 刷新按钮；
- 设置 → 关于新增「前端构建」一行，落后于后端时带黄色标记。

**2. 缓存不再留住旧外壳**

- `static_site.py`：`/assets/*` 改用 `ImmutableStaticFiles`（`max-age=31536000, immutable`）；
  `sw.js`、manifest、图标改为 `no-cache`（原来 sw.js 命中 1 小时缓存，等于「装成桌面端后停在旧版本」）；
- `public/sw.js` 的 `VERSION` 改由构建注入（原来是写死的 `v3`，每次构建字节相同 → 浏览器认为 SW 没变）。

**3. 启动器不再拿旧产物凑合**

- `scripts/launch.py`：`ensure_frontend` 会比较 `src/`、`public/`、`vite.config.ts` 等与
  `dist/index.html` 的 mtime，源码更新过就自动重建；`--check` 会显示「比源码旧（启动时会自动重建）」。

**4. 打包版也能报出版本**

- `packaging/office_agent.spec` 打包时生成 `build_info.json`（git sha + 构建时间）带进 exe；
  `core/utils.detect_git_sha()` 在冻结态读它（原来直接返回空串，「关于」里只剩 `0.2.0 ·`）；

**5. 高分屏 / 缩放说明与图标**

- 补 `icons/icon-256.png` 并写进 manifest：Windows 任务栏/开始菜单按 256 取图，缺这一档会插值发糊；
- 设置 → 外观的缩放说明改正（原来写成「100% 最紧凑」，实际是 100% 最大），并写明
  100% 时字号落在整数像素最锐利、85~95% 更紧凑但在 125%/150% 缩放下会略发虚。

### 变更（2026-10-29 第五十五轮：左栏高度重分配，会话列表占满剩余空间）

**1. 项目区改成可折叠，标题行常驻**

- 标题行（`项目 N` + 折叠箭头 + 添加按钮）永远在，折叠只是收纳内容；`添加项目` 始终点得到。
- 内容用 `grid-rows 0fr/1fr` 过渡展开收起（不需要预先知道内容高度，动画不跳），
  收起时补 `aria-hidden + inert`，项目行退出 Tab 顺序。
- 项目列表上限从固定 `9.5rem` 改成 `min(9.5rem, 24vh)`，再多项目也只占这么高、内部滚动，不裁内容。
- 行内边距 `py-1.5 → py-1`，空状态按钮 `py-2 → py-1.5`。

**2. 矮窗口自动收起项目区**

- 窗口矮于 720px：项目区默认收起，把高度让给会话列表；用户手点过折叠按钮就记住偏好
  （`oa:rail-projects-open`），此后按用户的来，窗口再变矮也不会把用户展开的项目收回去。

**3. 会话列表：唯一的弹性块**

- 会话列 `flex-1 + min-h-[7rem] + min-h-0`，剩余高度全归它，内部 `overflow-y-auto` 自己滚。
- 导航行 `h-9 → h-8`（6 项省 24px）、会话列上边距 `mt-3 → mt-2`，省下的高度也归会话列表。
- aside 从 `overflow-hidden` 改成 `overflow-x-hidden overflow-y-auto`：极端矮窗口下放不下 7rem
  会话区时整栏滚动兜底，而不是把列表裁掉一截。

实测（同一批会话）：660px 高窗口可见行 6 → 8；520px 高 2 → 4；各类高度 `asideOverflow` 均为 0
（除「矮窗口 + 手动展开 + 6 个项目」这种极端组合，此时整栏滚动 34px，无裁剪）。

### 变更（2026-10-29 第五十四轮：删掉左栏身份卡与设置里的「运行时」，空间还给会话区）

**1. 左栏底部身份卡移除**

- 「本机 · 演示环境 / 产物仅写入本地目录 / MVP」那张卡删掉：它既不提供操作，又常驻占掉
  左栏最后一屏高度。面板底部现在就是会话列表本身（列表滚动区补了 `pb-2`，末行不会贴着圆角）。

**2. 空出来的空间分给会话区**

- 左栏：会话列表从「列表 + 底部卡」变成整列铺满，同样的窗口高度能多显示约两行会话，
  长列表滚动时也不会再被一张卡挤掉可视范围。
- 对话区：消息列 `48.75rem → 52rem`、输入区与用量/后台任务条 `51.25rem → 54.5rem`，
  大窗口下正文不再是一条窄柱；两者仍保持「输入区比消息列宽 2.5rem、内部左右各 1.5rem 内缩」
  的关系，文字左右边界继续对齐。
- 窄窗口不变：三段都是 `max-w` + `mx-auto`，宽度只在大屏才生效；720 / 900 / 1080 / 1440
  四档实测 `scrollWidth == clientWidth`，没有横向溢出。

**3. 设置页的「运行时」整块删除**

- 导航里 `运行时` 一项、对应的设置面板（Python 脚本 / 工作目录 / 限制 / 环境隔离 / 审批
  五行只读信息）以及 `SectionKey`、`IconTerminal` 导入一并删除；
  分组变成「功能：模型与运行、审批与安全」——不再留下点进去空一屏的死入口。
- 面板里原本只是「展示」的运行时常量与审批勾选状态仍可在「审批与安全」里看到与修改，
  后端 `code.run_python` 的运行时能力不受影响（删的是设置页的只读展示）。

### 变更（2026-10-29 第五十三轮：加号面板瘦身 —— 去重、悬停展开、纯黑底）

**1. 删掉面板内部的「审批策略」**

- 加号右边的胶囊本来就是审批策略的常驻入口，面板里再抄一份（还带三行说明）既占高度，
  又让人怀疑「两边是不是不一样」。现在面板只保留一份入口：胶囊。
  面板里那一组的 props、图标、说明文案一并删除，状态仍由外层同一份 `approvalMode` 持有，
  审批功能一行没少。

**2. 产物格式收成一行，悬停才展开**

- 新增 `ComposerMenuGroup`：折叠时是一行「图标 + 分组名 + 当前值 + 箭头」，
  指针移上去才在右侧弹出二级面板选四项；选完即收起，箭头会给出轻微位移反馈。
- 交互细节：鼠标从行移到二级面板要跨 6px 间隙，留 160ms 宽容时间，不会「一移就没了」；
  触屏点一下也能开、键盘 Tab 到该行同样展开（`aria-haspopup` / `aria-expanded` 齐备）；
  Esc 逐层退出（先收二级面板，再收整张菜单）；展开时按视口边缘自动内收，贴着屏幕也不裁切。
- 面板高度从 ~650px（含审批三行）降到 183px，只剩五行；
  `max-h + overflow-y-auto` 一并去掉——面板不再需要滚动，二级面板也不会被容器裁掉。
- 当前值用新的 `OUTPUT_FORMAT_COMPACT`（Word 文档 / PDF 文档 / Excel 表格 / 纯文本）：
  完整标签带后缀括号，会把左侧分组名挤成「产物…」。

**3. 面板底色改成纯黑**

- 面板 `bg-black`（#000000），去掉原来偏亮的灰黑底。纯黑底上沿主题令牌会读不出字，
  所以在 `tokens.css` 新增 `.menu-on-dark`：就地换一套亮色令牌（文字、描边、悬停底色、品牌蓝），
  子元素继续写语义类，浅色/深色主题下都保持可读。二级面板用 #0b0c0e 比纯黑亮一档，
  靠明度差 + 描边分层。

### 修复（2026-10-29 第五十二轮：下载只能一次 / 恢复卡片式外壳 / 圆角统一调柔）

**1. 同一份产物只能下载一次 —— 改成每次点击都重新取一份文件**

- 原因不是后端（连发三次请求都是 200 + 完整 37 KB），而是前端的取文件方式：
  `window.open(下载地址)` 对着「附件」响应会顺手留下一个空白标签页，连点几次就被浏览器
  按弹窗拦掉——用户看到的就是「第二次点击没反应」；而 `<a href download>` 能否重复落盘
  取决于各家浏览器的缓存去重策略，前端既控制不了也给不出反馈。
- 新增 `shared/lib/download.ts` 的 `saveRemoteFile()`：`fetch(cache:'no-store')` → Blob →
  **每次新建** objectURL → 点一下 `a[download]` → 1 秒后 `revokeObjectURL`。
  每次点击都是「一个新文件」，点几次就落盘几次；objectURL 用完即回收，不会把整份文件
  长期挂在内存里，也不会出现「第二次指向已失效地址」。
- 四个入口统一走它：对话交付卡（由 `<a>` 改成按钮，下载中显示「保存中」）、产物中心列表、
  右栏产物行、预览弹窗。成功给「已开始下载《文件名》」，失败给具体原因，不再静默。

**2. 恢复卡片式布局**

- 外壳回到 `p-2.5 + gap-2.5` 的卡片式：左栏、对话区、右栏各自是 `rounded-panel + 描边 + 投影`
  的独立卡片，间距与内边距回到上一版口径；`--spacing-rail` 回到 16.5rem。
- `.window-inset-top` 恢复「标题栏高度 - 外壳 10px」的让位写法，窗口按钮不会压住面板内容。

**3. 圆角统一调柔**

- token 收成五档：`xs 6px`（复选框/行内代码）、`chip 8px`（类型角标）、`control 10px`
  （按钮/输入框/菜单行/提示气泡）、`card 14px`、`panel 16px`。
- 原来散落各处的 `rounded-[4px]/[5px]/[6px]/[7px]/[10px]` 全部换成语义 token，
  卡片、按钮、标签、输入框的圆角从此只有一个来源；结构与配色一个没动。

### 变更（2026-10-29 第五十一轮：输入区入口收拢到加号 + 增强提示词）

**1. 「文档类型」不再是独立入口，收进加号菜单**

- 加号菜单新增分组「产物格式」：四项（docx / pdf / xlsx / txt）各带类型图标、
  当前项打勾、与首个素材同格式的那项标「同素材」。选中即写入 `outputFormat` 并收起菜单，
  走的是和「添加文件 / 审计用量」完全一致的菜单项路径（同样的行高、hover、图标尺寸）。
- 底部工具栏删除独立的产物格式下拉（`aria-label="产物格式"` 的那颗胶囊不再存在），
  工具栏从「+ / 格式 / 审批 / 技能」变成「+ / 审批 / 技能」，入口不再重复。

**2. 审批策略也进菜单，但加号右边保留一颗胶囊**

- 菜单新增分组「审批策略」：三项各带一句说明（始终询问 / 按需确认 / 全部允许），当前项打勾。
- 加号右侧保留紧凑胶囊并**紧贴加号**：这是安全设置，用户需要一眼看到「Agent 现在能自己
  干到什么程度」，完全藏进菜单会让人不敢发任务。两处读写同一份 `approvalMode`，不会各说各话。
- 菜单加了 `max-h` + 滚动，小屏展开不会被窗口边缘截断。

**3. 新增「增强提示词」**

- 后端 `POST /api/v1/prompts/enhance`：把一句需求补成「任务 / 输出格式 / 篇幅 / 要求」，
  真实模型改写时保留原意、不新增事实；**没配模型 / 超时 / 模型回了废稿**时退回本地规则版，
  并在 `source`（model | rules）与 `note` 里说清来源——按钮不能变成报错入口。
- 前端输入区右侧星形按钮：hover 提示「增强提示词」、请求中显示环形进度并置 `aria-busy`、
  空输入把焦点送回输入框、失败保留原文并说明原因、成功后替换文本并聚焦。
- 提示条新增 `tone`：成功用品牌色 info，不再复用警告黄（「已增强」画成警告色会让人以为出错）。
- 校验：`text` 1–4000 字（全空白 400、超长 400），`output_format` 只作改写提示，不改变产物。

**4. 测试与契约**

- 后端 +24 条（增强器单元 16：清洗/规则/两种来源/失败降级；接口语义 8：空白/超长/坏 JSON/多余字段），
  全量 `1324 passed / 42 skipped`。
- 前端 +10 条（菜单 5：选项/切换/同素材/审批/独立入口已移除；增强 5：空输入/成功/规则兜底/失败/加载态），
  全量 `1171 passed`；tsc / eslint / prettier 干净。
- `contracts/openapi.v1.json` 与 `frontend/src/shared/api/generated/schema.d.ts` 重新生成
  （54 条路径 / 66 个操作）。

**5. 涉及文件**

- 后端：`api/v1/prompts.py`（新）、`services/prompt_enhancer.py`（新）、
  `api/v1/router.py`、`api/v1/schemas.py`、`tests/unit/test_prompt_enhancer.py`（新）、
  `tests/api/test_semantics_prompts.py`（新）。
- 前端：`features/workbench/components/Composer.tsx`（菜单重写 + 增强按钮）、
  `features/workbench/api/prompts.ts`（新）、`components/Composer.test.tsx`、
  `components/EmptyState.tsx`（文案改成「在输入框左侧的 + 里改选」）。
- 契约：`contracts/openapi.v1.json`、`frontend/src/shared/api/generated/schema.d.ts`。

### 变更（2026-10-28 第五十轮：交付形态改成单文件 exe）

**1. 别再发 248 MB 的整仓 zip：改成 37 MB 的单文件 exe**

- 新增 `make exe`（`packaging/office_agent.spec`，PyInstaller `--onefile`），
  产物 `dist/Office Agent.exe`：双击即用，**对方不用装 Python，也不用装 Node**。
- 体积对比：整仓 zip **248.6 MB**（里面躺着 310 MB 的 `frontend/node_modules` 和 199 MB 的 `.venv`）
  → exe **36.6 MB**（只带运行时真正 import 到的依赖 + 1 MB 的前端构建产物）。
- 不加 UPX：省不了多少体积，反而常见杀软误报。

**2. 打包安全：资源根与数据根拆开（核心改动）**

- 新增 `backend/app/core/paths.py`：`RESOURCE_ROOT`（只读资源：前端 dist、提示词、技能库、
  迁移脚本）与 `DATA_ROOT`（可写数据：SQLite、上传、产物、模板、`.env`）。
  源码态两者都是仓库根（行为不变）；打包态资源根 = exe 解压目录，数据根 =
  `%LOCALAPPDATA%\Office Agent`（`OA_DATA_DIR` / `--data-dir` 可覆盖）。
- 不拆的后果很隐蔽：`--onefile` 每次启动解压、退出即删，数据写进去就是
  「今天用得好好的，明天打开全没了」，而且没有任何报错。
- 连带调整：`config.resolve_path`（资源）/ `resolve_data_path`（数据）分工，
  `build_database_url`、`uploads/artifacts/trash/templates/feedback`、`.env` 落数据根；
  `Settings.frontend_dist_path` 仍走资源根。`project_service.project_root`、
  `ModelService.workdir()` 跟数据根走；打包态跳过 `git rev-parse`（少 fork 一个进程）。

**3. 打包入口 `scripts/app_entry.py`**

- 与 `scripts/launch.py` 分工明确：后者给「拿到源码的人」（建 venv / 装依赖 / 构建前端），
  前者给「只拿到一个 exe 的人」——只做：备好数据目录与 `.env`、挑空闲端口、
  等服务真能访问了再开浏览器、起服务。
- 参数：`--port` / `--no-browser` / `--data-dir` / `--show-data-dir`；
  已在运行时不再起第二个进程（与启动脚本一致）。

**4. 测试与文档**

- 新增 `backend/tests/unit/test_paths.py` 8 条，把「打包态数据根 ≠ 解压目录」钉成测试
  （含 `OA_DATA_DIR` 覆盖、Settings 各路径归属、入口首次复制 `.env` 且第二次不覆盖）。
- README 新增「给别人一台电脑用：打包成一个 exe」小节与 `make exe` 命令表；
  Makefile 新增 `exe` 目标（前端未构建时先构建，缺 PyInstaller 时自动装）。
- 后端全量：`1300 passed / 42 skipped`（新增 8 条）；ruff check + format 通过。

**5. 顺手修一条时红时绿的用例**

- `test_pin_moves_thread_to_top` 原断言「取消置顶后它就不在第一」：排序是
  `pinned DESC, updated_at DESC, id DESC`，而 `updated_at` 只到秒、`id` 是随机 uuid——
  同一秒内的先后由随机 id 决定，于是全量跑三次里红了两次。
- 改成确定性写法：另建一条会话，跨秒后再更新它（时间戳严格更晚），断言这条排第一、
  被取消置顶的那条仍在列表里。连跑三次全绿。

### 变更（2026-10-28 第四十九轮：收尾答复收成一张结论卡）

**1. 收尾答复有了硬约束，不再「把过程也写一遍」**

- `real_engine.py` 新增 `REPLY_RULES`，作为系统消息的**最后一段**下发（越贴近生成位置越管用）：
  固定「结论 / 依据 / 下一步」三段、全文约 120 字、依据最多 3 条且每条 ≤25 字。
- 明令禁止：复述素材内容与原文、列读过哪些文件、报字数/耗时/步骤数/token、
  解释自己的思路、写「我不能编造」这类自我说明、列 1/2/3 多选菜单。
- 附一条合格示例；`system.md` 同步到同一套说法（v1.4.0 → v1.5.0），避免两处口径不一致。
- 实测（真实 deepseek，素材与需求不匹配的会议纪要任务）：**194 字 → 119 字**，
  原文摘抄与"本轮已生成…"的自我总结都消失了。

**2. 兜底补生成不再与结论互相打脸**

- 模型已明确说「无法 / 做不了 / 缺少要素」时，内核不再补 `doc.generate_report`：
  结论说「本轮没有产出文件」、下面又冒出一份文件，用户只会觉得前面那段是白说的。
  新增 `MODEL_REFUSAL_MARKERS` 与 `_model_refused()`，跳过时记 `kernel_fallback_skipped_refused`。
- 兜底说明改成先补生成、再说话，于是能带上文件名，且只讲结果：
  「已补生成《观秋_会议纪要.docx》，可在产物中心下载。」——原来那句
  「模型未产出文档，内核按任务要求自动补生成 TXT 产物」是运行日志，不该出现在结论区。

**3. 测试**

- `tests/unit/test_real_engine.py` 增 6 条：约束排在系统消息末尾、约束含硬指标、
  `system.md` 与本约束口径一致且版本为 1.5.0、兜底说明只说结果并带文件名、
  模型拒绝时不再补生成。

### 变更（2026-10-28 第四十八轮：2461 条用例的接口测试矩阵）

**1. 新增后端接口矩阵 `backend/tests/api/`（977 条）**

- 覆盖运行时 OpenAPI 的 53 条路径 / 65 个操作，分四层：
  协议层（310，路由/错误体/trace/坏输入/方法不允许）、
  语义层（191，会话·上传·运行·审批·产物·设置·模型·模板·技能·存储·项目）、
  模糊层（476，畸形 id / body / query，只断言不 5xx）。
- 进程内 `TestClient`，单条 3–5ms；一份 session 级种子（8 轮真实 mock 运行产出的产物）。
- 安全阀：技能目录复制到临时区并在收尾比对仓库目录；会拉起系统窗口或写 `.env`
  的端点标记为 `ext`，只打错误路径。
- 新增接口只需在 `tests/api/matrix.py` 的 `OPS` 加一行，四组用例自动派生。

**2. 前端补 HTTP 错误矩阵 `src/shared/lib/api.matrix.test.ts`（80 条）**

- 状态码 × 响应体形态的笛卡尔积：9 个 4xx × 5 种 body、4 个 5xx × 5 种 body，
  外加取值优先级（标准体 / detail / HTML / 空体）、2xx 边界、连通性广播、请求构造。

**3. 矩阵跑出来后修掉的缺陷**

- **坏 JSON 请求体 500 → 400**：`RequestValidationError.errors()` 的 `input` 是原始 bytes，
  直接塞进 JSONResponse 会 `TypeError`，于是「格式写错」被报成「服务内部错误」。
  新增 `_jsonable()` 做安全转换。
- **全空白「技能想法」不再生成垃圾技能**：`idea` 入口 `strip()` 后为空直接 400。
- **项目文件列表补上 `.md`**：接口描述一直写着支持 md，实现里漏了。

### 变更（2026-10-28 第四十七轮：全站底色收成一层 + 桌面端顶部不再空一条）

**1. 页面之间不再「换一层底色」**

- `--color-shell` 与 `--color-canvas` 同值（深色 `#101317` / 浅色 `#f3f5f9`）：
  工作台外壳、子页面底色、窗口最外沿是同一个色，从工作台切到审计/设置时整扇窗口不变色。
- 子页面顶栏（`PageShell` / `PlaceholderPage` / `ProjectPage`）从 `bg-surface`
  改回 `bg-canvas`：标题栏区 → 顶栏 → 内容区连成一片，只剩一条 1px 描边分隔。
  上一版顶栏比页面亮一档，最大化窗口里会看到「顶部一条亮带 + 下面更暗」的拼接感。
- `theme-color`（PWA 标题栏/状态栏、`manifest.theme_color`）统一改成页面底色。
  它以前是更深的壳色，装上桌面端后屏幕上沿会多出一条「另一套配色」的横带。
- 面板层级不再靠底色深浅，改由 `border-line` + `shadow-panel` 承担。

**2. 桌面端顶部空隙**

- 工作台外壳不再整体下移一个标题栏高度，改成四边同样的 10px；窗口按钮那一条
  交给各面板内部的 `.window-inset-top`（`max(--titlebar-h - 10px, 0)`）。
  面板因此**贴到窗口顶沿**，标题栏下面那条空档消失，而面板里的按钮/标题
  仍落在 — □ ✕ 下沿之下（网页态 `--titlebar-h` 为 0，规则自动失效）。
- 左栏顶部内边距 `pt-2.5 → pt-2`；`ProjectPage` / `PlaceholderPage` 补上标题栏让位
  （这两页原来没有，桌面端里顶栏按钮会钻到窗口按钮底下）。

**3. 顺手修掉的回归**

- 供应商显示名只对 deepseek 改成 `deepseek harness`；qwen / glm / openai 恢复
  「通义千问 / 智谱 GLM / OpenAI」（上一轮误把所有显示名都压成了小写标识，
  「去充值」菜单也跟着变成 `qwen`，e2e 里 `/DeepSeek/` 断言因此失败）。

### 变更（2026-10-28 第四十六轮：让模型替你写技能 + 新增 WorkBuddy 供应商）

**1. 导入技能多一条「说一句就让模型写」的捷径**

- 新增 `POST /api/v1/skills/draft`：`{idea}` → 一份**可直接导入**的 SKILL.md
  （`markdown/name/title/description/triggers/model/source/note`）。接口不落盘，
  前端把它当本地文件走既有的 `/skills/import`，所以「模型写的」和「手写的」是同一条入库路径。
- 后端 `services/skill_drafter.py` 负责脏活：剥掉 ``` 围栏、按 `key: value` 解析 frontmatter、
  补齐 `name/title/description/triggers`、过滤非法的 `category/icon`、同名自动加 `-2` 后缀、
  正文压在 8000 字内。模型没配上（演示模式 / 无 Key / 调用失败 / 返回空）时降级成本地骨架
  （`source=local` + 一句人话说明），不让入口整块消失。
- 「做一个自己的技能」弹窗顶部加一块蓝色捷径：一句话输入 + 「让模型写一张」→ 就地预览
  （标题、生成模型、正文、建议）→「就用这张」才写盘。原来的三步流程原样保留。

**2. 新增 WorkBuddy 模型供应商（接口地址由用户自带）**

- `workbuddy` 进 `PROVIDER_FACTORIES` / `DEFAULT_MODELS`（占位 `workbuddy-chat`）/
  `API_KEY_ENV`（`WORKBUDDY_API_KEY`）/ `_KNOWN_PROVIDERS`，字段 `workbuddy_api_key`、
  `workbuddy_base_url` 同步进 `.env.example`。
- **故意不写默认 Base URL**：接口地址按账号给，写死一个猜来的域名只会让「测试连接」永远失败。
  `PROVIDER_DEFAULTS["workbuddy"] = ""`，且 `provider_base_url()` 不再把未知供应商回落到 OpenAI。
- 模型列表新增「接口」一栏：显示当前地址，空着就写「接口地址待填」并给「填接口」；
  新增 `EndpointModal`（地址只收 http(s) 绝对地址、可改模型名、保存走已有的 `POST /models`）。
  地址没填时点「添加 Key」会先看到黄色提醒，而不是保存后吃一个 400。
- 缺地址时的 `POST /models/{id}/test` 返回 `ok=false` +「还没填接口地址…」，不抛 400；
  `configured` 同时要求 Key 与地址，`real_model_configured` 也补上地址判断。

**3. 修掉「改完地址要重启才生效」**

- provider 实例构造时把 base_url 拍成快照并缓存。新增 `ModelRouter.reset_providers()`，
  `SettingsService._apply()`（设置保存、启动时套用 DB 覆盖都会走）末尾调用它，
  同时清空探测缓存与熔断状态——它们描述的是旧地址的健康状况。

**4. 供应商显示名**

- 界面统一走 `providerLabel()`：`deepseek` 显示为 **deepseek harness**（标识与配置键不变），
  WorkBuddy 显示为 `WorkBuddy`。`PROVIDER_CONSOLES`（「去充值」菜单的数据源）不收录 WorkBuddy
  ——它没有可跳的开放平台页，`KeyRefModal` 改为显示「Key 由你的账号提供」。

**契约与测试**

- `contracts/openapi.v1.json` 重导（**53 路径 / 65 操作**），`schema.d.ts` 重生成；
  `docs/api.md` 补 `/skills/draft` 与 WorkBuddy 段落。
- 新增 `tests/unit/test_skill_drafter.py`（10 条，含「模型输出必须能被真实 import 落盘」）、
  `tests/integration/test_skills_draft_api.py`（4 条）、`test_model_router.py` 的缓存刷新回归；
  前端新增 `ModelListCard.test.tsx` / `EndpointModal.test.tsx` 与 `SkillImportGuide` 的草稿用例。

### 修复（2026-10-28 第四十五轮：桌面端右上角被 — □ ✕ 压住）

- **根因一（让位失效）**：`applyTitlebarInset()` 量不到高度时写死内联 `--titlebar-h: 0px`。
  内联样式优先级高于样式表，把 tokens.css 里 `env(titlebar-area-height)` 的兜底永久压住；
  而个别 Chromium 在 overlay 刚生效时 `getTitlebarAreaRect().height` 正是 0。
  现在改成：量到正数才写内联，量不到就删掉属性，交给 CSS 的 `env()`。
  同时 `--titlebar-h` 的默认值从 `0px` 换成 `env(titlebar-area-height, 0px)`——
  JS 只负责「量得更准」，不再是唯一来源；overlay 模式下再兜一层 `max(…, 32px)`。
- **根因二（浮层没让位）**：右栏抽屉 / 弹窗 / 审计弹窗都是 `fixed inset-0`，坐标相对窗口
  而不是外壳，于是面板顶边和「本次会话」一行直接钻到窗口按钮底下（窄窗口最明显）。
  三处容器都加上 `padding-top: calc(var(--titlebar-h) + 原有内边距)`；遮罩背景仍铺满整屏。
- 回归：单测锁「量到 0 时必须清掉内联变量」；e2e 锁窄窗口抽屉与弹窗的顶部位置。

### 变更（2026-10-28 第四十四轮：服务断开时界面自己说清楚）

- **背景**：用户关掉黑窗口后发现桌面端还能用，以为两者独立。真实原因是当时还有另一个
  `launch.py --no-browser` 进程在跑（12:22:56 起）。桌面图标只是浏览器窗口，服务一停，
  任何请求都失败，但界面只会弹一句「无法连接后端」，看起来像 bug。
- 新增 `shared/lib/backend-status.ts`：HTTP 层被动上报在线/离线（收到任何响应就算在线，
  fetch 直接失败才算离线；**超时和主动取消都不上报**——长任务慢不等于服务没开）。
- 新增 `ServiceDownBanner`（挂在 `App` 里、全站生效）：顶部一条提示「本机服务已断开，
  这个窗口暂时用不了 / 桌面图标只是个窗口，真正干活的服务要在后台跑 / 双击
  `启动 Office Agent.cmd`，等出现「启动完成，可以用了」再点重试」，带「重试」按钮
  （`GET /health` 确认恢复后自动消失，不用刷新）。只占顶部一条，不遮住已加载的内容。

### 文档（2026-10-28 第四十三轮：说清「黑窗口能不能关」）

- README「双击启动」补一张对照表：窗口写「启动完成，可以用了」= 服务本体，关掉等于退出程序；
  写「已经在运行，不用再开一个」= 只是探测窗口，关掉无影响。
- 点明桌面图标（含安装出来的窗口）是浏览器窗口，指向 `http://127.0.0.1:8000`、不含服务端：
  服务停了它就是「无法访问此网站」，重启电脑后需要重新双击一次启动器。

### 变更（2026-10-28 第四十二轮：双击真的能启动——修掉「点了没反应」）

- **根因**：上一轮的 `.cmd` 靠 `where py` / `where python` 找 Python。这台电脑没有 `py`
  启动器，`where python` 命中的是 Microsoft Store 的转发存根
  （`python.exe → AppInstallerPythonRedirector.exe`）：它不打印任何东西、直接返回 9009，
  于是批处理只剩 `pause` 的「Press any key to continue . . .」——看起来就是双击没反应。
- **修法**：按「不依赖 PATH」的顺序找，每个候选都要真能 `import sys` 才算数：
  项目自带 `.venv\Scripts\python.exe` → `py -3` → PATH 里的 `python`（`find /i "WindowsApps"`
  跳过商店存根）→ `%LocalAppData%\Programs\Python`、`%ProgramFiles%`、`%ProgramFiles(x86)%`
  下的 `Python3*`。找不到才提示装 Python，并按任意键才关窗口。
- **中文提示不再塞进批处理**：改成 `scripts/messages/{no-python,crashed,no-launcher}.txt`
  （UTF-8 无 BOM），批处理用 `type` 打印、`pause >nul` 静音等待。批处理保持纯 ASCII
  （cmd.exe 按字节读文件，混中文会把下一行读坏），文案改动不用碰脚本。
- **地址一定看得见**：启动完成后打印「浏览器地址：http://127.0.0.1:端口」，并把同一个地址
  写进窗口标题栏（`SetConsoleTitleW`）；端口被占自动往后换时，显示的是**实际用的**端口。
  「已经在运行」也走同一条提示，不再一闪而过。
- **不再闪退**：`die()` 与未捕获异常都会打印原因、等按键，并以退出码 2 告诉批处理
  「已经等过」，避免连按两次。
- 顺带：`.command` 也优先用 `.venv/bin/python`；新增 `test_launcher_scripts.py` 11 条
  （ASCII / CRLF / LF / 查找顺序 / 跳过商店存根 / 提示文件编码 / `die()` 返回码与等待）。

### 变更（2026-10-27 第四十一轮：一键启动 + 单端口托管）

- **双击就能用**：仓库根新增「启动 Office Agent.cmd」（Windows）与「启动 Office Agent.command」
  （macOS），逻辑都在 `scripts/launch.py`。依次做四件事：查 Python 版本 → 备 `.venv` →
  装依赖（已装则跳过）→ 确认 `frontend/dist`（没有就用 npm 构建一次）→ 起服务、等真能访问再开浏览器。
  失败时给「哪一步、为什么、怎么办」，不是黑框一闪。
- **单端口托管**：新增 `core/static_site.py` 与 `SERVE_FRONTEND` 开关（默认关闭）。打开后由 FastAPI
  直接端出 `frontend/dist`，用户只访问 `127.0.0.1:8000`，**不需要 Node、不需要开两个终端**。
  规则：`/assets` 走 StaticFiles（带 ETag）；其它 GET 先找同名文件、找不到回 `index.html`
  （BrowserRouter 刷新 `/settings` 不 404）；`/api/*` 一律不接管（未知接口仍是 JSON 404）；
  解析后必须仍在 dist 内（`/../.env` 只会拿到首页）；入口 HTML `no-cache`。
- **端口冲突自己处理**：占用时自动往后找（最多 20 个）；已经在跑就直接开浏览器，不起第二个进程。
- **`--check` 体检**：`python scripts/launch.py --check` 逐项报告 Python / 依赖 / 界面产物 / Node / 端口，
  不启动服务——排错时不用猜。`make start` 与 README「只想用、不改代码」一节同步补上。
- 契约不变：静态路由 `include_in_schema=False`，`contracts/openapi.v1.json` 保持 52 路径 / 64 操作。
- 测试：`test_frontend_static.py` 6 条（根路径给界面、子路由不 404、静态文件与 ETag、接口不被兜底吞掉、
  目录穿越拿不到仓库文件、不开开关时根路径仍是 JSON）。

### 变更（2026-10-27 第四十轮：导入技能说人话、独立窗口标题栏融进外壳、设置页意见反馈）

- **「导入技能」改成照着做就行的三步**：原来的引导上来就是 `title / description / triggers /
  category / icon` 五个字段的含义，用户得先懂 frontmatter 才能动手。现在用「一张便签」的比喻开头，
  第 2 步直接给一份带高亮与旁注的示例文件（只标三处要改的行、外加「怎么做」的步骤），
  `category / icon` 收进「进阶（可以不看）」折叠区；主按钮「选文件导入」跟着第 3 步走，
  不再藏在底部工具条里。弹窗从 380px 加宽到 520px（`Modal size="md"`），正文超过窗口高度时自己滚，
  标题与底部按钮始终在。
- **输入框的技能弹层不再直接弹系统文件框**：和三处入口统一走同一个引导（`onImportGuide`），
  弹层自己先收起再开引导，避免两个浮层叠着。文案也从「导入 SKILL.md」改成「导入技能」。
- **独立窗口的标题栏融进外壳**：以 `standalone` 打开时，浏览器会画一条自己的标题栏（图标 + 名字 +
  窗口按钮），它在外壳的卡片面板之外、配色也不归界面管，看着像「网页被塞进了套子」。
  现在 manifest 声明 `display_override: ["window-controls-overlay", "standalone"]`，
  由 `shared/lib/titlebar.ts` 量出 `env` 之外的真实标题栏高度写进 `--titlebar-h`
  （监听 `geometrychange`，拖到另一块屏/改缩放会跟着变），工作台与 `PageShell` 的 `padding-top`
  吃这个变量，外壳底色一路铺到窗口最上沿，窗口按钮直接浮在壳色上；顶上补一条
  `.titlebar-drag-band`（`app-region: drag`）保住拖窗口。网页态变量是 0，布局与之前完全一致；
  不支持 overlay 的浏览器回落 `standalone`，老版本 Chromium 由
  `@media (display-mode: window-controls-overlay)` + `env(titlebar-area-height)` 兜底。
  `isStandalone()` 同时认 overlay 模式，装好的人不会再看到「安装桌面端」。
- **设置 → 关于 → 意见反馈**（新接口 `POST /api/v1/feedback`）：写一段话 + 选类型（遇到问题 /
  想要新功能 / 其他）+ 可选联系方式，勾选是否附带版本、引擎、窗口形态等环境信息（不含文档内容）。
  后端**不发信、不联网**：先写一条本机存档 `data/feedback/feedback.jsonl`，再把标题与正文拼成
  `mailto:` 链接交给系统邮件程序；开发者邮箱用 `FEEDBACK_EMAIL` 配置（默认留空 = 只存档，
  界面退化成「复制内容自己发」）。正文编码后超过 1900 字符会自动收短并置 `truncated=true`
  （存档里保留全文），避免邮件程序悄悄截断半句话。
- 契约：`contracts/openapi.v1.json` 重导（52 路径 / 64 操作），`schema.d.ts` 重生成。
- 测试：`titlebar` 单测 6 条（高度边界 / 封顶 / geometrychange / 无能力时不写内联变量）、
  `FeedbackCard` 5 条（空内容禁用 / 类型与内容透传 / 勾掉环境信息 / 复制到剪贴板 / 后端报错可见）、
  `test_feedback_service.py` 9 条 + `test_feedback_api.py` 3 条（存档、mailto 编码、超长收短、
  空内容拒绝、多条追加）；e2e 把「不声明 WCO」改成「声明 WCO 就必须自己让位」（断言
  `--titlebar-h` 与 `padding-top` 联动、拖拽区 `app-region: drag`），技能弹层用例改走引导弹窗。
  前端 1062 条单测、后端 332 条、e2e 35 条全绿。

### 变更（2026-10-26 第二十八轮：比赛版 UI 基础层——AI 语义令牌、Toast、焦点管理）

按 `competition-ui-style-plan-2026-10-25.md` 的提示词 1 落地，只动基础层，不改业务功能。

- **AI / 工具语义令牌**：新增 `--color-ai`（AI 产出：回复/思考/推荐）与 `--color-tool`（工具调用这类中性过程）
  两族（含 soft / line，深色各一套），分别对齐 brand 与 accent，保持「一个主强调 + 一个副强调」。
  顺手补了 `--color-accent-line`，把 Badge 紫色描边写死的 `#ddd6fe` 收进令牌（深色下不再是一圈突兀亮紫）。
- **动效常量**：`:root` 新增 `--dur-feedback`(160ms) / `--dur-enter`(220ms) / `--ease-out`，
  `.rise-in`、`.card-lift`、`.composer-glow` 里写死的时长全部改走变量。
- **prefers-reduced-motion**：末尾统一的 media 块把两个时长压到 1ms、循环动画停掉（caret / shimmer）、
  卡片悬浮位移取消——系统开了「减少动态效果」，全站动效一次关闭，不用逐个组件改。实测 `--dur-feedback`
  在 reduced 下由 160ms 变 1ms。
- **Toast 轻提示**（新增 `shared/ui/Toast.tsx` + `toast-context.ts`）：portal + fixed 挂 body、容器常驻
  （aria-live 区域必须先在 DOM 里，读屏才会播报）、危险提示用 `role=alert`、默认 3.2s 自动消失、
  同屏最多 3 条、卸载清计时器；没有 Provider 时 `useToast()` 静默降级，单独渲染组件不会崩。
  宿主挂在 `app/providers.tsx`，首个真实用法是「复制会话标题」——以前点了完全没反馈，现在成功/被拒都有提示。
- **Modal 升级为 Dialog 语义**：打开时焦点进弹窗容器（不是头部「关闭」，否则念不出标题、回车易误关），
  Tab / Shift+Tab 在弹窗内循环不外泄，关闭后焦点还给触发元素。不再另造一个 Dialog 组件。
- **图标**：补 `IconMic`（语音输入）、`IconVolume`（朗读）、`IconOptions`（多方案），共 54 个。
- 测试：Toast 8 条（aria-live 常驻 / 自动消失 / duration=0 常驻 / alert 语义 / 最多 3 条 / 卸载清计时器 /
  无 Provider 降级）、Modal 焦点 2 条、e2e 新增「复制标题弹轻提示」。

### 变更（2026-10-25 第二十七轮：产物中心只留产物、默认深色背景、导航提示缩短）

- **产物中心只列产物，不再混上传素材**：以前上传的 `cet4成绩.pdf` 和生成的 `cet4成绩.pdf` 并排躺在同一页，
  名字一模一样却一个是原料一个是成品，用户根本分不清。现在 `GET /artifacts`（含 `/artifacts/trash`）
  默认排除 `type=upload`，要连素材一起看带 `include_uploads=true`（或直接 `type=upload`，工作台取素材走的就是这条）。
  过滤下推到 SQL（`type != 'upload'`），总数与分页一起准，不是前端筛完再凑数；类型下拉也去掉「上传文件」。
- **默认深色背景**：以前没存过偏好时跟随系统，系统浅色就整个白底。现在没存过偏好一律按深色起步
  （顶栏/设置页改过就听本地的）。`index.html` 里加了一段首屏前执行的脚本 + 底色样式，
  先把 `html.dark` 与 `#141416` 定下来，避免 JS/CSS 到位前白闪一下；`html` 也铺了 `--color-canvas`，
  拖到顶/底的越界回弹不再漏白；`color-scheme` 改成 `dark light`，滚动条等原生控件跟着主题走。
- **「插件与技能」导航提示缩短**：从 24 字的长句收到「查看插件、添加技能」——
  气泡宽度只有 300px、超了会截断，条目本身已经写着「插件与技能」，没必要再复述一遍。
- 测试：后端 302 通过 / 1 跳过（新增 1 条：素材默认不进产物列表、`include_uploads` 与 `type=upload` 仍可查、
  回收站同口径）；前端 60 条产物用例（新增类型下拉无「上传文件」）；契约重导至 51 路径 / 63 操作。

### 变更（2026-10-25 第二十六轮：会话批量清理、输入框光晕、导航提示文案）

- **左栏「最近会话」支持批量清理**：标题行多了常驻的垃圾桶图标（不藏 hover——26 个会话逐个点 ⋮ 删太累），
  点进去进**选择模式**：整行变复选框、行首显示勾选态，标题行变成「已选 N / 本页 M」，
  底部出现「删除选中（N）」+「全选本页」+「选中全部 N 个」。
  选中集合**跨页保留**，所以「整个清理」是一次性的事：全选本页 → 翻页再全选 → 一次提交。
  删除必须点两次（第一次只把按钮变成「确认删除 N 个」并加红环），Esc 退出选择模式；
  选择模式下 Ctrl+D 不再删当前会话（「删的」和「选的」会打架）。
- **新增 `POST /threads/bulk-delete`**：`thread_ids`（1–200 个）→ `{deleted}`。
  仓储层一条 `UPDATE ... WHERE id IN (...)` 搞定，不逐条 `get`；不存在/已删的 ID 忽略不报错（重复调用幂等），
  空数组 400。逐个 DELETE 要发 N 次、中途失败会留下半删状态，所以走批量接口。
  前端按 200 个一批切块，「选中全部」按 100/页（后端分页上限）翻完全部页取 ID，最多 20 页防死循环。
- **输入框外缘光晕加强**：以前 hover 只是描边从 `line-strong` 变 `brand-line`（两个浅灰蓝，差一眼看不出来）。
  现在抽成 `.composer-glow`：hover 时描边用品牌色 + 4px 柔光环 + 外发光，聚焦时再加一档（5px / 26%）；
  用 `color-mix` 取品牌色透明度，深色主题同样成立。
- **「插件与技能」导航提示重写**：原来是「插件（工具能力）与技能（做法包），内置规范包一览」——
  两个括号夹名词、结尾一个「一览」，读着别扭也不说能干什么。改成「查看已启用的插件、添加技能，内置规范包也在这里」。
- 测试：后端 301 通过 / 1 跳过（新增批量删除 2 条：混合不存在 ID 只计真正删掉的、空数组 400）；
  前端 932 通过 / 42 文件（`SessionList` 新增 4 条：选择模式、全选本页 + 二次确认、跨页全选、空选禁用与 Esc 退出）；
  Playwright 22 条、tsc / eslint / prettier / ruff 干净；契约重导至 51 路径 / 63 操作。

### 变更（2026-10-25 第二十五轮：脚本真接进主链路、文档不再编造、右栏换成「本次素材」）

这一轮全部来自评审截图：**说的要和做的一致**。之前「接了 Python 脚本」只停在嘴上——思考过程里说要读素材，
成文时却套固定模板，产出里塞「完成了本周既定任务的梳理与交付」这种素材里没有的句子。现在按四件事改到位：

- **新增真跑脚本的工具 `doc.analyze_material`**（`backend/app/tools/builtin/analyze.py`，risk=low，只读不进审批规则）：
  起 `sys.executable -c` 子进程，用 python-docx / openpyxl / pypdf 读素材本体，返回**段落数、正文字数、
  标题层级、内嵌图片、表格、图注**与周报信号（`本周/进展/下周/计划` 是否出现在全文）；环境变量走白名单、
  带超时与输出截断，用 `OA_JSON:` 前缀回传。摘要会如实念数：「python 脚本解析完成：1 份素材 / 正文 7 段 / 246 字」。
- **mock 主链路真的调用了它**：`thinking(方法) → message → file.list → file.read → doc.analyze_material →
  thinking(为什么用这个模板) → brief → plan → 审批 → doc.generate_report → artifact.ready`。
  结构体检结果经 `ToolContext.material_facts` 传给成文工具（不塞进事件入参，避免工具卡体积爆炸）。
- **模板按素材自适应**：命中周报信号（含「本周/进展/下周/计划」）才用 `weekly`；否则落到 **`summary`「素材摘要」模板**
  （摘要 / 要点 / 素材构成 / 来源引用）。随笔类素材现在生成的是「素材摘要」，不会再顶着一个「工作周报」的壳子。
- **成文不再编造**：删掉 `doc.py` 里所有凑数句，素材里没有就直说「素材里没有『本周进展』这类内容，建议补充工作记录后再生成周报」；
  「关键数据」章节写的是脚本量出来的真实结构（份数/段数/字数/图片/表格/图注）；图注行（`图1 …` / `照片《…》`）不再混进要点与引用；
  摘要句先去标点再做子串去重，不会同一句念两遍。实测随笔素材产出 5 个章节 100% 来自原文或脚本统计。
- **右栏删掉「本次运行」，换成「本次素材」**：耗时 / tokens / 花费 / 模型那块没人看（`RunDockStatus` / `LastRunInfo` /
  `toLastRun` 整套 dead code 一并删除）。现在底部固定本轮素材列表（文件名 + 字数 + 解析状态），标题右侧是合计字数。
  `selectMaterials(state)` 优先读输入区的 uploads，消息发出后回落到时间线里最近一条 `file.list` 的输出；
  `GET /threads/{id}` 追加 **`uploads`** 字段（只追加不改语义），切回历史会话也能直接恢复素材列表。
- **技能页排版对齐插件页**：删掉精选大卡、分类小标题那一整套特殊结构，两个 tab 共用同一节奏——
  一行「标题 + 数量 + 右侧统计」+ 一片 `auto-fill minmax(340px,1fr)` 网格，条目一律「图标 + 标题 + 两行说明 + 右侧动作」。
  带角标的技能也直接平铺在列表里，不再另占一块。
- 顺带：删掉临时截图脚本 `frontend/e2e/tmp-shot.spec.ts` 与一次性素材 `data/走观秋.docx`；
  `docs/api.md` 的 paths/ops 计数从写死的 32/40 修到实际的 **50 / 62**，并补 tools 清单与 `uploads` 示例。
- 契约与测试：`contracts/openapi.v1.json` 重导 + `schema.d.ts` 重生成；新增 `analyze` 工具单测（只读不审批、图注过滤、
  脚本统计进「关键数据」、summary 模板用原文不用默认值）、集成测试（随笔素材先 analyze 再 generate、产物不得出现「本周进展」/
  「关键数据」章节、必须出现原文词、不得出现旧编造句）、`selectors` 3 条、`SkillsPage` / `RightPanel` / e2e 断言改写。
  后端 299 通过 / 1 跳过，前端 925 通过 / 42 文件，Playwright 22 条全过，ruff / tsc / eslint / prettier 干净。

### 变更（2026-10-25 第二十四轮：技能页升级成「插件与技能」扩展页）

- **一级 tab：插件 / 技能**：导航与页面标题改成「插件与技能」（左栏短标签仍是「技能」）。
  插件 tab 读运行时真实注册的工具（`GET /api/v1/tools`），按前缀归成 5 个能看懂的插件
  （文档生成 / 脚本加工 / 素材读取 / 产物清理 / 任务计划），卡片上直接标工具数与风险等级
  （含高风险工具就写「执行前需确认」）。工具是随应用发布、常驻启用的，所以只读、不放假按钮；
  后端以后加工具，这里自动多出一组，不用改前端。
- **去掉「已添加」整块区域**：技能库和已添加合成一片商店式列表（图标 + 标题 + 两行说明 +
  右侧动作，auto-fill 三列），省下一整块高度。已添加的行就地显示「已添加 ✓」，旁边是
  电源键（启用/停用）与移除（hover 出现，软删，技能库里随时能加回来）。
- **添加按钮自己说结果**：点「添加」后按钮就地变「已添加」，计数与系统提示词字数同步刷新，
  不再靠页头横幅确认。
- **内置规范包入口上移到工具条**（搜索框右侧的「内置规范包 7」按钮）：之前缩在列表最末尾，
  用户根本注意不到；点开仍是弹窗阅读器（左目录 / 右正文）。
- **精选位不再和列表重复**：带角标的两位占精选卡，列表里自动去掉这两条；一筛选就都回到列表。
- **切 tab 清空筛选**：两个 tab 的分类与搜索对象不同，切过去自动回到「全部」+ 空关键词。
- **右栏产物空态删掉「可以先让我做这些」三条示例**：那是输入框的活儿，放在产物栏里既占高度
  又抢注意力；现在只留图标 + 一句说明。`RightPanel` 的 `onUseSuggestion` 入参一并移除。
- 顺带：
  - 新增 `IconPuzzle` / `IconPower`（图标清单断言 49 → 51）；
  - 修掉一条脆断言：`test_api` 原本要求 `skills[0] == "weekly-report"`，界面上装过任何技能就挂，
    改成「包含 weekly-report 即可」（和上一轮 `test_health` 同类问题）；
  - `skills` 目录被界面测试装进去的 4 份副本已清掉，恢复成只有 `weekly-report`。
- 测试：`SkillsPage` 12 条（两个 tab、添加/启停、搜索与分类、精选不重复、插件分组与搜索、
  规范包入口位置与阅读器）、`RightPanel` 空态改断言；e2e 改 2 条（右栏空态、扩展页 tab 与插件列表）。
  前端 925 通过 / 42 文件，Playwright 22 条全过，后端 293 通过 / 1 跳过，ruff 干净。

### 新增（2026-10-25 第二十三轮：右栏从「产物独占」改成产物 + 本次运行两块）

- **右栏底部固定「本次运行」**：状态徽标（未开始 / 运行中 / 等待审批 / 已完成 / 失败 /
  审批被拒 / 已停止）+ 耗时、用量 tokens、工具调用次数、花费、模型，可折叠。产物列表只吃
  剩余高度——产物再多也不会把整栏占满，产物为 0 时也不至于只剩一片空白。
- **切到历史会话不再显示「未开始」**：选会话时顺带从审计（`/threads/{id}/audit` 的 `runs`）
  还原最近一次运行的用量（`toLastRun`，取 `started_at` 最新的一条），工具调用次数在历史里
  数不出来就显示「—」，不拿 0 冒充。
- **产物空态重做**：垂直居中的一小块（图标 + 一行说明 + 「可以先让我做这些」三条示例），
  点示例直接把文案填进输入框并聚焦、光标落末尾（只填不发，用户还能改）。原来是一行灰字贴在
  顶部、下面空一大片。
- **产物区底部加「查看全部产物 ›」**：右侧只列本次会话，跨会话去产物中心。
- 测试：`RightPanel` 8 条（空态示例回调、历史运行还原、折叠、审计入口）；e2e +1
  （右栏空态示例点了回填、底部「本次运行」常驻）。前端 912 通过 / 42 文件，Playwright 22 条全过。
- 顺带修掉一条脆断言：`test_health` 原本要求 `skills == ["weekly-report"]`，
  技能库装上任何技能后它必挂；改成「包含 weekly-report 即可」。

### 修复（2026-10-25 第二十二轮：规范包改弹窗阅读、PDF 预览不再自动下载、弹窗关闭键靠右）

- **内置规范包从「页面内两列铺开」改成弹窗阅读器**：入口仍是技能列表下面一行小字，点开后是
  左目录 + 右正文（用共享 Markdown 渲染，标题/列表/代码块都正常）。之前 7 段一起铺在页面上，
  一片细碎文字既看不清也把技能列表挤下去；现在页面保持干净。正文开头若与标题同名（`## 同名`）
  会自动去重，避免弹窗里出现两遍大标题。
- **PDF 预览不再自动下载**：`GET /artifacts/{id}/download` 增加 `inline` 参数（默认 false 保持
  「下载」语义），预览 iframe 改走 `?inline=1`，把 `Content-Disposition` 换成 `inline`，
  浏览器才会用内置阅读器打开。顺带在 `download_target` 里按扩展名兜底 Content-Type——
  上传时浏览器给的 `application/octet-stream` 会让 PDF 认不出来。
- **弹窗关闭键推到标题栏最右侧**：`IconButton` 带 tooltip 时会多包一层 span 做气泡锚点，
  `ml-auto` 传在按钮上推不开外层，所以关闭键一直贴在标题后面。新增 `wrapperClassName`
  给这层包装用，Modal 与审计抽屉的关闭键都改成 `wrapperClassName="ml-auto"`（实测距右边缘 15px）。
- 顺带：`Markdown` 组件从 `features/workbench/components` 移到 `shared/ui`，技能页与对话流共用一份。
- 契约与文档：`contracts/openapi.v1.json` 重导（50 路径 / 62 操作，download 多一个 `inline` 查询参数）；
  `docs/api.md` 补下载接口的 `inline=1` 说明。
- 测试：后端 +3（规范包 body 与 chars 一致、inline/attachment 两种 disposition、媒体类型兜底），
  前端规范包 3 条改写成弹窗断言（目录 + 正文 + 切换 + 关闭），PDF 预览断言 `?inline=1`。

### 新增（2026-10-25 第二十一轮：技能页改成技能商店，内置技能库可一键添加）

- **技能页按「技能商店」重排**：搜索框 + 分类筛选（全部 / 办公文档 / 表格数据 / 会议协作 /
  内容写作 / 文件处理）+ 两张精选位（必备精选、新功能推荐）+「已添加」+「技能库」两片网格。
  卡片是圆形分类色块图标 + 名称 + 描述 + 触发词，底部「分类 · 字数」和操作按钮，一屏能扫完。
- **新增内置技能库（后端 `app/skills_catalog/`）**：5 个贴合办公场景的技能——会议纪要、项目复盘、
  数据速览、文档质检、先立提纲；`SKILL.md` frontmatter 增加 `title/category/icon/badge` 四个
  展示字段（缺省回落 name / 空串）。
- **技能库里的技能「添加前不占提示词」**：新增 `GET /api/v1/skills/catalog` 与
  `POST /api/v1/skills/catalog/{skill_id}/install`（复制目录到 `app/skills/` 并默认启用；
  不存在 404、已添加 409）。实测加一个 591 字的技能，提示词从 1360 → 1972 字，不加就一直是 1360。
- **添加/启用/停用都是按钮**；移除技能的二次确认收成 ✓ / ✕ 两个图标（tooltip 说明），
  不再写「删除这个技能？」。输入框技能弹层同步显示展示名（周报写作），便于和技能页对上。
- `backend/app/skills/.trash/`（删除技能时的回收站）加进 `.gitignore`，删技能不再弄脏工作区。
- 契约与文档：`contracts/openapi.v1.json` 重导至 **50 条路径 / 62 个操作**；`docs/api.md` 补两条
  技能库接口与 `/skills` 新字段；`backend/README.md`、`README.md` 扩展点 E4 同步。
- 测试：后端 +3（技能库列表含元信息与 installed 标记 / 安装后进提示词 / 未知与重复安装报错），
  前端 `SkillsPage` 重写为 8 条（分区、分类筛选、搜索、添加、精选位、启停、规范包），
  e2e +1（技能页两片分区 + 搜索空态）。

### 变更（2026-10-25 第二十轮：删除确认去掉红字，只留带提示的图标）

- **会话 ⋮ → 删除、项目 ⋮ → 移除的确认条不再有「删除？」「移除？」红字**：这两个词只是把
  本来就明显的动作又说一遍，还把浮层撑宽、压住会话标题。现在确认态只有 ✓ / ✕（会话）和
  垃圾桶 / ✕（项目），含义由各自的 hover 提示说明（确认删除会话 / 取消删除、确认移除项目 / 取消移除）。
- **顺手修掉一个一直存在的颜色 bug**：`IconButton` 基类写死 `text-muted`，外部再传
  `text-danger` 只是同权重覆盖，最终谁生效看 Tailwind 产出顺序——实测危险图标一直是灰的，
  之前靠红字撑着才没被看出来。现在 `IconButton` 增加 `tone="danger"`，红字去掉后确认键仍然是红的
  （hover 走 `danger-soft` 底色）。
- 测试：会话用例改为断言确认态只有「确认删除会话 / 取消删除」两个图标按钮、没有「删除？」文字；
  Ctrl+D 直接删的用例同步改成断言不出现确认按钮。

### 变更（2026-10-25 第十九轮：顶栏去掉「审计」按钮）

- **顶栏那个「审计」按钮删了**：它跟主题切换、右栏开关挤在右上角，而它要打开的又是「这一次会话
  的审计记录」——本身就是上下文动作，挂在右栏标题的「本次会话」旁边才对。现在顶栏右侧只剩
  主题切换 + 右栏开关两个图标。
- 审计入口收敛为两处：右栏「产物 / 本次会话」旁的小盾牌（未选会话时置灰），以及左栏「更多 ›
  审计用量」（跨会话的总览页）。
- `StatusBar` 随之去掉 `auditEnabled` / `canAudit` / `onOpenAudit` 三个 props，不再为一个按钮
  拉三条属性穿透；测试改成断言顶栏没有「审计」按钮、右栏入口仍在。

### 新增（2026-10-25 第十八轮：内置规范包改成一行文字入口，不再单占卡片）

- **规范包不再是一张卡片、也不占网格里的一格**：上一版给了它和技能同款的外壳，收起时右侧空半格、
  展开时又横跨整行，都占地方。现在它就是技能列表下面一行小字——「内置规范包 7 段 · 每轮按需求
  自动匹配 1–2 段，不常驻 ›」，想看明细点这行字即可（像「查看详情」），再点收起。
- 明细也不再套框：两列铺开，每条是「标题 + 触发词 + 字数」，收起后整块只剩那一行。
- 测试：`SkillsPage` 第一条改为断言规范包入口不在网格里、也没有 `article` 外壳；折叠/展开用例不变。

### 新增（2026-10-25 第十七轮：输入框锁定状态的提示提亮）

- **锁定态（任务运行中 / 等待审批）的提示语不再是最淡的灰**：这两句其实是在告诉用户
  「现在能写，但会排队」/「先去确认审批」，用 `faint` 灰几乎读不出来。现在按状态着色——
  运行中用品牌色（深蓝 / 暗色下亮蓝）、等待审批用警示色（琥珀），一眼能分清是「状态说明」
  还是普通占位文案。
- **空闲态占位提示也从 `faint` 抬到 `muted`**：对比度不低于正文的辅助信息，不用凑近看。
- 底部「演示环境：产物只写入本地目录，不外发」同样提亮一档（`faint` → `muted`）。
- 去掉 textarea 的 `disabled:opacity-70`：真禁用时整体降透明度会把提示压得更暗，与「提示要看得清」相反。

### 新增（2026-10-25 第十六轮：右栏产物行再收成单行、空态不再铺大框）

- **产物行只留「图标 + 文件名」**：上一版虽然改了列表，但第二行的「类型 · 大小 · 时间」仍把行高
  撑到 40px，一屏放不下几个文件。现在一行 36px——类型色块图标 + 文件名（超长省略号）+
  有运行用量时右侧的 tokens；类型/大小/时间/花费全部收进 hover 提示，需要时看一眼，不占版面。
  预览/下载仍是 hover 浮出的图标按钮，不占行宽。
- **空态不再是一个占满整栏的虚线大框**：没有产物时就一行灰字「暂无产物，文档生成完成后会出现在
  这里」，像空列表而不是「没加载出来的区域」。
- 测试：`ArtifactCard` 改为断言「列表里只有文件名、元信息在 title 里」；`RightPanel` 断言空态是
  一行 `<p>`、不带虚线框。

### 新增（2026-10-25 第十五轮：技能改卡片网格，一个技能不再横占整行）

- **一个技能不再占满整行**：原来是「一行一条、横着铺满 1200px」，一个技能就吃掉半屏宽度。
  改成和右栏产物同量级的卡片（实测约 300px 宽），用 `auto-fill` 网格铺开——1280 宽一行四张，
  窗口变窄自动减列；技能只会越装越多，多到十几个也只是往下长，不再是又长又空的列表。
- 卡片按窄宽度重排：图标 + 名称（超长省略号截断，不挤掉徽标）+ 启用状态；描述最多两行；
  触发词只露前 3 个（其余折成 +N）；底部「提示词 N 字 + 启用/停用」用 `mt-auto` 贴底，
  同一行卡片操作区对齐。
- 删除确认收进卡片内：底部临时换成「删除这个技能？ 删除 / 取消」，不再额外撑出一行按钮。
- 内置规范包仍是同一片网格里的同款卡片（折叠时只占一格）；展开时横跨整行列明细，双列排布。
- 测试：`SkillsPage.test.tsx` 第一条改为断言网格布局（`auto-fill`、技能卡是网格直接子项、
  规范包在同一网格里）。
- **会话菜单的「删除」不再标 Ctrl+D 提示**（用户反馈：这行提示没用）。快捷键本身仍可用
  （按 Ctrl+D 仍是直接删、不弹确认），只是菜单里不再标；置顶 / 重命名两项的提示保留。

### 新增（2026-10-25 第十四轮：产物区改紧凑列表、技能与规范包同框、弹出菜单不再被裁切）

- **右栏产物改成文件列表**：原来一个产物一张大卡（类型徽标一行、预览按钮一行、tokens 一行），
  四个文件就要滚屏。现在一行一个文件——类型色块图标 + 文件名（tokens 靠右）+ 一行灰色元信息；
  预览/下载是 hover 时浮在右侧的图标按钮，**不占行宽**，文件名能用满整栏；单击文件名同样能预览。
- **技能与内置规范包同框**：规范包不再单独成一节，收进技能卡片的同一个框里（框内分隔线分段、
  默认折叠）。列表项铺满整行，「只有 1 个技能时右边空半屏」的问题一并消失。
- **启用/停用改成按钮**：技能行的复选框换成「启用 / 停用」按钮——复选框只表达「当前是什么」，
  按钮直接表达「点了会怎样」；删除仍是 hover 出现的垃圾桶 + 二次确认。
- **修：弹出菜单被列表容器裁切**（用户反馈的 bug）。项目 ⋮ 与会话 ⋮ 菜单原来是行内的
  `absolute top-7 right-0`，落在 `overflow-y-auto` 的列表里，靠近底部就只剩半行（「打开项目」被切）。
  新增 `shared/ui/FloatingMenu`：portal 到 body + `fixed` 定位，下方放不下自动向上翻，
  水平按按钮右边缘对齐并夹进视口，滚动/改窗口大小时跟随重算。项目菜单、会话菜单都改用它。
- **修：菜单打开时不再弹 hover 气泡**。`IconButton` 新增 `tip` 开关，菜单展开时关掉——
  以前「项目操作 / 更多操作」的深色气泡会压在刚弹出来的菜单上，两条浮层叠在一起。
- **Ctrl+D 直接删会话**：以前按完只弹「删除？✓✕」，等于按了没删。现在快捷键直接删；
  鼠标走菜单点「删除」仍保留一次确认（那条路径更容易误点）。
- 测试：新增 `FloatingMenu.test.tsx`（portal / 外部点击 / Esc / 向上翻）、`SessionList.test.tsx`
  （Ctrl+D 直删、菜单删除仍需确认、菜单挂在 body、焦点在输入框时不抢键）、`SkillsPage.test.tsx`
  （同框、按钮启停、规范包折叠）；`ArtifactCard` 保持原有 7 条断言全绿；e2e 新增
  「会话 ⋮ 菜单一次显示全（不被列表容器裁切）」。
- 文档：`docs/demo.md` 演示脚本同步（素材四类格式、审批期间输入可用、右栏只放产物）。

### 新增（2026-10-25 第十三轮：输入框任务队列，跑完自动接着执行）

- **运行中也能继续写**：以前任务一开跑输入框就锁死，用户写好的下一句只能先存到别处。
  现在 `streaming` / `waiting_approval` 期间照常输入、照常提交——消息进前端队列，
  出现在输入框上方的「N 条任务排队中」卡片里，当前任务一结束就按顺序自动发起下一条。
- 队列卡片（`QueuedMessages`）：序号 + 两行正文 + 随任务走的素材名；右侧可**编辑**（正文与素材
  一起拿回输入框）与**删除**（已上传的素材顺手软删，不会留在会话素材里）。
- 运行中主按钮从「发送」变「排队」（时钟图标），旁边独立一个「停止」：停止只停当前这条，
  队列不跟着一起丢。停止后队列**自动暂停**（避免刚停就又自己跑起来），卡片上给「继续执行」，
  再写一条新消息也会解除暂停。
- 队列项记着入队时的 `thread_id`：换会话不丢队列、也不会把别的会话的任务发到当前会话；
  会话被删时它的排队任务一并清掉。
- 素材归属跟着消息走：入队时素材从输入区摘到队列项上，下一条消息不会误带上去。
- 状态层新增 `queue` / `queuePaused` 与 `queue/add|remove|returnUploads|pause|resume` 六个 action；
  `selectInputDisabled` 改名为 `selectRunBusy`（它描述的是「跑着」，不再是「输入禁用」）。
- 测试：新增 `queue.test.ts`（7 条 reducer 规则）与 useWorkbench 队列用例 5 条
  （入队、自动接续、编辑回填、删除清素材、停止后暂停）；Composer 新增 4 条；
  e2e 新增「运行中发的任务排进队列，跑完自动接着执行」（含「审批没过时队列不抢跑」）。
- 文档：`docs/api.md` 第 4 节补「4.1 任务队列」——含「刷新即清空（纯内存）」这条已知取舍。

### 新增（2026-10-25 第十二轮：审批内联 + 三档权限、技能搬输入框、会话自动命名、真思考过程）

- **审批搬进对话流，右栏只留产物**：原先审批卡挂在右栏，与产物混在一块，分不清哪块是产物、哪块是审批。
  现在 pending 审批以警示色区块内联渲染在对话流里（`InlineApproval`，标题「需要你确认 N 项」），
  下方跟折叠的已处理摘要（`ApprovalHistory`）；右栏重写为纯「产物」区（标题 + 计数 Badge + 审计入口，
  无运行记录时审计按钮禁用）。产物与审计两部分在视觉上一眼可分。
- **审批策略三档**：`always_ask`（始终询问）/ `risky`（按需确认，默认）/ `all_allow`（全部允许）。
  判定统一收敛到 `engine_protocol.needs_approval(mode, tool_name, risk, approval_tools)`，真引擎与
  mock 引擎共用；非法值一律回落到 `risky`（宁可多问一句，不会静默放行）。
  输入框工具条新增「审批策略」下拉（带盾牌图标），选择持久化到 localStorage，随运行请求
  `approval_mode` 一起发出。
- **技能从左栏搬到输入框，且可增删改**：左栏不再显示技能摘要（`SkillsRail` / `useSkillSummary` 删除），
  改为输入框左侧的「技能」圆角按钮，点开是 `w-22rem` 的柔和圆角弹层（`rounded-2xl`、无锐角）：
  复选框启停、hover 显示删除（二次确认）、底部「导入 SKILL.md」。技能页同步升级为
  卡片式启停 + 删除 + 顶部导入，「内置规范包」默认折叠（对用户用处不大，但保留可查）。
- **技能后端补齐导入/删除**：新增 `POST /api/v1/skills/import`（multipart，201，同名 409）与
  `DELETE /api/v1/skills/{skill_id}`（文件挪进 `app/skills/.trash/` 可恢复）；导入做 200KB / UTF-8 /
  frontmatter name 校验与 slug 防路径逃逸，删除后即时重建提示词。
- **会话自动命名**：新会话先用规则式 `derive_thread_title`（去掉「麻烦你帮我 / 请帮我 / 帮我」等客套前缀
  并削掉句末标点，避免尾空格），运行结束后再由模型 `suggest_title` 优化（24 字以内、3 秒超时、
  拒绝解释性回复与引号序号前缀），失败就保留规则标题；只对「自动标题」生效，用户手改过的不覆盖。
- **真实思考过程**：真引擎开场先调模型写 4–6 行推理（`_compose_thought`，带素材名与目标格式，
  `ModelUnavailableError` 或异常回退到固定模板），再分片下发 `thinking.delta`
  （分片间隔 35ms，像真在想，不再一闪而过）；`thinking.completed` 新增 `elapsed_ms`，
  前端折叠行显示「已思考 X.X 秒」。mock 引擎的思考文本同步改成 4 行结构化 + 耗时。
- **md / csv 整体下线**：产物格式与上传白名单收敛为 `docx / pdf / xlsx / txt` 四类
  （`SUPPORTED_UPLOAD_EXTS`、MIME 表、`OUTPUT_FORMATS`、`ACCEPT`、类型筛选下拉、项目扫描
  `DOC_EXTS`、工具提示词全部同步），`docs/markdown-knowledge-base-2026-10-25.md` 一并删除。
- **素材移除真正落库**：此前点「移除」只清前端状态，重进会话服务端又读回来。现在 `removeUpload`
  先调 `DELETE /api/v1/files/{id}`（软删进 `data/trash`），失败提示并保留素材，成功才清本地。
- **输入框交互收口**：外层容器加 hover 边框高亮；文件卡片去掉多余的 `cursor-help` 与文件名悬浮提示
  （只在真正出错时挂 Tooltip）。
- **测试**：后端新增 `test_approval_modes.py`（判定矩阵 5 条）、`test_skills_manage.py`（导入/重名/
  坏载荷/slug 逃逸/删除进 trash/越权路径/启停 7 条）、`test_title_suggester.py`（8 条）、
  `test_approval_mode_api.py`（all_allow 不问、默认问、非法值回落 3 条）；前端新增
  `approval-modes.test.ts`（4 条）、`SkillsMenu.test.tsx`（7 条），重写 `RightPanel.test.tsx`（4 条），
  并补充审批内联、审批策略下拉、素材删除落库等用例。
- **文档/契约**：`docs/api.md` 同步支持格式四类、`/skills` 增补导入删除、`waiting_approval` 改
  「对话流内联审批卡」；`docs/events.md` 补 `thinking.completed.elapsed_ms`；
  重新导出 `contracts/openapi.v1.json`，**补回第十/十一轮漏同步的路径**
  （`/projects*`、`/artifacts/trash`、`/artifacts/{id}/{open,purge,restore}`、`/storage/*`、
  `/prompt-packs`、`/skills/import`），快照由 34 paths/42 ops 更新为 48 paths/60 ops。

### 新增（2026-10-25 第十一轮：pdf / xlsx / md / txt 知识库与四套工具库）

- 新增 `pdf_utils.py`：`read_report`（页数/加密/元数据/每页文本量/扫描件判定）、`extract_pages`、
  `merge_pdfs` / `split_pdf`（按页数或区间）/ `rotate_pages` / `watermark`，以及 `make_pdf`
  生成中文 PDF（STSong-Light、四种版式预设、页码页脚、`& < >` 自动转义、表格与项目符号）。
- 新增 `xlsx_utils.py`：`read_report`（sheet/行列/表头/空值率/公式/合并区）、`sheet_records`
  （跳过整行空白、重复表头加后缀）、`write_table` / `append_records` / `write_csv` /
  `read_csv_records`（utf-8-sig → gb18030 自动识别）、`style_header` / `autofit_columns` /
  `freeze_header` / `add_autofilter` / `apply_number_format` / `add_total_row`（SUM 公式）/
  `group_sum`。
- 新增 `text_utils.py`：`read_text` 自动识别 UTF-8 / GBK / UTF-16 并剥离 BOM、`write_text` 统一 LF、
  `heading_tree`（标出标题跳级）、`normalize_markdown`（补标题空格、补表格分隔行、收拢空行）、
  `md_table`、`split_by_heading`、`txt_stats` / `txt_wrap`、`md_to_docx`（标题/列表/表格/加粗）。
- `code.run_python` 工作目录从「只有 docx_utils」扩展为四套工具库；工具描述与 Agent 提示词
  按扩展名给出对应库的函数名，并要求「扫描件不要假装读到文本」「合计用 SUM 公式可复算」。
- `doc.generate_report` 的 pdf / xlsx 产物改用上面两套库：PDF 有页码与统一版式，xlsx 表头加粗、
  冻结首行、筛选与列宽一步到位（原来是一列文本灌进去）。
- 参照 docx 知识库补齐三份文档：`docs/pdf-knowledge-base-2026-10-25.md`、
  `xlsx-knowledge-base-2026-10-25.md`、`txt-knowledge-base-2026-10-25.md`——能力边界（不能做的写明）、
  版式/格式预设、场景库、函数表、Agent 提示词、常见坑、交付校验清单。Markdown 那份已随
  「md/csv 下线」一并删除（见「第十二轮」）。
- 新增 24 条测试：`test_pdf_utils.py`（真实 pypdf 读回页数/旋转角/页脚，扫描件与空文档判定）、
  `test_xlsx_utils.py`（断言落在 openpyxl 对象：加粗、冻结、筛选、数字格式、SUM 公式）、
  `test_text_utils.py`（三种编码、CRLF 归一、Markdown 规范化、md→docx 结构）。
- 修 `docx_utils.set_font`：`bold` 默认改为 `None`（不传不覆盖），此前 `apply_body` 会把脚本里
  设好的加粗全部抹掉。

### 新增（2026-10-25 第十轮：左栏加项目区、技能区与「更多」菜单，技能页做成真的）

- 左栏从「最近会话独占」改成四段：新建会话 → 项目 → 最近会话（限高滚动）→ 技能摘要 → 底部导航。
  项目区、技能区常驻，谁也不会把别人挤没。
- 新增「项目」能力：把自己的文档文件夹登记成项目（`POST /api/v1/projects`），左栏可直接选，
  选中后输入框出现项目徽标，本轮任务会把项目里的文档作为素材交给 Agent；点项目名进项目页
  看全部文件（文件名/类型/大小/修改时间、按名筛选、勾选后「用选中的 N 个文件开始」）。
- 项目在服务层做校验：只接受存在的目录、重复添加给 409、最多 20 个、不允许程序目录与上传/产物目录；
  扫描只读、限深度 3 / 400 个文件、跳过隐藏目录与符号链接；目录被移走时标 `missing` 提示重新指定，
  不让整块界面报错。
- 运行接入：`POST /threads/{id}/runs/stream` 新增 `project_id` / `project_files`，服务端把项目文档
  搬进会话素材（单文件 30MB、最多 10 个，解析失败的单个文件跳过并记日志），Agent 只看到「素材」，
  不直接放开用户磁盘路径。
- 底部导航按参考软件分级：产物 / 技能 / 设置 三个常用入口 + 「更多」弹出菜单（审计用量、知识库），
  不再是 5 格平铺挤成小字。
- `/skills` 从占位页做成真页面：技能列表（说明、触发词、提示词字数、启停开关即时生效）+ 内置规范包
  一览（7 段、各段触发词与字数）+ 手动安装位置说明；左栏技能区显示「N/M 启用 · 提示词 X 字」。
- 新增 `GET /api/v1/prompt-packs`：暴露内置提示词包清单。
- 前端新增 `features/projects`、`features/skills` 两个 feature（含 index.ts 入口，满足模块边界规则），
  新增项目接口与项目区组件 9 条测试。

### 新增（2026-10-25 第十轮：Agent 提示词合集按需路由）

- 把 `docs/agent-prompts-2026-10-25.md` 里的 7 段提示词拆成 `backend/app/prompts/packs/*.md`
  （文档决策 / 前端评审 / 数据提取 / 表格处理 / 文档比对 / 批量模板 / 信息整理），首行注释声明
  id、标题、触发词。
- 新增 `PromptPackService`：按本轮用户消息的关键词打分，最多注入 2 段、总字符上限 4200，
  在 `RunContext.prompt_extra` 里传给真引擎拼进 system prompt；不常驻、不互相干扰。
  改 md 文件后按 mtime 自动重载，不用重启。
- 新增 5 条路由测试：7 段全部加载、七类典型说法各命中对应包、最多 2 段、空消息不注入、字符预算。

### 新增（2026-10-25 文档操作知识库落地）

- 新增 `backend/app/services/docx_utils.py`：把知识库里的样式预设与常用操作固化成函数——
  页面预设（默认 / 紧凑 / 公文 / 论文 / 简历 / 信函）、字体预设（正文宋体小四、公文仿宋三号、
  标题黑体、表格五号）、`set_page` / `set_para` / `apply_body` / `apply_headings` /
  `add_table_simple`（三线表 / 全框线 / 无框线，表头跨页重复）/ `replace_text`（含跨 run 替换，
  覆盖正文 + 表格 + 页眉页脚）/ `add_page_number` / `backup` / `read_report`。
- `code.run_python` 每次运行会把 `docx_utils.py` 复制进工作目录，脚本直接
  `from docx_utils import *`；工具描述与 Agent 提示词同步说明「优先用这套函数，别现场拼 XML」，
  并写入四条改动纪律（先读后改、留备份、最小改动、打印改动摘要）。
- 修掉知识库示例里几个会静默出错的地方：`run.font.color.rgb = None` 并不会保持黑色、
  字符间距要写 `w:spacing/@w:val`（1/20 pt）而不是 rPr 属性、三线表边框要 `w:val="nil"`
  而不是 `sz=0`（sz=0 在 Word 里仍会画细线）、`set_para` 里 line 参数的两个分支等价。
- 新增 15 条 `test_docx_utils.py`：断言落在 XML 层（`w:eastAsia`、`w:tblBorders`、`w:tblHeader`），
  并包含一条「按典型脚本骨架真跑一次」的端到端用例。
- 新增示例素材 `data/samples/meeting_notes.docx`；知识库原件归档到 `docs/`。

### 变更（2026-10-25 第九轮：会话不再自动新建、目录选择器、审批分级、模板下线）

**上传素材不再偷偷建会话**

- 以前选文件就 `ensureThread()`，用户每传一次就被塞一个新会话；现在改成「先暂存、发送时才上传」：
  没有会话时文件只进输入框（状态「待发送」），点发送或回车才建会话 + 上传 + 开跑。
  建会话从此只有两个用户动作能触发：点「新建会话」、或是第一次发送任务。

**存储目录：点着选，不用手打路径**

- 新增 `GET /api/v1/storage/browse`（只列子目录、过滤隐藏/系统 junction、读不到就退回可用上级）
  与 `POST /api/v1/storage/browse/mkdir`（就地新建文件夹）。
- 设置页「上传目录 / 产物目录」原来要手打绝对路径、还并排放着「打开」和「修改」两个近义按钮；
  现在路径整行可点（直接开资源管理器），右侧只留「更改位置」（开目录选择器）和「恢复默认」。

**审批分级：只有高风险才拦人**

- 默认审批范围从 `doc.generate_report,file.delete,code.run_python` 收窄为 `code.run_python,file.delete`
  —— 生成文档写的是产物目录、可覆盖可重跑，不该每次都打断人。
- mock 引擎跟着规则走：没被列进审批规则的动作直接执行，不再伪造一次审批。
- 审批卡新增「Agent 预审」建议行：按动作类型给一句结论 + 理由（建议批准 / 建议先看一眼清单 / 建议看过脚本再批），
  用户扫一眼就能决定是否通过。

**模板整块下线，左栏换成图标坞**

- 左栏「模板」区、空状态里的「或从模板开始」、`shared/config/templates` 的入口一并移除（自定义模板本地存储也不再被读）。
- 底部导航从 4 格改 5 格：产物 / 用量 / 设置 / 技能 / 知识库，标签改用短标签避免 12px 下被截断。
- 新增「技能」占位入口（`/skills`）：先把位置留出来，后续接 GitHub 等来源的技能导入。

**会话与产物的小修补**

- 删除最近会话后，左栏计数（`sessionsMeta.total`）实时减一，不用刷新页面。
- 会话 ⋮ 菜单补「复制标题」，并把 Ctrl+Shift+P / Ctrl+Shift+R / Ctrl+D 真的绑上（焦点在输入框里不拦）。
- 产物列表卡片去掉单条「删除」，删除统一走勾选后的「删除选中」，避免误点。
- 审批区已处理的记录收进折叠组，不再一长串堆在待办下面。

### 变更（2026-10-25 第八轮：输入框附件卡更有层次）

- 附件卡（`Composer` 的 `UploadChip`）原来用「近白底 + 浅灰描边」，贴在白色输入框上几乎看不出边界；
  改为 `surface-sunken` 底 + `line-strong` 描边 + 轻阴影 + 8px 圆角，与输入框拉开一档对比，
  深色主题下同样成立（#2a2a2e 底 / #3d3d43 边）。
- 左侧状态图标加白色圆底：解析完成绿、上传中蓝、失败红，扫一眼就能分辨状态。
- 类型徽标（PDF / DOCX / XLSX…）改为品牌浅蓝底 + 品牌色文字 + 细描边；文件名提到 medium 字重，
  大小用等宽数字，信息层级从「一片灰字」变成「状态 → 类型 → 名称 → 大小」。
- 附件之间间距 6 → 8px；悬停时底色再深一档、描边转品牌色，鼠标经过有明确反馈。

### 变更（2026-10-25 第七轮：执行过程折叠、审批按钮、产物卡消耗）

**执行过程默认折叠为一行的摘要**

- 新增 `ExecutionTrace`：把连续的「执行计划 / 工具调用 / 子智能体 / 思考」合成一组，
  默认只显示一行——`执行过程 · 3/3 已完成 · 全部步骤已完成`（运行中显示「正在：xxx」，
  失败时显示「N 步失败」）。点开才逐条展开，看入参/出参。
- 单独一条中间过程不再套分组（工具调用本身就是一行流水）；消息仍然打断分组。

**审批卡：两个按钮同一行**

- 「批准并继续」占主宽 +「拒绝」靠右，取代原来的两块通栏按钮；卡片内边距、
  说明行距同步收紧，右栏 4:6 分割下「拒绝」不会再被面板裁掉一半。
- 右栏待审批时审批区临时让到 5 : 5，产物区仍多于一半，保证按钮完整可见。

**产物生成后自动清空附件**

- `run.completed` 且产出了产物时清空输入框上的附件（之前会一直挂着，像还要再点一次）。

**产物卡：去掉 SHA256，改显示消耗**

- 右栏产物卡不再显示 `SHA256 bff2391ce058…` 和「加载校验信息」——用户看不懂这串字符；
  改成显示这次运行消耗的 `441 tokens`（悬停可看花费），并把「预览」做成带文字按钮。
- `run.completed` 会把 tokens / 花费写到该轮产物上（`ArtifactItem.tokens / cost_cny`）。

**运行摘要与导航间距**

- 运行结束那一行补上消耗与模型：`✓ 运行完成 · 产物 1 个 · 共消耗 441 tokens · ¥0.0033 · 演示模型`
  （演示模式下不暴露 `mock-scripted` 这种内部名字）。
- 顶部导航四个入口间距 `gap-2 → gap-3.5`，不再挤成一排。

### 变更（2026-10-25 第六轮：对话流瘦身、后台并行任务、回收站多选）

**后台任务：切走会话也不中断**

- 以前切会话 / 新建会话会 `abort` 正在跑的事件流，任务直接死掉；现在改为「摘成后台任务」：
  流继续消费，只是不再往当前会话的界面写事件（每条流有独立 key，`emit` 只在前台时 dispatch）。
- 输入框上方新增「N 个后台任务运行中」胶囊（`BackgroundTasksBar`），点开可看任务名、耗时、
  状态（执行中 / 等你审批），能「回到会话」或「停止」（停止 = 断流 + 调 `POST /runs/{id}/cancel`）。
- 后台任务跑完：撤掉胶囊；若用户正停在该会话就重新拉一次详情（消息 / 产物 / 审批），
  否则弹一条完成提示。
- 顺手修掉一个竞态：刷新后「恢复上次会话」的异步结果可能盖掉用户刚点的「新建会话」。

**对话流瘦身（工具调用不再刷屏）**

- `PlanCard`、`ToolCard`、`SubagentCard` 全部从「图标方块 + 标题 + 徽标 + 耗时」的卡片
  改成**单行流水**（图标 + 中文动作名 + 一行摘要 + 结果 + 耗时），点开才展开入参/出参。
  执行计划默认收起，只留「2/3 已完成 · 正在：xxx」和一条 2px 进度线。
- `RunSummaryCard` 删掉 tokens / 成本 / 耗时三栏与 `run_id`，收成一行：
  「✓ 运行完成 · 产物 1 个 · 已消耗 ¥0.0033 · 查看审计记录」。
- 对话条目间距 `gap-5 → gap-3`，一屏能看到更多上下文。

**审批卡：只标生成的文档类型**

- 主区只剩「生成文档 + 类型徽标（PDF / DOCX）」和一句说明；动作、标题、格式、影响范围、
  技术编号全部收进「查看详情」，默认收起。批准 / 拒绝仍是两块通栏大按钮。

**输入区**

- 删掉附件下方「453 字 · 预览：……」那块大段文字（附件 chip 里已经有文件名与字数）。
- 只加了附件没写需求时点「发送」：不再静默，给出「已添加 1 个素材，请再写一句需求…」
  或「请先输入需求，再点发送」，并把焦点送回输入框、给输入框加一圈琥珀色描边；
  开始输入即消失。有附件时占位文案也换成「已添加素材，说说想让我做什么？」。

**右栏与产物中心**

- 审批 / 产物各自成为独立面板（边框 + 表头底色 + 表头右侧状态），4 : 6 比例不变，
  两块边界一眼能分清；空状态在面板内垂直居中。
- 产物卡 hover 换成统一 `.card-lift`：上浮 2px + 品牌色描边 + 5px 柔光 + 加深投影
  （`shadow-[...]` 多条阴影的任意值写法在 Tailwind 里不生效，改为写进 `tokens.css`）。
- 回收站支持多选：每张卡带复选框 + 「全选本页」+「恢复选中」/「彻底删除」（逐条调用，
  失败只报数）；彻底删除仍需二次确认。
- `PageShell` 内容区 1100 → 1280px（顶栏两侧余白本来就多），产物网格更舒展。

**文案**

- 成功类提示不再挂 `trace: tr_xxx`（只有错误提示保留，便于查日志）。
- 「后端未连接（/api）…?mock=1」改成「还没连上本地服务，暂时发不出任务。确认程序已启动后
  点「重试」，也可以先用演示模式看看效果。」

### 变更（2026-10-25 第五轮：产物中心、预览与文案可读性）

**说明性小字统一放大一号（只动小字，不动正文）**

- `--text-caption` 11px → 12px、`--text-mini` 12px → 13px，行高同步上调。
  90% 基准下这两档原来只有 9.9 / 10.8px，屏幕上看��吃力；正文（13/14）与标题保持原样。
- 间距整体松一档：`PageShell` 内容区 `py-5 → py-6`、说明文案 `mb-3 → mb-4`、
  产物卡片栅格 `gap-2 → gap-3`、卡片内边距 `p-3 → p-3.5`、筛选条 `mb-4 → mb-5`。

**产物中心：只按类型查找，误删可回收**

- 去掉「会话」筛选，只留「类型」——按会话的 ID 找文件对用户没有意义。
- 卡片不再显示 `th_xxx / r_xxx` 这类内部编号，只保留「创建于」。
- 新增「全部产物 / 回收站」视图切换：删除改为软删（文件挪进 `data/trash/`），
  回收站里可「恢复」或「彻底删除」；对应 `GET /artifacts/trash`、
  `POST /artifacts/{id}/restore`、`DELETE /artifacts/{id}/purge`（见 `docs/api.md`）。
- 回收站条数单独拉取，读失败不影响主列表。

**预览：能看清、也看得懂**

- 预览弹窗宽度 380px → 860px（`Modal` 新增 `size="lg"`），正文 12px → 13px。
- txt：按结构还原——`【小标题】` 变标题、`- ` 变列表、开头的「生成时间 / 模式 / 来源」
  收进一条弱化的元信息行，不再是一整块等宽文字。
- csv：解析成表格（首行表头）；上传的 .txt / .md / .csv 之前一律「暂不支持预览」，
  现在按扩展名还原真实类型再预览，同时支持 html（sandbox 隔离）。
- 「用 WPS 打开」走 `POST /artifacts/{id}/open`，装了 WPS 就用 WPS 打开原文件。

**右栏与设置**

- 右栏只剩「审批 + 产物」，高度按 4 : 6 分配（`flex-[4]` / `flex-[6]`），两块各自内部滚动。
- 产物目录 / 上传目录可改：新增 `PUT /storage/paths`，路径写到本地 overrides 文件，
  不改 `.env`；「打开」按钮从竖排改横排（`whitespace-nowrap`）。

**hover 反馈与文案**

- Tooltip 更醒目：13px + 中等字重、内边距加大、加一圈描边；顶部导航也补上同名提示。
- 设置页 / 导航提示 / 空状态里「前端、后端、mock、环境变量」等说法改成用户能懂的话，
  例如「模型、审批与界面设置」「演示模式（不联网）：产物只保存在本机目录，不会外发」。

**审计页**

- 每日消费从面积图改成柱状图：框架高度固定，柱高只按数值相对大小变化，不再无限撑大。
- 「去充值」不再写死 DeepSeek：hover 弹出供应商选择框（圆角面板，列出用过的供应商在前），
  选中后跳对应开放平台；弹层用 portal 渲染，不会被下方卡片遮住。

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
