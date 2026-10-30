import { useMemo, useState } from 'react';
import { formatDuration, toolLabel } from '../../../shared/lib/format';
import { redactValue } from '../../../shared/lib/redact';
import { IconCheck, IconChevronDown, IconTerminal, IconX } from '../../../shared/ui/Icons';
import { CardError, CardLoading } from '../../../shared/ui/primitives';
import type { ToolCallItem } from '../../../shared/types/view';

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

/**
 * 一次工具调用：一行流水（做了什么 + 结果 + 耗时），点开才看入参/出参。
 * 原来一个调用就是一张带图标方块、风险徽标、成功徽标的卡片，
 * 一次运行五六个调用就把对话刷满屏——现在收成一行，展开才占地方。
 */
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
      <div className="rounded-control border border-line bg-surface px-2.5 py-2">
        <CardLoading label="正在调用工具…" rows={1} />
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="rounded-control border border-danger-line bg-surface px-2.5 py-2">
        <CardError message={loadError} />
      </div>
    );
  }

  return (
    <div className={tool.ok ? '' : 'overflow-hidden rounded-control border border-danger-line'}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2 rounded-control px-2.5 py-1.5 text-left transition-colors hover:bg-surface-hover"
        aria-expanded={open}
      >
        <IconTerminal size={13} className={`shrink-0 ${tool.ok ? 'text-muted' : 'text-danger'}`} />
        <span className="shrink-0 text-mini font-medium text-ink">{toolLabel(tool.tool)}</span>
        <span className="min-w-0 flex-1 truncate text-mini text-faint">{tool.summary}</span>
        {tool.ok ? (
          <IconCheck size={12} className="shrink-0 text-ok" />
        ) : (
          <IconX size={12} className="shrink-0 text-danger" />
        )}
        <span className="shrink-0 text-caption tabular-nums text-faint">
          {formatDuration(tool.duration_ms)}
        </span>
        <IconChevronDown
          size={13}
          className={`shrink-0 text-faint transition-transform ${open ? '' : '-rotate-90'}`}
        />
      </button>

      {!tool.ok && tool.error ? (
        // 失败原因已经写在上面那行的摘要里，这里只补充后端给的真实异常。
        // 以前无论有没有异常都渲染一条 “TOOL_ERROR 工具执行失败”，
        // 英文码 + 废话，红色底一压，看着像整次运行都崩了。
        <div className="mx-2.5 mb-2 flex items-start gap-2 rounded-control border border-danger-line bg-danger-soft px-2.5 py-1.5 text-caption text-danger">
          <span className="min-w-0 flex-1 break-words">
            {tool.error.message || '这次没有成功，错误已回传给模型继续处理'}
          </span>
          <span className="shrink-0 rounded-chip border border-danger-line/60 px-1 font-mono text-[10px] leading-4 text-danger/70">
            {tool.error.code}
          </span>
        </div>
      ) : null}

      {open ? (
        <div className="border-t border-line px-2.5 py-2.5">
          <div className="mb-2 font-mono text-caption text-faint">{tool.tool}</div>
          <div className="grid gap-2.5 md:grid-cols-2">
            <div>
              <div className="mb-1 text-caption font-medium text-faint">入参</div>
              <JsonBlock value={tool.input} emptyLabel="无入参" />
            </div>
            <div>
              <div className="mb-1 text-caption font-medium text-faint">出参</div>
              <JsonBlock value={tool.output} emptyLabel="无出参" />
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
