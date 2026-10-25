/**
 * 输入框里的「技能」弹层（第十二轮：技能不再占左栏）。
 *
 * 参考 WorkBuddy 的做法：就在输入框上方，一个小圆角面板，能勾选启用、能删、能导入。
 * 尺寸刻意压到 22rem —— 技能多了也能滚动，但不至于糊住半个屏幕；
 * 圆角用 rounded-2xl，边框一档浅描边，避免「方方正正的表格感」。
 */
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  IconChevronRight,
  IconPlus,
  IconSparkle,
  IconSpinner,
  IconX,
} from '../../../shared/ui/Icons';
import { IconButton } from '../../../shared/ui/primitives';
import type { SkillItem } from '../api';

export interface SkillsMenuProps {
  items: SkillItem[];
  status: 'loading' | 'ready' | 'error';
  promptChars: number;
  busyName: string | null;
  notice: string | null;
  onToggle: (name: string, enabled: boolean) => void;
  onRemove: (name: string) => void;
  onImport: (file: File) => void;
  disabled?: boolean;
}

export function SkillsMenu({
  items,
  status,
  promptChars,
  busyName,
  notice,
  onToggle,
  onRemove,
  onImport,
  disabled = false,
}: SkillsMenuProps) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  // 点外面 / Esc 收起（和左栏「更多」菜单同一套交互）
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const enabled = items.filter((item) => item.enabled).length;
  const importing = busyName === '__import__';

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="dialog"
        disabled={disabled}
        className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-caption transition-colors disabled:opacity-50 ${
          open
            ? 'border-brand-line bg-brand-soft text-brand-strong'
            : 'border-line bg-surface-soft text-ink-soft hover:border-brand-line hover:bg-surface-hover hover:text-ink'
        }`}
      >
        <IconSparkle size={12} className="shrink-0" />
        <span className="shrink-0">技能</span>
        {status === 'ready' && items.length > 0 ? (
          <span className="shrink-0 tabular-nums text-faint">
            {enabled}/{items.length}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          role="dialog"
          aria-label="技能"
          className="absolute bottom-full left-0 z-30 mb-2 w-[22rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-2xl border border-line bg-surface shadow-pop"
        >
          <header className="flex items-center gap-1.5 border-b border-line px-3 py-2">
            <IconSparkle size={13} className="shrink-0 text-brand" />
            <span className="text-caption font-semibold text-ink">技能</span>
            {status === 'ready' ? (
              <span className="text-caption text-faint">
                {enabled}/{items.length} 启用 · 提示词 {promptChars} 字
              </span>
            ) : null}
            <Link
              to="/skills"
              onClick={() => setOpen(false)}
              className="ml-auto flex shrink-0 items-center gap-0.5 rounded-full px-1.5 py-0.5 text-caption text-muted transition-colors hover:bg-surface-hover hover:text-ink"
            >
              管理
              <IconChevronRight size={11} />
            </Link>
          </header>

          <div className="max-h-[15rem] overflow-y-auto overscroll-contain">
            {status === 'loading' ? (
              <p className="px-3 py-6 text-center text-caption text-faint">正在读取技能…</p>
            ) : status === 'error' ? (
              <p className="px-3 py-6 text-center text-caption text-danger">
                读不到技能列表，检查后端是否在跑
              </p>
            ) : items.length === 0 ? (
              <p className="px-3 py-6 text-center text-caption text-faint">
                还没有技能，导入一个 SKILL.md 试试
              </p>
            ) : (
              items.map((skill) => (
                <div
                  key={skill.name}
                  className="group flex items-start gap-2 px-3 py-2 transition-colors hover:bg-surface-hover"
                >
                  <input
                    type="checkbox"
                    checked={skill.enabled}
                    disabled={busyName === skill.name}
                    onChange={(event) => onToggle(skill.name, event.target.checked)}
                    aria-label={`启用技能 ${skill.title}`}
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-[var(--color-brand)]"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-caption font-medium text-ink" title={skill.name}>
                      {skill.title}
                    </p>
                    <p className="mt-0.5 line-clamp-1 text-caption text-faint">
                      {skill.description || '没有写说明'}
                    </p>
                  </div>
                  {confirming === skill.name ? (
                    <span className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          setConfirming(null);
                          onRemove(skill.name);
                        }}
                        className="rounded-full bg-danger-soft px-1.5 py-0.5 text-[10px] font-medium text-danger"
                      >
                        删除
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirming(null)}
                        className="rounded-full px-1.5 py-0.5 text-[10px] text-muted hover:bg-surface-sunken"
                      >
                        取消
                      </button>
                    </span>
                  ) : (
                    <IconButton
                      label={`删除技能 ${skill.title}`}
                      className="h-5 w-5 shrink-0 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                      disabled={busyName === skill.name}
                      onClick={() => setConfirming(skill.name)}
                    >
                      <IconX size={11} />
                    </IconButton>
                  )}
                </div>
              ))
            )}
          </div>

          <footer className="flex items-center gap-2 border-t border-line px-3 py-2">
            <input
              ref={fileRef}
              type="file"
              accept=".md,.markdown"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = '';
                if (file) onImport(file);
              }}
            />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={importing}
              className="inline-flex items-center gap-1 rounded-full border border-line bg-surface-soft px-2.5 py-1 text-caption text-ink-soft transition-colors hover:border-brand-line hover:text-ink disabled:opacity-50"
            >
              {importing ? <IconSpinner size={11} /> : <IconPlus size={11} />}
              导入 SKILL.md
            </button>
            <span className="min-w-0 truncate text-caption text-faint">
              {notice ?? '启用后写进系统提示词，下一轮生效'}
            </span>
          </footer>
        </div>
      ) : null}
    </div>
  );
}
