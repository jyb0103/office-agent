import { useEffect, useRef, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../../../shared/config/feature-flags';
import { TASK_TEMPLATES } from '../../../shared/config/templates';
import { timeAgo } from '../../../shared/lib/format';
import {
  IconBook,
  IconCheck,
  IconChevronLeft,
  IconChevronRight,
  IconFile,
  IconInbox,
  IconList,
  IconPencil,
  IconPin,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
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
} from '../../../shared/ui/primitives';
import type { TaskTemplate } from '../../../shared/config/templates';
import type { ThreadSummary } from '../../../shared/types/api';

const TEMPLATE_ICON = {
  doc: IconFile,
  meeting: IconList,
  summary: IconSearch,
} as const;

const NAV_ICON = {
  settings: IconSettings,
  knowledge: IconBook,
  tasks: IconInbox,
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
  onTemplate: (template: TaskTemplate) => void;
  onRename: (threadId: string, title: string) => void;
  onTogglePin: (threadId: string, pinned: boolean) => void;
  onDelete: (threadId: string) => void;
  onSearch: (query: string) => void;
  onPage: (page: number) => void;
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
  onTemplate,
  onRename,
  onTogglePin,
  onDelete,
  onSearch,
  onPage,
}: SessionListProps) {
  const [query, setQuery] = useState('');
  const searchTimerRef = useRef<number | null>(null);
  const onSearchRef = useRef(onSearch);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  useEffect(() => {
    onSearchRef.current = onSearch;
  }, [onSearch]);

  // 搜索输入防抖：300ms 后调用服务端搜索（重置到第 1 页）
  // 注意只依赖 query，否则父组件每次渲染传入新回调会造成重复搜索、列表被旧关键词覆盖。
  useEffect(() => {
    if (searchTimerRef.current) window.clearTimeout(searchTimerRef.current);
    searchTimerRef.current = window.setTimeout(() => {
      onSearchRef.current(query.trim());
    }, 300);
    return () => {
      if (searchTimerRef.current) window.clearTimeout(searchTimerRef.current);
    };
  }, [query]);

  const pageCount = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));

  const navItems = NAV_ITEMS.filter((item) => FEATURE_FLAGS[item.key]);

  const submitRename = (threadId: string) => {
    const title = renameDraft.trim();
    if (title) onRename(threadId, title);
    setRenamingId(null);
  };

  return (
    <aside className="flex h-full w-rail shrink-0 flex-col border-r border-line bg-surface">
      <div className="space-y-2 p-3">
        <Button
          variant="primary"
          size="md"
          className="w-full"
          onClick={onNew}
          leading={<IconPlus size={15} />}
        >
          新建会话
        </Button>
        <div className="relative">
          <span className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-faint">
            <IconSearch size={13} />
          </span>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索会话"
            aria-label="搜索会话"
            className="h-7 w-full rounded-control border border-line bg-surface-soft pr-2 pl-7 text-caption text-ink placeholder:text-faint focus:border-brand-line focus:outline-none"
          />
        </div>
      </div>

      <div className="px-3">
        <SectionLabel className="mb-1">模板</SectionLabel>
        <div className="space-y-0.5">
          {TASK_TEMPLATES.map((template) => {
            const Icon = TEMPLATE_ICON[template.icon];
            return (
              <button
                key={template.id}
                type="button"
                onClick={() => onTemplate(template)}
                className="group flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left transition-colors hover:bg-surface-sunken"
                title={template.prompt}
              >
                <span className="flex h-5 w-5 items-center justify-center rounded-[4px] bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand">
                  <Icon size={12} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-mini font-medium text-ink-soft group-hover:text-ink">
                    {template.label}
                  </span>
                  <span className="block truncate text-caption text-faint">{template.hint}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="mt-4 flex min-h-0 flex-1 flex-col">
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
              <div className="text-caption text-muted">
                {query ? '没有匹配的会话' : '还没有会话'}
              </div>
              <div className="mt-1 text-caption text-faint">
                {query ? '换个关键词试试' : '发送第一条任务即可创建'}
              </div>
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
                        className={`relative w-full rounded-control px-2.5 py-2 text-left transition-colors ${
                          active
                            ? 'bg-brand-soft text-brand-strong'
                            : 'text-ink-soft hover:bg-surface-sunken'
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
                        <div className="mt-0.5 flex items-center gap-1 text-caption text-faint">
                          <span>{timeAgo(session.updated_at)}</span>
                          <span>·</span>
                          <span>{session.message_count} 条</span>
                          {session.artifact_count ? (
                            <Badge tone="neutral">{session.artifact_count} 产物</Badge>
                          ) : null}
                        </div>
                      </button>
                    )}

                    {!renaming ? (
                      <div
                        className={`absolute top-1.5 right-1 flex items-center gap-0.5 rounded-chip bg-surface/90 transition-opacity ${
                          confirming ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                        }`}
                      >
                        {confirming ? (
                          <>
                            <span className="px-1 text-caption text-danger">删除？</span>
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
                          </>
                        ) : (
                          <>
                            <IconButton
                              label="重命名会话"
                              className="h-6 w-6"
                              onClick={() => {
                                setRenamingId(session.thread_id);
                                setRenameDraft(session.title);
                                setConfirmDeleteId(null);
                              }}
                            >
                              <IconPencil size={12} />
                            </IconButton>
                            <IconButton
                              label={session.pinned ? '取消置顶' : '置顶会话'}
                              className={`h-6 w-6 ${session.pinned ? 'text-warn' : ''}`}
                              onClick={() =>
                                onTogglePin(session.thread_id, Boolean(session.pinned))
                              }
                            >
                              <IconPin size={12} />
                            </IconButton>
                            <IconButton
                              label="删除会话"
                              className="h-6 w-6 hover:text-danger"
                              onClick={() => setConfirmDeleteId(session.thread_id)}
                            >
                              <IconTrash size={12} />
                            </IconButton>
                          </>
                        )}
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {pageCount > 1 ? (
          <div className="flex items-center justify-between border-t border-line px-2 py-1.5 text-caption text-faint">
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

      <nav className="border-t border-line px-2 py-2">
        {navItems.map((item) => {
          const Icon = NAV_ICON[item.key];
          return (
            <NavLink
              key={item.key}
              to={item.path}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-control px-2 py-1.5 text-mini transition-colors ${
                  isActive
                    ? 'bg-surface-sunken font-medium text-ink'
                    : 'text-muted hover:bg-surface-sunken hover:text-ink'
                }`
              }
            >
              <Icon size={14} />
              <span className="flex-1">{item.label}</span>
              {!item.real ? <span className="text-caption text-faint">即将上线</span> : null}
            </NavLink>
          );
        })}
      </nav>
    </aside>
  );
}
