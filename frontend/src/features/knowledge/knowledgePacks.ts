/**
 * 企业文档知识库的领域模型与检索逻辑。
 *
 * 这里不再是一条一句的“小贴士”，而是可独立阅读、可下载、可被 Agent 引用的专题：
 * 每个知识包含 3 个章节、来源链接和至少一份可复用资料。页面负责检索与目录，
 * 详情弹窗负责展开全文；后续接后端 RAG 时，按同一形状映射即可。
 *
 * **内容本身在 ./packs/*.json**：这份文件只放类型、领域划分与检索算法。
 * 这么分是因为知识包的内容要能被后端的准入审查门禁管住——
 * 内容写在 TS 里，后端读不到，门禁就成了摆设。
 */

export const BROWSE_PAGE_SIZE = 4;
export const SEARCH_LIMIT = 8;

/**
 * 来源分组：页面按「国内可访问 / 国外官方」给读者一个预期。
 *
 * 为什么要分组：微软、Adobe 的帮助站在国内访问不稳定，读者点开发现加载不出来，
 * 就会怀疑是这份知识不可靠。这里把来源显式标出来，让「国内能直接打开」的那几条
 * 排在前面；国外官方文档作为补充保留，但不作为唯一入口。
 */
export type KnowledgeSourceOrigin = 'cn' | 'global';

export interface KnowledgeSource {
  title: string;
  publisher: string;
  url: string;
  note?: string;
  /** 来源所在地：cn = 国内可直接访问；global = 国外官方站点，可能需要网络条件 */
  origin?: KnowledgeSourceOrigin;
}

/**
 * 知识领域：把零散的分类名收成有层级的一组。
 *
 * 之前有 8 个平级分类（Word 排版 / 论文格式 / 论文模板 …），其中「论文格式」和
 * 「论文模板」本来就是一件事被拆成两栏，用户点「论文格式」看不到模板资料。
 * 现在按「主题域 → 子分类」两级组织：主题域用于导航与限高，子分类用于筛选。
 */
export interface KnowledgeDomain {
  id: string;
  name: string;
  /** 一句话说清这个域管什么 */
  summary: string;
  /** 子分类名，按顺序 */
  categories: string[];
}

export interface KnowledgeSection {
  id: string;
  heading: string;
  body: string[];
  bullets?: string[];
}

/**
 * 可下载资料的一种格式。
 *
 * 原来一份资料只给 md / txt / html / csv：前三种普通人打不开或打开是源码，
 * 拿到手第一件事是「这玩意儿怎么用」。现在主格式换成 Word 文档（.doc），
 * 双击就进 Word/WPS，改完直接交；表格另给 csv，纯文本兜底。
 * 老字段 md / html 仍留在类型里，是为了不推翻已写好的 pack JSON。
 */
export type KnowledgeResourceFormat = 'md' | 'txt' | 'html' | 'csv' | 'doc';

export interface KnowledgeResource {
  name: string;
  /** 主文件名（保持向后兼容，下载 md 时用） */
  filename: string;
  description: string;
  /** 原始内容（Markdown 源码） */
  content: string;
  /** 可选：这份资料还提供哪些格式，键是格式，值是文件名 */
  formats?: Partial<Record<KnowledgeResourceFormat, string>>;
  /** 可选：表格类资料的数据行（csv 用） */
  table?: string[][];
}

export interface KnowledgePack {
  id: string;
  title: string;
  category: string;
  summary: string;
  /**
   * 这条知识线能解决什么、做不到什么。能力地图读的是这两个字段：
   * 只写「适用范围」不写「做不到」，模型就会拿它硬套到不相干的活上。
   */
  scope?: {
    solves: string;
    notFor: string;
    /** 典型触发信号：用户的话或素材里出现这些，才说明这包可能对口。 */
    signals?: string[];
    /** 用之前最好先拿到的素材；缺了就先问，别硬做。 */
    requires?: string[];
    /** 明显不适用时，下一步该换哪条线。 */
    handoff?: string;
  };
  audience: string;
  updatedAt: string;
  readMinutes: number;
  tags: string[];
  sections: KnowledgeSection[];
  sources: KnowledgeSource[];
  resources: KnowledgeResource[];
}

