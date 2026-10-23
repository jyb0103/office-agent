import { useEffect } from 'react';
import { formatDateTime } from '../../../shared/lib/format';
import { IconRefresh, IconX } from '../../../shared/ui/Icons';
import { Badge, Button, Card, CardError, IconButton } from '../../../shared/ui/primitives';

export interface RunEventView {
  seq: number;
  event: string;
  created_at: string;
  data: unknown;
}

const EVENT_TONE: Record<string, 'neutral' | 'brand' | 'ok' | 'warn' | 'danger' | 'accent'> = {
  'run.started': 'brand',
  'message.delta': 'neutral',
  'message.completed': 'neutral',
  'plan.updated': 'accent',
  'tool.finished': 'neutral',
  'approval.required': 'warn',
  'artifact.ready': 'ok',
  'run.completed': 'ok',
  'run.failed': 'danger',
};

/** 事件回放抽屉：GET /api/v1/runs/{run_id}/events。 */
export function RunEventsDrawer({
  open,
  runId,
  loading,
  error,
  events,
  onClose,
  onRetry,
}: {
  open: boolean;
  runId: string | null;
  loading: boolean;
  error: string | null;
  events: RunEventView[];
  onClose: () => void;
  onRetry: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal
    >
      <button
        type="button"
        aria-label="关闭事件回放"
        className="absolute inset-0 cursor-default bg-[#101828]/40 backdrop-blur-[1px]"
        onClick={onClose}
      />
      <div className="relative flex max-h-[82vh] w-full max-w-[760px] flex-col overflow-hidden rounded-card border border-line bg-surface shadow-pop">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
          <span className="text-regular font-semibold text-ink">事件回放</span>
          <span className="font-mono text-caption text-muted">{runId}</span>
          <span className="ml-1 text-caption text-faint">GET /api/v1/runs/:id/events</span>
          <IconButton label="关闭" className="ml-auto" onClick={onClose}>
            <IconX size={16} />
          </IconButton>
        </div>

        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-4">
          {loading ? (
            <div className="flex items-center gap-2 py-8 text-mini text-muted">
              <IconRefresh size={14} className="animate-spin" />
              正在读取事件…
            </div>
          ) : error ? (
            <CardError message={error} onRetry={onRetry} />
          ) : events.length === 0 ? (
            <div className="rounded-control border border-dashed border-line px-4 py-6 text-center text-mini text-muted">
              该运行没有可回放的事件（后端可能未持久化事件）
            </div>
          ) : (
            events.map((event) => (
              <Card key={event.seq} className="p-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-caption text-faint">#{event.seq}</span>
                  <Badge tone={EVENT_TONE[event.event] ?? 'neutral'}>{event.event}</Badge>
                  <span className="text-caption text-faint">
                    {formatDateTime(event.created_at)}
                  </span>
                </div>
                <pre className="mt-1.5 max-h-40 overflow-auto rounded-control border border-line bg-surface-soft px-2 py-1.5 font-mono text-caption leading-relaxed text-ink-soft">
                  {JSON.stringify(event.data, null, 2)}
                </pre>
              </Card>
            ))
          )}
        </div>

        <div className="flex shrink-0 items-center justify-between border-t border-line px-4 py-2.5">
          <span className="text-caption text-faint">共 {events.length} 条事件</span>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" onClick={onRetry} disabled={!runId || loading}>
              刷新
            </Button>
            <Button variant="secondary" size="sm" onClick={onClose}>
              关闭
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
