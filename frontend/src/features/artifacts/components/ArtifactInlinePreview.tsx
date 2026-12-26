import { useState } from 'react';
import { formatBytes, formatDateTime } from '../../../shared/lib/format';
import { IconDownload, IconExpand, IconShield, IconX } from '../../../shared/ui/Icons';
import { Button, IconButton } from '../../../shared/ui/primitives';
import {
  PREVIEW_SLIDE_SETTLE_MS,
  PREVIEW_WIDTH_OPTIONS,
  type PreviewPanelWidth,
} from '../preview-width';
import { ArtifactPreviewContent, ArtifactPreviewModal } from './ArtifactPreviewModal';
import { OpenWithMenu } from './OpenWithMenu';
import { useArtifactPreview } from './useArtifactPreview';
import type { PreviewTarget } from './preview-parse';

/**
 * 右栏内嵌预览（第六十轮改版）：
 * 点击产物后不再弹居中弹窗，而是在右栏原地展开；顶栏保留三档宽度切换，
 * 关闭（× / Esc）后右栏收回默认 288px，回到产物仓库列表。
 */
export function ArtifactInlinePreview({
  artifact,
  width,
  onWidthChange,
  onClose,
}: {
  artifact: PreviewTarget;
  width: PreviewPanelWidth;
  onWidthChange: (width: PreviewPanelWidth) => void;
  onClose: () => void;
}) {
// 重型解析与预览 DOM 都等右栏宽度动画完全落位后再开始，避免和展开动画抢主线程
  const preview = useArtifactPreview(artifact, { deferHeavyMs: PREVIEW_SLIDE_SETTLE_MS });
  const { typeLabel, style, TypeIcon, notice, opening, download, openWithApp } = preview;
  /** 右栏窄（480–620px），图片/视频看细节时点「独立窗口」切到居中大预览窗。 */
  const [detached, setDetached] = useState(false);

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col bg-surface" data-testid="inline-preview">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-3">
        <span className={`grid h-8 w-8 shrink-0 place-items-center ${style.tile}`}>
          <TypeIcon size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <h2
            className="truncate text-[calc(13.5px*var(--font-scale))] font-semibold text-ink"
            title={artifact.filename}
          >
            {artifact.filename}
          </h2>
          <div className="mt-0.5 flex min-w-0 items-center gap-1.5 truncate text-[calc(10.5px*var(--font-scale))] text-muted">
            <span className="shrink-0">{typeLabel}</span>
            <span aria-hidden className="text-line-strong">
              ·
            </span>
            <span className="shrink-0 tabular-nums">{formatBytes(artifact.size)}</span>
            {artifact.created_at ? (
              <>
                <span aria-hidden className="text-line-strong">
                  ·
                </span>
                <span className="shrink-0 tabular-nums">{formatDateTime(artifact.created_at)}</span>
              </>
            ) : null}
            <span aria-hidden className="text-line-strong">
              ·
            </span>
            <span className="truncate">本机预览</span>
          </div>
        </div>

        {/* 三档宽度只保留文字，不再套分段控件底框/描边 */}
        <div
          role="group"
          aria-label="预览宽度"
          data-testid="preview-width-options"
          className="inline-flex shrink-0 items-center gap-2.5"
        >
          {PREVIEW_WIDTH_OPTIONS.map((option) => {
            const active = option.value === width;
            return (
              <button
                key={option.value}
                type="button"
                aria-pressed={active}
                aria-label={`右栏预览宽度：${option.label}`}
                onClick={() => onWidthChange(option.value)}
                className={`inline-flex h-6 items-center text-[calc(10.5px*var(--font-scale))] font-medium whitespace-nowrap transition-colors ${
                  active ? 'text-brand-strong' : 'text-muted hover:text-ink'
                }`}
              >
                {option.label}
              </button>
            );
          })}
        </div>

        <IconButton
          label="在独立窗口预览"
          className="h-7 w-7 shrink-0"
          wrapperClassName="shrink-0"
          onClick={() => setDetached(true)}
        >
          <IconExpand size={14} />
        </IconButton>

        <IconButton
          label="关闭预览"
          className="h-7 w-7 shrink-0"
          wrapperClassName="shrink-0"
          onClick={onClose}
        >
          <IconX size={14} />
        </IconButton>
      </header>

      {detached ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setDetached(false)} />
      ) : null}

      <ArtifactPreviewContent artifact={artifact} preview={preview} inline />

      <footer className="flex h-12 shrink-0 items-center gap-2 border-t border-line bg-surface px-3">
        <div className="flex min-w-0 flex-1 items-center gap-1.5">
          <IconShield size={12} className="shrink-0 text-faint" />
          <span className="min-w-0 truncate text-[calc(11px*var(--font-scale))] text-muted">
            {notice ?? '预览在本机完成，不会上传文件内容'}
          </span>
        </div>
        <OpenWithMenu
          artifactId={artifact.artifact_id}
          opening={opening}
          onOpen={openWithApp}
          className="text-[calc(11.5px*var(--font-scale))]"
        />
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void download()}
          leading={<IconDownload size={13} strokeWidth={2.1} />}
          className="oa-download-fresh text-[calc(11.5px*var(--font-scale))]"
        >
          下载
        </Button>
      </footer>
    </div>
  );
}