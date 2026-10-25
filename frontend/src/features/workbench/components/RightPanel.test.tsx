/**
 * 右栏（RightPanel）单元测试。
 *
 * 守护的产品约束：
 * 1. 右栏 = 产物列表 + 本次运行用量两块，产物不再独占整栏；
 * 2. 产物为空时不是一大块虚线空盒子，而是一行说明 + 三个可直接用的示例；
 * 3. 「审计用量」是另一块东西（抽屉），这里只给一个入口，无运行记录时禁用。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RightPanel } from './RightPanel';
import type { ArtifactItem, UsageSummary } from '../state/workbench';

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

function makeUsage(overrides: Partial<UsageSummary> = {}): UsageSummary {
  return {
    run_id: 'run_1',
    status: 'completed',
    tokens: 4210,
    cost_cny: 0.03,
    elapsed_ms: 12_400,
    artifact_ids: ['ar_1'],
    approvals: [],
    degraded: false,
    ...overrides,
  };
}

function renderPanel(
  props: Partial<React.ComponentProps<typeof RightPanel>> = {},
): ReturnType<typeof render> {
  return render(
    <RightPanel
      artifacts={[]}
      status="idle"
      usage={null}
      lastRun={null}
      model={null}
      toolCalls={null}
      canAudit={false}
      onOpenAudit={() => {}}
      onUseSuggestion={() => {}}
      onOpenAllArtifacts={() => {}}
      {...props}
    />,
  );
}

describe('RightPanel', () => {
  it('只渲染产物与运行两块，不再有审批区', () => {
    renderPanel();

    expect(screen.getByText('产物')).toBeTruthy();
    expect(screen.getByLabelText('本次运行')).toBeTruthy();
    expect(screen.queryByText('审批')).toBeNull();
    expect(screen.queryByText('当前无待审批动作')).toBeNull();
  });

  it('无产物时是一行灰字 + 起步示例，不铺空态大框', () => {
    renderPanel();
    const empty = screen.getByText(/暂无产物/);
    expect(empty.tagName).toBe('P');
    expect(empty.className).toContain('text-faint');
    expect(screen.queryByText(/border-dashed/)).toBeNull();
    // 三条示例都在，点了只是回填（回调里做），这里断言回调与文案
    expect(screen.getByText(/整理成 600 字周报/)).toBeTruthy();
    expect(screen.getByText(/台账表格/)).toBeTruthy();
    expect(screen.getByText(/一页汇报/)).toBeTruthy();
  });

  it('点示例把文案交给外层（由它填进输入框）', () => {
    const onUseSuggestion = vi.fn();
    renderPanel({ onUseSuggestion });

    fireEvent.click(screen.getByText(/整理成 600 字周报/));
    expect(onUseSuggestion).toHaveBeenCalledWith('把这份会议记录整理成 600 字周报（DOCX）');
  });

  it('有产物时渲染卡片与计数徽标，并给「查看全部产物」入口', () => {
    const onOpenAllArtifacts = vi.fn();
    renderPanel({ artifacts: [makeArtifact()], onOpenAllArtifacts });

    expect(screen.getByTestId('artifact-card')).toBeTruthy();
    expect(screen.getByText('1')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /查看全部产物/ }));
    expect(onOpenAllArtifacts).toHaveBeenCalledTimes(1);
  });

  it('本次运行：没跑过时只说明一句，跑完后显示耗时/用量/工具调用', () => {
    const { unmount } = renderPanel();
    expect(screen.getByText(/跑完一次任务后/)).toBeTruthy();
    expect(screen.getByText('未开始')).toBeTruthy();
    unmount();

    renderPanel({ status: 'done', usage: makeUsage(), model: 'deepseek-chat', toolCalls: 3 });
    expect(screen.getByText('已完成')).toBeTruthy();
    expect(screen.getByText('12.4 s')).toBeTruthy();
    expect(screen.getByText('4,210 tokens')).toBeTruthy();
    expect(screen.getByText('3 次')).toBeTruthy();
    expect(screen.getByText('deepseek-chat')).toBeTruthy();
  });

  it('切到历史会话时用审计还原的运行数据，不显示成「未开始」', () => {
    renderPanel({
      status: 'idle',
      lastRun: {
        status: 'done',
        tokens: 441,
        cost_cny: 0.0033,
        elapsed_ms: 4209,
        model: 'mock-scripted',
      },
    });

    expect(screen.getByText('已完成')).toBeTruthy();
    expect(screen.getByText('4.2 s')).toBeTruthy();
    expect(screen.getByText('441 tokens')).toBeTruthy();
    // 历史运行数不出工具调用次数：显示破折号而不是 0 次
    expect(screen.getByText('—')).toBeTruthy();
    expect(screen.getByText('演示模型')).toBeTruthy();
  });

  it('运行中可以收起用量区（状态徽标仍然可见）', () => {
    renderPanel({ status: 'streaming', usage: makeUsage({ status: 'completed' }), toolCalls: 1 });
    const toggle = screen.getByRole('button', { name: /本次运行/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('4,210 tokens')).toBeNull();
    // 徽标在 header 上，收起后仍能看出「运行中」
    expect(screen.getByText('运行中')).toBeTruthy();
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
