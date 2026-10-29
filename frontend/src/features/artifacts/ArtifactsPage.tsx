import { useCallback, useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { saveRemoteFile } from '../../shared/lib/download';
import { formatBytes, formatDateTime } from '../../shared/lib/format';
import {
  IconDownload,
  IconExternal,
  IconRefresh,
  IconRotate,
  IconTrash,
} from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import { Badge, Button, Card, CardEmpty, CardError, CardLoading } from '../../shared/ui/primitives';
import { Select } from '../../shared/ui/Select';
import { ARTIFACT_TYPES, ARTIFACT_TYPE_LABELS, artifactTypeTone, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactListQuery, TrashItem } from './api';
import type { PreviewTarget } from './components/ArtifactPreviewModal';
import type { ArtifactOut } from '../../shared/api/types';

type ViewKey = 'active' | 'trash';

/**
 * 产物中心：列表 / 类型筛选 / 分页 / 预览 / 下载 / 移入回收站。
 * 回收站里可以恢复误删的文件，也可以彻底删除（不可恢复）。
 */
export function ArtifactsPage() {
  const [view, setView] = useState<ViewKey>('active');
  const [type, setType] = useState('');
  const [page, setPage] = useState(1);
  // 每页限量：页面不无限拉长，超出部分经下拉选页浏览
  const pageSize = 12;

  const [artifacts, setArtifacts] = useState<ArtifactOut[]>([]);
  const [total, setTotal] = useState(0);
  const [trash, setTrash] = useState<TrashItem[]>([]);
  const [trashTotal, setTrashTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  // 选择集只覆盖「当前页」：翻页/换筛选自动清空，避免删掉看不见的项
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const [batchBusy, setBatchBusy] = useState(false);
  const [preview, setPreview] = useState<PreviewTarget | null>(null);

  const clearSelection = useCallback(() => setSelected(new Set()), []);

  const toggleOne = useCallback((artifactId: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(artifactId)) next.delete(artifactId);
      else next.add(artifactId);
      return next;
    });
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  /** 下载：同一份文件点几次都要能落盘，所以每次都重新取 blob 再存（见 shared/lib/download）。 */
  const downloadArtifact = useCallback(async (artifactId: string, filename: string) => {
    try {
      await saveRemoteFile(artifactsApi.artifactDownloadUrl(artifactId), filename);
      setNotice(`已开始下载《${filename}》`);
    } catch (error) {
      setNotice(`下载失败：${errorMessage(error)}`);
    }
  }, []);

  const query = useMemo<ArtifactListQuery>(
    () => ({ type: type || undefined, page, pageSize }),
    [page, pageSize, type],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      // 回收站数量只是辅助信息：它读失败也不该让整个列表报错
      const [response, trashResult] = await Promise.all([
        artifactsApi.listArtifacts(query),
        Promise.resolve()
          .then(() => artifactsApi.listTrash(1, 100))
          .catch(() => null),
      ]);
      setArtifacts(response.data.artifacts);
      setTotal(response.data.total);
      setTrash(trashResult?.data.artifacts ?? []);
      setTrashTotal(trashResult?.data.total ?? 0);
      // 列表变化后剔除已不存在的选中项，避免计数虚高
      const live = new Set(response.data.artifacts.map((item) => item.artifact_id));
      setSelected((prev) => {
        if (prev.size === 0) return prev;
        const next = new Set([...prev].filter((id) => live.has(id)));
        return next.size === prev.size ? prev : next;
      });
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

  const activeTrashCount = trashTotal;
  const activeCount = view === 'trash' ? activeTrashCount : total;

  const selectedIds = useMemo(() => {
    // 选择集覆盖当前视图（全部产物 / 回收站）；只算当前页可见的条目，避免删掉看不见的项
    const visible =
      view === 'trash'
        ? trash.map((item) => item.artifact_id)
        : artifacts.map((item) => item.artifact_id);
    return visible.filter((id) => selected.has(id));
  }, [artifacts, selected, trash, view]);
  const currentIds =
    view === 'trash'
      ? trash.map((item) => item.artifact_id)
      : artifacts.map((item) => item.artifact_id);
  const allSelected = currentIds.length > 0 && selectedIds.length === currentIds.length;
  const partlySelected = selectedIds.length > 0 && !allSelected;

  const toggleAll = () => {
    setSelected(allSelected ? new Set() : new Set(currentIds));
  };

  const removeSelected = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`把选中的 ${selectedIds.length} 个产物移入回收站？之后可以恢复。`)) return;
    setBatchBusy(true);
    try {
      const response = await artifactsApi.deleteArtifacts(selectedIds);
      const { deleted, failed } = response.data;
      if (failed.length === 0) {
        setNotice(`已移入回收站 ${deleted} 个产物`);
      } else {
        setNotice(
          `已删除 ${deleted} 个，${failed.length} 个失败：${failed[0]?.message || '未知原因'}`,
        );
      }
      clearSelection();
      await load();
    } catch (error) {
      setNotice(`批量删除失败：${errorMessage(error)}`);
    } finally {
      setBatchBusy(false);
    }
  };

  /** 回收站批量恢复：逐个调恢复接口，失败只报数，不中断其它条目。 */
  const restoreSelected = async () => {
    if (selectedIds.length === 0) return;
    setBatchBusy(true);
    try {
      const results = await Promise.allSettled(
        selectedIds.map((id) => artifactsApi.restoreArtifact(id)),
      );
      const failed = results.filter((result) => result.status === 'rejected').length;
      setNotice(
        failed === 0
          ? `已恢复 ${selectedIds.length} 个产物`
          : `已恢复 ${selectedIds.length - failed} 个，${failed} 个失败`,
      );
      clearSelection();
      await load();
    } finally {
      setBatchBusy(false);
    }
  };

  /** 回收站批量彻底删除（不可恢复，二次确认）。 */
  const purgeSelected = async () => {
    if (selectedIds.length === 0) return;
    if (!window.confirm(`彻底删除选中的 ${selectedIds.length} 个产物？删除后无法恢复。`)) return;
    setBatchBusy(true);
    try {
      const results = await Promise.allSettled(
        selectedIds.map((id) => artifactsApi.purgeArtifact(id)),
      );
      const failed = results.filter((result) => result.status === 'rejected').length;
      setNotice(
        failed === 0
          ? `已彻底删除 ${selectedIds.length} 个产物`
          : `已删除 ${selectedIds.length - failed} 个，${failed} 个失败`,
      );
      clearSelection();
      await load();
    } finally {
      setBatchBusy(false);
    }
  };

  const restore = async (item: TrashItem) => {
    setBusyId(item.artifact_id);
    try {
      await artifactsApi.restoreArtifact(item.artifact_id);
      setNotice(`已恢复：${item.filename}`);
      await load();
    } catch (error) {
      setNotice(`恢复失败：${errorMessage(error)}`);
    } finally {
      setBusyId(null);
    }
  };

  const purge = async (item: TrashItem) => {
    if (!window.confirm(`彻底删除「${item.filename}」？删除后无法恢复。`)) return;
    setBusyId(item.artifact_id);
    try {
      await artifactsApi.purgeArtifact(item.artifact_id);
      setNotice(`已彻底删除：${item.filename}`);
      await load();
    } catch (error) {
      setNotice(`彻底删除失败：${errorMessage(error)}`);
    } finally {
      setBusyId(null);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const viewTabs: { key: ViewKey; label: string; count: number }[] = [
    { key: 'active', label: '全部产物', count: total },
    { key: 'trash', label: '回收站', count: activeTrashCount },
  ];

  return (
    <PageShell
      title="产物中心"
      description="Agent 生成的所有产物：可以预览、下载、用系统程序（WPS / Office）打开，误删了也能从回收站恢复。"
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

      <Card className="mb-5">
        <div className="flex flex-wrap items-center gap-2 px-4 py-2.5">
          {/* 视图切换：全部产物 / 回收站（回收站带条数） */}
          <div className="flex items-center gap-1 rounded-full border border-line bg-surface-sunken p-0.5">
            {viewTabs.map((tab) => {
              const active = view === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setView(tab.key)}
                  aria-pressed={active}
                  className={`inline-flex h-7 items-center gap-1 rounded-full px-3 text-caption transition-colors ${
                    active
                      ? 'bg-surface font-medium text-ink shadow-card'
                      : 'text-muted hover:bg-surface-hover hover:text-ink'
                  }`}
                >
                  {tab.label}
                  {tab.count > 0 ? <span className="text-faint">{tab.count}</span> : null}
                </button>
              );
            })}
          </div>

          {view === 'active' ? (
            <div className="ml-1 flex items-center gap-2 border-l border-line pl-3 text-caption text-muted">
              <span className="shrink-0">类型</span>
              <Select
                value={type}
                options={[
                  { value: '', label: '全部类型' },
                  ...ARTIFACT_TYPES.map((value) => ({
                    value,
                    label: ARTIFACT_TYPE_LABELS[value] ?? value,
                  })),
                ]}
                onChange={(next) => {
                  setType(next);
                  setPage(1);
                  clearSelection();
                }}
                ariaLabel="按类型筛选"
                className="w-[9.5rem]"
                minWidth={150}
              />
            </div>
          ) : (
            <span className="text-caption text-faint">删除的产物会在这里保留，随时可以恢复</span>
          )}

          <div className="ml-auto flex flex-wrap items-center gap-2">
            {currentIds.length > 0 ? (
              <label className="flex cursor-pointer select-none items-center gap-1.5 text-caption text-muted">
                <input
                  type="checkbox"
                  checked={allSelected}
                  ref={(el) => {
                    if (el) el.indeterminate = partlySelected;
                  }}
                  onChange={toggleAll}
                  aria-label="全选本页"
                  className="h-3.5 w-3.5 cursor-pointer accent-brand"
                />
                全选本页
              </label>
            ) : null}
            {selectedIds.length > 0 ? (
              <>
                <span className="text-caption font-medium text-brand-strong">
                  已选 {selectedIds.length} 项
                </span>
                {view === 'active' ? (
                  <Button
                    variant="danger"
                    size="sm"
                    loading={batchBusy}
                    onClick={() => void removeSelected()}
                    leading={<IconTrash size={13} />}
                  >
                    删除选中
                  </Button>
                ) : (
                  <>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={batchBusy}
                      onClick={() => void restoreSelected()}
                      leading={<IconRotate size={13} />}
                    >
                      恢复选中
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      loading={batchBusy}
                      onClick={() => void purgeSelected()}
                      leading={<IconTrash size={13} />}
                    >
                      彻底删除
                    </Button>
                  </>
                )}
                <Button variant="ghost" size="sm" disabled={batchBusy} onClick={clearSelection}>
                  取消
                </Button>
              </>
            ) : null}
            <span className="text-caption text-faint">共 {activeCount} 个</span>
          </div>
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
      ) : view === 'trash' ? (
        trash.length === 0 ? (
          <Card>
            <CardEmpty label="回收站是空的" hint="删除产物后会先放进这里，确认不需要再彻底删除" />
          </Card>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {trash.map((item) => {
              const isSelected = selected.has(item.artifact_id);
              return (
                <Card
                  key={item.artifact_id}
                  className={`card-lift p-3.5 ${isSelected ? 'ring-1 ring-brand-line' : ''}`}
                >
                  <div className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => toggleOne(item.artifact_id)}
                      aria-label={`选择 ${item.filename}`}
                      className="mt-[3px] h-4 w-4 shrink-0 cursor-pointer accent-brand"
                    />
                    <Badge tone={artifactTypeTone(item.type)}>
                      {ARTIFACT_TYPE_LABELS[item.type] ?? item.type}
                    </Badge>
                    <span className="ml-auto shrink-0 text-caption text-faint">
                      {formatBytes(item.size)}
                    </span>
                  </div>
                  <div className="mt-2 text-regular font-medium text-ink break-all">
                    {item.filename}
                  </div>
                  <div className="mt-1 text-caption text-faint">
                    删除于 {item.deleted_at ? formatDateTime(item.deleted_at) : '未知时间'}
                  </div>
                  <div className="mt-2.5 flex items-center gap-1.5">
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={busyId === item.artifact_id}
                      onClick={() => void restore(item)}
                      leading={<IconRotate size={13} />}
                    >
                      恢复
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="ml-auto text-danger"
                      loading={busyId === item.artifact_id}
                      onClick={() => void purge(item)}
                      leading={<IconTrash size={13} />}
                    >
                      彻底删除
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        )
      ) : artifacts.length === 0 ? (
        <Card>
          <CardEmpty label="还没有产物" hint="在工作台完成一次运行后，生成的文档会出现在这里" />
        </Card>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {artifacts.map((artifact) => {
              const isSelected = selected.has(artifact.artifact_id);
              return (
                <Card
                  key={artifact.artifact_id}
                  // hover 要一眼看出来：边框变品牌色 + 阴影加深 + 轻微上浮（见 tokens.css .card-lift）
                  className={`card-lift p-3.5 ${isSelected ? 'ring-1 ring-brand-line' : ''}`}
                >
                  <div className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => toggleOne(artifact.artifact_id)}
                      aria-label={`选择 ${artifact.filename}`}
                      className="mt-[3px] h-4 w-4 shrink-0 cursor-pointer accent-brand"
                    />
                    <Badge tone={artifactTypeTone(artifact.type)}>
                      {ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type}
                    </Badge>
                    <span className="ml-auto shrink-0 text-caption text-faint">
                      {formatBytes(artifact.size)}
                    </span>
                  </div>
                  <div className="mt-2 text-regular font-medium text-ink break-all">
                    {artifact.filename}
                  </div>
                  <div className="mt-1 text-caption text-faint">
                    创建于 {formatDateTime(artifact.created_at)}
                  </div>
                  <div className="mt-2.5 flex items-center gap-1.5">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void downloadArtifact(artifact.artifact_id, artifact.filename)}
                      leading={<IconDownload size={13} />}
                    >
                      下载
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setPreview(artifact)}
                      leading={<IconExternal size={13} />}
                    >
                      预览
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>

          {totalPages > 1 ? (
            <div className="mt-3 flex flex-wrap items-center justify-end gap-2 text-caption text-muted">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => {
                  setPage((value) => Math.max(1, value - 1));
                  clearSelection();
                }}
              >
                上一页
              </Button>
              <div className="flex items-center gap-1.5">
                <span className="shrink-0 text-faint">跳转</span>
                <Select
                  value={String(page)}
                  options={Array.from({ length: totalPages }, (_, index) => index + 1).map(
                    (value) => ({ value: String(value), label: `第 ${value} / ${totalPages} 页` }),
                  )}
                  onChange={(next) => {
                    setPage(Number(next));
                    clearSelection();
                  }}
                  ariaLabel="选择页码"
                  className="w-[8.5rem]"
                  minWidth={130}
                />
              </div>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => {
                  setPage((value) => Math.min(totalPages, value + 1));
                  clearSelection();
                }}
              >
                下一页
              </Button>
            </div>
          ) : null}
        </>
      )}

      {preview ? (
        <ArtifactPreviewModal artifact={preview} onClose={() => setPreview(null)} />
      ) : null}
    </PageShell>
  );
}
