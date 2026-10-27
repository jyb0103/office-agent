import { useState } from 'react';
import { formatBytes, formatClock } from '../../../shared/lib/format';
import { IconDownload, IconEye, IconFile } from '../../../shared/ui/Icons';
import { Tooltip } from '../../../shared/ui/primitives';
import {
  ARTIFACT_TYPE_LABELS,
  ArtifactPreviewModal,
  artifactTypeStyle,
  artifactsApi,
  stripExtension,
} from '../../artifacts';
import type { ArtifactItem } from '../../../shared/types/view';

/**
 * 对话里的交付卡：一轮跑完，直接把文件摆到对话里。
 *
 * 之前只有一句「可在产物中心下载」，用户还得自己跑到右栏/产物中心去找——
 * 交付物是这个产品的最终产出，就该像附件一样贴在回复下面，能预览、能下载。
 *
 * 右栏的「产物仓库」是另一种用途：按会话翻历史文件，所以那边保持一行一个的紧凑列表。
 */
export function ArtifactDelivery({ artifacts }: { artifacts: ArtifactItem[] }) {
  if (artifacts.length === 0) return null;

  return (
    <section
      aria-label="本次产物"
      // 缩进对齐助手气泡：头像 28 + 间距 10，卡片跟着气泡左边线站
      className="flex flex-col gap-1.5 pl-[2.375rem]"
    >
      <div className="flex items-center gap-1.5 text-caption text-faint">
        <IconFile size={12} />
        <span className="font-medium text-muted">产物</span>
        <span className="tabular-nums">{artifacts.length}</span>
        <span>· 可直接预览或下载</span>
      </div>
      {artifacts.map((artifact) => (
        <DeliveryCard key={artifact.artifact_id} artifact={artifact} />
      ))}
    </section>
  );
}

function DeliveryCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const style = artifactTypeStyle(artifact.type);
  const Icon = style.icon;
  const typeLabel = ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type;
  const ext = artifact.filename.split('.').pop() ?? artifact.type;

  return (
    <div className="group flex items-center gap-2.5 rounded-card border border-line bg-surface px-3 py-2.5 shadow-card transition-colors hover:border-brand-border">
      <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-[7px] ${style.tile}`}>
        <Icon size={16} />
      </span>

      <div className="min-w-0 flex-1">
        <Tooltip
          label={artifact.filename}
          side="top"
          delayMs={200}
          className="block min-w-0 max-w-full"
        >
          <button
            type="button"
            onClick={() => setPreviewOpen(true)}
            className="block w-full truncate text-left text-mini font-medium text-ink hover:text-brand-strong"
          >
            {stripExtension(artifact.filename)}
          </button>
        </Tooltip>
        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-caption text-faint">
          <span
            className={`rounded-[4px] px-1 py-px text-[10px] font-semibold tracking-wide uppercase ${style.chip}`}
          >
            {ext}
          </span>
          <span>{typeLabel}</span>
          <span>·</span>
          <span className="tabular-nums">{formatBytes(artifact.size)}</span>
          <span>·</span>
          <span className="tabular-nums">{formatClock(artifact.created_at)}</span>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          onClick={() => setPreviewOpen(true)}
          className="inline-flex h-7 items-center gap-1 rounded-control border border-line px-2 text-caption text-ink-soft transition-colors hover:border-brand-border hover:bg-brand-soft hover:text-brand-strong"
        >
          <IconEye size={12} />
          预览
        </button>
        <a
          href={artifactsApi.artifactDownloadUrl(artifact.artifact_id)}
          download={artifact.filename}
          className="inline-flex h-7 items-center gap-1 rounded-control bg-brand-solid px-2 text-caption font-medium text-white transition-colors hover:bg-brand-solid-hover"
        >
          <IconDownload size={12} />
          下载
        </a>
      </div>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
