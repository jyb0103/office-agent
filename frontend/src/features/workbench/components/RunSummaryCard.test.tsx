/**
 * 底部那一行：余额常驻 + 本轮结果。
 *
 * 守护的约束：
 * 1. 余额一直在（用户要的常驻），但「运行完成 · 产物 N 个」只在跑完之后出现；
 * 2. 「约 N 轮」是推算，样本不足 3 轮就不给，宁可不显示也不编数字；
 * 3. 没账户可查（mock / 没配 Key）时整块不渲染，不留「余额 —」占位。
 */
import { act, render } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { UsageSummary } from '../state/workbench';

const snapshot = vi.hoisted(() => ({
  current: {
    status: 'idle' as string,
    data: null as Record<string, unknown> | null,
    error: null as string | null,
    fetchedAt: null as number | null,
    avgCostPerRun: null as number | null,
    baselineRuns: null as number | null,
  },
}));

vi.mock('../state/balance', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../state/balance')>();
  return {
    ...actual,
    useBalance: () => snapshot.current,
  };
});

const { BalanceChip, prettyModelName } = await import('./BalanceChip');
const { RunSummaryCard } = await import('./RunSummaryCard');

function readyBalance(total: number, avg: number | null = 0.0342, runs: number | null = 166) {
  snapshot.current = {
    status: 'ready',
    data: {
      supported: true,
      provider: 'deepseek',
      currency: 'CNY',
      total_balance: total,
      granted_balance: 0,
      topped_up_balance: total,
      checked_at: '2026-12-12T23:00:00+08:00',
      reason: null,
    },
    error: null,
    fetchedAt: Date.now(),
    avgCostPerRun: avg,
    baselineRuns: runs,
  };
}

beforeEach(() => {
  readyBalance(0.52);
});

describe('prettyModelName', () => {
  it('品牌名按官方写法，其余分段首字母大写', () => {
    expect(prettyModelName('deepseek-flash')).toBe('DeepSeek-Flash');
    expect(prettyModelName('qwen-plus')).toBe('Qwen-Plus');
    expect(prettyModelName('glm-4-plus')).toBe('GLM-4-Plus');
    expect(prettyModelName('gpt-4o-mini')).toBe('Gpt-4o-Mini');
  });
});

describe('BalanceChip', () => {
  it('余额和「约 N 轮」一起显示，模型名跟在后面', () => {
    const { container } = render(<BalanceChip modelName="deepseek-flash" />);
    expect(container.textContent).toContain('余额 ¥0.52');
    expect(container.textContent).toContain('约 15 轮');
    expect(container.textContent).toContain('DeepSeek-Flash');
  });

  it('低于 1 元转琥珀色', () => {
    const { container } = render(<BalanceChip modelName="deepseek-flash" />);
    const balance = container.querySelector('[title]');
    expect(balance?.className).toContain('text-warn');
  });

  it('余额充足时不告警', () => {
    readyBalance(12.5);
    const { container } = render(<BalanceChip modelName="deepseek-flash" />);
    const balance = container.querySelector('[title]');
    expect(balance?.className).toContain('text-ink-soft');
    expect(container.textContent).toContain('约 365 轮');
  });

  it('没有均值就只报余额，不编「约 N 轮」', () => {
    readyBalance(0.52, null, 2);
    const { container } = render(<BalanceChip modelName="deepseek-flash" />);
    expect(container.textContent).toContain('余额 ¥0.52');
    expect(container.textContent).not.toContain('轮');
  });

  it('余额不够跑一轮时说「不足一轮」，不是「约 0 轮」', () => {
    readyBalance(0.02);
    const { container } = render(<BalanceChip modelName="deepseek-flash" />);
    expect(container.textContent).toContain('不足一轮');
  });

  it('供应商没有余额接口时说「余额 —」，不留空白', () => {
    snapshot.current = {
      status: 'unsupported',
      data: null,
      error: '该供应商没有公开的余额查询接口',
      fetchedAt: Date.now(),
      avgCostPerRun: null,
      baselineRuns: null,
    };
    const { container } = render(<BalanceChip modelName="qwen-plus" />);
    expect(container.textContent).toContain('余额 —');
    expect(container.textContent).toContain('Qwen-Plus');
  });

  it('没有模型时整块不渲染', () => {
    const { container } = render(<BalanceChip modelName={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('RunSummaryCard', () => {
  const usage = {
    status: 'completed',
    artifact_ids: ['a1', 'a2'],
    tokens: 100,
  } as unknown as UsageSummary;

  it('还没跑过：只有余额那一行，不出现「运行完成」', () => {
    const { container } = render(
      <RunSummaryCard usage={null} artifactCount={0} model="deepseek-flash" />,
    );
    expect(container.textContent).toContain('余额 ¥0.52');
    expect(container.textContent).not.toContain('运行完成');
  });

  it('跑完了：结果写在余额前面', () => {
    const { container } = render(
      <RunSummaryCard usage={usage} artifactCount={2} model="deepseek-flash" />,
    );
    expect(container.textContent).toContain('运行完成');
    expect(container.textContent).toContain('产物 2 个');
    expect(container.textContent).toContain('余额 ¥0.52');
  });

  it('没模型又没用量时什么都不占位', () => {
    const { container } = render(
      <RunSummaryCard usage={null} artifactCount={0} model={null} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('审批被拒绝时用警示色，余额照样在', () => {
    const rejected = { ...usage, status: 'rejected' } as unknown as UsageSummary;
    const { container } = render(
      <RunSummaryCard usage={rejected} artifactCount={0} model="deepseek-flash" />,
    );
    expect(container.textContent).toContain('审批被拒绝');
    expect(container.textContent).toContain('余额 ¥0.52');
  });
});

describe('空会话里的余额只停一会儿', () => {
  const usage = {
    status: 'completed',
    artifact_ids: [],
    tokens: 10,
    run_id: 'run_1',
  } as unknown as UsageSummary;

  it('autoHideMs 一到先淡出、再卸载，不在输入框上方常驻', () => {
    vi.useFakeTimers();
    try {
      const { container, unmount } = render(
        <RunSummaryCard usage={null} artifactCount={0} model="deepseek-flash" autoHideMs={3000} />,
      );
      const shell = () => container.querySelector('[aria-label="账户与运行摘要"]');
      expect(shell()).toBeTruthy();
      expect(shell()?.className).not.toContain('opacity-0');

      act(() => void vi.advanceTimersByTime(3000));
      // 到点先变透明，给 220ms 让人看见它走，而不是「啪」地消失
      expect(shell()?.className).toContain('opacity-0');

      act(() => void vi.advanceTimersByTime(240));
      expect(shell()).toBeNull();
      unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it('跑完一轮就不再收起：有 usage 时 autoHideMs 不生效', () => {
    vi.useFakeTimers();
    try {
      const { container } = render(
        <RunSummaryCard usage={usage} artifactCount={1} model="deepseek-flash" autoHideMs={3000} />,
      );
      act(() => void vi.advanceTimersByTime(6000));
      expect(container.querySelector('[aria-label="账户与运行摘要"]')).toBeTruthy();
      expect(container.textContent).toContain('运行完成');
    } finally {
      vi.useRealTimers();
    }
  });
});
