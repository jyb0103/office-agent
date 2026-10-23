import { IconBot } from '../../../shared/ui/Icons';
import { Badge, Card, CardEmpty, CardError, CardLoading } from '../../../shared/ui/primitives';
import type { SubagentItem } from '../../../shared/types/view';

const STATUS: Record<SubagentItem['status'], { label: string; tone: 'brand' | 'ok' | 'danger' }> = {
  running: { label: '运行中', tone: 'brand' },
  done: { label: '已完成', tone: 'ok' },
  failed: { label: '失败', tone: 'danger' },
};

export function SubagentCard({
  subagent,
  loading = false,
  error = null,
}: {
  subagent: SubagentItem | null;
  loading?: boolean;
  error?: string | null;
}) {
  if (loading) {
    return (
      <Card className="border-[#e9d7fe] bg-gradient-to-r from-accent-soft/70 to-surface">
        <CardLoading label="子智能体启动中…" rows={2} />
      </Card>
    );
  }

  if (error) {
    return (
      <Card className="border-danger-line">
        <CardError message={error} />
      </Card>
    );
  }

  if (!subagent) {
    return (
      <Card>
        <CardEmpty label="暂无子智能体" hint="任务拆分后，执行成员会出现在这里" />
      </Card>
    );
  }

  const status = STATUS[subagent.status];

  return (
    <Card className="border-[#e9d7fe] bg-gradient-to-r from-accent-soft/60 to-surface">
      <div className="flex items-start gap-2.5 px-4 py-3">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control bg-accent-soft text-accent">
          <IconBot size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-mini font-semibold text-ink">{subagent.name}</span>
            <Badge tone={status.tone} dot={subagent.status === 'running'}>
              {status.label}
            </Badge>
          </div>
          <div className="mt-0.5 text-caption text-muted">
            {subagent.role ?? '子智能体'}
            {subagent.summary ? <span className="text-faint"> · {subagent.summary}</span> : null}
          </div>
          {subagent.tools.length > 0 ? (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {subagent.tools.map((tool) => (
                <span
                  key={tool}
                  className="rounded-chip border border-line bg-surface px-1.5 py-[1px] font-mono text-caption text-ink-soft"
                >
                  {tool}
                </span>
              ))}
            </div>
          ) : null}
        </div>
        <span className="shrink-0 rounded-chip border border-[#e9d7fe] bg-accent-soft px-1.5 py-[1px] text-caption text-accent">
          子智能体
        </span>
      </div>
    </Card>
  );
}
