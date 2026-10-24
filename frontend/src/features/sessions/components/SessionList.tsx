import { useEffect, useRef, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../../../shared/config/feature-flags';
import { TASK_TEMPLATES } from '../../../shared/config/templates';
import { timeAgo } from '../../../shared/lib/format';
import {
  addUserTemplate,
  loadUserTemplates,
  MAX_LABEL_LENGTH,
  MAX_PROMPT_LENGTH,
  removeUserTemplate,
} from '../../../shared/lib/user-templates';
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
  IconTrash,
  IconWand,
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
import type { TaskTemplate } from '../../../shared/config/templates';
import type { UserTemplate } from '../../../shared/lib/user-templates';
import type { ThreadSummary } from '../../../shared/types/api';
import type { ReactNode } from 'react';

const TEMPLATE_ICON = {
  doc: IconFile,
  meeting: IconList,
  summary: IconBook,
  user: IconWand,
} as const;

const NAV_ICON = {
  settings: IconSettings,
  knowledge: IconBook,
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
  onPage: (page: number) => void;
}

/** 会话条目操作菜单（⋮）：置顶 / 重命名 / 删除，点面板外自动收起。 */
function SessionRowMenu({
  pinned,
  onTogglePin,
  onRename,
  onDelete,
}: {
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
          className="absolute top-7 right-0 z-20 w-[8rem] overflow-hidden rounded-control border border-line bg-surface py-1 shadow-pop"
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
          </button>
        </div>
      ) : null}
    </div>
  );
}

/** 用户自定义模板：行内添加表单（名称 + 提示词）。 */
function AddTemplateForm({
  onCancel,
  onSave,
}: {
  onCancel: () => void;
  onSave: (label: string, prompt: string) => void;
}) {
  const [label, setLabel] = useState('');
  const [prompt, setPrompt] = useState('');
  const valid = label.trim().length > 0 && prompt.trim().length > 0;

  return (
    <div className="space-y-1.5 rounded-control border border-brand-line bg-surface p-2">
      <input
        value={label}
        onChange={(event) => setLabel(event.target.value)}
        placeholder={`模板名称（${MAX_LABEL_LENGTH} 字内）`}
        maxLength={MAX_LABEL_LENGTH}
        aria-label="模板名称"
        className="h-7 w-full rounded-control border border-line bg-surface-soft px-2 text-caption text-ink placeholder:text-faint focus:border-brand focus:outline-none"
      />
      <textarea
        value={prompt}
        onChange={(event) => setPrompt(event.target.value)}
        placeholder="提示词，如：把这份材料整理成…"
        rows={2}
        maxLength={MAX_PROMPT_LENGTH}
        aria-label="模板提示词"
        className="w-full resize-none rounded-control border border-line bg-surface-soft px-2 py-1 text-caption text-ink placeholder:text-faint focus:border-brand focus:outline-none"
      />
      <div className="flex items-center justify-end gap-1">
        <Button variant="ghost" size="sm" onClick={onCancel}>
          取消
        </Button>
        <Button variant="primary" size="sm" disabled={!valid} onClick={() => onSave(label, prompt)}>
          保存
        </Button>
      </div>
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
  onTemplate,
  onRename,
  onTogglePin,
  onDelete,
  onPage,
}: SessionListProps) {
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [userTemplates, setUserTemplates] = useState<UserTemplate[]>(() => loadUserTemplates());
  const [addingTemplate, setAddingTemplate] = useState(false);

  const pageCount = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));

  const navItems = NAV_ITEMS.filter((item) => FEATURE_FLAGS[item.key]);

  const submitRename = (threadId: string) => {
    const title = renameDraft.trim();
    if (title) onRename(threadId, title);
    setRenamingId(null);
  };

  const renderTemplateRow = (
    key: string,
    icon: (typeof TEMPLATE_ICON)[keyof typeof TEMPLATE_ICON],
    label: string,
    hint: string,
    onClick: () => void,
    trailing?: ReactNode,
  ) => {
    const Icon = icon;
    return (
      <div key={key} className="group relative">
        <Tooltip label={hint} side="top">
          <button
            type="button"
            onClick={onClick}
            className="flex w-full items-center gap-2 rounded-control py-1 pr-6 pl-2 text-left transition-colors hover:bg-surface-hover"
          >
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand">
              <Icon size={12} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-mini font-medium text-ink-soft group-hover:text-ink">
                {label}
              </span>
              <span className="block truncate text-caption text-faint">{hint}</span>
            </span>
          </button>
        </Tooltip>
        {trailing}
      </div>
    );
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

      <div className="px-3">
        <SectionLabel className="mb-1">模板</SectionLabel>
        <div className="space-y-0.5">
          {TASK_TEMPLATES.map((template) =>
            renderTemplateRow(
              template.id,
              TEMPLATE_ICON[template.icon],
              template.label,
              template.hint,
              () => onTemplate(template),
            ),
          )}

          {userTemplates.map((template) =>
            renderTemplateRow(
              template.id,
              TEMPLATE_ICON.user,
              template.label,
              template.prompt,
              () =>
                onTemplate({
                  id: template.id,
                  label: template.label,
                  hint: template.prompt,
                  icon: 'user',
                  prompt: template.prompt,
                }),
              <IconButton
                label={`删除模板「${template.label}」`}
                className="absolute top-1/2 right-0 h-6 w-6 -translate-y-1/2 opacity-0 transition-opacity group-hover:opacity-100 hover:text-danger"
                onClick={() => setUserTemplates(removeUserTemplate(template.id))}
              >
                <IconX size={11} />
              </IconButton>,
            ),
          )}

          {addingTemplate ? (
            <AddTemplateForm
              onCancel={() => setAddingTemplate(false)}
              onSave={(label, prompt) => {
                setUserTemplates(addUserTemplate(label, prompt));
                setAddingTemplate(false);
              }}
            />
          ) : (
            <button
              type="button"
              onClick={() => setAddingTemplate(true)}
              className="flex w-full items-center gap-2 rounded-control border border-dashed border-line-strong py-1 pr-2 pl-2 text-left transition-colors hover:border-brand-line hover:bg-brand-soft/40"
            >
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] bg-surface-sunken text-muted">
                <IconPlus size={12} />
              </span>
              <span className="text-caption text-muted">添加个人模板</span>
            </button>
          )}
        </div>
      </div>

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

      {/* 底部导航：紧凑图标坞，避免占用过多纵向空间（最近会话占大头） */}
      <nav className="grid grid-cols-4 gap-0.5 border-t border-line px-1.5 py-1.5">
        {navItems.map((item) => {
          const Icon = NAV_ICON[item.key];
          return (
            <Tooltip
              key={item.key}
              side="top"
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
                  {item.label}
                </span>
                {!item.real ? (
                  <span className="w-full truncate text-center text-[0.625rem] leading-tight text-faint">
                    即将上线
                  </span>
                ) : null}
              </NavLink>
            </Tooltip>
          );
        })}
      </nav>
    </aside>
  );
}