export interface KnowledgeHit {
  pack: KnowledgePack;
  score: number | null;
  snippet: string;
  matchedSection: string;
}

export interface KnowledgeSearchResult {
  hits: KnowledgeHit[];
  total: number;
  matched: number;
  level: 'browsing' | 'strong' | 'weak' | 'none';
  page: number;
  pageCount: number;
}

/**
 * 知识包内容放在同目录的 packs/*.json 里，不写死在这份 TS 中。
 *
 * 为什么要挪出来：内容要能被后端的**审查门禁**真正管住。
 * 留在 TS 里，后端读不到，门禁就成了摆设；落成 JSON 之后，
 * 前端 import、门禁脚本读、回归测试断言，三边读的是同一份文件——
 * 不会出现「页面上是一套、审的是另一套」。
 *
 * 文件名前缀是展示顺序（01、02……），新增知识包时接着往后排即可。
 */
const PACK_MODULES = import.meta.glob<{ default: KnowledgePack }>('./packs/*.json', {
  eager: true,
});

export const KNOWLEDGE_PACKS: readonly KnowledgePack[] = Object.entries(PACK_MODULES)
  .sort(([left], [right]) => left.localeCompare(right))
  .map(([, module]) => module.default);

export const KNOWLEDGE_TOTAL_PACKS = KNOWLEDGE_PACKS.length;
export const KNOWLEDGE_TOTAL_SECTIONS = KNOWLEDGE_PACKS.reduce(
  (total, pack) => total + pack.sections.length,
  0,
);
export const KNOWLEDGE_TOTAL_RESOURCES = KNOWLEDGE_PACKS.reduce(
  (total, pack) => total + pack.resources.length,
  0,
);
export const KNOWLEDGE_SOURCE_COUNT = new Set(
  KNOWLEDGE_PACKS.flatMap((pack) => pack.sources.map((source) => source.url)),
).size;

export const KNOWLEDGE_CATEGORY_STATS: readonly { name: string; count: number }[] = (() => {
  const counts = new Map<string, number>();
  for (const pack of KNOWLEDGE_PACKS) {
    counts.set(pack.category, (counts.get(pack.category) ?? 0) + 1);
  }
  return [...counts].map(([name, count]) => ({ name, count }));
})();

/**
 * 知识领域：把分类收成主题域。
 *
 * 之前 8 个平级分类排成一列，右栏越加越长，而且「论文格式」「论文模板」这类
 * 分类其实是同一件事被拆开。现在按主题域分组，导航时先选域、再选子分类，
 * 域内条目多时可以折叠或滚动，页面不会无限撑高。
 */
