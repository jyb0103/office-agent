import { IconCheck, IconList } from '../../../shared/ui/Icons';
import { Tooltip } from '../../../shared/ui/primitives';
import type { PlanSnapshot } from '../../../shared/types/view';
import type { PlanTodo } from '../../../shared/types/events';

type RowKind = 'summary' | 'completed' | 'current' | 'pending';

interface ProgressRow {
  key: string;
  kind: RowKind;
  label: string;
  note: string;
}

/**
 * 深度思考折叠后，主对话里真正需要的是「做到哪了」。
 *
 * 这里只做一层摘要，不复制完整计划：
 * - 最多三行，避免计划越长、主对话越像流水账；
 * - 行与行之间用一条细轨保持层级，完成 / 当前 / 待开始一眼能分；
 * - 超过三步时，把前面的完成项压成一行「前 N 步已完成」，当前与下一步永远保留。
 *
 * 计划内容来自后端 plan.updated，当前动作来自真实的工具 / 思路事件；没有计划时
 * 不渲染这块，仍由原来的「当前动作」一行兜底，避免为了好看编造不存在的步骤。
 */
export function TaskProgress({
  plan,
  taskTitle,
  activity,
  waiting = false,
}: {
  plan: PlanSnapshot;
  taskTitle?: string;
  activity: string;
  waiting?: boolean;
}) {
  const todos = plan.todos;
  if (todos.length === 0) return null;

  const currentIndex = todos.findIndex((todo) => todo.status === 'in_progress');
  const completed = todos.filter((todo) => todo.status === 'completed');
  const stepNumber = currentIndex >= 0 ? currentIndex + 1 : Math.min(completed.length + 1, todos.length);
  const allDone = completed.length === todos.length;
  const title = (taskTitle || plan.task_title || '当前任务').trim();

  const rows = buildRows(todos, completed, currentIndex, activity, waiting, plan.stage);
  if (rows.length === 0) return null;

  return (
    <section
      aria-label={`任务进度：${title}`}
      className="task-progress mb-1.5 w-full max-w-[600px]"
    >
      {/* 抬头只放「哪一步」，阶段短句留在当前行的说明里：同一句话出现两次反而看不出层级。 */}
      <div className="flex min-w-0 items-center gap-2">
        <span className="min-w-0 truncate rounded-[6px] bg-brand-soft px-2 py-[3px] text-[12.5px] font-bold tracking-[0.1px] text-brand">
          {title}
        </span>
        <span className="shrink-0 text-[12px] tabular-nums text-faint">
          {allDone ? `共 ${todos.length} 步 · 已完成` : `第 ${stepNumber} 步 / 共 ${todos.length} 步`}
        </span>
        {plan.source === 'kernel' ? (
          // 这份计划不是事前排的，是按已完成的动作回头整理的——明说，别让用户
          // 以为模型一开始就想清楚了。
          <Tooltip label="模型这一轮没提前排计划，这里按已经做完的操作整理" side="bottom">
            <span className="shrink-0 cursor-default rounded-[5px] border border-line/70 px-1.5 py-[1px] text-[11px] leading-[14px] text-ink-soft">
              按已发生动作整理
            </span>
          </Tooltip>
        ) : null}
      </div>

      <ol className="relative mt-2 space-y-1">
        {rows.map((row, index) => (
          <li
            key={row.key}
            className="task-step-in relative flex min-w-0 items-start gap-2"
            style={{ animationDelay: `${Math.min(index, 2) * 45}ms` }}
          >
            <ProgressMark kind={row.kind} />
            {index < rows.length - 1 ? (
              <span
                aria-hidden
                className="absolute bottom-[-6px] left-[5px] top-[13px] w-px bg-line/70"
              />
            ) : null}
            <div className="min-w-0 flex-1">
              <div
                className={`truncate text-[13.4px] leading-[18px] ${
                  row.kind === 'current'
                    ? 'font-semibold text-ink'
                    : row.kind === 'summary'
                      ? 'text-muted'
                      : row.kind === 'completed'
                        ? 'text-ink-soft'
                        : 'text-faint'
                }`}
                title={row.label}
              >
                {row.label}
              </div>
              <div
                className={`mt-0.5 truncate text-[12px] leading-[15px] ${
                  row.kind === 'current' ? 'text-brand' : 'text-faint'
                }`}
                title={row.note}
              >
                {row.note}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function ProgressMark({ kind }: { kind: RowKind }) {
  if (kind === 'completed') {
    return (
      <span className="relative z-10 mt-[2px] grid h-[11px] w-[11px] shrink-0 place-items-center rounded-full border border-ok/30 bg-ok/10 text-ok">
        <IconCheck size={7} />
      </span>
    );
  }
  if (kind === 'summary') {
    return (
      <span className="relative z-10 mt-[2px] grid h-[11px] w-[11px] shrink-0 place-items-center rounded-full border border-line bg-surface-sunken text-faint">
        <IconList size={7} />
      </span>
    );
  }
  if (kind === 'current') {
    return (
      <span className="relative z-10 mt-[2px] grid h-[11px] w-[11px] shrink-0 place-items-center rounded-full border border-brand/35 bg-brand-soft">
        <span className="h-[5px] w-[5px] animate-pulse rounded-full bg-brand" />
      </span>
    );
  }
  return (
    <span className="relative z-10 mt-[2px] h-[11px] w-[11px] shrink-0 rounded-full border border-line bg-surface" />
  );
}

function buildRows(
  todos: PlanTodo[],
  completed: PlanTodo[],
  currentIndex: number,
  activity: string,
  waiting: boolean,
  stage?: string,
): ProgressRow[] {
  const current = currentIndex >= 0 ? todos[currentIndex] : undefined;
  /** 当前行的说明优先用后端给的阶段短句，其次才是工具动作摘要。 */
  const currentNote = waiting ? '等待确认' : stage?.trim() || activity;

  if (todos.length <= 3) {
    return todos.map((todo, index) => ({
      key: todo.id || `step-${index}`,
      kind:
        todo.status === 'completed'
          ? 'completed'
          : todo === current
            ? 'current'
            : 'pending',
      label: todo.content,
      note:
        todo.status === 'completed'
          ? '已完成'
          : todo === current
            ? currentNote
            : '待开始',
    }));
  }

  const rows: ProgressRow[] = [];
  if (currentIndex >= 2) {
    // 当前步之前已经走过两步以上：合并成一行，不再把历史步骤一列到底。
    rows.push({
      key: 'summary',
      kind: 'summary',
      label: `前 ${currentIndex} 步已完成`,
      note: compactCompleted(completed),
    });
  } else if (currentIndex === 1 && completed.length > 0) {
    rows.push({
      key: completed[0]?.id || 'completed-0',
      kind: 'completed',
      label: completed[0]?.content || '上一步',
      note: '已完成',
    });
  }

  if (current) {
    rows.push({
      key: current.id || 'current',
      kind: 'current',
      label: current.content,
      note: currentNote,
    });
  } else {
    // 计划刚写完、模型还没把下一步置为 in_progress：把第一条待办当作下一步，
    // 但不伪装成“正在做”，只标待开始。
    const next = todos.find((todo) => todo.status === 'pending');
    if (next) {
      rows.push({
        key: next.id || 'next',
        kind: 'pending',
        label: next.content,
        note: '待开始',
      });
    }
  }

  const nextIndex = currentIndex >= 0 ? currentIndex + 1 : todos.findIndex((todo) => todo.status === 'pending');
  const next = nextIndex >= 0 ? todos[nextIndex] : undefined;
  if (next && next !== current && rows.length < 3) {
    rows.push({
      key: next.id || 'next',
      kind: 'pending',
      label: next.content,
      note: '待开始',
    });
  }

  // 当前步已经很靠后时，前面只有摘要行；补上最后一个已完成步骤会更有上下文，
  // 但仍然不超过三行。
  if (rows.length < 3 && completed.length > 0 && currentIndex >= 2) {
    const lastCompleted = completed[completed.length - 1];
    if (lastCompleted) {
      rows.splice(1, 0, {
        key: `last-${lastCompleted.id}`,
        kind: 'completed',
        label: lastCompleted.content,
        note: '已完成',
      });
    }
  }

  return rows.slice(0, 3);
}

function compactCompleted(completed: PlanTodo[]): string {
  if (completed.length === 0) return '已完成';
  const labels = completed
    .slice(-2)
    .map((todo) => todo.content)
    .filter(Boolean)
    .join(' · ');
  return labels ? `${labels} · 已完成` : '已完成';
}
