/**
 * 账户余额：全站一份的共享读数，不是某条消息的属性。
 *
 * 为什么放在模块级 store 而不是组件里各自 fetch：
 * `/models/{id}/balance` 背后打的是供应商的 `/user/balance`，有频率限制。
 * 余额又是「这个账号还剩多少钱」这种账户级状态，跟哪条消息、哪个面板都无关。
 * 所以所有订阅者共享同一次查询结果，靠订阅重渲染。
 *
 * 为什么要 TTL：
 * 一轮 run 结束会触发刷新，连着聊十轮如果每轮都请求，等于拿余额接口当心跳用。
 * TTL 之内复用上次数值，超出才真正发请求。
 */
import { useEffect, useRef, useSyncExternalStore } from 'react';
import type { ModelBalanceOut, ModelOut } from '../../../shared/api/types';
import { auditApi } from '../../audit/api';
import { settingsApi } from '../../settings/api';

/** 余额多久算过期。调大 = 更省供应商调用，调小 = 数字更实时 */
export const BALANCE_TTL_MS = 60_000;

/** 模型清单多久算过期：只用来把「模型名」翻成「配置 id」，不必每次都拉 */
const MODELS_TTL_MS = 120_000;

/** 「每轮平均成本」多久算过期：平均值变化慢，半小时一次足够 */
const BASELINE_TTL_MS = 30 * 60_000;

/** 少于这么多轮就不给「还能跑几轮」：3 轮以内的均值没有参考价值，只会误导 */
const BASELINE_MIN_RUNS = 3;

/** 低于这个数就提醒（转琥珀色）。按自己常用单价调：一次视频 run 约 0.07 元 */
export const BALANCE_WARN_CNY = 1;

export type BalanceStatus = 'idle' | 'loading' | 'ready' | 'unsupported' | 'error';

export interface BalanceSnapshot {
  status: BalanceStatus;
  data: ModelBalanceOut | null;
  /** 查不到时给用户看的一句人话，挂在 title 上，不占正文 */
  error: string | null;
  /** 上次成功查询的时间戳（毫秒） */
  fetchedAt: number | null;
  /** 近 30 天平均每轮花多少（元）；样本不足或没查到是 null */
  avgCostPerRun: number | null;
  /** 那个均值是用多少轮算出来的，纯为了在提示里说清口径 */
  baselineRuns: number | null;
}

const INITIAL: BalanceSnapshot = {
  status: 'idle',
  data: null,
  error: null,
  fetchedAt: null,
  avgCostPerRun: null,
  baselineRuns: null,
};

let snapshot: BalanceSnapshot = INITIAL;
const listeners = new Set<() => void>();

/** 正在查询的模型名，用来去重：同一秒里多个订阅者只会打一次接口 */
let inflight: string | null = null;
/** 上一次数值对应的模型名：换了模型必须重查，不能拿旧账号的余额冒充 */
let lastModel: string | null = null;

function emit() {
  for (const listener of listeners) listener();
}

function patch(next: Partial<BalanceSnapshot>) {
  snapshot = { ...snapshot, ...next };
  emit();
}

