import { useState } from 'react';
import { formatBytes, formatCost, formatDateTime, formatNumber } from '../../shared/lib/format';
import { IconDownload, IconEye, IconFile } from '../../shared/ui/Icons';
import { IconButton } from '../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactItem } from '../../shared/types/view';

/**
 * 产物行（工作台右栏）。
 *
 * 以前是一张张大卡片：类型徽标一行、预览按钮一行、tokens 一行，四个文件就要滚屏。
 * 现在按「文件列表」来做——图标 + 文件名（tokens 靠右）+ 一行灰色元信息；
 * 预览/下载是 hover 时浮在右侧的图标按钮，不占行的宽度（右栏本来就窄，
 * 文件名被两个常驻按钮挤掉一半才是真的难用）。单击文件名同样能预览。
 */
const TYPE_TILE: Record<string, string> = {
  docx: 'bg-brand-soft text-brand',
  xlsx: 'bg-ok-soft text-ok',
  pdf: 'bg-danger-soft text-danger',
  txt: 'bg-surface-sunken text-muted',
  upload: 'bg-accent-soft text-accent',
};

export function ArtifactCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const tokens = artifact.tokens ?? 0;
  const typeLabel = ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type;
  const costHint = `这次运行共消耗 ${formatNumber(tokens)} tokens${
    artifact.cost_cny ? ` · ${formatCost(artifact.cost_cny)}` : ''
  }`;

  return (
    <div className="group relative flex items-start gap-2 rounded-control px-1.5 py-1.5 transition-colors hover:bg-surface-hover">
      <span
        className={`mt-px grid h-6 w-6 shrink-0 place-items-center rounded-[6px] ${
          TYPE_TILE[artifact.type] ?? 'bg-surface-sunken text-muted'
        }`}
      >
        <IconFile size={13} />
      </span>

      <button
        type="button"
        onClick={() => setPreviewOpen(true)}
        title={artifact.filename}
        className="min-w-0 flex-1 text-left"
      >
        <span className="flex items-center gap-1">
          <span className="min-w-0 flex-1 truncate text-caption font-medium text-ink">
            {artifact.filename}
          </span>
          {tokens > 0 ? (
            <span className="shrink-0 text-[10px] tabular-nums text-faint" title={costHint}>
              {formatNumber(tokens)} tokens
            </span>
          ) : null}
        </span>
        <span className="mt-0.5 flex items-center gap-1 overflow-hidden text-[10px] text-faint">
          <span className="shrink-0">{typeLabel}</span>
          <span>·</span>
          <span className="shrink-0">{formatBytes(artifact.size)}</span>
          <span>·</span>
          <span className="truncate">{formatDateTime(artifact.created_at)}</span>
        </span>
      </button>

      {/* 悬浮才出现的操作条：平时不占位，文件名能用满整行宽度 */}
      <span className="pointer-events-none absolute top-1.5 right-1 flex items-center gap-0.5 rounded-chip bg-surface/95 px-0.5 opacity-0 shadow-card transition-opacity group-focus-within:pointer-events-auto group-focus-within:opacity-100 group-hover:pointer-events-auto group-hover:opacity-100">
        <IconButton label="预览" className="h-6 w-6" onClick={() => setPreviewOpen(true)}>
          <IconEye size={12} />
        </IconButton>
        <IconButton
          label="下载产物"
          className="h-6 w-6"
          onClick={() =>
            window.open(artifactsApi.artifactDownloadUrl(artifact.artifact_id), '_blank')
          }
        >
          <IconDownload size={12} />
        </IconButton>
      </span>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
