/**
 * 统一 API 层（计划书 6.4：所有请求走 api.ts）。
 *
 * - baseURL '/api'（开发由 Vite 代理到 127.0.0.1:8000）
 * - 统一超时、统一错误类型 ApiError（含 trace_id）
 * - mock 模式（?mock=1）下走内存 fixture，保证无后端也能演示主链路
 */
import {
  API_BASE,
  IS_MOCK_MODE,
  REQUEST_TIMEOUT_MS,
  UPLOAD_TIMEOUT_MS,
} from '../config/runtime';
import type {
  ApiResponse,
  ArtifactMeta,
  AuditResponse,
  HealthResponse,
  SubmitApprovalResponse,
  ThreadDetail,
  ThreadFile,
  ThreadSummary,
  UploadResponse,
} from '../types/api';
import type { ApprovalDecision } from '../types/events';
import {
  mockCreateThread,
  mockGetArtifact,
  mockGetAudit,
  mockHealth,
  mockListFiles,
  mockListThreads,
  mockGetThread,
  mockSubmitApproval,
  mockUploadFile,
} from './mockRun';

/* ------------------------------------------------------------------ */
/* 错误                                                                */
/* ------------------------------------------------------------------ */

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly traceId: string | null;
  readonly retryable: boolean;

  constructor(
    message: string,
    options: {
      code: string;
      status?: number;
      traceId?: string | null;
      retryable?: boolean;
      cause?: unknown;
    },
  ) {
    super(message, { cause: options.cause });
    this.name = 'ApiError';
    this.code = options.code;
    this.status = options.status ?? 0;
    this.traceId = options.traceId ?? null;
    this.retryable = options.retryable ?? false;
  }
}

/** 统一展示文本（错误条/卡片 error 态都用它）。 */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.traceId ? `${error.message}（trace: ${error.traceId}）` : error.message;
  }
  if (error instanceof Error) return error.message;
  return '未知错误';
}

function extractTraceId(raw: unknown): string | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const trace = (raw as { trace_id?: unknown }).trace_id;
  return typeof trace === 'string' ? trace : null;
}

/* ------------------------------------------------------------------ */
/* 请求内核                                                            */
/* ------------------------------------------------------------------ */

interface RequestOptions {
  timeoutMs?: number;
  signal?: AbortSignal;
  body?: BodyInit | null;
  headers?: Record<string, string>;
}

async function request<T>(path: string, method: string, options: RequestOptions = {}): Promise<ApiResponse<T>> {
  const timeoutMs = options.timeoutMs ?? REQUEST_TIMEOUT_MS;
  const controller = new AbortController();
  let timedOut = false;

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const onCallerAbort = () => controller.abort();
  options.signal?.addEventListener('abort', onCallerAbort, { once: true });

  try {
    const response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: {
        Accept: 'application/json',
        ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...options.headers,
      },
      body: options.body,
      signal: controller.signal,
      cache: 'no-store',
    });

    const text = await response.text().catch(() => '');
    let raw: unknown = null;
    if (text) {
      try {
        raw = JSON.parse(text) as unknown;
      } catch {
        raw = null;
      }
    }

    if (!response.ok) {
      const errorBody = raw as
        | { error?: { code?: string; message?: string }; detail?: unknown; trace_id?: string }
        | null;
      const code = errorBody?.error?.code ?? `HTTP_${response.status}`;
      const message =
        errorBody?.error?.message ??
        (typeof errorBody?.detail === 'string' ? errorBody.detail : undefined) ??
        `请求失败（HTTP ${response.status}）`;
      throw new ApiError(message, {
        code,
        status: response.status,
        traceId: errorBody?.trace_id ?? null,
        retryable: response.status >= 500 || response.status === 429,
      });
    }

    return { data: raw as T, traceId: extractTraceId(raw) };
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (options.signal?.aborted) {
      throw new ApiError('请求已取消', { code: 'ABORTED', cause: error });
    }
    if (timedOut) {
      throw new ApiError(`请求超时（${Math.round(timeoutMs / 1000)}s）`, {
        code: 'TIMEOUT',
        retryable: true,
        cause: error,
      });
    }
    throw new ApiError('无法连接后端（/api 代理未通或服务未启动）', {
      code: 'NETWORK_ERROR',
      retryable: true,
      cause: error,
    });
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', onCallerAbort);
  }
}

function encodeId(value: string): string {
  return encodeURIComponent(value);
}

/* ------------------------------------------------------------------ */
/* 数据归一化（容忍后端包装格式差异）                                  */
/* ------------------------------------------------------------------ */

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : null;
}

function normalizeThreadList(raw: unknown): ThreadSummary[] {
  if (Array.isArray(raw)) return raw as ThreadSummary[];
  const record = asRecord(raw);
  if (!record) return [];
  for (const key of ['threads', 'items', 'data']) {
    const candidate = record[key];
    if (Array.isArray(candidate)) return candidate as ThreadSummary[];
  }
  return [];
}

