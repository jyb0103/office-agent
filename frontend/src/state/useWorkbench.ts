/**
 * 工作台控制器：把组件事件翻译成 API 调用 + reducer action。
 * 组件本身不 fetch，只通过这里暴露的方法驱动。
 */
import { useCallback, useEffect, useReducer, useRef } from 'react';
import { api, ApiError, errorMessage } from '../lib/api';
import { mockCreateThread, mockListThreads } from '../lib/mockRun';
import { runMockStream } from '../lib/mockRun';
import { parseRunEvent } from '../types/events';
import type { SseFrame } from '../lib/sse';
import { streamRun } from '../lib/sse';
import type { ApprovalDecision, ApprovalPreview, RunErrorInfo } from '../types/events';
import { SUPPORTED_UPLOAD_EXTENSIONS } from '../types/api';
import type { ThreadDetail } from '../types/api';
import {
  createInitialState,
  selectBlockingApproval,
  selectInputDisabled,
  selectIsStreaming,
  workbenchReducer,
} from './workbench';
import type { ApprovalItem, ArtifactItem, ChatMessage, UploadItem } from './workbench';

const NOTICE_TTL_MS = 5000;

function toHistoryMessages(detail: ThreadDetail): ChatMessage[] {
  const messages = Array.isArray(detail.messages) ? detail.messages : [];
  return messages
    .filter((message) => (message.role as string) !== 'run_summary' && typeof message.content === 'string')
    .map((message, index) => ({
      id: message.message_id ?? `hist_${index}`,
      role: message.role,
      content: message.content,
      streaming: false,
      created_at: message.created_at ?? new Date().toISOString(),
    }));
}

/** 会话详情里的产物/审批 → 右栏数据（后端 GET /threads/{id} 会返回历史）。 */
function toThreadAssets(detail: ThreadDetail): {
  artifacts: ArtifactItem[];
  uploads: UploadItem[];
  approvals: ApprovalItem[];
} {
  const now = new Date().toISOString();
  const artifacts: ArtifactItem[] = [];
  const uploads: UploadItem[] = [];

  for (const raw of detail.artifacts ?? []) {
    if (!raw?.artifact_id) continue;
    const type = String(raw.type ?? raw.artifact_type ?? 'file');
    if (type === 'upload') {
      const extra = raw.extra ?? {};
      uploads.push({
        local_id: raw.artifact_id,
        filename: raw.filename ?? '素材',
        size: raw.size ?? 0,
        status: 'parsed',
        chars: typeof extra.chars === 'number' ? extra.chars : undefined,
        file_id: raw.artifact_id,
        ext: typeof extra.ext === 'string' ? extra.ext : undefined,
        error: null,
      });
      continue;
    }
    artifacts.push({
      artifact_id: raw.artifact_id,
      type,
      filename: raw.filename ?? '产物',
      size: raw.size ?? 0,
      download_url: raw.download_url ?? api.artifactDownloadUrl(raw.artifact_id),
      preview_url: raw.preview_url ?? api.artifactPreviewUrl(raw.artifact_id),
      run_id: raw.run_id ?? undefined,
      created_at: raw.created_at ?? now,
      meta_status: 'idle',
      meta_error: null,
      meta: raw.sha256 ? { sha256: raw.sha256, created_at: raw.created_at } : null,
    });
  }

  const approvals: ApprovalItem[] = [];
  for (const raw of detail.approvals ?? []) {
    if (raw.decision !== 'approved' && raw.decision !== 'rejected') continue;
    approvals.push({
      approval_id: raw.approval_id,
      run_id: raw.run_id ?? '',
      tool: raw.tool,
      risk: raw.tool.startsWith('mail.') ? 'high' : 'medium',
      message: '历史审批记录',
      preview: (raw.preview ?? raw.payload ?? {}) as ApprovalPreview,
      created_at: raw.created_at ?? now,
      decision: raw.decision,
      submitting: false,
      error: null,
      decided_at: raw.decided_at ?? undefined,
    });
  }

  return { artifacts, uploads, approvals };
}