export function subscribeBalance(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getBalanceSnapshot(): BalanceSnapshot {
  return snapshot;
}

/* 模型清单缓存：把「deepseek-flash」翻成「env:deepseek」只需要一次 */
let modelsCache: { at: number; items: ModelOut[] } | null = null;

/**
 * 近 30 天的「每轮平均成本」：只拿它算「还能跑几轮」，不参与余额本身。
 *
 * 口径用 `cost_cny / real_runs`——`runs` 含 mock，会把这个均值稀释掉，
 * 拿它算出来的轮数会虚高，用户按那个数去跑就会在半路没钱。
 */
let baselineCache: { at: number; avg: number | null; runs: number | null } | null = null;
let baselineInflight: Promise<{ avg: number | null; runs: number | null }> | null = null;

async function loadBaseline(): Promise<{ avg: number | null; runs: number | null }> {
  const fresh = baselineCache && Date.now() - baselineCache.at < BASELINE_TTL_MS;
  if (fresh) return { avg: baselineCache?.avg ?? null, runs: baselineCache?.runs ?? null };
  if (baselineInflight) return baselineInflight;

  baselineInflight = (async () => {
    try {
      const response = await auditApi.getUsageSummary({ range: '30d' });
      const runs = response.data.real_runs ?? 0;
      const cost = response.data.cost_cny ?? 0;
      const enough = runs >= BASELINE_MIN_RUNS && cost > 0;
      const value = { avg: enough ? cost / runs : null, runs };
      baselineCache = { at: Date.now(), ...value };
      return value;
    } catch {
      // 拿不到均值就不显示轮数，余额本身照常：这两个不该互相拖累
      baselineCache = { at: Date.now(), avg: null, runs: null };
      return { avg: null, runs: null };
    } finally {
      baselineInflight = null;
    }
  })();
  return baselineInflight;
}

async function resolveModelId(modelName: string): Promise<string | null> {
  const find = (items: ModelOut[]) =>
    items.find((item) => item.configured && item.enabled !== false && item.model === modelName)?.id ??
    null;

  const fresh = modelsCache && Date.now() - modelsCache.at < MODELS_TTL_MS;
  if (fresh) {
    const hit = find(modelsCache?.items ?? []);
    // 缓存里没有：可能是刚加的供应商、刚改过的模型名。这时候必须真去拉一次，
    // 否则会拿一份陈旧清单连着报两分钟「找不到配置」，用户会以为余额功能坏了。
    if (hit) return hit;
  }
  const response = await settingsApi.listModels();
  modelsCache = { at: Date.now(), items: response.data.models ?? [] };
  return find(modelsCache.items);
}

/**
 * 查询并广播余额。
 *
 * force=false 时遵守 TTL；force=true 用于「用户明确要最新数字」的场景。
 */
export async function refreshBalance(
  modelName: string | null,
  options: { force?: boolean } = {},
): Promise<void> {
  if (!modelName) {
    if (snapshot.status !== 'idle') patch({ ...INITIAL });
    lastModel = null;
    return;
  }
  const now = Date.now();
  const sameModel = lastModel === modelName;
  const fresh =
    sameModel &&
    snapshot.status === 'ready' &&
    snapshot.fetchedAt != null &&
    now - snapshot.fetchedAt < BALANCE_TTL_MS;
  if (fresh && !options.force) return;
  if (inflight === modelName) return;

  inflight = modelName;
  lastModel = modelName;
  if (!fresh) patch({ status: 'loading', error: null });

  try {
    // 余额（快）和均值（慢）并行：均值只用来算「还能跑几轮」，查不到也不拖累余额
    const [modelId, baseline] = await Promise.all([resolveModelId(modelName), loadBaseline()]);
    patch({ avgCostPerRun: baseline.avg, baselineRuns: baseline.runs });

    if (!modelId) {
      patch({
        status: 'error',
        data: null,
        error: '没有找到这台模型对应的配置项',
        fetchedAt: null,
      });
      return;
    }
    const response = await settingsApi.getBalance(modelId);
    const data = response.data;
    if (!data.supported) {
      patch({
        status: 'unsupported',
        data,
        error: data.reason || '该供应商不提供余额查询',
        fetchedAt: Date.now(),
      });
      return;
    }
    if (data.total_balance == null) {
      patch({
        status: 'error',
        data,
        error: data.reason || '供应商没有返回余额',
        fetchedAt: Date.now(),
      });
      return;
    }
    patch({ status: 'ready', data, error: null, fetchedAt: Date.now() });
  } catch (error) {
    patch({
      status: 'error',
      data: null,
      error: error instanceof Error ? error.message : '余额查询失败',
      fetchedAt: null,
    });
  } finally {
    inflight = null;
  }
}

/**
 * 只读订阅：组件挂载时按需触发一次查询，TTL 内不会重复打接口。
 *
 * @param refreshKey 一轮跑完它的值会变（run_id）。变了就绕开 TTL 重查一次——
 *   刚花完钱还挂着开跑前的数字，比不显示更让人犯嘀咕。
 */
export function useBalance(modelName: string | null, refreshKey?: string): BalanceSnapshot {
  const snap = useSyncExternalStore(subscribeBalance, getBalanceSnapshot, getBalanceSnapshot);
  const mounted = useRef(false);
  useEffect(() => {
    if (!modelName) return;
    const force = mounted.current;
    mounted.current = true;
    void refreshBalance(modelName, { force });
  }, [modelName, refreshKey]);
  return snap;
}
