# Office Agent 全项目改动评审：2026-11-14 → 2026-12-24

> **基线** `45fbcaf`（2026-10-31，11-14 之前的最后一个提交） → **HEAD** `9919da5`（2026-12-24 23:20）
> **范围**：51 个提交 ｜ **重点**：前端为主，后端为辅 ｜ **篇幅**：约 2.5 分钟读完
> **一句话**：这段时间不是"加了几个功能"，而是把前端换了一遍骨架、把后端的思考链从一张词表拆成了七层。

---

## 一、结论先行

1. **前端完成了一次换骨架级改造**：路由表重写、页面域从 8 个增至 11 个、设计令牌重做、共享 UI 基础件从零建起、对话区的"思考"交互整体重构、产物中心重写。`frontend/src` 从 4.1 万行涨到 7.4 万行（+80%），文件数 180 → 413。
2. **三个新页面域落地**：产品展示页 `/welcome`（独立静态页）、登录页 `/login`（含人机校验与登录守卫）、知识库 `/knowledge`（从占位页变成 122 个知识包的真实检索页）。
3. **后端重心在思考链**：旧的单张动作词表 `intent.py` 被拆成七层协作模块（读懂 → 任务框架 → 深度闸门 → 写权限门控 → 知识规划 → 深度思考原文），服务层文件 21 → 100，工具模块 10 → 22。
4. **体量增长的大头是资产不是代码**：后端 +8.5 万行 Python 里，真正的非技能代码约 9.4 万行；技能正文 11.2 万行 + 技能库镜像 3.6 万行属于可检索资产（41 个已装技能、39 个技能库条目）。
5. **两个必须点名的遗留**：`CHANGELOG.md` 自 2026-11-10 起停更，这 51 个提交（含 11-14 → 12-13 的全部工作）**没有一条变更记录**；React 版 `features/landing` 写完了但**没接进路由**，线上跑的是另一套静态 `welcome.html`。

---

## 二、总览

| 指标 | 11-14 前 | 现在 | 变化 |
|---|---|---|---|
| 前端 `src` 代码行数（ts/tsx） | 41,256 | 74,265 | **+80.0%** |
| 前端 `src` 文件数 | 180 | 413 | +129% |
| ├ 其中测试文件 | 58 | 86 | +48% |
| 前端 feature 模块 | 8 | 11 | +landing +knowledge +auth |
| `tokens.css` 设计令牌 | 889 行 | 4,104 行 | +321% |
| 前端本次差异 | — | 416 文件（+266 / ~144 / −6） | 净 +57,515 行 |
| 后端 `app/*.py` 行数 | 19,439 | 104,670 | +438% |
| ├ 其中非技能代码 | — | 94,413 | — |
| 后端服务层文件 | 21 | 100 | +79 |
| 后端 agent 模块 | 8 | 15 | +7（思考链） |
| 后端 builtin 工具 | 10 | 22 | +12 |
| 后端测试文件 | 78 | 182 | +133% |
| 已装技能 / 技能库条目 | 1 / 1 | 41 / 39 | 外部技能体系 |
| 知识包 JSON | 0 | 122 | 全部新增 |

---

## 三、前端：九条主线

### P1 路由与页面骨架重写 —— `frontend/src/app/router.tsx`

从 `<Routes>` + `key={pathname}` 整棵重挂，改为 React Router **data router**（`createBrowserRouter` + `Outlet`）。

- 换页不再靠"pathname 一变就换 key"——旧写法让页面组件、顶栏、列表状态全部重建，滚动位置丢失、接口重发、骨架屏闪一下，动画再顺也像在刷新；现在用浏览器 View Transition 合成过渡，不支持的浏览器直接切换，不额外制造淡入淡出。
- 新增 `RouteFrame` 统一外壳、`AuthGate` 登录守卫（只认后端 `/auth/me`，不看 localStorage）、`WelcomeRedirect` 未登录整页跳转。
- 守卫区分"确定未登录"与"后端暂时不可用"：后者显示可重试的提示，**不会被误踢到展示页**。
- `/knowledge` 由 `PlaceholderPage` 占位换成真实的 `KnowledgePage`。

### P2 三个新页面域

| 页面域 | 规模 | 说明 |
|---|---|---|
| `features/landing` | 264 + 1,513 行 CSS + 6 个动画模块 | 产品展示页（Hero、审计台账、文档堆栈、知识探针、多模态探针、视频故事）；**未接入路由** |
| `features/auth` | 登录页 365 + `login.css` 1,208 + `HumanCheck` 228 | 登录、验证码、密码强度、记住登录态 |
| `features/knowledge` | 页面 695 + 知识包弹窗 604 + 语料 951 | 122 个知识包、领域两级筛选、审查徽标、审查缓存 |

