import { useCallback, useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { formatCost, formatDateTime, formatDuration, formatNumber } from '../../shared/lib/format';
import { IconDownload, IconExport, IconRefresh } from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Badge,
  Button,
  Card,
  CardEmpty,
  CardError,
  CardLoading,
  SectionLabel,
} from '../../shared/ui/primitives';
import { sessionsApi } from '../sessions';
import { auditApi } from './api';
import type { AuditOut, ThreadOut, UsageOut } from '../../shared/api/types';

function downloadFile(filename: string, content: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function toCsv(rows: Array<Record<string, string | number>>): string {
  if (rows.length === 0) return '';
  const headers = Object.keys(rows[0] ?? {});
  const escape = (value: string | number): string => `"${String(value).replaceAll('"', '""')}"`;
  return [
    headers.join(','),
    ...rows.map((row) => headers.map((header) => escape(row[header] ?? '')).join(',')),
  ].join('\n');
}

function statusTone(status: string): 'ok' | 'warn' | 'danger' | 'neutral' {
  if (status === 'completed') return 'ok';
  if (status === 'rejected') return 'warn';
  if (status === 'failed') return 'danger';
  return 'neutral';
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    completed: '已完成',
    rejected: '已拒绝',
    failed: '失败',
    running: '运行中',
  };
  return map[status] ?? status;
}

