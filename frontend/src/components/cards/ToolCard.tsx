import { useMemo, useState } from 'react';
import type { ToolCallItem } from '../../state/workbench';
import { formatDuration, toolLabel } from '../../lib/format';
import { Badge, Card, CardError, CardLoading } from '../ui/primitives';
import { IconChevronDown, IconShield, IconTerminal } from '../ui/Icons';

const SENSITIVE_KEY = /token|secret|password|passwd|api[_-]?key|authorization|cookie|session|credential/i;
const EMAIL_PATTERN = /([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;

/** 敏感字段脱敏：密钥类直接打码，邮箱只保留首字母。 */
export function redactValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(redactValue);
  if (value && typeof value === 'object') {
    const result: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      result[key] = SENSITIVE_KEY.test(key) ? '••••••' : redactValue(item);
    }
    return result;
  }
  if (typeof value === 'string') {
    return value.replace(EMAIL_PATTERN, (_match, first: string, domain: string) => `${first}***${domain}`);
  }
  return value;
}

function JsonBlock({ value, emptyLabel }: { value: unknown; emptyLabel: string }) {
  const text = useMemo(() => {
    if (value == null) return '';
    try {
      return JSON.stringify(redactValue(value), null, 2);
    } catch {
      return String(value);
    }
  }, [value]);

  if (!text) return <div className="text-caption text-faint">{emptyLabel}</div>;

  return (
    <pre className="max-h-56 overflow-auto rounded-control border border-line bg-surface-soft px-2.5 py-2 font-mono text-caption leading-relaxed text-ink-soft">
      {text}
    </pre>
  );
}

const RISK_LABEL: Record<string, string> = { low: '低风险', medium: '中风险', high: '高风险' };

export function ToolCard({
  tool,
  loading = false,
  loadError = null,
}: {
  tool: ToolCallItem;
  loading?: boolean;
  loadError?: string | null;
}) {
  const [open, setOpen] = useState(false);

  if (loading) {
    return (
      <Card>
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-surface-sunken text-ink-soft">
            <IconTerminal size={15} />
          </span>
          <span className="text-regular font-semibold text-ink">工具调用</span>
        </div>
        <CardLoading label="正在调用工具…" rows={2} />
      </Card>
    );
  }

  if (loadError) {
    return (
      <Card>
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-danger-soft text-danger">
            <IconTerminal size={15} />
          </span>
          <span className="text-regular font-semibold text-ink">工具调用</span>
        </div>
        <CardError message={loadError} />
      </Card>
    );
  }

  return (
    <Card className={tool.ok ? '' : 'border-danger-line'}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left"
        aria-expanded={open}
      >
        <span
          className={`flex h-7 w-7 items-center justify-center rounded-control ${
            tool.ok ? 'bg-surface-sunken text-ink-soft' : 'bg-danger-soft text-danger'
          }`}
        >
          <IconTerminal size={15} />
        </span>
        <span className="min-w-0">
          <span className="flex items-center gap-1.5">
            <span className="text-mini font-semibold text-ink">{toolLabel(tool.tool)}</span>
            <span className="font-mono text-caption text-faint">{tool.tool}</span>
          </span>
          <span className="mt-0.5 block truncate text-caption text-muted">{tool.summary}</span>
        </span>
        <span className="ml-auto flex shrink-0 items-center gap-1.5">
          {tool.risk === 'high' || tool.risk === 'medium' ? (
            <Badge tone="warn">
              <IconShield size={10} />
              {RISK_LABEL[tool.risk] ?? tool.risk}
            </Badge>
          ) : null}
          <Badge tone={tool.ok ? 'ok' : 'danger'}>{tool.ok ? '成功' : '失败'}</Badge>
          <span className="text-caption text-faint">{formatDuration(tool.duration_ms)}</span>
          <IconChevronDown size={15} className={`text-faint transition-transform ${open ? '' : '-rotate-90'}`} />
        </span>
      </button>

      {!tool.ok ? (
        <div className="mx-4 mb-2.5 rounded-control border border-danger-line bg-danger-soft px-2.5 py-2 text-caption text-danger">
          <span className="font-semibold">{tool.error?.code ?? 'TOOL_ERROR'}</span>
          <span className="ml-1.5">{tool.error?.message ?? '工具执行失败'}</span>
        </div>
      ) : null}

      {open ? (
        <div className="grid gap-3 border-t border-line px-4 py-3 md:grid-cols-2">
          <div>
            <div className="mb-1 text-caption font-semibold tracking-wide text-faint uppercase">入参</div>
            <JsonBlock value={tool.input} emptyLabel="无入参" />
          </div>
          <div>
            <div className="mb-1 text-caption font-semibold tracking-wide text-faint uppercase">出参</div>
            <JsonBlock value={tool.output} emptyLabel="无出参" />
          </div>
        </div>
      ) : null}
    </Card>
  );
}
