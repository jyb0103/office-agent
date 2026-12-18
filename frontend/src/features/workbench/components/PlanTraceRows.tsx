import type { PlanSnapshot } from '../../../shared/types/view';

/**
 * 展开「过程」时的计划明细：按参考的简洁 agent 风格排成紧凑单行动作列表。
 * 默认不展开，只在用户点开当前动作行后显示；当前步骤加重，已完成项淡化。
 */
export function PlanTraceRows({ plan }: { plan: PlanSnapshot }) {
  const todos = plan.todos ?? [];
  if (todos.length === 0) return null;
  return (
    <div className="flex w-full flex-col gap-1.5" data-testid="plan-trace-rows">
      {todos.map((todo) => (
        <div
          key={todo.id || todo.content}
          className={`flex min-w-0 items-center gap-2 py-[2px] text-[12.5px] leading-[18px] ${
            todo.status === 'in_progress'
              ? 'font-medium text-ink'
              : todo.status === 'completed'
                ? 'text-faint'
                : 'text-ink-soft'
          }`}
        >
          <span aria-hidden className="shrink-0 font-mono text-[12px] leading-none text-faint">
            &lt;/&gt;
          </span>
          <span className="min-w-0 flex-1 truncate" title={todo.content}>
            {todo.content}
          </span>
        </div>
      ))}
    </div>
  );
}