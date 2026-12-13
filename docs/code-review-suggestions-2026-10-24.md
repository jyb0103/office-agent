# office-agent-mvp 代码审查与修改建议

> 审查范围：`E:\opencode\office-agent-mvp`（V2.1，commit b143cae）
> 审查方式：静态通读（backend / frontend / deploy / CI / contracts / docs / KNOWN_ISSUES），未运行测试
> 审查日期：2026-10-24
> 结论概览：工程质量整体较高（分层、契约、CI、安全基础都做得很扎实），但存在 **2 个 P0 问题**（认证/端口暴露、nginx SSE 缓冲配置缺口）、**6 个 P1 问题**、**12 个 P2 问题**。以下按优先级给出每条问题的位置、影响与修改建议，供决策后实施。

---

## 一、问题汇总表

| # | 优先级 | 分类 | 问题 | 位置 |
|---|--------|------|------|------|
| 1 | P0 | 安全 | API 无认证 + Docker 端口默认全网暴露 | docker-compose.yml L48-49/L63-64 |
| 2 | P0 | 部署 | nginx 未对「断线重放/重新生成」两条 SSE 路径关缓冲 | deploy/nginx.conf L20-44 |
| 3 | P1 | 安全 | 模型 base_url 无 SSRF 防护 | services/model_service.py L138-140 |
| 4 | P1 | 安全 | OOXML/PDF 压缩炸弹无防护 | core/security.py L75-87、infra/parsing.py |
| 5 | P1 | 一致性 | `file.delete` 配置漂移（工具未实现但被引用） | .env.example L63、docker-compose.yml L41、前端 settings |
| 6 | P1 | 工程化 | 依赖未锁定 + pip-audit 审的是另一份清单 | backend 无 uv.lock、ci.yml L372-383 |
| 7 | P1 | 质量门禁 | 前端覆盖率 8.61% ≪ 60% 目标 | KNOWN_ISSUES #19 |
| 8 | P1 | 工程化 | Docker 编排整链未实测 | KNOWN_ISSUES #1 |
| 9 | P2 | 安全 | 生产环境仍开放 /docs 与 /openapi.json | backend/app/main.py L153-166 |
| 10 | P2 | 安全 | nginx 安全响应头不全 | deploy/nginx.conf L16-17 |
| 11 | P2 | 部署 | max_upload_mb 热更新与 nginx 20m 固定上限脱节 | settings_service.py L212、nginx.conf L13 |
| 12 | P2 | 工程化 | Makefile `make api` 与 README 启动命令不一致 | Makefile L73、README L146 |
| 13 | P2 | 工程化 | .env.example 含无效/不被读取的变量 | .env.example L7-10/L26/L67 |
| 14 | P2 | 可维护性 | 前端大文件单体化（4 个 20KB+ 文件） | frontend/src/features/* |
| 15 | P2 | 扩展性 | 列表/审计全量加载后内存分页 | services/run_service.py、artifact_service.py |
| 16 | P2 | 卫生 | git 工作区残留未跟踪删除项 | `git status` → ` D tmpmopmgbv4` |
| 17 | P2 | 架构 | 单进程 Agent + SQLite + 内存审批（已知项） | KNOWN_ISSUES #4/#5/#8 |
| 18 | P2 | 配置 | token 预算写死不可配置 | agents/model_router.py L44 |
| 19 | P2 | 产品边界 | 真实邮件外发未实现（按设计 mock） | connectors/registry.py L24-29 |
| 20 | P2 | 测试覆盖 | 千问/GLM 真实链路未逐一验证 | KNOWN_ISSUES #9/#16 |

---

## 二、P0 —— 建议尽快处理

### 1. API 无认证 + Docker 端口默认全网暴露（安全）

- **位置**：`docker-compose.yml` L48-49（`ports: "8000:8000"`）、L63-64（`"8080:80"`）；全部业务路由无认证（KNOWN_ISSUES #6 已承认）。
- **影响**：一旦部署到局域网/云主机，任意访问者都可以：
  - 上传文件、发起任务（消耗真实模型额度与费用）；
  - 下载/删除全部产物（`/api/v1/artifacts/{id}/download` 无鉴权）；
  - 代批/代拒审批（`POST /api/v1/threads/{id}/approvals/{aid}` 无鉴权）；
  - 修改设置（`PUT /api/v1/settings` 可改 `mail_to`、`mock_mode`、`approval_rules`）。
- **建议（按成本从低到高）**：
  1. compose 端口绑定回环：`"127.0.0.1:8000:8000"`、`"127.0.0.1:8080:80"`；
  2. 加全局 API Token 校验中间件（请求头 `X-API-Token`，env 配置，默认关闭、开启即全链路生效）；
  3. README 明示「不要直接暴露公网；远程访问前先加认证」。
- **验收**：`docker compose up` 后从宿主机以外无法访问 8000/8080；开启 Token 后无 Token 请求返回 401。

### 2. nginx 对「断线重放 / 重新生成」两条 SSE 路径未关缓冲（部署缺陷，功能级 Bug）

- **位置**：`deploy/nginx.conf` L20-33 只对 `location /api/threads/` 设了 `proxy_buffering off` + 300s；L36-44 的 `location /api/` 是默认 buffering + 120s。
- **受影响的两条 SSE 端点**：
  - `GET /api/v1/runs/{run_id}/events/stream`（Last-Event-ID 断线续传，`backend/app/api/v1/runs.py` L175-187）；
  - `POST /api/v1/artifacts/{artifact_id}/regenerate`（重新生成，`backend/app/api/v1/artifacts.py` L84-120）。
- **影响**：Docker 部署下这两条流的事件帧会被 nginx 缓冲，客户端迟迟收不到增量；且 120s 读超时会掐断审批等待（180s）。dev 直连（5173→8000）不受影响，因此容易漏测。
- **建议**：把上述两条 stream 路径纳入 `proxy_buffering off` 的 location（正则或显式列举），读超时统一 300s+；并补一条「经 nginx（8080）的 SSE 冒烟」用例。

---

## 三、P1 —— 建议近期处理

### 3. 模型 base_url 无 SSRF 防护（安全）

- **位置**：`services/model_service.py` L138-140 仅校验 `http(s)://` 前缀；L207-214 的 `test_model` 及真实路由会用该 URL + Bearer Key 发请求；`providers/base.py` 同理。
- **影响**：本地单用户风险低；一旦 API 暴露（见问题 1），等于开放「带凭据请求任意内网地址」的代理。
- **建议**：base_url 增加内网/本机地址段黑名单（127.0.0.0/8、10.0.0.0/8、172.16.0.0/12、192.168.0.0/16、169.254.0.0/16、`::1`、localhost），或域名白名单；解析后校验 IP 归属。

### 4. OOXML/PDF 压缩炸弹无防护（安全/稳定性）

- **位置**：`core/security.py` L75-87（OOXML 只校验 zip 内目录名）；`infra/parsing.py` L31-107（python-docx / openpyxl / pypdf 直接解压解析）。
- **影响**：20MB 上限的 zip bomb / 超大 PDF 可解压出巨量内容，拖垮内存与 CPU。
- **建议**：解析前用 `zipfile` 检查解压总大小（如 ≤256MB）与条目数（如 ≤2000）；PDF 限制页数（如 ≤500 页）；文本解析结果设长度上限（如 ≤1MB 字符）。

### 5. `file.delete` 配置漂移（正确性/一致性）

- **位置**：`.env.example` L63、`docker-compose.yml` L41、`frontend/src/features/settings/api.ts` L22、`SettingsPage.tsx` L141、多处测试；但 `backend/app/tools/builtin/` 下**没有** `file.delete` 工具（只有 file.list / file.read / doc.generate_report / todo.* / mail.send）。
- **影响**：审批规则里的 `file.delete` 永不触发（no-op），设置页却把它展示为「可审批工具」，误导用户；也暴露了「删除文件能力未实现」。
- **建议**：二选一——① 实现 `file.delete`（软删 + 审批，可复用 `artifact_service.delete` 与 trash 逻辑）；② 从所有默认值与前端默认项中移除。改完同步更新 KNOWN_ISSUES。

### 6. 依赖未锁定 + 安全审计审的是另一份清单（工程化）

- **位置**：backend 无 `uv.lock`（KNOWN_ISSUES #17）；CI `ci.yml` L372-383 的 pip-audit 只审 `deploy/requirements.api.txt`，而 `backend/pyproject.toml` 是依赖唯一真源。
- **影响**：干净环境依赖不可完全复现；pyproject 新增依赖但 requirements 未同步时，漏洞扫描漏检。
- **建议**：用 `uv` 生成并提交 `backend/uv.lock`；pip-audit 改审锁文件；加一条 CI 校验 `requirements.api.txt` 与 pyproject 依赖集合一致（或直接删除双份清单，统一用锁文件）。

### 7. 前端覆盖率 8.61% ≪ 60% 目标（质量门禁不达标）

- **位置**：KNOWN_ISSUES #19；`frontend/coverage/`；现有 25 个 vitest 用例。
- **影响**：DoD 工程第 13 条不满足；回归风险集中在 reducer / SSE / 表单链路。
- **建议**：按「workbench.ts reducer → shared/lib/sse.ts → settings/form.ts → 卡片组件」优先级补测；`sse.ts` 的 `takeFrame` / `parseSseFrame` 是纯函数，非常适合单测；先把门槛设 40% 再冲 60%。

### 8. Docker 编排整链未实测（工程化）

- **位置**：KNOWN_ISSUES #1；`docker-compose.yml` / `Dockerfile.api` / `Dockerfile.web`。
- **建议**：在有 Docker 的机器补跑 `docker compose up --build -d` + 8080 冒烟（CI build 门禁已有条件执行路径）；把问题 2 的 nginx SSE 验证一并纳入。

---

## 四、P2 —— 可后续处理

### 9. 生产环境仍开放 /docs（信息暴露）

- `backend/app/main.py` L153-166 未按环境关闭文档路由；`APP_ENV=prod` 下仍可访问 `/docs`、`/redoc`、`/openapi.json`。
- **建议**：`environment == "prod"` 时 `docs_url=None`、`redoc_url=None`（`openapi_url` 若前端 gen:api 需要可保留或一并关闭）。

### 10. nginx 安全响应头不全

- `deploy/nginx.conf` L16-17 只有 `X-Content-Type-Options` / `X-Frame-Options`。
- **建议**：补 `Content-Security-Policy`（至少 `frame-ancestors`）、`Referrer-Policy: no-referrer`、`Permissions-Policy`；本地工具可后置。

### 11. max_upload_mb 热更新与 nginx 20m 固定上限脱节

- `settings_service.py` L212 允许 1-200MB；`nginx.conf` L13 `client_max_body_size 20m` 固定。
- Docker 部署时调大设置无效（nginx 先 413，且错误体不是业务错误码）。
- **建议**：compose 用 env 参数化 nginx 上限（注入 nginx.conf 模板），或 README 提示两处联动。

### 12. Makefile 与 README 启动命令不一致

- `Makefile` L73：`cd backend && uvicorn app.main:app`；`README` L146：根目录 `uvicorn backend.app.main:app`。
- **建议**：统一为一种写法，减少困惑。

### 13. .env.example 含无效/不被读取的变量

- `HOST` / `PORT` / `APP_ENV`（`core/config.py` 无这些字段，`extra="ignore"` 静默忽略，实际端口由 uvicorn 命令决定）；
- `MODEL_TEMPERATURE=0.2`（代码硬编码 `temperature=0.3`，见 `real_engine.py` L165）；
- `SETTINGS_HOT_RELOAD`（无对应字段）。
- **建议**：删除或实现。若要支持 temperature，需在 Settings 增加字段并传入 `router.chat`。

### 14. 前端大文件单体化（可维护性）

- `workbench.ts`（28KB reducer）、`useWorkbench.ts`（26KB hook）、`SettingsPage.tsx`（28KB）、`ArtifactsPage.tsx`（16.8KB）、`mock-run.ts`（19KB）。
- **建议**：后续按子状态拆 reducer（sessions / uploads / timeline / audit）、按区块拆 SettingsPage；无功能影响，优先级低于测试补齐。

### 15. 列表/审计全量加载后内存分页（扩展性）

- `run_service.list_runs`（`list_recent(limit=2000)`）、`artifact_service.list_artifacts`（全量后切片）、`export_audit`（1000 线程 × 500 runs 内存拼装）。
- **建议**：数据量上来后改 SQL `LIMIT/OFFSET` 或 keyset 分页；MVP 可接受，不必现在改。

### 16. git 工作区残留未跟踪删除项（卫生）

- `git status` 显示 ` D tmpmopmgbv4`。
- **建议**：确认来源后删除，或加入 `.gitignore`；避免本地工作区不干净误导 CI「工作区洁净」断言。

### 17. 单进程 Agent + SQLite + 内存审批（架构已知项）

- KNOWN_ISSUES #4/#5/#8：长任务阻塞 worker、SQLite 单写者、审批 asyncio.Event 进程重启不可恢复。
- **建议**：按 V1.0 计划推进——拆 Agent Server、换 PG、审批状态全落库 + 启动时超时回收；不阻塞当前交付。

### 18. token 预算写死不可配置

- `agents/model_router.py` L44 `TOKEN_BUDGET_PER_RUN = 200_000`（`real_engine.py` L58 同值）。
- **建议**：纳入设置（如 `MODEL_TOKEN_BUDGET`），与 `model_max_tokens` 一致暴露。

### 19. 真实邮件外发未实现（产品边界，按设计）

- `connectors/registry.py` L24-29：mail 只有 mock 工厂；`mail_imap.py` 为只读骨架。README 已明示「绝不真实外发」。
- **建议**：若后续需要，V1.0 实现 SMTP 连接器（注意 OAuth 与合规）。

### 20. 千问/GLM 真实链路未逐一验证（测试覆盖）

- KNOWN_ISSUES #9/#16：只有 DeepSeek 单次真实链路 PASS。
- **建议**：发布前对 qwen / glm 各跑一次真实 smoke（`backend/tests/e2e/test_real_deepseek.py` 有骨架可扩展）。

---

## 五、做得好的亮点（建议保持，不必改）

- **分层与依赖方向**：`api → services → domain ← infra`，import-linter / ESLint boundaries 硬约束；domain 零框架依赖（ADR 0004）。
- **契约先行**：OpenAPI / 事件 Schema 快照入库 + CI diff 门禁 + 前端生成类型一致性校验；事件 v1.1 只追加。
- **上传与路径安全**：扩展名 + MIME + magic bytes 三重校验；`safe_filename` / `ensure_within` 路径穿越防护。
- **密钥与隐私**：密钥只存 env 引用、日志/接口脱敏、CI secret/PII 扫描、`.env` gitignore。
- **审批与运行**：审批幂等（状态机 + asyncio 事件唤醒）、取消/重试/回放接口齐全、SSE 心跳 + Last-Event-ID 断线重放。
- **模型路由**：错误分类 → 重试 1 次 → fallback 链 → 熔断 → 降级 mock 标 `degraded`；成本估算 + 用量审计。
- **前端工程**：统一 `ApiError`/错误码；SSE 帧解析健壮（注释行/CRLF/多行 data 均处理）；Composer 等组件可访问性有投入（aria-label、组合键）；mock 演示机制完整（`?mock=1`）。
- **错误体统一**：`{trace_id, error: {code, message, details}}`；日志结构化 + trace_id 全链路贯穿。

---

## 六、需要你决策的事项

1. **认证方案**：V1.0 再加账号体系，还是现在先加 API Token 兜底？（决定问题 1 / 3 的处理方式）
2. **file.delete**：实现该工具，还是从配置与前端默认项中移除？（决定问题 5 的走向）
3. **依赖锁**：用 uv 还是 pip-tools 生成锁文件？（决定问题 6 的做法）

---

*本报告为静态审查结论，未实际运行测试；建议在实施每项修改后以仓库现有门禁（lint / test / contract / smoke / e2e）验证。*
