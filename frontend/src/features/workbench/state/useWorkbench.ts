/**
 * 工作台控制器：把组件事件翻译成 API 调用 + reducer action。
 * 组件本身不 fetch，只通过这里暴露的方法驱动。
 */
import { useCallback, useEffect, useReducer, useRef } from 'react';
import {
  isMockMode,
  RUN_MODE_OVERRIDE,
  SSE_MAX_RECONNECTS,
  SSE_RECONNECT_BASE_DELAY_MS,
} from '../../../shared/config/runtime';
import { ApiError, endpointUnavailableMessage, errorMessage } from '../../../shared/lib/api';
import { mockCreateThread, mockListThreads, runMockStream } from '../../../shared/lib/mock-run';
import { parseRunEvent } from '../../../shared/types/events';
import { ACCEPTED_UPLOAD_EXTENSIONS, artifactsApi, MAX_UPLOAD_BYTES } from '../../artifacts';
import { auditApi } from '../../audit';
import { resumeRunEvents, runsApi, streamRun } from '../../runs';
import { sessionsApi } from '../../sessions';
import { settingsApi } from '../../settings';
import {
  createInitialState,
  selectBlockingApproval,
  selectInputDisabled,
  selectIsStreaming,
  workbenchReducer,
} from './workbench';
import type { ApprovalItem, ArtifactItem, ChatMessage, UploadItem } from './workbench';
import type { ApprovalOut, ArtifactOut, ThreadDetailEnvelope } from '../../../shared/api/types';
import type {
  ApprovalDecision,
  ApprovalPreview,
  RunErrorInfo,
  RunMode,
} from '../../../shared/types/events';
import type { SseFrame } from '../../runs';

const NOTICE_TTL_MS = 5000;

/** 会话标题摘要：取任务首行前 20 字，超出省略。 */
function summarizeTitle(message: string): string {
  const firstLine = message.trim().split('\n')[0] ?? '';
  return firstLine.length > 20 ? `${firstLine.slice(0, 20)}…` : firstLine;
}

function normalizeRunMode(value: string | null | undefined): RunMode | null {
  return value === 'mock' || value === 'real' ? value : null;
}

function toHistoryMessages(detail: ThreadDetailEnvelope): ChatMessage[] {
  const messages = Array.isArray(detail.messages) ? detail.messages : [];
  return messages
    .filter(
      (message) =>
        (message.role as string) !== 'run_summary' && typeof message.content === 'string',
    )
    .map((message, index) => ({
      id: message.message_id ?? `hist_${index}`,
      role:
        message.role === 'user'
          ? ('user' as const)
          : message.role === 'assistant'
            ? ('assistant' as const)
            : ('system' as const),
      content: message.content,
      streaming: false,
      created_at: message.created_at ?? new Date().toISOString(),
    }));
}

/** 会话详情里的产物/素材 → 右栏数据。 */
function toThreadAssets(detail: ThreadDetailEnvelope): {
  artifacts: ArtifactItem[];
  uploads: UploadItem[];
} {
  const now = new Date().toISOString();
  const artifacts: ArtifactItem[] = [];
  const uploads: UploadItem[] = [];

  for (const raw of (detail.artifacts ?? []) as ArtifactOut[]) {
    if (!raw?.artifact_id) continue;
    const type = String(raw.type ?? 'file');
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
      download_url: raw.download_url ?? artifactsApi.artifactDownloadUrl(raw.artifact_id),
      preview_url: raw.preview_url ?? artifactsApi.artifactPreviewUrl(raw.artifact_id),
      run_id: raw.run_id ?? undefined,
      created_at: raw.created_at ?? now,
      meta_status: 'idle',
      meta_error: null,
      meta: raw.sha256 ? { sha256: raw.sha256, created_at: raw.created_at } : null,
    });
  }

  return { artifacts, uploads };
}

/** 审计接口里的审批记录 → 右栏历史审批。 */
function toApprovalItems(approvals: ApprovalOut[]): ApprovalItem[] {
  const now = new Date().toISOString();
  return approvals
    .filter((raw) => raw.decision === 'approved' || raw.decision === 'rejected')
    .map((raw) => ({
      approval_id: raw.approval_id,
      run_id: raw.run_id ?? '',
      tool: raw.tool,
      risk: raw.tool.startsWith('mail.') ? ('high' as const) : ('medium' as const),
      message: '历史审批记录',
      preview: (raw.payload ?? {}) as ApprovalPreview,
      created_at: raw.created_at ?? now,
      decision: raw.decision === 'approved' ? ('approved' as const) : ('rejected' as const),
      submitting: false,
      error: null,
      decided_at: raw.decided_at ?? undefined,
    }));
}

