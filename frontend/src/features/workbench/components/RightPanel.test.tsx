/**
 * 右栏（RightPanel）单元测试。
 *
 * 守护两条已确认的产品约束：
 * 1. 只保留「审批 / 产物 / 用量与额度」，素材区已按需求删除；
 * 2. 审批待办与历史要分开呈现，待办优先。
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RightPanel } from './RightPanel';
import type { ApprovalItem, ArtifactItem } from '../state/workbench';

vi.mock('./UsageQuotaCard', () => ({
  UsageQuotaCard: () => <div data-testid="usage-quota">用量与额度卡片</div>,
}));

vi.mock('../../artifacts', () => ({
  ArtifactCard: ({ artifact }: { artifact: ArtifactItem }) => (
    <div data-testid="artifact-card">{artifact.filename}</div>
  ),
  uploadTypeLabel: () => 'DOCX',
}));

vi.mock('../../runs', () => ({
  ApprovalCard: ({ approval }: { approval: ApprovalItem }) => (
    <div data-testid="approval-card">{approval.tool}</div>
  ),
}));

function makeApproval(overrides: Partial<ApprovalItem> = {}): ApprovalItem {
  return {
    approval_id: 'ap_1',
    run_id: 'run_1',
    tool: 'doc.generate_report',
    risk: 'high',
    message: '是否生成报告文件？',
    preview: { to: 'me@example.com', subject: '周报', body: '正文' },
    created_at: '2026-10-24T10:00:00Z',
    decision: null,
    submitting: false,
    error: null,
    ...overrides,
  } as ApprovalItem;
}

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

const noop = () => {};

function renderPanel(
  props: Partial<React.ComponentProps<typeof RightPanel>> = {},
): ReturnType<typeof render> {
  return render(
    <RightPanel
      approvals={[]}
      artifacts={[]}
      onDecision={noop}
      onLoadArtifactMeta={noop}
      {...props}
    />,
  );
}

describe('RightPanel', () => {
  it('只渲染审批 / 产物 / 用量三区，不再有素材区', () => {
    renderPanel();

    expect(screen.getByText('审批')).toBeTruthy();
    expect(screen.getByText('产物')).toBeTruthy();
    expect(screen.getByTestId('usage-quota')).toBeTruthy();

    // 素材区已删除：无论标题还是空态文案都不应出现
    expect(screen.queryByText('素材')).toBeNull();
    expect(screen.queryByText('暂无素材')).toBeNull();
    expect(screen.queryByText(/点击输入区回形针上传/)).toBeNull();
  });

  it('无待审批时显示空态提示', () => {
    renderPanel();
    expect(screen.getByText('当前无待审批动作')).toBeTruthy();
  });

  it('有待审批时渲染审批卡片并显示待办数量徽标', () => {
    renderPanel({ approvals: [makeApproval()] });
    expect(screen.getByTestId('approval-card')).toBeTruthy();
    expect(screen.getByText('1 项待确认')).toBeTruthy();
  });

  it('已决策的审批进入历史区，不算待办', () => {
    renderPanel({ approvals: [makeApproval({ decision: 'approved', decided_at: 'x' })] });
    expect(screen.getByText('已批准')).toBeTruthy();
    expect(screen.getByText('无待办')).toBeTruthy();
    expect(screen.queryByTestId('approval-card')).toBeNull();
  });

  it('拒绝的审批显示已拒绝', () => {
    renderPanel({ approvals: [makeApproval({ decision: 'rejected' })] });
    expect(screen.getByText('已拒绝')).toBeTruthy();
  });

  it('无产物时显示空态，有产物时渲染卡片与计数', () => {
    const { unmount } = renderPanel();
    expect(screen.getByText('暂无产物')).toBeTruthy();
    unmount();

    renderPanel({ artifacts: [makeArtifact()] });
    expect(screen.getByTestId('artifact-card')).toBeTruthy();
    expect(screen.getByText('1 个文件')).toBeTruthy();
  });

  it('审批卡片多张时全部渲染', () => {
    renderPanel({
      approvals: [
        makeApproval({ approval_id: 'ap_1' }),
        makeApproval({ approval_id: 'ap_2', tool: 'file.delete' }),
      ],
    });
    expect(screen.getAllByTestId('approval-card')).toHaveLength(2);
    expect(screen.getByText('2 项待确认')).toBeTruthy();
  });

  it('出错的审批不计入待办（避免死等一个已失败的审批）', () => {
    renderPanel({ approvals: [makeApproval({ error: '网络错误' })] });
    expect(screen.getByText('无待办')).toBeTruthy();
    expect(screen.queryByTestId('approval-card')).toBeNull();
  });
});