展示页另有一套**已上线的静态实现**：`frontend/public/welcome.html`（13.8 MB，含 `public/showcase/` 下的实拍 PNG/MP4），由后端 `core/static_site.py` 提供干净的 `/welcome`，Vite 开发态用插件把 `/welcome` 映射到同一文件，两处保持一致。

### P3 设计令牌体系重建 —— `frontend/src/styles/tokens.css`

889 → 4,104 行。新增三个令牌家族：`--oa-*`（工作台/全局语义，42 个）、`--knowledge-*`（知识库专用配色，10 个）、`--sk-*`（技能页，7 个），另加阴影、圆角、悬停态、导航态、字号微调等。字体、间距、时长、缓动全部收敛到同一处，禁止组件内写死颜色。

### P4 共享 UI 基础件从零建起 —— `frontend/src/shared/ui/`

基线只有 7 个文件，现在 24 个。核心是 `primitives.tsx`（879 行，统一 Button / Card / Modal / SectionLabel / CardEmpty / CardLoading / CardError 等）、`Icons.tsx`（716 行）、`Toast` + `toast-context`、`Select`、`Checkbox`、`Markdown`、`DetailReader`、`category-tone`、`useCountUp`、`useSlidingIndicator`。

### P5 对话区"思考"交互重构 —— `features/workbench/components/`

这是前端改动最重的一块，模块文件 40 → 61：

| 组件 | 行数 | 作用 |
|---|---|---|
| `ExecutionTrace.tsx` | 898 | 执行轨迹：工具调用、阶段、结果的可折叠全景 |
| `WebEvidence.tsx` | 508 | 公开网页证据：**官方一手 / 专业主流 / 社区二手**分层显示，不揉成无出处的链接列表 |
| `MicroThinking.tsx` | 171 | 主对话里的中文进度，跑完即退场 |
| `DeepThought.tsx` | 56 | 深度思考正文，按自然段落铺开推理原文 |
| `ThinkingBlock.tsx` | 50 | 决策行：一行淡字取代过去"固定四个维度"的大段推演 |
| 其它 | — | `BackgroundTasksBar`（后台任务条）、`ApprovalPanel`（审批卡）、`ArtifactDelivery`、`QueuedMessages`、`PlanTraceRows`、`RunSummaryCard`、`DocStylePanel`、`StarterPromptEditor`、`ComposerQuickAccess`、`RightPanel`、`DesktopAppCard`、`BalanceChip`、`EmptyState` |

配套状态层新增 `state/thinking.ts`、`state/background-tasks.ts`、`state/starter-prompts.ts`、`shared/lib/thinking-pref.ts`、`shared/config/reasoning.ts`（推理强度 low/high/max 三档，去掉实际等价的 medium）。

### P6 产物中心重写 —— `features/artifacts/`

文件 10 → 19。新增 `ExtensionTrash`（342 行，回收站）、`ArtifactInlinePreview`（内联预览）、`VideoPreview`（493 行）、`OpenWithMenu`、`PagedGrid`（分页网格）、`RecycleEmpty`、`preview-width.ts`、`renderTextDoc`（TXT/DOCX 预览排版）。`ArtifactPreviewModal` 改为 mammoth 动态 import，docx 预览不再拖慢首屏。

### P7 状态反馈与可用性护栏

`RouteProgress`（顶部 3px 加载光带：**有请求在跑才亮，全应用只亮一条**）、`StaleBuildBanner`（源码/产物/进程三者对不上）、`NewBuildBanner`（产物已新、只需刷新）、`ServiceDownBanner`（后端不可用）、`TitlebarDock`（桌面端原生标题栏让位层，量高度写进 `--titlebar-h`，并留透明拖拽区）。

### P8 其他前端改动

- `shared/lib` 新增 `code-run`、`net-activity`、`dist-freshness`、`engine-reason`、`thinking-pref`、`drop-files`、`drop-guard`、`artifacts-signal`。
- 产物中心筛选改竖排列表；会话页新增 `RailIdentity`（419 行）。
- 技能页新增 `PluginDetailModal`（387 行），来源角标改中性色（来源是"从哪来"不是状态）。
- 国际化：`shared/i18n/` + 后端 `api/v1/i18n.py`。

---

## 四、后端：四条主线

### B1 思考链从"一张词表"拆成七层 —— `backend/app/agents/`

