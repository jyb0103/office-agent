# Frontend · Office Agent 工作台

React 19 + Vite 7 + TypeScript + Tailwind CSS v4 + react-router-dom。单页三区布局，
由 `docs/events.md` 的 SSE 事件驱动状态机；所有请求走 `src/lib/api.ts`。

## 命令

```bash
npm install                      # registry 慢时加 --registry=https://registry.npmmirror.com
npm run dev                      # http://127.0.0.1:5173（/api 代理到 http://127.0.0.1:8000）
npm run build                    # tsc -b && vite build（零错误）
npm run typecheck                # 仅类型检查
```

联调时如果后端不在 8000：

```bash
VITE_API_TARGET=http://127.0.0.1:8099 npm run dev
```

`?mock=1`（或 `VITE_MOCK=1`）启用本地 mock 事件流：事件序列与 `docs/events.md`
一致，走同一套 reducer，用于后端未就绪时的演示兜底。

## 目录

```
src/
  pages/Workbench.tsx        三区工作台（左 220 / 中自适应 / 右 380，<1024 右栏抽屉）
  pages/PlaceholderPage.tsx  /settings /knowledge /tasks「即将上线」占位页
  components/
    chat/ChatStream.tsx      对话流：自动滚动、回到底部、卡片按事件顺序内联
    chat/MessageBubble.tsx   用户/助手/系统消息 + typing 光标
    cards/PlanCard.tsx       todos、进行中高亮、完成打勾、可折叠
    cards/ToolCard.tsx       入参/出参折叠、失败标红、敏感字段脱敏
    cards/ApprovalCard.tsx   阻塞式审批（批准并继续/拒绝/查看详情）
    cards/ArtifactCard.tsx   iframe 预览 + 下载 + 元数据
    cards/SubagentCard.tsx   子智能体状态
    layout/SessionList.tsx   会话列表 + 新建 + 模板 + 占位页导航
    layout/StatusBar.tsx     模式/连接/降级提示 + 错误条重试 + 通知
    layout/RightPanel.tsx    审批 + 产物 + 素材
    layout/AuditDrawer.tsx   审计记录
    Composer.tsx             多行输入、Enter 发送、上传、停止
    EmptyState.tsx           空状态引导（上传素材/选模板/输入任务）
  state/workbench.ts         reducer + 状态机 idle/streaming/waiting_approval/done/error
  state/useWorkbench.ts      API 调用与 action 编排
  lib/api.ts                 baseURL、超时、统一 ApiError、trace_id
  lib/sse.ts                 fetch ReadableStream 解析 SSE（支持 abort、未知事件忽略）
  lib/mockRun.ts             本地 mock 事件流 fixture（仅 ?mock=1）
  types/events.ts            与 docs/events.md 一一对应（version=1）
  types/api.ts               与 docs/api.md 对应
  config/featureFlags.ts     占位页入口开关
  config/templates.ts        周报/纪要/文件摘要模板
```

## 约定

- 设计 token 在 `src/index.css` 的 `@theme` 中（颜色/字号/间距/圆角/阴影），换皮只改这里。
- 组件只接收纯数据 props，不直接 fetch；事件类型统一在 `types/events.ts`。
- 状态迁移只由 reducer 处理，组件只读 `state.status`。
- `tool.finished.subagent` 为契约允许的可选追加字段，用于渲染子智能体卡；缺失则忽略。

## 截图（frontend/screenshots/）

真实后端（8000 mock 模式，已联调通过）：

| 文件 | 内容 |
| --- | --- |
| `home.png` | 初始空状态 + 三区布局 |
| `real-backend-upload.png` | 上传 txt 后的素材卡 |
| `real-backend-streaming.png` | 流式输出 + 计划卡 + 工具卡 + 子智能体卡 |
| `real-backend-approval.png` | 审批卡阻塞（输入禁用） |
| `real-backend-done.png` | 完成态：产物卡 + 用量摘要 + 审计入口 |
| `real-backend-reject.png` | 拒绝态：动作被拦截、产物保留、审批历史 |
| `real-backend-artifact.png` | 产物卡元数据（预览 iframe / 下载 / sha256） |
| `real-backend-history.png` | 选中历史会话：消息 + 产物 + 审批从接口恢复 |
| `real-backend-audit.png` | 审计抽屉（运行摘要 / 审批 / 产物） |
| `settings.png` | /settings 占位页（/knowledge、/tasks 同款） |

本地 mock 事件流与边界态：`streaming.png`、`approval.png`、`done.png`、`audit.png`、
`reject.png`（拒绝）、`stop.png`（停止）、`error.png`（run.failed 错误条 + 重试）、
`narrow-drawer.png`（<1024 抽屉）、`home-real.png`（后端断开时的降级提示）、
`sse-transport-*.png`（用临时 HTTP+SSE 服务校验传输层：审批恢复 / 产物预览 / 上传）。
