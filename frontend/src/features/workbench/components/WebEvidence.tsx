import { useEffect, useRef, useState } from 'react';
import { IconLink } from '../../../shared/ui/Icons';
import type { TimelineItem } from '../state/workbench';

/**
 * 公开网页证据：把后端 `web.search` / `web.fetch` 的结构化结果摊成可读来源。
 *
 * 这里不重新判断可信度，只消费后端已经分好的 `source_tier` / `source_label` /
 * `published_at`。界面上必须把「官方一手」「专业主流」「社区二手」分开显示，
 * 不能把所有搜索结果揉成一条没有出处的链接列表。
 */
interface WebResult {
  ref?: string;
  title: string;
  url?: string;
  domain?: string;
  publishedAt?: string;
  tier: number;
  label: string;
  kind?: string;
  scopeLabel?: string;
}

interface WebSearchGroup {
  id: string;
  query: string;
  engine?: string;
  total?: number;
  results: WebResult[];
}

interface WebFetchItem {
  id: string;
  title: string;
  url?: string;
  domain?: string;
  publishedAt?: string;
  tier: number;
  label: string;
  scopeLabel?: string;
  format?: string;
  pages?: number;
  chars?: number;
}

export interface WebEvidenceData {
  searches: WebSearchGroup[];
  fetches: WebFetchItem[];
}

const TIER_LABEL: Record<number, string> = {
  1: '官方/一手',
  2: '专业/主流',
  3: '社区/二手',
  4: '未知/待核',
};

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function readString(record: Record<string, unknown>, key: string): string | undefined {
  const value = record[key];
  return typeof value === 'string' && value.trim() ? value.trim() : undefined;
}

function readNumber(record: Record<string, unknown>, key: string): number | undefined {
  const value = record[key];
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() && Number.isFinite(Number(value))) {
    return Number(value);
  }
  return undefined;
}

function tierOf(record: Record<string, unknown>): number {
  const tier = readNumber(record, 'source_tier');
  return tier && tier >= 1 && tier <= 4 ? Math.round(tier) : 4;
}

function labelOf(record: Record<string, unknown>, tier: number): string {
  return readString(record, 'source_label') ?? TIER_LABEL[tier] ?? '未知/待核';
}

function domainOf(url: string | undefined): string | undefined {
  if (!url) return undefined;
  try {
    return new URL(url).hostname.replace(/^www\./i, '');
  } catch {
    return undefined;
  }
}

/** 同一个 URL 在多轮检索里会重复出现；来源卡只保留第一次。 */
function sourceKey(url: string | undefined): string {
  if (!url) return '';
  try {
    const parsed = new URL(url);
    parsed.hash = '';
    return parsed.href.replace(/\/$/, '').toLowerCase();
  } catch {
    return url.trim().replace(/\/$/, '').toLowerCase();
  }
}

function shortDate(value: string | undefined): string | undefined {
  if (!value) return undefined;
  const matched = value.match(/(\d{4})-(\d{2})/);
  return matched ? `${matched[1]}-${matched[2]}` : undefined;
}

function resultOf(value: unknown): WebResult | null {
  const record = asRecord(value);
  if (!record) return null;
  const title = readString(record, 'title');
  if (!title) return null;
  const tier = tierOf(record);
  const rawUrl = readString(record, 'canonical_url') ?? readString(record, 'url');
  return {
    ref: readString(record, 'ref'),
    title,
    url: rawUrl,
    domain: readString(record, 'domain') ?? domainOf(rawUrl),
    publishedAt: shortDate(readString(record, 'published_at')),
    tier,
    label: labelOf(record, tier),
    kind: readString(record, 'source_kind'),
    scopeLabel: readString(record, 'source_scope_label'),
  };
}

