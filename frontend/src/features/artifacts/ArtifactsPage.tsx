import { useCallback, useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { formatBytes, formatDateTime } from '../../shared/lib/format';
import {
  IconDownload,
  IconExternal,
  IconRefresh,
  IconTrash,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Badge,
  Button,
  Card,
  CardEmpty,
  CardError,
  CardLoading,
} from '../../shared/ui/primitives';
import { sessionsApi } from '../sessions';
import {
  ARTIFACT_TYPES,
  ARTIFACT_TYPE_LABELS,
  artifactTypeTone,
  artifactsApi,
} from './api';
import type { ArtifactListQuery } from './api';
import type { ArtifactOut } from '../../shared/api/types';
import type { ThreadOut } from '../../shared/api/types';

/** 产物中心：列表/筛选/限量分页（下拉选页）、下载、预览、软删。 */
export function ArtifactsPage() {
  const [threads, setThreads] = useState<ThreadOut[]>([]);
  const [threadId, setThreadId] = useState('');
  const [type, setType] = useState('');
  const [page, setPage] = useState(1);
  // 每页限量：页面不无限拉长，超出部分经下拉选页浏览
  const pageSize = 12;

  const [artifacts, setArtifacts] = useState<ArtifactOut[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    void sessionsApi
      .listThreads()
      .then((response) => setThreads(response.data.threads))
      .catch(() => setThreads([]));
  }, []);

  const query = useMemo<ArtifactListQuery>(
    () => ({
      threadId: threadId || undefined,
      type: type || undefined,
      page,
      pageSize,
    }),
    [page, pageSize, threadId, type],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const response = await artifactsApi.listArtifacts(query);
      setArtifacts(response.data.artifacts);
      setTotal(response.data.total);
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    void load();
  }, [load]);

  // 删除/筛选后当前页可能越界：收敛到最后一页
  useEffect(() => {
    if (total > 0 && page > Math.max(1, Math.ceil(total / pageSize))) {
      setPage(Math.max(1, Math.ceil(total / pageSize)));
    }
  }, [page, pageSize, total]);

  const remove = async (artifact: ArtifactOut) => {
    if (!window.confirm(`确定删除「${artifact.filename}」？文件将移入回收站，可手动恢复。`)) {
      return;
    }
    setBusyId(artifact.artifact_id);
    try {
      await artifactsApi.deleteArtifact(artifact.artifact_id);
      setNotice(`已删除 ${artifact.filename}`);
      await load();
    } catch (error) {
      setNotice(`删除失败：${errorMessage(error)}`);
    } finally {
      setBusyId(null);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <PageShell
      title="产物中心"
      description="Agent 生成的所有产物（DOCX/XLSX/PDF 等）：查看元数据、预览、下载与软删。"
      actions={
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void load()}
          leading={<IconRefresh size={13} />}
          loading={loading}
        >
          刷新
        </Button>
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
              onChange={(event) => {
                setThreadId(event.target.value);
                setPage(1);
              }}
              aria-label="按会话筛选"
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
            类型
            <select
              value={type}
              onChange={(event) => {
                setType(event.target.value);
                setPage(1);
              }}
              aria-label="按类型筛选"
              className="h-8 rounded-control border border-line bg-surface px-2 text-caption text-ink"
            >
              <option value="">全部类型</option>
              {ARTIFACT_TYPES.map((value) => (
                <option key={value} value={value}>
                  {ARTIFACT_TYPE_LABELS[value] ?? value}
                </option>
              ))}
            </select>
          </label>
          <span className="ml-auto text-caption text-faint">共 {total} 个产物</span>
        </div>
      </Card>

      {loading ? (
        <Card>
          <CardLoading label="正在加载产物…" rows={4} />
        </Card>
      ) : loadError ? (
        <Card>
          <CardError message={loadError} onRetry={() => void load()} />
        </Card>
      ) : artifacts.length === 0 ? (
        <Card>
          <CardEmpty
            label="还没有产物"
            hint="在工作台完成一次运行后，生成的文档会出现在这里"
          />
        </Card>
      ) : (
        <>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {artifacts.map((artifact) => (
              <Card key={artifact.artifact_id} className="p-3">
                <div className="flex items-start gap-2">
                  <Badge tone={artifactTypeTone(artifact.type)}>
                    {ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type}
                  </Badge>
                  <span className="ml-auto shrink-0 text-caption text-faint">
                    {formatBytes(artifact.size)}
                  </span>
                </div>
                <div
                  className="mt-2 text-regular font-medium text-ink break-all"
                  title={artifact.filename}
                >
                  {artifact.filename}
                </div>
                <div className="mt-1 text-caption text-faint">
                  创建于 {formatDateTime(artifact.created_at)}
                </div>
                <div className="mt-0.5 text-caption text-faint">
                  会话 {artifact.thread_id || '—'}
                  {artifact.run_id ? ` · 运行 ${artifact.run_id}` : ''}
                </div>
                <div className="mt-2.5 flex items-center gap-1.5">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      window.open(artifactsApi.artifactDownloadUrl(artifact.artifact_id), '_blank')
                    }
                    leading={<IconDownload size={13} />}
                  >
                    下载
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      window.open(
                        artifactsApi.artifactPreviewUrl(artifact.artifact_id),
                        '_blank',
                        'noopener',
                      )
                    }
                    leading={<IconExternal size={13} />}
                  >
                    预览
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="ml-auto text-danger"
                    loading={busyId === artifact.artifact_id}
                    onClick={() => void remove(artifact)}
                    leading={<IconTrash size={13} />}
                  >
                    删除
                  </Button>
                </div>
              </Card>
            ))}
          </div>

          {totalPages > 1 ? (
            <div className="mt-3 flex flex-wrap items-center justify-end gap-2 text-caption text-muted">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((value) => Math.max(1, value - 1))}
              >
                上一页
              </Button>
              <label className="flex items-center gap-1.5">
                <span className="text-faint">跳转</span>
                <select
                  value={page}
                  onChange={(event) => setPage(Number(event.target.value))}
                  aria-label="选择页码"
                  className="h-8 rounded-control border border-line bg-surface px-2 text-caption text-ink"
                >
                  {Array.from({ length: totalPages }, (_, index) => index + 1).map((value) => (
                    <option key={value} value={value}>
                      第 {value} / {totalPages} 页
                    </option>
                  ))}
                </select>
              </label>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((value) => Math.min(totalPages, value + 1))}
              >
                下一页
              </Button>
            </div>
          ) : null}
        </>
      )}
    </PageShell>
  );
}