function normalizeThreadDetail(raw: unknown): ThreadDetail {
  const record = asRecord(raw) ?? {};
  return record as unknown as ThreadDetail;
}

function normalizeFileList(raw: unknown): ThreadFile[] {
  if (Array.isArray(raw)) return raw as ThreadFile[];
  const record = asRecord(raw);
  if (!record) return [];
  for (const key of ['files', 'items', 'data']) {
    const candidate = record[key];
    if (Array.isArray(candidate)) return candidate as ThreadFile[];
  }
  return [];
}

function normalizeAudit(raw: unknown): AuditResponse {
  const record = asRecord(raw) ?? {};
  const runs = Array.isArray(record.runs) ? (record.runs as AuditResponse['runs']) : [];
  return {
    thread_id: typeof record.thread_id === 'string' ? record.thread_id : '',
    runs,
    trace_id: typeof record.trace_id === 'string' ? record.trace_id : undefined,
  };
}

/* ------------------------------------------------------------------ */
/* 接口                                                                */
/* ------------------------------------------------------------------ */

export const api = {
  isMockMode: (): boolean => IS_MOCK_MODE,

  async health(signal?: AbortSignal): Promise<ApiResponse<HealthResponse>> {
    if (IS_MOCK_MODE) return mockHealth();
    return request<HealthResponse>('/health', 'GET', { signal, timeoutMs: 4000 });
  },

  async listThreads(signal?: AbortSignal): Promise<ApiResponse<ThreadSummary[]>> {
    if (IS_MOCK_MODE) return mockListThreads();
    const response = await request<unknown>('/threads', 'GET', { signal });
    return { data: normalizeThreadList(response.data), traceId: response.traceId };
  },

  async createThread(title?: string, signal?: AbortSignal): Promise<ApiResponse<ThreadSummary>> {
    if (IS_MOCK_MODE) return mockCreateThread(title);
    return request<ThreadSummary>('/threads', 'POST', {
      signal,
      body: JSON.stringify({ title: title ?? '新的会话' }),
    });
  },

  async getThread(threadId: string, signal?: AbortSignal): Promise<ApiResponse<ThreadDetail>> {
    if (IS_MOCK_MODE) return mockGetThread(threadId);
    const response = await request<unknown>(`/threads/${encodeId(threadId)}`, 'GET', { signal });
    return { data: normalizeThreadDetail(response.data), traceId: response.traceId };
  },

  async listFiles(threadId: string, signal?: AbortSignal): Promise<ApiResponse<ThreadFile[]>> {
    if (IS_MOCK_MODE) return mockListFiles();
    const response = await request<unknown>(`/threads/${encodeId(threadId)}/files`, 'GET', { signal });
    return { data: normalizeFileList(response.data), traceId: response.traceId };
  },

  async uploadFile(threadId: string, file: File, signal?: AbortSignal): Promise<ApiResponse<UploadResponse>> {
    if (IS_MOCK_MODE) return mockUploadFile(threadId, file);
    const form = new FormData();
    form.append('file', file, file.name);
    return request<UploadResponse>(`/threads/${encodeId(threadId)}/files`, 'POST', {
      body: form,
      signal,
      timeoutMs: UPLOAD_TIMEOUT_MS,
    });
  },

  async submitApproval(
    threadId: string,
    approvalId: string,
    decision: ApprovalDecision,
    comment?: string,
    signal?: AbortSignal,
  ): Promise<ApiResponse<SubmitApprovalResponse>> {
    if (IS_MOCK_MODE) {
      try {
        return mockSubmitApproval(threadId, approvalId, decision, comment);
      } catch {
        throw new ApiError('该审批已处理过', {
          code: 'APPROVAL_ALREADY_DECIDED',
          status: 409,
          traceId: null,
        });
      }
    }
    return request<SubmitApprovalResponse>(
      `/threads/${encodeId(threadId)}/approvals/${encodeId(approvalId)}`,
      'POST',
      {
        signal,
        body: JSON.stringify({ decision, ...(comment ? { comment } : {}) }),
      },
    );
  },

  async getAudit(threadId: string, signal?: AbortSignal): Promise<ApiResponse<AuditResponse>> {
    if (IS_MOCK_MODE) return mockGetAudit(threadId);
    const response = await request<unknown>(`/threads/${encodeId(threadId)}/audit`, 'GET', { signal });
    return { data: normalizeAudit(response.data), traceId: response.traceId };
  },

  async getArtifact(artifactId: string, signal?: AbortSignal): Promise<ApiResponse<ArtifactMeta>> {
    if (IS_MOCK_MODE) return mockGetArtifact(artifactId);
    return request<ArtifactMeta>(`/artifacts/${encodeId(artifactId)}`, 'GET', { signal });
  },

  artifactDownloadUrl(artifactId: string): string {
    return `${API_BASE}/artifacts/${encodeId(artifactId)}/download`;
  },

  artifactPreviewUrl(artifactId: string): string {
    return `${API_BASE}/artifacts/${encodeId(artifactId)}/preview`;
  },
};

export type Api = typeof api;
