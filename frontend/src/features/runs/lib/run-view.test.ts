import { describe, expect, it } from 'vitest';
import { formatRunElapsed, runStatusLabel, runStatusTone, sumRuns } from './run-view';

describe('run view helpers', () => {
  it('状态文案与色板', () => {
    expect(runStatusLabel('completed')).toBe('已完成');
    expect(runStatusLabel('rejected')).toBe('已拒绝');
    expect(runStatusTone('failed')).toBe('danger');
    expect(runStatusTone('running')).toBe('brand');
  });

  it('耗时优先取 extra.elapsed_ms，否则按起止时间计算', () => {
    expect(
      formatRunElapsed({
        started_at: '2026-10-23T10:00:00+08:00',
        finished_at: '2026-10-23T10:00:02+08:00',
        extra: { elapsed_ms: 2400 },
      }),
    ).toBe('2.4 s');
    expect(
      formatRunElapsed({
        started_at: '2026-10-23T10:00:00+08:00',
        finished_at: '2026-10-23T10:00:01+08:00',
      }),
    ).toBe('1.0 s');
    expect(formatRunElapsed({ started_at: '2026-10-23T10:00:00+08:00', finished_at: null })).toBe(
      '进行中',
    );
  });

  it('汇总 tokens 与成本', () => {
    expect(
      sumRuns([
        { tokens: 100, cost_cny: 0.01 },
        { tokens: 50, cost_cny: 0.02 },
      ]),
    ).toEqual({
      tokens: 150,
      cost: 0.03,
    });
  });
});
