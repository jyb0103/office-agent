/**
 * 联网取证数据解析模块。
 *
 * 职责：把工作台时间线里的检索 / 抓取事件整理成 WebEvidenceData，供 WebEvidence 组件与测试复用。
 * 不含 React 组件。
 */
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
