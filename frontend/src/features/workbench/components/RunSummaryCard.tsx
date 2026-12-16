import { useEffect, useState } from 'react';
import { IconCheckCircle, IconX } from '../../../shared/ui/Icons';
import type { UsageSummary } from '../state/workbench';
import { BalanceChip } from './BalanceChip';

/**
 * 输入框正上方那一行：本轮结果 + 账户余额。
 *
 * 「运行完成 · 产物 N 个」只在一轮跑完之后才出现，跟着这一轮走。
 * 余额平时挂在这一行右边；没跑过（刚开页面、刚切到历史会话）时它单独站一会儿，
 * `autoHideMs` 一到就淡出——空会话上方一直钉着一串数字，看的次数远多于真需要的时候，
 * 反而成了干扰。跑完一轮它跟着结果重新出现，并且不再收起。
 *
 * tokens、本轮成本、审计入口仍然不在这儿：那些回头查是运营和排障的事，
 * 落在对话流里只会变成噪音。余额反过来，它决定「还能不能接着跑下一轮」，
 * 见底了要在当场看见。
 *
 * @param usage null 表示这轮还没跑过（刚开页面、刚切到历史会话）
 * @param model 当前生效的模型名（来自 /health）。null 时不显示余额：
 *   mock 模式和未配置 Key 时没有账户可查，留个「余额 —」只是噪声。
 * @param autoHideMs 没有 usage 时，余额在这段时间后淡出。不传 = 不收起。
 */
export function RunSummaryCard({
  usage,
  artifactCount,
  model = null,
  autoHideMs,
}: {
  usage: UsageSummary | null;
  artifactCount: number;
  model?: string | null;
  autoHideMs?: number;
}) {
  const [fading, setFading] = useState(false);
  const [gone, setGone] = useState(false);

  // 有 usage 就永远不收起，且把上一轮的计时清零（跑完一轮它该重新出场）
  useEffect(() => {
    setFading(false);
    setGone(false);
    if (!autoHideMs || usage) return;
    const fade = window.setTimeout(() => setFading(true), autoHideMs);
    const unmount = window.setTimeout(() => setGone(true), autoHideMs + 220);
    return () => {
      window.clearTimeout(fade);
      window.clearTimeout(unmount);
    };
  }, [autoHideMs, usage]);

  const shell =
    'wb-credit flex flex-wrap items-center gap-x-2 gap-y-1 px-1.5 py-1.5 text-mini transition-opacity duration-200';

  if (!usage) {
    if (!model || gone) return null;
    return (
      <div aria-label="账户与运行摘要" className={`${shell} ${fading ? 'opacity-0' : 'opacity-100'}`}>
        <BalanceChip modelName={model} leadingDot={false} />
      </div>
    );
  }

  const rejected = usage.status === 'rejected';
  const count = artifactCount || usage.artifact_ids.length;

  return (
    <div aria-label="账户与运行摘要" className={`${shell} opacity-100`}>
      {rejected ? (
        <IconX size={13} className="shrink-0 text-warn" />
      ) : (
        <IconCheckCircle size={13} className="shrink-0 text-ok" />
      )}
      <span className={`font-medium ${rejected ? 'text-warn' : 'text-ok'}`}>
        {rejected ? '运行结束（审批被拒绝，产物已保留）' : '运行完成'}
      </span>
      <span className="text-line-strong">·</span>
      <span className="text-muted">产物 {count} 个</span>
      <BalanceChip modelName={model} refreshKey={usage.run_id} />
    </div>
  );
}
