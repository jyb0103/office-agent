# 比赛版 UI 与样式方案 + 实现提示词（Office Agent 前端）

> 项目：office-agent-mvp · frontend
> 日期：2026-10-25
> 用途：依据赛事技术说明，为作品前端（React 19 + TS + Vite + Tailwind 4）制定 UI 与样式方案，
> 并输出给 Agent 执行的实现提示词。本文只给方案与提示词，不生成实现代码。

---

## 〇、现状盘点与比赛要求对照

### 0.1 现有技术栈（已确认）

| 层 | 现状 |
|---|---|
| 框架 | React 19 + TypeScript 5.9 + Vite 7（SPA）+ react-router-dom 7 |
| 样式 | Tailwind CSS 4（`@theme` 设计令牌：颜色/字号/间距/圆角/阴影；`html.dark` 暗色主题；`--ui-scale` 缩放） |
| UI 原语 | 自研 `shared/ui/primitives.tsx`（Button/Badge 等 5 变体）+ Icons（内联 SVG）+ Select + AreaChart |
| 状态 | 自建 `features/workbench/state/`（对象 + reducer 风格）+ SSE 流（`shared/lib/sse.ts`） |
| 数据层 | 手写 api client + openapi 生成类型；无 TanStack Query |
| 文档能力 | mammoth（docx 渲染预览）、Markdown 渲染 |
| 模型接入 | `shared/config/providers.ts` 多厂商（OpenAI/DeepSeek 等）+ 设置页密钥管理 |
| 质量 | eslint（boundaries 分层 / jsx-a11y / import）+ vitest + testing-library + playwright + prettier |

### 0.2 与赛事技术说明对照

| 赛事推荐 | 现状 | 建议 |
|---|---|---|
| Tailwind CSS 原子化 | ✅ 已用（tokens 化） | 保持，作为唯一样式体系 |
| shadcn/ui（Radix） / AntD / Element Plus | 未用（自研 primitives） | 保持自研 primitives（可控、体积小），需交互组件（Dialog/Popover/Toast）时按 Radix 原语自封装，不整库引入 |
| Framer Motion / GSAP | 未用 | P1 引入 Framer Motion（仅用于入场/布局动效），交互反馈仍走 CSS ≤200ms |
| Three.js / R3F | 未用 | P2 加分项：Agent 运行可视化（节点拓扑/资源流） |
| Vercel AI SDK（流式/Tool Calling/生成式 UI） | 自建 SSE 流式 | P1 评估：改造为 AI SDK 获得 useChat/生成式 UI；若评估成本高，保留自建并文档化 |
| Zustand / Jotai | 自建状态层 | P1 引入 Zustand 收敛全局状态（会话/主题/UI），局部状态保持 useState/useReducer |
| TanStack Query | 无 | P1 引入：产物/会话/审计列表的缓存与失效 |
| IndexedDB / LocalStorage | 部分（runtime 配置） | 会话草稿、偏好走 IndexedDB/LocalStorage |
| WebSocket / SSE | ✅ 自建 SSE | 保持 |
| Web Speech API（语音） | 未用 | P1 加分：语音输入/朗读输出 |
| Transformers.js / WebGPU / MediaPipe（端侧 AI） | 未用 | P2 加分：端侧摘要/情绪/OCR 预处理 |
| 多模型 API（OpenAI/Claude/Gemini/智谱/DeepSeek） | ✅ 多厂商 | 保持 + 界面增强 |

---

## 一、UI 与样式方案

### 1.1 设计世界（impeccable init 四问）

- **Persuade（打动谁）**：参赛评委与专业用户。第一印象必须是"专业级 AI 生产力工具"，而非 demo 壳。
- **Operate（核心任务）**：对话驱动办公智能体——下发任务 → 观看规划与工具执行 → 审阅产物 → 多方案选择。
- **Read（阅读气质）**：冷静、精密、可信。浅色为主、信息层级清晰、AI 过程可见。
- **Experience（体验主张）**："过程即产品"——Agent 的思考、调用、多方案、产物生成全部可视化、可回放、可干预。

### 1.2 设计旋钮（taste-skill）

