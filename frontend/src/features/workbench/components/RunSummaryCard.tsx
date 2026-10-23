import { formatCost, formatDuration, formatNumber } from '../../../shared/lib/format';
import {
  IconCheckCircle,
  IconChevronRight,
  IconClock,
  IconDownload,
  IconX,
} from '../../../shared/ui/Icons';
import { Badge, Button, Card } from '../../../shared/ui/primitives';
import type { UsageSummary } from '../state/workbench';

/** 运行结束后的用量摘要 + 审计入口（计划书 2.3 Demo 第 7 步）。 */
export function RunSummaryCard({
  usage,
  artifactCount,
  auditEnabled,
  onOpenAudit,
}: {
  usage: UsageSummary;
  artifactCount: number;
  auditEnabled: boolean;
  onOpenAudit: () => void;
}) {
  const rejected = usage.status === 'rejected';

  return (
    <Card className="overflow-hidden">
      <div
        className={`flex flex-wrap items-center gap-2 border-b px-4 py-2.5 ${
          rejected ? 'border-warn-line bg-warn-soft' : 'border-ok-line bg-ok-soft'
        }`}
      >
        {rejected ? (
          <IconX size={15} className="text-warn" />
        ) : (
          <IconCheckCircle size={15} className="text-ok" />
        )}
        <span className={`text-mini font-semibold ${rejected ? 'text-warn' : 'text-ok'}`}>
          {rejected ? '运行结束（审批被拒绝，产物已保留）' : '运行完成'}
        </span>
        <Badge tone="neutral" className="ml-auto">
          run {usage.run_id}
        </Badge>
      </div>

      <div className="grid grid-cols-3 divide-x divide-line border-b border-line">
        <div className="px-3 py-2.5">
          <div className="text-caption text-faint">tokens</div>
          <div className="mt-0.5 text-regular font-semibold text-ink">
            {formatNumber(usage.tokens)}
          </div>
        </div>
        <div className="px-3 py-2.5">
          <div className="text-caption text-faint">成本</div>
          <div className="mt-0.5 text-regular font-semibold text-ink">
            {formatCost(usage.cost_cny)}
          </div>
        </div>
        <div className="px-3 py-2.5">
          <div className="flex items-center gap-1 text-caption text-faint">
            <IconClock size={11} />
            耗时
          </div>
          <div className="mt-0.5 text-regular font-semibold text-ink">
            {formatDuration(usage.elapsed_ms)}
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-caption text-muted">
        {usage.approvals.length > 0 ? (
          <span>
            审批：
            {usage.approvals.map((approval) => (
              <span key={approval.approval_id} className="ml-1 font-mono text-ink-soft">
                {approval.tool} {approval.decision === 'approved' ? '已批准' : '已拒绝'}
              </span>
            ))}
          </span>
        ) : (
          <span>无审批动作</span>
        )}
        <span className="inline-flex items-center gap-1">
          <IconDownload size={11} />
          产物 {artifactCount || usage.artifact_ids.length} 个（右侧可预览下载）
        </span>
        {auditEnabled ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={onOpenAudit}
            className="ml-auto"
            trailing={<IconChevronRight size={12} />}
          >
            查看审计记录
          </Button>
        ) : null}
      </div>
    </Card>
  );
}
