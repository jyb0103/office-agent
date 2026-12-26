/**
 * 知识库「整库准入审查」的会话级缓存。
 *
 * 为什么需要：122 个知识包的审查结论只取决于内容本身，但页面每次打开都会
 * 把整库重新送审一遍（536 KB 请求 + 后端要做批内两两查重）。结论不变，
 * 重复请求纯属浪费——切回知识库页时用户看到的就是顶部光带又亮了一次。
 *
 * 缓存键是「包数 + 每个包的 id/updatedAt/篇幅」算出的指纹：任何一份内容
 * 改动，指纹就变，自然失效；没改动就直接用上次的结论，0 请求。
 */
import type { KnowledgePackReviewInput } from './api';
import type { KnowledgeReviewItem, KnowledgeReviewResponse } from './contracts';

const STORAGE_KEY = 'oa.knowledge.review.v1';

interface StoredReview {
  fingerprint: string;
  savedAt: number;
  items: KnowledgeReviewItem[];
}

/** 122 条 id 串起来太长，用 FNV-1a 折成 32 位，再拼上包数。 */
export function reviewFingerprint(packs: readonly KnowledgePackReviewInput[]): string {
  let seed = '';
  for (const pack of packs) {
    seed += `${pack.id ?? ''}|${pack.updatedAt ?? ''}|${pack.title.length}|${pack.sections.length};`;
  }
  let hash = 0x811c9dc5;
  for (let index = 0; index < seed.length; index += 1) {
    hash ^= seed.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return `${packs.length}-${hash.toString(36)}`;
}

function storage(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function readReviewCache(fingerprint: string): KnowledgeReviewResponse | null {
  const store = storage();
  if (!store) return null;
  try {
    const raw = store.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredReview;
    if (parsed.fingerprint !== fingerprint || !Array.isArray(parsed.items)) return null;
    return {
      total: parsed.items.length,
      passed: parsed.items.filter((item) => item.verdict === 'pass').length,
      warned: parsed.items.filter((item) => item.verdict === 'warn').length,
      failed: parsed.items.filter((item) => item.verdict === 'fail').length,
      items: parsed.items,
    };
  } catch {
    return null;
  }
}

export function writeReviewCache(
  fingerprint: string,
  response: KnowledgeReviewResponse,
): void {
  const store = storage();
  if (!store) return;
  try {
    const payload: StoredReview = {
      fingerprint,
      savedAt: Date.now(),
      items: response.items,
    };
    store.setItem(STORAGE_KEY, JSON.stringify(payload));
  } catch {
    /* 配额满 / 隐私模式：放弃缓存，下次重新审一遍，不影响正确性 */
  }
}
