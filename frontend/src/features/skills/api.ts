/** 技能接口（feature: skills，正式 /api/v1）：列表 + 启停 + 删除 + 导入。 */
import { API_V1_BASE } from '../../shared/config/runtime';
import { asRecord, encodeId, requestV1, requestWithBase } from '../../shared/lib/api';
import type { ApiResponse } from '../../shared/types/api';

export interface SkillItem {
  name: string;
  /** 展示名（SKILL.md frontmatter 的 title，缺省回落 name） */
  title: string;
  description: string;
  triggers: string[];
  enabled: boolean;
  /** 分类：技能页的分类筛选用它，空串归到「其他」 */
  category: string;
  /** 图标键（doc/sheet/minutes/retro/shield/book），前端映射成图标组件 */
  icon: string;
  /** 角标文案（必备精选 / 新功能推荐 / 开源），空串表示没有 */
  badge: string;
  /** 来源（开源仓库）——外部技能才有；技能正文会进提示词，得能追溯 */
  source?: string;
  /** 许可证（Apache-2.0 等）——外部技能才有 */
  license?: string;
  /** 上游仓库星标；0 表示没有统计 */
  stars?: number;
  content_chars: number;
}

/** 技能库里「可以添加」的技能：已安装的不再重复出现在可添加列表里。 */
export interface CatalogSkill extends SkillItem {
  slug: string;
  installed: boolean;
}

/**
 * 从 GitHub 导入的 16 个英文技能：页面展示中文名，但技能目录 / SKILL.md / 启停与详情
 * 请求仍一律使用原英文 name（后端内核完全不动）。
 */
export const SKILL_DISPLAY_NAMES: Record<string, string> = {
  'data-analysis': '数据分析',
  'data-cleaning': '数据清洗',
  'data-visualization': '数据可视化',
  'exploratory-data-analysis': '探索性数据分析',
  'spreadsheet-analysis': '表格分析',
  'chatbot-conversation-design': '对话机器人设计',
  'email-drafting': '邮件撰写',
  'meeting-scheduler': '会议日程安排',
  'meeting-transcription': '会议转写',
  'blog-post-writing': '博客文章写作',
  copywriting: '文案写作',
  'technical-writing': '技术写作',
  'file-organization': '文件整理',
  'pdf-processing': 'PDF 处理',
  'deep-research': '深度研究',
  'mcp-server-building': 'MCP 服务搭建',
};

/** 仅用于界面展示：优先用中文映射，找不到就回落到原 title / name。 */
export function skillDisplayName(name: string, fallback?: string): string {
  return SKILL_DISPLAY_NAMES[name] ?? (fallback?.trim() || name);
}

export interface SkillList {
  skills: SkillItem[];
  prompt_chars: number;
}

export interface SkillCatalog {
  skills: CatalogSkill[];
  categories: string[];
}

function normalize(raw: unknown): SkillItem[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    const record = asRecord(entry);
    if (!record || typeof record.name !== 'string') return [];
    return [
      {
        name: record.name,
        title: skillDisplayName(
          record.name,
          typeof record.title === 'string' && record.title ? record.title : record.name,
        ),
        description: typeof record.description === 'string' ? record.description : '',
        triggers: Array.isArray(record.triggers)
          ? record.triggers.filter((item): item is string => typeof item === 'string')
          : [],
        enabled: Boolean(record.enabled),
        category: typeof record.category === 'string' ? record.category : '',
        icon: typeof record.icon === 'string' ? record.icon : '',
        badge: typeof record.badge === 'string' ? record.badge : '',
        source: typeof record.source === 'string' ? record.source : '',
        license: typeof record.license === 'string' ? record.license : '',
        stars: typeof record.stars === 'number' ? record.stars : 0,
        content_chars: typeof record.content_chars === 'number' ? record.content_chars : 0,
      },
    ];
  });
}

function normalizeCatalog(raw: unknown): CatalogSkill[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    const item = normalize([entry])[0];
    const record = asRecord(entry);
    if (!item || !record) return [];
    return [
      {
        ...item,
        slug: typeof record.slug === 'string' ? record.slug : item.name,
        installed: Boolean(record.installed),
      },
    ];
  });
}

/** 技能详情：卡片上放不下的正文（元信息 + SKILL.md 全文），点「查看详细」时拉一次。 */
export interface SkillDetail extends CatalogSkill {
  /** SKILL.md 正文（Markdown） */
  content: string;
}