export const KNOWLEDGE_DOMAINS: readonly KnowledgeDomain[] = [
  {
    id: 'office',
    name: '办公文档',
    summary: 'Word、Excel、PPT 与 PDF 的排版与交付。',
    categories: ['Word 排版', 'Excel 表格', 'PPT 演示', 'PDF 与扫描'],
  },
  {
    id: 'official',
    name: '公文与汇报',
    summary: '选对文种、写好总结，别写成流水账。',
    categories: ['文种与行文', '总结与汇报', '会议纪要'],
  },
  {
    id: 'collab',
    name: '沟通与协作',
    summary: '邮件、会议、项目推进与上台表达。',
    categories: ['邮件与会议', '项目管理', '培训与演讲'],
  },
  {
    id: 'language',
    name: '语言与调研',
    summary: '把材料译准、把问题调研清楚。',
    categories: ['翻译质量', '术语与本地化', '问卷与访谈', '市场与竞品'],
  },
  {
    id: 'proof',
    name: '校对与规范',
    summary: '标点、数字、术语与终稿质检。',
    categories: ['字词与标点', '单位与专名', '引用与著录', '图表与终检'],
  },
  {
    id: 'thesis',
    name: '论文写作',
    summary: '结构版式、引用著录、模板材料与查重答辩。',
    categories: ['结构与版式', '文献与引用', '模板与提交'],
  },
  {
    id: 'career',
    name: '简历与求职',
    summary: '简历怎么写、往哪投、合同怎么核。',
    categories: ['简历内容', '版式与投递', '面试与签约'],
  },
  {
    id: 'compliance',
    name: '合规与法务',
    summary: '数据与个人信息、档案归档、合同审阅与交接。',
    categories: ['数据与个人信息', '档案与归档', '合同审阅', '交接与离职'],
  },
  {
    id: 'finance',
    name: '财务与费用',
    summary: '报销凭证、发票合规与差旅会议标准。',
    categories: ['报销流程', '发票与票据', '差旅与会议'],
  },
  {
    id: 'data',
    name: '数据与工具',
    summary: '图表怎么选、表格怎么理、脚本怎么跑。',
    categories: ['图表与可视化', '表格与整理', 'Python 与自动化'],
  },
];

/** 分类 → 所属领域 id */
export const KNOWLEDGE_CATEGORY_DOMAIN: Readonly<Record<string, string>> = (() => {
  const map: Record<string, string> = {};
  for (const domain of KNOWLEDGE_DOMAINS) {
    for (const category of domain.categories) map[category] = domain.id;
  }
  return map;
})();

/**
 * 没挂到任何领域的分类：自动归到「其他」，一个都不许漏。
 *
 * 为什么要兜底：领域表是人手维护的，而知识包是往 JSON 里加的。
 * 两者一旦对不上——新加的分类忘了挂到领域——按领域筛选时这个分类的包
 * 会整个消失，页面上看着「这个领域没东西」，实际是有货的。
 * 这种漏包很难被发现：用户只会觉得「搜不到」，不会去查是不是分类没挂上。
 * 所以这里按实际出现的分类补齐，领域表只决定「已知的归到哪」，不决定「归不归」。
 */
const UNMAPPED_DOMAIN_ID = 'other';

export const KNOWLEDGE_EFFECTIVE_DOMAINS: readonly KnowledgeDomain[] = (() => {
  const known = new Set(Object.keys(KNOWLEDGE_CATEGORY_DOMAIN));
  const missing = KNOWLEDGE_CATEGORY_STATS.map((item) => item.name).filter(
    (name) => !known.has(name),
  );
  if (missing.length === 0) return KNOWLEDGE_DOMAINS;
  return [
    ...KNOWLEDGE_DOMAINS,
    {
      id: UNMAPPED_DOMAIN_ID,
      name: '其他',
      summary: '尚未归入主题域的分类。',
      categories: missing,
    },
  ];
})();

/** 分类 → 所属领域 id（含兜底归类） */
export const KNOWLEDGE_CATEGORY_DOMAIN_FULL: Readonly<Record<string, string>> = (() => {
  const map: Record<string, string> = { ...KNOWLEDGE_CATEGORY_DOMAIN };
  for (const domain of KNOWLEDGE_EFFECTIVE_DOMAINS) {
    for (const category of domain.categories) map[category] = domain.id;
  }
  return map;
})();

/** 领域 id → 领域对象 */
export const KNOWLEDGE_DOMAIN_BY_ID: ReadonlyMap<string, KnowledgeDomain> = new Map(
  KNOWLEDGE_EFFECTIVE_DOMAINS.map((domain) => [domain.id, domain]),
);

/**
 * 一个领域下的全部知识包。
 * 页面按域分组展示时用它，避免每个组件各写一遍筛选逻辑。
 */
export function packsOfDomain(domainId: string): KnowledgePack[] {
  return KNOWLEDGE_PACKS.filter(
    (pack) => KNOWLEDGE_CATEGORY_DOMAIN_FULL[pack.category] === domainId,
  );
}

