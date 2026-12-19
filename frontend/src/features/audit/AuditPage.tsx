import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
} from 'react';
import { createPortal } from 'react-dom';
import { PROVIDER_CONSOLES } from '../../shared/config/providers';
import { errorMessage } from '../../shared/lib/api';
import {
  formatCost,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
} from '../../shared/lib/format';
import { BarChart } from '../../shared/ui/BarChart';
import { IconChevronRight, IconExternal, IconRefresh } from '../../shared/ui/Icons';
import { PageShell } from '../../shared/ui/PageShell';
import {
  Badge,
  Button,
  Card,
  CardEmpty,
  CardError,
  CardLoading,
  Modal,
  SectionLabel,
} from '../../shared/ui/primitives';
import { Select } from '../../shared/ui/Select';
import { useSlidingIndicator } from '../../shared/ui/useSlidingIndicator';
import { sessionsApi } from '../sessions';
import { auditApi } from './api';
import type { AuditOut, ThreadOut, UsageOut } from '../../shared/api/types';

type RangeKey = 'today' | '7d' | '30d' | 'all';

const RANGE_OPTIONS: { value: RangeKey; label: string }[] = [
  { value: 'today', label: '今天' },
  { value: '7d', label: '近 7 天' },
  { value: '30d', label: '近 30 天' },
  { value: 'all', label: '全部' },
];

const RANGE_LABEL: Record<RangeKey, string> = {
  today: '今天',
  '7d': '近 7 天',
  '30d': '近 30 天',
  all: '全部',
};

/** 按模型 / 供应商的圆点配色：颜色只表示「不同来源」，不新增语义。 */
const MODEL_DOT_TONES = ['bg-brand', 'bg-ok', 'bg-accent', 'bg-warn'];

function statusTone(status: string): 'ok' | 'warn' | 'danger' | 'neutral' {
  if (status === 'completed') return 'ok';
  if (status === 'cancelled' || status === 'rejected') return 'warn';
  if (status === 'failed') return 'danger';
  return 'neutral';
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    completed: '已完成',
    cancelled: '已取消',
    rejected: '已拒绝',
    failed: '失败',
    running: '运行中',
  };
  return map[status] ?? status;
}

function ratio(value: number, total: number): number {
  return total > 0 ? value / total : 0;
}

/**
 * 审计页底部口径：保留单价与高峰规则，把「探测 / 会话标题 / 增强 / 失败重试」
 * 这一长串收成一句。完整原文仍在后端 price_note 里，需要时可在明细弹窗的
 * 短说明上悬停查看。
 */
function concisePriceNote(note: string | null | undefined): string {
  // 后端原文形如「……（元 / 百万 tokens，闲时基准）：输入未命中 ¥1、命中 ¥0.02、
  // 输出 ¥4；工作日高峰时段翻倍……」。只留冒号后到第一个分号之间的三档单价，
  // 再加上必须保留的两句边界；完整原文仍挂在 title 上。
  const price = note?.match(/：([^；。]+)/)?.[1]?.trim();
  if (price) {
    return `官方分时价：${price}（元/百万 tokens）；高峰翻倍。仅计成功调用，以账单为准。`;
  }
  return '按官方价估算 · 仅计成功调用，以账单为准。';
}

/** 统计卡（数值 + 说明）。`onDetail` 只给「消费金额 / Token 消耗」两张：
 *  底部说明已经写了口径，明细入口收在标题行右侧，小字、无底色，不抢主数字。 */
function KpiCard({
  label,
  value,
  hint,
  onDetail,
  children,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  onDetail?: () => void;
  children?: React.ReactNode;
}) {
  return (
    <Card className="stat-card-hover oa-glass group min-w-0 px-4 py-3">
      <div className="flex items-baseline gap-2">
        <div className="min-w-0 truncate text-caption text-faint">{label}</div>
        {onDetail ? (
          <button
            type="button"
            onClick={onDetail}
            aria-label={`查看${label}明细`}
            className="-mr-1 ml-auto inline-flex shrink-0 items-center gap-px rounded-control px-1 py-px text-[calc(10px*var(--font-scale))] text-faint transition-colors hover:bg-surface-soft hover:text-brand-strong focus-visible:text-brand-strong"
          >
            明细
            <IconChevronRight size={9} />
          </button>
        ) : null}
      </div>
      <div className="mt-1 flex items-baseline gap-1 text-[calc(26px*var(--font-scale))] leading-[1.15] font-semibold tracking-[-0.02em] tabular-nums text-ink">
        {value}
      </div>
      {children}
      {hint ? (
        <div className="mt-1 truncate text-caption text-faint" title={hint}>
          {hint}
        </div>
      ) : null}
    </Card>
  );
}

/** 消费金额 / Token 消耗的明细：只把聚合结果拆开给读者看，不另请求接口。
 *  两张卡共用一套弹窗，标题、合计口径和分项随 kind 切换。
 *
 *  口径文案只留一行，完整单价挂在 title 里：原来那段 200 多字的说明在 520px
 *  弹窗里占掉半屏，把「合计」和「按模型」挤成了脚注。 */
