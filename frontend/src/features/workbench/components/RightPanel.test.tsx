/**
 * 右栏（RightPanel）单元测试。
 *
 * 守护的产品约束：
 * 1. 右栏 = 产物（输出）+ 本次素材（输入）两块，产物独占而不给素材留位置；
 * 2. 产物为空时不是一大块虚线空盒子，而是一行说明 + 可直接用的示例；
 * 3. 「本次运行」的耗时/用量/花费已经撤掉（那是审计页的活儿），不再出现在右栏；
 * 4. 「审计用量」是另一块东西（抽屉），这里只给一个入口，无运行记录时禁用。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RightPanel } from './RightPanel';
import type { ArtifactItem, UploadItem } from '../state/workbench';

vi.mock('../../artifacts', () => ({
  ArtifactCard: ({ artifact }: { artifact: ArtifactItem }) => (
    <div data-testid="artifact-card">{artifact.filename}</div>
  ),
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

function makeUpload(overrides: Partial<UploadItem> = {}): UploadItem {
  return {
    local_id: 'up_1',
    filename: '会议记录.docx',
    size: 2048,
    status: 'parsed',
    chars: 742,
    error: null,
    ...overrides,
  };
}

function renderPanel(
  props: Partial<React.ComponentProps<typeof RightPanel>> = {},
): ReturnType<typeof render> {
  return render(
    <RightPanel
      artifacts={[]}
      materials={[]}
      canAudit={false}
      onOpenAudit={() => {}}
      onOpenAllArtifacts={() => {}}
      {...props}
    />,
  );
}

describe('RightPanel', () => {
  it('只渲染产物与素材两块，不再有审批区与运行用量', () => {
    renderPanel();

    expect(screen.getByText('产物')).toBeTruthy();
    expect(screen.getByLabelText('本次素材')).toBeTruthy();
    expect(screen.queryByLabelText('本次运行')).toBeNull();
    expect(screen.queryByText('审批')).toBeNull();
    expect(screen.queryByText('当前无待审批动作')).toBeNull();
  });

  it('无产物时只留一行灰字，不再挂起步示例（示例属于输入框的活儿）', () => {
    renderPanel();
    const empty = screen.getByText(/暂无产物/);
    expect(empty.tagName).toBe('P');
    expect(empty.className).toContain('text-faint');
    expect(screen.queryByText(/border-dashed/)).toBeNull();
    expect(screen.queryByText('可以先让我做这些')).toBeNull();
    expect(screen.queryByRole('button', { name: /整理成 600 字周报/ })).toBeNull();
  });

  it('有产物时渲染卡片与计数徽标，并给「查看全部产物」入口', () => {
    const onOpenAllArtifacts = vi.fn();
    renderPanel({ artifacts: [makeArtifact()], onOpenAllArtifacts });

    expect(screen.getByTestId('artifact-card')).toBeTruthy();
    expect(screen.getByText('1')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /查看全部产物/ }));
    expect(onOpenAllArtifacts).toHaveBeenCalledTimes(1);
  });

  it('本次素材列出文件名与解析字数，合计算在标题右侧', () => {
    renderPanel({
      materials: [
        makeUpload(),
        makeUpload({ local_id: 'up_2', filename: '数据.xlsx', chars: 1200 }),
      ],
    });

    expect(screen.getByText('会议记录.docx')).toBeTruthy();
    expect(screen.getByText('数据.xlsx')).toBeTruthy();
    expect(screen.getByText('742 字')).toBeTruthy();
    expect(screen.getByText('1,200 字')).toBeTruthy();
    // 1,942 字合计
    expect(screen.getByText(/共 1,942 字/)).toBeTruthy();
  });

  it('没有素材时说明这轮按模板成文，不铺空列表', () => {
    renderPanel();
    expect(screen.getByText(/这轮没传素材/)).toBeTruthy();
  });

  it('解析失败 / 上传中的素材给出对应状态，而不是显示 0 字', () => {
    renderPanel({
      materials: [
        makeUpload({ local_id: 'up_2', filename: '坏文件.pdf', status: 'error', chars: 0 }),
        makeUpload({
          local_id: 'up_3',
          filename: '上传中.docx',
          status: 'uploading',
          progress: 42,
        }),
      ],
    });

    expect(screen.getByText('解析失败')).toBeTruthy();
    expect(screen.getByText('42%')).toBeTruthy();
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
