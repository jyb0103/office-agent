/** 模型供应商开放平台入口（充值 / 用量查询均跳转官方，本应用不沉淀支付）。 */
export interface ProviderConsole {
  /** 供应商可读名称 */
  label: string;
  /** 充值 / 账单页 */
  topUp: string;
  /** 用量信息页 */
  usage: string;
  /** API Key 管理页 */
  keys: string;
}

export const PROVIDER_CONSOLES: Record<string, ProviderConsole> = {
  deepseek: {
    label: 'DeepSeek',
    topUp: 'https://platform.deepseek.com/top_up',
    usage: 'https://platform.deepseek.com/usage',
    keys: 'https://platform.deepseek.com/api_keys',
  },
  qwen: {
    label: '通义千问',
    topUp: 'https://bailian.console.aliyun.com/',
    usage: 'https://bailian.console.aliyun.com/',
    keys: 'https://bailian.console.aliyun.com/?tab=app#/api-key',
  },
  glm: {
    label: '智谱 GLM',
    topUp: 'https://open.bigmodel.cn/',
    usage: 'https://open.bigmodel.cn/',
    keys: 'https://open.bigmodel.cn/apiconsole',
  },
  openai: {
    label: 'OpenAI',
    topUp: 'https://platform.openai.com/settings/organization/billing/overview',
    usage: 'https://platform.openai.com/usage',
    keys: 'https://platform.openai.com/api-keys',
  },
};

/** 默认（mock / 未知供应商）跳转 DeepSeek 开放平台。 */
export const DEFAULT_PROVIDER = 'deepseek';

/** 兜底入口：即使 DEFAULT_PROVIDER 键被误删也能返回可用对象（避免运行期 undefined）。 */
const FALLBACK_CONSOLE: ProviderConsole = {
  label: 'DeepSeek',
  topUp: 'https://platform.deepseek.com/top_up',
  usage: 'https://platform.deepseek.com/usage',
  keys: 'https://platform.deepseek.com/api_keys',
};

export function providerConsole(provider: string | null | undefined): ProviderConsole {
  if (provider && PROVIDER_CONSOLES[provider]) return PROVIDER_CONSOLES[provider];
  return PROVIDER_CONSOLES[DEFAULT_PROVIDER] ?? FALLBACK_CONSOLE;
}
