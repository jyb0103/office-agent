import { useEffect, useRef, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../../../shared/config/feature-flags';
import { timeAgo } from '../../../shared/lib/format';
import {
  IconBook,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconDots,
  IconFile,
  IconList,
  IconPencil,
  IconPin,
  IconPlus,
  IconRefresh,
  IconSettings,
  IconSparkle,
  IconTrash,
  IconX,
} from '../../../shared/ui/Icons';
import {
  Badge,
  Button,
  CardError,
  IconButton,
  SectionLabel,
  Skeleton,
  Tooltip,
} from '../../../shared/ui/primitives';
import type { ThreadSummary } from '../../../shared/types/api';
import type { ReactNode } from 'react';

const NAV_ICON = {
  settings: IconSettings,
  knowledge: IconBook,
  skills: IconSparkle,
  artifacts: IconFile,
  audit: IconList,
} as const;

export interface SessionListProps {
  sessions: ThreadSummary[];
  sessionsStatus: 'idle' | 'loading' | 'ready' | 'error';
  sessionsError: string | null;
  activeThreadId: string | null;
  total: number;
  page: number;
  pageSize: number;
  onNew: () => void;
  onSelect: (threadId: string) => void;
  onRetry: () => void;
  onRename: (threadId: string, title: string) => void;
  onTogglePin: (threadId: string, pinned: boolean) => void;
  onDelete: (threadId: string) => void;
  onPage: (page: number) => void;
  /** 项目区插槽：放在「新建会话」与「最近会话」之间，由工作台注入。 */
  projectsSlot?: ReactNode;
  /** 技能摘要插槽：放在会话列表与底部导航之间。 */
  skillsSlot?: ReactNode;
}

/** 会话条目操作菜单（⋮）：置顶 / 重命名 / 删除，点面板外自动收起。 */
function SessionRowMenu({
  title,
  pinned,
  onTogglePin,
  onRename,
  onDelete,
}: {
  title: string;
  pinned: boolean;
  onTogglePin: () => void;
  onRename: () => void;
  onDelete: () => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    // 捕获阶段监听：面板内任何点击（含其它条目）都先关菜单
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const itemClass =
    'flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-caption text-ink-soft transition-colors hover:bg-surface-hover';
  const shortcutClass = 'ml-auto shrink-0 font-mono text-[10px] text-faint';

  return (
    <div ref={rootRef} className="relative">
      <IconButton
        label="更多操作"
        className={`h-6 w-6 ${open ? 'bg-surface-sunken text-ink' : ''}`}
        onClick={() => setOpen((value) => !value)}
      >
        <IconDots size={13} />
      </IconButton>
      {open ? (
        <div
          role="menu"
          className="absolute top-7 right-0 z-20 w-[10.5rem] overflow-hidden rounded-control border border-line bg-surface py-1 shadow-pop"
        >
          <button
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              setOpen(false);
              onTogglePin();
            }}
          >
            <IconPin size={12} className={pinned ? 'text-warn' : 'text-muted'} />
            {pinned ? '取消置顶' : '置顶'}
            <span className={shortcutClass}>Ctrl+Shift+P</span>
          </button>
          <button
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              setOpen(false);
              onRename();
            }}
          >
            <IconPencil size={12} className="text-muted" />
            重命名
            <span className={shortcutClass}>Ctrl+Shift+R</span>
          </button>
          <button
            type="button"
            role="menuitem"
            className={itemClass}
            onClick={() => {
              setOpen(false);
              void navigator.clipboard?.writeText(title).catch(() => undefined);
            }}
          >
            <IconFile size={12} className="text-muted" />
            复制标题
          </button>
          <div className="my-1 border-t border-line" />
          <button
            type="button"
            role="menuitem"
            className={`${itemClass} text-danger hover:bg-danger-soft`}
            onClick={() => {
              setOpen(false);
              onDelete();
            }}
          >
            <IconTrash size={12} />
            删除
            <span className={shortcutClass}>Ctrl+D</span>
          </button>
        </div>
      ) : null}
    </div>
  );
}

