/**
 * 已处理审批的折叠摘要（对话流内联展示用）。
 *
 * 每条都摊成一张卡片会把对话流刷满「已批准」，所以默认只留一行，
 * 点开才看逐条记录；审批从右栏搬进对话流后，这个组件也跟着搬过来。
 */
import { useState } from 'react';
import { toolLabel } from '../../../shared/lib/format';
import { IconCheck, IconChevronRight, IconX } from '../../../shared/ui/Icons';
import type { ApprovalItem } from '../../../shared/types/view';

export function ApprovalHistory({ items }: { items: ApprovalItem[] }) {
  const [open, setOpen] = useState(false);
  const approved = items.filter((item) => item.decision === 'approved').length;
  const rejected = items.length - approved;

  return (
    <div className="rounded-control border border-line bg-surface-soft">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center gap-1.5 rounded-control px-2.5 py-1.5 text-caption text-muted transition-colors hover:bg-surface-hover hover:text-ink"
      >
        <IconChevronRight
          size={11}
          className={`shrink-0 transition-transform ${open ? 'rotate-90' : ''}`}
        />
        <span className="shrink-0">已处理 {items.length} 条审批</span>
        <span className="ml-auto shrink-0 text-faint">
          批准 {approved}
          {rejected > 0 ? ` · 拒绝 ${rejected}` : ''}
        </span>
      </button>
      {open ? (
        <div className="flex flex-col gap-1 border-t border-line px-2 py-1.5">
          {items.map((approval) => (
            <div
              key={approval.approval_id}
              className="flex min-w-0 items-center gap-2 text-caption"
            >
              <span className="min-w-0 truncate text-muted">{toolLabel(approval.tool)}</span>
              <span className="ml-auto inline-flex shrink-0 items-center gap-1">
                {approval.decision === 'approved' ? (
                  <>
                    <IconCheck size={11} className="text-ok" />
                    <span className="text-ok">已批准</span>
                  </>
                ) : (
                  <>
                    <IconX size={11} className="text-danger" />
                    <span className="text-danger">已拒绝</span>
                  </>
                )}
              </span>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
