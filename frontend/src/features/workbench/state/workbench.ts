/**
 * 工作台状态机（计划书 6.3 / api.md 第 4 节）。
 *
 * 状态：idle → streaming → waiting_approval → done / error
 * 规则：只有 reducer 能改状态；组件只读 state，不自行猜测运行进度。
 * 事件驱动的迁移：
 *   run.started        → streaming
 *   approval.required  → waiting_approval
 *   run.completed      → done
 *   run.failed         → error
 *   审批 POST 成功      → streaming（connection 始终保持打开）
 */
import type { AuditOut } from '../../../shared/api/types';
import type { ThreadSummary, UploadResponse } from '../../../shared/types/api';
import type {
  ApprovalDecision,
  ParsedRunEvent,
  RunErrorInfo,
  RunMode,
  SubagentInfo,
} from '../../../shared/types/events';
import type {
  ApprovalItem,
  ArtifactItem,
  AuditViewState,
  PlanSnapshot,
  SubagentItem,
  ToolCallItem,
  UsageSummary,
} from '../../../shared/types/view';

// 视图模型定义在 shared/types/view（跨 feature 共用）；这里再导出，
// 供 workbench 内部组件继续从 state 模块引入。
export type {
  ApprovalItem,
  ArtifactItem,
  PlanSnapshot,
  SubagentItem,
  ToolCallItem,
  UsageSummary,
} from '../../../shared/types/view';

/* ------------------------------------------------------------------ */
/* 状态类型                                                            */
/* ------------------------------------------------------------------ */

export type WorkbenchStatus = 'idle' | 'streaming' | 'waiting_approval' | 'done' | 'error';

export type ConnectionState = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed';

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  streaming: boolean;
  created_at: string;
}

/** 思考过程条目（v1.2 thinking.*）：先于正文展示「怎么想」，完成后自动折叠。 */
export interface ThinkingItem {
  id: string;
  content: string;
  streaming: boolean;
  /** 完成后折叠，用户可手动展开 */
  collapsed: boolean;
  created_at: string;
}

export type TimelineItem =
  | { kind: 'message'; id: string; message: ChatMessage }
  | { kind: 'thinking'; id: string; thinking: ThinkingItem }
  | { kind: 'plan'; id: string; plan: PlanSnapshot }
  | { kind: 'tool'; id: string; tool: ToolCallItem }
  | { kind: 'subagent'; id: string; subagent: SubagentItem };

export interface UploadItem {
  local_id: string;
  filename: string;
  size: number;
  status: 'uploading' | 'parsed' | 'error';
  /** 0-100 上传进度（XHR progress）。 */
  progress?: number;
  chars?: number;
  /** 解析预览（前 200 字，来自 preview 端点）。 */
  preview?: string | null;
  file_id?: string;
  artifact_id?: string;
  ext?: string;
  error: string | null;
}

export interface HealthState {
  status: 'unknown' | 'ok' | 'unreachable';
  mode: RunMode | null;
  version?: string;
  checked_at: string | null;
}

export interface Notice {
  kind: 'info' | 'error';
  text: string;
  traceId?: string | null;
}

export interface WorkbenchState {
  status: WorkbenchStatus;
  threadId: string | null;
  threadTitle: string;
  sessions: ThreadSummary[];
  sessionsMeta: { page: number; pageSize: number; total: number };
  sessionsStatus: 'idle' | 'loading' | 'ready' | 'error';
  sessionsError: string | null;
  timeline: TimelineItem[];
  plan: PlanSnapshot | null;
  approvals: ApprovalItem[];
  artifacts: ArtifactItem[];
  uploads: UploadItem[];
  subagents: SubagentItem[];
  runId: string | null;
  mode: RunMode | null;
  model: string | null;
  degraded: boolean;
  usage: UsageSummary | null;
  runError: RunErrorInfo | null;
  connection: ConnectionState;
  health: HealthState;
  notice: Notice | null;
  audit: AuditViewState;
  lastUserMessage: string | null;
}

