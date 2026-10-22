# 验收记录：毛胚 DoD 12 条（逐条勾选 + 证据）

> 对应计划书 2.2 表 2-1。全部满足才算毛胚交付完成。
> 证据要求：截图路径 / 命令输出摘录 / 文件行号。**没证据 = 未完成**。
> 状态标记：✅ 已验 / ⚠️ 部分 / ❌ 未验。

## 汇总

> 最近实测：2026-10-22 22:20（mock 模式，后端 8000 / 前端 5173）。
> 每条的详细证据见下方「证据栏」与「附录：本地实测记录」。

| # | 组别 | 验收项 | 状态 | 证据 |
|---|------|--------|------|------|
| 1 | 可运行 | docker compose up 后 3 分钟内可访问 | ⚠️ | 见下方 E1（本机无 Docker，仅静态校验） |
| 2 | 可运行 | 未配置真实模型 Key 时 mock 模式可完整演示 | ✅ | `/api/health` 返回 `mode=mock`；10/10 smoke 全绿 |
| 3 | 可演示 | 5 分钟 Demo 脚本可完整走通，不中断 | ⚠️ | `docs/demo.md` 已交付；链路经测试走通，尚未录屏 |
| 4 | 可演示 | 产物可下载且能被 Word 正常打开 | ✅ | smoke 用 python-docx 打开校验；DOCX 37KB |
| 5 | 可演示 | 审批卡出现后，未确认不会有任何外部写操作 | ✅ | 拒绝链路用例：outbox 快照无新增 |
| 6 | 可扩展 | 新增一个工具只需在 registry 注册，不改核心流程 | ⚠️ | 注册表与文档已就绪；echo 工具现场演示待做 |
| 7 | 可扩展 | 连接器、子智能体、技能均有目录与接口占位 | ✅ | `tools/ connectors/ subagents/ skills/ store/` 均存在 |
| 8 | 可扩展 | SQLite → PostgreSQL 有迁移脚本与说明 | ⚠️ | `deploy/migrations/0001_init.sql` 已交付；本机无 PG 未执行 |
| 9 | 可交接 | README 含架构图、启动步骤、已知问题 | ✅ | README 命令已实测（Docker/make 除外，见 KNOWN_ISSUES） |
| 10 | 可交接 | 10 条 smoke 用例，至少 8 条通过 | ✅ | `10 passed in 7.88s`（直连 8000 与经 Vite 代理 5173 各跑一次） |
| 11 | 可技术合格 | 接口有 OpenAPI 文档，事件协议有版本号 | ✅ | `/openapi.json` 10 条路径；事件 `version=1` 由用例断言 |
| 12 | 可技术合格 | 无密钥、无个人信息硬编码在仓库 | ✅ | 本地复跑 CI secret-scan：无命中 |

> ⚠️ 项为尚未完成现场验证的部分；验收时由 Lead/验收人执行后改为 ✅ 并补证据。

---

## 证据栏

### E1 docker compose 3 分钟内可访问
- 前置：Docker Desktop / docker engine 可用。
- 命令：`docker compose up --build -d`，计时到 `curl -fsS http://127.0.0.1:8080/` 返回 200。
- 证据：命令输出 + 秒表截图；`docker compose ps` 两个服务 healthy。
- 备注：当前开发机未安装 Docker（见 KNOWN_ISSUES #1），已改为 YAML/配置静态校验。

### E2 无真实 Key 的 mock 演示
- 命令：`MOCK_MODE=true`（默认）启动，`curl -s /api/health`，输出 `"mode":"mock"`。
- 断网后按 `docs/demo.md` 走一遍 1:00→4:30。
- 证据：health 响应 + 断网演示截图。

### E3 5 分钟 Demo
- 依据 `docs/demo.md` 时间轴逐项执行，录屏 5 分钟。
- 证据：录屏文件路径（不提交大文件，放 `data/` 或外部链接）。

### E4 产物可下载且 Word 可打开
- 命令：`curl -o demo.docx http://127.0.0.1:8000/api/artifacts/<aid>/download`，
  然后 `python -c "import docx; d=docx.Document('demo.docx'); print(len(d.paragraphs))"`。
- 证据：下载文件 + Word 打开截图 + 段数输出。
- 自动化：`tests/test_smoke.py::test_full_flow_approve_download_docx` 已用 python-docx 打开校验。

### E5 审批未确认无外部写操作
- 步骤：出现审批卡后**不审批**，查看 mock 发件箱目录 / 审计 `approvals.decision=pending`；
  再点拒绝，确认发件箱无新增文件（拒绝链路测试 `test_approval_rejected`）。
- 证据：发件箱目录前后对比（`ls -la` 输出）+ 测试用例结果。

### E6 新增工具只改 registry
- 步骤：按 `backend/tools/` 的注册方式加一个 echo 工具，重启后确认主流程可调用；不改 `main.py`/`agent.py` 主流程。
- 证据：diff 只涉及工具文件 + 注册一行；调用结果截图。

