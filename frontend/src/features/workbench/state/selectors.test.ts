/**
 * 右栏「本次素材」的数据源：发出去之后输入区会清空，
 * 素材清单要能回放到最近一次 file.list 的结果，否则右栏会显示「这轮没传素材」。
 */
import { describe, expect, it } from 'vitest';
import { selectMaterials } from './selectors';
import { createInitialState } from './workbench';
import type { TimelineItem, UploadItem, WorkbenchState } from './types';

function upload(overrides: Partial<UploadItem> = {}): UploadItem {
  return {
    local_id: 'up_1',
    filename: '排队中的素材.docx',
    size: 1024,
    status: 'parsed',
    chars: 300,
    error: null,
    ...overrides,
  };
}

function listTool(files: { filename: string; chars: number }[]): TimelineItem {
  return {
    kind: 'tool',
    id: 'tl_1',
    tool: {
      id: 'tl_1',
      run_id: 'run_1',
      tool: 'file.list',
      ok: true,
      risk: 'low',
      summary: '共 1 个素材文件，合计 246 字',
      duration_ms: 0,
      input: {},
      output: { files, count: files.length, chars: files.reduce((s, f) => s + f.chars, 0) },
      created_at: '2026-10-25T22:00:00+08:00',
    },
  };
}

function state(overrides: Partial<WorkbenchState> = {}): WorkbenchState {
  return { ...createInitialState(), ...overrides };
}

describe('selectMaterials', () => {
  it('输入区还有素材时直接用它们（还没发出去也能看到马上要喂什么）', () => {
    const materials = selectMaterials(state({ uploads: [upload()] }));
    expect(materials).toHaveLength(1);
    expect(materials[0].filename).toBe('排队中的素材.docx');
  });

  it('输入框空了就用到会话自带的素材（打开历史会话也看得到）', () => {
    const materials = selectMaterials(
      state({ uploads: [], threadUploads: [upload({ filename: '历史素材.docx' })] }),
    );
    expect(materials.map((item) => item.filename)).toEqual(['历史素材.docx']);
  });

  it('发出去之后回落到最近一次 file.list 的清单', () => {
    const materials = selectMaterials(
      state({
        uploads: [],
        timeline: [
          listTool([
            { filename: '走观秋.docx', chars: 246 },
            { filename: '数据.xlsx', chars: 1200 },
          ]),
        ],
      }),
    );
    expect(materials.map((item) => item.filename)).toEqual(['走观秋.docx', '数据.xlsx']);
    expect(materials[0].chars).toBe(246);
    expect(materials[0].status).toBe('parsed');
  });

  it('没有任何素材记录时返回空数组（右栏显示「这轮没传素材」）', () => {
    expect(selectMaterials(state())).toEqual([]);
  });
});