export function createInitialState(): WorkbenchState {
  return {
    status: 'idle',
    threadId: null,
    threadTitle: '新的会话',
    sessions: [],
    sessionsMeta: { page: 1, pageSize: 8, total: 0 },
    sessionsStatus: 'loading',
    sessionsError: null,
    timeline: [],
    plan: null,
    approvals: [],
    artifacts: [],
    uploads: [],
    subagents: [],
    runId: null,
    mode: null,
    model: null,
    degraded: false,
    usage: null,
    runError: null,
    connection: 'idle',
    health: { status: 'unknown', mode: null, checked_at: null },
    notice: null,
    audit: { open: false, status: 'idle', data: null, error: null },
    lastUserMessage: null,
  };
}

/* ------------------------------------------------------------------ */
/* Actions                                                             */
/* ------------------------------------------------------------------ */

export type WorkbenchAction =
  | {
      type: 'health/checked';
      status: HealthState['status'];
      mode: RunMode | null;
      version?: string;
      at: string;
    }
  | { type: 'sessions/loading' }
  | {
      type: 'sessions/loaded';
      sessions: ThreadSummary[];
      meta?: { page: number; pageSize: number; total: number };
    }
  | { type: 'sessions/upsert'; thread: ThreadSummary }
  | { type: 'sessions/removed'; threadId: string }
  | { type: 'sessions/error'; message: string }
  | { type: 'thread/new' }
  | { type: 'thread/created'; thread: ThreadSummary }
  | {
      type: 'thread/selected';
      threadId: string;
      title: string;
      history: ChatMessage[];
      artifacts?: ArtifactItem[];
      approvals?: ApprovalItem[];
      uploads?: UploadItem[];
    }
  | { type: 'thread/title'; title: string }
  | { type: 'notice'; notice: Notice | null }
  | { type: 'run/begin'; threadId: string; message: string; at: string }
  | { type: 'run/connection'; connection: ConnectionState }
  | { type: 'run/event'; parsed: ParsedRunEvent; frameId: string | null; at: string }
  | { type: 'run/stopped'; at: string }
  | { type: 'run/failed'; error: RunErrorInfo; at: string }
  | { type: 'run/streamClosed'; at: string }
  | { type: 'approval/submitting'; approvalId: string }
  | { type: 'approval/decided'; approvalId: string; decision: ApprovalDecision; at: string }
  | { type: 'approval/error'; approvalId: string; message: string }
  | { type: 'upload/start'; item: UploadItem }
  | { type: 'upload/progress'; localId: string; progress: number }
  | { type: 'upload/preview'; localId: string; preview: string }
  | { type: 'upload/success'; localId: string; response: UploadResponse }
  | { type: 'upload/error'; localId: string; message: string }
  | { type: 'upload/remove'; localId: string }
  | { type: 'artifact/metaLoading'; artifactId: string }
  | { type: 'artifact/meta'; artifactId: string; sha256?: string; createdAt?: string }
  | { type: 'artifact/metaError'; artifactId: string; message: string }
  | { type: 'audit/open' }
  | { type: 'audit/loading' }
  | { type: 'audit/loaded'; data: AuditOut }
  | { type: 'audit/error'; message: string }
  | { type: 'audit/close' };

/* ------------------------------------------------------------------ */
/* 内部工具                                                            */
/* ------------------------------------------------------------------ */

function upsertTimeline(state: WorkbenchState, item: TimelineItem): TimelineItem[] {
  const index = state.timeline.findIndex((existing) => existing.id === item.id);
  if (index === -1) return [...state.timeline, item];
  const next = state.timeline.slice();
  next[index] = item;
  return next;
}

function updateMessage(
  state: WorkbenchState,
  messageId: string,
  update: (message: ChatMessage) => ChatMessage,
  fallback: ChatMessage,
): TimelineItem[] {
  const index = state.timeline.findIndex(
    (item) => item.kind === 'message' && item.id === messageId,
  );
  if (index === -1) {
    return [...state.timeline, { kind: 'message', id: messageId, message: fallback }];
  }
  const current = state.timeline[index];
  if (!current || current.kind !== 'message') return state.timeline;
  const next = state.timeline.slice();
  next[index] = { kind: 'message', id: messageId, message: update(current.message) };
  return next;
}

