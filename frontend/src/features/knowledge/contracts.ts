/**
 * 知识库模块契约：当前只有类型与工具名，不含实现。
 *
 * 定位（与插件 / 技能划清边界）：
 * - 插件 = 随应用发布的工具能力，常驻，不能卸；
 * - 技能 = 少量「做法包」，添加后才写进系统提示词；
 * - 知识库 = 大规模外部语料，**不进提示词**，按查询召回片段，人和 Agent 共用一条检索链。
 *
 * 这层是给正式版预留的对接形状：灌入管道、索引服务、Agent 工具都按它实现，
 * 页面与工具层不再各写一套。
 *
 * 当前主页面仍读 staticCorpus.ts 的示例内容；右上角「本机索引」弹窗已经
 * 调用这里对应的 api.ts 读真实 corpus。后期要让主视图也接真实语料时，
 * 把 searchStatic 换成 api.ts 的 searchKnowledge，并按这里的形状映射字段即可。
 * 页面文案不要出现本文件里的技术词——第一读者是用户，不是开发。
 */

/** Agent 侧工具名；与 shared/lib/format.ts 已有的工具名映射保持一致。 */
export const KNOWLEDGE_SEARCH_TOOL = 'knowledge.search' as const;

/** 语料形态：首期只列常见几类，后端允许任意 kind，新增类型不用改检索链。 */
export type KnowledgeSourceKind =
  | 'document'
  | 'spreadsheet'
  | 'webpage'
  | 'transcript'
  | 'structured'
  | 'template'
  | 'policy'
  | 'media'
  // 保留自动补全的同时允许后续业务域自定义类型
  | (string & {});

/**
 * 一条可召回片段，对齐后端 domain/rag.py 的 Block 对外形状。
 * id 是引用编号（[S3]），成文时能回溯到原文，也是「检索不到就别编」的凭据。
 */
export interface KnowledgePassage {
  id: string;
  /** 后端原始字段；文档级 ID 与版本：引用要能回答「当时引用的是哪一版」 */
  doc_id?: string;
  version?: string;
  title: string;
  source: string;
  section: string;
  snippet: string;
  kind: KnowledgeSourceKind;
  /** 知识域：制度、项目、个人、表格等；新增领域不必改检索代码 */
  collection?: string;
  /** 可选元数据：老语料没有这些字段，读取时按空串处理 */
  doc_type?: string;
  lang?: string;
  template?: string;
  metadata?: Record<string, unknown>;
  tags: string[];
  score: number;
  updatedAt: string;
  /** 引用回溯定位：正式版由索引给出 */
  locator?: { file: string; section?: string; block: number; start: number };
  /** 可直接写进成文脚注的引用串 */
  citation?: string;
}

export interface KnowledgeSearchRequest {
  query: string;
  topK?: number;
  kinds?: KnowledgeSourceKind[];
  /** 限定来源文件、类型或标签，对应后端的 source / kind / tag */
  source?: string;
  kind?: KnowledgeSourceKind;
  tag?: string;
  collection?: string;
  /** 结构化过滤：老语料没有这些字段时由后端退化处理 */
  doc_type?: string;
  lang?: string;
  template?: string;
  /** Agent 调用时带上 run_id，便于审计与用量归属 */
  runId?: string;
}

export interface KnowledgeSearchResponse {
  hits: KnowledgePassage[];
  /** 库内片段总量（海量），不等于本次返回条数 */
  total: number;
  /** 本次查询命中的片段数（返回范围内） */
  matched?: number;
  /** browsing = 空查询时浏览书架；none = 检索不到，此时不许补编 */
  level: 'browsing' | 'strong' | 'weak' | 'none';
  tookMs: number;
  /** 给 Agent 注入的带编号片段文本；页面不用 */
  passages?: string;
}

/** 一条可核对引用：ref_id 与 passages 里的 [K1] 对应。 */
export interface KnowledgeCitation {
  ref_id: string;
  chunk_id: string;
  doc_id?: string;
  source?: string;
  section?: string;
  title?: string;
  citation?: string;
  score?: number;
  query?: string;
  quote?: string;
  verified?: boolean;
}

export interface KnowledgeRetrieveRequest {
  query: string;
  top_k?: number;
  collection?: string;
  doc_type?: string;
  lang?: string;
  template?: string;
  purpose?: string;
}

export interface KnowledgeRetrieveResponse {
  hits: KnowledgePassage[];
  citations: KnowledgeCitation[];
  passages: string;
  level: 'strong' | 'weak' | 'none';
  queries: string[];
  took_ms: number;
  total_blocks: number;
  reason?: string;
}

export interface KnowledgeCiteVerifyResponse {
  total: number;
  valid: number;
  invalid: number;
  coverage: number;
  details: Array<{
    ref_id: string;
    chunk_id: string;
    found: boolean;
    quote_found: boolean;
    valid: boolean;
    source?: string;
    section?: string;
  }>;
}

export interface KnowledgeDocument {
  doc_id: string;
  source: string;
  title: string;
  /** 普通人可读的标题：文件路径对普通用户没有意义 */
  readable_title?: string;
  /** 一句话说明这份资料讲什么 */
  summary?: string;
  kind: KnowledgeSourceKind;
  /** 「文档 / 表格 / 模板」这样的中文类型名 */
  kind_label?: string;
  collection?: string;
  doc_type?: string;
  lang?: string;
  template?: string;
  tags: string[];
  updated_at: string;
  version: string;
  chunks: number;
  chars: number;
}

export interface KnowledgeCollection {
  name: string;
  documents: number;
  chunks: number;
}

export interface KnowledgeOutlineSection {
  section: string;
  chunks: string[];
  chars: number;
}

export interface KnowledgeOutlineDocument extends Omit<KnowledgeDocument, 'tags' | 'chars'> {
  sections: KnowledgeOutlineSection[];
}

export interface KnowledgeOutlineResponse {
  documents: KnowledgeOutlineDocument[];
  total_documents: number;
  total_chunks: number;
}

export interface KnowledgeOpenResponse {
  hit: KnowledgePassage;
  text: string;
  truncated: boolean;
  chars: number;
}

export interface KnowledgeFindMatch extends KnowledgePassage {
  match: string;
  context: string;
}

export interface KnowledgeFindResponse {
  pattern: string;
  matches: KnowledgeFindMatch[];
  total: number;
}

/** 检索端口：正式版由 API / 索引服务实现，Agent 与页面共用它。 */
export type KnowledgeSearch = (request: KnowledgeSearchRequest) => Promise<KnowledgeSearchResponse>;

/* ── 准入审查 ──────────────────────────────────────────────────────
   知识包不是随手能进库的：来源打不开、章节凑数、跟已有包重复的内容，
   进了库就会被当成可信结论召回。所以入库前先过一道审查。
   判定规则在后端 app/services/knowledge_review.py，前端只负责把结果讲清楚。 */

/** 审查结论：pass 合格、warn 有可接受瑕疵、fail 硬伤不许入库。 */
export type KnowledgeReviewVerdict = 'pass' | 'warn' | 'fail';

export interface KnowledgeReviewIssue {
  code: string;
  message: string;
  severity: 'fail' | 'warn';
}

export interface KnowledgeReviewItem {
  subject: string;
  /** 知识包 id：标题可能重复，页面靠它把结论对回具体卡片 */
  pack_id?: string;
  verdict: KnowledgeReviewVerdict;
  passed: boolean;
  issues: KnowledgeReviewIssue[];
}

export interface KnowledgeReviewResponse {
  total: number;
  passed: number;
  warned: number;
  failed: number;
  items: KnowledgeReviewItem[];
}
