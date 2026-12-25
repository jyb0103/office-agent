/**
 * 顶栏「导入技能」合并入口。
 *
 * 原来顶栏并排两个按钮：「导入技能」（本地包）+「从 GitHub 导入」，
 * 加上「刷新」和「返回」，插件页右侧一共 4 个控件，1600 宽下挤成一排。
 * 两个动作的目标其实是一件事——往技能库里装东西，只是来源不同：
 *   · 本地技能包：手里已有文件夹 / .zip
 *   · GitHub 仓库：只有一个仓库地址
 * 合成一个按钮 + 两项菜单：右侧少一个控件，两个入口也都还在，
 * 文字顺带从「从 GitHub 导入」缩成「GitHub 仓库」。
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { IconChevronDown, IconExternal, IconFolder, IconPlus } from '../../../shared/ui/Icons';

const MENU_W = 232;
const GAP = 6;
const MARGIN = 8;

export function ImportMenu({
  onLocal,
  onGithub,
}: {
  onLocal: () => void;
  onGithub: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);
  const wrapRef = useRef<HTMLSpanElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  // 右对齐到按钮，越界时夹回视口
  useLayoutEffect(() => {
    if (!open) return;
    const rect = wrapRef.current?.getBoundingClientRect();
    if (!rect) return;
    const left = Math.min(Math.max(rect.right - MENU_W, MARGIN), window.innerWidth - MENU_W - MARGIN);
    setPos({ top: rect.bottom + GAP, left });
    menuRef.current?.focus({ preventScroll: true });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (wrapRef.current?.contains(target) || menuRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    const dismiss = () => setOpen(false);
    document.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    window.addEventListener('scroll', dismiss, true);
    window.addEventListener('resize', dismiss);
    return () => {
      document.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('scroll', dismiss, true);
      window.removeEventListener('resize', dismiss);
    };
  }, [open]);

  const pick = (run: () => void) => {
    setOpen(false);
    run();
  };

  const item =
    'flex w-full items-start gap-2 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-surface-sunken';

  return (
    <span ref={wrapRef} className="inline-flex">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="导入技能"
        title="导入技能"
        onClick={() => setOpen((v) => !v)}
        className="pill-surface inline-flex h-8 shrink-0 select-none items-center gap-1.5 rounded-full border border-line bg-surface px-3 text-mini font-medium whitespace-nowrap text-ink-soft transition-colors duration-150 hover:border-line-strong hover:bg-surface-hover hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand max-sm:px-2.5"
      >
        <IconPlus size={13} />
        {/* R132：<640 只留 + 图标（aria-label 兜底无障碍名称） */}
        <span className="max-sm:hidden">导入技能</span>
        <IconChevronDown
          size={12}
          className={`text-muted transition-transform max-sm:hidden ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open
        ? createPortal(
            <div
              ref={menuRef}
              role="menu"
              aria-label="导入技能"
              tabIndex={-1}
              style={{ top: pos?.top ?? 0, left: pos?.left ?? 0, width: MENU_W }}
              className="fixed z-[90] rounded-2xl border border-line bg-surface p-1 shadow-pop outline-none"
            >
              <button type="button" role="menuitem" onClick={() => pick(onLocal)} className={item}>
                <IconFolder size={14} className="mt-0.5 shrink-0 text-muted" />
                <span className="min-w-0">
                  <span className="block text-mini font-medium text-ink">本地技能包</span>
                  <span className="mt-0.5 block text-caption text-faint">选文件夹或 .zip</span>
                </span>
              </button>
              <button type="button" role="menuitem" onClick={() => pick(onGithub)} className={item}>
                <IconExternal size={14} className="mt-0.5 shrink-0 text-muted" />
                <span className="min-w-0">
                  <span className="block text-mini font-medium text-ink">GitHub 仓库</span>
                  <span className="mt-0.5 block text-caption text-faint">粘贴仓库地址，先审后装</span>
                </span>
              </button>
            </div>,
            document.body,
          )
        : null}
    </span>
  );
}
