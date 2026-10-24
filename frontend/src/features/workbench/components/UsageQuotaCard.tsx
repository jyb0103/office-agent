import { useEffect, useState } from 'react';
import { providerConsole } from '../../../shared/config/providers';
import { formatCost, formatNumber } from '../../../shared/lib/format';
import { IconExternal, IconRefresh } from '../../../shared/ui/Icons';
import { Badge, Button, SectionLabel, Tooltip } from '../../../shared/ui/primitives';
import { auditApi } from '../../audit';
import type { UsageOut } from '../../../shared/api/types';

type LoadState = 'loading' | 'ready' | 'error';

/**
 * 用量与额度（右栏底部）：
 * - 只展示真实数据：近 30 天消耗 / 累计消耗 / 运行次数 / tokens（/usage/summary）
 * - 不提供虚拟余额；充值与用量明细跳转模型供应商开放平台（按量计费）
 */
export function UsageQuotaCard() {
  const [usage, setUsage] = useState<UsageOut | null>(null);
  const [total, setTotal] = useState<UsageOut | null>(null);
  const [loadState, setLoadState] = useState<LoadState>('loading');
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoadState('loading');
    Promise.all([
      auditApi.getUsageSummary({ range: '30d', limit: 500 }, controller.signal),
      auditApi.getUsageSummary({ range: 'all', limit: 500 }, controller.signal),
    ])
      .then(([recent, all]) => {
        setUsage(recent.data);
        setTotal(all.data);
        setLoadState('ready');
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === 'AbortError') return;
        setLoadState('error');
      });
    return () => controller.abort();
  }, [reloadKey]);

  // 供应商取自真实用量聚合（消耗最多的供应商）；无数据时回退默认平台
  const topProvider =
    [...(usage?.by_provider ?? [])].sort((a, b) => b.cost_cny - a.cost_cny)[0]?.provider ?? '';
  const console_ = providerConsole(topProvider);
  const spent30d = usage?.cost_cny ?? 0;
  const spentAll = total?.cost_cny ?? 0;

  return (
    <section className="min-w-0 space-y-2">
      <div className="flex items-center justify-between gap-2 px-1">
        <SectionLabel>用量与额度</SectionLabel>
        <span className="min-w-0 truncate text-caption text-faint">
          {console_.label} · 近 30 天
        </span>
      </div>

      <div className="space-y-2.5 rounded-control border border-line bg-surface-soft px-3 py-2.5">
        {loadState === 'loading' ? (
          <div className="text-caption text-faint">用量加载中…</div>
        ) : loadState === 'error' ? (
          <div className="flex items-center gap-2 text-caption text-danger">
            <span className="min-w-0 flex-1">用量加载失败</span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setReloadKey((value) => value + 1)}
              leading={<IconRefresh size={11} />}
            >
              重试
            </Button>
          </div>
        ) : (
          <>
            {/* 近 30 天消耗（真实审计口径）+ 跳官方充值 */}
            <div className="flex items-center gap-2">
              <div className="min-w-0">
                <div className="text-caption text-faint">近 30 天消耗</div>
                <div className="text-regular font-semibold text-ink">{formatCost(spent30d)}</div>
              </div>
              <Tooltip label="前往模型供应商开放平台充值" side="top">
                <Button
                  variant="primary"
                  size="sm"
                  className="ml-auto"
                  onClick={() => window.open(console_.topUp, '_blank', 'noopener')}
                  trailing={<IconExternal size={12} />}
                >
                  充值
                </Button>
              </Tooltip>
            </div>

            <div className="grid grid-cols-3 gap-2 border-t border-line pt-2 text-caption">
              <div>
                <div className="text-faint">运行</div>
                <div className="mt-0.5 font-medium text-ink-soft">
                  {formatNumber(usage?.runs ?? 0)} 次
                </div>
              </div>
              <div>
                <div className="text-faint">tokens</div>
                <div className="mt-0.5 font-medium text-ink-soft">
                  {formatNumber(usage?.tokens ?? 0)}
                </div>
              </div>
              <div>
                <div className="text-faint">累计消耗</div>
                <div className="mt-0.5 font-medium text-ink-soft">{formatCost(spentAll)}</div>
              </div>
            </div>

            <div className="border-t border-line pt-2">
              <div className="flex items-center gap-1.5 text-caption text-faint">
                <Badge tone="neutral">按量计费</Badge>
                <Tooltip label={`查看 ${console_.label} 用量明细`} side="top">
                  <button
                    type="button"
                    onClick={() => window.open(console_.usage, '_blank', 'noopener')}
                    className="ml-auto inline-flex shrink-0 items-center gap-0.5 text-brand-strong hover:underline"
                  >
                    明细
                    <IconExternal size={10} />
                  </button>
                </Tooltip>
              </div>
              <p className="mt-1 text-caption leading-relaxed text-faint">
                消耗来自运行审计；充值与账单在 {console_.label} 开放平台
              </p>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
