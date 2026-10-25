import { useState } from 'react';
import { formatDateTime, toolLabel } from '../../../shared/lib/format';
import {
  IconCheck,
  IconChevronDown,
  IconFile,
  IconInfo,
  IconShield,
  IconTerminal,
  IconX,
} from '../../../shared/ui/Icons';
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
    <div className="flex gap-2 py-0.5">
      <div className="w-16 shrink-0 text-caption text-faint">{label}</div>
      <div className="min-w-0 flex-1 text-caption break-words text-ink-soft">{children}</div>
    </div>
  );
}

/** 判断这次审批到底在批准什么：生成文档看格式，其他动作看动作名。 */
function approvalKind(approval: ApprovalItem): { icon: 'file' | 'terminal'; label: string } {
  if (approval.tool.startsWith('doc.generate')) {
    return { icon: 'file', label: '生成文档' };
  }
  return { icon: 'terminal', label: toolLabel(approval.tool) };
}

/**
 * Agent 预审：不是所有动作都值得让人停下来从头判断。
 * 按动作类型给一句「建议怎么做 + 为什么」，用户扫一眼就能决定，
 * 真正拿不准的（跑脚本、删文件）仍然明确让人看一眼。
 */
function reviewHint(approval: ApprovalItem): {
  verdict: string;
  reason: string;
  tone: 'ok' | 'warn';
} {
  const tool = approval.tool;
  if (tool === 'doc.generate_report') {
    return {
      verdict: '建议批准',
      reason: '只往产物目录写新文件，不改动你上传的原素材；生成后可以先预览，不满意能重跑。',
      tone: 'ok',
    };
  }
  if (tool === 'file.delete') {
    return {
      verdict: '建议先看一眼清单',
      reason: '删除会先进回收站，还能恢复；确认要删的不是还要用的素材即可。',
      tone: 'warn',
    };
  }
  if (tool === 'code.run_python') {
    return {
      verdict: '建议看过脚本再批',
      reason: '会执行一段 Python，可能读写本地文件；重点看有没有删文件或联网的操作。',
      tone: 'warn',
    };
  }
  return {
    verdict: '建议批准',
    reason: '只读或只写产物目录的动作，不会动到其它文件。',
    tone: 'ok',
  };
}

