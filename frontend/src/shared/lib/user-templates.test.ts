/**
 * 用户自定义模板（localStorage 持久化）单测。
 *
 * 关注的是「脏数据/异常环境不炸」：localStorage 可能是坏 JSON、可能是对象、
 * 也可能在隐私模式下直接抛错，这些分支线上无法穷举，只能靠单测兜住。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  MAX_LABEL_LENGTH,
  MAX_PROMPT_LENGTH,
  MAX_USER_TEMPLATES,
  addUserTemplate,
  loadUserTemplates,
  removeUserTemplate,
} from './user-templates';

const STORAGE_KEY = 'office-agent.user-templates.v1';

function seed(raw: unknown): void {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(raw));
}

/** 取列表首个元素并断言非空（项目开启了 noUncheckedIndexedAccess）。 */
function first<T>(items: readonly T[]): T {
  const item = items[0];
  if (item === undefined) throw new Error('列表为空，无法取首个元素');
  return item;
}

beforeEach(() => {
  window.localStorage.clear();
  vi.restoreAllMocks();
});

describe('loadUserTemplates', () => {
  it('无数据时返回空数组', () => {
    expect(loadUserTemplates()).toEqual([]);
  });

  it('坏 JSON 返回空数组而不抛错', () => {
    window.localStorage.setItem(STORAGE_KEY, '{not json');
    expect(loadUserTemplates()).toEqual([]);
  });

  it('非数组内容返回空数组', () => {
    seed({ a: 1 });
    expect(loadUserTemplates()).toEqual([]);
  });

  it('过滤掉缺字段的脏数据', () => {
    seed([
      { id: 'utpl_1', label: '正常', prompt: '内容' },
      { id: 'utpl_2', label: '缺 prompt' },
      { label: '缺 id', prompt: '内容' },
      null,
      'string',
    ]);
    const result = loadUserTemplates();
    expect(result).toHaveLength(1);
    expect(result[0]?.id).toBe('utpl_1');
  });

  it(`条数上限 ${MAX_USER_TEMPLATES} 条，超出部分丢弃`, () => {
    seed(
      Array.from({ length: MAX_USER_TEMPLATES + 5 }, (_unused, index) => ({
        id: `utpl_${index}`,
        label: `t${index}`,
        prompt: 'p',
      })),
    );
    expect(loadUserTemplates()).toHaveLength(MAX_USER_TEMPLATES);
  });
});

describe('addUserTemplate', () => {
  it('新模板插到最前面，并写入 localStorage', () => {
    addUserTemplate('模板A', '提示词A');
    addUserTemplate('模板B', '提示词B');
    const list = loadUserTemplates();
    expect(list.map((item) => item.label)).toEqual(['模板B', '模板A']);
  });

  it('生成 utpl_ 前缀的唯一 id 与 created_at', () => {
    const created = first(addUserTemplate('A', 'P'));
    expect(created.id.startsWith('utpl_')).toBe(true);
    expect(Number.isNaN(Date.parse(created.created_at))).toBe(false);
  });

  it('id 不重复（连续添加 50 次）', () => {
    for (let i = 0; i < 50; i += 1) addUserTemplate(`t${i}`, 'p');
    const ids = loadUserTemplates().map((item) => item.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('label 与 prompt 会 trim 并截断到上限', () => {
    const created = first(
      addUserTemplate(
        `  ${'很长的标签名'.repeat(10)}  `,
        `  ${'p'.repeat(MAX_PROMPT_LENGTH + 50)}  `,
      ),
    );
    expect(created.label).toHaveLength(MAX_LABEL_LENGTH);
    expect(created.prompt).toHaveLength(MAX_PROMPT_LENGTH);
  });

  it('空 label 或空 prompt 时不新增', () => {
    addUserTemplate('已存在', '内容');
    expect(addUserTemplate('   ', '内容')).toHaveLength(1);
    expect(addUserTemplate('标签', '   ')).toHaveLength(1);
    expect(addUserTemplate('', '')).toHaveLength(1);
  });

  it(`新增后总数不超过 ${MAX_USER_TEMPLATES}`, () => {
    for (let i = 0; i < MAX_USER_TEMPLATES + 8; i += 1) addUserTemplate(`t${i}`, 'p');
    expect(loadUserTemplates()).toHaveLength(MAX_USER_TEMPLATES);
  });
});

describe('removeUserTemplate', () => {
  it('按 id 删除，其他顺序不变', () => {
    addUserTemplate('A', 'pa');
    const b = first(addUserTemplate('B', 'pb'));
    addUserTemplate('C', 'pc');
    const list = removeUserTemplate(b.id);
    expect(list.map((item) => item.label)).toEqual(['C', 'A']);
  });

  it('删除不存在的 id 不影响现有列表', () => {
    addUserTemplate('A', 'pa');
    expect(removeUserTemplate('utpl_not_exist')).toHaveLength(1);
  });

  it('删除后同步持久化', () => {
    const created = first(addUserTemplate('A', 'pa'));
    removeUserTemplate(created.id);
    expect(loadUserTemplates()).toEqual([]);
  });
});

describe('存储不可用时的降级', () => {
  // 注意：jsdom 每次访问 window.localStorage 返回新的代理对象，
  // 必须打在 Storage.prototype 上才能真正拦截（打在实例上会静默失效）。
  it('setItem 抛错（隐私模式/配额满）时不崩，内存结果仍返回', () => {
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('QuotaExceededError');
    });
    expect(() => addUserTemplate('A', 'pa')).not.toThrow();
    expect(spy).toHaveBeenCalled();
    // 持久化失败不应影响本次调用的内存结果
    expect(loadUserTemplates()).toEqual([]);
  });

  it('getItem 抛错时返回空数组', () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('SecurityError');
    });
    expect(loadUserTemplates()).toEqual([]);
    expect(spy).toHaveBeenCalled();
  });
});
