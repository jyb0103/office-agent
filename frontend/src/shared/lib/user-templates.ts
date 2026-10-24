/**
 * 用户自定义模板（本地持久化）。
 * 左栏「模板」区在内置模板之外，允许用户添加个人常用提示词；
 * 桌面单机优先，存 localStorage，不依赖后端。
 */

export interface UserTemplate {
  id: string;
  label: string;
  prompt: string;
  created_at: string;
}

const STORAGE_KEY = 'office-agent.user-templates.v1';
export const MAX_USER_TEMPLATES = 20;
export const MAX_LABEL_LENGTH = 12;
export const MAX_PROMPT_LENGTH = 200;

function isUserTemplate(value: unknown): value is UserTemplate {
  if (!value || typeof value !== 'object') return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.id === 'string' &&
    typeof record.label === 'string' &&
    typeof record.prompt === 'string'
  );
}

export function loadUserTemplates(): UserTemplate[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isUserTemplate).slice(0, MAX_USER_TEMPLATES);
  } catch {
    return [];
  }
}

function persist(templates: UserTemplate[]): UserTemplate[] {
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(templates));
    } catch {
      // 隐私模式/配额满：降级为仅内存生效
    }
  }
  return templates;
}

export function addUserTemplate(label: string, prompt: string): UserTemplate[] {
  const trimmedLabel = label.trim();
  const trimmedPrompt = prompt.trim();
  if (!trimmedLabel || !trimmedPrompt) return loadUserTemplates();
  const template: UserTemplate = {
    id: `utpl_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`,
    label: trimmedLabel.slice(0, MAX_LABEL_LENGTH),
    prompt: trimmedPrompt.slice(0, MAX_PROMPT_LENGTH),
    created_at: new Date().toISOString(),
  };
  return persist([template, ...loadUserTemplates()].slice(0, MAX_USER_TEMPLATES));
}

export function removeUserTemplate(id: string): UserTemplate[] {
  return persist(loadUserTemplates().filter((template) => template.id !== id));
}
