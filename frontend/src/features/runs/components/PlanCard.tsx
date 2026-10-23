import { useMemo, useState } from 'react';
import {
  IconCheckCircle,
  IconChevronDown,
  IconCircle,
  IconList,
  IconSpinner,
  IconX,
} from '../../../shared/ui/Icons';
import { Badge, Card, CardEmpty, CardError, CardLoading } from '../../../shared/ui/primitives';
import type { TodoStatus } from '../../../shared/types/events';
import type { PlanSnapshot } from '../../../shared/types/view';

function TodoIcon({ status }: { status: TodoStatus }) {
  switch (status) {
    case 'completed':
      return <IconCheckCircle size={16} className="shrink-0 text-ok" />;
    case 'in_progress':
      return <IconSpinner size={16} className="shrink-0 text-brand" />;
    case 'cancelled':
      return <IconX size={16} className="shrink-0 text-faint" />;
    default:
      return <IconCircle size={16} className="shrink-0 text-line-strong" />;
  }
}

export function PlanCard({
  plan,
  loading = false,
  error = null,
}: {
  plan: PlanSnapshot | null;
  loading?: boolean;
  error?: string | null;
}) {
  const [open, setOpen] = useState(true);

  const stats = useMemo(() => {
    const todos = plan?.todos ?? [];
    const done = todos.filter((todo) => todo.status === 'completed').length;
    const total = todos.length;
    const current = todos.find((todo) => todo.status === 'in_progress');
    return {
      todos,
      done,
      total,
      current,
      percent: total === 0 ? 0 : Math.round((done / total) * 100),
    };
  }, [plan]);

  if (loading) {
    return (
      <Card>
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-brand-soft text-brand">
            <IconList size={15} />
          </span>
          <span className="text-regular font-semibold text-ink">执行计划</span>
        </div>
        <CardLoading label="正在生成计划…" rows={3} />
      </Card>
    );
  }

  if (error) {
    return (
      <Card>
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-danger-soft text-danger">
            <IconList size={15} />
          </span>
          <span className="text-regular font-semibold text-ink">执行计划</span>
        </div>
        <CardError message={error} />
      </Card>
    );
  }

  if (!plan || plan.todos.length === 0) {
    return (
      <Card>
        <div className="flex items-center gap-2.5 px-4 py-3">
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-brand-soft text-brand">
            <IconList size={15} />
          </span>
          <span className="text-regular font-semibold text-ink">执行计划</span>
        </div>
        <CardEmpty label="计划尚未生成" hint="任务开始后，这里会出现执行步骤" />
      </Card>
    );
  }

  return (
    <Card>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2.5 px-4 py-3 text-left"
        aria-expanded={open}
      >
        <span className="flex h-7 w-7 items-center justify-center rounded-control bg-brand-soft text-brand">
          <IconList size={15} />
        </span>
        <span className="text-regular font-semibold text-ink">执行计划</span>
        <Badge tone={stats.current ? 'brand' : 'ok'}>
          {stats.done}/{stats.total} 已完成
        </Badge>
        <span className="ml-auto text-caption text-faint">{open ? '收起' : '展开'}</span>
        <IconChevronDown
          size={15}
          className={`text-faint transition-transform ${open ? '' : '-rotate-90'}`}
        />
      </button>

      <div className="px-4 pb-3">
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-sunken">
          <div
            className="h-full rounded-full bg-brand transition-all duration-500"
            style={{ width: `${stats.percent}%` }}
          />
        </div>
      </div>

      {open ? (
        <ul className="space-y-1 px-3 pb-3">
          {stats.todos.map((todo) => {
            const isActive = todo.status === 'in_progress';
            return (
              <li
                key={todo.id}
                className={`flex items-center gap-2.5 rounded-control px-2 py-1.5 ${
                  isActive
                    ? 'border-l-2 border-brand bg-brand-soft/70'
                    : 'border-l-2 border-transparent'
                }`}
              >
                <TodoIcon status={todo.status} />
                <span
                  className={
                    todo.status === 'completed'
                      ? 'text-mini text-muted'
                      : todo.status === 'cancelled'
                        ? 'text-mini text-faint line-through'
                        : isActive
                          ? 'text-mini font-medium text-ink'
                          : 'text-mini text-ink-soft'
                  }
                >
                  {todo.content}
                </span>
                {isActive ? (
                  <span className="ml-auto text-caption text-brand">进行中</span>
                ) : todo.status === 'cancelled' ? (
                  <span className="ml-auto text-caption text-faint">已取消</span>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : stats.current ? (
        <div className="px-4 pb-3 text-mini text-muted">
          当前：<span className="text-ink-soft">{stats.current.content}</span>
        </div>
      ) : null}
    </Card>
  );
}
