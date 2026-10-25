import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ApprovalCard } from './ApprovalCard';
import type { ApprovalItem } from '../../../shared/types/view';

const approval: ApprovalItem = {
  approval_id: 'a_1',
  run_id: 'r_1',
  tool: 'doc.generate_report',
  risk: 'high',
  message: '即将生成报告文件，请确认',
  preview: {
    title: '本周周报',
    format: 'PDF',
    to: 'me@example.com',
    subject: '本周周报（2026-W43）',
    body_preview: '领导好，本周完成主链路联调。',
    impact: '将生成文件并写入产物目录',
  },
  created_at: '2026-10-23T10:00:00+08:00',
  decision: null,
  submitting: false,
  error: null,
};

describe('ApprovalCard', () => {
  it('只标出生成的文档类型，其余细节默认收起', () => {
    render(<ApprovalCard approval={approval} onDecision={vi.fn()} />);

    expect(screen.getByText('需要你确认')).toBeInTheDocument();
    expect(screen.getByText('生成文档')).toBeInTheDocument();
    // 生成的类型（PDF）直接标在标题旁，不再显示「动作 / 标题 / 格式 / 影响范围」四行表
    expect(screen.getByText('PDF')).toBeInTheDocument();

    expect(screen.queryByText('me@example.com')).toBeNull();
    expect(screen.queryByText('将生成文件并写入产物目录')).toBeNull();
    expect(screen.queryByText('本周周报')).toBeNull();
    // 技术编号只在详情里出现
    expect(screen.queryByText('doc.generate_report')).toBeNull();

    expect(screen.getByRole('button', { name: /批准并继续/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /拒绝/ })).toBeInTheDocument();
  });

  it('查看详情展开标题、影响范围与技术编号', async () => {
    const user = userEvent.setup();
    render(<ApprovalCard approval={approval} onDecision={vi.fn()} />);

    await user.click(screen.getByRole('button', { name: /查看详情/ }));

    expect(screen.getByText('本周周报')).toBeInTheDocument();
    expect(screen.getByText('将生成文件并写入产物目录')).toBeInTheDocument();
    expect(screen.getByText('me@example.com')).toBeInTheDocument();
    expect(screen.getByText('doc.generate_report')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /查看详情/ }));
    expect(screen.queryByText('me@example.com')).toBeNull();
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
});
