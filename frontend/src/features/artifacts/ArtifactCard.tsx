import { useState } from 'react';
import { formatBytes, formatCost, formatDateTime, formatNumber } from '../../shared/lib/format';
import { IconDownload, IconEye, IconFile } from '../../shared/ui/Icons';
import { Badge, Button, IconButton, Tooltip } from '../../shared/ui/primitives';
import { ARTIFACT_TYPE_LABELS, artifactTypeTone, artifactsApi } from './api';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactItem } from '../../shared/types/view';

/**
 * 产物卡片（工作台右侧面板）：给文件名、类型、大小、这次花了多少，以及「预览 / 下载」。
 * 以前这里挂的是 SHA256 校验值——用户看不出那串字符有什么用，现在换成实际消耗。
 */
export function ArtifactCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const tokens = artifact.tokens ?? 0;

  return (
    // card-lift：悬浮时浮起 + 品牌色描边 + 柔光（见 tokens.css）
    <div className="group card-lift rounded-control border border-line bg-surface-soft px-3 py-2.5">
      <div className="flex items-start gap-2">
        <span className="mt-0.5 text-muted transition-colors group-hover:text-brand">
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
        </div>
      </div>

      <div className="mt-1.5 flex items-center gap-1.5">
        <Button
          variant="secondary"
          size="sm"
          onClick={() => setPreviewOpen(true)}
          leading={<IconEye size={13} />}
        >
          预览
        </Button>
        <IconButton
          label="下载产物"
          onClick={() =>
            window.open(artifactsApi.artifactDownloadUrl(artifact.artifact_id), '_blank')
          }
        >
          <IconDownload size={14} />
        </IconButton>
        {tokens > 0 ? (
          <Tooltip
            label={`这次运行共消耗 ${formatNumber(tokens)} tokens${
              artifact.cost_cny ? ` · ${formatCost(artifact.cost_cny)}` : ''
            }`}
            side="top"
          >
            <span className="ml-auto cursor-help truncate text-mini text-faint">
              {formatNumber(tokens)} tokens
            </span>
          </Tooltip>
        ) : null}
      </div>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
