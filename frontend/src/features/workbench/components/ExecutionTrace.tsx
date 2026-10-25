import { useMemo, useState } from 'react';
import { IconChevronDown, IconSparkle, IconX } from '../../../shared/ui/Icons';
import type { TimelineItem } from '../state/workbench';
import type { ReactNode } from 'react';

/**
 * 执行过程：把「计划 / 工具调用 / 子智能体 / 思考」收成一行。
 *
 * 一次运行会刷出四五条流水，用户要滚半天才看到正文。现在默认只留一行摘要
 * （完成多少步、当前在做什么、有没有失败），想看细节再点开。
 */
export function ExecutionTrace({
  items,
  children,
}: {
  items: TimelineItem[];
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);

  const summary = useMemo(() => {
    const plan = [...items].reverse().find((item) => item.kind === 'plan');
    const todos = plan?.kind === 'plan' ? (plan.plan?.todos ?? []) : [];
    const done = todos.filter((todo) => todo.status === 'completed').length;
    const currentTodo = todos.find((todo) => todo.status === 'in_progress');

    const tools = items.filter((item) => item.kind === 'tool');
    const failed =
      tools.filter((item) => item.kind === 'tool' && !item.tool.ok).length +
      items.filter((item) => item.kind === 'subagent' && item.subagent?.status === 'failed').length;

    const runningAgent = items.find(
      (item) => item.kind === 'subagent' && item.subagent?.status === 'running',
    );
    const lastTool = tools[tools.length - 1];

    const current = currentTodo
      ? currentTodo.content
      : runningAgent?.kind === 'subagent' && runningAgent.subagent
        ? runningAgent.subagent.summary || `${runningAgent.subagent.name} 运行中`
        : todos.length > 0 && done === todos.length
          ? '全部步骤已完成'
          : lastTool?.kind === 'tool'
            ? lastTool.tool.summary
            : '';

    return { done, total: todos.length, failed, current };
  }, [items]);

  return (
    <div className={open ? '' : 'rounded-control border border-line bg-surface'}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 rounded-control px-2.5 py-1.5 text-left transition-colors hover:bg-surface-hover"
      >
        <IconSparkle size={13} className="shrink-0 text-brand" />
        <span className="shrink-0 text-mini font-medium text-ink">执行过程</span>
        {summary.total > 0 ? (
          <span className="shrink-0 text-mini text-faint">
            {summary.done}/{summary.total} 已完成
          </span>
        ) : null}
        {summary.failed > 0 ? (
          <span className="inline-flex shrink-0 items-center gap-0.5 text-mini text-danger">
            <IconX size={11} />
            {summary.failed} 步失败
          </span>
        ) : null}
        <span className="min-w-0 flex-1 truncate text-mini text-muted">
          {summary.done > 0 && summary.done === summary.total
            ? '全部步骤已完成'
            : summary.current
              ? `正在：${summary.current}`
              : `${items.length} 个步骤`}
        </span>
        <IconChevronDown
          size={13}
          className={`shrink-0 text-faint transition-transform ${open ? '' : '-rotate-90'}`}
        />
      </button>

      {open ? <div className="mt-1 flex flex-col gap-1.5">{children}</div> : null}
    </div>
  );
}