function failureToError(failure: {
  code: string;
  message: string;
  retryable: boolean;
}): RunErrorInfo {
  return { code: failure.code, message: failure.message, retryable: failure.retryable };
}

export function useWorkbench() {
  const [state, dispatch] = useReducer(workbenchReducer, undefined, createInitialState);
  const abortRef = useRef<AbortController | null>(null);
  const threadIdRef = useRef<string | null>(null);
  const threadPromiseRef = useRef<Promise<string> | null>(null);
  const noticeTimerRef = useRef<number | null>(null);
  const sessionsQueryRef = useRef({ page: 1, pageSize: 8 });

  useEffect(() => {
    threadIdRef.current = state.threadId;
  }, [state.threadId]);

  const notify = useCallback((kind: 'info' | 'error', text: string, traceId?: string | null) => {
    dispatch({ type: 'notice', notice: { kind, text, traceId } });
  }, []);

  /* ---------------------------------------------------------------- */
  /* 健康检查 + 会话列表                                               */
  /* ---------------------------------------------------------------- */

  const checkHealth = useCallback(async () => {
    const at = new Date().toISOString();
    try {
      const response = await settingsApi.health();
      dispatch({
        type: 'health/checked',
        status: 'ok',
        mode: normalizeRunMode(response.data.mode) ?? (isMockMode() ? 'mock' : null),
        version: response.data.version,
        at,
      });
    } catch {
      dispatch({ type: 'health/checked', status: 'unreachable', mode: null, at });
    }
  }, []);

  const loadSessions = useCallback(async () => {
    dispatch({ type: 'sessions/loading' });
    const { page, pageSize } = sessionsQueryRef.current;
    try {
      const response = await sessionsApi.listThreads({ page, pageSize });
      dispatch({
        type: 'sessions/loaded',
        sessions: response.data.threads,
        meta: {
          page: response.data.page,
          pageSize: response.data.page_size,
          total: response.data.total,
        },
      });
    } catch (error) {
      dispatch({ type: 'sessions/error', message: errorMessage(error) });
    }
  }, []);

  /** 服务端分页。 */
  const goToSessionsPage = useCallback(
    (page: number) => {
      sessionsQueryRef.current = { ...sessionsQueryRef.current, page };
      void loadSessions();
    },
    [loadSessions],
  );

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

  const ensureThread = useCallback(
    async (title?: string): Promise<string | null> => {
      if (threadIdRef.current) return threadIdRef.current;

      // mock 模式下用本地 fixture 创建，保证无后端也能演示；标题取任务摘要
      if (isMockMode()) {
        const created = mockCreateThread(title);
        threadIdRef.current = created.data.thread_id;
        dispatch({ type: 'thread/created', thread: created.data });
        dispatch({
          type: 'sessions/loaded',
          sessions: mockListThreads().data.map((thread) => ({ ...thread, pinned: false })),
          meta: { page: 1, pageSize: 8, total: mockListThreads().data.length },
        });
        return created.data.thread_id;
      }

      if (!threadPromiseRef.current) {
        threadPromiseRef.current = sessionsApi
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
    },
    [notify],
  );

  const newThread = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    dispatch({ type: 'thread/new' });
  }, []);

  const renameThread = useCallback(
    async (threadId: string, title: string) => {
      const trimmed = title.trim();
      if (!trimmed) return;
      try {
        const response = await sessionsApi.updateThread(threadId, { title: trimmed });
        dispatch({ type: 'sessions/upsert', thread: response.data });
        notify('info', '会话已重命名');
      } catch (error) {
        notify('error', `重命名失败：${errorMessage(error)}`);
      }
    },
    [notify],
  );

  const toggleThreadPin = useCallback(
    async (threadId: string, pinned: boolean) => {
      try {
        // pinned 即调用方给出的目标值（SessionList 已做取反），直接透传
        const response = await sessionsApi.updateThread(threadId, { pinned });
        dispatch({ type: 'sessions/upsert', thread: response.data });
        notify('info', response.data.pinned ? '会话已置顶' : '已取消置顶');
      } catch (error) {
        notify('error', `置顶失败：${errorMessage(error)}`);
      }
    },
    [notify],
  );

  const deleteThread = useCallback(
    async (threadId: string) => {
      try {
        await sessionsApi.deleteThread(threadId);
        dispatch({ type: 'sessions/removed', threadId });
        notify('info', '会话已删除（软删）');
      } catch (error) {
        notify('error', `删除会话失败：${errorMessage(error)}`);
      }
    },
    [notify],
  );

  const selectThread = useCallback(
    async (threadId: string) => {
      if (threadId === threadIdRef.current) return;
      abortRef.current?.abort();
      abortRef.current = null;

      const session = state.sessions.find((item) => item.thread_id === threadId);
      const [detailResult, auditResult] = await Promise.allSettled([
        sessionsApi.getThread(threadId),
        auditApi.getAudit(threadId),
      ]);

      if (detailResult.status === 'rejected') {
        // 顺序要紧：thread/selected 会用 createInitialState() 重建状态（notice 回到 null），
        // 先 notify 再 dispatch 会让错误提示立刻被抹掉、用户什么都看不到。
        dispatch({
          type: 'thread/selected',
          threadId,
          title: session?.title ?? '会话',
          history: [],
        });
        notify('error', `加载会话失败：${errorMessage(detailResult.reason)}`);
        return;
      }

      const detail = detailResult.value.data;
      const assets = toThreadAssets(detail);
      const approvals =
        auditResult.status === 'fulfilled'
          ? toApprovalItems(auditResult.value.data.approvals ?? [])
          : [];

      dispatch({
        type: 'thread/selected',
        threadId,
        title: detail.title ?? session?.title ?? '会话',
        history: toHistoryMessages(detail),
        ...assets,
        approvals,
      });
    },
    [notify, state.sessions],
  );

  /* ---------------------------------------------------------------- */
  /* 运行                                                              */
  /* ---------------------------------------------------------------- */

  const runStream = useCallback(
    async (threadId: string, message: string, outputFormat?: string) => {
      const controller = new AbortController();
      abortRef.current = controller;
      dispatch({ type: 'run/connection', connection: 'connecting' });

      let lastEventId: string | null = null;
      let lastSeq = 0;
      let runId: string | null = null;
      let terminal = false;

      const applyFrame = (frame: SseFrame): void => {
        if (frame.id) {
          const seq = Number(frame.id);
          if (Number.isFinite(seq)) {
            if (seq <= lastSeq) return; // 续传去重
            lastSeq = seq;
          }
          lastEventId = frame.id;
        }
        let payload: unknown;
        try {
          payload = JSON.parse(frame.data) as unknown;
        } catch {
          return; // data 不是合法 JSON：忽略该帧
        }
        const parsed = parseRunEvent(frame.event, payload);
        if (!parsed) return; // 未知事件 / 版本不符：忽略
        if (parsed.name === 'run.started') runId = parsed.event.run_id;
        if (parsed.name === 'run.completed' || parsed.name === 'run.failed') terminal = true;
        dispatch({
          type: 'run/event',
          parsed,
          frameId: frame.id,
          at: new Date().toISOString(),
        });
      };

      const reconnect = async (): Promise<boolean> => {
        for (let attempt = 1; attempt <= SSE_MAX_RECONNECTS; attempt += 1) {
          if (controller.signal.aborted) return false;
          dispatch({ type: 'run/connection', connection: 'reconnecting' });
          await new Promise((resolve) =>
            setTimeout(resolve, SSE_RECONNECT_BASE_DELAY_MS * attempt),
          );
          if (controller.signal.aborted) return false;
          let opened = false;
          await resumeRunEvents(
            { runId: runId ?? '', lastEventId, signal: controller.signal },
            {
              onFrame: applyFrame,
              onOpen: () => {
                opened = true;
                dispatch({ type: 'run/connection', connection: 'open' });
              },
              onFailure: () => undefined,
              onClose: () => undefined,
              onAbort: () => undefined,
            },
          );
          if (terminal) return true;
          if (opened) continue; // 接上了但流又结束，继续下一轮
        }
        return false;
      };

      const handlers = {
        onFrame: applyFrame,
        onOpen: () => dispatch({ type: 'run/connection', connection: 'open' }),
        onFailure: () => undefined,
        onClose: () => undefined,
        onAbort: () => undefined,
      };

      try {
        if (isMockMode()) {
          await runMockStream(
            { threadId, message, outputFormat, signal: controller.signal },
            {
              ...handlers,
              onFailure: (failure: { code: string; message: string; retryable: boolean }) => {
                dispatch({
                  type: 'run/failed',
                  error: failureToError(failure),
                  at: new Date().toISOString(),
                });
              },
              onClose: () => dispatch({ type: 'run/streamClosed', at: new Date().toISOString() }),
            },
          );
          return;
        }

        await streamRun(
          {
            threadId,
            message,
            outputFormat,
            signal: controller.signal,
            ...(RUN_MODE_OVERRIDE ? { mode: RUN_MODE_OVERRIDE } : {}),
          },
          handlers,
        );

        if (!terminal && !controller.signal.aborted && runId) {
          const recovered = await reconnect();
          if (!recovered && !terminal && !controller.signal.aborted) {
            dispatch({
              type: 'run/failed',
              error: {
                code: 'RECONNECT_FAILED',
                message: '连接中断，自动重连失败；已生成的内容保留，可点击「重试」重新运行',
                retryable: true,
              },
              at: new Date().toISOString(),
            });
            return;
          }
        }

        // 流结束但没有终态事件（且无法恢复）→ 标记错误，避免静默卡在 streaming
        if (!terminal && !controller.signal.aborted) {
          dispatch({
            type: 'run/failed',
            error: {
              code: 'STREAM_CLOSED',
              message: '事件流意外中断，未收到运行结束事件',
              retryable: true,
            },
            at: new Date().toISOString(),
          });
        } else {
          dispatch({ type: 'run/streamClosed', at: new Date().toISOString() });
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
        // 会话列表的 message_count / updated_at 由后端更新，跑完后刷新一次
        void loadSessions();
      }
    },
    [loadSessions],
  );

  const sendMessage = useCallback(
    async (rawMessage: string, outputFormat?: string) => {
      const message = rawMessage.trim();
      if (!message) return;
      if (selectInputDisabled(state)) {
        notify('info', '运行中或等待审批时不能发送新任务');
        return;
      }
      const threadId = await ensureThread(summarizeTitle(message));
      if (!threadId) return;
      dispatch({ type: 'run/begin', threadId, message, at: new Date().toISOString() });
      await runStream(threadId, message, outputFormat);
    },
    [ensureThread, notify, runStream, state],
  );

  const stopRun = useCallback(() => {
    const runId = state.runId;
    abortRef.current?.abort();
    abortRef.current = null;
    dispatch({ type: 'run/stopped', at: new Date().toISOString() });

    // 先本地停流，再通知后端取消（后端取消接口可能尚未上线，404 时优雅提示）
    if (runId && !isMockMode()) {
      void runsApi.cancelRun(runId).catch((error: unknown) => {
        if (error instanceof ApiError && error.code === 'ENDPOINT_UNAVAILABLE') {
          notify('info', `${endpointUnavailableMessage('取消运行')}；已本地停止事件流`);
          return;
        }
        notify('error', `取消运行失败：${errorMessage(error)}`);
      });
    }
  }, [notify, state.runId]);

  const retryRun = useCallback(
    (outputFormat?: string) => {
      if (!state.lastUserMessage) {
        notify('info', '没有可重试的任务');
        return;
      }
      void sendMessage(state.lastUserMessage, outputFormat);
    },
    [notify, sendMessage, state.lastUserMessage],
  );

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
        await runsApi.submitApproval(threadId, approvalId, decision);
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
        notify(
          'error',
          `提交审批失败：${errorMessage(error)}`,
          error instanceof ApiError ? error.traceId : null,
        );
      }
    },
    [notify],
  );

  /* ---------------------------------------------------------------- */
  /* 上传                                                              */
  /* ---------------------------------------------------------------- */

  const uploadOne = useCallback(
    async (file: File): Promise<void> => {
      const localId = `upload_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const ext = `.${(file.name.split('.').pop() ?? '').toLowerCase()}`;

      if (!(ACCEPTED_UPLOAD_EXTENSIONS as readonly string[]).includes(ext)) {
        dispatch({
          type: 'upload/start',
          item: {
            local_id: localId,
            filename: file.name,
            size: file.size,
            status: 'error',
            error: `不支持的格式 ${ext || '(无扩展名)'}，支持 docx / txt / md / csv / pdf / xlsx`,
          },
        });
        notify('error', `不支持的格式：${ext || '(无扩展名)'}`);
        return;
      }
      if (file.size > MAX_UPLOAD_BYTES) {
        dispatch({
          type: 'upload/start',
          item: {
            local_id: localId,
            filename: file.name,
            size: file.size,
            status: 'error',
            error: '文件超过 20MB 上限',
          },
        });
        notify('error', `${file.name} 超过 20MB 上限`);
        return;
      }

      dispatch({
        type: 'upload/start',
        item: {
          local_id: localId,
          filename: file.name,
          size: file.size,
          status: 'uploading',
          progress: 0,
          error: null,
        },
      });

      const threadId = await ensureThread();
      if (!threadId) {
        dispatch({ type: 'upload/error', localId, message: '会话创建失败' });
        return;
      }

      try {
        const response = await artifactsApi.uploadFile(threadId, file, {
          onProgress: (progress) => dispatch({ type: 'upload/progress', localId, progress }),
        });
        dispatch({ type: 'upload/success', localId, response: response.data });
        notify(
          'info',
          response.data.parsed === false
            ? `已上传 ${file.name}，解析失败（可在任务中重试）`
            : `已上传 ${file.name}${response.data.chars ? `，解析 ${response.data.chars} 字` : ''}`,
          response.traceId,
        );
        const textPreview = response.data.text_preview;
        if (textPreview) {
          dispatch({ type: 'upload/preview', localId, preview: textPreview.slice(0, 200) });
        } else {
          const artifactId = response.data.artifact_id ?? response.data.file_id;
          if (artifactId) {
            void artifactsApi
              .fetchPreviewText(artifactId, 200)
              .then((preview) => {
                if (preview) dispatch({ type: 'upload/preview', localId, preview });
              })
              .catch(() => undefined);
          }
        }
      } catch (error) {
        dispatch({ type: 'upload/error', localId, message: errorMessage(error) });
        notify(
          'error',
          `上传失败：${errorMessage(error)}`,
          error instanceof ApiError ? error.traceId : null,
        );
      }
    },
    [ensureThread, notify],
  );

  const uploadFile = useCallback((file: File) => uploadOne(file), [uploadOne]);

  /** 多文件上传：逐个上传（每个文件独立进度与错误），顺序执行避免后端压力。 */
  const uploadFiles = useCallback(
    async (files: File[]) => {
      for (const file of files) {
        await uploadOne(file);
      }
    },
    [uploadOne],
  );

  const removeUpload = useCallback((localId: string) => {
    dispatch({ type: 'upload/remove', localId });
  }, []);

  /* ---------------------------------------------------------------- */
  /* 产物元数据 / 审计                                                 */
  /* ---------------------------------------------------------------- */

  const loadArtifactMeta = useCallback(async (artifactId: string) => {
    dispatch({ type: 'artifact/metaLoading', artifactId });
    try {
      const response = await artifactsApi.getArtifact(artifactId);
      dispatch({
        type: 'artifact/meta',
        artifactId,
        sha256: response.data.sha256,
        createdAt: response.data.created_at,
      });
    } catch (error) {
      dispatch({ type: 'artifact/metaError', artifactId, message: errorMessage(error) });
    }
  }, []);

  const openAudit = useCallback(async () => {
    const threadId = threadIdRef.current;
    dispatch({ type: 'audit/open' });
    if (!threadId) return;
    dispatch({ type: 'audit/loading' });
    try {
      const response = await auditApi.getAudit(threadId);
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
    uploadFiles,
    removeUpload,
    renameThread,
    toggleThreadPin,
    deleteThread,
    newThread,
    selectThread,
    loadSessions,
    goToSessionsPage,
    loadArtifactMeta,
    openAudit,
    closeAudit,
    checkHealth,
    dismissNotice,
    notify,
  };
}

export type WorkbenchController = ReturnType<typeof useWorkbench>;