/** 从本轮工具调用里抽出网页检索与已读原文，别的工具一概不碰。 */
export function collectWebEvidence(items: TimelineItem[]): WebEvidenceData {
  const searches: WebSearchGroup[] = [];
  const fetches: WebFetchItem[] = [];
  const seenSearchSources = new Set<string>();
  const seenFetchSources = new Set<string>();

  for (const item of items) {
    if (item.kind !== 'tool' || !item.tool.ok) continue;
    const name = item.tool.tool;
    const output = asRecord(item.tool.output);
    if (!output) continue;

    if (name === 'web.search' || name === 'web_search') {
      const data = asRecord(output.data) ?? output;
      const rawResults = data.results;
      if (!Array.isArray(rawResults)) continue;
      const results = rawResults
        .map(resultOf)
        .filter((result): result is WebResult => Boolean(result))
        .filter((result) => {
          const key = sourceKey(result.url);
          if (!key) return true;
          if (seenSearchSources.has(key)) return false;
          seenSearchSources.add(key);
          return true;
        });
      if (results.length === 0) continue;
      const input = asRecord(item.tool.input);
      searches.push({
        id: item.id,
        query:
          readString(data, 'query') ?? (input ? readString(input, 'query') : undefined) ?? '公开网页检索',
        engine: readString(data, 'engine'),
        total: readNumber(data, 'total'),
        results,
      });
      continue;
    }

    if (name === 'web.fetch' || name === 'web_fetch') {
      const url = readString(output, 'canonical_url') ?? readString(output, 'url');
      const key = sourceKey(url);
      if (key && seenFetchSources.has(key)) continue;
      if (key) seenFetchSources.add(key);
      const tier = tierOf(output);
      fetches.push({
        id: item.id,
        title: readString(output, 'title') ?? domainOf(url) ?? '已读网页',
        url,
        domain: readString(output, 'domain') ?? domainOf(url),
        publishedAt: shortDate(readString(output, 'published_at')),
        tier,
        label: labelOf(output, tier),
        scopeLabel: readString(output, 'source_scope_label'),
        format: readString(output, 'format'),
        pages: readNumber(output, 'pages'),
        chars: readNumber(output, 'chars'),
      });
    }
  }

  return { searches, fetches };
}

function tierClass(tier: number): string {
  if (tier === 1) return 'border-ok-line bg-ok-soft text-ok';
  if (tier === 2) return 'border-brand-line bg-brand-soft text-brand';
  if (tier === 3) return 'border-warn-line bg-warn-soft text-warn';
  return 'border-line bg-surface text-faint';
}

