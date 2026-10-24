/**
 * 本地 mock 事件流（仅 `?mock=1` / `VITE_MOCK=1` 时启用）。
 *
 * 目的有两个：
 * 1. 后端尚未就绪时也能验证 UI（审批卡、产物卡、用量摘要）；
 * 2. 演示兜底：事件序列与 docs/events.md 完全一致，走同一套 reducer。
 *
 * 注意：这是 fixture，不是"假后端"——非流式接口（建会话/上传/审批/审计）
 * 在这里也有一份内存实现，保证主链路能点通。
 */
import { OUTPUT_FORMAT_LABELS, isOutputFormat } from '../config/output-formats';
import { EVENT_VERSION } from '../types/events';
import type { RunStreamHandlers, RunStreamInput } from './sse';
import type { OutputFormat } from '../config/output-formats';
import type {
  ApiResponse,
  ArtifactMeta,
  AuditResponse,
  AuditRun,
  HealthResponse,
  ThreadDetail,
  ThreadFile,
  ThreadSummary,
  UploadResponse,
} from '../types/api';
import type { ApprovalDecision } from '../types/events';
import type { ToolFinishedEvent, TodoStatus } from '../types/events';

/* ------------------------------------------------------------------ */
/* 内存态                                                              */
/* ------------------------------------------------------------------ */

const mockThreads: ThreadSummary[] = [];
const mockArtifacts = new Map<string, ArtifactMeta>();
let threadSeq = 0;
let lastAuditRun: AuditRun | null = null;
let lastAuditThreadId: string | null = null;

const pendingApprovals = new Map<string, (decision: ApprovalDecision) => void>();

const nowIso = () => new Date().toISOString();
const traceId = () => `mock-trace-${Date.now().toString(36)}`;

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/* ------------------------------------------------------------------ */
/* 预览 HTML（DOCX 预览的 fixture）                                    */
/* ------------------------------------------------------------------ */

const MOCK_REPORT_HTML = `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  body{margin:0;padding:22px 26px;font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;color:#1f2937;font-size:13px;line-height:1.75;background:#fff}
  .doc-head{border-bottom:2px solid #2563eb;padding-bottom:10px;margin-bottom:16px}
  h1{font-size:19px;margin:0 0 6px;letter-spacing:.5px}
  .meta{color:#6b7280;font-size:11px}
  h2{font-size:14px;margin:18px 0 6px;color:#111827;border-left:3px solid #2563eb;padding-left:8px}
  p{margin:6px 0}
  ul{margin:6px 0;padding-left:18px} li{margin:3px 0}
  table{border-collapse:collapse;width:100%;margin:8px 0;font-size:12px}
  th,td{border:1px solid #e5e7eb;padding:5px 8px;text-align:left}
  th{background:#f8fafc;color:#374151}
  .sign{margin-top:22px;text-align:right;color:#6b7280;font-size:11px}
</style></head>
<body>
  <div class="doc-head">
    <h1>本周工作周报（2026-W43）</h1>
    <div class="meta">汇报周期：2026-10-19 至 2026-10-22 · 生成时间：2026-10-22 22:00</div>
  </div>
  <h2>一、本周完成</h2>
  <ul>
    <li>完成 Office Agent 毛胚前后端主链路联调，SSE 事件流按契约跑通。</li>
    <li>整理会议记录 2 份，提炼待办 6 条，其中 4 条已完成。</li>
    <li>输出周报模板 v1，覆盖进展、风险、下周计划三段式结构。</li>
  </ul>
  <h2>二、关键进展</h2>
  <table>
    <tr><th>事项</th><th>负责人</th><th>状态</th></tr>
    <tr><td>工作台三区布局</td><td>前端</td><td>已完成</td></tr>
    <tr><td>事件协议 v1</td><td>后端</td><td>已完成</td></tr>
    <tr><td>审批阻塞链路</td><td>前后端</td><td>已完成</td></tr>
  </table>
  <h2>三、风险与求助</h2>
  <p>真实模型额度有限，演示阶段统一使用 mock 连接器；邮件仅写入 mock 发件箱，不对外发送。</p>
  <h2>四、下周计划</h2>
  <ul>
    <li>补齐 DOCX 模板变量与下载审计。</li>
    <li>把子智能体占位替换为真实检索实现。</li>
  </ul>
  <div class="sign">本文件由 Office Agent 自动生成，请审核后发出。</div>
</body></html>`;

