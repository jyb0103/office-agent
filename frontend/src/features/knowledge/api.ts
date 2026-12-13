/**
 * 知识库接口：search / outline / open / find / stats / collections / retrieve / cite。
 *
 * 主页面仍读 staticCorpus.ts 的示例内容；右上角「本机索引」弹窗走这里，
 * 读真实语料、知识域和引用位置。真实语料接入主视图时，把页面的
 * searchStatic 换成这里的 searchKnowledge，并按 contracts.ts 的形状映射字段即可。
 */
import { requestV1 } from '../../shared/lib/api';
import { readReviewCache, reviewFingerprint, writeReviewCache } from './reviewCache';
import type {
  KnowledgeCitation,
  KnowledgeCiteVerifyResponse,
  KnowledgeCollection,
  KnowledgeDocument,
  KnowledgeFindResponse,
  KnowledgeOpenResponse,
  KnowledgeOutlineResponse,
  KnowledgeRetrieveRequest,
  KnowledgeRetrieveResponse,
  KnowledgeReviewResponse,
  KnowledgeSearchResponse,
  KnowledgeSourceKind,
} from './contracts';

/** 待审知识包：只带审查用得到的字段。 */
export interface KnowledgePackReviewInput {
  id?: string;
  title: string;
  category: string;
  summary: string;
  audience?: string;
  updatedAt?: string;
  readMinutes?: number;
  tags: string[];
  sections: { id?: string; heading: string; body: string[]; bullets?: string[] }[];
  sources: { title: string; publisher: string; url: string; note?: string; origin?: string }[];
  resources: { name: string; filename: string; description: string; content: string }[];
}

export interface KnowledgeStats {
  blocks: number;
  documents: number;
  kinds: KnowledgeSourceKind[];
  collections?: string[];
  doc_types?: string[];
  languages?: string[];
  templates?: string[];
  tags: string[];
  updatedAt?: string;
}

export interface KnowledgeSearchFilters {
  source?: string;
  kind?: KnowledgeSourceKind;
  tag?: string;
  collection?: string;
  doc_type?: string;
  lang?: string;
  template?: string;
}

function queryString(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

export async function searchKnowledge(
  query: string,
  topK = 20,
  filters: KnowledgeSearchFilters = {},
): Promise<KnowledgeSearchResponse> {
  const path = `/knowledge/search${queryString({
    q: query,
    top_k: topK,
    source: filters.source,
    kind: filters.kind,
    tag: filters.tag,
    collection: filters.collection,
    doc_type: filters.doc_type,
    lang: filters.lang,
    template: filters.template,
  })}`;
  const response = await requestV1<KnowledgeSearchResponse>(path, 'GET');
  return response.data;
}

export async function knowledgeStats(): Promise<KnowledgeStats> {
  const response = await requestV1<KnowledgeStats>('/knowledge/stats', 'GET');
  return response.data;
}

export async function knowledgeDocuments(collection = ''): Promise<KnowledgeDocument[]> {
  const path = `/knowledge/documents${queryString({ collection })}`;
  const response = await requestV1<KnowledgeDocument[]>(path, 'GET');
  return response.data;
}

export async function knowledgeCollections(): Promise<KnowledgeCollection[]> {
  const response = await requestV1<KnowledgeCollection[]>('/knowledge/collections', 'GET');
  return response.data;
}

export async function knowledgeOutline(
  source = '',
  collection = '',
): Promise<KnowledgeOutlineResponse> {
  const path = `/knowledge/outline${queryString({ source, collection })}`;
  const response = await requestV1<KnowledgeOutlineResponse>(path, 'GET');
  return response.data;
}

export async function openKnowledgeChunk(
  chunkId: string,
  maxChars = 2000,
): Promise<KnowledgeOpenResponse> {
  const path = `/knowledge/open/${encodeURIComponent(chunkId)}${queryString({ max_chars: maxChars })}`;
  const response = await requestV1<KnowledgeOpenResponse>(path, 'GET');
  return response.data;
}

export async function findKnowledge(
  pattern: string,
  options: { source?: string; collection?: string; limit?: number } = {},
): Promise<KnowledgeFindResponse> {
  const path = `/knowledge/find${queryString({
    pattern,
    source: options.source,
    collection: options.collection,
    limit: options.limit ?? 20,
  })}`;
  const response = await requestV1<KnowledgeFindResponse>(path, 'GET');
  return response.data;
}

/** Agent 预检索：一次拿到带编号的简报与引用台账，正文不直接暴露给用户。 */
export async function retrieveKnowledge(
  request: KnowledgeRetrieveRequest,
): Promise<KnowledgeRetrieveResponse> {
  const response = await requestV1<KnowledgeRetrieveResponse>('/knowledge/retrieve', 'POST', {
    body: JSON.stringify(request),
  });
  return response.data;
}

/** 交付前核对引用：引用的 chunk 还在、引文仍能在原文里找到。 */
export async function verifyKnowledgeCitations(
  citations: KnowledgeCitation[],
): Promise<KnowledgeCiteVerifyResponse> {
  const response = await requestV1<KnowledgeCiteVerifyResponse>('/knowledge/cite/verify', 'POST', {
    body: JSON.stringify({ citations }),
  });
  return response.data;
}

/**
 * 知识包准入审查：入库前先问一遍「这份内容够不够格」。
 *
 * 规则在后端 knowledge_review.py，与灌入脚本共用同一份判定，
 * 所以「接口说合格」和「脚本说合格」永远是同一个结论。
 *
 * 一次审一整批：页面上每张卡片都要显示自己的准入结论，
 * 一个包发一次请求会把列表加载拖垮。
 *
 * 两条降噪：
 * 1. 内容没改就直接用上次的结论（会话级缓存），切回知识库页 0 请求；
 * 2. 请求标成 `quiet`，不占顶部光带——列表正文是本地数据同步渲染的，
 *    这份结论只是给卡片补一个标记，晚半秒到不该让整页看起来在加载。
 */
export async function reviewKnowledgePacks(
  packs: readonly KnowledgePackReviewInput[],
): Promise<KnowledgeReviewResponse> {
  const fingerprint = reviewFingerprint(packs);
  const cached = readReviewCache(fingerprint);
  if (cached) return cached;

  const response = await requestV1<KnowledgeReviewResponse>('/knowledge/review', 'POST', {
    body: JSON.stringify({ packs }),
    quiet: true,
  });
  writeReviewCache(fingerprint, response.data);
  return response.data;
}
