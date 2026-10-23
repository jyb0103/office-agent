import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ApiError,
  endpointUnavailableMessage,
  errorMessage,
  isEndpointUnavailable,
} from '../../shared/lib/api';
import { formatCost, formatDateTime, formatNumber } from '../../shared/lib/format';
import {
  IconChevronLeft,
  IconChevronRight,
  IconRefresh,
  IconRotate,
  IconStop,
  IconTerminal,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import { Badge, Button, Card, CardEmpty, CardError, CardLoading } from '../../shared/ui/primitives';
import { sessionsApi } from '../sessions';
import { runsApi } from './api';
import { RunEventsDrawer } from './components/RunPanels';
import { StatTile } from './components/StatTile';
import { formatRunElapsed, runStatusLabel, runStatusTone, sumRuns } from './lib/run-view';
import type { RunEventView } from './components/RunPanels';
import type { RunOut, ThreadOut } from '../../shared/api/types';

const AUTO_REFRESH_MS = 5000;
const PAGE_SIZE = 10;

const STATUS_OPTIONS = [
  { value: '', label: '全部状态' },
  { value: 'running', label: '运行中' },
  { value: 'completed', label: '已完成' },
  { value: 'rejected', label: '已拒绝' },
  { value: 'failed', label: '失败' },
  { value: 'cancelled', label: '已取消' },
];

function statusOf(run: RunOut): string {
  return run.status || 'unknown';
}

/** 运行中心（B3）：跨会话运行列表、取消/重试、事件回放、状态自动刷新。 */
export function RunsPage() {
  const [threads, setThreads] = useState<ThreadOut[]>([]);
  const [runs, setRuns] = useState<RunOut[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [threadFilter, setThreadFilter] = useState('');
  const [keyword, setKeyword] = useState('');
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState<string | null>(null);
  const [drawer, setDrawer] = useState<{
    runId: string | null;
    loading: boolean;
    error: string | null;
    events: RunEventView[];
  }>({ runId: null, loading: false, error: null, events: [] });

  const threadTitle = useMemo(() => {
    const map = new Map(threads.map((thread) => [thread.thread_id, thread.title]));
    return (threadId: string) => map.get(threadId) ?? threadId;
  }, [threads]);

  const load = useCallback(
    async (options: { silent?: boolean } = {}) => {
      if (!options.silent) setLoading(true);
      setLoadError(null);
      try {
        const [threadResult, runResult] = await Promise.allSettled([
          sessionsApi.listThreads(),
          runsApi.listRuns({
            threadId: threadFilter || undefined,
            status: statusFilter || undefined,
            page,
            pageSize: PAGE_SIZE,
          }),
        ]);
        if (threadResult.status === 'fulfilled') setThreads(threadResult.value.data.threads);
        if (runResult.status === 'rejected') throw runResult.reason;
        setRuns(runResult.value.data.runs);
        setTotal(runResult.value.data.total);
      } catch (error) {
        setLoadError(errorMessage(error));
      } finally {
        setLoading(false);
      }
    },
    [page, statusFilter, threadFilter],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const hasRunning = useMemo(() => runs.some((run) => statusOf(run) === 'running'), [runs]);

  useEffect(() => {
    if (!hasRunning) return;
    const timer = window.setInterval(() => void load({ silent: true }), AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [hasRunning, load]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const filtered = useMemo(() => {
    const term = keyword.trim().toLowerCase();
    if (!term) return runs;
    return runs.filter((run) => {
      const haystack =
        `${run.run_id} ${threadTitle(run.thread_id)} ${run.model} ${run.provider}`.toLowerCase();
      return haystack.includes(term);
    });
  }, [keyword, runs, threadTitle]);

  const stats = useMemo(() => {
    const totals = sumRuns(runs);
    return {
      visible: runs.length,
      running: runs.filter((run) => statusOf(run) === 'running').length,
      completed: runs.filter((run) => statusOf(run) === 'completed').length,
      failed: runs.filter((run) => ['failed', 'rejected'].includes(statusOf(run))).length,
      tokens: totals.tokens,
      cost: totals.cost,
    };
  }, [runs]);

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const openReplay = useCallback(async (run: RunOut) => {
    setDrawer({ runId: run.run_id, loading: true, error: null, events: [] });
    try {
      const response = await runsApi.getRunEvents(run.run_id, 0);
      setDrawer({
        runId: run.run_id,
        loading: false,
        error: null,
        events: response.data.map((event) => ({
          seq: event.seq,
          event: event.event,
          created_at: event.created_at,
          data: event.data,
        })),
      });
    } catch (error) {
      setDrawer({ runId: run.run_id, loading: false, error: errorMessage(error), events: [] });
    }
  }, []);

  const cancel = async (run: RunOut) => {
    setBusy(run.run_id);
    try {
      const response = await runsApi.cancelRun(run.run_id);
      setNotice(
        response.data.cancelled
          ? `已取消运行 ${run.run_id}${response.data.idempotent ? '（幂等）' : ''}`
          : `运行 ${run.run_id} 已结束，无需取消（当前 ${response.data.status}）`,
      );
      await load({ silent: true });
    } catch (error) {
      if (
        error instanceof ApiError &&
        (isEndpointUnavailable(error) || error.code === 'ENDPOINT_UNAVAILABLE')
      ) {
        setNotice(endpointUnavailableMessage('取消运行'));
      } else {
        setNotice(`取消失败：${errorMessage(error)}`);
      }
    } finally {
      setBusy(null);
    }
  };

  const retry = async (run: RunOut) => {
    setBusy(run.run_id);
    setNotice(`正在发起重试：${run.run_id}…`);
    try {
      const response = await runsApi.retryRun(run.run_id);
      const newRunId = typeof response.data.run_id === 'string' ? response.data.run_id : undefined;
      setNotice(newRunId ? `已发起重试：${newRunId}` : `已发起重试：${run.run_id}`);
      await load({ silent: true });
    } catch (error) {
      if (
        error instanceof ApiError &&
        (isEndpointUnavailable(error) || error.code === 'ENDPOINT_UNAVAILABLE')
      ) {
        setNotice(endpointUnavailableMessage('重试运行'));
      } else {
        setNotice(`重试失败：${errorMessage(error)}`);
      }
    } finally {
      setBusy(null);
    }
  };

  return (
    <PageShell
      title="运行中心"
      description="跨会话查看运行状态、耗时、tokens 与成本；支持取消、重试与事件回放。"
      actions={
        <>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void load()}
            leading={<IconRefresh size={13} />}
            loading={loading}
          >
            刷新
          </Button>
          <Badge tone={hasRunning ? 'brand' : 'neutral'} dot={hasRunning}>
            {hasRunning ? '实时刷新中' : '无运行中任务'}
          </Badge>
        </>
      }
    >
      {notice ? (
        <div className="mb-3 rounded-control border border-brand-line bg-brand-soft px-3 py-2 text-caption text-brand-strong">
          {notice}
        </div>
      ) : null}

      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <StatTile label="当前页运行" value={formatNumber(stats.visible)} />
        <StatTile label="运行中" value={formatNumber(stats.running)} />
        <StatTile label="已完成" value={formatNumber(stats.completed)} />
        <StatTile label="失败/拒绝" value={formatNumber(stats.failed)} />
        <StatTile label="tokens" value={formatNumber(stats.tokens)} />
        <StatTile label="成本" value={formatCost(stats.cost)} />
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
          <select
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}
            aria-label="按状态筛选"
            className="h-8 rounded-control border border-line bg-surface px-2 text-caption text-ink"
          >
            {STATUS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <select
            value={threadFilter}
            onChange={(event) => {
              setThreadFilter(event.target.value);
              setPage(1);
            }}
            aria-label="按会话筛选"
            className="h-8 max-w-[220px] rounded-control border border-line bg-surface px-2 text-caption text-ink"
          >
            <option value="">全部会话</option>
            {threads.map((thread) => (
              <option key={thread.thread_id} value={thread.thread_id}>
                {thread.title}
              </option>
            ))}
          </select>
          <input
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            placeholder="搜索 run_id / 会话 / 模型（当前页）"
            aria-label="搜索运行"
            className="h-8 min-w-[180px] flex-1 rounded-control border border-line bg-surface px-2 text-caption text-ink placeholder:text-faint"
          />
          <span className="ml-auto text-caption text-faint">
            共 {total} 条 · 第 {page}/{pageCount} 页
          </span>
        </div>

        {loading ? (
          <CardLoading label="正在加载运行列表…" rows={4} />
        ) : loadError ? (
          <CardError message={loadError} onRetry={() => void load()} />
        ) : filtered.length === 0 ? (
          <CardEmpty label="没有匹配的运行" hint="先在工作台发起一次任务，或调整筛选条件" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-left text-caption">
              <thead className="bg-surface-soft text-faint">
                <tr>
                  <th className="px-3 py-2 font-medium">运行 / 会话</th>
                  <th className="px-3 py-2 font-medium">状态</th>
                  <th className="px-3 py-2 font-medium">模式</th>
                  <th className="px-3 py-2 font-medium">耗时</th>
                  <th className="px-3 py-2 font-medium">tokens</th>
                  <th className="px-3 py-2 font-medium">成本</th>
                  <th className="px-3 py-2 font-medium">开始时间</th>
                  <th className="px-3 py-2 text-right font-medium">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {filtered.map((run) => {
                  const status = statusOf(run);
                  return (
                    <tr key={run.run_id} className="hover:bg-surface-soft">
                      <td className="px-3 py-2">
                        <div className="font-mono text-mini text-ink">{run.run_id}</div>
                        <div className="max-w-[240px] truncate text-caption text-faint">
                          {threadTitle(run.thread_id)}
                        </div>
                      </td>
                      <td className="px-3 py-2">
                        <Badge tone={runStatusTone(status)} dot={status === 'running'}>
                          {runStatusLabel(status)}
                        </Badge>
                        {run.error_code ? (
                          <div className="mt-0.5 font-mono text-caption text-danger">
                            {run.error_code}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-3 py-2">
                        <div className="text-mini text-ink-soft">{run.mode || '—'}</div>
                        <div className="text-caption text-faint">
                          {run.provider}/{run.model}
                        </div>
                      </td>
                      <td className="px-3 py-2 text-ink-soft">{formatRunElapsed(run)}</td>
                      <td className="px-3 py-2 text-ink-soft">{formatNumber(run.tokens)}</td>
                      <td className="px-3 py-2 text-ink-soft">{formatCost(run.cost_cny)}</td>
                      <td className="px-3 py-2 text-ink-soft">{formatDateTime(run.started_at)}</td>
                      <td className="px-3 py-2">
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => void openReplay(run)}
                            leading={<IconTerminal size={12} />}
                          >
                            回放
                          </Button>
                          {status === 'running' ? (
                            <Button
                              variant="danger"
                              size="sm"
                              onClick={() => void cancel(run)}
                              loading={busy === run.run_id}
                              leading={<IconStop size={12} />}
                            >
                              取消
                            </Button>
                          ) : null}
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => void retry(run)}
                            loading={busy === run.run_id}
                            leading={<IconRotate size={12} />}
                          >
                            重试
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {pageCount > 1 ? (
          <div className="flex items-center justify-between border-t border-line px-4 py-2 text-caption text-faint">
            <Button
              variant="ghost"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
              leading={<IconChevronLeft size={12} />}
            >
              上一页
            </Button>
            <span>
              第 {page}/{pageCount} 页 · 共 {total} 条
            </span>
            <Button
              variant="ghost"
              size="sm"
              disabled={page >= pageCount}
              onClick={() => setPage((value) => Math.min(pageCount, value + 1))}
              trailing={<IconChevronRight size={12} />}
            >
              下一页
            </Button>
          </div>
        ) : null}
      </Card>

      <div className="mt-3 flex flex-wrap items-center gap-3 text-caption text-faint">
        <span>运行列表按开始时间倒序；运行中任务每 5s 自动刷新。</span>
        <span>· 取消/重试调用 /api/v1/runs/{'{id}'}/cancel|retry；接口异常会降级提示。</span>
      </div>

      <RunEventsDrawer
        open={drawer.runId !== null}
        runId={drawer.runId}
        loading={drawer.loading}
        error={drawer.error}
        events={drawer.events}
        onClose={() => setDrawer({ runId: null, loading: false, error: null, events: [] })}
        onRetry={() => {
          const target = runs.find((run) => run.run_id === drawer.runId);
          if (target) void openReplay(target);
        }}
      />
    </PageShell>
  );
}
