/**
 * 详情阅读器（职责）：把「查看详细」类弹窗统一成「左目录 + 右正文」两栏。
 *
 * 参考知识库详情的读法：左边是这份内容的框架——先是概览、适用场景，
 * 再往下是一层层小标题；点一条就跳到右边对应段落。两栏各自滚动：
 * 右边读到哪里，左边目录原地不动，表头与页脚也始终可见。
 *
 * 高度只给上限、不给死高度：内容短时弹窗自然收窄（不留一大片空白），
 * 长到上限就停住，超出部分在右栏内部纵向滚动，弹窗不会越撑越高。
 * 需要看长文时用弹窗右上角的「全屏」，全屏下这一栏吃掉整个窗口高度，滚动仍在栏内。
 */
import { useCallback, useEffect, useRef, useState } from 'react';

export interface ReaderItem {
  id: string;
  title: string;
  /** 2 级标题缩进一档：目录里能看出「哪几节属于上一节」 */
  level?: 2 | 3;
}

/** 跳到某节时，标题上方留出的呼吸空间 */
const JUMP_PAD = 10;

/** 改滚动容器的位置；jsdom 里没有 scrollTo，退回直接写 scrollTop */
function scrollTo(container: HTMLElement, top: number, smooth: boolean) {
  if (typeof container.scrollTo === 'function') {
    container.scrollTo({ top, behavior: smooth ? 'smooth' : 'auto' });
    return;
  }
  container.scrollTop = top;
}

/** 目录项 id 都是自己生成的短横线串；老环境没有 CSS.escape 时直接拼 */
function byId(container: HTMLElement, id: string): HTMLElement | null {
  const escaped = typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(id) : id;
  return container.querySelector<HTMLElement>(`#${escaped}`);
}

export function DetailReader({
  items,
  navLabel,
  ariaLabel,
  heightClassName,
  className = '',
  children,
}: {
  items: ReaderItem[];
  /** 左栏顶部的分组名，如「本技能目录」 */
  navLabel: string;
  /** 目录列表的 aria-label（读屏与测试用） */
  ariaLabel: string;
  /** 高度档：普通弹窗给 clamp(...)，全屏给 h-full */
  heightClassName: string;
  className?: string;
  children: React.ReactNode;
}) {
  const [activeId, setActiveId] = useState(items[0]?.id ?? '');
  const bodyRef = useRef<HTMLDivElement>(null);
  const nodeMapRef = useRef(new Map<string, HTMLElement>());
  /** 目录内容的稳定指纹：父组件每次渲染都会重建 items 数组，按数组引用清除滚动会把位置弹回顶部 */
  const key = items.map((item) => item.id).join('|');

  /** 跳到某节：改滚动容器的 scrollTop，而不是 window 锚点。
   *  弹窗里用 `#id` 跳转只会改地址栏、正文不动（知识库详情踩过这个坑）。 */
  const jumpTo = useCallback((id: string) => {
    const container = bodyRef.current;
    const target = container ? byId(container, id) : null;
    if (!container || !target) return;
    scrollTo(container, Math.max(0, target.offsetTop - JUMP_PAD), true);
    setActiveId(id);
  }, []);

  // 目录/内容换了一份（换了技能、换了插件）才回到顶部，普通渲染不打断阅读位置
  useEffect(() => {
    const container = bodyRef.current;
    const map = new Map<string, HTMLElement>();
    if (container) {
      for (const item of items) {
        const node = byId(container, item.id);
        if (node) map.set(item.id, node);
      }
    }
    nodeMapRef.current = map;
    setActiveId(items[0]?.id ?? '');
    if (container) scrollTo(container, 0, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 只看目录指纹与正文节点，items 每次渲染都是新数组
  }, [key]);

  /** 滚动时高亮「当前读到的那一节」：以标题越过栏顶 1/3 处为准 */
  const onScroll = () => {
    const container = bodyRef.current;
    if (!container) return;
    const line = container.scrollTop + container.clientHeight / 3;
    let current = items[0]?.id ?? '';
    for (const item of items) {
      const node = nodeMapRef.current.get(item.id);
      if (node && node.offsetTop <= line) current = item.id;
    }
    setActiveId((prev) => (prev === current ? prev : current));
  };

  return (
    <div
      className={`flex min-h-0 flex-col gap-3 md:flex-row ${heightClassName} ${className}`}
    >
      <nav className="flex min-h-0 flex-col overflow-hidden rounded-control border border-line bg-surface-sunken/40 md:w-52 md:shrink-0">
        <div className="shrink-0 border-b border-line px-3 py-1.5 text-[calc(10.5px*var(--font-scale))] font-medium tracking-wide text-faint">
          {navLabel}
        </div>
        <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto p-1" aria-label={ariaLabel}>
          {items.map((item) => {
            const on = item.id === activeId;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => jumpTo(item.id)}
                  aria-current={on ? 'true' : undefined}
                  className={`flex w-full items-start gap-1.5 rounded-control px-2 py-1.5 text-left text-caption leading-snug transition-colors ${
                    on
                      ? 'bg-brand-soft font-medium text-brand-strong shadow-[inset_2px_0_0_var(--color-brand)]'
                      : 'text-ink-soft hover:bg-surface-hover hover:text-ink'
                  } ${item.level === 3 ? (on ? 'pl-5' : 'pl-5 text-muted') : ''}`}
                >
                  <span
                    className={`mt-[7px] h-1 w-1 shrink-0 rounded-full ${on ? 'bg-brand' : 'bg-line-strong'}`}
                  />
                  <span className="min-w-0">{item.title}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </nav>

      <div
        ref={bodyRef}
        onScroll={onScroll}
        className="doc-body min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain rounded-control border border-line bg-surface px-4 py-3"
      >
        {children}
      </div>
    </div>
  );
}
