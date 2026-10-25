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
  /** 思考耗时（毫秒）：让用户看到「它真的想了一会儿」 */
  elapsed_ms?: number;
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
  /**
   * staged = 还没开会话，文件只留在本地队列里等任务提交（避免「选文件就凭空多一个会话」）。
   * 提交任务时才会真正上传。
   */
  status: 'staged' | 'uploading' | 'parsed' | 'error';
  /** 0-100 上传进度（XHR progress）。 */
  progress?: number;
  chars?: number;
  /** 解析预览（前 200 字，来自 preview 端点）。 */
  preview?: string | null;
  file_id?: string;
  artifact_id?: string;
  ext?: string;
  error: string | null;
  /** staged 状态下暂存的原始文件；上传成功后即释放。 */
  file?: File;
}

/**
 * 排队中的任务。
 *
 * 上一轮还在跑时按下发送：不丢掉这条消息，而是连同样式化参数一起排进队列，
 * 等当前任务结束自动接着执行（对齐聊天工具的「预处理」体验）。
 */
export interface QueuedMessage {
  id: string;
  /** 入队时所在的会话：切走再回来仍能发回原会话，不会被别的会话顺手带走 */
  threadId: string;
  text: string;
  output_format?: string;
  project?: { id: string; name?: string; files?: string[] } | null;
  approval_mode?: string;
  /** 跟着这条消息走的素材（入队时从输入区搬过来，下一条不会再带上） */
  uploads: UploadItem[];
  created_at: string;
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

/**
 * 右栏「本次运行」的状态：实时状态之外还多两种「历史里有、但当前状态机不表达」的收尾，
 * 否则历史会话里审批被拒 / 用户停止的运行会显示成「失败」。
 */
export type RunDockStatus = WorkbenchStatus | 'rejected' | 'cancelled';

/**
 * 从审计记录还原的「本次运行」：切到历史会话时，右栏不该显示成「未开始」。
 * 工具调用次数在历史里拿不到（要回放事件），所以那份数据只由实时运行提供。
 */
export interface LastRunInfo {
  status: RunDockStatus;
  tokens: number;
  cost_cny: number;
  elapsed_ms: number;
  model: string | null;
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
  /** 历史会话最近一次运行的用量（来自审计），只在没有实时 usage 时兜底右栏 */
  lastRun: LastRunInfo | null;
  runError: RunErrorInfo | null;
  connection: ConnectionState;
  health: HealthState;
  notice: Notice | null;
  audit: AuditViewState;
  lastUserMessage: string | null;
  /** 排队中的任务：当前任务结束后按顺序自动执行 */
  queue: QueuedMessage[];
  /** 用户主动「停止」后队列暂停，避免刚点停止它又自己跑起来 */
  queuePaused: boolean;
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
    lastRun: null,
    runError: null,
    connection: 'idle',
    health: { status: 'unknown', mode: null, checked_at: null },
    notice: null,
    audit: { open: false, status: 'idle', data: null, error: null },
    lastUserMessage: null,
    queue: [],
    queuePaused: false,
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
      /** 历史会话最近一次运行（审计里带回来），没有就不传 */
      lastRun?: LastRunInfo | null;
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
  | { type: 'upload/begin'; localId: string }
  | { type: 'upload/progress'; localId: string; progress: number }
  | { type: 'upload/preview'; localId: string; preview: string }
  | { type: 'upload/success'; localId: string; response: UploadResponse }
  | { type: 'upload/error'; localId: string; message: string }
  | { type: 'upload/remove'; localId: string }
  | { type: 'queue/add'; item: QueuedMessage }
  | { type: 'queue/remove'; id: string }
  /** 编辑排队任务：把它的素材还给输入区，用户改完再发 */
  | { type: 'queue/returnUploads'; uploads: UploadItem[] }
  | { type: 'queue/pause' }
  | { type: 'queue/resume' }
  | { type: 'artifact/metaLoading'; artifactId: string }
  | { type: 'artifact/meta'; artifactId: string; sha256?: string; createdAt?: string }
  | { type: 'artifact/metaError'; artifactId: string; message: string }
  | { type: 'audit/open' }
  | { type: 'audit/loading' }
  | { type: 'audit/loaded'; data: AuditOut }
  | { type: 'audit/error'; message: string }
  | { type: 'audit/close' };