/** 一个分类下的全部知识包 */
export function packsOfCategory(category: string): KnowledgePack[] {
  return KNOWLEDGE_PACKS.filter((pack) => pack.category === category);
}

/**
 * 「大家常搜」推荐词。
 *
 * 只留 6 个高频代表词：之前 12 个胶囊铺满一整行，和右边的语料统计挤在同一行，
 * 一眼看去像两排按钮，找不到主次。选词按「最常被搜 + 覆盖主要领域」挑，
 * 检索本身仍然支持全部词（搜不到时由别名和模糊匹配兜底），这里只是入口不是白名单。
 * 想加词先看这一行会不会又被铺满——超过了就换掉一个，别往上堆。
 */
export const SUGGESTED_QUERIES = [
  '论文格式',
  '参考文献',
  'Word 样式',
  'Excel 公式',
  '公文',
  '简历',
];

/**
 * 分类别名：分类名合并后，旧词仍然能命中。
 *
 * 「论文格式」「论文模板」现在同属「论文」分类，但用户和推荐词还是按旧词搜索。
 * 别名把旧词映射到新分类，检索时既按分类名找，也按别名找。
 */
const CATEGORY_ALIASES: Readonly<Record<string, readonly string[]>> = {
  'Word 排版': ['word', '文档排版'],
  'Excel 表格': ['excel', '表格'],
  'PPT 演示': ['ppt', '幻灯片', '演示文稿'],
  'PDF 与扫描': ['pdf', '扫描', 'ocr', '批注', '表单', '电子签'],
  文种与行文: ['公文', '公文格式', '通知', '通报', '请示', '报告', '函', '批复', '行文', '文风'],
  总结与汇报: ['工作总结', '总结', '汇报', '周报', '月报', '述职', '信息简报'],
  会议纪要: ['会议', '纪要', '会议记录', '决议', '督办'],
  邮件与会议: ['邮件', 'email', '会议组织', '商务邮件'],
  项目管理: ['项目', 'wbs', '里程碑', '复盘', '周会'],
  培训与演讲: ['培训', '演讲', '课件', '发言', '致辞'],
  翻译质量: ['翻译', '笔译', '机译', '译后编辑'],
  术语与本地化: ['本地化', '术语', '术语库', '双语', '界面文案'],
  问卷与访谈: ['问卷', '访谈', '调研', '抽样'],
  市场与竞品: ['竞品', '行业研究', '市场调研', '数据来源'],
  字词与标点: ['校对', '标点', '错别字', '异形词', '数字用法'],
  单位与专名: ['单位', '量', '符号', '人名', '地名', '专名', '字号', '版式'],
  引用与著录: ['参考文献', '引用', '著录', '注释', 'gb/t 7714', '抄袭', '引文'],
  图表与终检: ['图表', '三线表', '题注', '编校', '差错率', '终稿', '质检'],
  结构与版式: ['论文格式', '学位论文', '论文结构', '摘要', '开题', '关键词'],
  文献与引用: ['文献综述', '参考文献', '引文', 'apa', '查重', '降重'],
  模板与提交: ['论文模板', '答辩', '盲审', '提交', '过程材料'],
  简历内容: ['简历', '求职', '经历', 'star'],
  版式与投递: ['简历模板', '投递', 'ats', '求职信', '作品集'],
  面试与签约: ['面试', 'offer', '谈薪', '三方', '劳动合同', '竞业'],
  '数据与个人信息': ['个人信息', '数据安全', '隐私', '合规', 'pip'],
  档案与归档: ['归档', '电子档案', '档案', '保管期限', '电子签章'],
  合同审阅: ['合同', '签约', '法务', 'nda', '保密协议', '采购合同'],
  交接与离职: ['交接', '离职', '工作交接', '知识交接'],
  报销流程: ['报销', '费用', '预支', '冲账', '分摊'],
  发票与票据: ['发票', '专票', '普票', '电子发票', '红冲', '收据', '白条'],
  差旅与会议: ['差旅', '出差', '会议费', '招待费', '住宿标准'],
  图表与可视化: ['图表', '可视化', '饼图', '坐标轴', '配色', '仪表盘'],
  表格与整理: ['表格', '数据清洗', '透视表', 'vlookup', 'xlookup', '合并表格', '校验'],
  'Python 与自动化': ['python', 'pandas', '脚本', 'csv', '自动化', '批量', '重命名'],
};