function markMessagesSettled(timeline: TimelineItem[]): TimelineItem[] {
  return timeline.map((item) => {
    if (item.kind === 'message' && item.message.streaming) {
      return { ...item, message: { ...item.message, streaming: false } };
    }
    // 思考流收尾：停止流式态并自动折叠
    if (item.kind === 'thinking' && item.thinking.streaming) {
      return {
        ...item,
        thinking: { ...item.thinking, streaming: false, collapsed: true },
      };
    }
    return item;
  });
}

function updateThinking(
  state: WorkbenchState,
  thinkingId: string,
  update: (thinking: ThinkingItem) => ThinkingItem,
  fallback: ThinkingItem,
): TimelineItem[] {
  const index = state.timeline.findIndex(
    (item) => item.kind === 'thinking' && item.id === thinkingId,
  );
  if (index === -1) {
    return [...state.timeline, { kind: 'thinking', id: thinkingId, thinking: fallback }];
  }
  const current = state.timeline[index];
  if (!current || current.kind !== 'thinking') return state.timeline;
  const next = state.timeline.slice();
  next[index] = { kind: 'thinking', id: thinkingId, thinking: update(current.thinking) };
  return next;
}

function upsertSubagent(
  state: WorkbenchState,
  info: SubagentInfo,
  tool: string,
  summary: string,
  at: string,
): TimelineItem[] {
  const id = `subagent_${info.id}`;
  const existing = state.timeline.find(
    (item): item is Extract<TimelineItem, { kind: 'subagent' }> =>
      item.kind === 'subagent' && item.id === id,
  );
  const status = info.status ?? 'running';
  const item: TimelineItem = {
    kind: 'subagent',
    id,
    subagent: {
      id: info.id,
      name: info.name,
      role: info.role,
      status,
      summary,
      tools: existing ? Array.from(new Set([...existing.subagent.tools, tool])) : [tool],
      updated_at: at,
    },
  };
  return upsertTimeline(state, item);
}

function settleSubagents(timeline: TimelineItem[], at: string): TimelineItem[] {
  return timeline.map((item) =>
    item.kind === 'subagent' && item.subagent.status === 'running'
      ? { ...item, subagent: { ...item.subagent, status: 'done', updated_at: at } }
      : item,
  );
}

function settlePendingApprovals(approvals: ApprovalItem[], reason: string): ApprovalItem[] {
  return approvals.map((approval) =>
    approval.decision === null && !approval.error
      ? { ...approval, error: reason, submitting: false }
      : approval,
  );
}

/** 停止/失败时把「进行中」的 todo 标为已取消，避免界面停在运行中的假象。 */
function cancelPlanProgress(plan: PlanSnapshot | null, at: string): PlanSnapshot | null {
  if (!plan) return null;
  return {
    ...plan,
    updated_at: at,
    todos: plan.todos.map((todo) =>
      todo.status === 'in_progress' ? { ...todo, status: 'cancelled' as const } : todo,
    ),
  };
}

function cancelTimelinePlan(timeline: TimelineItem[], at: string): TimelineItem[] {
  return timeline.map((item) =>
    item.kind === 'plan' ? { ...item, plan: cancelPlanProgress(item.plan, at) ?? item.plan } : item,
  );
}

function addSystemMessage(state: WorkbenchState, text: string, at: string): TimelineItem[] {
  const id = `sys_${at}_${state.timeline.length}`;
  return [
    ...state.timeline,
    {
      kind: 'message',
      id,
      message: { id, role: 'system', content: text, streaming: false, created_at: at },
    },
  ];
}

/** 会话排序：置顶优先，其余按 updated_at 倒序。 */
function sortSessions(sessions: ThreadSummary[]): ThreadSummary[] {
  return [...sessions].sort((a, b) => {
    if (Boolean(a.pinned) !== Boolean(b.pinned)) return a.pinned ? -1 : 1;
    return b.updated_at.localeCompare(a.updated_at);
  });
}

