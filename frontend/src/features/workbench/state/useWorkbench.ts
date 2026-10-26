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
  getBackgroundTask,
  patchBackgroundTask,
  removeBackgroundTask,
  upsertBackgroundTask,
} from './background-tasks';
import { clearLastThreadId, readLastThreadId, writeLastThreadId } from './last-thread';
import {
  failureToError,
  normalizeRunMode,
  summarizeTitle,
  toApprovalItems,
  toHistoryMessages,
  toThreadAssets,
} from './mappers';
import {
  createInitialState,
  selectBlockingApproval,
  selectIsStreaming,
  selectRunBusy,
  workbenchReducer,
} from './workbench';
import type { QueuedMessage, UploadItem, WorkbenchAction } from './types';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { SseFrame } from '../../runs';

const NOTICE_TTL_MS = 5000;
/** 批量删除单次请求上限（后端 `thread_ids` 的 max_length=200）。 */
const BULK_DELETE_CHUNK = 200;
/** 「全选全部」最多翻多少页（100/页 → 2000 个会话），防止后端分页异常时死循环。 */
const MAX_SESSION_PAGES = 20;

export function useWorkbench() {
  const [state, dispatch] = useReducer(workbenchReducer, undefined, createInitialState);
  const abortRef = useRef<AbortController | null>(null);
  const threadIdRef = useRef<string | null>(null);
  const threadPromiseRef = useRef<Promise<string> | null>(null);
  const noticeTimerRef = useRef<number | null>(null);
  const sessionsQueryRef = useRef({ page: 1, pageSize: 8 });
  /**
   * 当前「前台」那条事件流：切会话时会被摘成后台任务。
   * 一个 key 对应一条 SSE；不在前台的流一律不再 dispatch，避免污染新会话的消息列表。
   */
  const activeKeyRef = useRef<string | null>(null);
  const streamCtrlsRef = useRef<Map<string, AbortController>>(new Map());
  const detachedRef = useRef<Set<string>>(new Set());
  /** 用户已经主动选过会话/开过新会话：此时「恢复上次会话」不能再抢回来 */
  const restoreCancelledRef = useRef(false);
  // 回调里要读最新状态，但不想把每个回调都绑上 state 依赖
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  });

  useEffect(() => {
    threadIdRef.current = state.threadId;
    // 记住当前会话：路由切走再回来时据此恢复，避免每次回首页都变成新会话
    if (state.threadId) writeLastThreadId(state.threadId);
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

  /**
   * 回到工作台时恢复上次打开的会话（只跑一次）。
   * 没有记录 / 记录已失效就保持空状态 —— 是否新建会话完全由用户点「新建会话」决定，
   * 任何情况下都不在挂载时自动建线程。
   */
  const restoredRef = useRef(false);
  useEffect(() => {
    if (restoredRef.current) return;
    restoredRef.current = true;
    const saved = readLastThreadId();
    if (!saved) return;

    void (async () => {
      try {
        const [detailResult, auditResult] = await Promise.allSettled([
          sessionsApi.getThread(saved),
          auditApi.getAudit(saved),
        ]);
        if (detailResult.status === 'rejected') {
          clearLastThreadId(); // 会话已删 / 后端重置：丢掉记录，停在空状态
          return;
        }
        // 请求期间用户已经选了别的会话或新建了会话：以用户操作为准，不覆盖
        if (threadIdRef.current !== null || restoreCancelledRef.current) return;

        const detail = detailResult.value.data;
        dispatch({
          type: 'thread/selected',
          threadId: saved,
          title: detail.title ?? '会话',
          history: toHistoryMessages(detail),
          ...toThreadAssets(detail),
          approvals:
            auditResult.status === 'fulfilled'
              ? toApprovalItems(auditResult.value.data.approvals ?? [])
              : [],
        });
      } catch {
        clearLastThreadId();
      }
    })();
  }, []);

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

  // 卸载（关页面/切到别的 feature）时中断所有流：前台一条 + 后台若干条
  useEffect(() => {
    const controllers = streamCtrlsRef.current;
    return () => {
      controllers.forEach((controller) => controller.abort());
      controllers.clear();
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

  /** 重新拉一次会话详情：后台任务跑完后把新消息、产物、审批补回界面。 */
  const reloadThread = useCallback(
    async (threadId: string, note?: string) => {
      const [detailResult, auditResult] = await Promise.allSettled([
        sessionsApi.getThread(threadId),
        auditApi.getAudit(threadId),
      ]);
      if (threadIdRef.current !== threadId) return; // 期间用户又切走了
      if (detailResult.status === 'rejected') return;
      const detail = detailResult.value.data;
      dispatch({
        type: 'thread/selected',
        threadId,
        title: detail.title ?? '会话',
        history: toHistoryMessages(detail),
        ...toThreadAssets(detail),
        approvals:
          auditResult.status === 'fulfilled'
            ? toApprovalItems(auditResult.value.data.approvals ?? [])
            : [],
      });
      if (note) notify('info', note);
    },
    [notify],
  );

  /**
   * 把正在跑的任务摘成「后台任务」：SSE 不断开，只是不再往当前会话的界面写事件。
   * 用户切到别的会话时可继续干别的事，任务在图上的输入框上方继续计时。
   */
  const detachCurrentStream = useCallback(() => {
    const key = activeKeyRef.current;
    const threadId = threadIdRef.current;
    const current = stateRef.current;
    if (!key || !threadId) return;
    if (current.status !== 'streaming' && current.status !== 'waiting_approval') return;

    detachedRef.current.add(key);
    upsertBackgroundTask({
      key,
      threadId,
      threadTitle: current.threadTitle || '会话',
      label: summarizeTitle(current.lastUserMessage ?? '任务'),
      runId: current.runId,
      startedAt: Date.now(),
      status: current.status === 'waiting_approval' ? 'waiting_approval' : 'running',
    });
    activeKeyRef.current = null;
    abortRef.current = null;
  }, []);

  const newThread = useCallback(() => {
    restoreCancelledRef.current = true;
    detachCurrentStream();
    // 用户主动开新会话：把「上次会话」清掉，否则刷新/回首页又会被恢复回来
    clearLastThreadId();
    dispatch({ type: 'thread/new' });
  }, [detachCurrentStream]);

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

  /**
   * 批量清理会话（左栏「批量清理」）。
   * - 按 200 个一批发请求（后端单次上限 200），跨页选中也不会被截断；
   * - 成功就回第一页：批量删完通常整页都空了，留在第 4 页只会看到「没有会话」；
   * - 返回是否成功，调用方据此决定要不要退出选择模式。
   */
  const cleanupThreads = useCallback(
    async (threadIds: string[]): Promise<boolean> => {
      const ids = [...new Set(threadIds.filter(Boolean))];
      if (ids.length === 0) return false;
      try {
        let deleted = 0;
        for (let start = 0; start < ids.length; start += BULK_DELETE_CHUNK) {
          const response = await sessionsApi.bulkDeleteThreads(
            ids.slice(start, start + BULK_DELETE_CHUNK),
          );
          deleted += response.data.deleted;
        }
        const activeRemoved = threadIdRef.current !== null && ids.includes(threadIdRef.current);
        dispatch({ type: 'sessions/removedMany', threadIds: ids });
        if (activeRemoved) clearLastThreadId();
        notify('info', deleted > 0 ? `已清理 ${deleted} 个会话` : '这些会话已经不在了');
        sessionsQueryRef.current = { ...sessionsQueryRef.current, page: 1 };
        void loadSessions();
        return true;
      } catch (error) {
        notify('error', `批量清理失败：${errorMessage(error)}`);
        return false;
      }
    },
    [loadSessions, notify],
  );

  /** 「全选全部」用：按 100/页（后端上限）把整个会话列表的 ID 捞出来，跨页也算上。 */
  const listAllThreadIds = useCallback(async (): Promise<string[]> => {
    const pageSize = 100;
    const ids: string[] = [];
    try {
      for (let page = 1; page <= MAX_SESSION_PAGES; page += 1) {
        const response = await sessionsApi.listThreads({ page, pageSize });
        const batch = response.data.threads.map((thread) => thread.thread_id);
        for (const threadId of batch) {
          if (!ids.includes(threadId)) ids.push(threadId);
        }
        if (batch.length < pageSize || ids.length >= response.data.total) break;
      }
    } catch (error) {
      notify('error', `读取会话列表失败：${errorMessage(error)}`);
    }
    return ids;
  }, [notify]);

  const deleteThread = useCallback(
    async (threadId: string) => {
      const wasActive = threadIdRef.current === threadId;
      try {
        await sessionsApi.deleteThread(threadId);
        dispatch({ type: 'sessions/removed', threadId });
        if (wasActive) clearLastThreadId();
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
      restoreCancelledRef.current = true;
      // 切走会话不打断正在跑的任务：转后台继续执行
      detachCurrentStream();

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
    [detachCurrentStream, notify, state.sessions],
  );

  /* ---------------------------------------------------------------- */
  /* 上传                                                              */
  /* ---------------------------------------------------------------- */

  const performUpload = useCallback(
    async (localId: string, file: File, threadId: string): Promise<boolean> => {
      dispatch({ type: 'upload/begin', localId });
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
        return true;
      } catch (error) {
        dispatch({ type: 'upload/error', localId, message: errorMessage(error) });
        notify(
          'error',
          `上传失败：${errorMessage(error)}`,
          error instanceof ApiError ? error.traceId : null,
        );
        return false;
      }
    },
    [notify],
  );

  /**
   * 提交任务前把暂存的附件真正传上去。
   * 上传必须挂在某个会话下，但「选个文件就凭空多一个会话」不能接受：
   * 现在选文件只进本地队列，等用户真的发任务（`sendMessage`）时才建会话 + 上传。
   */
  const flushStagedUploads = useCallback(
    async (threadId: string): Promise<boolean> => {
      const staged = stateRef.current.uploads.filter(
        (upload) => upload.status === 'staged' && upload.file,
      );
      for (const upload of staged) {
        const ok = await performUpload(upload.local_id, upload.file as File, threadId);
        if (!ok) return false;
      }
      return true;
    },
    [performUpload],
  );

  /**
   * 队列任务用的上传：素材是入队时摘下来的那一批（可能已经传过），
   * 不能从 state.uploads 里找——那份列表早就搬空了。
   */
  const flushUploads = useCallback(
    async (uploads: UploadItem[], threadId: string): Promise<boolean> => {
      for (const upload of uploads) {
        if (upload.status === 'parsed' || upload.file_id) continue; // 已经传过
        if (upload.status === 'error' || !upload.file) continue; // 传失败的没必要拦住整条任务
        const ok = await performUpload(upload.local_id, upload.file, threadId);
        if (!ok) return false;
      }
      return true;
    },
    [performUpload],
  );

  /* ---------------------------------------------------------------- */
  /* 运行                                                              */
  /* ---------------------------------------------------------------- */

  const runStream = useCallback(
    async (
      threadId: string,
      message: string,
      outputFormat?: string,
      project?: { id: string; files?: string[] } | null,
      approvalMode?: string,
    ) => {
      const key = `stream_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      const controller = new AbortController();
      streamCtrlsRef.current.set(key, controller);
      activeKeyRef.current = key;
      abortRef.current = controller;

      /** 只有还在前台的流才允许写界面；被摘成后台任务后一律静默 */
      const isActive = () => activeKeyRef.current === key;
      const emit = (action: WorkbenchAction) => {
        if (isActive()) dispatch(action);
      };

      emit({ type: 'run/connection', connection: 'connecting' });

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
        if (parsed.name === 'run.started') {
          runId = parsed.event.run_id;
          if (detachedRef.current.has(key)) patchBackgroundTask(key, { runId });
        }
        if (parsed.name === 'approval.required' && detachedRef.current.has(key)) {
          // 后台任务卡在审批：指示条换成「等你审批」，用户点回去就能处理
          patchBackgroundTask(key, { status: 'waiting_approval', runId });
        }
        if (parsed.name === 'run.completed' || parsed.name === 'run.failed') terminal = true;
        emit({
          type: 'run/event',
          parsed,
          frameId: frame.id,
          at: new Date().toISOString(),
        });
      };

      const reconnect = async (): Promise<boolean> => {
        for (let attempt = 1; attempt <= SSE_MAX_RECONNECTS; attempt += 1) {
          if (controller.signal.aborted) return false;
          emit({ type: 'run/connection', connection: 'reconnecting' });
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
                emit({ type: 'run/connection', connection: 'open' });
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
        onOpen: () => emit({ type: 'run/connection', connection: 'open' }),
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
                emit({
                  type: 'run/failed',
                  error: failureToError(failure),
                  at: new Date().toISOString(),
                });
              },
              onClose: () => emit({ type: 'run/streamClosed', at: new Date().toISOString() }),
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
            ...(project ? { projectId: project.id, projectFiles: project.files } : {}),
            ...(approvalMode ? { approvalMode } : {}),
            ...(RUN_MODE_OVERRIDE ? { mode: RUN_MODE_OVERRIDE } : {}),
          },
          handlers,
        );

        if (!terminal && !controller.signal.aborted && runId) {
          const recovered = await reconnect();
          if (!recovered && !terminal && !controller.signal.aborted) {
            emit({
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
          emit({
            type: 'run/failed',
            error: {
              code: 'STREAM_CLOSED',
              message: '事件流意外中断，未收到运行结束事件',
              retryable: true,
            },
            at: new Date().toISOString(),
          });
        } else {
          emit({ type: 'run/streamClosed', at: new Date().toISOString() });
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
        if (activeKeyRef.current === key) activeKeyRef.current = null;
        streamCtrlsRef.current.delete(key);
        // 会话列表的 message_count / updated_at 由后端更新，跑完后刷新一次
        void loadSessions();

        if (detachedRef.current.delete(key)) {
          // 后台任务收尾：撤掉指示条；用户正停在这个会话，就把新消息与产物补拉回来
          removeBackgroundTask(key);
          if (threadIdRef.current === threadId) {
            void reloadThread(threadId, '后台任务已完成');
          } else {
            notify('info', `后台任务已完成：${summarizeTitle(message)}`);
          }
        }
      }
    },
    [loadSessions, notify, reloadThread],
  );

  const sendMessage = useCallback(
    async (
      rawMessage: string,
      outputFormat?: string,
      project?: { id: string; files?: string[] } | null,
      approvalMode?: string,
    ) => {
      const message = rawMessage.trim();
      if (!message) return;

      /**
       * 上一个任务还在跑：不拦人、也不丢弃，直接排进队列。
       * 之前这里是「运行中不能发送」，用户写好的话只能先存到别处，很不顺。
       */
      if (selectRunBusy(stateRef.current)) {
        const threadId = threadIdRef.current;
        if (!threadId) {
          notify('info', '会话还没准备好，请稍等一秒再发');
          return;
        }
        const carried = stateRef.current.uploads.filter(
          (upload) => upload.status === 'parsed' || upload.status === 'staged',
        );
        const item: QueuedMessage = {
          id: `q_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
          threadId,
          text: message,
          ...(outputFormat ? { output_format: outputFormat } : {}),
          project: project ?? null,
          ...(approvalMode ? { approval_mode: approvalMode } : {}),
          uploads: carried,
          created_at: new Date().toISOString(),
        };
        dispatch({ type: 'queue/add', item });
        notify('info', '当前任务还在跑，已加入队列：结束后自动接着执行');
        return;
      }

      const threadId = await ensureThread(summarizeTitle(message));
      if (!threadId) return;
      // 首次提交才会真正上传暂存素材（上传需要会话 id，但不能因此提前建会话）
      const uploaded = await flushStagedUploads(threadId);
      if (!uploaded) {
        notify('error', '素材上传失败，本次任务没有提交');
        return;
      }
      dispatch({ type: 'run/begin', threadId, message, at: new Date().toISOString() });
      await runStream(threadId, message, outputFormat, project ?? null, approvalMode);
    },
    [ensureThread, flushStagedUploads, notify, runStream],
  );

  /**
   * 队列出队：当前没有任务在跑时，取本会话最早的一条直接执行。
   * 用 ref 加锁，避免 effect 重复触发把同一条发两遍。
   */
  const drainingRef = useRef(false);
  const drainQueue = useCallback(async () => {
    if (drainingRef.current) return;
    const current = stateRef.current;
    if (current.queuePaused) return;
    if (selectRunBusy(current)) return;
    const next = current.queue.find((item) => item.threadId === current.threadId);
    if (!next) return;

    drainingRef.current = true;
    try {
      const threadId = current.threadId;
      if (!threadId) return;
      // 素材先落地：上传失败就跳过这条（否则任务会在缺素材的情况下跑出错误结果）
      const uploaded = await flushUploads(next.uploads, threadId);
      if (!uploaded) {
        dispatch({ type: 'queue/remove', id: next.id });
        notify('error', '队列任务的素材上传失败，已跳过该条');
        return;
      }
      dispatch({ type: 'queue/remove', id: next.id });
      dispatch({
        type: 'run/begin',
        threadId,
        message: next.text,
        at: new Date().toISOString(),
      });
      await runStream(
        threadId,
        next.text,
        next.output_format,
        next.project ?? null,
        next.approval_mode,
      );
    } finally {
      drainingRef.current = false;
    }
  }, [flushUploads, notify, runStream]);

  // 状态一空下来就看看队列里还有没有活：这就是「上一个任务完成后自动接着执行」
  useEffect(() => {
    void drainQueue();
  }, [drainQueue, state.status, state.queue, state.queuePaused, state.threadId]);

  /** 编辑排队任务：拿回输入框改，素材也一并还回去。 */
  const editQueued = useCallback((id: string) => {
    const item = stateRef.current.queue.find((entry) => entry.id === id);
    if (!item) return null;
    dispatch({ type: 'queue/remove', id });
    if (item.uploads.length > 0) dispatch({ type: 'queue/returnUploads', uploads: item.uploads });
    return item.text;
  }, []);

  /** 删除排队任务：已经传上去的素材顺手软删，免得它留在会话素材里。 */
  const removeQueued = useCallback(
    async (id: string) => {
      const item = stateRef.current.queue.find((entry) => entry.id === id);
      if (!item) return;
      dispatch({ type: 'queue/remove', id });
      for (const upload of item.uploads) {
        if (!upload.file_id) continue;
        try {
          await artifactsApi.deleteFile(upload.file_id);
        } catch {
          // 删不掉也不该拦住用户，素材最多留在会话里
        }
      }
      notify('info', '已从队列移除');
    },
    [notify],
  );

  /** 优先执行排队任务：提到队首，当前任务一结束就先跑它。 */
  const promoteQueued = useCallback(
    (id: string) => {
      const item = stateRef.current.queue.find((entry) => entry.id === id);
      if (!item) return;
      dispatch({ type: 'queue/promote', id });
      notify(
        'info',
        stateRef.current.status === 'streaming' || stateRef.current.status === 'waiting_approval'
          ? '已提到队首：当前任务结束后立刻执行这条'
          : '已解除暂停，马上接着执行这条',
      );
    },
    [notify],
  );

  const resumeQueue = useCallback(() => dispatch({ type: 'queue/resume' }), []);

  const stopRun = useCallback(() => {
    const runId = state.runId;
    abortRef.current?.abort();
    abortRef.current = null;
    dispatch({ type: 'run/stopped', at: new Date().toISOString() });
    // 用户按了停止就是想停下来：队列里有活也先歇着，别刚停就自己又跑起来
    if (stateRef.current.queue.length > 0) dispatch({ type: 'queue/pause' });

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

      const threadId = threadIdRef.current;
      dispatch({
        type: 'upload/start',
        item: {
          local_id: localId,
          filename: file.name,
          size: file.size,
          status: threadId ? 'uploading' : 'staged',
          progress: 0,
          error: null,
          file,
          ...(ext ? { ext } : {}),
        },
      });

      // 已有会话：立刻传（用户就在这个会话里，不必等提交）
      if (threadId) await performUpload(localId, file, threadId);
    },
    [notify, performUpload],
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

  /**
   * 移除素材：已经上传成功的要在服务端一起删掉（软删进回收站），
   * 否则只是清了本地列表，重进会话又会从 /threads/{id} 读回来。
   */
  const removeUpload = useCallback(
    async (localId: string) => {
      const upload = stateRef.current.uploads.find((item) => item.local_id === localId);
      if (!upload) return;
      if (upload.file_id) {
        try {
          await artifactsApi.deleteFile(upload.file_id);
        } catch (error) {
          notify('error', `移除素材失败：${errorMessage(error)}`);
          return;
        }
      }
      dispatch({ type: 'upload/remove', localId });
    },
    [notify],
  );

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

  /**
   * 停掉一个后台任务：先断本地流，再请后端取消（接口可能未上线，失败不打扰用户）。
   * 断流后 runStream 的 finally 会走「已不是后台任务」分支，不会再弹完成提示。
   */
  const stopBackgroundTask = useCallback(
    (key: string) => {
      const task = getBackgroundTask(key);
      streamCtrlsRef.current.get(key)?.abort();
      streamCtrlsRef.current.delete(key);
      detachedRef.current.delete(key);
      removeBackgroundTask(key);
      if (task?.runId && !isMockMode()) {
        void runsApi.cancelRun(task.runId).catch(() => undefined);
      }
      notify('info', `已停止后台任务：${task?.label ?? '任务'}`);
    },
    [notify],
  );

  const closeAudit = useCallback(() => dispatch({ type: 'audit/close' }), []);
  const dismissNotice = useCallback(() => dispatch({ type: 'notice', notice: null }), []);

  const pendingApproval = selectBlockingApproval(state);
  const runBusy = selectRunBusy(state);
  const isStreaming = selectIsStreaming(state);

  return {
    state,
    pendingApproval,
    runBusy,
    isStreaming,
    sendMessage,
    stopRun,
    stopBackgroundTask,
    retryRun,
    submitApproval,
    uploadFile,
    uploadFiles,
    removeUpload,
    editQueued,
    removeQueued,
    promoteQueued,
    resumeQueue,
    renameThread,
    toggleThreadPin,
    deleteThread,
    cleanupThreads,
    listAllThreadIds,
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