function SourceTag({ tier, label }: { tier: number; label: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-[4px] border px-1 py-[1px] text-[9.5px] leading-[1.45] ${tierClass(tier)}`}
    >
      {label}
    </span>
  );
}

/**
 * 来源标题：有 URL 就渲染成外链，没有才退化成普通文本。
 * 蓝色标题不能只是「看起来像链接」——用户点不动就会以为来源是假的。
 */
function SourceTitle({ title, url }: { title: string; url?: string }) {
  if (!url) {
    return (
      <span className="min-w-0 truncate" title={title}>
        {title}
      </span>
    );
  }
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      title={title}
      className="min-w-0 truncate text-brand-strong underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-brand/40"
    >
      {title}
    </a>
  );
}

function SourceMeta({
  domain,
  scope,
  date,
}: {
  domain?: string;
  scope?: string;
  date?: string;
}) {
  // 「正文页」是默认形态，不占来源行；只把子站/栏目这类容易误判的出处露出来。
  const visibleScope = scope && !['主站', '正文页', '未知'].includes(scope) ? scope : undefined;
  const text = [domain, visibleScope, date].filter(Boolean).join(' · ');
  if (!text) return null;
  return (
    <span className="ml-auto shrink-0 truncate pl-2 text-[11.2px] text-faint" title={text}>
      {text}
    </span>
  );
}

function SourceRow({
  index,
  tier,
  label,
  title,
  url,
  domain,
  scope,
  date,
}: {
  index: number;
  tier: number;
  label: string;
  title: string;
  url?: string;
  domain?: string;
  scope?: string;
  date?: string;
}) {
  return (
    <div className="flex min-h-[30px] items-center gap-2 border-b border-line/60 px-2.5 py-1.5 text-[12px] text-ink-soft last:border-b-0">
      <span className="w-[15px] shrink-0 tabular-nums text-[11px] text-faint">{index}</span>
      <SourceTitle title={title} url={url} />
      <SourceTag tier={tier} label={label} />
      <SourceMeta domain={domain} scope={scope} date={date} />
    </div>
  );
}

/**
 * 网页来源区：一张卡按「检索组 → 已读原文」铺开。
 *
 * 只在真的有 `web.*` 工具结果时出现；没有就不摆空壳，免得看起来像搜过。
 * 超过卡片高度只在卡内滚动，底部渐隐 + 头部「下滑」提示，交给用户自己翻。
 */
export function WebEvidence({ data }: { data: WebEvidenceData }) {
  const { searches, fetches } = data;
  const scrollRef = useRef<HTMLDivElement>(null);
  const [overflow, setOverflow] = useState(false);

  // 每个检索组最多铺 6 行；计数跟着真正渲染出来的行走，
  // 否则卡头写「32 条」、实际只显示 18 行，用户会以为来源丢了。
  const shownSearches = searches.map((search) => ({
    ...search,
    shown: search.results.slice(0, 6),
  }));
  const total =
    shownSearches.reduce((sum, search) => sum + search.shown.length, 0) + fetches.length;

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const sync = () => setOverflow(element.scrollHeight - element.clientHeight > 2);
    sync();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(sync);
    observer.observe(element);
    return () => observer.disconnect();
  }, [total]);

  if (searches.length === 0 && fetches.length === 0) return null;

  let index = 0;

  return (
    <section aria-label="网页来源" className="mx-auto mt-2 w-[calc(100%-2px)]">
      <div className="relative">
        <div
          ref={scrollRef}
          className="max-h-[176px] overflow-y-auto overscroll-contain rounded-[9px] border border-line bg-surface/55"
        >
          <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line bg-surface px-2.5 py-1.5">
            <IconLink size={11} className="shrink-0 text-faint" />
            <span className="text-[11.6px] text-ink-soft">网页来源</span>
            <span className="text-[11px] text-faint">{total} 条 · 已按来源分层</span>
            {overflow ? (
              <span className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-surface px-1.5 py-[2px] text-[10px] text-faint">
                <svg width="8" height="8" viewBox="0 0 10 10" fill="none" stroke="currentColor" strokeWidth="1.6">
                  <path d="M5 1.6 L5 8 M2 5.4 L5 8 L8 5.4" />
                </svg>
                下滑
              </span>
            ) : null}
          </div>

          {shownSearches.map((search) => {
            const mix = [search.engine, search.shown.length ? `${search.shown.length} 条` : '']
              .filter(Boolean)
              .join(' · ');
            return (
              <div key={search.id}>
                <div className="flex items-center gap-2 border-b border-line/60 px-2.5 py-1.5">
                  <span className="min-w-0 truncate text-[12px] text-ink-soft" title={search.query}>
                    {search.query}
                  </span>
                  {mix ? <span className="shrink-0 text-[11px] text-faint">{mix}</span> : null}
                </div>
                {search.shown.map((result) => {
                  index += 1;
                  return (
                    <SourceRow
                      key={`${search.id}-${result.ref ?? result.title}`}
                      index={index}
                      tier={result.tier}
                      label={result.label}
                      title={result.title}
                      url={result.url}
                      domain={result.domain}
                      scope={result.scopeLabel}
                      date={result.publishedAt}
                    />
                  );
                })}
              </div>
            );
          })}

          {fetches.length > 0 ? (
            <div>
              <div className="border-b border-line/60 px-2.5 py-1.5 text-[11px] text-faint">
                已打开原文
              </div>
              {fetches.map((fetch) => {
                index += 1;
                return (
                  <SourceRow
                    key={fetch.id}
                    index={index}
                    tier={fetch.tier}
                    label={fetch.label}
                    title={fetch.title}
                    url={fetch.url}
                    domain={fetch.domain}
                    scope={fetch.scopeLabel}
                    date={fetch.publishedAt}
                  />
                );
              })}
            </div>
          ) : null}
        </div>

        {overflow ? (
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-px bottom-px h-[26px] rounded-b-[9px] bg-gradient-to-t from-surface to-transparent"
          />
        ) : null}
      </div>
    </section>
  );
}