/** 某个分类的全部检索别名（含分类名本身） */
function categoryTerms(category: string): string[] {
  return [category, ...(CATEGORY_ALIASES[category] ?? [])];
}

function packText(pack: KnowledgePack): string {
  return [
    pack.title,
    pack.category,
    pack.summary,
    pack.tags.join(' '),
    ...pack.sections.flatMap((section) => [
      section.heading,
      ...section.body,
      ...(section.bullets ?? []),
    ]),
    ...pack.sources.map((source) => `${source.title} ${source.publisher}`),
  ]
    .join(' ')
    .toLowerCase();
}

function sectionText(section: KnowledgeSection): string {
  return [section.heading, ...section.body, ...(section.bullets ?? [])].join(' ').toLowerCase();
}

function countOccurrences(haystack: string, needle: string): number {
  let count = 0;
  let from = 0;
  while (count < 6) {
    const at = haystack.indexOf(needle, from);
    if (at < 0) break;
    count += 1;
    from = at + needle.length;
  }
  return count;
}

function snippetFor(pack: KnowledgePack, terms: string[]): { snippet: string; section: string } {
  for (const section of pack.sections) {
    const text = sectionText(section);
    if (terms.some((term) => text.includes(term))) {
      return { snippet: section.body[0] ?? section.heading, section: section.heading };
    }
  }
  return { snippet: pack.summary, section: pack.sections[0]?.heading ?? '' };
}

