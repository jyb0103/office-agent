/** 技能接口（feature: skills，正式 /api/v1）：列表 + 启停。 */
import { asRecord, encodeId, requestV1 } from '../../shared/lib/api';
import type { ApiResponse } from '../../shared/types/api';

export interface SkillItem {
  name: string;
  description: string;
  triggers: string[];
  enabled: boolean;
  content_chars: number;
}

export interface SkillList {
  skills: SkillItem[];
  prompt_chars: number;
}

function normalize(raw: unknown): SkillItem[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    const record = asRecord(entry);
    if (!record || typeof record.name !== 'string') return [];
    return [
      {
        name: record.name,
        description: typeof record.description === 'string' ? record.description : '',
        triggers: Array.isArray(record.triggers)
          ? record.triggers.filter((item): item is string => typeof item === 'string')
          : [],
        enabled: Boolean(record.enabled),
        content_chars: typeof record.content_chars === 'number' ? record.content_chars : 0,
      },
    ];
  });
}

export const skillsApi = {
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
};

export interface PromptPack {
  id: string;
  title: string;
  keywords: string[];
  chars: number;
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
          },
        ];
      }),
      traceId: response.traceId,
    };
  },
};