function mockPreviewUrl(): string {
  return `data:text/html;charset=utf-8,${encodeURIComponent(MOCK_REPORT_HTML)}`;
}

/* ------------------------------------------------------------------ */
/* 非流式接口的 mock 实现                                              */
/* ------------------------------------------------------------------ */

export function mockHealth(): ApiResponse<HealthResponse> {
  return {
    data: { status: 'ok', mode: 'mock', version: 'mock-0.1.0', model: 'mock-scripted' },
    traceId: traceId(),
  };
}

export function mockListThreads(): ApiResponse<ThreadSummary[]> {
  return {
    data: [...mockThreads].sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
    traceId: traceId(),
  };
}

export function mockCreateThread(title?: string): ApiResponse<ThreadSummary> {
  threadSeq += 1;
  const thread: ThreadSummary = {
    thread_id: `th_mock_${String(threadSeq).padStart(3, '0')}`,
    title: title?.trim() || '新的会话',
    created_at: nowIso(),
    updated_at: nowIso(),
    message_count: 0,
    artifact_count: 0,
  };
  mockThreads.unshift(thread);
  return { data: thread, traceId: traceId() };
}

export function mockGetThread(threadId: string): ApiResponse<ThreadDetail> {
  const thread = mockThreads.find((item) => item.thread_id === threadId);
  if (!thread) {
    return {
      data: { ...mockCreateThread('演示会话').data, messages: [] },
      traceId: traceId(),
    };
  }
  return { data: { ...thread, messages: [] }, traceId: traceId() };
}

function touchMockThread(threadId: string, messageCount: number, artifactCount: number): void {
  const thread = mockThreads.find((item) => item.thread_id === threadId);
  if (!thread) return;
  thread.updated_at = nowIso();
  thread.message_count = messageCount;
  thread.artifact_count = artifactCount;
}

export function mockListFiles(): ApiResponse<ThreadFile[]> {
  return { data: [], traceId: traceId() };
}

export async function mockUploadFile(
  _threadId: string,
  file: File,
): Promise<ApiResponse<UploadResponse>> {
  await delay(260);
  const ext = `.${(file.name.split('.').pop() ?? '').toLowerCase()}`;
  const textual = ['.txt', '.md', '.csv'].includes(ext);
  let chars: number | undefined;
  if (textual) {
    const text = await file.text().catch(() => '');
    chars = text.length;
  }
  const data: UploadResponse = {
    file_id: `art_upload_mock_${Date.now().toString(36)}`,
    filename: file.name,
    size: file.size,
    type: ext.replace('.', ''),
    chars,
    parsed: true,
    ext: ext.replace('.', ''),
    trace_id: traceId(),
  };
  return { data, traceId: data.trace_id ?? null };
}

export function mockSubmitApproval(
  _threadId: string,
  approvalId: string,
  decision: ApprovalDecision,
  _comment?: string,
): ApiResponse<{
  approval_id: string;
  decision: ApprovalDecision;
  decided_at: string;
  resumed: boolean;
}> {
  const resolve = pendingApprovals.get(approvalId);
  if (!resolve) {
    throw new Error('APPROVAL_ALREADY_DECIDED');
  }
  pendingApprovals.delete(approvalId);
  resolve(decision);
  return {
    data: {
      approval_id: approvalId,
      decision,
      decided_at: nowIso(),
      resumed: true,
    },
    traceId: traceId(),
  };
}

export function mockGetAudit(threadId: string): ApiResponse<AuditResponse> {
  const runs: AuditRun[] = [];
  if (lastAuditRun && (lastAuditThreadId === threadId || !lastAuditThreadId)) {
    runs.push(lastAuditRun);
  }
  return {
    data: { thread_id: threadId, runs, trace_id: traceId() },
    traceId: traceId(),
  };
}

export function mockGetArtifact(artifactId: string): ApiResponse<ArtifactMeta> {
  const artifact = mockArtifacts.get(artifactId);
  if (artifact) return { data: artifact, traceId: traceId() };
  const fallback: ArtifactMeta = {
    artifact_id: artifactId,
    type: 'docx',
    filename: '周报_2026-W43.docx',
    size: 18234,
    sha256: 'mock-sha256',
    created_at: nowIso(),
    download_url: mockPreviewUrl(),
    preview_url: mockPreviewUrl(),
    trace_id: traceId(),
  };
  return { data: fallback, traceId: traceId() };
}