export function searchKnowledgePacks(
  query: string,
  category: string | null = null,
  page = 0,
  domain: string | null = null,
  /** 浏览态每批条数：默认 BROWSE_PAGE_SIZE；高视口下页面按可用高度调大，让列表铺满一屏 */
  browseSize: number = BROWSE_PAGE_SIZE,
): KnowledgeSearchResult {
  const batch = Math.max(1, Math.floor(browseSize) || BROWSE_PAGE_SIZE);
  /* 先按领域圈定范围，再按子分类收窄。
     领域一定要参与过滤：只选中领域却不过滤，标题写着「领域 · 合规与法务」、
     列表还是随便翻翻的那几条，读者点域等于没点。 */
  const domainCategories = domain
    ? new Set(KNOWLEDGE_DOMAIN_BY_ID.get(domain)?.categories ?? [])
    : null;
  const pool = KNOWLEDGE_PACKS.filter((pack) => {
    if (domainCategories && !domainCategories.has(pack.category)) return false;
    if (category && pack.category !== category) return false;
    return true;
  });
  const q = query.trim().toLowerCase();

  if (!q) {
    const pageCount = Math.max(1, Math.ceil(pool.length / batch));
    const safePage = ((page % pageCount) + pageCount) % pageCount;
    return {
      hits: pool.slice(safePage * batch, (safePage + 1) * batch).map((pack) => ({
        pack,
        score: null,
        snippet: pack.summary,
        matchedSection: pack.sections[0]?.heading ?? '',
      })),
      total: KNOWLEDGE_TOTAL_PACKS,
      matched: pool.length,
      level: 'browsing',
      page: safePage,
      pageCount,
    };
  }

  const terms = q.split(/\s+/).filter(Boolean);
  const scored: KnowledgeHit[] = [];
  for (const pack of pool) {
    const text = packText(pack);
    let matchedTerms = 0;
    let rawScore = 0;
    for (const term of terms) {
      const inTitle = pack.title.toLowerCase().includes(term);
      const inSummary = pack.summary.toLowerCase().includes(term);
      const inTags = pack.tags.some((tag) => tag.toLowerCase().includes(term));
      // 分类名也要参与匹配：「论文格式」是分类，不在标题/摘要/标签里，
      // 只按那三处找就一条都命中不了，推荐词点进去是空结果。
      // 分类合并成「论文」后，光比分类名不够——别名（旧词）也得算进来。
      const termsOfCategory = categoryTerms(pack.category).map((item) => item.toLowerCase());
      const inCategory = termsOfCategory.some((item) => item.includes(term));
      const inResources = pack.resources.some((resource) =>
        `${resource.name} ${resource.description}`.toLowerCase().includes(term),
      );
      // 领域名也参与：「论文写作」这个域里的包，点域应该都能列出来。
      const domain = KNOWLEDGE_DOMAIN_BY_ID.get(KNOWLEDGE_CATEGORY_DOMAIN[pack.category] ?? '');
      const inDomain = domain
        ? `${domain.name} ${domain.summary}`.toLowerCase().includes(term)
        : false;
      const sectionHits = pack.sections.filter((section) => sectionText(section).includes(term)).length;
      const occurrences = countOccurrences(text, term);
      if (inTitle || inSummary || inTags || inCategory || inDomain || inResources || sectionHits > 0) {
        matchedTerms += 1;
      }
      rawScore +=
        (inTitle ? 4 : 0) +
        (inSummary ? 2 : 0) +
        (inCategory ? 2 : 0) +
        (inDomain ? 1 : 0) +
        (inTags ? 1.5 : 0) +
        (inResources ? 1 : 0) +
        Math.min(sectionHits, 3) * 2 +
        Math.min(occurrences, 6) * 0.4;
    }
    if (matchedTerms === 0) continue;
    const coverage = matchedTerms / terms.length;
    const snippet = snippetFor(pack, terms);
    scored.push({
      pack,
      score: Math.round((coverage * 0.7 + Math.min(rawScore / 20, 0.3)) * 100) / 100,
      snippet: snippet.snippet,
      matchedSection: snippet.section,
    });
  }

  scored.sort((a, b) => (b.score ?? 0) - (a.score ?? 0) || a.pack.id.localeCompare(b.pack.id));
  return {
    hits: scored.slice(0, SEARCH_LIMIT),
    total: KNOWLEDGE_TOTAL_PACKS,
    matched: scored.length,
    level: scored.length >= 3 ? 'strong' : scored.length > 0 ? 'weak' : 'none',
    page: 0,
    pageCount: 1,
  };
}

/** 二维数组 → Markdown 表格（整包导出时把「附表」也带上，别只导说明）。 */
export function tableToMarkdown(table: string[][]): string {
  if (!table.length) return '';
  const [head, ...rows] = table;
  const line = (cells: string[]) => `| ${cells.join(' | ')} |`;
  return [line(head ?? []), `| ${(head ?? []).map(() => '---').join(' | ')} |`, ...rows.map(line)].join('\n');
}

export function packToMarkdown(pack: KnowledgePack): string {
  const sections = pack.sections
    .map((section) => {
      const bullets = section.bullets?.length
        ? `\n${section.bullets.map((item) => `- ${item}`).join('\n')}`
        : '';
      return `## ${section.heading}\n\n${section.body.join('\n\n')}${bullets}`;
    })
    .join('\n\n');
  const resources = pack.resources
    .map((resource) => {
      const table = resource.table?.length ? `\n\n${tableToMarkdown(resource.table)}` : '';
      return `- **${resource.name}**（${resource.filename}）：${resource.description}${table}`;
    })
    .join('\n');
  const sources = pack.sources
    .map((source, index) => `${index + 1}. [${source.title}](${source.url}) — ${source.publisher}`)
    .join('\n');
  return `# ${pack.title}\n\n> ${pack.category} · ${pack.audience} · 更新于 ${pack.updatedAt}\n\n${pack.summary}\n\n${sections}\n\n## 可下载资料\n\n${resources}\n\n## 参考来源\n\n${sources}\n`;
}