export function SessionList({
  sessions,
  sessionsStatus,
  sessionsError,
  activeThreadId,
  total,
  page,
  pageSize,
  onNew,
  onSelect,
  onRetry,
  onRename,
  onTogglePin,
  onDelete,
  onPage,
  projectsSlot,
  skillsSlot,
}: SessionListProps) {
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!moreOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!moreRef.current?.contains(event.target as Node)) setMoreOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMoreOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown, true);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [moreOpen]);

  const pageCount = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));
  const activeSession = sessions.find((session) => session.thread_id === activeThreadId);

  /**
   * 会话快捷键（菜单里标了就得真的能用）：
   * Ctrl+Shift+P 置顶 / Ctrl+Shift+R 重命名 / Ctrl+D 删除确认。
   * 焦点在输入框里时一律不拦，否则会抢掉用户打字时的按键。
   */
  useEffect(() => {
    if (!activeSession) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (!event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || target?.isContentEditable) return;

      const key = event.key.toLowerCase();
      if (event.shiftKey && key === 'p') {
        event.preventDefault();
        onTogglePin(activeSession.thread_id, !activeSession.pinned);
        return;
      }
      if (event.shiftKey && key === 'r') {
        event.preventDefault();
        setRenamingId(activeSession.thread_id);
        setRenameDraft(activeSession.title);
        return;
      }
      if (!event.shiftKey && key === 'd') {
        event.preventDefault();
        setConfirmDeleteId(activeSession.thread_id);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeSession, onTogglePin]);

  const navItems = NAV_ITEMS.filter((item) => FEATURE_FLAGS[item.key]);
  // 常用三项留在坞里，其余收进「更多」：与参考软件的「更多」分级一致
  const primaryKeys = ['artifacts', 'skills', 'settings'] as const;
  const primaryItems = primaryKeys
    .map((key) => navItems.find((item) => item.key === key))
    .filter((item): item is (typeof navItems)[number] => Boolean(item));
  const moreItems = navItems.filter(
    (item) => !(primaryKeys as readonly string[]).includes(item.key),
  );

  const submitRename = (threadId: string) => {
    const title = renameDraft.trim();
    if (title) onRename(threadId, title);
    setRenamingId(null);
  };

  return (
    <aside className="flex h-full w-rail shrink-0 flex-col border-r border-line bg-surface">
      <div className="px-3 pt-2.5 pb-2">
        <Button
          variant="primary"
          size="sm"
          className="w-full"
          onClick={onNew}
          leading={<IconPlus size={14} />}
        >
          新建会话
        </Button>
      </div>

      {projectsSlot}

      <div className="mt-3 flex min-h-0 flex-1 flex-col">
        <div className="flex items-center justify-between px-3">
          <SectionLabel>
            最近会话
            {total > 0 ? <span className="ml-1 font-normal text-faint">{total}</span> : null}
          </SectionLabel>
          <IconButton label="刷新会话列表" className="h-6 w-6" onClick={onRetry}>
            <IconRefresh size={12} />
          </IconButton>
        </div>

        <div className="mt-1 min-h-0 flex-1 overflow-y-auto px-2 pb-2">
          {sessionsStatus === 'loading' && sessions.length === 0 ? (
            <div className="space-y-2 px-1 py-1">
              {[0, 1, 2].map((index) => (
                <div key={index} className="space-y-1">
                  <Skeleton className="h-3 w-4/5" />
                  <Skeleton className="h-2.5 w-2/5" />
                </div>
              ))}
            </div>
          ) : sessionsStatus === 'error' ? (
            <CardError message={sessionsError ?? '会话加载失败'} onRetry={onRetry} />
          ) : sessions.length === 0 ? (
            <div className="rounded-control border border-dashed border-line px-2.5 py-4 text-center">
              <div className="text-caption text-muted">还没有会话</div>
              <div className="mt-1 text-caption text-faint">发送第一条任务即可创建</div>
            </div>
          ) : (
            <ul className="space-y-0.5">
              {sessions.map((session) => {
                const active = session.thread_id === activeThreadId;
                const renaming = renamingId === session.thread_id;
                const confirming = confirmDeleteId === session.thread_id;
                return (
                  <li key={session.thread_id} className="group relative">
                    {renaming ? (
                      <div className="flex items-center gap-1 rounded-control border border-brand-line bg-surface px-1.5 py-1">
                        <input
                          value={renameDraft}
                          onChange={(event) => setRenameDraft(event.target.value)}
                          onKeyDown={(event) => {
                            if (event.key === 'Enter') submitRename(session.thread_id);
                            if (event.key === 'Escape') setRenamingId(null);
                          }}
                          aria-label="会话标题"
                          className="h-6 min-w-0 flex-1 rounded-[4px] border border-line px-1.5 text-caption text-ink focus:border-brand focus:outline-none"
                        />
                        <IconButton
                          label="保存标题"
                          className="h-6 w-6 text-ok"
                          onClick={() => submitRename(session.thread_id)}
                        >
                          <IconCheck size={12} />
                        </IconButton>
                        <IconButton
                          label="取消重命名"
                          className="h-6 w-6"
                          onClick={() => setRenamingId(null)}
                        >
                          <IconX size={12} />
                        </IconButton>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onSelect(session.thread_id)}
                        className={`w-full rounded-control px-2.5 py-2 pr-7 text-left transition-colors ${
                          active
                            ? 'bg-brand-soft text-brand-strong'
                            : 'text-ink-soft hover:bg-surface-hover'
                        }`}
                      >
                        {active ? (
                          <span className="absolute top-1.5 bottom-1.5 left-0 w-[3px] rounded-full bg-brand" />
                        ) : null}
                        <div className="flex items-center gap-1">
                          {session.pinned ? (
                            <IconPin size={11} className="shrink-0 text-warn" />
                          ) : null}
                          <div className="truncate text-mini font-medium">
                            {session.title || '未命名会话'}
                          </div>
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1 text-caption text-faint">
                          <span>{timeAgo(session.updated_at)}</span>
                          <span>·</span>
                          <span>{session.message_count} 条</span>
                          {session.artifact_count ? (
                            <Badge tone="neutral">{session.artifact_count} 产物</Badge>
                          ) : null}
                        </div>
                      </button>
                    )}

                    {renaming ? null : (
                      <div className="absolute top-1 right-0.5">
                        {confirming ? (
                          <div className="flex items-center gap-0.5 rounded-chip bg-surface/95 px-1 py-0.5 shadow-card">
                            <span className="px-0.5 text-caption text-danger">删除？</span>
                            <IconButton
                              label="确认删除会话"
                              className="h-6 w-6 text-danger"
                              onClick={() => {
                                onDelete(session.thread_id);
                                setConfirmDeleteId(null);
                              }}
                            >
                              <IconCheck size={12} />
                            </IconButton>
                            <IconButton
                              label="取消删除"
                              className="h-6 w-6"
                              onClick={() => setConfirmDeleteId(null)}
                            >
                              <IconX size={12} />
                            </IconButton>
                          </div>
                        ) : (
                          <div className="opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                            <SessionRowMenu
                              title={session.title}
                              pinned={Boolean(session.pinned)}
                              onTogglePin={() => onTogglePin(session.thread_id, !session.pinned)}
                              onRename={() => {
                                setRenamingId(session.thread_id);
                                setRenameDraft(session.title);
                                setConfirmDeleteId(null);
                              }}
                              onDelete={() => setConfirmDeleteId(session.thread_id)}
                            />
                          </div>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {pageCount > 1 ? (
          <div className="flex shrink-0 items-center justify-between border-t border-line px-2 py-1.5 text-caption text-faint">
            <IconButton
              label="上一页"
              className="h-6 w-6"
              disabled={page <= 1}
              onClick={() => onPage(Math.max(1, page - 1))}
            >
              <IconChevronLeft size={12} />
            </IconButton>
            <span>
              第 {page}/{pageCount} 页 · {total} 个
            </span>
            <IconButton
              label="下一页"
              className="h-6 w-6"
              disabled={page >= pageCount}
              onClick={() => onPage(Math.min(pageCount, page + 1))}
            >
              <IconChevronRight size={12} />
            </IconButton>
          </div>
        ) : null}
      </div>

      {skillsSlot}

      {/* 底部导航：三个常用入口 + 「更多」弹出菜单。
          以前是 5 格平铺，设置/知识库/用量挤在一行把字压得很小；现在按使用频率分级。 */}
      <nav
        className="relative flex items-stretch gap-0.5 border-t border-line px-1.5 py-1.5"
        aria-label="功能导航"
      >
        {primaryItems.map((item) => {
          const Icon = NAV_ICON[item.key];
          return (
            <Tooltip
              key={item.key}
              side="top"
              className="block flex-1"
              label={item.real ? item.description : `${item.description}（即将上线）`}
            >
              <NavLink
                to={item.path}
                className={({ isActive }) =>
                  `flex w-full flex-col items-center gap-0.5 rounded-control py-1 transition-colors ${
                    isActive
                      ? 'bg-brand-soft font-medium text-brand-strong'
                      : item.real
                        ? 'text-muted hover:bg-surface-hover hover:text-ink'
                        : 'text-faint hover:bg-surface-hover'
                  }`
                }
              >
                <Icon size={15} />
                <span className="w-full truncate text-center text-caption font-medium leading-tight">
                  {item.short ?? item.label}
                </span>
              </NavLink>
            </Tooltip>
          );
        })}

        <div className="relative flex-1" ref={moreRef}>
          <button
            type="button"
            aria-haspopup="menu"
            aria-expanded={moreOpen}
            onClick={() => setMoreOpen((value) => !value)}
            className={`flex w-full flex-col items-center gap-0.5 rounded-control py-1 transition-colors ${
              moreOpen
                ? 'bg-brand-soft text-brand-strong'
                : 'text-muted hover:bg-surface-hover hover:text-ink'
            }`}
          >
            <IconList size={15} />
            <span className="w-full truncate text-center text-caption font-medium leading-tight">
              更多
            </span>
          </button>
          {moreOpen ? (
            <div
              role="menu"
              className="absolute right-0 bottom-full z-30 mb-1 w-[10.5rem] overflow-hidden rounded-control border border-line bg-surface py-1 shadow-pop"
            >
              {moreItems.map((item) => {
                const Icon = NAV_ICON[item.key];
                return (
                  <NavLink
                    key={item.key}
                    to={item.path}
                    role="menuitem"
                    onClick={() => setMoreOpen(false)}
                    className="flex w-full items-center gap-2 px-2.5 py-1.5 text-caption text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
                  >
                    <Icon size={12} className="text-muted" />
                    {item.label}
                    {item.real ? null : (
                      <span className="ml-auto text-[10px] text-faint">即将上线</span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ) : null}
        </div>
      </nav>
    </aside>
  );
}
