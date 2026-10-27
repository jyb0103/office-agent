/**
 * 内置模板的「隐藏」偏好（本地持久化）。
 *
 * 内置模板是产品预置的几条提示词，不能像个人模板那样从存储里删掉，
 * 但用户可以不用它们——删掉就是加进隐藏名单。模板区支持多选批量删，
 * 所以这里给的是 `hideTemplates(ids)` 而不是一个个调。
 * 删多了的兜底入口在多选工具条上（「恢复默认」），不再单独占标题行。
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

/** 批量隐藏；重复 id 自动去重，一次读写。 */
export function hideTemplates(ids: string[]): string[] {
  const current = read();
  const next = [...current];
  for (const id of ids) {
    if (id && !next.includes(id)) next.push(id);
  }
  if (next.length === current.length) return current;
  return persist(next);
}

export function hideTemplate(id: string): string[] {
  return hideTemplates([id]);
}

export function restoreTemplates(): string[] {
  return persist([]);
}
