import { useState } from 'react';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import { formatBytes } from '../../../shared/lib/format';
import { Tooltip } from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
import {
  ArtifactActions,
  ArtifactPreviewModal,
  artifactsApi,
  artifactTypeStyle,
} from '../../artifacts';
import type { ArtifactItem } from '../../../shared/types/view';

/**
 * 对话里的交付区：一轮跑完，把产物直接摆到对话里。
 *
 * 版式对齐「像一份附件清单」而不是「一个可展开的日志」：
 * 左侧一行小字「产物」，右侧一行一个文件——类型图块、文件名（带扩展名）、大小、
 * 以及鼠标经过时才浮出来的操作条（预览 / 添加到对话框 / 下载）。
 *
 * 操作条平时不占位：一行文件首先要读得清「叫什么、多大、什么格式」，
 * 三个常驻图标会把文件名挤成省略号；hover 时让「大小 + 格式」原地换成操作条，
 * 位置固定不动，鼠标扫过一行不会看到按钮「跳出来又缩回去」。
 *
 * 只铺最新一轮：翻旧会话时，历史上每一轮的产物都铺开会导致对话底部整屏都是文件；
 * 更早的产物收在「还有 N 个更早的产物」后面，点一下全展开。
 * 判定「最新一轮」用最后一条产物的 run_id，而不是挂载时间——
 * 刷新页面回到刚跑完的会话时，那一轮的文件仍然应该看得见。
 */
export function ArtifactDelivery({
  artifacts,
  onAddToChat,
}: {
  artifacts: ArtifactItem[];
  /** 把这份产物放回对话框：交给工作台（上传成下一轮素材 + 提示） */
  onAddToChat?: (artifact: ArtifactItem) => Promise<boolean>;
}) {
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
          <DeliveryCard key={artifact.artifact_id} artifact={artifact} onAddToChat={onAddToChat} />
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

function DeliveryCard({
  artifact,
  onAddToChat,
}: {
  artifact: ArtifactItem;
  onAddToChat?: (artifact: ArtifactItem) => Promise<boolean>;
}) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const toast = useToast();
  const style = artifactTypeStyle(artifact.type);
  const Icon = style.icon;
  const ext = (artifact.filename.split('.').pop() ?? artifact.type).toUpperCase();

  /**
   * 下载走「取一份 blob 再存」，不是 <a href download>：
   * 后者在同一地址上点第二次会不会落盘取决于浏览器缓存策略，用户遇到的就是「点了没反应」。
   * 每点一次都给一句可见的反馈，成功失败都不闷着。
   */
  const save = async () => {
    try {
      await saveRemoteFile(
        artifactsApi.artifactDownloadUrl(artifact.artifact_id),
        artifact.filename,
      );
      toast.show(`已开始下载《${artifact.filename}》`, { tone: 'ok' });
    } catch (error) {
      toast.show(`下载失败：${errorMessage(error)}`, { tone: 'danger' });
    }
  };

  return (
    <div className="artifact-row artifact-row--card group relative flex items-center gap-2.5 rounded-control border border-line bg-surface py-2 pr-2 pl-2.5">
      <span
        className={`artifact-row__tile grid h-7 w-7 shrink-0 place-items-center rounded-[0.5rem] ${style.tile}`}
        aria-hidden
      >
        <Icon size={14} />
      </span>

      {/* 文件名常被截断：提示里要能读到全名，所以让它换行而不是再截一次 */}
      <Tooltip
        content={<span className="break-all">{artifact.filename}</span>}
        side="top"
        delayMs={400}
        className="min-w-0 flex-1"
      >
        <button
          type="button"
          onClick={() => setPreviewOpen(true)}
          className="block w-full truncate text-left text-mini font-medium text-ink transition-colors hover:text-brand-strong"
        >
          {artifact.filename}
        </button>
      </Tooltip>

      {/* 右侧固定宽度的「信息 ↔ 操作」槽位：hover 时两者原地交换，行高与文件名的宽度都不变 */}
      <span className="relative flex h-6 w-[6rem] shrink-0 items-center justify-end">
        <span className="pointer-events-none flex items-center gap-1.5 whitespace-nowrap transition-opacity duration-150 group-hover:opacity-0 group-focus-within:opacity-0">
          <span className="shrink-0 text-caption tabular-nums text-faint">
            {formatBytes(artifact.size)}
          </span>
          <span
            className={`rounded-chip px-1.5 py-px text-[calc(10px*var(--font-scale))] font-semibold tracking-wide ${style.chip}`}
          >
            {ext}
          </span>
        </span>

        <ArtifactActions
          artifact={artifact}
          onPreview={() => setPreviewOpen(true)}
          onAddToChat={onAddToChat ? () => onAddToChat(artifact) : undefined}
          onDownload={save}
          className="absolute top-1/2 right-0 -translate-y-1/2 translate-x-1 opacity-0 transition-all duration-150 group-hover:pointer-events-auto group-hover:translate-x-0 group-hover:opacity-100 group-focus-within:pointer-events-auto group-focus-within:translate-x-0 group-focus-within:opacity-100 pointer-events-none"
        />
      </span>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
