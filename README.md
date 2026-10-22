# office-agent-mvp

> 两周交付的「办公 Agent 毛胚」：骨架完整、关节齐全、器官简化。
> 从上传材料 → 生成计划 → 工具调用 → 高风险审批 → DOCX 产物下载，是一条真实链路。
> 默认 **mock 模式**：无 API Key、断网也能完整演示。

[![mock-first](https://img.shields.io/badge/mock--first-true-blue)](#mock-模式)
[![tests](https://img.shields.io/badge/smoke-10%20cases-green)](tests/README.md)
[![contract](https://img.shields.io/badge/events-v1-informational)](docs/events.md)

## 目录

- [这个项目是什么](#这个项目是什么)
- [架构](#架构)
- [目录结构](#目录结构)
- [快速开始（10 分钟）](#快速开始10-分钟)
- [Docker Compose 启动](#docker-compose-启动)
- [mock 模式](#mock-模式)
- [5 分钟 Demo](#5-分钟-demo)
- [测试](#测试)
- [辅助脚本](#辅助脚本)
- [环境变量](#环境变量)
- [扩展点清单](#扩展点清单)
- [已知问题](#已知问题)
- [文档索引](#文档索引)

## 这个项目是什么

一个**单用户、桌面优先**的办公 Agent 工作台毛胚，用来验证产品形态而不是交付产品：

- **端到端可跑**：输入任务到产物下载是一条真实链路（FastAPI + SSE + DOCX 生成）。
- **过程可见**：计划卡、工具卡、审批卡、产物卡都能在界面看到。
- **可替换**：工具 / 连接器 / 子智能体 / 存储都有接口与注册表，目录即未来服务边界。
- **可降级**：模型与邮箱都有 mock 实现；真实模型失败自动降级并标注。
- **可交接**：一条命令启动、README + 已知问题 + ADR + 验收记录齐全。

本版**明确不做**：多用户与权限、知识库/向量检索、表格图表、真实邮件发送与 OAuth、
移动端适配、高可用/监控（见计划书表 2-2）。已知妥协见 [KNOWN_ISSUES.md](KNOWN_ISSUES.md)。

## 架构

```mermaid
flowchart LR
    subgraph Browser["浏览器（桌面）"]
        UI["React + Vite 工作台<br/>ChatStream / PlanCard<br/>ApprovalCard / ArtifactCard"]
    end

    subgraph Web["web 容器 :8080"]
        NG["Nginx<br/>静态资源 + /api 反代<br/>SSE: buffering off"]
    end

    subgraph API["api 容器 :8000"]
        BFF["FastAPI BFF<br/>/api/* + OpenAPI"]
        AG["Agent 装配层<br/>(内置确定性引擎 / deepagents 适配位)"]
        ST["repo 仓储接口<br/>SQLite 默认 / PostgreSQL 可切"]
        TOOLS["tools registry<br/>file.read / doc.generate_report<br/>mail.send(mock)"]
    end

    LLM["模型<br/>mock 默认 / 真实 API 可选"]
    MAIL["邮件<br/>mock 发件箱<br/>（绝不真实外发）"]
    DISK[("data/<br/>uploads · artifacts<br/>outbox · app.db")]

    UI -- "HTTP / SSE" --> NG
    NG -- "proxy /api" --> BFF
    BFF --> AG
    AG --> TOOLS
    AG -. "可选" .-> LLM
    TOOLS --> ST
    TOOLS -. "审批后写入" .-> MAIL
    ST --> DISK
```

关键设计（详见 [ADR 0001](docs/adr/0001-minimal-architecture.md)）：

1. **单容器启动**：只需 web + api 两个服务，无消息队列、无对象存储。
2. **进程内跑 Agent**：与 BFF 同进程，`backend/agent.py` 是唯一装配入口，未来可整体拆出。
3. **接口先行**：工具/连接器/子智能体/存储全部接口化，mock 是一等公民（[ADR 0002](docs/adr/0002-mock-first.md)）。
4. **第一版引擎**：内置确定性脚本引擎，保留 deepagents 适配位（[ADR 0003](docs/adr/0003-builtin-engine-vs-deepagents.md)）。
5. **契约冻结**：[docs/events.md](docs/events.md) 与 [docs/api.md](docs/api.md) 是前后端合同，只允许追加。

## 目录结构

```text
office-agent-mvp/
├── backend/                  # FastAPI + Agent（后端负责人维护）
│   ├── main.py               # HTTP 入口：/api/*（含 SSE）
│   ├── agent.py              # 唯一装配入口（引擎选择、事件产出）
│   ├── tools/                # 工具注册表与实现（file/doc/mail/todo）
│   ├── connectors/           # 连接器接口 + mock 实现
│   ├── subagents/            # 子智能体注册表（1 个实现 + 占位）
│   ├── skills/               # 技能目录（周报写作 SKILL.md）
│   └── store/                # 仓储接口 + SQLite 实现
├── frontend/                 # React + Vite + TS + Tailwind 工作台
│   └── src/                  # 页面 / 组件 / SSE 客户端 / 事件类型
├── deploy/
│   ├── nginx.conf            # 生产反代（静态 + /api + SSE 不缓冲）
│   ├── migrations/0001_init.sql  # PostgreSQL DDL（四张表，含 SQLite 兼容说明）
│   └── requirements.api.txt  # api 镜像运行时依赖
├── docs/
│   ├── api.md                # 接口契约 v1（已冻结）
│   ├── events.md             # SSE 事件协议 v1（已冻结）
│   ├── demo.md               # 5 分钟 Demo 脚本
│   ├── acceptance.md         # DoD 12 条逐条勾选 + 证据
│   └── adr/                  # 架构决策记录 0001-0003
├── scripts/
│   ├── make_sample.py        # 生成演示用会议记录 DOCX
│   └── export.py             # 四张表导出/回灌 JSON
├── tests/                    # 10 条黑盒 smoke（pytest + httpx）
├── data/                     # 运行时数据（gitignore）：uploads/artifacts/outbox/app.db
├── docker-compose.yml        # web:8080 + api:8000
├── Dockerfile.api / Dockerfile.web
├── .dockerignore             # 构建上下文裁剪（排除 .venv / node_modules / data）
├── .env.example              # 环境变量模板（复制为 .env）
├── .github/workflows/ci.yml  # 3 个门禁：pytest / 前端 build / 密钥扫描
├── Makefile                  # 便捷命令（Windows 无 make 时用原始命令）
├── KNOWN_ISSUES.md           # 已知问题（含影响与绕过方式）
└── README.md
```

## 快速开始（10 分钟）

前置：**Python 3.13**、**Node.js 20+**。Docker 方式见下一节。

### 1. 准备 Python 虚拟环境（约 2 分钟）

Windows PowerShell / CMD：

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -i https://mirrors.aliyun.com/pypi/simple -r deploy/requirements.api.txt pytest httpx python-docx pypdf
```

macOS / Linux：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -i https://mirrors.aliyun.com/pypi/simple -r deploy/requirements.api.txt pytest httpx python-docx pypdf
```

> **镜像源**：本机实测官方 PyPI 与清华镜像不可达（curl 超时），**阿里云镜像可用**：
> `-i https://mirrors.aliyun.com/pypi/simple`。若你的网络环境不同，可换回官方源。
> 运行依赖以 [`deploy/requirements.api.txt`](deploy/requirements.api.txt) 为准（后端目录未提供独立 requirements.txt）。

### 2. 配置环境变量

Windows：

```bat
copy .env.example .env
```

macOS / Linux：

```bash
cp .env.example .env
```

默认值即 mock 模式，无需修改；**不要**把真实 Key 写进仓库。

### 3. 启动后端（终端 A）

Windows：

```bat
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

macOS / Linux：

```bash
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

验证（另开终端）：

```bash
curl -s http://127.0.0.1:8000/api/health
# {"trace_id":"...","status":"ok","mode":"mock",...}
```

接口文档：<http://127.0.0.1:8000/docs>（OpenAPI 自动生成）。

### 4. 启动前端（终端 B）

```bash
cd frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:5173>，上传素材、下达任务、走审批、下载产物。

### 5. 生成演示素材（可选但推荐）

```bash
.venv/Scripts/python.exe scripts/make_sample.py
# 已生成样例：data/samples/meeting_notes.docx（...）
```

## Docker Compose 启动

前置：Docker Desktop / Docker Engine（含 compose v2）。

```bash
cp .env.example .env          # 可选：不建 .env 也会用默认的 mock 配置
docker compose up --build -d
docker compose ps             # 两个服务都应为 healthy
```

- 工作台：<http://127.0.0.1:8080>
- 健康检查：`curl -s http://127.0.0.1:8000/api/health`
- 数据卷：`app-data`（`/app/data`：uploads / artifacts / outbox / app.db）
- 日志：`docker compose logs -f api`
- 停止并清理：`docker compose down -v`

> 校验配置：`docker compose config`。当前开发机未安装 Docker，容器链路未在本机实测，
> 见 [KNOWN_ISSUES.md](KNOWN_ISSUES.md) #1。

## mock 模式

`MOCK_MODE=true`（默认）时：

- **不调用任何外部模型**，由内置确定性脚本引擎按固定剧本产出计划、工具调用、审批与 DOCX；
  SSE 时序与真实模式一致（含 `message.delta` 流式增量）。
- **邮件只写本地 mock 发件箱**（`data/outbox/`），绝不真实外发；审批拒绝时零写入。
- CI 与本地测试无需网络；断网可完整演示。

切真实模型：在 `.env` 设置 `MOCK_MODE=false`、`MODEL_PROVIDER=openai`、`MODEL_NAME`、`OPENAI_API_KEY`、
`OPENAI_BASE_URL` 后重启 api。模型超时/限流会自动降级回 mock，事件带 `degraded:true`，
前端顶部提示「当前使用演示模式」。详见 [ADR 0002](docs/adr/0002-mock-first.md)。

## 5 分钟 Demo

完整时间轴、讲解词与演示前检查清单见 **[docs/demo.md](docs/demo.md)**。摘要：

1. 0:00 打开页面，展示三栏布局与空状态；
2. 0:30 上传 `data/samples/meeting_notes.docx`；
3. 1:00 输入「把这份材料整理成 600 字周报，发我邮箱草稿」；
4. 1:30 计划卡 4 条 todos 逐条打勾；
5. 2:30 工具卡展示 `file.read` / `doc.generate_report` 入参与结果；
6. 3:30 **先点「拒绝」** 演示拦截，再重新发起并「批准」；
7. 4:30 产物预览 + 下载 DOCX（Word 可打开）；
8. 4:45 审计记录（runs / approvals / artifacts）。

## 测试

```bash
# 先启动后端（见上文），再执行
.venv/Scripts/python.exe -m pytest tests -v
# 指定后端地址
.venv/Scripts/python.exe -m pytest tests -v --base-url=http://127.0.0.1:8000
```

10 条黑盒 smoke：health、建会话、上传、SSE 全链路（事件顺序/审批挂起/批准收尾/DOCX 校验）、
审批拒绝、404/409/415 错误路径、审计、预览。详见 [tests/README.md](tests/README.md)。
验收要求 ≥ 8 条通过（DoD 第 10 条）。

## 辅助脚本

```bash
# 生成演示用会议记录 DOCX（无个人信息，邮箱为 example 域名）
.venv/Scripts/python.exe scripts/make_sample.py --out data/samples/meeting_notes.docx

# 导出四张表为 JSON（默认 data/export/export.json）
.venv/Scripts/python.exe scripts/export.py --out data/export/export.json

# 回灌（upsert；--replace 先清空目标表）
.venv/Scripts/python.exe scripts/export.py --import data/export/export.json
```

`export.py` 读取 `DATABASE_URL`（或 `--db` 指定 SQLite 文件）；PostgreSQL 导出需自行扩展（脚本内注明）。

## 环境变量

完整模板见 [.env.example](.env.example)。核心变量：

| 变量 | 作用 | 默认值 |
|------|------|--------|
| `MOCK_MODE` | 是否使用 mock 模型与连接器 | `true` |
| `MODEL_PROVIDER` / `MODEL_NAME` | 模型供应商与型号 | `mock` / `mock-scripted` |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | 真实模式凭据与兼容接口地址（**不入库**；`MODEL_API_KEY` 仅作计划书命名占位） | 空 / `https://api.openai.com/v1` |
| `MOCK_MODEL_SPEED` | mock 流式输出速度 | `0.05` |
| `MODEL_TIMEOUT_SECONDS` | 真实模型调用超时 | `20` |
| `DATABASE_URL` | SQLite 或 PostgreSQL 连接串 | `sqlite:///data/app.db` |
| `UPLOAD_DIR` / `ARTIFACT_DIR` / `OUTBOX_DIR` | 上传、产物、mock 发件箱目录 | `./data/uploads` / `./data/artifacts` / `./data/outbox` |
| `APPROVAL_RULES` | 需审批的工具（逗号分隔） | `mail.send,file.delete` |
| `APPROVAL_TIMEOUT_SECONDS` | 审批等待上限 | `180` |
| `MAIL_TO` | mock 收件人（示例邮箱） | `me@example.com` |
| `ALLOWED_ORIGINS` | 允许的前端来源（CORS） | `http://127.0.0.1:5173,...` |
| `MAX_UPLOAD_MB` | 上传大小上限 | `20` |

## 扩展点清单

对应计划书附录 A 的 E1–E10，验收时逐条演示或展示代码位置：

| # | 扩展点 | 位置 | 验收方式 |
|---|--------|------|----------|
| E1 | 工具注册表 | `backend/tools/registry.py` | 现场新增 echo 工具，重启后可调用 |
| E2 | 连接器接口 + mock | `backend/connectors/base.py` | `MOCK_MODE` 切换前后主链路均可用 |
| E3 | 子智能体注册表 | `backend/subagents/registry.py` | 1 个实现 + 2 个占位声明 |
| E4 | 技能目录 | `backend/skills/` | 展示 `weekly-report/SKILL.md` 被加载的日志 |
| E5 | 存储抽象 | `backend/store/repo.py` + `deploy/migrations/` | repo 接口 + SQLite 实现 + PG 迁移脚本 |
| E6 | 事件协议 v1 | `docs/events.md` + `frontend/src/types/events.ts` | 两边一一对应 |
| E7 | 审批策略配置 | `APPROVAL_RULES` | 改配置后新增审批工具生效 |
| E8 | 特性开关 | 前端占位页开关 | 关闭后占位页入口消失 |
| E9 | mock 模型 | `MOCK_MODE` | 断网启动完整演示 |
| E10 | 导出脚本 | `scripts/export.py` | 导出四张表 JSON 并可回灌 |

> 目录与接口占位以 `backend/` 实际实现为准；若某项尚未落地，按 [docs/acceptance.md](docs/acceptance.md)
> 的 E7 证据项记录差异，不在此处虚报。

## 已知问题

先读 **[KNOWN_ISSUES.md](KNOWN_ISSUES.md)**。演示前重点确认：

- 本机无 Docker / make 时的替代验证方式；
- 干净环境先跑 `scripts/make_sample.py` 生成演示素材；
- 测试前必须先启动后端；
- SQLite 单机限制与 PostgreSQL 迁移路径。

## 文档索引

| 文档 | 内容 |
|------|------|
| [docs/api.md](docs/api.md) | 接口契约 v1（已冻结，只允许追加） |
| [docs/events.md](docs/events.md) | SSE 事件协议 v1（已冻结） |
| [docs/demo.md](docs/demo.md) | 5 分钟 Demo 脚本 + 演示前检查清单 |
| [docs/acceptance.md](docs/acceptance.md) | DoD 12 条勾选 + 证据模板 |
| [docs/adr/0001](docs/adr/0001-minimal-architecture.md) | 单容器 + 进程内 Agent |
| [docs/adr/0002](docs/adr/0002-mock-first.md) | mock 先行与降级 |
| [docs/adr/0003](docs/adr/0003-builtin-engine-vs-deepagents.md) | 内置引擎 vs deepagents |
| [tests/README.md](tests/README.md) | smoke 用例与运行方式 |
| [deploy/migrations/0001_init.sql](deploy/migrations/0001_init.sql) | PostgreSQL 四表 DDL |

## 许可

内部演示项目，未开源。
