import { useState } from 'react';
import { formatBytes, formatCost, formatDateTime, formatNumber } from '../../shared/lib/format';
import {
  IconDoc,
  IconDownload,
  IconEye,
  IconFile,
  IconPdf,
  IconSheet,
  IconText,
} from '../../shared/ui/Icons';
import { IconButton, Tooltip } from '../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactItem } from '../../shared/types/view';
import type { ComponentType } from 'react';

/**
 * 产物行（工作台右栏）。
 *
 * 参照文件浏览器的做法：一行一个文件，只有「类型图标 + 文件名 + 类型标签」，
 * 类型/大小/来源/花费收进 hover 提示。以前所有产物都用同一个文件图标 + 同一个蓝色块，
 * 一列 DOCX / PDF / TXT 长得完全一样，只能靠读文件名尾巴猜。
 *
 * 提示不用浏览器原生 title：那是白底直角系统气泡，跟暗色界面格格不入，
 * 也没法排版「从哪份素材来、花了多少」这类多行信息。
 */
const TYPE_STYLE: Record<
  string,
  { tile: string; chip: string; icon: ComponentType<{ size?: number }> }
> = {
  docx: { tile: 'bg-brand-soft text-brand', chip: 'bg-brand-soft text-brand', icon: IconDoc },
  xlsx: { tile: 'bg-ok-soft text-ok', chip: 'bg-ok-soft text-ok', icon: IconSheet },
  pdf: { tile: 'bg-danger-soft text-danger', chip: 'bg-danger-soft text-danger', icon: IconPdf },
  txt: {
    tile: 'bg-surface-sunken text-muted',
    chip: 'bg-surface-sunken text-muted',
    icon: IconText,
  },
  md: { tile: 'bg-accent-soft text-accent', chip: 'bg-accent-soft text-accent', icon: IconText },
  upload: {
    tile: 'bg-accent-soft text-accent',
    chip: 'bg-accent-soft text-accent',
    icon: IconFile,
  },
};

const FALLBACK_STYLE = {
  tile: 'bg-surface-sunken text-muted',
  chip: 'bg-surface-sunken text-muted',
  icon: IconFile,
};

/** `周报_2026-W43.docx` → `周报_2026-W43`：扩展名交给右侧的类型标签，别在名字里重复一遍。 */
function stripExtension(filename: string): string {
  const dot = filename.lastIndexOf('.');
  return dot > 0 ? filename.slice(0, dot) : filename;
}

export function ArtifactCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const tokens = artifact.tokens ?? 0;
  const typeLabel = ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type;
  const style = TYPE_STYLE[artifact.type] ?? FALLBACK_STYLE;
  const Icon = style.icon;
  const ext = artifact.filename.split('.').pop() ?? artifact.type;
  const metaHint = `${typeLabel} · ${formatBytes(artifact.size)} · ${formatDateTime(artifact.created_at)}`;
  const sources = artifact.sources ?? [];
  const sourceHint = sources.length ? `源自 ${sources.join('、')}` : '';
  // 「共消耗」「成本」这类词像在报账；换成一句人话，顺便把金额放在后面，不吓人
  const costHint = tokens > 0 ? `生成这份文件用了 ${formatNumber(tokens)} tokens` : '';
  const costSuffix = tokens > 0 && artifact.cost_cny ? `，约 ${formatCost(artifact.cost_cny)}` : '';

  const tip = (
    <span className="block">
      <span className="block truncate font-semibold text-tooltip-ink">{artifact.filename}</span>
      <span className="mt-0.5 block text-tooltip-ink opacity-70">{metaHint}</span>
      {sourceHint ? (
        <span className="mt-0.5 block text-tooltip-ink opacity-70">{sourceHint}</span>
      ) : null}
      {costHint ? (
        <span className="mt-0.5 block text-tooltip-ink opacity-70">
          {costHint}
          {costSuffix}
        </span>
      ) : null}
    </span>
  );

  return (
    <Tooltip
      content={tip}
      side="bottom"
      delayMs={200}
      className="group relative flex items-center gap-2 rounded-control px-2 py-1.5 transition-colors hover:bg-surface-hover"
    >
      <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-[5px] ${style.tile}`}>
        <Icon size={14} />
      </span>

      <button
        type="button"
        onClick={() => setPreviewOpen(true)}
        className="min-w-0 flex-1 truncate text-left text-caption font-medium text-ink"
      >
        {stripExtension(artifact.filename)}
      </button>

      {/* 类型标签：这一行是 DOCX 还是 PDF，不用去读文件名尾巴 */}
      <span
        className={`shrink-0 rounded-[4px] px-1 py-px text-[10px] font-semibold tracking-wide uppercase ${style.chip}`}
      >
        {ext.toUpperCase()}
      </span>

      {tokens > 0 ? (
        <span className="shrink-0 text-[10px] tabular-nums text-faint">
          {formatNumber(tokens)} tokens
        </span>
      ) : null}

      {/* 悬浮才出现的操作条：平时不占位，文件名能用满整行宽度 */}
      <span className="pointer-events-none absolute top-1/2 right-1 flex -translate-y-1/2 items-center gap-0.5 rounded-chip bg-surface/95 px-0.5 opacity-0 shadow-card transition-opacity group-focus-within:pointer-events-auto group-focus-within:opacity-100 group-hover:pointer-events-auto group-hover:opacity-100">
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
    </Tooltip>
  );
}