function failureToError(failure: { code: string; message: string; retryable: boolean }): RunErrorInfo {
  return { code: failure.code, message: failure.message, retryable: failure.retryable };
}

export function useWorkbench() {
  const [state, dispatch] = useReducer(workbenchReducer, undefined, createInitialState);
  const abortRef = useRef<AbortController | null>(null);
  const threadIdRef = useRef<string | null>(null);
  const threadPromiseRef = useRef<Promise<string> | null>(null);
  const noticeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    threadIdRef.current = state.threadId;
  }, [state.threadId]);

  const notify = useCallback(
    (kind: 'info' | 'error', text: string, traceId?: string | null) => {
      dispatch({ type: 'notice', notice: { kind, text, traceId } });
    },
    [],
  );

  /* ---------------------------------------------------------------- */
  /* 健康检查 + 会话列表                                               */
  /* ---------------------------------------------------------------- */

  const checkHealth = useCallback(async () => {
    const at = new Date().toISOString();
    try {
      const response = await api.health();
      dispatch({
        type: 'health/checked',
        status: 'ok',
        mode: response.data.mode ?? (api.isMockMode() ? 'mock' : null),
        version: response.data.version,
        at,
      });
    } catch {
      dispatch({ type: 'health/checked', status: 'unreachable', mode: null, at });
    }
  }, []);

  const loadSessions = useCallback(async () => {
    dispatch({ type: 'sessions/loading' });
    try {
      const response = await api.listThreads();
      dispatch({ type: 'sessions/loaded', sessions: response.data });
    } catch (error) {
      dispatch({ type: 'sessions/error', message: errorMessage(error) });
    }
  }, []);

  useEffect(() => {
    void checkHealth();
    void loadSessions();
  }, [checkHealth, loadSessions]);

  // notice 自动消失
  useEffect(() => {
    if (!state.notice) return;
    if (noticeTimerRef.current) window.clearTimeout(noticeTimerRef.current);
    noticeTimerRef.current = window.setTimeout(() => {
      dispatch({ type: 'notice', notice: null });
    }, NOTICE_TTL_MS);
    return () => {
      if (noticeTimerRef.current) window.clearTimeout(noticeTimerRef.current);
    };
  }, [state.notice]);

  // 卸载时中断流
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  /* ---------------------------------------------------------------- */
  /* 会话                                                              */
  /* ---------------------------------------------------------------- */

  const ensureThread = useCallback(async (): Promise<string | null> => {
    if (threadIdRef.current) return threadIdRef.current;

    // mock 模式下用本地 fixture 创建，保证无后端也能演示
    if (api.isMockMode()) {
      const created = mockCreateThread('演示会话');
      threadIdRef.current = created.data.thread_id;
      dispatch({ type: 'thread/created', thread: created.data });
      dispatch({
        type: 'sessions/loaded',
        sessions: [...mockListThreads().data],
      });
      return created.data.thread_id;
    }

    if (!threadPromiseRef.current) {
      threadPromiseRef.current = api
        .createThread()
        .then((response) => {
          threadIdRef.current = response.data.thread_id;
          dispatch({ type: 'thread/created', thread: response.data });
          return response.data.thread_id;
        })
        .finally(() => {
          threadPromiseRef.current = null;
        });
    }
    try {
      return await threadPromiseRef.current;
    } catch (error) {
      notify('error', `新建会话失败：${errorMessage(error)}`);
      return null;
    }
  }, [notify]);

  const newThread = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    dispatch({ type: 'thread/new' });
  }, []);

  const selectThread = useCallback(
    async (threadId: string) => {
      if (threadId === threadIdRef.current) return;
      abortRef.current?.abort();
      abortRef.current = null;

      const session = state.sessions.find((item) => item.thread_id === threadId);
      try {
        const response = await api.getThread(threadId);
        const detail = response.data;
        const assets = toThreadAssets(detail);
        dispatch({
          type: 'thread/selected',
          threadId,
          title: detail.title ?? session?.title ?? '会话',
          history: toHistoryMessages(detail),
          ...assets,
        });
      } catch (error) {
        notify('error', `加载会话失败：${errorMessage(error)}`);
        dispatch({
          type: 'thread/selected',
          threadId,
          title: session?.title ?? '会话',
          history: [],
        });
      }
    },
    [notify, state.sessions],
  );

  /* ---------------------------------------------------------------- */
  /* 运行                                                              */
  /* ---------------------------------------------------------------- */

  const runStream = useCallback(
    async (threadId: string, message: string) => {
      const controller = new AbortController();
      abortRef.current = controller;
      dispatch({ type: 'run/connection', connection: 'connecting' });

      const onFrame = (frame: SseFrame) => {
        let payload: unknown;
        try {
          payload = JSON.parse(frame.data) as unknown;
        } catch {
          // data 不是合法 JSON：忽略该帧，不影响后续事件
          return;
        }
        const parsed = parseRunEvent(frame.event, payload);
        if (!parsed) return; // 未知事件 / 版本不符：忽略
        dispatch({
          type: 'run/event',
          parsed,
          frameId: frame.id,
          at: new Date().toISOString(),
        });
      };

      const handlers = {
        onFrame,
        onOpen: () => dispatch({ type: 'run/connection', connection: 'open' }),
        onFailure: (failure: { code: string; message: string; retryable: boolean }) => {
          dispatch({ type: 'run/failed', error: failureToError(failure), at: new Date().toISOString() });
        },
        onClose: () => dispatch({ type: 'run/streamClosed', at: new Date().toISOString() }),
        onAbort: () => undefined,
      };

      if (api.isMockMode()) {
        await runMockStream({ threadId, message, signal: controller.signal }, handlers);
      } else {
        await streamRun({ threadId, message, signal: controller.signal }, handlers);
      }

      if (abortRef.current === controller) abortRef.current = null;
      // 会话列表的 message_count / updated_at 由后端更新，跑完后刷新一次
      void loadSessions();
    },
    [loadSessions],
  );

  const sendMessage = useCallback(
    async (rawMessage: string) => {
      const message = rawMessage.trim();
      if (!message) return;
      if (selectInputDisabled(state)) {
        notify('info', '运行中或等待审批时不能发送新任务');
        return;
      }
      const threadId = await ensureThread();
      if (!threadId) return;
      dispatch({ type: 'run/begin', threadId, message, at: new Date().toISOString() });
      await runStream(threadId, message);
    },
    [ensureThread, notify, runStream, state],
  );

  const stopRun = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    dispatch({ type: 'run/stopped', at: new Date().toISOString() });
  }, []);

  const retryRun = useCallback(() => {
    if (!state.lastUserMessage) {
      notify('info', '没有可重试的任务');
      return;
    }
    void sendMessage(state.lastUserMessage);
  }, [notify, sendMessage, state.lastUserMessage]);

  /* ---------------------------------------------------------------- */
  /* 审批                                                              */
  /* ---------------------------------------------------------------- */

  const submitApproval = useCallback(
    async (approvalId: string, decision: ApprovalDecision) => {
      const threadId = threadIdRef.current;
      if (!threadId) {
        notify('error', '缺少会话，无法提交审批');
        return;
      }
      dispatch({ type: 'approval/submitting', approvalId });
      try {
        await api.submitApproval(threadId, approvalId, decision);
        dispatch({
          type: 'approval/decided',
          approvalId,
          decision,
          at: new Date().toISOString(),
        });
      } catch (error) {
        if (error instanceof ApiError && error.code === 'APPROVAL_ALREADY_DECIDED') {
          dispatch({
            type: 'approval/decided',
            approvalId,
            decision,
            at: new Date().toISOString(),
          });
          notify('info', '该审批已处理过（幂等）');
          return;
        }
        dispatch({
          type: 'approval/error',
          approvalId,
          message: errorMessage(error),
        });
        notify('error', `提交审批失败：${errorMessage(error)}`, error instanceof ApiError ? error.traceId : null);
      }
    },
    [notify],
  );

  /* ---------------------------------------------------------------- */
  /* 上传                                                              */
  /* ---------------------------------------------------------------- */

  const uploadFile = useCallback(
    async (file: File) => {
      const localId = `upload_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const ext = `.${(file.name.split('.').pop() ?? '').toLowerCase()}`;
      if (!(SUPPORTED_UPLOAD_EXTENSIONS as readonly string[]).includes(ext)) {
        dispatch({
          type: 'upload/start',
          item: {
            local_id: localId,
            filename: file.name,
            size: file.size,
            status: 'error',
            error: `不支持的格式 ${ext || '(无扩展名)'}，请上传 docx / txt / md / pdf`,
          },
        });
        notify('error', `不支持的格式：${ext}`);
        return;
      }

      dispatch({
        type: 'upload/start',
        item: {
          local_id: localId,
          filename: file.name,
          size: file.size,
          status: 'uploading',
          error: null,
        },
      });

      const threadId = await ensureThread();
      if (!threadId) {
        dispatch({ type: 'upload/error', localId, message: '会话创建失败' });
        return;
      }

      try {
        const response = await api.uploadFile(threadId, file);
        dispatch({ type: 'upload/success', localId, response: response.data });
        notify(
          'info',
          response.data.parsed === false
            ? `已上传 ${file.name}，解析失败（可在任务中重试）`
            : `已上传 ${file.name}${response.data.chars ? `，解析 ${response.data.chars} 字` : ''}`,
          response.traceId,
        );
      } catch (error) {
        dispatch({ type: 'upload/error', localId, message: errorMessage(error) });
        notify('error', `上传失败：${errorMessage(error)}`, error instanceof ApiError ? error.traceId : null);
      }
    },
    [ensureThread, notify],
  );

  const removeUpload = useCallback((localId: string) => {
    dispatch({ type: 'upload/remove', localId });
  }, []);

  /* ---------------------------------------------------------------- */
  /* 产物元数据 / 审计                                                 */
  /* ---------------------------------------------------------------- */

  const loadArtifactMeta = useCallback(
    async (artifactId: string) => {
      dispatch({ type: 'artifact/metaLoading', artifactId });
      try {
        const response = await api.getArtifact(artifactId);
        dispatch({
          type: 'artifact/meta',
          artifactId,
          sha256: response.data.sha256,
          createdAt: response.data.created_at,
        });
      } catch (error) {
        dispatch({ type: 'artifact/metaError', artifactId, message: errorMessage(error) });
      }
    },
    [],
  );

  const openAudit = useCallback(async () => {
    const threadId = threadIdRef.current;
    dispatch({ type: 'audit/open' });
    if (!threadId) return;
    dispatch({ type: 'audit/loading' });
    try {
      const response = await api.getAudit(threadId);
      dispatch({ type: 'audit/loaded', data: response.data });
    } catch (error) {
      dispatch({ type: 'audit/error', message: errorMessage(error) });
    }
  }, []);

  const closeAudit = useCallback(() => dispatch({ type: 'audit/close' }), []);
  const dismissNotice = useCallback(() => dispatch({ type: 'notice', notice: null }), []);

  const pendingApproval = selectBlockingApproval(state);
  const inputDisabled = selectInputDisabled(state);
  const isStreaming = selectIsStreaming(state);

  return {
    state,
    pendingApproval,
    inputDisabled,
    isStreaming,
    sendMessage,
    stopRun,
    retryRun,
    submitApproval,
    uploadFile,
    removeUpload,
    newThread,
    selectThread,
    loadSessions,
    loadArtifactMeta,
    openAudit,
    closeAudit,
    checkHealth,
    dismissNotice,
    notify,
  };
}

export type WorkbenchController = ReturnType<typeof useWorkbench>;