### E7 扩展点目录与接口占位
- 核对清单（计划书附录 A E1–E10，以及 `README.md`「扩展点清单」）：
  `backend/tools/registry.py`、`backend/connectors/base.py`、`backend/subagents/registry.py`、
  `backend/skills/`、`backend/store/repo.py`、`docs/events.md`。
- 证据：目录树输出 + 每处接口的一行说明。

### E8 迁移脚本
- `deploy/migrations/0001_init.sql` 为 PostgreSQL 语法（JSONB / TIMESTAMPTZ / CHECK / 索引）。
- 验证：`psql "$DATABASE_URL" -f deploy/migrations/0001_init.sql`；或静态解析 SQL 通过。
- 证据：迁移执行日志 + 四张表 `\dt` 输出。
- 当前：本机无 PG 实例，脚本已交付并含 SQLite 兼容说明（KNOWN_ISSUES #3）。

### E9 README 可交接
- 非开发者按 README 从零操作，10 分钟内访问页面；架构图、目录说明、已知问题链接齐全。
- 证据：README 逐条命令执行记录（见 `docs/acceptance.md` 附录实测表）。

### E10 10 条 smoke ≥ 8 通过
- 命令：`pytest tests -v --base-url=http://127.0.0.1:8000`
- 证据：pytest 输出（见下表，验收时填写实际结果）。

### E11 OpenAPI + 事件版本号
- 后端启动后访问 `http://127.0.0.1:8000/docs` 与 `/openapi.json`；
  `docs/events.md` 每帧 `data` 含 `version:1`。
- 证据：/docs 截图 + openapi 中 4 个主链路路径；tests 中 `test_health` 之外的契约断言。

### E12 无密钥/个人信息
- 命令：`.github/workflows/ci.yml` 的 secret-scan job（本地可复制 grep），
  或 `grep -rn "sk-" --exclude-dir=.venv .`。
- 证据：CI 通过截图 / 本地扫描无命中。
- 约定：示例邮箱一律 `me@example.com`。

---

## 附录：本地实测记录（2026-10-22）

环境：Windows、Python 3.13.1、Node 24.14；后端 mock 模式跑在 127.0.0.1:8000，
前端 Vite 跑在 127.0.0.1:5173；无 Docker、无 make。

```text
# 1) 健康检查
$ curl -s http://127.0.0.1:8000/api/health
{"trace_id":"...","status":"ok","mode":"mock","model":"mock-scripted","version":"0.1.0",
 "mock":true,"degraded":false,"tools":6,"subagents":3,"skills":["weekly-report"],"prompt_version":"1.0.0"}

# 2) smoke（直连后端）
$ .venv/Scripts/python.exe -m pytest tests -v --base-url=http://127.0.0.1:8000
tests/test_smoke.py::test_health PASSED
tests/test_smoke.py::test_create_thread_and_list PASSED
tests/test_smoke.py::test_upload_material_txt_and_docx PASSED
tests/test_smoke.py::test_upload_unsupported_type_415 PASSED
tests/test_smoke.py::test_full_flow_approve_download_docx PASSED
tests/test_smoke.py::test_approval_rejected PASSED
tests/test_smoke.py::test_not_found_404 PASSED
tests/test_smoke.py::test_duplicate_approval_409 PASSED
tests/test_smoke.py::test_audit PASSED
tests/test_smoke.py::test_preview PASSED
10 passed in 8.05s

# 3) smoke（经 Vite 代理，验证前端 /api 代理 + SSE 不缓冲）
$ .venv/Scripts/python.exe -m pytest tests -q --base-url=http://127.0.0.1:5173
10 passed in 8.15s

# 4) OpenAPI
$ curl -s http://127.0.0.1:8000/openapi.json | python -c "..."
openapi paths: 10（含 /api/threads、/runs/stream、/approvals/{id}、/artifacts/{id}/download 等）

# 5) 前端构建
$ cd frontend && npm run build
✓ 72 modules transformed. ✓ built in 1.28s

# 6) 样例与导出脚本
$ .venv/Scripts/python.exe scripts/make_sample.py --out data/samples/meeting_notes.docx
已生成样例：data\samples\meeting_notes.docx（37619 字节，24 段，约 564 字）
$ .venv/Scripts/python.exe scripts/export.py
已导出到 data\export\export.json（242583 字节）：threads=60, messages=166, approvals=42, artifacts=93
$ .venv/Scripts/python.exe scripts/export.py --import data/export/export.json
已回灌到 data\app.db： threads=60, messages=166, approvals=42, artifacts=93

# 7) docker / make（本机不可用）
$ docker --version
bash: docker: command not found
$ make --version
bash: make: command not found
→ 见 KNOWN_ISSUES #1/#2；compose 用 PyYAML 静态校验通过
```

> 这些记录来自交付负责人本地实测；CI 上会以 `.github/workflows/ci.yml` 自动复跑
> secret-scan / backend-test / frontend-build / contract-check。

