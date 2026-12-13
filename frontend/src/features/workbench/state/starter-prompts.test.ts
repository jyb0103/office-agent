import { beforeEach, describe, expect, it } from 'vitest';
import {
  cloneDefaultStarters,
  DEFAULT_STARTERS,
  inferStarterDesc,
  inferStarterTitle,
  loadStarterPrompts,
  persistStarterPrompts,
  STARTER_STORAGE_KEY,
} from './starter-prompts';

describe('常用提示词', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('三张默认卡的提示词是完整的任务说明，不是一句口号', () => {
    expect(DEFAULT_STARTERS).toHaveLength(3);
    for (const starter of DEFAULT_STARTERS) {
      expect(starter.prompt.length).toBeGreaterThan(80);
      expect(starter.title.length).toBeGreaterThan(2);
      expect(starter.desc.length).toBeGreaterThan(4);
    }
  });

  it('按内容识别标题和说明：会议、合同、周报、方案各走各的', () => {
    expect(inferStarterTitle('把这份会议记录整理成纪要，分出待办和负责人')).toBe(
      '会议纪要转待办',
    );
    expect(inferStarterTitle('逐条检查合同里的付款、违约和争议解决条款')).toBe(
      '合同要点与风险',
    );
    expect(inferStarterTitle('把本周工作整理成一份周报')).toBe('整理成周报');
    expect(inferStarterTitle('帮我写一份产品活动方案')).toBe('整理成方案');
    expect(inferStarterDesc('把这份会议记录整理成纪要')).toContain('负责人');
  });

  it('认不出类型时退回提示词开头，且不把标题留空', () => {
    expect(inferStarterTitle('随便写点')).toBe('随便写点');
    expect(inferStarterTitle('')).toBe('自定义提示词');
  });

  it('保存后能读回，坏数据回退到默认三张', () => {
    const custom = cloneDefaultStarters();
    const first = custom[0];
    if (!first) throw new Error('默认三张卡不完整');
    custom[0] = {
      ...first,
      title: '我的周报模板',
      desc: '先结论，再数据',
      prompt: '把本周材料整理成周报：先写结论，再按项目列数据和下周计划。',
    };
    persistStarterPrompts(custom);
    expect(loadStarterPrompts()[0]).toEqual(custom[0]);

    window.localStorage.setItem(STARTER_STORAGE_KEY, '{broken');
    expect(loadStarterPrompts()).toEqual(cloneDefaultStarters());
  });
});
