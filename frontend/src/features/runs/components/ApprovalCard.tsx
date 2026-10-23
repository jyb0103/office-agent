import { useState } from 'react';
import { formatDateTime, toolLabel } from '../../../shared/lib/format';
import { IconChevronDown, IconShield, IconX, IconCheck } from '../../../shared/ui/Icons';
import { Badge, Button, Card, CardError, CardLoading } from '../../../shared/ui/primitives';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { ApprovalItem } from '../../../shared/types/view';
import type { ReactNode } from 'react';

const RISK_LABEL: Record<string, string> = { low: '低风险', medium: '中风险', high: '高风险' };
const RISK_TONE: Record<string, 'neutral' | 'warn' | 'danger'> = {
  low: 'neutral',
  medium: 'warn',
  high: 'danger',
};

function PreviewRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-2 py-1">
      <div className="w-16 shrink-0 text-caption text-faint">{label}</div>
      <div className="min-w-0 flex-1 text-mini break-words text-ink-soft">{children}</div>
    </div>
  );
}

/** 阻塞式审批卡（计划书 6.2）：展示动作、影响范围，未处理时中栏输入被禁用。 */
export function ApprovalCard({
  approval,
  onDecision,
  loading = false,
  loadError = null,
}: {
  approval: ApprovalItem | null;
  onDecision: (approvalId: string, decision: ApprovalDecision) => void;
  loading?: boolean;
  loadError?: string | null;
}) {
  const [showDetail, setShowDetail] = useState(false);

  if (loading) {
    return (
      <Card className="border-warn-line">
        <div className="flex items-center gap-2.5 border-b border-warn-line bg-warn-soft px-4 py-3">
          <span className="flex h-7 w-7 items-center justify-center rounded-control bg-[#fef0c7] text-warn">
            <IconShield size={15} />
          </span>
          <span className="text-regular font-semibold text-ink">需要确认</span>
        </div>
        <CardLoading label="正在准备审批…" rows={2} />
      </Card>
    );
  }

  if (loadError) {
    return (
      <Card className="border-danger-line">
        <CardError message={loadError} />
      </Card>
    );
  }

  if (!approval) {
    return (
      <Card className="border-warn-line">
        <div className="px-4 py-5 text-center">
          <div className="text-mini font-medium text-muted">当前无待审批动作</div>
          <div className="mt-1 text-caption text-faint">高风险动作执行前会在此处请求确认</div>
        </div>
      </Card>
    );
  }

  const decided = approval.decision !== null;
  const disabled = approval.submitting;
  const preview = approval.preview ?? {};

  return (
    <Card className="border-warn-line">
      <div className="flex items-center gap-2.5 rounded-t-card border-b border-warn-line bg-warn-soft px-4 py-3">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control bg-[#fef0c7] text-warn">
          <IconShield size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-regular font-semibold text-ink">
            {decided ? '审批已处理' : '需要你确认'}
          </div>
          <div className="truncate text-caption text-warn">{approval.message}</div>
        </div>
        <Badge tone={RISK_TONE[approval.risk] ?? 'warn'}>
          {RISK_LABEL[approval.risk] ?? approval.risk}
        </Badge>
      </div>

      <div className="px-4 py-2.5">
        <div className="mb-1.5 flex items-center gap-2">
          <span className="text-regular font-semibold text-ink">{toolLabel(approval.tool)}</span>
          <span className="rounded-chip border border-line bg-surface-sunken px-1.5 py-[1px] font-mono text-caption text-muted">
            {approval.tool}
          </span>
        </div>

        <div className="rounded-control border border-line bg-surface-soft px-2.5 py-1.5">
          <PreviewRow label="动作">{toolLabel(approval.tool)}</PreviewRow>
          {preview.to ? <PreviewRow label="收件人">{String(preview.to)}</PreviewRow> : null}
          {preview.subject ? <PreviewRow label="主题">{String(preview.subject)}</PreviewRow> : null}
          {preview.body_preview ? (
            <PreviewRow label="正文预览">
              <span className="line-clamp-3 text-muted">{String(preview.body_preview)}</span>
            </PreviewRow>
          ) : null}
          {preview.impact ? (
            <PreviewRow label="影响范围">{String(preview.impact)}</PreviewRow>
          ) : null}
        </div>

        {showDetail ? (
          <div className="mt-2 space-y-1.5">
            <div className="text-caption font-semibold tracking-wide text-faint uppercase">
              完整预览参数
            </div>
            <pre className="max-h-56 overflow-auto rounded-control border border-line bg-surface-soft px-2.5 py-2 font-mono text-caption leading-relaxed text-ink-soft">
              {JSON.stringify(preview, null, 2)}
            </pre>
            <div className="text-caption text-faint">
              approval_id: <span className="font-mono">{approval.approval_id}</span>
            </div>
          </div>
        ) : null}

        {decided ? (
          <div
            className={`mt-2.5 flex items-center gap-2 rounded-control border px-2.5 py-2 text-mini ${
              approval.decision === 'approved'
                ? 'border-ok-line bg-ok-soft text-ok'
                : 'border-danger-line bg-danger-soft text-danger'
            }`}
          >
            {approval.decision === 'approved' ? <IconCheck size={14} /> : <IconX size={14} />}
            <span className="font-medium">
              {approval.decision === 'approved' ? '已批准，继续执行' : '已拒绝，动作被拦截'}
            </span>
            {approval.decided_at ? (
              <span className="ml-auto text-caption opacity-80">
                {formatDateTime(approval.decided_at)}
              </span>
            ) : null}
          </div>
        ) : approval.error ? (
          <div className="mt-2.5 rounded-control border border-danger-line bg-danger-soft px-2.5 py-2 text-caption text-danger">
            {approval.error}
          </div>
        ) : null}
      </div>

      {!decided || decisionsRetryable(approval) ? (
        <div className="grid grid-cols-2 gap-2 border-t border-line px-4 py-3">
          <Button
            variant="success"
            size="sm"
            className="col-span-2"
            loading={approval.submitting}
            disabled={disabled}
            onClick={() => onDecision(approval.approval_id, 'approved')}
            leading={approval.submitting ? undefined : <IconCheck size={14} />}
          >
            批准并继续
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={disabled}
            onClick={() => onDecision(approval.approval_id, 'rejected')}
            leading={<IconX size={14} />}
          >
            拒绝
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setShowDetail((value) => !value)}
            trailing={<IconChevronDown size={13} className={showDetail ? 'rotate-180' : ''} />}
          >
            查看详情
          </Button>
        </div>
      ) : null}
    </Card>
  );
}

function decisionsRetryable(approval: ApprovalItem): boolean {
  return approval.decision !== null && approval.error !== null;
}