function normalizeDetail(raw: unknown, fallback: CatalogSkill): SkillDetail {
  const record = asRecord(raw) ?? {};
  const base = normalizeCatalog([record])[0] ?? fallback;
  return {
    ...base,
    slug: typeof record.slug === 'string' ? record.slug : fallback.slug,
    installed: typeof record.installed === 'boolean' ? record.installed : fallback.installed,
    content: typeof record.content === 'string' ? record.content : '',
  };
}

/** 技能回收站条目：删除时目录被移到 .trash，这里展示可恢复/可彻底删除的清单。 */
export interface TrashSkill {
  id: string;
  name: string;
  title: string;
  description: string;
  category: string;
  source: string;
  license: string;
  stars: number;
  deleted_at: string;
}

function normalizeTrash(raw: unknown): TrashSkill[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    const record = asRecord(entry);
    if (!record || typeof record.id !== 'string') return [];
    return [
      {
        id: record.id,
        name: typeof record.name === 'string' ? record.name : record.id,
        title: skillDisplayName(
          typeof record.name === 'string' ? record.name : record.id,
          typeof record.title === 'string' ? record.title : record.id,
        ),
        description: typeof record.description === 'string' ? record.description : '',
        category: typeof record.category === 'string' ? record.category : '',
        source: typeof record.source === 'string' ? record.source : '',
        license: typeof record.license === 'string' ? record.license : '',
        stars: typeof record.stars === 'number' ? record.stars : 0,
        deleted_at: typeof record.deleted_at === 'string' ? record.deleted_at : '',
      },
    ];
  });
}

