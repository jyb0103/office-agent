import { useState } from 'react';
import { IconChevronDown, IconSparkle } from '../../../shared/ui/Icons';
import type { ThinkingItem } from '../state/workbench';

/**
 * 思考过程区块（v1.2）：流式时展示打字机思考内容；
 * 完成后自动折叠为一行摘要，点击可展开全文（与大模型对话产品一致）。
 */
export function ThinkingBlock({ thinking }: { thinking: ThinkingItem }) {
  const [expanded, setExpanded] = useState(false);
  const open = thinking.streaming || expanded || !thinking.collapsed;

  if (thinking.streaming) {
    return (
      <div className="rise-in rounded-card border border-brand-line bg-brand-soft/60 px-3.5 py-2.5">
        <div className="flex items-center gap-1.5 text-caption font-medium text-brand-strong">
          <IconSparkle size={12} />
          正在思考
          <span className="flex items-center gap-0.5">
            <span className="h-1 w-1 animate-bounce rounded-full bg-brand [animation-delay:-0.2s]" />
            <span className="h-1 w-1 animate-bounce rounded-full bg-brand [animation-delay:-0.1s]" />
            <span className="h-1 w-1 animate-bounce rounded-full bg-brand" />
          </span>
        </div>
        <p className="mt-1 whitespace-pre-wrap text-mini leading-relaxed text-ink-soft">
          {thinking.content}
          <span className="caret" />
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-card border border-line bg-surface-soft">
      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center gap-1.5 px-3.5 py-2 text-left"
      >
        <IconSparkle size={12} className="shrink-0 text-muted" />
        <span className="shrink-0 text-caption text-muted">
          已思考
          {typeof thinking.elapsed_ms === 'number' && thinking.elapsed_ms > 0
            ? ` ${(thinking.elapsed_ms / 1000).toFixed(1)} 秒`
            : ''}
        </span>
        <span className="truncate text-caption text-faint">
          {thinking.content.slice(0, 40)}
          {thinking.content.length > 40 ? '…' : ''}
        </span>
        <IconChevronDown
          size={13}
          className={`ml-auto shrink-0 text-faint transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open ? (
        <div className="border-t border-line px-3.5 py-2.5">
          <p className="whitespace-pre-wrap text-mini leading-relaxed text-ink-soft">
            {thinking.content}
          </p>
        </div>
      ) : null}
    </div>
  );
}
