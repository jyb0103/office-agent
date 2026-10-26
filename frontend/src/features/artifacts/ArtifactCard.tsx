import { useState } from 'react';
import { formatBytes, formatCost, formatDateTime, formatNumber } from '../../shared/lib/format';
import { IconDownload, IconEye, IconFile } from '../../shared/ui/Icons';
import { IconButton, Tooltip } from '../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactItem } from '../../shared/types/view';

/**
 * 产物行（工作台右栏）。
 *
 * 参照文件浏览器的做法：一行一个文件，只有「色块图标 + 文件名」，
 * 有运行用量时在最右补一个 tokens；类型/大小/来源/花费收进 hover 提示。
 * 以前是一张张大卡片（类型徽标一行、预览按钮一行、tokens 一行），
 * 再早一版虽然改成两行了，第二行的「类型 · 大小 · 时间」还是把行高撑到 40px，
 * 一屏放不下几个文件——右栏是拿来扫文件名的，元信息不该跟文件名抢注意力。
 * 预览/下载仍是 hover 浮在右侧的图标按钮，不占行宽；单击文件名同样能预览。
 *
 * 提示不用浏览器原生 title：那是白底直角系统气泡，跟暗色界面格格不入，
 * 也没法排版「从哪份素材来、花了多少」这类多行信息。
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
      <span
        className={`grid h-6 w-6 shrink-0 place-items-center rounded-[5px] ${
          TYPE_TILE[artifact.type] ?? 'bg-surface-sunken text-muted'
        }`}
      >
        <IconFile size={13} />
      </span>

      <button
        type="button"
        onClick={() => setPreviewOpen(true)}
        className="min-w-0 flex-1 truncate text-left text-caption font-medium text-ink"
      >
        {artifact.filename}
      </button>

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