export const skillsApi = {
  /** 已添加技能的详情（正文来自已安装目录）。 */
  async detail(
    skillId: string,
    fallback: CatalogSkill,
    signal?: AbortSignal,
  ): Promise<ApiResponse<SkillDetail>> {
    const response = await requestV1<unknown>(`/skills/${encodeId(skillId)}/detail`, 'GET', {
      signal,
    });
    return { data: normalizeDetail(response.data, fallback), traceId: response.traceId };
  },

  /** 技能库里的技能详情（正文来自技能库目录，还没添加也能先看）。 */
  async catalogDetail(
    slug: string,
    fallback: CatalogSkill,
    signal?: AbortSignal,
  ): Promise<ApiResponse<SkillDetail>> {
    const response = await requestV1<unknown>(
      `/skills/catalog/${encodeId(slug)}/detail`,
      'GET',
      { signal },
    );
    return { data: normalizeDetail(response.data, fallback), traceId: response.traceId };
  },

  async list(signal?: AbortSignal): Promise<ApiResponse<SkillList>> {
    const response = await requestV1<unknown>('/skills', 'GET', { signal });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        skills: normalize(record.skills),
        prompt_chars: typeof record.prompt_chars === 'number' ? record.prompt_chars : 0,
      },
      traceId: response.traceId,
    };
  },

  /** 删除技能目录（后端挪进 .trash，可人工恢复）；删除后列表与提示词一起刷新。 */
  async deleteSkill(skillId: string, signal?: AbortSignal): Promise<ApiResponse<unknown>> {
    return requestV1<unknown>(`/skills/${encodeId(skillId)}`, 'DELETE', { signal });
  },

  /** 技能回收站：列出 .trash 里的技能目录。 */
  async trash(signal?: AbortSignal): Promise<ApiResponse<TrashSkill[]>> {
    const response = await requestV1<unknown>('/skills/trash', 'GET', { signal });
    const record = asRecord(response.data) ?? {};
    return { data: normalizeTrash(record.skills), traceId: response.traceId };
  },

  async restoreTrash(entryId: string, signal?: AbortSignal): Promise<ApiResponse<unknown>> {
    return requestV1<unknown>(`/skills/trash/${encodeId(entryId)}/restore`, 'POST', { signal });
  },

  async purgeTrash(entryId: string, signal?: AbortSignal): Promise<ApiResponse<unknown>> {
    return requestV1<unknown>(`/skills/trash/${encodeId(entryId)}`, 'DELETE', { signal });
  },

  /** 导入一个 SKILL.md（multipart）：同名会 409，文件最大 200KB。 */
  async importSkill(file: File, signal?: AbortSignal): Promise<ApiResponse<ImportedSkill>> {
    const form = new FormData();
    form.append('file', file);
    const response = await requestWithBase<unknown>(API_V1_BASE, '/skills/import', 'POST', {
      body: form,
      signal,
    });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        name: typeof record.name === 'string' ? record.name : file.name,
        slug: typeof record.slug === 'string' ? record.slug : '',
        skill: normalize([record.skill])[0] ?? null,
      },
      traceId: response.traceId,
    };
  },

  /**
   * 让当前配置的模型把一句话需求写成一张 SKILL.md（后端负责清洗与补字段）。
   *
   * 返回的 markdown 不落盘：前端拿它当一份本地文件走 importSkill，
   * 所以「模型写的」和「手写的」走同一条入库路径，导入失败原因也一致。
   */
  async draft(idea: string, signal?: AbortSignal): Promise<ApiResponse<SkillDraft>> {
    const response = await requestV1<unknown>('/skills/draft', 'POST', {
      body: JSON.stringify({ idea }),
      signal,
    });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        markdown: typeof record.markdown === 'string' ? record.markdown : '',
        name: typeof record.name === 'string' ? record.name : 'my-skill',
        title: typeof record.title === 'string' ? record.title : '',
        description: typeof record.description === 'string' ? record.description : '',
        triggers: Array.isArray(record.triggers)
          ? record.triggers.filter((item): item is string => typeof item === 'string')
          : [],
        model: typeof record.model === 'string' ? record.model : '',
        source: record.source === 'model' ? 'model' : 'local',
        note: typeof record.note === 'string' ? record.note : '',
      },
      traceId: response.traceId,
    };
  },

  /** 技能库：可以一键添加的内置技能（未添加的不进提示词）。 */
  async catalog(signal?: AbortSignal): Promise<ApiResponse<SkillCatalog>> {
    const response = await requestV1<unknown>('/skills/catalog', 'GET', { signal });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        skills: normalizeCatalog(record.skills),
        categories: Array.isArray(record.categories)
          ? record.categories.filter((item): item is string => typeof item === 'string')
          : [],
      },
      traceId: response.traceId,
    };
  },

  /** 从技能库添加：后端复制目录并默认启用，添加后列表与提示词一起刷新。 */
  async install(skillId: string): Promise<ApiResponse<ImportedSkill>> {
    const response = await requestV1<unknown>(
      `/skills/catalog/${encodeId(skillId)}/install`,
      'POST',
    );
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        name: typeof record.name === 'string' ? record.name : skillId,
        slug: typeof record.slug === 'string' ? record.slug : '',
        skill: normalize([record.skill])[0] ?? null,
      },
      traceId: response.traceId,
    };
  },

  /** 启停只回单个技能的状态（后端立即重建运行时提示词），列表状态由界面本地更新。 */
  async setEnabled(
    skillId: string,
    enabled: boolean,
  ): Promise<ApiResponse<{ name: string; enabled: boolean; prompt_chars: number }>> {
    const response = await requestV1<unknown>(`/skills/${encodeId(skillId)}`, 'PATCH', {
      body: JSON.stringify({ enabled }),
    });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        name: typeof record.name === 'string' ? record.name : skillId,
        enabled: record.enabled !== false,
        prompt_chars: typeof record.prompt_chars === 'number' ? record.prompt_chars : 0,
      },
      traceId: response.traceId,
    };
  },

  /**
   * 从 GitHub 仓库拉开源技能。
   *
   * 技能正文会进运行时提示词，后端会先过一遍准入审查再落盘，
   * 所以这里能拿到每一份技能的判定结论与具体意见。
   */
  async importFromGithub(
    repo: string,
    options: { skill?: string; target?: 'catalog' | 'installed'; install?: boolean } = {},
    signal?: AbortSignal,
  ): Promise<ApiResponse<GithubImportResult>> {
    const response = await requestV1<unknown>('/skills/github', 'POST', {
      body: JSON.stringify({
        repo,
        skill: options.skill ?? '',
        target: options.target ?? 'catalog',
        install: options.install ?? true,
      }),
      signal,
    });
    const record = asRecord(response.data) ?? {};
    return {
      data: {
        repo: typeof record.repo === 'string' ? record.repo : repo,
        target: typeof record.target === 'string' ? record.target : 'catalog',
        results: normalizeGithubItems(record.results),
        imported: normalizeGithubItems(record.imported),
      },
      traceId: response.traceId,
    };
  },
};

