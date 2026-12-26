/**
 * 整库审查的会话缓存：内容没变就别再问一遍后端。
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { readReviewCache, reviewFingerprint, writeReviewCache } from './reviewCache';
import type { KnowledgePackReviewInput } from './api';

function pack(overrides: Partial<KnowledgePackReviewInput> = {}): KnowledgePackReviewInput {
  return {
    id: 'kb-word-01',
    title: 'Word 排版',
    category: 'word',
    summary: '摘要够长够长够长够长够长够长够长够长够长',
    updatedAt: '2026-12-01',
    tags: ['word', '排版', '公文'],
    sections: [{ heading: '一', body: ['正文'] }],
    sources: [],
    resources: [],
    ...overrides,
  };
}

describe('reviewFingerprint', () => {
  it('同一批内容指纹稳定', () => {
    const packs = [pack(), pack({ id: 'kb-word-02', title: '第二份' })];
    expect(reviewFingerprint(packs)).toBe(reviewFingerprint([...packs]));
  });

  it('改了 updatedAt 指纹就变', () => {
    const before = reviewFingerprint([pack()]);
    const after = reviewFingerprint([pack({ updatedAt: '2026-12-11' })]);
    expect(after).not.toBe(before);
  });

  it('增删一个包指纹就变', () => {
    const one = reviewFingerprint([pack()]);
    const two = reviewFingerprint([pack(), pack({ id: 'kb-x' })]);
    expect(two).not.toBe(one);
  });
});

describe('缓存读写', () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it('写进去能按同一指纹读回来，计数由 items 重算', () => {
    const fingerprint = reviewFingerprint([pack()]);
    writeReviewCache(fingerprint, {
      total: 2,
      passed: 1,
      warned: 1,
      failed: 0,
      items: [
        { subject: 'A', pack_id: 'a', verdict: 'pass', passed: true, issues: [] },
        { subject: 'B', pack_id: 'b', verdict: 'warn', passed: true, issues: [] },
      ],
    });

    const hit = readReviewCache(fingerprint);
    expect(hit?.items).toHaveLength(2);
    expect(hit?.passed).toBe(1);
    expect(hit?.warned).toBe(1);
    expect(hit?.failed).toBe(0);
  });

  it('指纹不匹配就当没缓存', () => {
    writeReviewCache('122-abc', {
      total: 1,
      passed: 1,
      warned: 0,
      failed: 0,
      items: [{ subject: 'A', pack_id: 'a', verdict: 'pass', passed: true, issues: [] }],
    });
    expect(readReviewCache('122-def')).toBeNull();
  });

  it('存储里是坏 JSON 时不抛错，只是当没缓存', () => {
    window.sessionStorage.setItem('oa.knowledge.review.v1', '{不是 json');
    expect(readReviewCache('any')).toBeNull();
  });
});
