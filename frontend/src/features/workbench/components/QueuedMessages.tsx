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
 * 输入框上方的「运行队列」。
 *
 * 上一轮还在跑时发出的消息不丢弃、也不拦人，先在这儿排着；
 * 当前任务一结束就自动按顺序执行。卡片上能改（拿回输入框）、能删。
 *
 * 视觉上做成一条**队列轨道**（竖线 + 序号节点），而不是一叠并列卡片：
 * 卡片堆起来像「凭空多出来几条消息」，轨道才一眼看出这是「按顺序等着跑的活儿」，
 * 下一个轮到谁也是亮的那个节点说了算。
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
    <section
      aria-label="排队中的任务"
      className={`mb-2 overflow-hidden rounded-xl border bg-surface-sunken/40 ${
        paused ? 'border-warn-line' : 'border-line'
      }`}
    >
      <header className="flex items-center gap-1.5 border-b border-line/60 px-2.5 py-1.5">
        <span
          className={`grid h-4 w-4 shrink-0 place-items-center rounded-full ${
            paused ? 'bg-warn-soft text-warn' : 'bg-brand-soft text-brand'
          }`}
        >
          {paused ? <IconPause size={9} /> : <IconClock size={9} />}
        </span>
        <span className="text-caption font-medium text-ink-soft">{items.length} 条任务排队中</span>
        <span className="hidden text-caption text-faint sm:inline">
          {paused ? '· 已暂停，点「继续执行」开始' : '· 当前任务结束后自动接着执行'}
        </span>
        {paused ? (
          <button
            type="button"
            onClick={onResume}
            className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-warn-line bg-surface px-2 py-0.5 text-caption text-warn transition-colors hover:bg-warn-soft"
          >
            <IconPlay size={10} />
            继续执行
          </button>
        ) : null}
      </header>

      <ol className="relative px-2 py-1.5">
        {items.map((item, index) => {
          /** 队首：下一个就轮到它（暂停时谁都不算「下一个」） */
          const isNext = index === 0 && !paused;
          /** 最后一条不再往下连线：留一截尾巴会让人以为后面还有 */
          const isLast = index === items.length - 1;
          return (
            <li
              key={item.id}
              data-testid="queued-message"
              className="group relative flex items-start gap-2 rounded-control py-1.5 pr-1 transition-colors hover:bg-surface"
            >
              {/* 轨道：从上一个节点连到这一个，队列有几件事一眼看得出 */}
              {isLast ? null : (
                <span
                  aria-hidden
                  className={`absolute top-4 bottom-0 left-2 z-[1] w-px ${
                    paused ? 'bg-warn-line' : 'bg-line-strong'
                  }`}
                />
              )}
              <span
                className={`relative z-10 mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full text-[10px] font-semibold tabular-nums ${
                  isNext
                    ? 'bg-brand-solid text-white'
                    : paused
                      ? 'bg-warn-soft text-warn'
                      : 'border border-line bg-surface text-muted'
                }`}
              >
                {index + 1}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex items-start gap-1.5">
                  <p className="line-clamp-2 min-w-0 text-caption leading-snug break-words text-ink">
                    {item.text}
                  </p>
                  {isNext ? (
                    <span className="mt-px shrink-0 rounded-chip bg-brand-soft px-1 py-px text-[9px] font-medium text-brand-strong">
                      下一个
                    </span>
                  ) : null}
                </div>
                {item.uploads.length > 0 ? (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {item.uploads.map((upload) => (
                      <span
                        key={upload.local_id}
                        className="inline-flex max-w-[12rem] items-center gap-1 rounded-chip bg-surface px-1.5 py-px text-[10px] text-muted ring-1 ring-line/70"
                      >
                        <IconFile size={9} className="shrink-0" />
                        <span className="truncate">{upload.filename}</span>
                      </span>
                    ))}
                  </div>
                ) : null}
              </div>
              <div className="flex shrink-0 items-center gap-0.5 opacity-50 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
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
            </li>
          );
        })}
      </ol>
    </section>
  );
}
