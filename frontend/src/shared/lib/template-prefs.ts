/**
 * 内置模板的「隐藏」偏好（本地持久化）。
 *
 * 内置模板是产品预置的三条提示词，不能像个人模板那样从存储里删掉，
 * 但用户可以不用它们——左栏和会话一样给了删除入口，删掉就是加进隐藏名单，
 * 想找回来时点标题右侧的「恢复默认」。桌面单机优先，存 localStorage。
 */

const STORAGE_KEY = 'office-agent.hidden-templates.v1';

function read(): string[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is string => typeof item === 'string');
  } catch {
    return [];
  }
}

function persist(ids: string[]): string[] {
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(ids));
    } catch {
      // 隐私模式/配额满：降级为仅内存生效
    }
  }
  return ids;
}

export function loadHiddenTemplates(): string[] {
  return read();
}

export function hideTemplate(id: string): string[] {
  const current = read();
  if (current.includes(id)) return current;
  return persist([...current, id]);
}

export function restoreTemplates(): string[] {
  return persist([]);
}
