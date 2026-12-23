/**
 * 底部那一行：只显示本轮运行结果，不显示余额。
 *
 * 守护的约束：
 * 1. 「运行完成 · 产物 N 个」只在跑完之后出现；
 * 2. 不出现「余额 / ¥ / 约 N 轮」字样；
 * 3. 跑完后只滞留 2 秒就整行淡出卸载。
 */
import { act, render } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { UsageSummary } from '../state/workbench';
import { RunSummaryCard } from './RunSummaryCard';

describe('RunSummaryCard', () => {
  const usage = {
    status: 'completed',
    artifact_ids: ['a1', 'a2'],
    tokens: 100,
    run_id: 'run_1',
  } as unknown as UsageSummary;

  it('还没跑过：整块不渲染（没有余额行）', () => {
    const { container } = render(
      <RunSummaryCard usage={null} artifactCount={0} model="deepseek-flash" />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('跑完了：只写运行完成和产物数，没有余额字样', () => {
    const { container } = render(
      <RunSummaryCard usage={usage} artifactCount={2} model="deepseek-flash" />,
    );
    expect(container.textContent).toContain('运行完成');
    expect(container.textContent).toContain('产物 2 个');
    expect(container.textContent).not.toContain('余额');
    expect(container.textContent).not.toContain('¥');
  });

  it('跑完后 2 秒整行消失', () => {
    vi.useFakeTimers();
    try {
      const { container, unmount } = render(
        <RunSummaryCard usage={usage} artifactCount={1} />,
      );
      const shell = () => container.querySelector('[aria-label="运行摘要"]');
      expect(shell()).toBeTruthy();
      act(() => void vi.advanceTimersByTime(1800));
      expect(shell()?.className).toContain('opacity-0');
      act(() => void vi.advanceTimersByTime(220));
      expect(shell()).toBeNull();
      unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it('审批被拒绝时用警示色，同样不显示余额', () => {
    const rejected = { ...usage, status: 'rejected' } as unknown as UsageSummary;
    const { container } = render(
      <RunSummaryCard usage={rejected} artifactCount={0} />,
    );
    expect(container.textContent).toContain('审批被拒绝');
    expect(container.textContent).not.toContain('余额');
  });
});