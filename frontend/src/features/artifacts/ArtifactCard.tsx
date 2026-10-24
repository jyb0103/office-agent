import { useState } from 'react';
import { formatBytes, formatDateTime } from '../../shared/lib/format';
import { IconCheck, IconDownload, IconEye, IconFile } from '../../shared/ui/Icons';
import { Badge, IconButton, Tooltip } from '../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactTypeTone, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactItem } from '../../shared/types/view';
/**
 * 产物卡片（工作台右侧面板）：元数据懒加载、下载/预览入口。
 * meta_status 由 workbench reducer 维护，本组件只读并触发 onLoadMeta。
 */
export function ArtifactCard({
  artifact,
  onLoadMeta,
}: {
  artifact: ArtifactItem;
  onLoadMeta: (artifactId: string) => void;
}) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const metaLoading = artifact.meta_status === 'loading';

  return (
    <div className="rounded-control border border-line bg-surface-soft px-3 py-2.5">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 text-muted">
          <IconFile size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <Tooltip label={artifact.filename} side="top">
            <div className="truncate text-caption font-medium text-ink">{artifact.filename}</div>
          </Tooltip>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge tone={artifactTypeTone(artifact.type)}>
              {ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type}
            </Badge>
            <span className="text-mini text-faint">{formatBytes(artifact.size)}</span>
            <span className="text-mini text-faint">{formatDateTime(artifact.created_at)}</span>
          </div>
          {artifact.meta?.sha256 ? (
            <div className="mt-1 flex items-center gap-1 text-mini text-ok">
              <IconCheck size={11} />
              <Tooltip label={`SHA256 ${artifact.meta.sha256}`} side="top">
                <span className="font-mono">SHA256 {artifact.meta.sha256.slice(0, 12)}…</span>
              </Tooltip>
            </div>
          ) : artifact.meta_status === 'error' ? (
            <div className="mt-1 text-mini text-danger">
              {artifact.meta_error ?? '元数据加载失败'}
            </div>
          ) : (
            <button
              type="button"
              onClick={() => onLoadMeta(artifact.artifact_id)}
              disabled={metaLoading}
              className="mt-1 text-mini text-brand-strong hover:underline disabled:opacity-50"
            >
              {metaLoading ? '校验中…' : '加载校验信息'}
            </button>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
          <IconButton label="预览产物" onClick={() => setPreviewOpen(true)}>
            <IconEye size={14} />
          </IconButton>
          <IconButton
            label="下载产物"
            onClick={() =>
              window.open(artifactsApi.artifactDownloadUrl(artifact.artifact_id), '_blank')
            }
          >
            <IconDownload size={14} />
          </IconButton>
        </div>
      </div>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
