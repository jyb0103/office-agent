# 接口契约（v1）

Base path：`/api`。开发环境前端 Vite 代理 `/api -> http://127.0.0.1:8000`；
生产环境由 Nginx 反代。

约定：

- 所有 JSON 响应都带 `trace_id`（响应体顶层字段），便于排查。
- 时间统一 ISO-8601 带时区（`Asia/Shanghai`）。
- 错误响应：`{"trace_id":"...","error":{"code":"...","message":"..."}}`，HTTP 状态码语义化。
- OpenAPI 由 FastAPI 自动生成：`/docs`、`/openapi.json`。

## 1. 接口清单

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/health` | 健康检查 + 当前模式（mock/real） |
| POST | `/api/threads` | 新建会话 |
| GET | `/api/threads` | 会话列表（左栏） |
| GET | `/api/threads/{tid}` | 会话详情 + 历史消息 |
| POST | `/api/threads/{tid}/files` | 上传素材（multipart，字段名 `file`） |
| GET | `/api/threads/{tid}/files` | 当前会话的素材列表 |
| POST | `/api/threads/{tid}/runs/stream` | 发起任务，SSE 返回（见 events.md） |
| POST | `/api/threads/{tid}/approvals/{aid}` | 提交审批决议 |
| GET | `/api/threads/{tid}/audit` | 审计：运行摘要 + 审批 + 产物 |
| GET | `/api/artifacts/{aid}` | 产物元数据 |
| GET | `/api/artifacts/{aid}/download` | 产物下载 |
| GET | `/api/artifacts/{aid}/preview` | 产物预览（HTML 片段） |

> 计划书 7.2 的 4 个接口是主链路最小集；此处为满足 FR2-01（上传）与 FR2-08（审计）
> 增加了会话/文件/审计/预览接口，均为**附加**，不改变主链路语义。

## 2. 关键结构

### 2.1 会话

```json
{"thread_id":"th_001","title":"整理周报","created_at":"2026-10-22T22:00:00+08:00","updated_at":"2026-10-22T22:00:00+08:00","message_count":4,"artifact_count":1}
```

### 2.2 上传结果

```json
{"trace_id":"...","file_id":"art_upload_01","filename":"会议记录.docx","size":18234,"type":"docx","chars":860,"parsed":true,"ext":"docx"}
```

支持扩展名：`.docx .txt .md .csv .pdf`（pdf 依赖 pypdf，缺失时返回
`FILE_PARSE_ERROR` 并提示，不中断会话）。

### 2.3 发起运行

请求：

```json
{"message":"把这份材料整理成 600 字周报，发我邮箱草稿","mode":"mock"}
```

响应：`text/event-stream`（契约见 `docs/events.md`）。

### 2.4 提交审批

请求：

```json
{"decision":"approved","comment":"可以"}
```

`decision ∈ approved | rejected`。响应：

```json
{"trace_id":"...","approval_id":"a_01","decision":"approved","decided_at":"2026-10-22T22:01:00+08:00","resumed":true}
```

### 2.5 产物元数据

```json
{"trace_id":"...","artifact_id":"art_01","type":"docx","filename":"周报_2026-W43.docx",
 "size":18234,"sha256":"9f2c...","created_at":"...","download_url":"/api/artifacts/art_01/download",
 "preview_url":"/api/artifacts/art_01/preview","thread_id":"th_001","run_id":"r_001"}
```

### 2.6 审计

```json
{"trace_id":"...","thread_id":"th_001","runs":[
  {"run_id":"r_001","started_at":"...","finished_at":"...","status":"completed","tokens":8123,"cost_cny":0.06,"elapsed_ms":41700,
   "approvals":[{"approval_id":"a_01","tool":"mail.send","decision":"approved","decided_at":"..."}],
   "artifacts":[{"artifact_id":"art_01","type":"docx","filename":"周报_2026-W43.docx"}]}]}
```

## 3. 错误码

| HTTP | code | 场景 |
|------|------|------|
| 400 | `BAD_REQUEST` | 参数缺失/格式错误 |
| 404 | `NOT_FOUND` | thread / artifact / approval 不存在 |
| 409 | `APPROVAL_ALREADY_DECIDED` | 重复提交审批 |
| 415 | `UNSUPPORTED_FILE_TYPE` | 上传类型不支持 |
| 422 | `FILE_PARSE_ERROR` | 文件解析失败 |
| 500 | `INTERNAL` | 未预期异常 |

## 4. 前端状态机（与事件对应）

| 状态 | 进入条件 | 界面 | 离开条件 |
|------|----------|------|----------|
| `idle` | 新建/选中会话 | 空状态 + 输入可用 | 用户提交 |
| `streaming` | `run.started` | 输入变「停止」，流式追加 | 终态事件 |
| `waiting_approval` | `approval.required` | 右栏审批卡，输入禁用 | 审批决议 |
| `done` | `run.completed` | 产物卡 + 用量 | 用户继续输入 |
| `error` | `run.failed` / 超时 | 错误条 + 重试 | 重试或新建 |
