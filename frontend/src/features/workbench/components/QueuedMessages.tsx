import {
  IconClock,
  IconFile,
  IconPause,
  IconPencil,
  IconPlay,
  IconTrash,
} from '../../../shared/ui/Icons';
import { IconButton } from '../../../shared/ui/primitives';
import type { QueuedMessage } from '../state/workbench';

/**
 * 输入框上方的「排队中」卡片。
 *
 * 上一轮还在跑时发出的消息不丢弃、也不拦人，先在这里排着；
 * 当前任务一结束就自动按顺序执行。卡片上能改（拿回输入框）、能删。
 */
export function QueuedMessages({
  items,
  paused,
  onEdit,
  onRemove,
  onResume,
}: {
  items: QueuedMessage[];
  paused: boolean;
  onEdit: (id: string) => void;
  onRemove: (id: string) => void;
  onResume: () => void;
}) {
  if (items.length === 0) return null;

  return (
    <div className="mb-1.5 space-y-1.5" aria-label="排队中的任务">
      <div className="flex items-center gap-1.5 px-1 text-caption text-muted">
        {paused ? (
          <IconPause size={12} className="shrink-0 text-warn" />
        ) : (
          <IconClock size={12} className="shrink-0 text-brand" />
        )}
        <span className="font-medium">{items.length} 条任务排队中</span>
        <span className="hidden text-faint sm:inline">
          {paused ? '· 已暂停，点「继续执行」开始' : '· 当前任务结束后自动接着执行'}
        </span>
        {paused ? (
          <button
            type="button"
            onClick={onResume}
            className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-surface px-2 py-0.5 text-caption text-ink-soft transition-colors hover:border-brand-line hover:text-brand"
          >
            <IconPlay size={11} />
            继续执行
          </button>
        ) : null}
      </div>

      {items.map((item, index) => (
        <div
          key={item.id}
          data-testid="queued-message"
          className="flex items-start gap-2 rounded-xl border border-line bg-surface px-2.5 py-2 shadow-card transition-colors hover:border-line-strong"
        >
          <span className="mt-px grid h-5 w-5 shrink-0 place-items-center rounded-full bg-surface-sunken text-[10px] font-semibold tabular-nums text-muted">
            {index + 1}
          </span>
          <div className="min-w-0 flex-1">
            <p className="line-clamp-2 text-caption leading-snug break-words text-ink">
              {item.text}
            </p>
            {item.uploads.length > 0 ? (
              <div className="mt-1 flex flex-wrap gap-1">
                {item.uploads.map((upload) => (
                  <span
                    key={upload.local_id}
                    className="inline-flex max-w-[12rem] items-center gap-1 rounded-chip bg-surface-sunken px-1.5 py-px text-[10px] text-muted"
                  >
                    <IconFile size={9} className="shrink-0" />
                    <span className="truncate">{upload.filename}</span>
                  </span>
                ))}
              </div>
            ) : null}
          </div>
          <div className="flex shrink-0 items-center gap-0.5">
            <IconButton
              label="编辑这条排队任务"
              className="h-6 w-6 text-faint hover:text-ink"
              onClick={() => onEdit(item.id)}
            >
              <IconPencil size={12} />
            </IconButton>
            <IconButton
              label="删除这条排队任务"
              className="h-6 w-6 text-faint hover:text-danger"
              onClick={() => onRemove(item.id)}
            >
              <IconTrash size={12} />
            </IconButton>
          </div>
        </div>
      ))}
    </div>
  );
}
