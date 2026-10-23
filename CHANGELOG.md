# Changelog

本文件格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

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