/* ── 资料多格式输出 ──────────────────────────────────────────────────
   一份资料要给几种能直接用的形态，用户才不用自己再转一次。
   md 保留结构；txt 双击能看；html 能用 Word/WPS 打开继续编辑；csv 给表格。 */

/** Markdown → 纯文本：去掉标题井号、列表符号和加粗标记，保留换行。 */
export function markdownToPlainText(markdown: string): string {
  return markdown
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*[-*]\s+\[[ xX]\]\s*/gm, '□ ')
    .replace(/^\s*[-*]\s+/gm, '· ')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/\[(.+?)\]\((.+?)\)/g, '$1（$2）')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/** 行内标记转 HTML：**加粗**、`代码`、[文字](链接)。 */
function inlineToHtml(text: string): string {
  const esc = (value: string) => value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return esc(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\[(.+?)\]\((.+?)\)/g, '<a href="$2">$1</a>');
}

/** 二维数组 → HTML 表格（Word 打开后仍是真表格，不是一堆竖线）。 */
export function tableToHtml(table: string[][]): string {
  const esc = (value: string) => value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const head = (table[0] ?? []).map((cell) => `<th>${esc(cell)}</th>`).join('');
  const rows = table
    .slice(1)
    .map((row) => `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join('')}</tr>`)
    .join('');
  return `<table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table>`;
}

/**
 * Markdown → 一份能直接用 Word / WPS 打开的文档。
 *
 * 上一版只转标题和列表：正文里的表格（真正的干活内容）被整段丢掉，
 * 用户下载 html 打开只看得到两行说明和一大片空白——「下载了但没法用」。
 * 现在按 Word 版式出：A4 页边距、宋体小四、1.5 倍行距、表格带边框，
 * 双击就是一份排好的稿子，不用再自己调格式。
 *
 * 扩展名给 .doc、类型 application/msword：内容仍是 HTML，
 * Word、WPS 都能直接打开并另存成 .docx。
 */