/* ------------------------------------------------------------------ */
/* 流式事件脚本                                                        */
/* ------------------------------------------------------------------ */

function todo(content: string, status: TodoStatus, id: string) {
  return { id, content, status };
}

export async function runMockStream(
  input: RunStreamInput,
  handlers: RunStreamHandlers,
): Promise<void> {
  const runId = `r_mock_${Date.now().toString(36)}`;
  const threadId = input.threadId;
  const startedAt = nowIso();
  const signal = input.signal;

  // 产物格式：与输入区选择保持一致（默认 docx）
  const mockFormat: OutputFormat = isOutputFormat(input.outputFormat ?? '')
    ? (input.outputFormat as OutputFormat)
    : 'docx';
  const mockFormatLabel = OUTPUT_FORMAT_LABELS[mockFormat];
  const mockArtifactType =
    mockFormat === 'docx' || mockFormat === 'pdf' || mockFormat === 'xlsx' ? mockFormat : 'txt';
  const mockFilename = `周报_2026-W43.${mockFormat}`;

  let frameSeq = 0;

  const emit = (event: string, data: Record<string, unknown>) => {
    frameSeq += 1;
    handlers.onFrame({
      id: String(frameSeq),
      event,
      data: JSON.stringify({ version: EVENT_VERSION, run_id: runId, ...data }),
    });
  };

  const sleep = (ms: number): Promise<boolean> =>
    new Promise((resolve) => {
      if (signal?.aborted) {
        resolve(false);
        return;
      }
      const timer = setTimeout(() => {
        signal?.removeEventListener('abort', onAbort);
        resolve(true);
      }, ms);
      const onAbort = () => {
        clearTimeout(timer);
        resolve(false);
      };
      signal?.addEventListener('abort', onAbort, { once: true });
    });

  const stopIfAborted = () => signal?.aborted === true;

  const streamText = async (messageId: string, text: string, chunkSize = 7, gapMs = 38) => {
    let count = 0;
    for (let index = 0; index < text.length; index += chunkSize) {
      if (stopIfAborted() || !(await sleep(gapMs))) return false;
      emit('message.delta', {
        message_id: messageId,
        delta: text.slice(index, index + chunkSize),
        index: count,
      });
      count += 1;
    }
    emit('message.completed', { message_id: messageId, content: text });
    return true;
  };

  // v1.2：思考过程流（先于正文，与大模型「先想后答」一致）
  // 节奏刻意放慢到 ~1.4s：太快会让用户看不到思考过程，失去「先想后答」的观感。
  const streamThinking = async (messageId: string, text: string, chunkSize = 4, gapMs = 62) => {
    let count = 0;
    for (let index = 0; index < text.length; index += chunkSize) {
      if (stopIfAborted() || !(await sleep(gapMs))) return false;
      emit('thinking.delta', {
        message_id: messageId,
        delta: text.slice(index, index + chunkSize),
        index: count,
      });
      count += 1;
    }
    emit('thinking.completed', { message_id: messageId, content: text });
    return true;
  };

  const waitForApproval = (approvalId: string): Promise<ApprovalDecision | null> =>
    new Promise((resolve) => {
      const finish = (decision: ApprovalDecision | null) => {
        pendingApprovals.delete(approvalId);
        signal?.removeEventListener('abort', onAbort);
        resolve(decision);
      };
      pendingApprovals.set(approvalId, (decision) => finish(decision));
      const onAbort = () => finish(null);
      signal?.addEventListener('abort', onAbort, { once: true });
    });

  handlers.onOpen?.();

  const message1 = '我先读取你上传的材料，然后按周报模板生成文档；发送邮件前会请你确认。';
  const message2 = '已读取 2 份素材（会议记录.docx、素材.txt），共 1,240 字。正在提炼周报要点。';
  const message3 = `要点已提炼完成，正在按周报模板生成 ${mockFormatLabel}……`;
  const message4 = `周报已生成：${mockFilename}。接下来要发送邮件草稿，发送前需要你确认。`;
  const thinking1 =
    '我先理解任务目标与约束；检测到上传素材，先读取并提炼关键信息；' +
    '再按周报结构（摘要/进展/数据/风险/计划）组织内容；' +
    `最后生成 ${mockFormatLabel} 文件，邮件草稿会停下来等你确认。`;

  emit('run.started', {
    thread_id: threadId,
    mode: 'mock',
    model: 'mock-scripted',
    started_at: startedAt,
  });
  if (!(await sleep(260)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  if (!(await streamThinking(`m_${runId}_think`, thinking1))) {
    handlers.onAbort?.();
    return;
  }

  if (!(await streamText(`m_${runId}_01`, message1))) {
    handlers.onAbort?.();
    return;
  }
  if (!(await sleep(140)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  const todos = (s1: TodoStatus, s2: TodoStatus, s3: TodoStatus, s4: TodoStatus) => [
    todo('读取上传材料', s1, 't1'),
    todo('提炼周报要点', s2, 't2'),
    todo(`生成 ${mockFormatLabel} 周报`, s3, 't3'),
    todo('发送邮件草稿（需审批）', s4, 't4'),
  ];
  emit('plan.updated', { todos: todos('in_progress', 'pending', 'pending', 'pending') });

  if (!(await sleep(420)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  emit('tool.finished', {
    tool: 'file.list',
    ok: true,
    risk: 'low',
    summary: '发现 2 个素材文件',
    duration_ms: 64,
    input: { thread_id: threadId },
    output: {
      files: [
        { filename: '会议记录.docx', size: 18234, type: 'docx' },
        { filename: '素材.txt', size: 2140, type: 'txt' },
      ],
    },
    artifact_id: null,
  });

  if (!(await sleep(260)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  emit('plan.updated', { todos: todos('completed', 'in_progress', 'pending', 'pending') });

  if (!(await sleep(240)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  if (!(await streamText(`m_${runId}_02`, message2))) {
    handlers.onAbort?.();
    return;
  }
  if (!(await sleep(220)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  const fileReadOutput = {
    files: [
      { filename: '会议记录.docx', chars: 860 },
      { filename: '素材.txt', chars: 380 },
    ],
    chars: 1240,
  };
  emit('tool.finished', {
    tool: 'file.read',
    ok: true,
    risk: 'low',
    summary: '已读取 2 个文件，共 1,240 字',
    duration_ms: 184,
    input: { files: ['会议记录.docx', '素材.txt'] },
    output: fileReadOutput,
    artifact_id: null,
    // 可选追加字段：告知前端该工具由哪个子智能体执行（契约允许追加，旧前端忽略）
    subagent: {
      id: 'sa_file',
      name: '文件检索子智能体',
      role: '检索并解析上传素材',
      status: 'done',
    },
  } satisfies Partial<ToolFinishedEvent>);

  if (!(await sleep(240)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  emit('plan.updated', { todos: todos('completed', 'completed', 'in_progress', 'pending') });

  if (!(await sleep(220)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  if (!(await streamText(`m_${runId}_03`, message3))) {
    handlers.onAbort?.();
    return;
  }
  if (!(await sleep(320)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  const previewUrl = mockPreviewUrl();
  emit('tool.finished', {
    tool: 'doc.generate_report',
    ok: true,
    risk: 'medium',
    summary: `按周报模板生成 ${mockFormatLabel}（18.2 KB）`,
    duration_ms: 1240,
    input: {
      template: 'weekly_report_v1',
      title: '本周工作周报（2026-W43）',
      format: mockFormat,
      sections: ['本周完成', '关键进展', '风险与求助', '下周计划'],
    },
    output: { filename: mockFilename, size: 18234, artifact_id: 'art_01' },
    artifact_id: 'art_01',
    subagent: { id: 'sa_doc', name: '文档撰写子智能体', role: '按模板成文并排版', status: 'done' },
  } satisfies Partial<ToolFinishedEvent>);

  if (!(await sleep(220)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  const artifact: ArtifactMeta = {
    artifact_id: 'art_01',
    type: mockArtifactType,
    filename: mockFilename,
    size: 18234,
    sha256: 'mock-9f2c4a6b8d0e1f3a5c7e9b2d4f6a8c0e',
    created_at: nowIso(),
    download_url: previewUrl,
    preview_url: previewUrl,
    thread_id: threadId,
    run_id: runId,
    trace_id: traceId(),
  };
  mockArtifacts.set(artifact.artifact_id, artifact);

  emit('artifact.ready', {
    artifact_id: artifact.artifact_id,
    type: mockArtifactType,
    filename: artifact.filename,
    size: artifact.size,
    download_url: artifact.download_url,
    preview_url: artifact.preview_url,
  });

  if (!(await sleep(280)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  emit('plan.updated', { todos: todos('completed', 'completed', 'completed', 'in_progress') });

  if (!(await sleep(260)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }
  if (!(await streamText(`m_${runId}_04`, message4))) {
    handlers.onAbort?.();
    return;
  }
  if (!(await sleep(320)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  emit('approval.required', {
    approval_id: 'a_01',
    tool: 'mail.send',
    risk: 'high',
    message: '即将发送邮件，请确认',
    preview: {
      to: 'me@example.com',
      subject: '本周周报（2026-W43）',
      body_preview: '领导好，本周完成前后端主链路联调，周报已生成，详见附件。',
      impact: '将写入 mock 发件箱，不会真实外发；可在审计中查看记录。',
    },
  });

  const decision = await waitForApproval('a_01');
  if (decision === null || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  if (!(await sleep(360)) || stopIfAborted()) {
    handlers.onAbort?.();
    return;
  }

  if (decision === 'approved') {
    emit('tool.finished', {
      tool: 'mail.send',
      ok: true,
      risk: 'high',
      summary: '已写入 mock 发件箱（未真实外发）',
      duration_ms: 212,
      input: {
        to: 'me@example.com',
        subject: '本周周报（2026-W43）',
        attachment: '周报_2026-W43.docx',
      },
      output: { status: 'queued', mock_outbox_id: 'outbox_01' },
      artifact_id: null,
    });
    if (!(await sleep(240)) || stopIfAborted()) {
      handlers.onAbort?.();
      return;
    }
    emit('plan.updated', { todos: todos('completed', 'completed', 'completed', 'completed') });
    if (!(await sleep(220)) || stopIfAborted()) {
      handlers.onAbort?.();
      return;
    }
    // 二次思考：审批通过后先核对执行结果，再给出收尾结论（更像真实智能体）
    if (
      !(await streamThinking(
        `m_${runId}_think2`,
        '邮件已获批准：先确认发件箱写入结果，再核对产物链接可用，最后汇报收尾。',
      ))
    ) {
      handlers.onAbort?.();
      return;
    }
    if (
      !(await streamText(
        `m_${runId}_05`,
        '审批通过，邮件已写入 mock 发件箱。本轮任务完成，周报可直接下载。',
      ))
    ) {
      handlers.onAbort?.();
      return;
    }
  } else {
    emit('tool.finished', {
      tool: 'mail.send',
      ok: false,
      risk: 'high',
      summary: '审批被拒绝，未执行发送',
      duration_ms: 12,
      input: { to: 'me@example.com', subject: '本周周报（2026-W43）' },
      output: null,
      artifact_id: null,
      error: { code: 'TOOL_ERROR', message: '审批被拒绝，未执行发送' },
    });
    if (!(await sleep(240)) || stopIfAborted()) {
      handlers.onAbort?.();
      return;
    }
    emit('plan.updated', { todos: todos('completed', 'completed', 'completed', 'cancelled') });
    if (!(await sleep(220)) || stopIfAborted()) {
      handlers.onAbort?.();
      return;
    }
    if (
      !(await streamText(
        `m_${runId}_05`,
        '审批被拒绝：已拦截发送动作，周报产物保留，可继续修改后重试。',
      ))
    ) {
      handlers.onAbort?.();
      return;
    }
  }

  const finishedAt = nowIso();
  const status = decision === 'approved' ? 'completed' : 'rejected';
  const runSummary: AuditRun = {
    run_id: runId,
    started_at: startedAt,
    finished_at: finishedAt,
    status,
    tokens: 8123,
    cost_cny: 0.06,
    elapsed_ms: 41_700,
    approvals: [{ approval_id: 'a_01', tool: 'mail.send', decision, decided_at: finishedAt }],
    artifacts: [{ artifact_id: 'art_01', type: 'docx', filename: '周报_2026-W43.docx' }],
  };
  lastAuditRun = runSummary;
  lastAuditThreadId = threadId;

  emit('run.completed', {
    status,
    tokens: runSummary.tokens,
    cost_cny: runSummary.cost_cny,
    elapsed_ms: runSummary.elapsed_ms,
    artifact_ids: ['art_01'],
    approvals: [{ approval_id: 'a_01', tool: 'mail.send', decision }],
    degraded: false,
  });

  touchMockThread(threadId, 6, 1);
  handlers.onClose?.();
}
