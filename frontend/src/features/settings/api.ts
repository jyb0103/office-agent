/** 设置中心接口（feature: settings，正式 /api/v1）。 */
import { isMockMode } from '../../shared/config/runtime';
import { ApiError, isEndpointUnavailable, requestV1 } from '../../shared/lib/api';
import type {
  HealthOut,
  ModelListOut,
  ModelOut,
  SettingsOut,
  SettingsUpdateIn,
  SkillListOut,
  SkillOut,
  SubagentListOut,
  SubagentOut,
  ToolListOut,
  ToolOut,
} from '../../shared/api/types';
import type { ApiResponse } from '../../shared/types/api';

const MOCK_SETTINGS: SettingsOut = {
  trace_id: 'mock-trace',
  engine: 'real',
  approval_rules: ['mail.send', 'file.delete'],
  mock_mode: true,
  model_provider: 'mock',
  model_name: 'mock-scripted',
  fallback_chain: ['deepseek', 'qwen', 'glm', 'mock'],
  mail_to: 'me@example.com',
  max_upload_mb: 20,
  model_timeout_seconds: 20,
  approval_timeout_seconds: 180,
  feature_flags: { artifacts_center: true, audit_export: true },
  sources: { mock_mode: 'db', model_provider: 'db', model_name: 'db', mail_to: 'db' },
  env_hints: { MOCK_MODE: 'true' },
  secrets: {
    deepseek: { configured: false, ref: 'env:DEEPSEEK_API_KEY' },
    qwen: { configured: false, ref: 'env:QWEN_API_KEY' },
    glm: { configured: false, ref: 'env:GLM_API_KEY' },
  },
  database_url: 'sqlite:///data/app.db',
  upload_dir: './data/uploads',
  artifact_dir: './data/artifacts',
  log_level: 'INFO',
  environment: 'mock',
};

const MOCK_MODELS: ModelOut[] = [
  {
    id: 'mock',
    provider: 'mock',
    base_url: '',
    model: 'mock-scripted',
    api_key_ref: 'mock',
    configured: true,
    enabled: true,
    priority: 0,
    builtin: true,
    last_probe: null,
    extra: {},
  },
];

export interface ModelTestResult {
  ok: boolean;
  message: string;
  latency_ms?: number;
  unavailable?: boolean;
}

export const settingsApi = {
  /** 健康检查 + 当前模式（mock/real）。 */
  async health(signal?: AbortSignal): Promise<ApiResponse<HealthOut>> {
    if (isMockMode()) {
      return {
        data: {
          trace_id: 'mock-trace',
          status: 'ok',
          version: 'mock',
          git_sha: 'mock',
          mode: 'mock',
          provider: 'mock',
          model: 'mock-scripted',
          degraded: false,
          mock: true,
          tools: 4,
          subagents: 1,
          skills: [],
          prompt_version: 'mock',
          engine: 'real',
          engine_effective: 'mock',
          engine_supported: true,
          engines: ['mock', 'real', 'deepagents'],
          approval_tools: ['mail.send'],
        },
        traceId: 'mock-trace',
      };
    }
    return requestV1<HealthOut>('/health', 'GET', { signal, timeoutMs: 4000 });
  },

  async getSettings(signal?: AbortSignal): Promise<ApiResponse<SettingsOut>> {
    if (isMockMode()) return { data: MOCK_SETTINGS, traceId: 'mock-trace' };
    return requestV1<SettingsOut>('/settings', 'GET', { signal });
  },

  async updateSettings(
    patch: SettingsUpdateIn,
    signal?: AbortSignal,
  ): Promise<ApiResponse<SettingsOut>> {
    if (isMockMode()) {
      return {
        data: { ...MOCK_SETTINGS, ...patch, trace_id: 'mock-trace' } as SettingsOut,
        traceId: 'mock-trace',
      };
    }
    return requestV1<SettingsOut>('/settings', 'PUT', {
      signal,
      body: JSON.stringify(patch),
    });
  },

  async listModels(signal?: AbortSignal): Promise<ApiResponse<ModelListOut>> {
    if (isMockMode()) {
      return { data: { trace_id: 'mock-trace', models: MOCK_MODELS }, traceId: 'mock-trace' };
    }
    return requestV1<ModelListOut>('/models', 'GET', { signal });
  },

  async listTools(signal?: AbortSignal): Promise<ApiResponse<ToolListOut>> {
    if (isMockMode()) return { data: { trace_id: 'mock-trace', tools: [] }, traceId: 'mock-trace' };
    return requestV1<ToolListOut>('/tools', 'GET', { signal });
  },

  async listSubagents(signal?: AbortSignal): Promise<ApiResponse<SubagentListOut>> {
    if (isMockMode()) {
      return { data: { trace_id: 'mock-trace', subagents: [] }, traceId: 'mock-trace' };
    }
    return requestV1<SubagentListOut>('/subagents', 'GET', { signal });
  },

  async listSkills(signal?: AbortSignal): Promise<ApiResponse<SkillListOut>> {
    if (isMockMode()) {
      return {
        data: { trace_id: 'mock-trace', skills: [], prompt_chars: 0 },
        traceId: 'mock-trace',
      };
    }
    return requestV1<SkillListOut>('/skills', 'GET', { signal });
  },

  /**
   * 连通性测试：POST /models/{model_id}/test。
   * 后端未上线该端点（404）时返回 unavailable=true，设置页展示版本提示。
   */
  async testModel(modelId: string, signal?: AbortSignal): Promise<ModelTestResult> {
    if (isMockMode()) {
      return { ok: true, message: 'mock 模式无需真实连通（本地 fixture）', latency_ms: 1 };
    }
    try {
      const response = await requestV1<{
        ok?: boolean;
        reason?: string | null;
        latency_ms?: number;
        returned_model?: string | null;
      }>(`/models/${encodeURIComponent(modelId)}/test`, 'POST', {
        signal,
        timeoutMs: 30_000,
      });
      const ok = Boolean(response.data.ok);
      return {
        ok,
        message: ok
          ? `连接正常${response.data.returned_model ? `（${response.data.returned_model}）` : ''}`
          : (response.data.reason ?? '连接失败'),
        latency_ms: response.data.latency_ms,
      };
    } catch (error) {
      if (isEndpointUnavailable(error)) {
        return { ok: false, unavailable: true, message: '当前后端版本较低，暂不支持测试连接' };
      }
      if (error instanceof ApiError) return { ok: false, message: error.message };
      return { ok: false, message: '连通性测试失败' };
    }
  },
};

export type { ModelOut, SettingsOut, SkillOut, SubagentOut, ToolOut };
