/**
 * 联网取证展示组件。
 *
 * 职责：渲染来源分组、分级标签与抓取摘要；数据解析在 web-evidence-data.ts。
 */
import { useEffect, useRef, useState } from 'react';
import type { WebEvidenceData } from './web-evidence-data';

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