- DESIGN_VARIANCE = 5（对称克制的工具感，个性体现在 AI 过程可视化与微动效，不做装饰性不对称）
- MOTION_INTENSITY = 5（流式打字、工具卡片浮现、方案切换是动效主场景；反馈性动效 ≤200ms）
- VISUAL_DENSITY = 5（工作台中等密度：正文 13/14px，卡片紧凑；空状态区可留白）

### 1.3 设计令牌（基于现有 tokens.css 扩展，不推翻）

**颜色（浅色主线）**

| 令牌 | 值 | 用途 |
|---|---|---|
| canvas | #f5f6f8 | 页面底 |
| surface / surface-soft / surface-sunken / surface-hover | 白 / #fbfbfc / #f2f4f7 / #e9edf3 | 卡片与交互层 |
| ink / ink-soft / muted / faint | #101828 / #344054 / #667085 / #98a2b3 | 文字四级 |
| line / line-strong | #e4e7ec / #d0d5dd | 边框 |
| brand / brand-strong / brand-soft / brand-line | #2563eb / #1d4ed8 / #eff4ff / #c7d7fe | 主强调（AI/动作） |
| ok / warn / danger / accent | 绿/琥珀/红/紫 + 各自 soft/line | 状态语义与副强调 |
| tooltip | #101828 / 白字 | 提示浮层 |

**字体**：sans = Inter + PingFang/雅黑（现有）；mono = JetBrains Mono（代码/JSON/工具参数）。
字号阶梯沿用：caption 11 / mini 12 / body 13 / regular 14 / title 16 / display 22。数值统一 tabular-nums。

**间距/圆角/阴影**：gutter 24 / rail 264 / panel 320；radius card 12 / control 8 / chip 6；shadow-card / shadow-pop（现有）。

**暗色主题**：沿用 `html.dark` 令牌覆盖方案；新增组件一律用令牌类（bg-surface / text-ink…），禁止写死色值。

**AI 语义色（新增扩展令牌，供 AI 交互专用）**：
- `--color-ai`（AI 内容强调，用 brand 同族）；`--color-tool`（工具调用中性，用 accent 紫同族）——保持"一个主强调 + 一个副强调"。

### 1.4 布局架构（应用壳）

```
┌─────────┬──────────────────────────────┬───────────┐
│ Sidebar │ Workbench（主工作台）        │ RightPanel│
│ 会话列表 │  Composer（输入/语音/多方案）│ 当前步骤   │
│ 导航     │  MessageStream（气泡流）     │ 规划/工具  │
│          │  ToolRun（工具执行卡片）     │ 产物预览   │
│          ├──────────────────────────────┤           │
│          │ StatusBar（模型/耗时/令牌）  │           │
└─────────┴──────────────────────────────┴───────────┘
```

- 桌面：三栏（rail 264 / 弹性 / panel 320），≤1024px 收为抽屉；窄屏 Workbench 单栏堆叠。
- 各栏独立滚动（`h-dvh` 分栏，禁止整页滚动式布局）。
- 焦点路径：Composer → 发送 → 流式气泡 + 并行工具卡片 → 方案选择/产物 → 可一键"重跑/换方案"。

### 1.5 组件体系（自研 primitives → 业务组件，分文件组织）

