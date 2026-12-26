import { useEffect, useRef, useState } from 'react';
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
  /** 同站群已经证实本机打不开（校内网 / 安全网关拦），只留文字不给跳转。 */
  blocked?: boolean;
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

/**
 * 站群键：把 a.b.zknu.edu.cn 归到 zknu.edu.cn，用来判断「这个学校/单位的站打不开」。
 *
 * 学校站点的 WAF 一般按主域拦，命中的往往是整片子站（首页、教务处、人事处）。
 * 只按完整 host 记，用户点到同站另一个子域还是会撞墙。
 */
function siteKeyOf(host: string | undefined): string | undefined {
  if (!host) return undefined;
  const parts = host.toLowerCase().replace(/^www\./, '').split('.');
  if (parts.length <= 2) return parts.join('.');
  // .edu.cn / .com.cn / .gov.cn 这类二级后缀，主域是最后三段
  const tail2 = parts.slice(-2).join('.');
  if (/^(edu|com|gov|org|net)\.cn$/.test(tail2)) return parts.slice(-3).join('.');
  return tail2;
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

  // 先扫一遍失败的 web.fetch：那是「本机确实打不开」的硬证据。
  // 只把它用来标注，不从来源里删——来源是给用户核对真假的，删了就变成死无对证。
  const blockedSites = new Set<string>();
  for (const item of items) {
    if (item.kind !== 'tool' || item.tool.ok) continue;
    const name = item.tool.tool;
    if (name !== 'web.fetch' && name !== 'web_fetch') continue;
    const output = asRecord(item.tool.output);
    const input = asRecord(item.tool.input);
    const url =
      (output && (readString(output, 'canonical_url') ?? readString(output, 'url'))) ??
      (input ? readString(input, 'url') : undefined);
    const key = siteKeyOf(domainOf(url));
    if (key) blockedSites.add(key);
  }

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
        .map((result) => {
          const key = siteKeyOf(result.domain ?? domainOf(result.url));
          return key && blockedSites.has(key) ? { ...result, blocked: true } : result;
        })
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
function SourceTitle({
  title,
  url,
  blocked = false,
}: {
  title: string;
  url?: string;
  blocked?: boolean;
}) {
  // 打不开的站点不给链接：点过去只会撞上安全网关的拦截页，
  // 看起来像我们给了个假来源。保留标题和域名，并单独挂「原文打不开」。
  if (!url || blocked) {
    return (
      <span className="min-w-0 truncate" title={blocked ? `${title}（原文打不开，只能引用搜索摘要）` : title}>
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

/** 原文打不开的站点：说清楚「只能看摘要」，别让用户以为链接坏了。 */
function BlockedTag() {
  return (
    <span
      className="inline-flex shrink-0 items-center rounded-[4px] border border-warn-line bg-warn-soft px-1 py-[1px] text-[9.5px] leading-[1.45] text-warn"
      title="本机打不开这个站点的正文（多为校内网限制或被安全网关拦截），只能引用搜索摘要"
    >
      原文打不开
    </span>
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
  blocked,
}: {
  index: number;
  tier: number;
  label: string;
  title: string;
  url?: string;
  domain?: string;
  scope?: string;
  date?: string;
  blocked?: boolean;
}) {
  return (
    <div className="flex min-h-[30px] items-center gap-2 border-b border-line/60 px-2.5 py-1.5 text-[12px] text-ink-soft last:border-b-0">
      <span className="w-[15px] shrink-0 tabular-nums text-[11px] text-faint">{index}</span>
      <SourceTitle title={title} url={url} blocked={blocked} />
      <SourceTag tier={tier} label={label} />
      {blocked ? <BlockedTag /> : null}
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
export function WebEvidence({
  data,
  inline = false,
}: {
  data: WebEvidenceData;
  /** 嵌进「深度思考」正文时用：去掉外层留白和卡内限高，跟着推理一起滚。 */
  inline?: boolean;
}) {
  const { searches, fetches } = data;
  const scrollRef = useRef<HTMLDivElement>(null);
  const [overflow, setOverflow] = useState(false);

  // 每个检索组最多铺 6 行；嵌进深度思考时只铺 4 行——那一块本身就在滚动，
  // 再堆满会让「思考」整段被来源挤到看不见。计数跟着真正渲染出来的行走，
  // 否则卡头写「32 条」、实际只显示 18 行，用户会以为来源丢了。
  const perGroup = inline ? 4 : 6;
  const shownSearches = searches.map((search) => ({
    ...search,
    shown: search.results.slice(0, perGroup),
  }));
  const total =
    shownSearches.reduce((sum, search) => sum + search.shown.length, 0) + fetches.length;
  // 打不开的站点数量：有就补一句说明，别让「蓝链没了」变成新的疑惑。
  const blockedCount = shownSearches.reduce(
    (sum, search) => sum + search.shown.filter((result) => result.blocked).length,
    0,
  );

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

  // 序号用纯前缀和算，不在 JSX 回调里改写外部变量（避免渲染后继续改闭包变量）。
  const searchOffsets = shownSearches.map((_, groupIndex) =>
    shownSearches
      .slice(0, groupIndex)
      .reduce((sum, group) => sum + group.shown.length, 0),
  );
  const fetchOffset = shownSearches.reduce((sum, group) => sum + group.shown.length, 0);

  return (
    <section
      aria-label="网页来源"
      className={inline ? 'mt-2 w-full' : 'mx-auto mt-2 w-[calc(100%-2px)]'}
    >
      <div className="relative">
        <div
          ref={scrollRef}
          className={
            inline
              ? 'overflow-hidden rounded-[8px] border border-line/80 bg-surface/40'
              : 'max-h-[176px] overflow-y-auto overscroll-contain rounded-[9px] border border-line bg-surface/55'
          }
        >
          <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line bg-surface px-2.5 py-1.5">
            <span className="text-[11.6px] text-ink-soft">网页来源</span>
            <span className="text-[11px] text-faint">{total} 条 · 已按来源分层</span>
            {overflow && !inline ? (
              <span className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-surface px-1.5 py-[2px] text-[10px] text-faint">
                <svg width="8" height="8" viewBox="0 0 10 10" fill="none" stroke="currentColor" strokeWidth="1.6">
                  <path d="M5 1.6 L5 8 M2 5.4 L5 8 L8 5.4" />
                </svg>
                下滑
              </span>
            ) : null}
          </div>

          {shownSearches.map((search, groupIndex) => {
            const rest = search.results.length - search.shown.length;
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
                {search.shown.map((result, rowIndex) => {
                  return (
                    <SourceRow
                      key={`${search.id}-${result.ref ?? result.title}`}
                      index={(searchOffsets[groupIndex] ?? 0) + rowIndex + 1}
                      tier={result.tier}
                      label={result.label}
                      title={result.title}
                      url={result.url}
                      domain={result.domain}
                      scope={result.scopeLabel}
                      date={result.publishedAt}
                      blocked={result.blocked}
                    />
                  );
                })}
                {rest > 0 ? (
                  <div className="border-b border-line/60 px-2.5 py-1 text-[11px] text-faint">
                    这一组另 {rest} 条未展开
                  </div>
                ) : null}
              </div>
            );
          })}

          {fetches.length > 0 ? (
            <div>
              <div className="border-b border-line/60 px-2.5 py-1.5 text-[11px] text-faint">
                已打开原文
              </div>
              {fetches.map((fetch, fetchIndex) => {
                return (
                  <SourceRow
                    key={fetch.id}
                    index={fetchOffset + fetchIndex + 1}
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

      {blockedCount > 0 ? (
        <p className="px-2.5 pt-1 text-[10.5px] leading-[1.55] text-faint">
          标「原文打不开」的站点需要校内网络，或被安全网关拦截了本机访问：
          只引用搜索摘要，不提供跳转。
        </p>
      ) : null}
    </section>
  );
}
