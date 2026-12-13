/**
 * 横向翻页板：整页 6 个的列表用它翻页。
 *
 * 为什么不换页重挂：以前 `key={page}` 把整块卸载再挂回来，只能靠一层淡入假装过渡，
 * 快速连点时上一页先闪一下白、下一页再淡进来，看着像「刷新」而不是「翻过去」。
 *
 * 这里改成一条真实的横向轨道：所有页一直在 DOM 里，当前页只是把轨道平移过去；
 * 视口高度跟着目标页高度做同步缓动，所以 3 行→2 行不会「先塌一下再长回来」。
 * 翻页时再多扫一道很淡的斜向高光（sheen），告诉眼睛「内容被推走了」，
 * 而不是「新内容加载出来了」。
 *
 * 非当前页挂 `aria-hidden` + `inert`：读屏和 Tab 都不会跑进看不见的那一页。
 */
import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { IconChevronLeft, IconChevronRight } from '../../../shared/ui/Icons';
import type { ReactNode } from 'react';

export function chunkPages<T>(items: T[], pageSize: number): T[][] {
  const size = Math.max(1, pageSize);
  const pages: T[][] = [];
  for (let index = 0; index < items.length; index += size) {
    pages.push(items.slice(index, index + size));
  }
  return pages;
}

export interface PagedGridProps<T> {
  items: T[];
  pageSize: number;
  /** 当前页（1 起）。翻页按钮在 PagedPager，轨道只负责显示到第几页。 */
  page: number;
  /** 单元格渲染：外层已经给了 h-full，卡片自己负责撑满 */
  renderItem: (item: T) => ReactNode;
  /** 读屏用的区域名，例如「插件回收」 */
  label: string;
  testId?: string;
  /** 三列网格的断点与间距，默认和产物卡一致 */
  className?: string;
  empty?: ReactNode;
}

export function PagedGrid<T>({
  items,
  pageSize,
  page,
  renderItem,
  label,
  testId,
  className = 'grid gap-3 sm:grid-cols-2 lg:grid-cols-3',
  empty,
}: PagedGridProps<T>) {
  const pages = useMemo(() => chunkPages(items, pageSize), [items, pageSize]);
  const total = Math.max(1, pages.length);
  const safePage = Math.min(Math.max(1, page), total);

  const pageRefs = useRef<Array<HTMLDivElement | null>>([]);
  const [height, setHeight] = useState<number | null>(null);
  const [sheenKey, setSheenKey] = useState(0);
  const previousPage = useRef(safePage);

  /** 视口高度跟着当前页走：图片/长标题让某一页更高时也不会把下面的区块顶跳。 */
  useLayoutEffect(() => {
    const node = pageRefs.current[safePage - 1];
    if (!node) return;
    const sync = () => setHeight(node.offsetHeight || null);
    sync();
    const watcher = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(sync);
    watcher?.observe(node);
    return () => watcher?.disconnect();
  }, [safePage, items.length, pageSize]);

  /** 只有真的换页才扫高光：首次挂载、数据刷新都不播。 */
  useLayoutEffect(() => {
    if (previousPage.current === safePage) return;
    previousPage.current = safePage;
    setSheenKey((value) => value + 1);
  }, [safePage]);

  if (items.length === 0) return <>{empty}</>;

  return (
    <div
      className="pager-viewport overflow-hidden"
      style={height ? { height } : undefined}
      data-testid={testId}
      data-page={safePage}
      data-page-total={total}
    >
      <div
        className="pager-track flex items-stretch"
        style={{ transform: `translate3d(-${(safePage - 1) * 100}%, 0, 0)` }}
      >
        {pages.map((rows, index) => {
          const current = index + 1 === safePage;
          return (
            <div
              key={index}
              ref={(node) => {
                pageRefs.current[index] = node;
              }}
              role="group"
              aria-label={`${label}第 ${index + 1} 页，共 ${total} 页`}
              aria-hidden={current ? undefined : true}
              inert={!current}
              className={`${className} w-full shrink-0 self-start`}
            >
              {rows.map((item) => renderItem(item))}
            </div>
          );
        })}
      </div>
      {sheenKey > 0 ? (
        <span key={sheenKey} aria-hidden className="pager-sheen" />
      ) : null}
    </div>
  );
}

/** 翻页按钮：胶囊里两枚圆形箭头 + 页码；不超过一页时整块不出现。 */
export function PagedPager({
  page,
  total,
  label,
  onPrev,
  onNext,
}: {
  page: number;
  total: number;
  label: string;
  onPrev: () => void;
  onNext: () => void;
}) {
  if (total <= 1) return null;
  const arrow =
    'grid h-6 w-6 place-items-center rounded-full text-muted transition-[color,background-color,transform,box-shadow] duration-150 enabled:hover:bg-brand-soft enabled:hover:text-brand enabled:active:scale-90 disabled:cursor-not-allowed disabled:opacity-25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/30';
  return (
    <div
      className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-surface p-1 shadow-[0_1px_2px_rgba(15,23,42,0.04)]"
      aria-label={`${label}分页`}
    >
      <button
        type="button"
        className={arrow}
        aria-label={`${label}上一页`}
        disabled={page <= 1}
        onClick={onPrev}
      >
        <IconChevronLeft size={14} />
      </button>
      <span
        className="min-w-[2.2rem] px-0.5 text-center text-[10.5px] tabular-nums text-faint"
        aria-live="polite"
        aria-label={`${label}当前页`}
      >
        <span className="font-semibold text-ink">{page}</span>
        <span className="px-1 text-faint/70">/</span>
        <span>{total}</span>
      </span>
      <button
        type="button"
        className={arrow}
        aria-label={`${label}下一页`}
        disabled={page >= total}
        onClick={onNext}
      >
        <IconChevronRight size={14} />
      </button>
    </div>
  );
}