**原子（shared/ui）**：Button（5 变体×2 尺寸）、Badge、Input/Textarea、Select、Tooltip、Dialog、Toast、Spinner、Icons（统一 16px 线性）、Skeleton、EmptyState。
**分子（features/*/components）**：
- Composer：多行输入 + 附件 + 语音按钮 + 发送；Enter 发送 / Shift+Enter 换行；支持打断生成。
- MessageBubble：用户/AI 双态；AI 侧含流式光标、Markdown、代码块（带复制）、引用来源。
- ThinkingBlock：思考过程折叠展示（默认收起，可展开"显示推理"）。
- ToolCard：工具调用卡片——工具名、参数（折叠 JSON/表单）、状态（运行中 shimmer / 成功 / 失败 / 需审批）、耗时。
- PlanCard：多步规划——步骤编号、状态流、可点击单步重跑。
- SubagentCard：子智能体运行卡（含进度与产出摘要）。
- ArtifactCard / ArtifactPreviewModal：产物卡片 + 预览（docx 渲染 / 图片 / 表格 / 文本）。
- ApprovalCard：需审批动作（危险/外部操作）——审批/拒绝双按钮，明显危险语义用 danger 变体。
- **MultiOptionCard（新增，比赛亮点）**：多方案选择器——2-3 个方案横向对比（每项：标题/做法/影响/推荐徽标），用户点选后进入执行；方案差异用对比表展示。
- RunSummaryCard：一次任务的总结（做了什么/产物/耗时/用量）。

### 1.6 AI 交互 UI 规范（比赛核心考察点）

1. **流式响应**：AI 内容逐 token 渲染 + 光标（`caret`）；流式期间 Composer 可打断；`rise-in` 淡入最新块。
2. **过程可视化**：工具调用即时成卡（运行中 shimmer），不隐藏过程——"透明 Agent"。
3. **生成式 UI（推荐探索）**：模型输出结构化时渲染为卡片/表单/对比表（如多方案、审批、产物清单），而非纯文本。
4. **多方案决策（本次新增产品能力）**：需求模糊/高影响时，Agent 先出 2-3 个方案（MultiOptionCard），用户选定后再执行；方案列表含目标/做法/影响/成本/推荐度。
5. **语音交互（P1）**：Composer 语音按钮 → Web Speech API 识别填入输入框；AI 回复可朗读（TTS 可选开关）。
6. **状态三态齐全**：加载（Skeleton/spinner）、错误（可重试 + 错误说明）、空态（引导下一步动作）——禁止静默失败。
7. **终止与控制**：生成中提供"停止"；长任务显示进度；取消后允许"从断点继续"或"放弃"。

### 1.7 动效与微交互（遵守 frontend-studio 铁律）

- 只动 `transform` / `opacity`；交互反馈 ≤200ms；入场/布局动效（P1 Framer Motion）≤300ms。
- 尊重 `prefers-reduced-motion`：全部动效禁用，退化为瞬时切换。
- 现有动效复用：caret-blink（打字）、rise-in（流式块）、shimmer（运行中）。
- 禁止：全站淡入上滑、发光/彩虹渐变、h-screen、emoji 图标（统一内联 SVG）。
- 焦点环：2px brand outline；键盘可操作全部交互（Tab 顺序合理）。

### 1.8 数据可视化

- 简单指标用自研 AreaChart（现有）；复杂图表优先 ECharts（按需动态引入，不整包进主包）。
- 图表容器响应式（移动端 ≥65% 视口宽）、数据标注与坐标空间分离、数字格式化（千分位/单位）。
- 加分项：Agent 运行资源流/拓扑用 Three.js/R3F（P2，独立 chunk 懒加载）。

### 1.9 响应式与可访问性

- 断点：≤640 单栏 / ≤1024 收侧栏与右栏为抽屉 / >1024 三栏。
- 输入框/文本域移动端 font-size ≥16px；点击热区 ≥44×44px；图标按钮带 aria-label。
- 颜色对比：正文 ink 在 surface 上 ≥4.5:1；语义不用颜色单独传达（配合图标/文字）。
- 暗色/浅色随 `theme.ts` 切换，所有组件走令牌。

---

## 二、技术选型落地顺序（分阶段，避免大爆炸）

| 阶段 | 动作 | 目的 |
|---|---|---|
| P0（保持） | Tailwind 4 令牌体系 + 自研 primitives + 自建 SSE + 多厂商配置 | 稳定基线，不推倒重来 |
| P1（比赛主交付） | 新增 MultiOptionCard 等多方案能力；补齐 Dialog/Tooltip/Toast；Web Speech 语音；Zustand 收敛全局状态；TanStack Query 缓存列表；Framer Motion 入场动效 | 完整覆盖"前端 AI 交互"考察面 |
| P2（加分） | Vercel AI SDK 评估改造（生成式 UI）；Transformers.js/WebGPU 端侧能力（摘要/OCR 预处理）；Three.js 运行拓扑 | 技术前瞻性亮点 |

原则：每个引入项独立、可分步回滚；新依赖按需懒加载，控制首屏体积（预算：主包 gzip ≤ 250KB）。

---

## 三、实现提示词（给 Agent 执行，按阶段分发）

### 提示词 1：设计令牌与基础层落地

```text
你是前端实现 Agent，负责在 office-agent-mvp/frontend 落地比赛版设计令牌与 UI 基础层。
目标：让现有 tokens.css 与 shared/ui 原语成为唯一样式与交互基座。

【硬约束】
- 样式只用 Tailwind 4 令牌（@theme 变量），组件内禁止写死色值/字号/间距。
- 沿用现有 tokens.css（颜色/字号/间距/圆角/阴影/暗色 html.dark），只新增 AI 语义令牌
  （--color-ai、--color-tool），不得推翻现有令牌名。
- React 19 + TS 严格模式；文件按现有目录规范分文件组织（app/ features/ shared/），
  每个文件标注职责，禁止多职责堆一个文件。
- 不引入新运行时依赖（本轮只做令牌与基础层，动效/状态/缓存后续阶段）。

【要做】
1. tokens.css 新增 AI/工具语义令牌并写注释；
2. shared/ui/primitives 补齐 Dialog、Tooltip、Toast、Skeleton 原语（Radix 风格自封装，
   无第三方依赖则用原生 + 焦点管理实现，交互符合可访问性）；
3. Icons 补齐比赛所需图标（语音、工具、方案、文件、下载等，统一 16px 线性 1.5px）；
4. 全局动效常量：反馈 ≤200ms、入场 ≤300ms，全部可被 prefers-reduced-motion 关闭。

【验收】
- npx tsc -b、npm run lint、npm run test 全绿；
- 新增原语有最小单测（渲染/交互/aria）；
- 深色/浅色下新增令牌均有对应值；组件无硬编码色值。
```

### 提示词 2：多方案决策与 AI 交互组件（比赛核心）

```text
你是前端实现 Agent，实现比赛亮点「多方案决策 + AI 过程可视化」交互组件。

【业务语义】
- 当任务需求存在多种合理实现/风格/取舍时，Agent 回复中携带方案列表（2-3 个）；
- 前端渲染 MultiOptionCard：每个方案含 标题/目标/做法/影响/成本/推荐徽标；
- 用户点选一个方案 → 回调把所选方案 id 发给会话流，后续执行按该方案进行；
- 方案差异明显时用对比表展示（维度 | 方案1 | 方案2 | 方案3），推荐方案加「推荐」徽标。

【组件清单（每个独立文件）】
- features/workbench/components/MultiOptionCard.tsx（方案选择）
- features/workbench/components/ToolRunCard.tsx（工具调用：参数折叠/状态机/耗时/可重试）
- ThinkingBlock 增强：可折叠"推理过程"，默认收起，aria-expanded 语义正确
- Composer 增强：流式期间显示"停止"，支持打断；可选语音按钮（本轮只放 UI 占位）

【交互与状态】
- 状态机：idle → streaming → tool-running → awaiting-choice → done / error / interrupted；
- 方案选择是阻塞交互（awaiting-choice），选择后才继续；
- 所有可点元素有真 handler（选择方案/重试/展开/停止），禁止僵尸按钮。

【铁律】
- 动效只动 transform/opacity，反馈 ≤200ms；尊重 prefers-reduced-motion；
- 键盘可达、aria 标注（radiogroup 语义给方案选择）；
- 无 emoji 图标，用 shared/ui Icons；样式走令牌。

【验收】
- tsc/lint/test 全绿；MultiOptionCard 有交互单测（选择→回调、键盘选择）；
- 桌面 + 窄屏（390px）均可用，方案卡窄屏堆叠为纵向。
```

### 提示词 3：状态管理与数据层收敛（P1）

```text
你是前端实现 Agent，收敛全局状态与服务端数据缓存，提升可维护性与性能。

【做法】
- 引入 Zustand 管理全局状态（会话列表/当前会话 UI/主题/偏好），局部 UI 状态保持本地；
- 引入 TanStack Query 管理服务端数据（产物、会话、审计列表、设置），带缓存失效与重试；
- 迁移现有手写列表请求到 query 层（保留 streaming 通道不受影响）；
- 会话草稿与用户偏好持久化到 localStorage/IndexedDB（大小限制内）。

【约束】
- 包体积：按需引入，仅主流程所需；避免状态库滥用（能局部就不用全局）；
- 保持现有 features/ 分层与 eslint-boundaries 规则，不破坏边界；
- 服务端事件流（SSE）不得被 query 缓存吞掉，流式路径保持独立。

【验收】
- 列表页切换不重复拉取（缓存命中）；失效后刷新；
- 会话草稿刷新页面可恢复；
- tsc/lint/test 全绿；关键列表请求有测试替身测试。
```

### 提示词 4：动效与微交互打磨（P1）

```text
你是前端实现 Agent，为工作台添加克制的动效，提升"AI 过程"的可读性与质感。

【要做】
- 流式气泡逐块 rise-in（现有复用）；工具卡片出现/完成/失败的状态过渡；
- 方案卡选中态过渡；面板抽屉开合（transform 位移，≤250ms）；
- 全局 prefers-reduced-motion 检测，为 true 时全部动效瞬时完成；
- 可选 Framer Motion：仅用于列表布局动画（AnimatePresence 进出场），不用它做轮询/自动播放。

【禁止】
- 全站滚动揭示、发光/彩虹、卡顿的大面积 blur、无限循环动画；
- 动效时长 >300ms 的交互反馈（内容流式除外）；
- 为动效引入重依赖或增大主包（Framer Motion 若引入需确认 gzip 预算）。

【验收】
- reduced-motion 下动效全部禁用（自动化断言）；
- 动画不阻塞交互（无 layout thrash）；tsc/lint/test 全绿。
```

### 提示词 5：性能与可访问性验收（对应比赛评分 3% + 3%）

```text
你是前端验收 Agent，对改造后的前端做性能与可访问性验收，输出问题清单与修复建议。

【性能验收】
- 首屏：构建产物体积（主包 gzip ≤250KB 预算）、阻塞资源、图片懒加载、代码分割点是否合理；
- 渲染：重渲染热点（Profiler 抽查 Composer/流式列表）、大列表虚拟化、useEffect 是否用于渲染逻辑；
- 资源：整库引入检查（tree-shaking）、重复依赖、缓存策略（产物/静态资源 hash）。
【可访问性验收】
- 键盘全流程走通（Tab 顺序、焦点可见、Esc 关闭弹层）；
- aria：方案选择 radiogroup、折叠区 aria-expanded、图标按钮 aria-label、toast aria-live；
- 颜色对比 ≥4.5:1；语义不靠颜色单独传达；输入框移动端 ≥16px。
【输出】
- 按 P0/P1/P2 分级问题清单（附 文件:行 与修复建议）；达标项与亮点列出；
- 每项给量化证据（体积数字、Profiler 耗时、axe 结果），不空泛打分。
【约束】只验收不改代码；结论可执行；未覆盖范围如实标注。
```

---

## 四、比赛评分映射（前端工程质量 10%）

| 评分项 | 分值 | 本方案对应 |
|---|---|---|
| 前端代码质量 | 4% | TS 严格模式 + eslint（boundaries/jsx-a11y/import）+ 原语与组件单测 + 状态机清晰 |
| 组件化与架构设计 | 3% | app/features/shared 分层 + 原子→分子组件体系 + Zustand/Query 分层 + 无循环依赖 + 可复用原语 |
| 前端性能优化 | 3% | 令牌化样式零冗余、懒加载/代码分割、主包预算 250KB、缓存与虚拟化、验收提示词 5 |
| 亮点加分 | — | 多方案决策（生成式 UI）、过程可视化（ToolRun/Thinking/Subagent）、语音（Web Speech）、端侧 AI（Transformers/WebGPU，P2） |

---

## 五、落地节奏建议

1. **先跑提示词 1**（令牌+基础层）——不动现有功能，风险最低。
2. **再跑提示词 2**（多方案 + AI 交互组件）——比赛核心亮点，独立可演示。
3. 时间充裕再依次：3（状态/缓存）→ 4（动效）→ 5（验收闭环）。
4. 每次阶段完成跑 `npm run typecheck && npm run lint && npm run test`，最后 playwright e2e 回归。