function normalizeGithubItems(raw: unknown): GithubSkillItem[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    const record = asRecord(entry);
    if (!record || typeof record.name !== 'string') return [];
    return [
      {
        name: record.name,
        title: skillDisplayName(
          record.name,
          typeof record.title === 'string' ? record.title : record.name,
        ),
        slug: typeof record.slug === 'string' ? record.slug : '',
        verdict:
          record.verdict === 'fail' || record.verdict === 'warn' ? record.verdict : 'pass',
        passed: record.passed !== false,
        issues: Array.isArray(record.issues)
          ? record.issues.flatMap((issue) => {
              const item = asRecord(issue);
              if (!item || typeof item.message !== 'string') return [];
              return [
                {
                  code: typeof item.code === 'string' ? item.code : '',
                  message: item.message,
                  severity: item.severity === 'fail' ? 'fail' : 'warn',
                },
              ];
            })
          : [],
        content_chars: typeof record.content_chars === 'number' ? record.content_chars : 0,
        triggers: Array.isArray(record.triggers)
          ? record.triggers.filter((item): item is string => typeof item === 'string')
          : [],
        category: typeof record.category === 'string' ? record.category : '',
        source: typeof record.source === 'string' ? record.source : '',
        installed: Boolean(record.installed),
        skipped: typeof record.skipped === 'string' ? record.skipped : '',
        // 技能说明、许可证、依赖：都是「要不要装」的判断依据，
        // 后端已经返回了，这里不接就等于白传。
        description: typeof record.description === 'string' ? record.description : '',
        license: typeof record.license === 'string' ? record.license : '',
        dependencies: Array.isArray(record.dependencies)
          ? record.dependencies.filter((item): item is string => typeof item === 'string')
          : [],
        missing_dependencies: Array.isArray(record.missing_dependencies)
          ? record.missing_dependencies.filter((item): item is string => typeof item === 'string')
          : [],
      },
    ];
  });
}

export interface ImportedSkill {
  name: string;
  slug: string;
  skill: SkillItem | null;
}

/** 一份外部技能的审查结论。 */
export interface GithubSkillItem {
  name: string;
  title: string;
  slug: string;
  /** pass=可以直接用；warn=有提醒；fail=有硬问题 */
  verdict: 'pass' | 'warn' | 'fail';
  passed: boolean;
  issues: { code: string; message: string; severity: 'fail' | 'warn' }[];
  content_chars: number;
  triggers: string[];
  category: string;
  source: string;
  installed: boolean;
  skipped: string;
  /** 这个技能是干什么的（来自上游 frontmatter）。旧接口可能没有这个字段。 */
  description?: string;
  /** 上游仓库的许可证 */
  license?: string;
  /** 一并拉下来的仓库内依赖（脚本之类） */
  dependencies?: string[];
  /** 引用了但没拉下来的依赖——装了技能却缺脚本 */
  missing_dependencies?: string[];
}

/** 一次 GitHub 导入的结果。 */
export interface GithubImportResult {
  repo: string;
  target: string;
  results: GithubSkillItem[];
  imported: GithubSkillItem[];
}

/** 模型（或本地骨架）写出来的一份技能草稿，还没落盘。 */
export interface SkillDraft {
  /** 完整的 SKILL.md 文本，可直接当文件导入 */
  markdown: string;
  name: string;
  title: string;
  description: string;
  triggers: string[];
  /** 生成用的模型名；本地骨架时为空串 */
  model: string;
  /** model = 模型写的；local = 没模型时的本地骨架 */
  source: 'model' | 'local';
  /** 给用户看的一句说明（要不要改、怎么改） */
  note: string;
}

export interface PromptPack {
  id: string;
  title: string;
  keywords: string[];
  chars: number;
  /** 规范原文（Markdown）：点开「内置规范包」时在弹窗里原样读，不用再请求一次。 */
  body: string;
}

/** 内置规范包：由后端按本轮需求自动挑 1–2 段注入，界面上只读展示。 */
export const promptPacksApi = {
  async list(signal?: AbortSignal): Promise<ApiResponse<PromptPack[]>> {
    const response = await requestV1<unknown>('/prompt-packs', 'GET', { signal });
    const record = asRecord(response.data) ?? {};
    const packs = Array.isArray(record.packs) ? record.packs : [];
    return {
      data: packs.flatMap((entry) => {
        const item = asRecord(entry);
        if (!item || typeof item.title !== 'string') return [];
        return [
          {
            id: typeof item.id === 'string' ? item.id : item.title,
            title: item.title,
            keywords: Array.isArray(item.keywords)
              ? item.keywords.filter((word): word is string => typeof word === 'string')
              : [],
            chars: typeof item.chars === 'number' ? item.chars : 0,
            body: typeof item.body === 'string' ? item.body : '',
          },
        ];
      }),
      traceId: response.traceId,
    };
  },
};