| 模块 | 行数 | 职责 |
|---|---|---|
| `reading.py` | 1,432 | **读懂**这一轮要什么、授权到哪一步。弃用关键词表：旧逻辑把语法特征当意图（商量时也天天说"改成"）、用长度代替理解 |
| `intent.py` | 1,401 | **确定性信号层**：只回答看句子本身就能回答的问题（有无内容、是否整句寒暄、是否在问"该怎么做"），不再做意图分类 |
| `task_frame.py` | 643 | **任务框架**：把自然语言压成可执行、可追踪的结构，供提示词、预检索、门控、引用台账读同一份口径 |
| `policy.py` | 484 | **写权限门控**：理解层负责猜（允许错），门控层负责安全（猜错也不出事故）——两层拆开，不再让"意图判断"直接等于"能写文件" |
| `knowledge_planner.py` | 416 | **检索规划**：把任务拆成短查询（模板/术语表/规范），先规划再检索，召回更稳也更好解释 |
| `mock_thought.py` | 404 | 演示模式的深度思考原文：按真实材料与工具返回组织，不同任务走不同入口 |
| `depth_gate.py` | 217 | **深度闸门**：这一轮值不值得展开推理。寒暄/乱码/单点读取不展开；有素材要成文、要比对、要完整交付才展开 |

配套 `core/stages.py` 把工具名映射成"正在清点素材 / 正在核对结构 / 正在排版文档"这类阶段短句。

### B2 新增 domain 层 —— `backend/app/domain/`（4 → 12 文件）

`media.py`（格式表）、`rag.py`、`knowledge_store.py`、`knowledge_titles.py`、`pack_library.py`、`capability_gate.py`（能力目录 + 门控）、`skill_router.py`、`formats.py`。业务规则从 `services` 里下沉到纯逻辑层。

### B3 服务与工具扩张

- `services` 21 → 100 文件。文档排版引擎是最大头：`pptx_utils.py`（5,119 行，**手写 OOXML**，因本机装不上 python-pptx）、`ppt_editorial.py`（4,105）、`ppt_templates.py`（3,126）、`ppt_promo.py`（2,777）、`video_templates.py`（1,871）、`doc_render.py`（1,516）。另有 `skill_importer.py`（1,439，GitHub 技能导入）、`asr_lexicon`/`asr_proofread`（转写同音字纠错）、`citation_formats`、`cnki_thesis`。
- `tools/builtin` 10 → 22：新增 `asset`、`bgm`、`fileinfo`、`inspect_extra`、`knowledge`、`mcp`、`media`、`skill`、`thesis`、`video`、`voice`、`web`。
- `core` 新增 `stages`、`call_journal`、`fingerprint`、`json_repair`、`pricing`、`redaction`、`skill_meta`、`subprocess_utils`、`tool_args`。

### B4 API、安全与外部接入

新端点模块：`auth`/`account`（登录与会话）、`knowledge`（检索/统计/知识域/文档/目录/片段定位）、`sites`、`code_runner`、`dictation`（听写）、`download`、`i18n`、`update`。
安全层新增 `api/rate_limit.py`（登录防爆破）、`api/security_headers.py`、`api/transport_security.py`、`api/local_guard.py`。

---

## 五、这些结论是怎么验的

全部用只读命令在当前仓库复算，可直接重跑：

| 结论 | 命令 |
|---|---|
| 基线与 HEAD | `git rev-list -1 --before=2026-11-14 HEAD` → `45fbcaf`；`git log -1 HEAD` → `9919da5` |
| 改动量 | `git diff --shortstat 45fbcaf..HEAD -- frontend` / `-- backend` |
| 新增/修改/删除 | `git diff --name-status 45fbcaf..HEAD -- frontend \| awk '{print substr($0,1,1)}' \| sort \| uniq -c` |
| 行数口径 | 按 `.ts/.tsx` 与 `.py` 分别统计（技能资产另计） |
| 新页面域 | `git ls-tree -r --name-only HEAD -- frontend/src/features/{landing,knowledge,auth}` |
| 思考链模块 | 读 `backend/app/agents/*.py` 模块 docstring |
| 落地页未接路由 | `grep -rn "LandingPage" frontend/src`（除自身目录外无命中） |
| CHANGELOG 停更 | `grep -cE "2026-11-1[1-9]\|2026-12-" CHANGELOG.md` → `0` |

---

## 六、遗留与风险

