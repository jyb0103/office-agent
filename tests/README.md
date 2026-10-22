# tests —— 主链路 smoke（10 条）

纯黑盒 HTTP 测试：只依赖 `docs/api.md` 与 `docs/events.md` 契约，不 import 后端代码。
默认 **mock 模式**，不访问外网。

## 前置

1. Python 3.13，项目根已建好 `.venv`；
2. 测试依赖：`pytest httpx python-docx pypdf`
3. **后端已启动**（测试不会自动起服务）：

```bash
# 项目根（镜像源用阿里云：本机实测官方源/清华源不可达）
.venv/Scripts/python.exe -m pip install -i https://mirrors.aliyun.com/pypi/simple pytest httpx python-docx pypdf
.venv/Scripts/python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

确认：`curl -s http://127.0.0.1:8000/api/health` 返回 `{"mode":"mock", ...}`。

## 运行

```bash
# 默认连 http://127.0.0.1:8000
.venv/Scripts/python.exe -m pytest tests -v

# 指定后端地址（环境变量或参数二选一）
BASE_URL=http://127.0.0.1:8000 .venv/Scripts/python.exe -m pytest tests -v
.venv/Scripts/python.exe -m pytest tests -v --base-url=http://127.0.0.1:8000

# 只跑全链路
.venv/Scripts/python.exe -m pytest tests/test_smoke.py::test_full_flow_approve_download_docx -v
```

后端未启动时，`conftest.py` 会立即退出并提示启动命令（而不是刷 10 条连接错误）。

## 用例清单（10 条）与 `backend/evals/smoke_cases.json` 对应关系

| 本仓库 pytest 用例 | 对应 evals smoke | 覆盖内容 |
|---|---|---|
| `test_health` | smoke-01 | 健康检查、`status=ok`、`mode=mock`、`trace_id`（DoD 2） |
| `test_create_thread_and_list` | smoke-02 | 建会话 + 会话列表、`message_count/artifact_count` |
| `test_upload_material_txt_and_docx` | smoke-03 + smoke-04 | 上传 txt/docx、解析字数、素材列表；损坏 docx → 422 `FILE_PARSE_ERROR`（不 500） |
| `test_upload_unsupported_type_415` | smoke-05 | 错误路径 415 `UNSUPPORTED_FILE_TYPE` |
| `test_full_flow_approve_download_docx` | smoke-06 + smoke-09 | SSE 全链路：事件顺序、`version`/`run_id`、`approval.required` 挂起、批准后 `run.completed`、`tokens/cost/elapsed/artifact_ids/approvals`、outbox 新增 1 封 `.eml`、下载 DOCX 并用 python-docx 校验小节结构（DoD 3/4/11） |
| `test_approval_rejected` | smoke-07 | 拒绝链路：`status=rejected`、无 `run.failed`、`plan t4=cancelled`（事件中存在）、outbox 无新增、产物保留并可下载、审计 decision=rejected（DoD 5） |
| `test_not_found_404` | smoke-08（不存在部分） | thread / artifact / artifact 下载均 404 `NOT_FOUND` |
| `test_duplicate_approval_409` | smoke-08（重复部分） | 重复审批 409 `APPROVAL_ALREADY_DECIDED`；不存在审批 404 |
| `test_audit` | smoke-10 | 审计：`runs[-1].run_id` 与 SSE 一致，`tokens/elapsed_ms/approvals/artifacts` 可查 |
| `test_preview` | （附加） | 产物元数据 + HTML 预览片段（`docs/events.md` artifact.ready 的 preview_url） |

补充说明：

- `smoke-09` 还要求「来源引用与上传文件对应」——当前实现会引用素材文件名（见 `backend/tools/doc_tools.py`），
  测试对 DOCX 小节结构做断言，来源引用由演示时人工核对。
- `smoke-10` 的「脚本写库」部分由 `scripts/export.py` 覆盖（导出/回灌实测见 `docs/acceptance.md` 附录）。
- 尚未做 Playwright/UI 自动化；前端联调通过「经 Vite 代理跑同一套 HTTP 用例」验证
  （`--base-url=http://127.0.0.1:5173`，10/10 通过）。

## 判读结果

- **通过**：契约满足；
- **失败**：看断言信息里的「已收到事件列表」与响应体。先判断是
  - 测试自身问题（如后端契约变更、环境未就绪）→ 改测试；
  - 还是后端 bug（字段缺失/顺序错误/状态码不符）→ 记录请求/响应证据报告负责人，**不要改后端源码**。
- 验收要求：10 条中 **≥ 8 条通过**（计划书 DoD 第 10 条）。

## 设计说明

- 每条用例自建会话，互不依赖，可单独运行；
- SSE 由 `conftest.SSEStream` 在后台线程消费，主线程在 `approval.required` 后提交决议——
  审批期间连接保持打开，符合 `docs/events.md` 第 4 节时序；
- `outbox_snapshot()` 只读取 `data/outbox`（若存在），验证「未确认不产生外部写操作」；
  后端若使用其他目录名，可在该函数里补充候选路径。
