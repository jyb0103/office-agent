# 已知问题清单（KNOWN ISSUES）

> 计划书 9.3「最小质量体系」要求所有未修问题记录在此，D9 前完成。
> 每条格式：**现象 → 影响 → 绕过方式**。演示前先读一遍。
> 最后更新：2026-10-22

## 汇总

| # | 问题 | 影响 | 是否有绕过 | 计划 |
|---|------|------|-----------|------|
| 1 | 开发机未安装 Docker | 无法本地执行 `docker compose up` 实测 | 有（改用 YAML/配置静态校验 + 本地进程启动） | V1.0 CI 上验证 |
| 2 | 开发机未安装 GNU make | `make xxx` 命令不可用 | 有（README 每条命令均给出原始命令） | 可选安装 |
| 3 | 本机无 PostgreSQL 实例 | 迁移脚本未在真实 PG 上执行 | 有（SQLite 跑主链路；脚本按 PG 语法静态校验） | 部署机验证 |
| 4 | 单进程内跑 Agent | 长任务阻塞 worker，无法水平扩展 | 有（演示单人使用；超时重试） | V1.0 拆 Agent Server |
| 5 | SQLite 并发写弱 | 多实例/并发写场景不稳定 | 有（单实例演示；`DATABASE_URL` 可切 PG） | V1.0 换 PG |
| 6 | 无真实账号体系 | 数据不隔离，无法区分用户 | 有（单用户演示） | V1.0 加 users+JWT |
| 7 | 审批策略写死在配置 | 改 `APPROVAL_RULES` 需重启 | 有（改 .env 后重启 api） | V1.5 抽成配置中心 |
| 8 | 无断点续跑/重试 | API 进程崩溃时运行中任务丢失 | 有（重新发起；审批 180s 超时转 `run.failed` 可重试） | V1.0 启用检查点 |
| 9 | 真实模式未做端到端验证 | 仅 mock 链路经过 CI 验证 | 有（mock 一等公民，演示不依赖真实模型） | D7 真实验证 |
| 10 | 前端移动端未适配 | 小屏布局拥挤 | 有（桌面演示，1440×900） | V1.0 M4 |
| 11 | 演示依赖预置样例文件 | `data/samples/meeting_notes.docx` 缺失时 Demo 0:30 卡住 | 有（`python scripts/make_sample.py` 重新生成） | 随仓库生成 |
| 12 | 本机 pytest 首跑需先起后端 | 未启动 api 时测试全失败（连接错误） | 有（`tests/README.md` 写明先启动；CI 自动起） | 提供 TestClient 模式 |
| 13 | Windows 代理变量干扰 httpx | 直接 `httpx.Client()` 报 `Invalid port: ':1]'`（NO_PROXY 含 `[::1]`） | 已修（测试 `trust_env=False`） | 已解决，保留记录 |

---

## 1. 开发机未安装 Docker

- **现象**：`docker --version` → `command not found`；`docker compose version` 同样不可用。
- **影响**：DoD 第 1 条（compose 3 分钟可访问）无法在本机实测；镜像构建未执行。
- **绕过**：
  1. 用本地方式验证等价链路：`.venv` 起 uvicorn 8000 + `npm run dev` 5173；
  2. 用 `python -c "import yaml; yaml.safe_load(open('docker-compose.yml'))"` 做 YAML 语法校验；
  3. `nginx -t` 不可用时按语法逐项人工核对（`deploy/nginx.conf`）；
  4. 在安装 Docker 的机器/CI 上执行 `docker compose up --build -d` 补验证。
- **根因**：环境无 Docker Desktop/engine，非仓库问题。

## 2. 开发机未安装 GNU make

- **现象**：`make --version` → `command not found`（Windows 未装 make）。
- **影响**：`Makefile` 的便捷目标无法在本机实测；不影响功能。
- **绕过**：README 对所有流程都给出**原始命令**，可直接复制；Windows 上也可安装
  `choco install make` 或使用 Git Bash 自带环境。

## 3. 本机无 PostgreSQL 实例

- **现象**：无法执行 `psql -f deploy/migrations/0001_init.sql`。
- **影响**：DoD 第 8 条的「在 PG 上跑一次迁移」未实测。
- **绕过**：`deploy/migrations/0001_init.sql` 按 PostgreSQL 语法编写并含 SQLite 兼容说明；
  可用 `docker run postgres:16`（需 Docker）或部署机验证。