/* ------------------------------------------------------------------ */
/* Reducer                                                             */
/* ------------------------------------------------------------------ */

export function workbenchReducer(state: WorkbenchState, action: WorkbenchAction): WorkbenchState {
  switch (action.type) {
    case 'health/checked':
      return {
        ...state,
        health: {
          status: action.status,
          mode: action.mode,
          version: action.version,
          checked_at: action.at,
        },
        mode: state.mode ?? action.mode,
      };

    case 'sessions/loading':
      return { ...state, sessionsStatus: 'loading', sessionsError: null };

    case 'sessions/loaded':
      return {
        ...state,
        sessionsStatus: 'ready',
        sessions: sortSessions(action.sessions),
        sessionsMeta: action.meta ?? state.sessionsMeta,
        sessionsError: null,
      };

    case 'sessions/upsert': {
      const next = sortSessions([
        action.thread,
        ...state.sessions.filter((session) => session.thread_id !== action.thread.thread_id),
      ]);
      return {
        ...state,
        sessions: next,
        threadTitle:
          state.threadId === action.thread.thread_id ? action.thread.title : state.threadTitle,
      };
    }

    case 'sessions/removed':
      return {
        ...state,
        sessions: state.sessions.filter((session) => session.thread_id !== action.threadId),
        ...(state.threadId === action.threadId
          ? {
              threadId: null,
              threadTitle: '新的会话',
              status: 'idle' as const,
              timeline: [],
              plan: null,
              approvals: [],
              artifacts: [],
              uploads: [],
              subagents: [],
              usage: null,
              runError: null,
            }
          : {}),
      };

    case 'sessions/error':
      return { ...state, sessionsStatus: 'error', sessionsError: action.message };

    case 'thread/new':
      return {
        ...createInitialState(),
        sessions: state.sessions,
        sessionsMeta: state.sessionsMeta,
        sessionsStatus: state.sessionsStatus,
        sessionsError: state.sessionsError,
        health: state.health,
        mode: state.mode,
        notice: state.notice,
      };

    case 'thread/created':
      return {
        ...state,
        threadId: action.thread.thread_id,
        threadTitle: action.thread.title,
        sessions: sortSessions([
          action.thread,
          ...state.sessions.filter((session) => session.thread_id !== action.thread.thread_id),
        ]),
        sessionsStatus: 'ready',
      };

    case 'thread/selected': {
      const base = createInitialState();
      return {
        ...base,
        sessions: state.sessions,
        sessionsMeta: state.sessionsMeta,
        sessionsStatus: state.sessionsStatus,
        sessionsError: state.sessionsError,
        health: state.health,
        mode: state.mode,
        threadId: action.threadId,
        threadTitle: action.title,
        artifacts: action.artifacts ?? [],
        approvals: action.approvals ?? [],
        uploads: action.uploads ?? [],
        timeline: action.history.map((message) => ({
          kind: 'message' as const,
          id: message.id,
          message,
        })),
        status: 'idle',
      };
    }

    case 'thread/title':
      return { ...state, threadTitle: action.title };

    case 'notice':
      return { ...state, notice: action.notice };

    case 'run/begin':
      return {
        ...state,
        status: 'streaming',
        connection: 'connecting',
        threadId: action.threadId,
        timeline: [
          ...state.timeline,
          {
            kind: 'message',
            id: `user_${action.at}_${state.timeline.length}`,
            message: {
              id: `user_${action.at}_${state.timeline.length}`,
              role: 'user',
              content: action.message,
              streaming: false,
              created_at: action.at,
            },
          },
        ],
        plan: null,
        subagents: [],
        runId: null,
        runError: null,
        usage: null,
        degraded: false,
        audit: { ...state.audit, open: false },
        lastUserMessage: action.message,
      };

    case 'run/connection':
      return { ...state, connection: action.connection };

    case 'run/event':
      return applyRunEvent(state, action);

    case 'run/stopped':
      return {
        ...state,
        status: 'idle',
        connection: 'closed',
        plan: cancelPlanProgress(state.plan, action.at),
        timeline: addSystemMessage(
          {
            ...state,
            timeline: markMessagesSettled(
              cancelTimelinePlan(settleSubagents(state.timeline, action.at), action.at),
            ),
          },
          '已停止本次运行。已生成的内容保留。',
          action.at,
        ),
        approvals: settlePendingApprovals(state.approvals, '运行已停止，审批已失效'),
      };

    case 'run/failed':
      return {
        ...state,
        status: 'error',
        connection: 'closed',
        runError: action.error,
        plan: cancelPlanProgress(state.plan, action.at),
        timeline: markMessagesSettled(
          cancelTimelinePlan(settleSubagents(state.timeline, action.at), action.at),
        ),
        approvals: settlePendingApprovals(state.approvals, '运行已结束，审批已失效'),
      };

    case 'run/streamClosed':
      if (state.status === 'streaming') {
        return {
          ...state,
          status: 'error',
          connection: 'closed',
          runError: {
            code: 'STREAM_CLOSED',
            message: '事件流意外中断，未收到运行结束事件',
            retryable: true,
          },
          timeline: markMessagesSettled(settleSubagents(state.timeline, action.at)),
        };
      }
      if (state.status === 'waiting_approval') {
        return {
          ...state,
          status: 'error',
          connection: 'closed',
          runError: {
            code: 'STREAM_CLOSED',
            message: '审批期间事件流被关闭，无法继续运行',
            retryable: true,
          },
          approvals: settlePendingApprovals(state.approvals, '连接已关闭，审批已失效'),
        };
      }
      return { ...state, connection: 'closed' };

    case 'approval/submitting':
      return {
        ...state,
        approvals: state.approvals.map((approval) =>
          approval.approval_id === action.approvalId
            ? { ...approval, submitting: true, error: null }
            : approval,
        ),
      };

    case 'approval/decided':
      return {
        ...state,
        status: 'streaming', // 审批提交后回到 streaming，后续事件继续在本流推送
        connection: 'open',
        approvals: state.approvals.map((approval) =>
          approval.approval_id === action.approvalId
            ? {
                ...approval,
                submitting: false,
                decision: action.decision,
                decided_at: action.at,
                error: null,
              }
            : approval,
        ),
      };

    case 'approval/error':
      return {
        ...state,
        approvals: state.approvals.map((approval) =>
          approval.approval_id === action.approvalId
            ? { ...approval, submitting: false, error: action.message }
            : approval,
        ),
      };

    case 'upload/start':
      return { ...state, uploads: [...state.uploads, action.item] };

    case 'upload/progress':
      return {
        ...state,
        uploads: state.uploads.map((upload) =>
          upload.local_id === action.localId ? { ...upload, progress: action.progress } : upload,
        ),
      };

    case 'upload/preview':
      return {
        ...state,
        uploads: state.uploads.map((upload) =>
          upload.local_id === action.localId ? { ...upload, preview: action.preview } : upload,
        ),
      };

    case 'upload/success':
      return {
        ...state,
        uploads: state.uploads.map((upload) =>
          upload.local_id === action.localId
            ? {
                ...upload,
                status: 'parsed',
                file_id: action.response.file_id,
                artifact_id: action.response.artifact_id ?? action.response.file_id,
                chars: action.response.chars,
                ext: action.response.ext,
                progress: 100,
                error: null,
              }
            : upload,
        ),
      };

    case 'upload/error':
      return {
        ...state,
        uploads: state.uploads.map((upload) =>
          upload.local_id === action.localId
            ? { ...upload, status: 'error', error: action.message }
            : upload,
        ),
      };

    case 'upload/remove':
      return {
        ...state,
        uploads: state.uploads.filter((upload) => upload.local_id !== action.localId),
      };

    case 'artifact/metaLoading':
      return {
        ...state,
        artifacts: state.artifacts.map((artifact) =>
          artifact.artifact_id === action.artifactId
            ? { ...artifact, meta_status: 'loading' }
            : artifact,
        ),
      };

    case 'artifact/meta':
      return {
        ...state,
        artifacts: state.artifacts.map((artifact) =>
          artifact.artifact_id === action.artifactId
            ? {
                ...artifact,
                meta_status: 'ready',
                meta_error: null,
                meta: { sha256: action.sha256, created_at: action.createdAt },
              }
            : artifact,
        ),
      };

    case 'artifact/metaError':
      return {
        ...state,
        artifacts: state.artifacts.map((artifact) =>
          artifact.artifact_id === action.artifactId
            ? { ...artifact, meta_status: 'error', meta_error: action.message }
            : artifact,
        ),
      };

    case 'audit/open':
      return { ...state, audit: { ...state.audit, open: true } };

    case 'audit/loading':
      return { ...state, audit: { ...state.audit, open: true, status: 'loading', error: null } };

    case 'audit/loaded':
      return { ...state, audit: { open: true, status: 'ready', data: action.data, error: null } };

    case 'audit/error':
      return { ...state, audit: { ...state.audit, status: 'error', error: action.message } };

    case 'audit/close':
      return { ...state, audit: { ...state.audit, open: false } };

    default:
      return state;
  }
}

