/**
 * 主对话底部那一行里的「余额 + 当前模型」。
 *
 * 位置选在一轮 run 收尾的那条横线上，而不是每条消息下面：
 * 余额是账户状态，历史消息各自挂着同一个数字只会让人以为「这条花了多少」。
 * 没有本轮用量时（刚打开会话、还没跑过）它就单独站着，负责「账户还剩多少」这一件事。
 */
import { formatCost } from '../../../shared/lib/format';
import { BALANCE_WARN_CNY, useBalance } from '../state/balance';

/** 品牌名按官方大小写，其余分段首字母大写（deepseek-flash → DeepSeek-Flash） */
const BRAND_CASE: Record<string, string> = {
  deepseek: 'DeepSeek',
  qwen: 'Qwen',
  glm: 'GLM',
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  moonshot: 'Moonshot',
  zhipu: 'Zhipu',
  mock: 'Mock',
};

export function prettyModelName(name: string): string {
  return name
    .split('-')
    .map((part) => {
      const brand = BRAND_CASE[part.toLowerCase()];
      if (brand) return brand;
      return /^[a-z]/.test(part) ? part.charAt(0).toUpperCase() + part.slice(1) : part;
    })
    .join('-');
}

/** 每轮均值是几厘钱，formatCost 只留两位会把 ¥0.034 写成 ¥0.03，这里单独给三位 */
function formatAvgCost(cny: number): string {
  return cny >= 0.01 ? `¥${cny.toFixed(3)}` : `¥${cny.toFixed(4)}`;
}

export function BalanceChip({
  modelName,
  leadingDot = true,
  refreshKey,
}: {
  modelName: string | null;
  /** 前面还有「运行完成 · 产物 N 个」时要点一下；单独站着时不需要 */
  leadingDot?: boolean;
  /** 一轮跑完就换个值，用来绕开余额的 TTL 重新查一次 */
  refreshKey?: string;
}) {
  const snap = useBalance(modelName, refreshKey);
  // 没有模型（mock 或未配置）时整块不渲染：留一个「余额 —」在那儿只是噪声
  if (!modelName) return null;

  const ready = snap.status === 'ready';
  const total = snap.data?.total_balance ?? null;
  const low = ready && total != null && total < BALANCE_WARN_CNY;

  /** 还能跑几轮：余额 ÷ 近 30 天平均每轮成本。样本不足时给 null，不编数字 */
  const avg = snap.avgCostPerRun;
  const remainingRuns =
    ready && total != null && avg != null && avg > 0 ? Math.floor(total / avg) : null;

  const text = (() => {
    if (snap.status === 'loading' || snap.status === 'idle') return '余额 …';
    if (ready) return `余额 ${formatCost(total)}`;
    return '余额 —';
  })();

  const title = (() => {
    if (ready) {
      const parts = [
        `按 ${snap.data?.provider ?? '供应商'} 账户实时查询`,
        snap.data?.granted_balance
          ? `其中赠送 ${formatCost(snap.data.granted_balance)}`
          : null,
        avg != null && snap.baselineRuns != null
          ? `近 30 天平均 ${formatAvgCost(avg)}/轮（${snap.baselineRuns} 轮真实运行）`
          : '历史样本不足 3 轮，暂不估算还能跑几轮',
        snap.fetchedAt ? `查询于 ${new Date(snap.fetchedAt).toLocaleTimeString('zh-CN')}` : null,
      ];
      return parts.filter(Boolean).join(' · ');
    }
    if (snap.status === 'unsupported') return snap.error || '该供应商不提供余额查询';
    if (snap.status === 'error') return snap.error || '余额暂时查不到';
    return '正在查询账户余额';
  })();

  return (
    <span className="inline-flex min-w-0 items-center gap-1.5">
      {leadingDot ? <span className="text-line-strong">·</span> : null}
      <span
        className={`shrink-0 tabular-nums ${low ? 'text-warn' : 'text-ink-soft'}`}
        title={title}
      >
        {text}
        {remainingRuns != null ? (
          /* 括号里的是推算，颜色压一档：它不是账单，只是一个「还够不够用」的提醒 */
          <span className="text-faint">
            （{remainingRuns < 1 ? '不足一轮' : `约 ${remainingRuns} 轮`}）
          </span>
        ) : null}
      </span>
      <span className="text-line-strong">·</span>
      <span className="min-w-0 truncate text-faint">{prettyModelName(modelName)}</span>
    </span>
  );
}
