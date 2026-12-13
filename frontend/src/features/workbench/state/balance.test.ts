/**
 * 余额 store：重点验证「不会把供应商接口当心跳打」和「换模型不冒充」这两件事故。
 * store 是模块级单例，所以每个用例都 resetModules 后重新 import，避免串味。
 */
import { renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ModelBalanceOut, ModelOut } from '../../../shared/api/types';

const listModels = vi.fn();
const getBalance = vi.fn();
const getUsageSummary = vi.fn();

vi.mock('../../settings/api', () => ({
  settingsApi: {
    listModels: (...args: unknown[]) => listModels(...args),
    getBalance: (...args: unknown[]) => getBalance(...args),
  },
}));

vi.mock('../../audit/api', () => ({
  auditApi: {
    getUsageSummary: (...args: unknown[]) => getUsageSummary(...args),
  },
}));

const MODELS: ModelOut[] = [
  {
    id: 'env:deepseek',
    provider: 'deepseek',
    base_url: 'https://api.deepseek.com/v1',
    model: 'deepseek-flash',
    api_key_ref: 'env:DEEPSEEK_API_KEY',
    configured: true,
    enabled: true,
  } as ModelOut,
];

const OK: ModelBalanceOut = {
  supported: true,
  provider: 'deepseek',
  currency: 'CNY',
  total_balance: 0.65,
  granted_balance: 0,
  topped_up_balance: 0.65,
  checked_at: '2026-12-12T23:00:00+08:00',
  reason: null,
} as ModelBalanceOut;

async function loadModule() {
  vi.resetModules();
  return import('./balance');
}

beforeEach(() => {
  listModels.mockReset().mockResolvedValue({ data: { models: MODELS }, traceId: null });
  getBalance.mockReset().mockResolvedValue({ data: OK, traceId: null });
  // 近 30 天：166 轮真实运行、¥5.676282 → ¥0.0342/轮
  getUsageSummary
    .mockReset()
    .mockResolvedValue({ data: { real_runs: 166, cost_cny: 5.676282 }, traceId: null });
});

describe('refreshBalance', () => {
  it('TTL 内重复调用只打一次供应商接口', async () => {
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    await mod.refreshBalance('deepseek-flash');
    await mod.refreshBalance('deepseek-flash');
    expect(getBalance).toHaveBeenCalledTimes(1);
    expect(mod.getBalanceSnapshot().status).toBe('ready');
    expect(mod.getBalanceSnapshot().data?.total_balance).toBe(0.65);
  });

  it('force 绕过 TTL，拿到最新数字', async () => {
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    getBalance.mockResolvedValue({
      data: { ...OK, total_balance: 0.31 } as ModelBalanceOut,
      traceId: null,
    });
    await mod.refreshBalance('deepseek-flash', { force: true });
    expect(getBalance).toHaveBeenCalledTimes(2);
    expect(mod.getBalanceSnapshot().data?.total_balance).toBe(0.31);
  });

  it('换模型必须重查，不能沿用上一个账户的余额', async () => {
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    listModels.mockResolvedValue({
      data: {
        models: [
          ...MODELS,
          { ...MODELS[0], id: 'env:qwen', provider: 'qwen', model: 'qwen-plus' } as ModelOut,
        ],
      },
      traceId: null,
    });
    await mod.refreshBalance('qwen-plus');
    expect(getBalance).toHaveBeenLastCalledWith('env:qwen');
    expect(getBalance).toHaveBeenCalledTimes(2);
  });

  it('供应商没有余额接口时落到 unsupported，并带上原因', async () => {
    const mod = await loadModule();
    getBalance.mockResolvedValue({
      data: { ...OK, supported: false, total_balance: null, reason: '该供应商没有公开的余额查询接口' },
      traceId: null,
    });
    await mod.refreshBalance('deepseek-flash');
    const snap = mod.getBalanceSnapshot();
    expect(snap.status).toBe('unsupported');
    expect(snap.error).toContain('余额查询接口');
  });

  it('接口异常不抛给调用方，只把状态标成 error', async () => {
    const mod = await loadModule();
    getBalance.mockRejectedValue(new Error('HTTP 401'));
    await expect(mod.refreshBalance('deepseek-flash')).resolves.toBeUndefined();
    const snap = mod.getBalanceSnapshot();
    expect(snap.status).toBe('error');
    expect(snap.error).toBe('HTTP 401');
  });

  it('传 null 时清空读数，避免 mock 模式残留真实余额', async () => {
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    await mod.refreshBalance(null);
    expect(mod.getBalanceSnapshot().status).toBe('idle');
    expect(mod.getBalanceSnapshot().data).toBeNull();
  });

  it('顺带算出「平均每轮成本」：cost_cny ÷ real_runs，不是 ÷ runs', async () => {
    // runs 含 mock，用它除会把这个均值稀释成假的「还能跑更多轮」
    getUsageSummary.mockResolvedValue({
      data: { real_runs: 100, runs: 400, cost_cny: 3.4 },
      traceId: null,
    });
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    const snap = mod.getBalanceSnapshot();
    expect(snap.avgCostPerRun).toBeCloseTo(0.034, 6);
    expect(snap.baselineRuns).toBe(100);
  });

  it('真实运行不足 3 轮时不给均值：样本太少算出来的轮数只会误导', async () => {
    getUsageSummary.mockResolvedValue({
      data: { real_runs: 2, cost_cny: 0.2 },
      traceId: null,
    });
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    expect(mod.getBalanceSnapshot().avgCostPerRun).toBeNull();
    expect(mod.getBalanceSnapshot().status).toBe('ready');
  });

  it('用量接口挂了不影响余额本身：余额照常显示，只是不估算轮数', async () => {
    getUsageSummary.mockRejectedValue(new Error('HTTP 500'));
    const mod = await loadModule();
    await mod.refreshBalance('deepseek-flash');
    const snap = mod.getBalanceSnapshot();
    expect(snap.status).toBe('ready');
    expect(snap.data?.total_balance).toBe(0.65);
    expect(snap.avgCostPerRun).toBeNull();
  });
});

describe('useBalance 的 refreshKey', () => {
  it('一轮跑完（run_id 变了）绕开 TTL 重查：钱已经花了，不能还挂着开跑前的数字', async () => {
    const mod = await loadModule();
    const { rerender } = renderHook(({ key }) => mod.useBalance('deepseek-flash', key), {
      initialProps: { key: 'run-1' },
    });
    await waitFor(() => expect(mod.getBalanceSnapshot().status).toBe('ready'));
    expect(getBalance).toHaveBeenCalledTimes(1);

    getBalance.mockResolvedValue({
      data: { ...OK, total_balance: 0.49 } as ModelBalanceOut,
      traceId: null,
    });
    rerender({ key: 'run-2' });
    await waitFor(() => expect(getBalance).toHaveBeenCalledTimes(2));
    expect(mod.getBalanceSnapshot().data?.total_balance).toBe(0.49);
  });
});
