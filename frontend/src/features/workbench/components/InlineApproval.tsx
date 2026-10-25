/**
 * 对话流里的审批卡（替代原先右栏的「审批」区）。
 *
 * 为什么搬到这里：审批是「这一轮跑到一半卡住了」，属于对话本身的一段，
 * 放在消息旁边才能一边看 Agent 想干什么、一边决定批不批；右栏留白也不会被空审批框占掉。
 * 视觉上用一条警示色描边把「需要你动手」和普通消息分开，历史则折叠成一行。
 */
import { IconShield } from '../../../shared/ui/Icons';
import { ApprovalCard, ApprovalHistory } from '../../runs';
import type { ApprovalDecision } from '../../../shared/types/events';
import type { ApprovalItem } from '../state/workbench';

export function InlineApproval({
  approvals,
  onDecision,
}: {
  approvals: ApprovalItem[];
  onDecision: (approvalId: string, decision: ApprovalDecision) => void;
}) {
  const pending = approvals.filter((approval) => approval.decision === null && !approval.error);
  const history = approvals.filter((approval) => approval.decision !== null);
  if (pending.length === 0 && history.length === 0) return null;

  return (
    <section
      aria-label="待确认的审批"
      className="rounded-xl border border-warn-line bg-warn-soft/35 p-2.5"
    >
      <header className="mb-2 flex items-center gap-1.5 px-0.5">
        <IconShield size={13} className="shrink-0 text-warn" />
        <span className="text-caption font-semibold text-warn">
          {pending.length > 0 ? `需要你确认 ${pending.length} 项` : '审批已处理'}
        </span>
        <span className="ml-auto text-caption text-faint">
          {pending.length > 0 ? '批准后会继续执行' : '点开可查看逐条记录'}
        </span>
      </header>

      <div className="flex flex-col gap-2">
        {pending.map((approval) => (
          <ApprovalCard key={approval.approval_id} approval={approval} onDecision={onDecision} />
        ))}
        {history.length > 0 ? <ApprovalHistory items={history} /> : null}
      </div>
    </section>
  );
}