/** 审计与用量（B3）：按日/会话聚合、JSON/CSV 导出。 */
export function AuditPage() {
  const [threads, setThreads] = useState<ThreadOut[]>([]);
  const [threadId, setThreadId] = useState('');
  const [limit, setLimit] = useState(50);
  const [range, setRange] = useState('7d');
  const [usage, setUsage] = useState<UsageOut | null>(null);
  const [audit, setAudit] = useState<AuditOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    void sessionsApi
      .listThreads()
      .then((response) => setThreads(response.data.threads))
      .catch(() => setThreads([]));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const usageResponse = await auditApi.getUsageSummary({
        threadId: threadId || undefined,
        limit,
        range,
      });
      setUsage(usageResponse.data);
      if (threadId) {
        const auditResponse = await auditApi.getAudit(threadId);
        setAudit(auditResponse.data);
      } else {
        setAudit(null);
      }
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [limit, range, threadId]);

  useEffect(() => {
    void load();
  }, [load]);

  const threadLabel = useMemo(() => {
    if (!threadId) return '全部会话';
    return threads.find((thread) => thread.thread_id === threadId)?.title ?? threadId;
  }, [threadId, threads]);

  /** 导出走后端 /audit/export（CSV 带 BOM，JSON 结构化），失败再回退到前端生成。 */
  const downloadExport = async (format: 'json' | 'csv') => {
    const url = auditApi.exportUrl(format, threadId || undefined);
    try {
      const response = await fetch(url, { cache: 'no-store' });
      if (!response.ok) {
        throw new Error(`导出接口 HTTP ${response.status}`);
      }
      const contentType = response.headers.get('content-type') ?? '';
      if (contentType.includes('application/json')) {
        const payload = (await response.json()) as {
          error?: { message?: string };
        };
        throw new Error(payload.error?.message ?? '导出失败');
      }
      const blob = await response.blob();
      const anchor = document.createElement('a');
      anchor.href = URL.createObjectURL(blob);
      anchor.download = `audit-${threadId || 'all'}-${Date.now()}.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(anchor.href);
      setNotice(`已由后端导出 ${format.toUpperCase()}`);
    } catch {
      // 回退：前端生成
      if (format === 'json') {
        const payload = {
          generated_at: new Date().toISOString(),
          scope: threadId || 'all',
          thread_title: threadLabel,
          usage,
          audit,
        };
        downloadFile(
          `audit-${threadId || 'all'}-${Date.now()}.json`,
          JSON.stringify(payload, null, 2),
          'application/json',
        );
      } else {
        const runs = audit?.runs ?? [];
        const rows = runs.map((run) => ({
          run_id: run.run_id,
          status: run.status,
          mode: run.mode,
          provider: run.provider,
          model: run.model,
          tokens: run.tokens,
          cost_cny: run.cost_cny,
          elapsed_ms: run.elapsed_ms,
          started_at: run.started_at,
          finished_at: run.finished_at ?? '',
          error_code: run.error_code ?? '',
        }));
        if (rows.length === 0) {
          setNotice('导出接口不可用，且当前范围无运行明细可回退导出');
          return;
        }
        downloadFile(`audit-${threadId}-${Date.now()}.csv`, toCsv(rows), 'text/csv;charset=utf-8');
      }
      setNotice('导出接口不可用，已回退到前端导出');
    }
  };

  const exportJson = () => void downloadExport('json');
  const exportCsv = () => void downloadExport('csv');

  const byStatus = usage ? Object.entries(usage.by_status) : [];
  const approvals = audit?.approvals ?? [];
  const artifacts = audit?.artifacts ?? [];

  return (
    <PageShell
      title="审计用量"
      description="运行审计与用量聚合：按日/会话查看 tokens、成本、耗时与审批记录；支持 JSON/CSV 导出。"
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
          <Button
            variant="secondary"
            size="sm"
            onClick={exportJson}
            leading={<IconExport size={13} />}
          >
            导出 JSON
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={exportCsv}
            leading={<IconDownload size={13} />}
          >
            导出 CSV
          </Button>
        </>
      }
    >
      {notice ? (
        <div className="mb-3 rounded-control border border-brand-line bg-brand-soft px-3 py-2 text-caption text-brand-strong">
          {notice}
        </div>
      ) : null}

      <Card className="mb-4">
        <div className="flex flex-wrap items-center gap-2 px-4 py-2.5">
          <label className="flex items-center gap-1.5 text-caption text-muted">
            会话
            <select
              value={threadId}
              onChange={(event) => setThreadId(event.target.value)}
              aria-label="选择会话"
              className="h-8 max-w-[260px] rounded-control border border-line bg-surface px-2 text-caption text-ink"
            >
              <option value="">全部会话</option>
              {threads.map((thread) => (
                <option key={thread.thread_id} value={thread.thread_id}>
                  {thread.title}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5 text-caption text-muted">
            最近
            <select
              value={limit}
              onChange={(event) => setLimit(Number(event.target.value))}
              aria-label="统计条数"
              className="h-8 rounded-control border border-line bg-surface px-2 text-caption text-ink"
            >
              {[20, 50, 100, 200].map((value) => (
                <option key={value} value={value}>
                  {value} 条
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5 text-caption text-muted">
            范围
            <select
              value={range}
              onChange={(event) => setRange(event.target.value)}
              aria-label="统计范围"
              className="h-8 rounded-control border border-line bg-surface px-2 text-caption text-ink"
            >
              <option value="7d">近 7 天</option>
              <option value="30d">近 30 天</option>
              <option value="all">全部</option>
            </select>
          </label>
          <span className="ml-auto text-caption text-faint">
            当前范围：{threadLabel}
            {threadId ? '' : '（全局用量；运行明细需选择具体会话）'}
          </span>
        </div>
      </Card>

      {loading ? (
        <Card>
          <CardLoading label="正在汇总审计与用量…" rows={4} />
        </Card>
      ) : loadError ? (
        <Card>
          <CardError message={loadError} onRetry={() => void load()} />
        </Card>
      ) : !usage ? null : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: '运行数', value: formatNumber(usage.runs) },
              { label: 'tokens', value: formatNumber(usage.tokens) },
              { label: '成本', value: formatCost(usage.cost_cny) },
              { label: '总耗时', value: formatDuration(usage.elapsed_ms) },
              { label: '平均耗时', value: formatDuration(usage.avg_elapsed_ms) },
              {
                label: '成功率',
                value:
                  usage.runs > 0
                    ? `${Math.round(((usage.by_status.completed ?? 0) / usage.runs) * 100)}%`
                    : '—',
              },
            ].map((item) => (
              <div
                key={item.label}
                className="rounded-control border border-line bg-surface px-3 py-2"
              >
                <div className="text-caption text-faint">{item.label}</div>
                <div className="mt-0.5 text-regular font-semibold text-ink">{item.value}</div>
              </div>
            ))}
          </div>

          {byStatus.length > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              <SectionLabel>状态分布</SectionLabel>
              {byStatus.map(([status, count]) => (
                <Badge key={status} tone={statusTone(status)}>
                  {statusLabel(status)} {count}
                </Badge>
              ))}
            </div>
          ) : null}

          <Card>
            <div className="border-b border-line px-4 py-2.5 text-regular font-semibold text-ink">
              按日聚合
            </div>
            {usage.by_day.length === 0 ? (
              <CardEmpty label="没有用量数据" hint="完成一次运行后这里会按日汇总" />
            ) : (
              <table className="w-full text-left text-caption">
                <thead className="bg-surface-soft text-faint">
                  <tr>
                    <th className="px-4 py-2 font-medium">日期</th>
                    <th className="px-4 py-2 font-medium">运行数</th>
                    <th className="px-4 py-2 font-medium">tokens</th>
                    <th className="px-4 py-2 font-medium">成本</th>
                    <th className="px-4 py-2 font-medium">耗时</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {usage.by_day.map((day) => (
                    <tr key={day.date}>
                      <td className="px-4 py-2 text-ink-soft">{day.date}</td>
                      <td className="px-4 py-2 text-ink-soft">{day.runs}</td>
                      <td className="px-4 py-2 text-ink-soft">{formatNumber(day.tokens)}</td>
                      <td className="px-4 py-2 text-ink-soft">{formatCost(day.cost_cny)}</td>
                      <td className="px-4 py-2 text-ink-soft">{formatDuration(day.elapsed_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>

          {threadId ? (
            <>
              <Card>
                <div className="border-b border-line px-4 py-2.5 text-regular font-semibold text-ink">
                  运行审计
                  <span className="ml-2 text-caption font-normal text-faint">
                    {audit?.runs.length ?? 0} 条
                  </span>
                </div>
                {!audit || audit.runs.length === 0 ? (
                  <CardEmpty label="该会话还没有运行记录" />
                ) : (
                  <table className="w-full min-w-[720px] text-left text-caption">
                    <thead className="bg-surface-soft text-faint">
                      <tr>
                        <th className="px-3 py-2 font-medium">运行</th>
                        <th className="px-3 py-2 font-medium">状态</th>
                        <th className="px-3 py-2 font-medium">模型</th>
                        <th className="px-3 py-2 font-medium">tokens</th>
                        <th className="px-3 py-2 font-medium">成本</th>
                        <th className="px-3 py-2 font-medium">耗时</th>
                        <th className="px-3 py-2 font-medium">审批/产物</th>
                        <th className="px-3 py-2 font-medium">开始时间</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {audit.runs.map((run) => (
                        <tr key={run.run_id} className="hover:bg-surface-soft">
                          <td className="px-3 py-2 font-mono text-mini text-ink">{run.run_id}</td>
                          <td className="px-3 py-2">
                            <Badge tone={statusTone(run.status)}>{statusLabel(run.status)}</Badge>
                          </td>
                          <td className="px-3 py-2 text-ink-soft">
                            {run.provider}/{run.model}
                          </td>
                          <td className="px-3 py-2 text-ink-soft">{formatNumber(run.tokens)}</td>
                          <td className="px-3 py-2 text-ink-soft">{formatCost(run.cost_cny)}</td>
                          <td className="px-3 py-2 text-ink-soft">
                            {formatDuration(run.elapsed_ms)}
                          </td>
                          <td className="px-3 py-2 text-ink-soft">
                            {(run.approvals ?? []).length} / {(run.artifacts ?? []).length}
                          </td>
                          <td className="px-3 py-2 text-ink-soft">
                            {formatDateTime(run.started_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>

              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <div className="border-b border-line px-4 py-2.5 text-regular font-semibold text-ink">
                    审批记录
                  </div>
                  {approvals.length === 0 ? (
                    <CardEmpty label="没有审批记录" />
                  ) : (
                    <ul className="divide-y divide-line">
                      {approvals.map((approval) => (
                        <li
                          key={approval.approval_id}
                          className="flex items-center gap-2 px-4 py-2 text-caption"
                        >
                          <span className="font-mono text-ink-soft">{approval.tool}</span>
                          <Badge
                            tone={
                              approval.decision === 'approved'
                                ? 'ok'
                                : approval.decision === 'rejected'
                                  ? 'danger'
                                  : 'warn'
                            }
                          >
                            {approval.decision === 'approved'
                              ? '已批准'
                              : approval.decision === 'rejected'
                                ? '已拒绝'
                                : '待决定'}
                          </Badge>
                          <span className="ml-auto text-faint">
                            {approval.decided_at ? formatDateTime(approval.decided_at) : '—'}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>

                <Card>
                  <div className="border-b border-line px-4 py-2.5 text-regular font-semibold text-ink">
                    产物清单
                  </div>
                  {artifacts.length === 0 ? (
                    <CardEmpty label="没有产物" />
                  ) : (
                    <ul className="divide-y divide-line">
                      {artifacts.map((artifact) => (
                        <li
                          key={artifact.artifact_id}
                          className="flex items-center gap-2 px-4 py-2 text-caption"
                        >
                          <Badge tone="neutral">{artifact.type}</Badge>
                          <span className="min-w-0 flex-1 truncate text-ink-soft">
                            {artifact.filename}
                          </span>
                          <a
                            href={artifact.download_url}
                            download={artifact.filename}
                            className="text-brand-strong hover:underline"
                          >
                            下载
                          </a>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
              </div>
            </>
          ) : (
            <div className="rounded-control border border-dashed border-line px-4 py-4 text-center text-mini text-muted">
              选择具体会话后，可查看该会话的运行明细、审批与产物，并导出 CSV。
            </div>
          )}
        </div>
      )}
    </PageShell>
  );
}