function UsageDetailDialog({
  kind,
  usage,
  rangeLabel,
  onClose,
}: {
  kind: 'cost' | 'tokens';
  usage: UsageOut;
  rangeLabel: string;
  onClose: () => void;
}) {
  const models = usage.by_model ?? [];
  const ledger = usage.ledger;
  // 顶部 KPI 与明细弹窗使用同一口径：有全量账本时优先账本，缺账本再退回运行内统计。
  const hit = ledger?.cache_hit_tokens ?? usage.cache_hit_tokens;
  const miss = ledger?.cache_miss_tokens ?? usage.cache_miss_tokens;
  const totalTokens = ledger?.tokens ?? usage.tokens;
  const output = ledger?.output_tokens ?? Math.max(0, totalTokens - hit - miss);
  const tokenTotal = hit + miss + output || totalTokens || 0;
  const callCount = ledger?.calls ?? usage.calls;
  const costTotal = ledger?.cost_cny ?? usage.cost_cny;
  const modelCostTotal = models.reduce((sum, model) => sum + model.cost_cny, 0) || usage.cost_cny;
  /** 0..1 的占比：formatPercent 会再乘 100，传百分数会变成 10000% */
  const share = (value: number, total: number) => (total > 0 ? value / total : 0);
  const isCost = kind === 'cost';
  const title = isCost ? '消费金额明细' : 'Token 消耗明细';
  const totalText = isCost ? formatCost(costTotal) : formatNumber(totalTokens);
  const breakdown = ledger?.cost_breakdown;
  const breakdownTotal = breakdown
    ? breakdown.cache_hit_cny + breakdown.cache_miss_cny + breakdown.output_cny
    : 0;

  return (
    <Modal
      title={title}
      subtitle={`${rangeLabel} · ${formatNumber(callCount)} 次记账请求 · ${
        isCost ? '估算值' : '仅真实调用'
      }`}
      size="md"
      onClose={onClose}
      footer={
        <Button variant="secondary" size="sm" data-modal-close onClick={onClose}>
          关闭
        </Button>
      }
    >
      <div className="space-y-3.5">
        <div className="rounded-control border border-line bg-surface-soft px-4 py-3">
          <div className="flex items-baseline justify-between gap-3">
            <div className="min-w-0">
              <div className="text-caption text-faint">
                {isCost ? '合计花费' : '合计 tokens'}
              </div>
              <div className="mt-0.5 text-[calc(24px*var(--font-scale))] leading-tight font-semibold tabular-nums text-ink">
                {totalText}
              </div>
            </div>
            <span className="shrink-0 rounded-chip border border-line bg-surface px-1.5 py-px text-[calc(10px*var(--font-scale))] text-muted">
              {isCost ? '估算值' : '仅真实调用'}
            </span>
          </div>
          {isCost ? (
            // 完整计价口径不铺在正文里：鼠标停在短说明上可看全文
            <p
              className="mt-1 truncate text-caption text-faint"
              title={usage.price_note ?? undefined}
            >
              按官方分时价估算 · 仅计成功调用 · 以供应商账单为准
            </p>
          ) : (
            <p className="mt-1 truncate text-caption text-faint">
              命中缓存 {formatNumber(hit)} · 未命中 {formatNumber(miss)} · 输出{' '}
              {formatNumber(output)}
            </p>
          )}
        </div>

        {isCost ? (
          <>
            <div className="grid grid-cols-3 gap-2 rounded-control border border-line bg-surface px-3 py-2">
              {[
                { label: '记账请求', value: formatNumber(callCount) },
                { label: '真实运行', value: formatNumber(usage.real_runs) },
                { label: '模型', value: `${models.length} 个` },
              ].map((item) => (
                <div key={item.label} className="min-w-0">
                  <div className="text-[calc(10px*var(--font-scale))] text-faint">
                    {item.label}
                  </div>
                  <div className="truncate text-caption font-medium tabular-nums text-ink">
                    {item.value}
                  </div>
                </div>
              ))}
            </div>

            {breakdown && breakdownTotal > 0 ? (
              <div>
                <SectionLabel>花费构成（全量账本）</SectionLabel>
                <div className="mt-2 space-y-2 text-caption">
                  {[
                    {
                      label: '缓存命中输入',
                      value: breakdown.cache_hit_cny,
                      tokens: ledger?.cache_hit_tokens ?? 0,
                      tone: 'bg-ok',
                    },
                    {
                      label: '缓存未命中输入',
                      value: breakdown.cache_miss_cny,
                      tokens: ledger?.cache_miss_tokens ?? 0,
                      tone: 'bg-warn',
                    },
                    {
                      label: '输出',
                      value: breakdown.output_cny,
                      tokens: ledger?.output_tokens ?? 0,
                      tone: 'bg-accent/70',
                    },
                  ].map((part) => (
                    <div key={part.label}>
                      <div className="flex items-baseline gap-2">
                        <span
                          aria-hidden
                          className={`h-2 w-2 shrink-0 rounded-full ${part.tone}`}
                        />
                        <span className="min-w-0 flex-1 truncate text-muted">
                          {part.label}
                          <span className="ml-1.5 text-[calc(10px*var(--font-scale))] text-faint">
                            {formatNumber(part.tokens)} tokens
                          </span>
                        </span>
                        <span className="shrink-0 tabular-nums text-ink">
                          {formatCost(part.value)}
                        </span>
                        <span className="w-11 shrink-0 text-right tabular-nums text-faint">
                          {formatPercent(share(part.value, breakdownTotal), 1)}
                        </span>
                      </div>
                      <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-sunken">
                        <span
                          className={`block h-full rounded-full ${part.tone}`}
                          style={{ width: `${share(part.value, breakdownTotal) * 100}%` }}
                        />
                      </div>
                    </div>
                  ))}
                  {ledger && ledger.cache_saved_cny > 0 ? (
                    <p className="pt-0.5 text-faint">
                      缓存命中已节省输入费用约{' '}
                      <b className="font-medium text-ok">{formatCost(ledger.cache_saved_cny)}</b>
                      （相对全部按未命中计价）。
                    </p>
                  ) : null}
                </div>
              </div>
            ) : null}

            <div>
              <SectionLabel>按模型拆分（运行内）</SectionLabel>
              {models.length === 0 ? (
                <p className="mt-2 text-caption text-faint">这段时间还没有模型用量。</p>
              ) : (
                <div className="mt-2 space-y-2">
                  {models.map((model, index) => (
                    <div key={model.model}>
                      <div className="flex items-baseline gap-2 text-caption">
                        <span
                          aria-hidden
                          className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                            MODEL_DOT_TONES[index % MODEL_DOT_TONES.length]
                          }`}
                        />
                        <span className="min-w-0 flex-1 truncate font-medium text-ink">
                          {model.model}
                        </span>
                        <span className="shrink-0 tabular-nums text-ink">
                          {formatCost(model.cost_cny)}
                        </span>
                        <span className="w-11 shrink-0 text-right tabular-nums text-faint">
                          {formatPercent(share(model.cost_cny, modelCostTotal), 1)}
                        </span>
                      </div>
                      <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-sunken">
                        <span
                          className="block h-full rounded-full bg-brand/70"
                          style={{ width: `${share(model.cost_cny, modelCostTotal) * 100}%` }}
                        />
                      </div>
                      <div className="mt-0.5 text-[calc(10px*var(--font-scale))] text-faint">
                        {formatNumber(model.runs)} 次 · {formatNumber(model.tokens)} tokens
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        ) : (
          <>
            <div>
              <SectionLabel>Token 构成</SectionLabel>
              <div className="mt-2 space-y-2 text-caption">
                {[
                  { label: '命中缓存', value: hit, tone: 'bg-brand/70' },
                  { label: '未命中', value: miss, tone: 'bg-warn/70' },
                  { label: '输出', value: output, tone: 'bg-accent/70' },
                ].map((part) => (
                  <div key={part.label}>
                    <div className="flex items-baseline gap-2">
                      <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${part.tone}`} />
                      <span className="min-w-0 flex-1 text-muted">{part.label}</span>
                      <span className="shrink-0 tabular-nums text-ink">
                        {formatNumber(part.value)}
                      </span>
                      <span className="w-11 shrink-0 text-right tabular-nums text-faint">
                        {formatPercent(share(part.value, tokenTotal), 1)}
                      </span>
                    </div>
                    <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-sunken">
                      <span
                        className={`block h-full rounded-full ${part.tone}`}
                        style={{ width: `${share(part.value, tokenTotal) * 100}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {ledger ? (
              <p className="rounded-control border border-line bg-surface-soft px-3 py-2 text-caption leading-relaxed text-faint">
                全量账本输入缓存命中率{' '}
                <b className="font-medium text-ok">{formatPercent(
                  (ledger.cache_hit_tokens + ledger.cache_miss_tokens) > 0
                    ? ledger.cache_hit_tokens / (ledger.cache_hit_tokens + ledger.cache_miss_tokens)
                    : 0,
                  1,
                )}</b>
                {ledger.cache_saved_cny > 0
                  ? `，已节省输入费用约 ${formatCost(ledger.cache_saved_cny)}（对比全未命中）。`
                  : '。'}
              </p>
            ) : null}

            <div>
              <SectionLabel>按模型拆分</SectionLabel>
              {models.length === 0 ? (
                <p className="mt-2 text-caption text-faint">这段时间还没有模型用量。</p>
              ) : (
                <div className="mt-2 space-y-2">
                  {models.map((model, index) => (
                    <div key={model.model} className="flex items-baseline gap-2 text-caption">
                      <span
                        aria-hidden
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          MODEL_DOT_TONES[index % MODEL_DOT_TONES.length]
                        }`}
                      />
                      <span className="min-w-0 flex-1 truncate font-medium text-ink">
                        {model.model}
                      </span>
                      <span className="shrink-0 tabular-nums text-ink">
                        {formatNumber(model.tokens)}
                      </span>
                      <span className="w-11 shrink-0 text-right tabular-nums text-faint">
                        {formatPercent(share(model.tokens, tokenTotal), 1)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}

function usageCounts(usage: UsageOut) {  const byStatus = usage.by_status ?? {};
  const completed = byStatus.completed ?? 0;
  const cancelled = (byStatus.cancelled ?? 0) + (byStatus.rejected ?? 0);
  const failed = byStatus.failed ?? 0;
  const running = byStatus.running ?? 0;
  const total = completed + cancelled + failed + running || usage.runs;
  return { completed, cancelled, failed, running, total };
}

function cacheRateOf(usage: UsageOut): number | null {
  // 优先用全量账本口径（含 run 外请求与失败重试，最接近供应商账单）；
  // 账本缺省时才退回运行内口径。
  const ledger = usage.ledger;
  if (ledger) {
    const ledgerTotal = ledger.cache_hit_tokens + ledger.cache_miss_tokens;
    if (ledgerTotal > 0) return ledger.cache_hit_tokens / ledgerTotal;
    if (ledger.cache_hit_rate > 0) return Math.min(1, ledger.cache_hit_rate / 100);
  }
  const total = usage.cache_hit_tokens + usage.cache_miss_tokens;
  return total > 0 ? usage.cache_hit_tokens / total : null;
}

/** 运行质量：状态构成 + 单次运行的平均值。 */
function QualityCard({ usage, rangeLabel }: { usage: UsageOut; rangeLabel: string }) {
  const counts = usageCounts(usage);
  const failedRate = counts.total > 0 ? counts.failed / counts.total : null;
  const cacheRate = cacheRateOf(usage);
  const realRuns = usage.real_runs > 0 ? usage.real_runs : 0;
  const avgTokens = realRuns > 0 ? Math.round(usage.tokens / realRuns) : null;
  const avgCost = realRuns > 0 ? usage.cost_cny / realRuns : null;

  const statuses = [
    { key: 'completed', label: '完成', value: counts.completed, dot: 'bg-ok' },
    { key: 'cancelled', label: '取消', value: counts.cancelled, dot: 'bg-warn' },
    { key: 'failed', label: '失败', value: counts.failed, dot: 'bg-danger' },
    ...(counts.running > 0
      ? [{ key: 'running', label: '运行中', value: counts.running, dot: 'bg-brand' }]
      : []),
  ];

  return (
    <Card className="oa-glass flex h-full min-w-0 flex-col overflow-hidden">
      <div className="flex min-h-[44px] items-center gap-2 border-b border-line px-4 py-2.5">
        <span className="text-regular font-semibold text-ink">运行质量</span>
        <span className="ml-auto text-caption text-faint">{rangeLabel}</span>
      </div>
      <div className="flex items-start gap-2 px-4 pt-3.5">
        <div className="flex items-baseline gap-1">
          <span className="text-[calc(26px*var(--font-scale))] leading-none font-semibold tracking-[-0.02em] tabular-nums text-ink">
            {formatNumber(usage.runs)}
          </span>
          <span className="text-caption text-muted">次运行</span>
        </div>
        <span className="ml-auto shrink-0 rounded-chip border border-line bg-surface-soft px-2 py-1 text-caption text-muted">
          平均 {formatDuration(usage.avg_elapsed_ms)}
        </span>
      </div>

      <div
        className="bar-grow mx-4 mt-3 flex h-2 overflow-hidden rounded-full bg-surface-sunken"
        role="img"
        aria-label={statuses.map((status) => `${status.label} ${status.value} 次`).join('，')}
      >
        {statuses.map((status) => (
          <span
            key={status.key}
            className={status.dot}
            style={{ width: `${ratio(status.value, counts.total) * 100}%` }}
          />
        ))}
      </div>

      <div
        className={`grid gap-2 px-4 pt-2.5 ${
          statuses.length === 4 ? 'grid-cols-4' : 'grid-cols-3'
        }`}
      >
        {statuses.map((status) => (
          <div key={status.key} className="text-caption text-faint">
            <div className="text-[calc(18px*var(--font-scale))] leading-tight font-semibold tabular-nums text-ink">
              {formatNumber(status.value)}
            </div>
            {status.label}
          </div>
        ))}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 border-t border-line px-4 pt-2.5 text-caption text-faint">
        <span>
          <b className="font-medium text-ink">
            {avgTokens == null ? '—' : formatNumber(avgTokens)}
          </b>{' '}
          平均 tokens / 真实运行
        </span>
        <span>
          <b className="font-medium text-ink">{avgCost == null ? '—' : formatCost(avgCost)}</b>{' '}
          平均花费 / 真实运行
        </span>
      </div>

      <div className="mt-2.5 flex items-center gap-2 px-4 text-caption text-faint">
        <span className="shrink-0">输入缓存命中</span>
        <span className="h-1 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken">
          <span
            className="block h-full rounded-full bg-ok"
            style={{ width: `${(cacheRate ?? 0) * 100}%` }}
          />
        </span>
        <b className="shrink-0 font-medium tabular-nums text-ink">
          {cacheRate == null ? '—' : formatPercent(cacheRate, 1)}
        </b>
      </div>

      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2.5 text-caption text-faint">
        <span>失败率 {failedRate == null ? '—' : formatPercent(failedRate, 1)}</span>
        <span>
          其中 {formatNumber(usage.real_runs)} 次真实 · {formatNumber(usage.mock_runs)} 次 mock
        </span>
      </div>
    </Card>
  );
}

/** 用量来源：模型、供应商、Token 构成合并成一个卡片，避免单模型时卡片太空。 */
function SourceCard({ usage, rangeLabel }: { usage: UsageOut; rangeLabel: string }) {
  const models = usage.by_model ?? [];
  const providers = usage.by_provider ?? [];
  const hit = usage.cache_hit_tokens;
  const miss = usage.cache_miss_tokens;
  const input = hit + miss;
  const output = Math.max(0, usage.tokens - input);
  const tokenTotal = hit + miss + output || usage.tokens || 0;
  const partPercent = (value: number) => (tokenTotal > 0 ? (value / tokenTotal) * 100 : 0);

  const insight =
    models.length === 0
      ? '这段时间还没有模型用量。'
      : models.length === 1
        ? `${rangeLabel}只有 1 个计费模型，100% 花费集中在 ${models[0]?.model ?? '当前模型'}。`
        : `${rangeLabel}有 ${models.length} 个计费模型，按 token 占比展示。`;

  return (
    <Card className="oa-glass flex h-full min-w-0 flex-col overflow-hidden">
      <div className="flex min-h-[44px] items-center gap-2 border-b border-line px-4 py-2.5">
        <span className="text-regular font-semibold text-ink">用量来源</span>
        <span className="ml-auto text-caption text-faint">价格按模型独立估算</span>
      </div>

      <div className="px-4 py-3">
        <SectionLabel>按模型</SectionLabel>
        <div className="mt-1.5 space-y-1.5">
          {models.length === 0 ? (
            <p className="text-caption text-faint">暂无模型用量</p>
          ) : (
            models.map((model, index) => (
              <div
                key={model.model}
                className="-mx-1 flex items-center gap-2 rounded-control px-1 py-0.5 text-caption transition-colors hover:bg-surface-hover/60"
              >
                <span
                  className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                    MODEL_DOT_TONES[index % MODEL_DOT_TONES.length]
                  }`}
                />
                <span className="min-w-0 truncate font-medium text-ink">{model.model}</span>
                <span className="min-w-0 truncate text-faint">
                  {formatNumber(model.runs)} 次 · {formatNumber(model.tokens)} tokens
                </span>
                <span className="ml-auto shrink-0 text-ink-soft">{formatCost(model.cost_cny)}</span>
              </div>
            ))
          )}
        </div>

        <SectionLabel className="mt-3">按供应商</SectionLabel>
        <div className="mt-1.5 space-y-1.5">
          {providers.length === 0 ? (
            <p className="text-caption text-faint">暂无供应商用量</p>
          ) : (
            providers.map((provider, index) => (
              <div
                key={provider.provider}
                className="-mx-1 flex items-center gap-2 rounded-control px-1 py-0.5 text-caption transition-colors hover:bg-surface-hover/60"
              >
                <span
                  className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                    MODEL_DOT_TONES[(index + 1) % MODEL_DOT_TONES.length]
                  }`}
                />
                <span className="min-w-0 truncate font-medium text-ink">{provider.provider}</span>
                <span className="min-w-0 truncate text-faint">
                  {formatNumber(provider.runs)} 次 · {formatNumber(provider.tokens)} tokens
                </span>
                <span className="ml-auto shrink-0 text-ink-soft">
                  {formatCost(provider.cost_cny)}
                </span>
              </div>
            ))
          )}
        </div>

        <SectionLabel className="mt-3">Token 构成</SectionLabel>
        <div className="mt-1.5 flex h-2 overflow-hidden rounded-full bg-surface-sunken">
          <span className="bg-brand" style={{ width: `${partPercent(hit)}%` }} />
          <span className="bg-warn" style={{ width: `${partPercent(miss)}%` }} />
          <span className="bg-accent" style={{ width: `${partPercent(output)}%` }} />
        </div>
        {/* 图例要有颜色孪生：色条上三段分别是缓存命中／未命中／输出，
            但下面这行只有数字和文字，读者根本对不上哪块颜色是哪一项。
            每项前面补一个同色圆点，色条和图例才是一套。 */}
        <div className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 text-note text-faint">
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-brand" />
            <span>
              <b className="font-medium text-ink">{formatNumber(hit)}</b> 命中缓存
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-warn" />
            <span>
              <b className="font-medium text-ink">{formatNumber(miss)}</b> 未命中
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-accent" />
            <span>
              <b className="font-medium text-ink">{formatNumber(output)}</b> 输出
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden
              className="h-2 w-2 shrink-0 rounded-full border border-line-strong bg-transparent"
            />
            <span>
              <b className="font-medium text-ink">{formatNumber(tokenTotal)}</b> 合计
            </span>
          </span>
        </div>

        <div className="mt-3 border-t border-line pt-2.5">
          <SectionLabel>调用结构</SectionLabel>
          <div className="mt-1.5 grid grid-cols-3 gap-2 text-caption text-faint">
            <span>
              <b className="block text-[calc(17px*var(--font-scale))] leading-tight font-semibold tabular-nums text-ink">
                {formatNumber(usage.calls)}
              </b>
              记账请求
            </span>
            <span>
              <b className="block text-[calc(17px*var(--font-scale))] leading-tight font-semibold tabular-nums text-ink">
                {usage.real_runs > 0 ? (usage.calls / usage.real_runs).toFixed(1) : '—'}
              </b>
              请求 / 真实运行
            </span>
            <span>
              <b className="block text-[calc(17px*var(--font-scale))] leading-tight font-semibold tabular-nums text-ink">
                {usage.calls > 0 ? formatCost(usage.cost_cny / usage.calls) : '—'}
              </b>
              每请求
            </span>
          </div>
        </div>
      </div>

      <div className="mt-auto border-t border-line bg-surface-soft px-4 py-2 text-caption leading-relaxed text-faint">
        {insight}
      </div>
    </Card>
  );
}

/** 花费最高的日期：用迷你条看相对高低，金额与运行量仍给准确数字。
 *  行高可伸展：日期少时铺满卡片，不留一块空白；多到超过卡片上限才在卡内滚动。 */
function TopDaysCard({ usage }: { usage: UsageOut }) {
  const days = [...usage.by_day].sort((a, b) => b.cost_cny - a.cost_cny).slice(0, 12);
  const maxCost = Math.max(...days.map((day) => day.cost_cny), 0);
  const scrollable = days.length > 4;

  return (
    <Card className="oa-glass flex h-full max-h-[25.5rem] min-w-0 flex-col overflow-hidden">
      <div className="flex min-h-[44px] items-center gap-2 border-b border-line px-4 py-2.5">
        <span className="text-regular font-semibold text-ink">花费最高的日期</span>
        <span className="ml-auto text-caption text-faint">
          {scrollable ? `前 ${days.length} 天 · 可滚动` : '按消费金额排序'}
        </span>
      </div>
      {days.length === 0 ? (
        <CardEmpty label="还没有消费记录" hint="完成一次真实运行后，这里会按天汇总" />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain px-4 py-1">
          {days.map((day, index) => (
            <div
              key={day.date}
              className={`group -mx-1 flex min-h-[3.1rem] flex-1 flex-col justify-center rounded-control px-1 py-1.5 transition-colors hover:bg-surface-hover/60 ${
                index === 0 ? '' : 'border-t border-line/70'
              }`}
            >
              <div className="flex items-center gap-2 text-caption">
                <span className="w-10 shrink-0 tabular-nums text-muted transition-colors group-hover:text-ink">
                  {day.date.slice(5)}
                </span>
                <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                  <span
                    className="block h-full rounded-full bg-brand/60 transition-colors group-hover:bg-brand"
                    style={{
                      width: `${maxCost > 0 ? Math.max(2, (day.cost_cny / maxCost) * 100) : 0}%`,
                    }}
                  />
                </span>
                <span className="w-14 shrink-0 text-right font-medium tabular-nums text-ink">
                  {formatCost(day.cost_cny)}
                </span>
              </div>
              <div className="mt-0.5 pl-12 text-[calc(10px*var(--font-scale))] text-faint">
                {formatNumber(day.runs)} 次运行 · {formatNumber(day.tokens)} tokens
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

/**
 * 充值入口：模型有好几个，所以悬停/点击先让用户挑供应商，再跳它的开放平台。
 * 面板用圆角卡片 + 圆角选项（跟全站自绘下拉一致，不用原生菜单）。
 */
function TopUpMenu({ usedProviders }: { usedProviders: string[] }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);
  const buttonRef = useRef<HTMLSpanElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const closeTimer = useRef<number | null>(null);

  // 用浮层渲染到 body：卡片本身会创建层叠上下文，面板放在卡片里会被下一张卡盖住
  const openMenu = () => {
    const rect = buttonRef.current?.getBoundingClientRect();
    if (!rect) return;
    setPos({ top: rect.bottom + 6, left: Math.max(8, rect.right - 224) });
    setOpen(true);
  };

  const closeMenu = (restoreFocus = false) => {
    setOpen(false);
    setPos(null);
    if (restoreFocus) buttonRef.current?.querySelector<HTMLButtonElement>('button')?.focus();
  };

  const focusFirstItem = () => {
    window.requestAnimationFrame(() => {
      menuRef.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus();
    });
  };

  const onMenuKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      closeMenu(true);
      return;
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    const items = Array.from(
      menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [],
    );
    if (items.length === 0) return;
    event.preventDefault();
    const current = items.indexOf(document.activeElement as HTMLButtonElement);
    const step = event.key === 'ArrowDown' ? 1 : -1;
    const next = current < 0 ? 0 : (current + step + items.length) % items.length;
    items[next]?.focus();
  };

  const cancelClose = () => {
    if (closeTimer.current !== null) {
      window.clearTimeout(closeTimer.current);
      closeTimer.current = null;
    }
  };

  // 鼠标从按钮移到面板中间会经过空隙，给一点延迟再收起
  const scheduleClose = () => {
    cancelClose();
    closeTimer.current = window.setTimeout(() => {
      setOpen(false);
      setPos(null);
    }, 180);
  };

  useEffect(() => {
    if (!open) return;
    const onScroll = () => {
      setOpen(false);
      setPos(null);
    };
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onScroll);
    };
  }, [open]);

  useEffect(() => () => cancelClose(), []);

  const keys = Object.keys(PROVIDER_CONSOLES);
  // 用过的供应商排前面，其余也列出来（方便给还没用过的模型充值）
  const ordered = [
    ...usedProviders.filter((key) => keys.includes(key)),
    ...keys.filter((key) => !usedProviders.includes(key)),
  ];

  return (
    <div onMouseEnter={openMenu} onMouseLeave={scheduleClose}>
      <span ref={buttonRef} className="inline-flex">
        <Button
          variant="primary"
          size="sm"
          aria-expanded={open}
          aria-haspopup="menu"
          onKeyDown={(event) => {
            if (event.key === 'Escape' && open) {
              event.preventDefault();
              closeMenu(true);
            }
          }}
          onClick={(event) => {
            if (open) {
              closeMenu();
              return;
            }
            openMenu();
            // detail=0 表示键盘触发（Enter/Space），把焦点送进菜单，Tab 才不会跑到旁边的刷新按钮
            if (event.detail === 0) focusFirstItem();
          }}
          trailing={<IconExternal size={12} />}
        >
          去充值
        </Button>
      </span>
      {open && pos
        ? createPortal(
            <div
              ref={menuRef}
              role="menu"
              tabIndex={-1}
              aria-label="选择要充值的模型供应商"
              style={{ top: pos.top, left: pos.left }}
              onKeyDown={onMenuKeyDown}
              onMouseEnter={cancelClose}
              onMouseLeave={scheduleClose}
              className="fixed z-[90] w-[14rem] rounded-2xl border border-line bg-surface p-1 shadow-pop"
            >
              <div className="px-2 py-1 text-caption text-faint">选择要充值的模型</div>
              {ordered.map((key) => {
                const entry = PROVIDER_CONSOLES[key];
                if (!entry) return null;
                return (
                  <button
                    key={key}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      window.open(entry.topUp, '_blank', 'noopener');
                      setOpen(false);
                      setPos(null);
                    }}
                    className="flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left text-mini text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
                  >
                    <span className="min-w-0 flex-1 truncate">{entry.label}</span>
                    {usedProviders.includes(key) ? <Badge tone="neutral">用过</Badge> : null}
                    <IconExternal size={12} className="shrink-0 text-faint" />
                  </button>
                );
              })}
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

/**
 * 审计用量（dsh 风格信息架构）：
 * 筛选 → 核心指标 → 每日趋势 + 运行质量 → 用量来源 + 花费最高的日期 → 运行明细。
 * 全部为后端真实聚合数据；充值跳转模型供应商开放平台。
 */
export function AuditPage() {
  const [threads, setThreads] = useState<ThreadOut[]>([]);
  const [threadId, setThreadId] = useState('');
  const [range, setRange] = useState<RangeKey>('30d');
  const [usage, setUsage] = useState<UsageOut | null>(null);
  const [audit, setAudit] = useState<AuditOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  /** 哪张指标卡的明细弹窗开着：消费金额 / Token 消耗 */
  const [detail, setDetail] = useState<'cost' | 'tokens' | null>(null);
  /** 每日趋势的画法：默认柱状，折线用于看走势 */
  const [chartMode, setChartMode] = useState<'bar' | 'line'>('line');
  const chartSlide = useSlidingIndicator<HTMLDivElement>(chartMode);

  useEffect(() => {
    void sessionsApi
      .listThreads()
      .then((response) => setThreads(response.data.threads))
      .catch(() => setThreads([]));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const rangeRes = await auditApi.getUsageSummary({
        threadId: threadId || undefined,
        range,
        limit: 500,
      });
      setUsage(rangeRes.data);
      if (threadId) {
        const auditResponse = await auditApi.getAudit(threadId);
        setAudit(auditResponse.data);
      } else {
        setAudit(null);
      }
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [range, threadId]);

  useEffect(() => {
    void load();
  }, [load]);

  const threadLabel = useMemo(() => {
    if (!threadId) return '全部会话';
    return threads.find((thread) => thread.thread_id === threadId)?.title ?? threadId;
  }, [threadId, threads]);

  /**
   * 按日序列：只画真的有调用的日期。
   *
   * 之前把近 30 天补齐成 30 根柱子，但本地数据只到 11-17，11-18 之后全是 0，
   * 图表右侧会空出一大段没有信息量的坐标轴。日期范围仍由上方筛选控制，
   * 图表只负责「有记录的那几天」，并在标题右侧说明有几天有调用。
   */
  const daySeries = useMemo(() => {
    return [...(usage?.by_day ?? [])]
      .sort((a, b) => a.date.localeCompare(b.date))
      .map((day) => ({ label: day.date.slice(5), value: day.cost_cny }));
  }, [usage]);

  const activeDaysLabel = useMemo(() => {
    if (range === 'today') return '今天';
    if (daySeries.length === 0) return RANGE_LABEL[range];
    return `${RANGE_LABEL[range]} · ${daySeries.length} 天有调用`;
  }, [daySeries.length, range]);

  const usedProviders = [...new Set((usage?.by_provider ?? []).map((item) => item.provider))];
  const cacheRate = usage ? cacheRateOf(usage) : null;
  // 顶部 KPI 优先展示全量账本（最接近供应商控制台）；缺账本时退回运行内口径。
  const ledger = usage?.ledger ?? null;
  const kpiCost = ledger?.cost_cny ?? usage?.cost_cny ?? 0;
  const kpiCalls = ledger?.calls ?? usage?.calls ?? 0;
  const kpiTokens = ledger?.tokens ?? usage?.tokens ?? 0;
  const kpiHit = ledger?.cache_hit_tokens ?? usage?.cache_hit_tokens ?? 0;
  const kpiMiss = ledger?.cache_miss_tokens ?? usage?.cache_miss_tokens ?? 0;

  const runs = audit?.runs ?? [];
  const artifacts = audit?.artifacts ?? [];

  return (
    <PageShell
      title="审计用量"
      description="运行消耗与用量趋势：数据来自每次运行的审计记录，充值请点右上角选供应商。"
      actions={
        <div className="flex items-center gap-2">
          <TopUpMenu usedProviders={usedProviders} />
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void load()}
            leading={<IconRefresh size={13} />}
            loading={loading}
          >
            刷新
          </Button>
        </div>
      }
    >
      {/* R54：审计页照搬预览稿质感的作用域（.au-canvas 规则在 tokens.css，不影响其它页面） */}
      <div className="au-canvas">
      {loading ? (
        <Card>
          <CardLoading label="正在汇总用量…" rows={4} />
        </Card>
      ) : loadError ? (
        <Card>
          <CardError message={loadError} onRetry={() => void load()} />
        </Card>
      ) : (
        <div className="space-y-4">
          {/* 筛选行：页面级总概括框，描边走 summary-frame 的彩色渐变 */}
          <Card className="summary-frame px-4 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1.5 text-caption text-muted">
                <span className="shrink-0">时间维度</span>
                <Select
                  value={range}
                  options={RANGE_OPTIONS.map((option) => ({
                    value: option.value,
                    label: option.label,
                  }))}
                  onChange={(next) => setRange(next as RangeKey)}
                  ariaLabel="时间维度"
                  className="w-[8.5rem]"
                  minWidth={140}
                />
              </div>
              <div className="flex items-center gap-1.5 text-caption text-muted">
                <span className="shrink-0">会话</span>
                <Select
                  value={threadId}
                  options={[
                    { value: '', label: '全部会话' },
                    ...threads.map((thread) => ({
                      value: thread.thread_id,
                      label: thread.title,
                    })),
                  ]}
                  onChange={(next) => setThreadId(next)}
                  ariaLabel="选择会话"
                  className="w-[14rem]"
                  minWidth={190}
                />
              </div>
              {threadId || range !== '30d' ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setThreadId('');
                    setRange('30d');
                  }}
                >
                  清除筛选条件
                </Button>
              ) : null}
              <span className="ml-auto text-caption text-faint">
                当前范围：{RANGE_LABEL[range]} · {threadLabel}
              </span>
            </div>
          </Card>

          {usage ? (
            <>
              {/* 核心指标：消费、请求、Token、缓存命中率 */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard
                  label="消费金额"
                  value={formatCost(kpiCost)}
                  hint={
                    ledger
                      ? `全量账本口径${ledger.cache_saved_cny > 0 ? ` · 缓存已省 ${formatCost(ledger.cache_saved_cny)}` : ''} · 估算值`
                      : '按官方价重算的估算值，非账单金额'
                  }
                  onDetail={() => setDetail('cost')}
                />
                <KpiCard
                  label="已记账请求"
                  value={formatNumber(kpiCalls)}
                  hint={
                    ledger
                      ? `全量账本 · 失败/重试 ${formatNumber(ledger.failed_calls)} 次 · ${formatNumber(
                          usage.real_runs,
                        )} 次真实运行`
                      : `${formatNumber(usage.real_runs)} 次真实运行 · ${formatNumber(
                          usage.mock_runs,
                        )} 次本地 mock 不计费`
                  }
                />
                <KpiCard
                  label="Token 消耗"
                  value={formatNumber(kpiTokens)}
                  hint={
                    kpiHit + kpiMiss > 0
                      ? `命中缓存 ${formatNumber(kpiHit)} · 未命中 ${formatNumber(kpiMiss)}`
                      : '仅统计真实调用，mock 不计入'
                  }
                  onDetail={() => setDetail('tokens')}
                />
                <KpiCard
                  label="输入缓存命中率"
                  value={
                    <>
                      <span>{cacheRate == null ? '—' : (cacheRate * 100).toFixed(1)}</span>
                      <span className="text-caption font-normal text-muted">%</span>
                    </>
                  }
                  hint={
                    ledger
                      ? ledger.cache_saved_cny > 0
                        ? `缓存已省 ${formatCost(ledger.cache_saved_cny)} · 未命中的输入仅占 ${(
                            100 - (cacheRate ?? 0) * 100
                          ).toFixed(1)}%`
                        : '按输入 命中/(命中+未命中) 计算'
                      : undefined
                  }
                >
                  {cacheRate == null ? null : (
                    <div className="bar-grow mt-2 flex h-1 overflow-hidden rounded-full bg-surface-sunken">
                      <span className="bg-ok" style={{ width: `${cacheRate * 100}%` }} />
                      <span className="bg-warn" style={{ width: `${(1 - cacheRate) * 100}%` }} />
                    </div>
                  )}
                </KpiCard>
              </div>

              {/* 每日趋势 + 运行质量 */}
              <div className="grid gap-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(300px,1fr)]">
                <Card className="oa-glass flex h-full min-w-0 flex-col">
                  <div className="border-b border-line px-4 pt-2.5 pb-1.5">
                    <div className="flex min-h-[22px] items-center gap-2">
                      <span className="text-regular font-semibold text-ink">每日消费金额（CNY）</span>
                      <span className="ml-auto text-caption text-faint">{activeDaysLabel}</span>
                    </div>
                    {/* 视图切换贴着标题下的横线右上角：不占正文宽度，也不跟日期图例抢位置 */}
                    <div className="mt-0.5 flex justify-end">
                      <div
                        ref={chartSlide.containerRef}
                        role="group"
                        aria-label="图表类型"
                        className="pill-slot relative inline-flex items-center rounded-full border border-line bg-surface-soft p-0.5"
                      >
                        <span
                          aria-hidden
                          className={`pill-knob pointer-events-none absolute top-0.5 bottom-0.5 rounded-full bg-surface shadow-card transition-[left,width] duration-[280ms] ease-[cubic-bezier(0.22,0.8,0.28,1)] ${
                            chartSlide.box.ready ? 'opacity-100' : 'opacity-0'
                          }`}
                          style={{ left: chartSlide.box.left, width: chartSlide.box.width }}
                        />
                        {[
                          { key: 'line' as const, label: '折线型' },
                          { key: 'bar' as const, label: '柱状型' },
                        ].map((item) => {
                          const on = chartMode === item.key;
                          return (
                            <button
                              key={item.key}
                              type="button"
                              aria-pressed={on}
                              data-active={on ? 'true' : 'false'}
                              onClick={() => setChartMode(item.key)}
                              className={`relative z-[1] inline-flex h-[22px] items-center rounded-full px-2 text-[calc(10px*var(--font-scale))] font-medium transition-colors ${
                                on
                                  ? 'text-ink'
                                  : 'text-muted hover:text-ink'
                              }`}
                            >
                              {item.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                  <div className="flex-1 px-2 pb-2 pt-3">
                    <BarChart
                      data={daySeries}
                      formatValue={(value) => formatCost(value)}
                      unit=""
                      height={180}
                      gapClassName="gap-2.5"
                      barClassName="mx-auto w-full max-w-[60px]"
                      mode={chartMode}
                    />
                  </div>
                  {usage.price_note ? (
                    <div
                      className="border-t border-line px-4 py-2 text-caption leading-relaxed text-faint"
                      title={usage.price_note}
                    >
                      {concisePriceNote(usage.price_note)}
                    </div>
                  ) : null}
                </Card>
                <QualityCard usage={usage} rangeLabel={RANGE_LABEL[range]} />
              </div>

              {/* 用量来源 + 花费最高的日期 */}
              <div className="grid gap-4 lg:grid-cols-2">
                <SourceCard usage={usage} rangeLabel={RANGE_LABEL[range]} />
                <TopDaysCard usage={usage} />
              </div>

              {/* 运行明细（选中会话后展示） */}
              {threadId ? (
                <>
                  <Card>
                    <div className="flex items-center gap-2 border-b border-line px-4 py-2.5">
                      <span className="text-regular font-semibold text-ink">运行明细</span>
                      <span className="text-caption text-faint">{runs.length} 条</span>
                    </div>
                    {runs.length === 0 ? (
                      <CardEmpty label="该会话还没有运行记录" />
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[640px] text-left text-caption">
                          <thead className="bg-surface-soft text-faint">
                            <tr>
                              <th className="px-3 py-2 font-medium">运行</th>
                              <th className="px-3 py-2 font-medium">状态</th>
                              <th className="px-3 py-2 font-medium">模型</th>
                              <th className="px-3 py-2 font-medium">tokens</th>
                              <th className="px-3 py-2 font-medium">成本</th>
                              <th className="px-3 py-2 font-medium">耗时</th>
                              <th className="px-3 py-2 font-medium">开始时间</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {runs.map((run) => (
                              <tr key={run.run_id} className="hover:bg-surface-soft">
                                <td className="px-3 py-2 font-mono text-mini text-ink">
                                  {run.run_id}
                                </td>
                                <td className="px-3 py-2">
                                  <Badge tone={statusTone(run.status)}>
                                    {statusLabel(run.status)}
                                  </Badge>
                                </td>
                                <td className="px-3 py-2 text-ink-soft">
                                  {run.provider}/{run.model}
                                </td>
                                <td className="px-3 py-2 text-ink-soft">
                                  {formatNumber(run.tokens)}
                                </td>
                                <td className="px-3 py-2 text-ink-soft">
                                  {formatCost(run.cost_cny)}
                                </td>
                                <td className="px-3 py-2 text-ink-soft">
                                  {formatDuration(run.elapsed_ms)}
                                </td>
                                <td className="px-3 py-2 text-ink-soft">
                                  {formatDateTime(run.started_at)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </Card>

                  <Card>
                    <div className="border-b border-line px-4 py-2.5 text-regular font-semibold text-ink">
                      产物清单
                    </div>
                    {artifacts.length === 0 ? (
                      <CardEmpty label="没有产物" />
                    ) : (
                      <ul className="max-h-[240px] divide-y divide-line overflow-y-auto">
                        {artifacts.map((artifact) => (
                          <li
                            key={artifact.artifact_id}
                            className="flex items-center gap-2 px-4 py-2 text-caption"
                          >
                            <Badge tone="neutral">{artifact.type}</Badge>
                            <span className="min-w-0 flex-1 truncate text-ink-soft">
                              {artifact.filename}
                            </span>
                            <a
                              href={artifact.download_url}
                              download={artifact.filename}
                              className="text-brand-strong hover:underline"
                            >
                              下载
                            </a>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>
                </>
              ) : null}
            </>
          ) : null}
        </div>
      )}
      </div>

      {detail && usage ? (
        <UsageDetailDialog
          kind={detail}
          usage={usage}
          rangeLabel={RANGE_LABEL[range]}
          onClose={() => setDetail(null)}
        />
      ) : null}
    </PageShell>
  );
}
