/**
 * 右栏（RightPanel）单元测试。
 *
 * 守护的产品约束：
 * 1. 右栏是「产物仓库」：一行一个产物，可查看全部；
 * 2. 「本次素材」已撤掉（素材在输入框和对话里都看得见，这里再列一遍只是重复）；
 * 3. 「本次运行」的耗时/用量/花费、审批区都不在右栏（那是审计页和对话流的活儿）；
 * 4. 「审计用量」只给一个入口，无运行记录时禁用。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RightPanel } from './RightPanel';
import type { ArtifactItem } from '../state/workbench';

vi.mock('../../artifacts', () => ({
  PREVIEW_SLIDE_SETTLE_MS: 380,
  ArtifactCard: ({ artifact, onPreview }: { artifact: ArtifactItem; onPreview?: (artifact: ArtifactItem) => void }) => (
    <button data-testid="artifact-card" type="button" onClick={() => onPreview?.(artifact)}>
      {artifact.filename}
    </button>
  ),
  // 内嵌预览单独测过；这里验证「点击产物/缩略图是否在右栏内展开，不再弹居中弹窗」
  ArtifactInlinePreview: ({
    artifact,
    width,
    onClose,
  }: {
    artifact: ArtifactItem;
    width: number;
    onClose: () => void;
  }) => (
    <div data-testid="inline-preview" data-width={width}>
      {artifact.filename}
      <button type="button" onClick={onClose}>
        关闭预览
      </button>
    </div>
  ),
  artifactsApi: {
    artifactDownloadUrl: (id: string) => `/api/v1/artifacts/${id}/download`,
    artifactInlineUrl: (id: string) => `/api/v1/artifacts/${id}/inline`,
    artifactThumbnailUrl: (id: string) => `/api/v1/artifacts/${id}/thumbnail`,
  },
  artifactTypeStyle: () => ({ tile: '', chip: '', icon: () => null }),
}));

vi.mock('../../../shared/lib/download', () => ({
  saveRemoteFile: vi.fn(async () => undefined),
}));

function makeArtifact(overrides: Partial<ArtifactItem> = {}): ArtifactItem {
  return {
    artifact_id: 'ar_1',
    type: 'docx',
    filename: '本周周报.docx',
    size: 2048,
    download_url: '/api/v1/artifacts/ar_1/download',
    preview_url: '/api/v1/artifacts/ar_1/preview',
    created_at: '2026-10-24T10:00:00Z',
    meta_status: 'idle',
    meta_error: null,
    meta: null,
    ...overrides,
  };
}

function renderPanel(
  props: Partial<React.ComponentProps<typeof RightPanel>> = {},
): ReturnType<typeof render> {
  return render(
    <RightPanel
      artifacts={[]}
      canAudit={false}
      onOpenAudit={() => {}}
      onOpenAllArtifacts={() => {}}
      {...props}
    />,
  );
}

describe('RightPanel', () => {
  it('只渲染产物仓库一块，素材区与审批区都不在', () => {
    renderPanel();

    expect(screen.getByText('产物仓库')).toBeTruthy();
    expect(screen.queryByLabelText('本次素材')).toBeNull();
    expect(screen.queryByLabelText('本次运行')).toBeNull();
    expect(screen.queryByText('审批')).toBeNull();
    expect(screen.queryByText('当前无待审批动作')).toBeNull();
  });

  it('无产物时只留一行灰字，不再挂起步示例（示例属于输入框的活儿）', () => {
    renderPanel();
    const empty = screen.getByText(/这个会话还没有文件/);
    expect(empty.tagName).toBe('P');
    expect(empty.className).toContain('text-faint');
    expect(screen.queryByText(/border-dashed/)).toBeNull();
    expect(screen.queryByText('可以先让我做这些')).toBeNull();
    expect(screen.queryByRole('button', { name: /整理成 600 字周报/ })).toBeNull();
  });

  it('有产物时按类型分组，卡片落在对应组里，并给「查看本会话全部产物」入口', () => {
    const onOpenAllArtifacts = vi.fn();
    renderPanel({
      artifacts: [
        makeArtifact(),
        makeArtifact({ artifact_id: 'ar_2', type: 'xlsx', filename: '预算表.xlsx' }),
      ],
      onOpenAllArtifacts,
    });

    expect(screen.getAllByTestId('artifact-card')).toHaveLength(2);
    // 有内容的组才出现：文档与表格各一条，演示与图片组是空的，不占位
    expect(screen.getByText('文档')).toBeTruthy();
    expect(screen.getByText('表格')).toBeTruthy();
    expect(screen.queryByText('演示')).toBeNull();
    expect(screen.queryByText('图片与视频')).toBeNull();
    expect(screen.queryByText('暂无')).toBeNull();
    // 每组只有一条：没有余量就不挂「查看更多」，点开是空的等于骗一次点击
    expect(screen.queryByRole('button', { name: '查看更多' })).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /查看本会话全部产物/ }));
    expect(onOpenAllArtifacts).toHaveBeenCalledTimes(1);
  });

  it('一组超过 5 条才出「查看更多」，点开就在本栏里往下排', () => {
    const artifacts = Array.from({ length: 8 }, (_, index) =>
      makeArtifact({ artifact_id: `ar_${index}`, filename: `文档${index}.docx` }),
    );
    renderPanel({ artifacts });

    // 默认只摊开 5 条：右栏是一列目录，不该一开就铺满十一行
    expect(screen.getAllByTestId('artifact-card')).toHaveLength(5);
    const more = screen.getByRole('button', { name: '查看更多' });
    fireEvent.click(more);
    expect(screen.getAllByTestId('artifact-card')).toHaveLength(8);
    // 展开后同一个位置变成「收起」，不再新增第二个按钮
    expect(screen.getByRole('button', { name: '收起' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '收起' }));
    expect(screen.getAllByTestId('artifact-card')).toHaveLength(5);
  });

  it('演示文稿并进「文档」组，不再单独成组', () => {    renderPanel({
      artifacts: [
        makeArtifact({ artifact_id: 'ar_ppt', type: 'pptx', filename: '改版汇报.pptx' }),
      ],
    });

    expect(screen.getByText('文档')).toBeTruthy();
    expect(screen.queryByText('演示')).toBeNull();
    expect(screen.getAllByTestId('artifact-card')).toHaveLength(1);
  });

  it('空仓库只留一行灰字，不再铺四段「暂无」占位', () => {
    renderPanel();
    expect(screen.queryByText('文档')).toBeNull();
    expect(screen.queryByText('表格')).toBeNull();
    expect(screen.queryByText('暂无')).toBeNull();
    expect(screen.queryByRole('button', { name: '查看更多' })).toBeNull();
  });

  it('「查看本会话全部产物」的悬停提示走统一气泡（圆角），不用系统 title 方框', async () => {
    renderPanel({ artifacts: [makeArtifact()] });
    const button = screen.getByRole('button', { name: /查看本会话全部产物/ });
    // 原生 title 会蹦出方角白框，跟这一栏的圆角卡片不是一个体系
    expect(button.getAttribute('title')).toBeNull();

    fireEvent.mouseEnter(button.parentElement as HTMLElement);
    // 整行按钮的提示有 200ms 迟疑（鼠标划过时不至于一路弹气泡）
    const tip = await screen.findByRole('tooltip');
    expect(tip.className).toContain('rounded-full');
    expect(tip.textContent).toContain('定位到本会话');
  });

  it('图片格拿 inline 地址当缩略图，视频格用后端抽的封面', () => {
    const { container } = renderPanel({
      artifacts: [
        makeArtifact({
          artifact_id: 'ar_img',
          type: 'image',
          filename: '海报.png',
          download_url: '/api/v1/artifacts/ar_img/download?token=x',
        }),
        makeArtifact({ artifact_id: 'ar_vid', type: 'video', filename: '演示.mp4' }),
      ],
    });

    expect(screen.getByText('图片与视频')).toBeTruthy();
    const imgs = [...container.querySelectorAll('img')];
    // 两格都挂 <img>：图片走原图，视频走后端封面（ffmpeg 抽第一帧）。
    // 视频格不再挂 <video>——一行三格，六格就是六个解码器只为显示一帧。
    expect(imgs).toHaveLength(2);
    // attachment 会让浏览器当附件处理，必须追加 inline=1 才按图片渲染；已有查询串用 & 续接
    expect(imgs[0]?.getAttribute('src')).toBe('/api/v1/artifacts/ar_img/download?token=x&inline=1');
    expect(imgs[1]?.getAttribute('src')).toBe('/api/v1/artifacts/ar_vid/thumbnail');
    expect(screen.getByText('视频')).toBeTruthy();
  });

  it('点缩略图直接在右栏内嵌预览，不再弹居中弹窗', async () => {
    const onPreviewOpenChange = vi.fn();
    renderPanel({
      artifacts: [makeArtifact({ artifact_id: 'ar_vid', type: 'video', filename: '演示.mp4' })],
      onPreviewOpenChange,
    });
    fireEvent.click(screen.getByRole('button', { name: '预览 演示.mp4' }));
    expect(screen.getByTestId('inline-preview').textContent).toContain('演示.mp4');
    expect(screen.queryByTestId('preview-modal')).toBeNull();
    expect(onPreviewOpenChange).toHaveBeenLastCalledWith(true);

    fireEvent.click(screen.getByRole('button', { name: '关闭预览' }));
    // R67：关闭时保留预览画面等右栏缩回结束，再切回仓库列表
    expect(screen.getByTestId('inline-preview')).toBeTruthy();
    expect(onPreviewOpenChange).toHaveBeenLastCalledWith(false);
    await waitFor(() => expect(screen.queryByTestId('inline-preview')).toBeNull(), {
      timeout: 1000,
    });
    expect(screen.getByText('产物仓库')).toBeTruthy();
  });

  it('点文档行同样进入右栏内嵌预览，Esc 关闭后回到仓库列表', async () => {
    renderPanel({
      artifacts: [makeArtifact()],
      previewWidth: 620,
    });
    fireEvent.click(screen.getByTestId('artifact-card'));
    expect(screen.getByTestId('inline-preview').getAttribute('data-width')).toBe('620');

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.getByTestId('inline-preview')).toBeTruthy();
    await waitFor(() => expect(screen.queryByTestId('inline-preview')).toBeNull(), {
      timeout: 1000,
    });
    expect(screen.getByText('产物仓库')).toBeTruthy();
  });

  it('技能分组来自本会话实际打开过的 skill.open，按调用顺序去重并可点进详情', () => {
    const onOpenSkill = vi.fn();
    const base = {
      id: 'x',
      run_id: 'r1',
      ok: true,
      risk: 'low' as const,
      summary: '',
      duration_ms: 10,
      created_at: '2026-10-24T10:00:00Z',
    };
    renderPanel({
      onOpenSkill,
      timeline: [
        { kind: 'tool', id: 't1', tool: { ...base, tool: 'skill.open', output: { name: 'meeting-minutes', title: '会议纪要' } } },
        { kind: 'tool', id: 't2', tool: { ...base, tool: 'skill.open', output: { name: 'meeting-minutes', title: '会议纪要' } } },
        { kind: 'tool', id: 't3', tool: { ...base, tool: 'skill.open', skipped: true, input: { name: 'doc-layout' } } },
        { kind: 'tool', id: 't4', tool: { ...base, tool: 'skill.open', ok: false, input: { name: 'bad-skill' } } },
        { kind: 'tool', id: 't5', tool: { ...base, tool: 'skill.open', output: { name: 'doc-layout', title: '文档排版' } } },
      ],
    });

    expect(screen.getByText('技能')).toBeTruthy();
    const items = screen.getAllByRole('button', { name: /查看技能/ });
    expect(items.map((item) => item.textContent)).toEqual(['会议纪要', '文档排版']);
    fireEvent.click(items[0] as HTMLElement);
    expect(onOpenSkill).toHaveBeenCalledWith('meeting-minutes');
  });

  it('技能超过 5 条显示查看更多，展开后全部可见', () => {
    const base = {
      id: 'x',
      run_id: 'r1',
      ok: true,
      risk: 'low' as const,
      summary: '',
      duration_ms: 10,
      created_at: '2026-10-24T10:00:00Z',
    };
    const timeline = Array.from({ length: 7 }, (_, index) => ({
      kind: 'tool' as const,
      id: `t${index}`,
      tool: {
        ...base,
        tool: 'skill.open',
        output: { name: `skill-${index}`, title: `技能 ${index}` },
      },
    }));
    renderPanel({ timeline });
    expect(screen.getAllByRole('button', { name: /查看技能/ })).toHaveLength(5);
    fireEvent.click(screen.getByRole('button', { name: '查看更多' }));
    expect(screen.getAllByRole('button', { name: /查看技能/ })).toHaveLength(7);
  });

  it('缩略图上的下载把文件名原样交给存盘', async () => {
    const { saveRemoteFile } = await import('../../../shared/lib/download');
    vi.mocked(saveRemoteFile).mockClear();
    renderPanel({
      artifacts: [makeArtifact({ artifact_id: 'ar_vid', type: 'video', filename: '演示.mp4' })],
    });
    fireEvent.click(screen.getByRole('button', { name: '下载' }));
    await waitFor(() =>
      expect(saveRemoteFile).toHaveBeenCalledWith(
        '/api/v1/artifacts/ar_vid/download',
        '演示.mp4',
      ),
    );
  });

  it('可审计时点「审计用量」触发回调，无运行记录时禁用', () => {
    const onOpenAudit = vi.fn();
    const { unmount } = renderPanel({ canAudit: false, onOpenAudit });
    const disabledButton = screen.getByRole('button', { name: '打开审计用量' });
    expect((disabledButton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(disabledButton);
    expect(onOpenAudit).not.toHaveBeenCalled();
    unmount();

    renderPanel({ canAudit: true, onOpenAudit });
    fireEvent.click(screen.getByRole('button', { name: '打开审计用量' }));
    expect(onOpenAudit).toHaveBeenCalledTimes(1);
  });
});
