import { describe, expect, it } from 'vitest';
import {
  KNOWLEDGE_CATEGORY_DOMAIN,
  KNOWLEDGE_CATEGORY_DOMAIN_FULL,
  KNOWLEDGE_CATEGORY_STATS,
  KNOWLEDGE_DOMAINS,
  KNOWLEDGE_DOMAIN_BY_ID,
  KNOWLEDGE_EFFECTIVE_DOMAINS,
  KNOWLEDGE_PACKS,
  KNOWLEDGE_TOTAL_PACKS,
  KNOWLEDGE_TOTAL_SECTIONS,
  markdownToHtml,
  markdownToPlainText,
  packToMarkdown,
  packsOfCategory,
  packsOfDomain,
  resourceFormats,
  searchKnowledgePacks,
  tableToCsv,
} from './knowledgePacks';

describe('knowledgePacks', () => {
  it('每个知识包都有章节、来源和可下载资料', () => {
    expect(KNOWLEDGE_PACKS).toHaveLength(KNOWLEDGE_TOTAL_PACKS);
    expect(KNOWLEDGE_TOTAL_SECTIONS).toBeGreaterThanOrEqual(48);
    for (const pack of KNOWLEDGE_PACKS) {
      expect(pack.sections.length).toBeGreaterThanOrEqual(3);
      expect(pack.sources.length).toBeGreaterThanOrEqual(1);
      expect(pack.resources.length).toBeGreaterThanOrEqual(1);
      for (const source of pack.sources) {
        expect(source.url).toMatch(/^https?:\/\//);
      }
      for (const section of pack.sections) {
        expect(section.body.length).toBeGreaterThanOrEqual(2);
      }
    }
    expect(KNOWLEDGE_CATEGORY_STATS.reduce((sum, item) => sum + item.count, 0)).toBe(
      KNOWLEDGE_TOTAL_PACKS,
    );
  });

  it('搜索会匹配章节正文，并给出命中章节', () => {
    const result = searchKnowledgePacks('参考文献');
    expect(result.matched).toBeGreaterThan(0);
    expect(result.hits.some((hit) => hit.pack.id === 'KB-THESIS-02')).toBe(true);
    expect(result.hits[0]?.snippet.length).toBeGreaterThan(0);
    expect(result.hits[0]?.matchedSection.length).toBeGreaterThan(0);
  });

  it('按分类浏览会限制在当前领域', () => {
    const result = searchKnowledgePacks('', 'Word 排版', 0);
    expect(result.hits.length).toBeGreaterThan(0);
    expect(result.hits.every((hit) => hit.pack.category === 'Word 排版')).toBe(true);
    expect(result.pageCount).toBe(1);
  });

  it('只选领域时，列表里只剩这个领域的包', () => {
    // 之前选了领域却不过滤：标题写着「领域 · 合规与法务」，列表还是随便翻翻。
    const result = searchKnowledgePacks('', null, 0, 'compliance');
    expect(result.hits.length).toBeGreaterThan(0);
    for (const hit of result.hits) {
      expect(KNOWLEDGE_CATEGORY_DOMAIN[hit.pack.category]).toBe('compliance');
    }
    expect(result.matched).toBe(packsOfDomain('compliance').length);
  });

  it('领域与分类叠加时，取两者交集', () => {
    const result = searchKnowledgePacks('', '合同审阅', 0, 'compliance');
    expect(result.hits.length).toBeGreaterThan(0);
    expect(result.hits.every((hit) => hit.pack.category === '合同审阅')).toBe(true);
  });

  it('整包 Markdown 带正文、资料和来源链接', () => {
    const pack = KNOWLEDGE_PACKS[0];
    expect(pack).toBeDefined();
    if (!pack) return;
    const source = pack.sources[0];
    const resource = pack.resources[0];
    expect(source).toBeDefined();
    expect(resource).toBeDefined();
    if (!source || !resource) return;

    const markdown = packToMarkdown(pack);
    expect(markdown).toContain(`# ${pack.title}`);
    expect(markdown).toContain('## 可下载资料');
    expect(markdown).toContain('## 参考来源');
    expect(markdown).toContain(source.url);
    expect(markdown).toContain(resource.filename);
  });

  /* ── 领域体系 ────────────────────────────────────────────────── */

  it('每个分类都归到某个领域，没有落单的', () => {
    for (const entry of KNOWLEDGE_CATEGORY_STATS) {
      const domainId = KNOWLEDGE_CATEGORY_DOMAIN[entry.name];
      expect(domainId, `分类「${entry.name}」没有所属领域`).toBeTruthy();
      const domain = domainId ? KNOWLEDGE_DOMAIN_BY_ID.get(domainId) : undefined;
      expect(domain?.categories).toContain(entry.name);
    }
  });

  /* 新加知识包时，分类必须挂到人工维护的领域表里。
     挂漏了不会报错——兜底逻辑会把分类归到「其他」域，页面看着正常，
     但这个分类被拆到了另一个主题域下面，读者按主题浏览时看不到它。
     所以在这里卡死：只要有分类落在兜底域，测试就红。 */
  it('没有分类掉进兜底的「其他」域', () => {
    const fallback = KNOWLEDGE_EFFECTIVE_DOMAINS.find((d) => d.id === 'other');
    expect(
      fallback?.categories ?? [],
      `这些分类没挂到人工领域表里，已被兜底归到「其他」域：${(fallback?.categories ?? []).join('、')}`,
    ).toEqual([]);
  });

  it('兜底映射覆盖全部分类，漏挂的也能被查到', () => {
    for (const entry of KNOWLEDGE_CATEGORY_STATS) {
      expect(KNOWLEDGE_CATEGORY_DOMAIN_FULL[entry.name]).toBeTruthy();
    }
  });

  it('领域里的子分类数与实际知识包数一致', () => {
    for (const domain of KNOWLEDGE_DOMAINS) {
      const packs = packsOfDomain(domain.id);
      expect(packs.length).toBeGreaterThan(0);
      for (const category of domain.categories) {
        expect(packsOfCategory(category).length).toBeGreaterThan(0);
      }
    }
  });

  it('论文格式与论文模板都能搜到，且落在论文的三个细分类里', () => {
    // 领域细分后，「论文」被拆成结构与版式、文献与引用、模板与提交三栏；
    // 用户和推荐词仍按旧说法搜，所以旧词必须还能命中。
    const thesisCategories = ['结构与版式', '文献与引用', '模板与提交'];
    const merged = searchKnowledgePacks('论文格式');
    expect(merged.matched).toBeGreaterThan(0);
    expect(merged.hits.every((hit) => thesisCategories.includes(hit.pack.category))).toBe(true);

    const templates = searchKnowledgePacks('论文模板');
    expect(templates.matched).toBeGreaterThan(0);
    expect(templates.hits.some((hit) => hit.pack.id === 'KB-THESIS-03')).toBe(true);
  });

  it('论文、简历、合规、财务、数据五个领域各 12 条以上', () => {
    for (const domainId of ['thesis', 'career', 'compliance', 'finance', 'data']) {
      expect(packsOfDomain(domainId).length, `领域 ${domainId} 不足 12 条`).toBeGreaterThanOrEqual(12);
    }
  });

  it('每个细分类至少两条，点开不会看到空栏', () => {
    for (const domain of KNOWLEDGE_DOMAINS) {
      for (const category of domain.categories) {
        expect(packsOfCategory(category).length, `细分类「${category}」为空`).toBeGreaterThanOrEqual(2);
      }
    }
  });

  it('简历相关的包落在三个细分类里', () => {
    const resume = ['简历内容', '版式与投递', '面试与签约'].flatMap((category) =>
      packsOfCategory(category),
    );
    expect(resume.length).toBeGreaterThanOrEqual(12);
    expect(resume.some((pack) => pack.title.includes('简历'))).toBe(true);
    const result = searchKnowledgePacks('简历');
    expect(result.matched).toBeGreaterThan(0);
  });

  it('新增了合规与财务领域的知识包', () => {
    // 这几包是从中国人大网、中国政府网、税务总局等官方来源整理来的，
    // 主题是企业文档办公里绕不开、但原库里一直空着的部分。
    for (const domainId of ['compliance', 'finance']) {
      const packs = packsOfDomain(domainId);
      expect(packs.length, `领域 ${domainId} 下没有知识包`).toBeGreaterThan(0);
      for (const pack of packs) {
        expect(pack.sections.length).toBeGreaterThanOrEqual(3);
        expect(pack.sources[0]?.origin).toBe('cn');
      }
    }
    expect(searchKnowledgePacks('个人信息').matched).toBeGreaterThan(0);
    expect(searchKnowledgePacks('报销').matched).toBeGreaterThan(0);
    expect(searchKnowledgePacks('合同').matched).toBeGreaterThan(0);
  });

  it('每个知识包都有能直接用的可下载资料', () => {
    for (const pack of KNOWLEDGE_PACKS) {
      for (const resource of pack.resources) {
        const formats = resourceFormats(resource);
        expect(formats.length, `「${pack.title}」的资料没有可用格式`).toBeGreaterThan(0);
        expect(formats.map((item) => item.format)).toContain('doc');
        for (const item of formats) {
          expect(item.content.trim().length).toBeGreaterThan(0);
        }
      }
    }
  });

  /* ── 来源可访问性 ────────────────────────────────────────────── */

  it('每个知识包至少有一条国内可访问的来源', () => {
    for (const pack of KNOWLEDGE_PACKS) {
      const cn = pack.sources.filter((source) => source.origin === 'cn');
      expect(cn.length, `「${pack.title}」没有国内来源`).toBeGreaterThan(0);
    }
  });

  it('国内来源排在国外来源前面', () => {
    const pack = KNOWLEDGE_PACKS.find((item) =>
      item.sources.some((source) => source.origin === 'global'),
    );
    expect(pack).toBeDefined();
    if (!pack) return;
    const firstGlobal = pack.sources.findIndex((source) => source.origin === 'global');
    const lastCn = pack.sources.map((source) => source.origin).lastIndexOf('cn');
    expect(lastCn).toBeLessThan(firstGlobal);
  });

  /* ── 资料多格式 ──────────────────────────────────────────────── */

  it('清单类资料给出多种可直接用的格式', () => {
    const resource = KNOWLEDGE_PACKS[0]?.resources[0];
    expect(resource).toBeDefined();
    if (!resource) return;
    const formats = resourceFormats(resource);
    const kinds = formats.map((item) => item.format);
    expect(kinds).toContain('doc');
    expect(kinds).toContain('txt');
    expect(kinds).not.toContain('md');
    expect(kinds).not.toContain('html');
    for (const item of formats) {
      expect(item.content.length).toBeGreaterThan(0);
      expect(item.filename).toMatch(/\.(doc|txt|csv)$/);
    }
  });

  it('Word 文件里带全文和表格，不再是打开只有一个标题', () => {
    const resource = KNOWLEDGE_PACKS.flatMap((pack) => pack.resources).find(
      (item) => item.table && item.table.length > 2,
    );
    expect(resource).toBeDefined();
    if (!resource) return;
    const doc = resourceFormats(resource).find((item) => item.format === 'doc');
    expect(doc).toBeDefined();
    // 表格必须真的进文档：之前正文只有说明，下载回来是一张白纸
    expect(doc?.content).toContain('<table>');
    expect(doc?.content).toContain(resource.table?.[1]?.[0] ?? '');
  });

  it('表格资料额外给 csv', () => {
    const resource = KNOWLEDGE_PACKS.flatMap((pack) => pack.resources).find((item) => item.table);
    expect(resource).toBeDefined();
    if (!resource) return;
    const formats = resourceFormats(resource);
    expect(formats.some((item) => item.format === 'csv')).toBe(true);
  });

  it('纯文本去掉 Markdown 标记，HTML 包成能直接打开的页面', () => {
    const plain = markdownToPlainText('# 标题\n\n- [ ] 待办一\n\n正文 **加粗**');
    expect(plain).not.toContain('#');
    expect(plain).not.toContain('**');
    expect(plain).toContain('待办一');

    const html = markdownToHtml('# 标题\n\n段落', '标题');
    expect(html).toContain('<!DOCTYPE html>');
    expect(html).toContain('<h1>标题</h1>');
    expect(html).toContain('<p>段落</p>');
  });

  it('CSV 带 BOM，Excel 打开中文不乱码', () => {
    const csv = tableToCsv([
      ['姓名', '完成'],
      ['张三', '□'],
    ]);
    expect(csv.startsWith('﻿')).toBe(true);
    expect(csv).toContain('姓名,完成');
  });
});
