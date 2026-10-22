import { NavLink } from 'react-router-dom';
import type { ThreadSummary } from '../../types/api';
import type { TaskTemplate } from '../../config/templates';
import { TASK_TEMPLATES } from '../../config/templates';
import { FEATURE_FLAGS, PLACEHOLDER_NAV } from '../../config/featureFlags';
import { timeAgo } from '../../lib/format';
import { Badge, Button, CardError, IconButton, SectionLabel, Skeleton } from '../ui/primitives';
import {
  IconBook,
  IconFile,
  IconInbox,
  IconList,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
} from '../ui/Icons';

const TEMPLATE_ICON = {
  doc: IconFile,
  meeting: IconList,
  summary: IconSearch,
} as const;

const NAV_ICON = {
  settings: IconSettings,
  knowledge: IconBook,
  tasks: IconInbox,
} as const;

export function SessionList({
  sessions,
  sessionsStatus,
  sessionsError,
  activeThreadId,
  onNew,
  onSelect,
  onRetry,
  onTemplate,
}: {
  sessions: ThreadSummary[];
  sessionsStatus: 'idle' | 'loading' | 'ready' | 'error';
  sessionsError: string | null;
  activeThreadId: string | null;
  onNew: () => void;
  onSelect: (threadId: string) => void;
  onRetry: () => void;
  onTemplate: (template: TaskTemplate) => void;
}) {
  const navItems = PLACEHOLDER_NAV.filter((item) => FEATURE_FLAGS[item.key]);

  return (
    <aside className="flex h-full w-rail shrink-0 flex-col border-r border-line bg-surface">
      <div className="p-3">
        <Button variant="primary" size="md" className="w-full" onClick={onNew} leading={<IconPlus size={15} />}>
          新建会话
        </Button>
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
          <SectionLabel>最近会话</SectionLabel>
          <IconButton label="刷新会话列表" className="h-6 w-6" onClick={onRetry}>
            <IconRefresh size={12} />
          </IconButton>
        </div>

        <div className="mt-1 min-h-0 flex-1 overflow-y-auto px-2 pb-2">
          {sessionsStatus === 'loading' ? (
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
                return (
                  <li key={session.thread_id}>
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
                      <div className="truncate text-mini font-medium">{session.title || '未命名会话'}</div>
                      <div className="mt-0.5 flex items-center gap-1 text-caption text-faint">
                        <span>{timeAgo(session.updated_at)}</span>
                        {typeof session.message_count === 'number' ? (
                          <>
                            <span>·</span>
                            <span>{session.message_count} 条</span>
                          </>
                        ) : null}
                        {session.artifact_count ? <Badge tone="neutral">{session.artifact_count} 产物</Badge> : null}
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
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
                  isActive ? 'bg-surface-sunken font-medium text-ink' : 'text-muted hover:bg-surface-sunken hover:text-ink'
                }`
              }
            >
              <Icon size={14} />
              <span className="flex-1">{item.label}</span>
              <span className="text-caption text-faint">即将上线</span>
            </NavLink>
          );
        })}
      </nav>
    </aside>
  );
}
