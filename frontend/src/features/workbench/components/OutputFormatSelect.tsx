/**
 * 产物格式选择器（自绘下拉）。
 *
 * 为什么不用原生 `<select>`：Windows / Chromium 的展开弹层由系统绘制，
 * 选项高亮是直角深灰块，CSS 无法圆角化。这里用 button + portal 列表自绘，
 * 选中项用圆角浅底 + 勾选标记，整体与工作台的圆角风格保持一致。
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { IconCheck, IconChevronDown, IconFile } from '../../../shared/ui/Icons';
import type { OutputFormat } from '../../../shared/config/output-formats';
import type { KeyboardEvent } from 'react';

export interface FormatOption {
  format: OutputFormat;
  label: string;
  /** 附加说明，例如「默认·同素材」 */
  note?: string;
}

const GAP = 6;
const MARGIN = 8;
const MIN_WIDTH = 208;

export function OutputFormatSelect({
  value,
  items,
  disabled = false,
  onChange,
  ariaLabel = '产物格式',
  hint,
}: {
  value: OutputFormat;
  items: FormatOption[];
  disabled?: boolean;
  onChange: (format: OutputFormat) => void;
  ariaLabel?: string;
  /** 弹层底部的说明文案；放这里而不是 hover 提示，避免与展开的列表互相遮挡 */
  hint?: string;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pos, setPos] = useState<{
    top: number;
    left: number;
    width: number;
    above: boolean;
  } | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const current = items.find((item) => item.format === value) ?? items[0];

  const place = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const width = Math.max(rect.width, MIN_WIDTH);
    const height = listRef.current?.offsetHeight ?? 0;
    const spaceBelow = window.innerHeight - rect.bottom;
    const above = spaceBelow < height + GAP + MARGIN && rect.top > spaceBelow;
    const left = Math.min(Math.max(rect.left, MARGIN), window.innerWidth - width - MARGIN);
    setPos({ top: above ? rect.top - GAP : rect.bottom + GAP, left, width, above });
  }, []);

  const openList = useCallback(() => {
    const index = items.findIndex((item) => item.format === value);
    setActive(index >= 0 ? index : 0);
    setOpen(true);
  }, [items, value]);

  // 首次打开时列表还没高度：布局阶段再量一次，用于判定是否需要向上翻面
  useLayoutEffect(() => {
    if (!open) return;
    place();
    listRef.current?.focus({ preventScroll: true });
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || listRef.current?.contains(target)) return;
      setOpen(false);
    };
    const onDismiss = () => setOpen(false);
    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('scroll', onDismiss, true);
    window.addEventListener('resize', onDismiss);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('scroll', onDismiss, true);
      window.removeEventListener('resize', onDismiss);
    };
  }, [open]);

  const choose = (format: OutputFormat) => {
    onChange(format);
    setOpen(false);
    triggerRef.current?.focus({ preventScroll: true });
  };

  const onListKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape' || event.key === 'Tab') {
      setOpen(false);
      triggerRef.current?.focus({ preventScroll: true });
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((index) => (index + 1) % items.length);
      return;
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((index) => (index - 1 + items.length) % items.length);
      return;
    }
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      const picked = items[active];
      if (picked) choose(picked.format);
    }
  };

  if (!current) return null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : openList())}
        className="flex h-7 max-w-[200px] items-center gap-1 rounded-full border border-line bg-surface px-2 text-caption text-ink-soft transition-colors hover:bg-surface-soft disabled:opacity-60"
      >
        <IconFile size={11} className="shrink-0" />
        <span className="truncate">{current.label}</span>
        <IconChevronDown
          size={11}
          className={`shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open
        ? createPortal(
            <div
              ref={listRef}
              role="listbox"
              aria-label={ariaLabel}
              tabIndex={-1}
              onKeyDown={onListKeyDown}
              style={{
                top: pos?.top ?? 0,
                left: pos?.left ?? 0,
                width: pos?.width ?? MIN_WIDTH,
              }}
              className={`fixed z-[90] overflow-hidden rounded-2xl border border-line bg-surface p-1 shadow-pop outline-none ${
                pos?.above ? '-translate-y-full' : ''
              }`}
            >
              {items.map((item, index) => {
                const selected = item.format === value;
                const highlighted = index === active;
                return (
                  <button
                    key={item.format}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    onMouseEnter={() => setActive(index)}
                    onClick={() => choose(item.format)}
                    className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-caption transition-colors ${
                      highlighted ? 'bg-surface-sunken text-ink' : 'text-ink-soft'
                    }`}
                  >
                    <span className="flex-1 truncate">
                      {item.label}
                      {item.note ? <span className="ml-1 text-faint">{item.note}</span> : null}
                    </span>
                    {selected ? <IconCheck size={12} className="shrink-0 text-brand" /> : null}
                  </button>
                );
              })}
              {hint ? (
                <p className="mt-1 border-t border-line/70 px-2.5 pt-1.5 pb-1 text-caption text-faint">
                  {hint}
                </p>
              ) : null}
            </div>,
            document.body,
          )
        : null}
    </>
  );
}
