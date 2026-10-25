/**
 * 右栏（RightPanel）单元测试。
 *
 * 守护的产品约束（第十二轮调整）：
 * 1. 右栏只放产物——审批已搬进对话流，不再有「审批」区与空态大框；
 * 2. 「审计用量」是另一块东西（抽屉），这里只给一个入口，且无运行记录时禁用。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RightPanel } from './RightPanel';
import type { ArtifactItem } from '../state/workbench';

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

function renderPanel(
  props: Partial<React.ComponentProps<typeof RightPanel>> = {},
): ReturnType<typeof render> {
  return render(<RightPanel artifacts={[]} canAudit={false} onOpenAudit={() => {}} {...props} />);
}

describe('RightPanel', () => {
  it('只渲染产物，不再有审批区与空态大框', () => {
    renderPanel();

    expect(screen.getByText('产物')).toBeTruthy();
    expect(screen.queryByText('审批')).toBeNull();
    expect(screen.queryByText('当前无待审批动作')).toBeNull();
    expect(screen.queryByText('无待办')).toBeNull();
  });

  it('无产物时只有一行灰字，不再铺一个空态大框', () => {
    renderPanel();
    const empty = screen.getByText(/暂无产物/);
    expect(empty.tagName).toBe('P');
    expect(empty.className).toContain('text-faint');
    expect(empty.className).not.toContain('border-dashed');
  });

  it('有产物时渲染卡片与计数徽标', () => {
    renderPanel({ artifacts: [makeArtifact()] });
    expect(screen.getByTestId('artifact-card')).toBeTruthy();
    expect(screen.getByText('1')).toBeTruthy();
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