/** 阻塞式审批卡（计划书 6.2）：只突出「生成什么」和「批准/拒绝」，细节收进查看详情。 */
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
  const [detailOpen, setDetailOpen] = useState(false);

  if (loading) {
    return (
      <Card className="border-warn-line">
        <div className="flex items-center gap-2 border-b border-warn-line bg-warn-soft px-3 py-2">
          <IconShield size={13} className="text-warn" />
          <span className="text-mini font-semibold text-ink">需要确认</span>
        </div>
        <CardLoading label="正在准备审批…" rows={1} />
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
        <div className="px-3 py-4 text-center">
          <div className="text-mini font-medium text-muted">当前无待审批动作</div>
          <div className="mt-0.5 text-caption text-faint">高风险动作执行前会在这里请求确认</div>
        </div>
      </Card>
    );
  }

  const decided = approval.decision !== null;
  const disabled = approval.submitting;
  const preview = approval.preview ?? {};
  const kind = approvalKind(approval);
  const review = reviewHint(approval);
  const format = preview.format ? String(preview.format) : null;
  const details = [
    preview.title ? { label: '标题', value: String(preview.title) } : null,
    format ? { label: '格式', value: format } : null,
    preview.to ? { label: '收件人', value: String(preview.to) } : null,
    preview.subject ? { label: '主题', value: String(preview.subject) } : null,
    preview.body_preview ? { label: '正文预览', value: String(preview.body_preview) } : null,
    preview.impact ? { label: '影响范围', value: String(preview.impact) } : null,
  ].filter((row): row is { label: string; value: string } => row !== null);

  return (
    <Card className="border-warn-line">
      <div className="flex items-center gap-2 rounded-t-card border-b border-warn-line bg-warn-soft px-2.5 py-1.5">
        <IconShield size={13} className="shrink-0 text-warn" />
        <span className="shrink-0 text-mini font-semibold text-ink">
          {decided ? '审批已处理' : '需要你确认'}
        </span>
        <Badge tone={RISK_TONE[approval.risk] ?? 'warn'} className="ml-auto">
          {RISK_LABEL[approval.risk] ?? approval.risk}
        </Badge>
      </div>

      <div className="px-2.5 py-2">
        {/* 主信息只留「动作 + 文档类型」，其余都进查看详情 */}
        <div className="flex items-center gap-2">
          {kind.icon === 'file' ? (
            <IconFile size={14} className="shrink-0 text-brand" />
          ) : (
            <IconTerminal size={14} className="shrink-0 text-muted" />
          )}
          <span className="text-regular font-semibold text-ink">{kind.label}</span>
          {format ? <Badge tone="brand">{format}</Badge> : null}
          {details.length > 0 ? (
            <button
              type="button"
              onClick={() => setDetailOpen((value) => !value)}
              aria-expanded={detailOpen}
              className="ml-auto inline-flex shrink-0 items-center gap-0.5 text-caption text-muted transition-colors hover:text-ink"
            >
              查看详情
              <IconChevronDown
                size={12}
                className={`transition-transform ${detailOpen ? '' : '-rotate-90'}`}
              />
            </button>
          ) : null}
        </div>

        <div className="mt-1 line-clamp-2 text-caption leading-snug text-muted">
          {approval.message}
        </div>

        <div
          className={`mt-1.5 flex items-start gap-1.5 rounded-control border px-2 py-1.5 text-caption leading-snug ${
            review.tone === 'ok'
              ? 'border-ok-line bg-ok-soft text-ok'
              : 'border-warn-line bg-warn-soft text-warn'
          }`}
        >
          <IconInfo size={12} className="mt-px shrink-0" />
          <span className="min-w-0">
            <span className="font-semibold">Agent 预审：{review.verdict}</span>
            <span className="ml-1 opacity-90">{review.reason}</span>
          </span>
        </div>

        {detailOpen && details.length > 0 ? (
          <div className="mt-2 rounded-control border border-line bg-surface-soft px-2.5 py-1.5">
            {details.map((row) => (
              <PreviewRow key={row.label} label={row.label}>
                {row.label === '正文预览' ? (
                  <span className="line-clamp-3 text-muted">{row.value}</span>
                ) : (
                  row.value
                )}
              </PreviewRow>
            ))}
            <PreviewRow label="动作编号">
              <span className="font-mono text-faint">{approval.tool}</span>
            </PreviewRow>
          </div>
        ) : null}

        {decided ? (
          <div
            className={`mt-2 flex items-center gap-1.5 rounded-control border px-2 py-1.5 text-caption ${
              approval.decision === 'approved'
                ? 'border-ok-line bg-ok-soft text-ok'
                : 'border-danger-line bg-danger-soft text-danger'
            }`}
          >
            {approval.decision === 'approved' ? <IconCheck size={12} /> : <IconX size={12} />}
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
          <div className="mt-2 rounded-control border border-danger-line bg-danger-soft px-2 py-1.5 text-caption text-danger">
            {approval.error}
          </div>
        ) : null}
      </div>

      {!decided || decisionsRetryable(approval) ? (
        // 两个按钮同一行：右栏只有 4 成高度时，竖排的「拒绝」会被面板裁掉一半
        <div className="flex items-center gap-1.5 border-t border-line px-2.5 py-2">
          <Button
            variant="success"
            size="sm"
            className="min-w-0 flex-1"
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
            className="shrink-0 px-3"
            disabled={disabled}
            onClick={() => onDecision(approval.approval_id, 'rejected')}
            leading={<IconX size={14} />}
          >
            拒绝
          </Button>
        </div>
      ) : null}
    </Card>
  );
}

function decisionsRetryable(approval: ApprovalItem): boolean {
  return approval.decision !== null && approval.error !== null;
}