## 4. 单进程内跑 Agent（架构妥协）

- **现象**：Agent 与 FastAPI 同进程（ADR 0001 的主动决策）。
- **影响**：长任务占用 worker；并发多任务时响应变慢；进程崩溃任务丢失。
- **绕过**：演示单人顺序操作；`APPROVAL_TIMEOUT_SECONDS=180` 内完成审批。
- **计划**：V1.0 按目录边界拆出独立 Agent Server，接口不变。

## 5. SQLite 并发写弱

- **现象**：SQLite 单写者锁；多实例共享同一文件不安全。
- **影响**：仅适合单机演示；多实例部署不可用。
- **绕过**：单实例运行；需要并发时把 `DATABASE_URL` 换成 PostgreSQL 并跑迁移。

## 6. 无真实账号体系

- **现象**：无 users 表、无登录/JWT，所有会话归属于「匿名单用户」。
- **影响**：无法区分用户、数据不隔离。
- **绕过**：演示环境仅本人使用。
- **计划**：V1.0 加 users 表 + JWT（约半天）。

## 7. 审批策略写死在配置

- **现象**：需审批的工具来自 `APPROVAL_RULES` 环境变量，启动时读取。
- **影响**：调整审批策略必须重启 api 进程，运行中不可热更新。
- **绕过**：修改 `.env` 后重启 `uvicorn`；演示前确认配置。
- **计划**：V1.5 抽成 YAML/DB 配置。

## 8. 无重试与断点续跑

- **现象**：运行状态只在内存/DB，无检查点；进程崩溃后运行中的 run 丢失。
- **影响**：长任务失败需从头再来；审批等待超时会 `run.failed`。
- **绕过**：失败后重新发起同一任务；审批超时错误 `APPROVAL_TIMEOUT` 可重试。
- **计划**：V1.0 启用检查点（deepagents 自带，见 ADR 0003）。

## 9. 真实模式未做端到端验证

- **现象**：CI 与本机验证均使用 `MOCK_MODE=true`；真实模型路径代码存在但未联网验证。
- **影响**：真实模式可能有适配问题（鉴权、流式解析、超时降级）。
- **绕过**：演示一律 mock；真实模式失败自动降级 mock 并标 `degraded:true`。
- **计划**：D7 用真实 Key 验证一次（不写入仓库、不进 CI）。

## 10. 前端移动端未适配

- **现象**：桌面优先布局，小屏下三栏拥挤。
- **影响**：手机浏览器体验差；验收要求「移动端仅保证可打开」。
- **绕过**：演示使用 1440×900 以上窗口。
- **计划**：V1.0 M4 响应式适配。

## 11. 演示依赖预置样例文件

- **现象**：`data/samples/meeting_notes.docx` 不随 git 提交（`data/` 被忽略）。
- **影响**：干净环境首次演示前若忘记生成，上传步骤无素材。
- **绕过**：`python scripts/make_sample.py`（或 `make sample`）一条命令生成；
  `docs/demo.md` 演示前检查清单已列为必检项。

## 12. 测试需要先启动后端

- **现象**：smoke 用例通过 HTTP 访问 `http://127.0.0.1:8000`。
- **影响**：后端未启动时 pytest 全部连接失败（不是代码 bug）。
- **绕过**：按 `tests/README.md` 先启动后端；或 `BASE_URL` 指向其他实例。
  也可用 pytest `--base-url` 参数覆盖（默认 `http://127.0.0.1:8000`）。

## 13. Windows 代理变量干扰 httpx（已解决，保留记录）

- **现象**：本机 `HTTP_PROXY/HTTPS_PROXY` 指向 `http://127.0.0.1:20086`，且 `NO_PROXY` 含 `[::1]`；
  httpx 0.28 初始化时解析代理 URL 抛 `httpx.InvalidURL: Invalid port: ':1]'`，10 条用例全部 ERROR。
- **影响**：只在带系统代理的 Windows 开发机出现；CI（无代理变量）不受影响。
- **绕过**：`tests/conftest.py` 的 `httpx.Client(..., trust_env=False)` 已固定不使用环境代理；
  本地测试直连 127.0.0.1 即可。若需要代理访问外部服务，请显式传 `proxy=` 参数。
