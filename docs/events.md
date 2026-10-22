# 事件协议 v1（SSE 流式事件契约）

> 本文件是前后端的**合同**。后端按此发送，前端按此渲染。
> 变更规则：**只允许追加**新事件类型或新字段；已有字段的名称、语义、类型不得修改。
> 前端遇到未知事件类型必须忽略，不得报错。

## 1. 传输格式

`POST /api/threads/{thread_id}/runs/stream` 的响应为 `text/event-stream`。

```
id: 12
event: tool.finished
data: {"version":1,"run_id":"r_20261022_ab12","tool":"file.read", ...}

```

- 每帧格式固定：`id: <序号>` / `event: <事件名>` / `data: <单行 JSON>` / 空行。
- **所有** `data` 都必须包含 `version`（当前固定为 `1`）和 `run_id`。
- 连接在 `run.completed` 或 `run.failed` 后关闭。
- 审批期间连接**保持打开**（不主动断开），审批决议通过
  `POST /api/threads/{thread_id}/approvals/{approval_id}` 提交后，事件继续在本流上推送。

## 2. 事件清单（v1 = 计划中的 6 类 + 2 类文本流补充）

| # | 事件 | 触发时机 | 前端用途 | 状态 |
|---|------|----------|----------|------|
| 1 | `run.started` | 运行开始 | 切到 `streaming` | 契约内 |
| 2 | `message.delta` | 助手文本增量 | 追加渲染流式文本（首字 ≤ 3s） | **追加** |
| 3 | `message.completed` | 助手单条消息结束 | 固定气泡，结束打字态 | **追加** |
| 4 | `plan.updated` | 计划新增/变更 | 渲染/更新计划卡 | 契约内 |
| 5 | `tool.finished` | 工具调用结束（成功或失败） | 追加/更新工具卡 | 契约内 |
| 6 | `approval.required` | 高风险动作执行前 | 弹出审批卡并阻塞 | 契约内 |
| 7 | `artifact.ready` | 产物登记完成 | 右栏出现产物卡 | 契约内 |
| 8 | `run.completed` | 运行正常结束（含审批拒绝） | 收尾、显示用量 | 契约内 |
| 9 | `run.failed` | 运行异常结束 | 错误条 + 重试 | 契约内 |

`message.delta` / `message.completed` 是为满足 FR2-03「首字 ≤ 3s 的流式输出」而追加的
类型，不修改上述 6 类事件的任何语义。

## 3. 各事件 data 结构

### 3.1 run.started

```json
{"version":1,"run_id":"r_20261022_ab12","thread_id":"th_001","mode":"mock","model":"mock-scripted","started_at":"2026-10-22T22:00:00+08:00"}
```

### 3.2 message.delta

```json
{"version":1,"run_id":"r_20261022_ab12","message_id":"m_01","delta":"我先读取你上传的材料，","index":0}
```

- `index` 从 0 递增，前端按 `message_id` 聚合。

### 3.3 message.completed

```json
{"version":1,"run_id":"r_20261022_ab12","message_id":"m_01","content":"我先读取你上传的材料，然后按周报模板成文。"}
```

### 3.4 plan.updated

```json
{"version":1,"run_id":"r_20261022_ab12","todos":[
  {"id":"t1","content":"读取上传材料","status":"completed"},
  {"id":"t2","content":"提炼周报要点","status":"in_progress"},
  {"id":"t3","content":"生成 DOCX 周报","status":"pending"},
  {"id":"t4","content":"发送邮件草稿（需审批）","status":"pending"}
]}
```

- `status` ∈ `pending | in_progress | completed | cancelled`
- 每次推送**完整** todos 列表（前端整体替换，不做增量 diff）。

### 3.5 tool.finished

```json
{"version":1,"run_id":"r_20261022_ab12","tool":"file.read","ok":true,"risk":"low",
 "summary":"已读取 2 个文件，共 1,240 字","duration_ms":180,
 "input":{"files":["会议记录.docx","素材.txt"]},
 "output":{"files":[{"filename":"会议记录.docx","chars":860}],"chars":1240},
 "artifact_id":null}
```

- 工具失败时 `ok=false`，并带 `error":{"code":"TOOL_ERROR","message":"..."}`；**运行不中断**。
- 敏感字段（邮箱地址以外的个人信息、密钥）由后端脱敏后才写入 `input`/`output`。

### 3.6 approval.required

```json
{"version":1,"run_id":"r_20261022_ab12","approval_id":"a_01","tool":"mail.send","risk":"high",
 "message":"即将发送邮件，请确认",
 "preview":{"to":"me@example.com","subject":"本周周报（2026-W43）","body_preview":"领导好，本周……","impact":"将写入 mock 发件箱，不会真实外发"}}
```

- 此事件之后运行**暂停**，直到审批决议提交或超时（180s）。
- 超时 → `run.failed`，`error.code = "APPROVAL_TIMEOUT"`。

### 3.7 artifact.ready

```json
{"version":1,"run_id":"r_20261022_ab12","artifact_id":"art_01","type":"docx",
 "filename":"周报_2026-W43.docx","size":18234,
 "download_url":"/api/artifacts/art_01/download",
 "preview_url":"/api/artifacts/art_01/preview"}
```

- `type` ∈ `docx | pdf | txt | upload`
- `preview_url` 返回 HTML 片段（DOCX 渲染为只读 HTML），供右栏预览。

### 3.8 run.completed

```json
{"version":1,"run_id":"r_20261022_ab12","status":"completed",
 "tokens":8123,"cost_cny":0.06,"elapsed_ms":41700,
 "artifact_ids":["art_01"],"approvals":[{"approval_id":"a_01","tool":"mail.send","decision":"approved"}],
 "degraded":false}
```

- `status` ∈ `completed | rejected`
- 审批被拒绝时 `status="rejected"`，运行正常结束，产物保留。

### 3.9 run.failed

```json
{"version":1,"run_id":"r_20261022_ab12","error":{"code":"MODEL_TIMEOUT","message":"模型调用超时，已切换演示模式","retryable":true},"degraded":true}
```

- `error.code` ∈ `MODEL_TIMEOUT | MODEL_RATE_LIMIT | TOOL_ERROR | FILE_PARSE_ERROR | APPROVAL_TIMEOUT | INTERNAL`
- 前端在错误条上展示 `message`，保留已生成内容，提供「重试」。

## 4. 审批交互时序

```
frontend                                  backend
   |  POST /runs/stream --------------------> |
   | <---- run.started / message.delta ...    |
   | <---- approval.required (运行挂起)       |
   |  POST /approvals/{aid} {approved} ----> |  (解除挂起)
   | <---- tool.finished(mail.send)           |
   | <---- run.completed                      |
```

## 5. 版本兼容

- 前端匿名解析 JSON，只依赖本文档列出的字段。
- 新增字段：直接加，前端忽略未知字段。
- 新增事件：在本文档追加一节 + 前端 `types/events.ts` 追加类型 + 前端 `switch` 的 `default` 分支忽略。
- 破坏性变更：升 `version` 为 2，同时保留 v1 端点一个迭代周期。