1. **CHANGELOG 断档**：11-10 之后没有任何条目，这段时间的工作（含 12-13 两笔大提交）只存在于 git 提交信息与代码里。建议补一份回填或在 README 标注。
2. **展示页有两套实现**：`public/welcome.html`（静态、13.8 MB、已上线）与 `features/landing`（React 版、动画模块齐全、**未接路由**）。需要定夺：接上、还是合并成一套。
3. **`/welcome` 的 13.8 MB 单文件**：内联媒体会让首开很慢，且每次构建产物都变（难以缓存）。建议改为静态资源按需加载或视频封面图 + 点击再播。
4. **技能正文体积**：41 个已装技能的正文**全量拼进 system prompt**（`skill_service._rebuild_prompt`），上下文预算需要持续盯。
5. **前后端并行写入**：这段时间有多个会话同时改同一个 worktree（12-13 上午就出现过"提交时另一个会话正在写"的半成品风险）。提交前固定先 `git status` 看一眼。
6. **本机能力缺口**：`python-pptx` 离线装不上，PPT 链路走手写 OOXML，只能取文字，图片/表格/SmartArt 不解析——技能与文档里若写"用 python-pptx"即为事实错误。

---

## 附录：路径级文件清单（新增为主）

**前端新增页面域**
`frontend/src/features/landing/{LandingPage,DownloadButton,showcase,useDownload,landing.css,visuals/*}`
`frontend/src/features/auth/{LoginPage,AuthContext,HumanCheck,BrandGlyph,api,login.css}`
`frontend/src/features/knowledge/{KnowledgePage,KnowledgePackModal,KnowledgeReviewBadge,api,contracts,knowledgePacks,staticCorpus,reviewCache,reviewPresentation,packs/*.json ×122}`

**前端新增基础件**
`frontend/src/shared/ui/{primitives,Toast,toast-context,Select,Checkbox,Markdown,DetailReader,NewBuildBanner,StaleBuildBanner,ServiceDownBanner,RouteProgress,TitlebarDock,category-tone,useCountUp,useSlidingIndicator}.tsx|ts`
`frontend/src/shared/lib/{code-run,net-activity,dist-freshness,engine-reason,thinking-pref,drop-files,drop-guard,artifacts-signal}.ts`
`frontend/src/shared/config/reasoning.ts`｜`frontend/src/shared/i18n/`

**前端工作台与产物**
`frontend/src/features/workbench/components/{ExecutionTrace,WebEvidence,MicroThinking,DeepThought,ThinkingBlock,BackgroundTasksBar,ApprovalPanel,ArtifactDelivery,QueuedMessages,PlanTraceRows,RunSummaryCard,DocStylePanel,StarterPromptEditor,ComposerQuickAccess,RightPanel,DesktopAppCard,BalanceChip,EmptyState,SiteMark}.tsx`
`frontend/src/features/workbench/state/{thinking,background-tasks,starter-prompts,mappers,run-events,selectors}.ts`
`frontend/src/features/artifacts/components/{ExtensionTrash,ArtifactInlinePreview,VideoPreview,OpenWithMenu,PagedGrid,RecycleEmpty}.tsx`
`frontend/src/features/artifacts/{preview-width.ts,components/renderTextDoc.test.ts}`

**后端思考链与领域层**
`backend/app/agents/{reading,intent,task_frame,policy,depth_gate,knowledge_planner,mock_thought}.py`
`backend/app/domain/{media,rag,knowledge_store,knowledge_titles,pack_library,capability_gate,skill_router,formats}.py`
`backend/app/core/{stages,call_journal,fingerprint,json_repair,pricing,redaction,skill_meta,subprocess_utils,tool_args}.py`

**后端服务与工具**
`backend/app/services/{pptx_utils,ppt_editorial,ppt_templates,ppt_promo,video_templates,doc_render,skill_importer,asr_lexicon,asr_proofread,citation_formats,cnki_thesis,auth_service,account_service,capability_catalog,artifact_open_apps}.py`
`backend/app/tools/builtin/{asset,bgm,fileinfo,inspect_extra,knowledge,mcp,media,skill,thesis,video,voice,web}.py`

**后端 API**
`backend/app/api/v1/{auth,account,knowledge,sites,code_runner,dictation,download,i18n,update}.py`
`backend/app/api/{rate_limit,security_headers,transport_security,local_guard}.py`

**技能资产**
`backend/app/skills/*`（41 个已装技能，含 `ui-ux-pro-max`）｜`backend/app/skills_catalog/*`（39 条库记录）｜`backend/app/templates/*`

> 关联文档：`docs/tech/09-frontend.md`、`docs/tech/06-agents-tools-skills.md`、`docs/tech/08-events-sse.md`、`docs/tech/16-knowledge-pack-and-review-gate.md`、`docs/tech/17-video-rendering-and-open-skills.md`、`docs/tech/18-capability-map-and-call-gate.md`
