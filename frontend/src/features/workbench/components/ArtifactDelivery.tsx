import { useState } from 'react';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import { formatBytes, formatClock } from '../../../shared/lib/format';
import { IconDownload, IconEye, IconFile, IconSpinner } from '../../../shared/ui/Icons';
import { Tooltip } from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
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
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const style = artifactTypeStyle(artifact.type);
  const Icon = style.icon;
  const typeLabel = ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type;
  const ext = artifact.filename.split('.').pop() ?? artifact.type;

  /**
   * 下载走「取一份 blob 再存」，不是 <a href download>：
   * 后者在同一地址上点第二次会不会落盘取决于浏览器缓存策略，用户遇到的就是「点了没反应」。
   * 每点一次都给一句可见的反馈，成功失败都不闷着。
   */
  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      await saveRemoteFile(
        artifactsApi.artifactDownloadUrl(artifact.artifact_id),
        artifact.filename,
      );
      toast.show(`已开始下载《${artifact.filename}》`, { tone: 'ok' });
    } catch (error) {
      toast.show(`下载失败：${errorMessage(error)}`, { tone: 'danger' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="group flex items-center gap-2.5 rounded-card border border-line bg-surface px-3 py-2.5 shadow-card transition-colors hover:border-brand-border">
      <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-control ${style.tile}`}>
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
            className={`rounded-chip px-1.5 py-px text-[calc(10px*var(--font-scale))] font-semibold tracking-wide uppercase ${style.chip}`}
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
        <button
          type="button"
          onClick={() => void save()}
          disabled={saving}
          className="inline-flex h-7 items-center gap-1 rounded-control bg-brand-solid px-2 text-caption font-medium text-white transition-colors hover:bg-brand-solid-hover disabled:opacity-70"
        >
          {saving ? <IconSpinner size={12} /> : <IconDownload size={12} />}
          {saving ? '保存中' : '下载'}
        </button>
      </div>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
