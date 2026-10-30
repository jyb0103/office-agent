import { useState } from 'react';
import { errorMessage } from '../../shared/lib/api';
import { saveRemoteFile } from '../../shared/lib/download';
import { formatBytes, formatCost, formatDateTime, formatNumber } from '../../shared/lib/format';
import { IconDownload, IconEye } from '../../shared/ui/Icons';
import { IconButton, Tooltip } from '../../shared/ui/primitives';
import { useToast } from '../../shared/ui/toast-context';
import { ARTIFACT_TYPE_LABELS, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import { artifactTypeStyle, stripExtension } from './type-style';
import type { ArtifactItem } from '../../shared/types/view';

/**
 * 产物行（工作台右栏）。
 *
 * 参照文件浏览器的做法：一行一个文件，只有「类型图标 + 文件名 + 类型标签」，
 * 类型/大小/来源/花费收进 hover 提示。
 *
 * 提示不用浏览器原生 title：那是白底直角系统气泡，跟暗色界面格格不入，
 * 也没法排版「从哪份素材来、花了多少」这类多行信息。
 */
export function ArtifactCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const toast = useToast();
  const tokens = artifact.tokens ?? 0;
  const typeLabel = ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type;
  const style = artifactTypeStyle(artifact.type);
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
      // 预览打开后鼠标还压在这一行上：提示气泡是 body 级 z-80，会浮到弹窗上面挡正文
      enabled={!previewOpen}
      className="group relative flex items-center gap-2 rounded-control px-2 py-1.5 transition-colors hover:bg-surface-hover"
    >
      <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-control ${style.tile}`}>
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
        className={`shrink-0 rounded-chip px-1.5 py-px text-[calc(10px*var(--font-scale))] font-semibold tracking-wide uppercase ${style.chip}`}
      >
        {ext.toUpperCase()}
      </span>

      {tokens > 0 ? (
        <span className="shrink-0 text-[calc(10px*var(--font-scale))] tabular-nums text-faint">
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
          onClick={() => {
            void saveRemoteFile(
              artifactsApi.artifactDownloadUrl(artifact.artifact_id),
              artifact.filename,
            ).catch((error: unknown) => {
              toast.show(`下载失败：${errorMessage(error)}`, { tone: 'danger' });
            });
          }}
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