export function markdownToHtml(markdown: string, title: string, table?: string[][]): string {
  /* 正文第一行常常就是 `# 资料名`，与页首标题同一个词：
     两份叠在页面上是「Word 排版参数表 / Word 排版参数表」。
     页首已经有一级标题，这里把同名的那行去掉。 */
  const escapeRegExp = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const body0 = markdown.replace(new RegExp(`^\\s*#\\s+${escapeRegExp(title)}\\s*\\r?\\n?`), '');
  const lines = body0.split('\n');
  const body: string[] = [];
  let inList = false;
  const closeList = () => {
    if (inList) {
      body.push('</ul>');
      inList = false;
    }
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    const bullet = /^\s*[-*]\s+\[[ xX]\]\s*(.*)$/.exec(line);
    const plainBullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (heading) {
      closeList();
      // 一级标题已经由 title 出了，正文里的 # 降一级，避免一页两个大标题
      const level = Math.min(6, Math.max(2, (heading[1]?.length ?? 1) + 1));
      body.push(`<h${level}>${inlineToHtml(heading[2] ?? '')}</h${level}>`);
    } else if (bullet) {
      if (!inList) {
        body.push('<ul>');
        inList = true;
      }
      body.push(`<li>☐ ${inlineToHtml(bullet[1] ?? '')}</li>`);
    } else if (plainBullet) {
      if (!inList) {
        body.push('<ul>');
        inList = true;
      }
      body.push(`<li>${inlineToHtml(plainBullet[1] ?? '')}</li>`);
    } else if (!line.trim()) {
      closeList();
    } else {
      closeList();
      body.push(`<p>${inlineToHtml(line)}</p>`);
    }
  }
  closeList();

  if (table && table.length > 0) {
    body.push('<h2>附表</h2>', tableToHtml(table));
  }

  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>${inlineToHtml(title)}</title>
<style>
@page { size: A4; margin: 2.54cm 3.18cm; }
body { font-family: "宋体", SimSun, "Microsoft YaHei", serif; font-size: 12pt; line-height: 1.6; color: #1f2937; max-width: 780px; margin: 0 auto; padding: 32px 24px; }
h1 { font-family: "黑体", SimHei, sans-serif; font-size: 18pt; text-align: center; margin: 0 0 18pt; }
h2 { font-family: "黑体", SimHei, sans-serif; font-size: 14pt; margin: 18pt 0 8pt; }
h3 { font-size: 12.5pt; margin: 14pt 0 6pt; }
p { margin: 0 0 8pt; text-indent: 2em; }
ul { margin: 0 0 8pt; padding-left: 2em; }
li { margin: 3pt 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 12pt; font-size: 10.5pt; }
th, td { border: 1px solid #7f7f7f; padding: 4pt 6pt; text-indent: 0; line-height: 1.5; vertical-align: top; }
th { background: #f2f2f2; font-weight: bold; }
code { font-family: Consolas, monospace; background: #f3f4f6; padding: 0 2pt; }
</style>
</head>
<body>
<h1>${inlineToHtml(title)}</h1>
${body.join('\n')}
</body>
</html>
`;
}

/** 表格拍平成纯文本：没有 Word 环境时，记事本里也能一眼看清行与列。 */
export function tableToPlainText(table: string[][]): string {
  return table.map((row) => row.join('    ')).join('\n');
}

/** 二维数组 → CSV（含 BOM，Excel 打开中文不乱码）。 */
export function tableToCsv(table: string[][]): string {
  const escapeCell = (cell: string) => {
    const text = String(cell ?? '');
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  return '﻿' + table.map((row) => row.map(escapeCell).join(',')).join('\r\n') + '\r\n';
}

/**
 * 一份资料有哪些可下载格式。
 * 返回顺序即下拉里的顺序：最常用的排前面。
 *
 * 只给普通人真能打开的三种：
 *   Word（.doc）——双击进 Word/WPS，改完就能交；
 *   Excel（.csv）——有表格的资料才给，双击直接进表格；
 *   纯文本（.txt）——什么都打不开时，记事本总能看。
 * md / html 从菜单里去掉了：普通用户拿到源码不会用，等于白下载。
 * 每一份都必须带上干货（正文 + 表格），不能再出现「下载打开只有一个标题」。
 */
export function resourceFormats(
  resource: KnowledgeResource,
): { format: KnowledgeResourceFormat; label: string; filename: string; mime: string; content: string }[] {
  const stem = resource.filename.replace(/\.[^.]+$/, '');
  const hasTable = Boolean(resource.table && resource.table.length > 0);
  const result: { format: KnowledgeResourceFormat; label: string; filename: string; mime: string; content: string }[] = [];
  const push = (
    format: KnowledgeResourceFormat,
    label: string,
    filename: string,
    mime: string,
    content: string,
  ) => {
    if (result.some((item) => item.format === format)) return;
    result.push({ format, label, filename, mime, content });
  };

  push(
    'doc',
    'Word 文档（双击即改）',
    `${stem}.doc`,
    'application/msword',
    markdownToHtml(resource.content, resource.name, resource.table),
  );
  if (hasTable && resource.table) {
    push('csv', 'Excel 表格（双击即开）', `${stem}.csv`, 'text/csv;charset=utf-8', tableToCsv(resource.table));
  }
  const plain = hasTable && resource.table
    ? `${markdownToPlainText(resource.content)}\n\n附表\n${tableToPlainText(resource.table)}`
    : markdownToPlainText(resource.content);
  push('txt', '纯文本（记事本可看）', `${stem}.txt`, 'text/plain;charset=utf-8', plain);
  return result;
}