function applyRunEvent(
  state: WorkbenchState,
  action: Extract<WorkbenchAction, { type: 'run/event' }>,
): WorkbenchState {
  const { parsed, frameId, at } = action;
  const { name, event } = parsed;

  switch (name) {
    case 'run.started':
      return {
        ...state,
        status: 'streaming',
        connection: 'open',
        runId: event.run_id,
        mode: event.mode,
        model: event.model ?? null,
        degraded: event.degraded ?? false,
        runError: null,
      };

    case 'message.delta': {
      const delta = event.delta;
      return {
        ...state,
        status: state.status === 'waiting_approval' ? 'waiting_approval' : 'streaming',
        timeline: updateMessage(
          state,
          event.message_id,
          (message) => ({ ...message, content: message.content + delta, streaming: true }),
          {
            id: event.message_id,
            role: 'assistant',
            content: delta,
            streaming: true,
            created_at: at,
          },
        ),
      };
    }

    case 'message.completed':
      return {
        ...state,
        timeline: updateMessage(
          state,
          event.message_id,
          (message) => ({ ...message, content: event.content, streaming: false }),
          {
            id: event.message_id,
            role: 'assistant',
            content: event.content,
            streaming: false,
            created_at: at,
          },
        ),
      };

    case 'thinking.delta':
      return {
        ...state,
        status: state.status === 'waiting_approval' ? 'waiting_approval' : 'streaming',
        timeline: updateThinking(
          state,
          event.message_id,
          (thinking) => ({ ...thinking, content: thinking.content + event.delta, streaming: true }),
          {
            id: event.message_id,
            content: event.delta,
            streaming: true,
            collapsed: false,
            created_at: at,
          },
        ),
      };

    case 'thinking.completed':
      return {
        ...state,
        timeline: updateThinking(
          state,
          event.message_id,
          (thinking) => ({
            ...thinking,
            content: event.content,
            streaming: false,
            collapsed: true,
          }),
          {
            id: event.message_id,
            content: event.content,
            streaming: false,
            collapsed: true,
            created_at: at,
          },
        ),
      };

    case 'plan.updated': {
      const plan: PlanSnapshot = { run_id: event.run_id, todos: event.todos, updated_at: at };
      return {
        ...state,
        plan,
        timeline: upsertTimeline(state, { kind: 'plan', id: `plan_${event.run_id}`, plan }),
      };
    }

    case 'tool.finished': {
      const tool: ToolCallItem = {
        id: frameId
          ? `tool_${event.run_id}_${frameId}`
          : `tool_${event.run_id}_${state.timeline.length}`,
        run_id: event.run_id,
        tool: event.tool,
        ok: event.ok,
        risk: event.risk,
        summary: event.summary,
        duration_ms: event.duration_ms,
        input: event.input,
        output: event.output,
        artifact_id: event.artifact_id,
        error: event.error,
        subagent: event.subagent,
        created_at: at,
      };
      let timeline = [...state.timeline, { kind: 'tool' as const, id: tool.id, tool }];
      if (event.subagent) {
        timeline = upsertSubagent(
          { ...state, timeline },
          event.subagent,
          event.tool,
          event.summary,
          at,
        );
      }
      return { ...state, timeline };
    }

    case 'approval.required': {
      const exists = state.approvals.some((approval) => approval.approval_id === event.approval_id);
      const approval: ApprovalItem = {
        approval_id: event.approval_id,
        run_id: event.run_id,
        tool: event.tool,
        risk: event.risk,
        message: event.message,
        preview: event.preview,
        created_at: at,
        decision: null,
        submitting: false,
        error: null,
      };
      return {
        ...state,
        status: 'waiting_approval',
        approvals: exists
          ? state.approvals.map((item) =>
              item.approval_id === event.approval_id
                ? { ...approval, decision: item.decision }
                : item,
            )
          : [...state.approvals, approval],
      };
    }

    case 'artifact.ready': {
      const exists = state.artifacts.some((artifact) => artifact.artifact_id === event.artifact_id);
      if (exists) {
        return {
          ...state,
          artifacts: state.artifacts.map((artifact) =>
            artifact.artifact_id === event.artifact_id
              ? {
                  ...artifact,
                  type: event.type,
                  filename: event.filename,
                  size: event.size,
                  download_url: event.download_url,
                  preview_url: event.preview_url,
                  run_id: event.run_id,
                }
              : artifact,
          ),
        };
      }
      return {
        ...state,
        artifacts: [
          ...state.artifacts,
          {
            artifact_id: event.artifact_id,
            type: event.type,
            filename: event.filename,
            size: event.size,
            download_url: event.download_url,
            preview_url: event.preview_url,
            run_id: event.run_id,
            created_at: at,
            meta_status: 'idle',
            meta_error: null,
            meta: null,
          },
        ],
      };
    }

    case 'run.completed':
      return {
        ...state,
        status: 'done',
        connection: 'closed',
        degraded: event.degraded,
        runError: null,
        usage: {
          run_id: event.run_id,
          status: event.status,
          tokens: event.tokens,
          cost_cny: event.cost_cny,
          elapsed_ms: event.elapsed_ms,
          artifact_ids: event.artifact_ids,
          approvals: event.approvals,
          degraded: event.degraded,
        },
        timeline: markMessagesSettled(settleSubagents(state.timeline, at)),
        approvals: state.approvals.map((approval) => {
          if (approval.decision !== null || approval.error) return approval;
          return {
            ...approval,
            error: '运行已结束，审批未提交',
            submitting: false,
          };
        }),
      };

    case 'run.failed':
      return {
        ...state,
        status: 'error',
        connection: 'closed',
        runError: event.error,
        degraded: event.degraded ?? state.degraded,
        plan: cancelPlanProgress(state.plan, at),
        timeline: markMessagesSettled(cancelTimelinePlan(settleSubagents(state.timeline, at), at)),
        approvals: settlePendingApprovals(state.approvals, '运行已结束，审批已失效'),
      };

    default:
      // 未知事件（未来追加的事件类型）必须忽略
      return state;
  }
}

/* ------------------------------------------------------------------ */
/* 选择器                                                              */
/* ------------------------------------------------------------------ */

/** 当前阻塞输入的审批（未决议且未失效）。 */
export function selectBlockingApproval(state: WorkbenchState): ApprovalItem | null {
  return state.approvals.find((approval) => approval.decision === null && !approval.error) ?? null;
}

/** 中栏输入是否禁用：运行中或等待审批。 */
export function selectInputDisabled(state: WorkbenchState): boolean {
  return state.status === 'streaming' || state.status === 'waiting_approval';
}

/** 是否正在流式运行（停止按钮可见）。 */
export function selectIsStreaming(state: WorkbenchState): boolean {
  return state.status === 'streaming';
}

export function selectHasContent(state: WorkbenchState): boolean {
  return state.timeline.length > 0;
}
