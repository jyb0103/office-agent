import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApprovalCard } from './ApprovalCard';
import type { ApprovalItem } from '../../../shared/types/view';

const approval: ApprovalItem = {
  approval_id: 'a_1',
  run_id: 'r_1',
  tool: 'mail.send',
  risk: 'high',
  message: '即将发送邮件，请确认',
  preview: {
    to: 'me@example.com',
    subject: '本周周报（2026-W43）',
    body_preview: '领导好，本周完成主链路联调。',
    impact: '将写入 mock 发件箱，不会真实外发',
  },
  created_at: '2026-10-23T10:00:00+08:00',
  decision: null,
  submitting: false,
  error: null,
};

describe('ApprovalCard', () => {
  it('展示动作、影响范围与三个按钮', () => {
    render(<ApprovalCard approval={approval} onDecision={vi.fn()} />);

    expect(screen.getByText('需要你确认')).toBeInTheDocument();
    expect(screen.getAllByText('发送邮件').length).toBeGreaterThan(0);
    expect(screen.getByText('me@example.com')).toBeInTheDocument();
    expect(screen.getByText('将写入 mock 发件箱，不会真实外发')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /批准并继续/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /拒绝/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /查看详情/ })).toBeInTheDocument();
  });

  it('点击批准/拒绝回调对应 decision', async () => {
    const onDecision = vi.fn();
    const user = userEvent.setup();
    render(<ApprovalCard approval={approval} onDecision={onDecision} />);

    await user.click(screen.getByRole('button', { name: /批准并继续/ }));
    expect(onDecision).toHaveBeenCalledWith('a_1', 'approved');

    await user.click(screen.getByRole('button', { name: /拒绝/ }));
    expect(onDecision).toHaveBeenCalledWith('a_1', 'rejected');
  });

  it('提交中禁用按钮，已决议展示结果且不可重复提交', () => {
    const { rerender } = render(
      <ApprovalCard approval={{ ...approval, submitting: true }} onDecision={vi.fn()} />,
    );
    expect(screen.getByRole('button', { name: /批准并继续/ })).toBeDisabled();

    rerender(
      <ApprovalCard
        approval={{ ...approval, decision: 'approved', decided_at: '2026-10-23T10:01:00+08:00' }}
        onDecision={vi.fn()}
      />,
    );
    expect(screen.getByText('已批准，继续执行')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /批准并继续/ })).not.toBeInTheDocument();
  });

  it('查看详情展开完整预览参数', async () => {
    const user = userEvent.setup();
    render(<ApprovalCard approval={approval} onDecision={vi.fn()} />);

    await user.click(screen.getByRole('button', { name: /查看详情/ }));
    expect(screen.getByText('完整预览参数')).toBeInTheDocument();
  });
});
