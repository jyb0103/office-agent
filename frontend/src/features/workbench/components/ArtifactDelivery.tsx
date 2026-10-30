import { useState } from 'react';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import { formatBytes } from '../../../shared/lib/format';
import { IconDownload, IconEye, IconSpinner } from '../../../shared/ui/Icons';
import { Tooltip } from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
import { ArtifactPreviewModal, artifactsApi, artifactTypeStyle } from '../../artifacts';
import type { ArtifactItem } from '../../../shared/types/view';

/**
 * 对话里的交付区：一轮跑完，把产物直接摆到对话里。
 *
 * 版式对齐「像一份附件清单」而不是「一个可展开的日志」：
 * 左侧一行小字「产物」，右侧一行一个文件——类型图块、文件名（带扩展名）、大小、
 * 预览与下载。这样用户扫一眼就知道「我拿到了什么、多大、在哪拿」。
 *
 * 只铺最新一轮：翻旧会话时，历史上每一轮的产物都铺开会导致对话底部整屏都是文件；
 * 更早的产物收在「还有 N 个更早的产物」后面，点一下全展开。
 * 判定「最新一轮」用最后一条产物的 run_id，而不是挂载时间——
 * 刷新页面回到刚跑完的会话时，那一轮的文件仍然应该看得见。
 */
export function ArtifactDelivery({ artifacts }: { artifacts: ArtifactItem[] }) {
  /** 用户点了「还有 N 个更早的产物」：全部铺开 */
  const [showAll, setShowAll] = useState(false);

  if (artifacts.length === 0) return null;

  const latestRunId = artifacts[artifacts.length - 1]?.run_id;
  const latest = latestRunId
    ? artifacts.filter((artifact) => artifact.run_id === latestRunId)
    : artifacts;
  const cards = showAll ? artifacts : latest;
  const foldedCount = artifacts.length - cards.length;

  return (
    <section aria-label="本次产物" className="flex items-start gap-2.5 pl-[2.375rem]">
      <span className="mt-[9px] shrink-0 text-caption leading-5 text-faint">产物</span>

      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        {cards.map((artifact) => (
          <DeliveryCard key={artifact.artifact_id} artifact={artifact} />
        ))}

        {foldedCount > 0 ? (
          <button
            type="button"
            onClick={() => setShowAll(true)}
            className="w-fit text-caption text-faint underline decoration-line underline-offset-2 transition-colors hover:text-brand-strong"
          >
            还有 {foldedCount} 个更早的产物
          </button>
        ) : null}
      </div>
    </section>
  );
}

function DeliveryCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const style = artifactTypeStyle(artifact.type);
  const Icon = style.icon;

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
    <div className="group flex items-center gap-2.5 rounded-control border border-line bg-surface px-2.5 py-2 transition-colors hover:border-brand-border hover:bg-surface-soft">
      <span
        className={`grid h-7 w-7 shrink-0 place-items-center rounded-[0.5rem] ${style.tile}`}
        aria-hidden
      >
        <Icon size={14} />
      </span>

      <Tooltip label={artifact.filename} side="top" delayMs={300} className="min-w-0 flex-1">
        <button
          type="button"
          onClick={() => setPreviewOpen(true)}
          className="block w-full truncate text-left text-mini font-medium text-ink transition-colors hover:text-brand-strong"
        >
          {artifact.filename}
        </button>
      </Tooltip>

      <span className="shrink-0 text-caption tabular-nums text-faint">
        {formatBytes(artifact.size)}
      </span>

      <div className="flex shrink-0 items-center gap-0.5">
        <button
          type="button"
          onClick={() => setPreviewOpen(true)}
          aria-label={`预览 ${artifact.filename}`}
          title="预览"
          className="grid h-6 w-6 place-items-center rounded-[0.375rem] text-faint transition-colors hover:bg-surface-sunken hover:text-ink-soft"
        >
          <IconEye size={13} />
        </button>
        <button
          type="button"
          onClick={() => void save()}
          disabled={saving}
          className="inline-flex h-6 items-center gap-1 rounded-[0.375rem] px-1.5 text-caption font-medium text-brand-strong transition-colors hover:bg-brand-soft disabled:opacity-60"
        >
          {saving ? <IconSpinner size={11} /> : <IconDownload size={11} />}
          下载
        </button>
      </div>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
