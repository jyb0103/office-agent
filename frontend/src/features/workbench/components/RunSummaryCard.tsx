import { useEffect, useState } from 'react';
import { IconCheckCircle, IconX } from '../../../shared/ui/Icons';
import type { UsageSummary } from '../state/workbench';

/** 运行完成后这一行只停留 2 秒，随后整行淡出卸载。 */
export const RUN_SUMMARY_VISIBLE_MS = 2000;
const FADE_MS = 200;

/**
 * 输入框正上方那一行运行结果：只显示「运行完成 · 产物 N 个」。
 *
 * 不再显示余额/轮数/模型名；也没有「空会话常驻余额」这一说。
 * 一轮跑完后出现并只滞留 2 秒，之后整行消失，不长期占着输入框上方。
 */
export function RunSummaryCard({
  usage,
  artifactCount,
  visibleMs = RUN_SUMMARY_VISIBLE_MS,
}: {
  usage: UsageSummary | null;
  artifactCount: number;
  model?: string | null;
  autoHideMs?: number;
  visibleMs?: number;
}) {
  const [fading, setFading] = useState(false);
  const [gone, setGone] = useState(false);
  const runKey = usage?.run_id ?? usage?.status ?? null;

  useEffect(() => {
    setFading(false);
    setGone(false);
    if (!usage) return;
    const fade = window.setTimeout(() => setFading(true), Math.max(0, visibleMs - FADE_MS));
    const unmount = window.setTimeout(() => setGone(true), Math.max(0, visibleMs));
    return () => {
      window.clearTimeout(fade);
      window.clearTimeout(unmount);
    };
  }, [runKey, usage, visibleMs]);

  if (!usage || gone) return null;

  const rejected = usage.status === 'rejected';
  const count = artifactCount || usage.artifact_ids.length;
  const shell =
    'wb-credit flex flex-wrap items-center gap-x-2 gap-y-1 px-1.5 py-1.5 text-mini transition-opacity duration-200';

  return (
    <div
      aria-label="运行摘要"
      className={`${shell} ${fading ? 'opacity-0' : 'opacity-100'}`}
    >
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
    </div>
  );
}