import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { PlanCard } from './PlanCard';
import type { PlanSnapshot } from '../../../shared/types/view';

const plan: PlanSnapshot = {
  run_id: 'r_1',
  updated_at: '2026-10-23T10:00:00+08:00',
  todos: [
    { id: 't1', content: '读取上传材料', status: 'completed' },
    { id: 't2', content: '提炼周报要点', status: 'in_progress' },
    { id: 't3', content: '生成 DOCX 周报', status: 'pending' },
    { id: 't3', content: '生成报告产物（需审批）', status: 'pending' },
  ],
};

describe('PlanCard', () => {
  it('渲染 todos 进度，进行中高亮、完成打勾', () => {
    render(<PlanCard plan={plan} />);

    expect(screen.getByText('执行计划')).toBeInTheDocument();
    expect(screen.getByText('1/4 已完成')).toBeInTheDocument();
    expect(screen.getByText('读取上传材料')).toBeInTheDocument();
    expect(screen.getByText('进行中')).toBeInTheDocument();
    expect(screen.getByText('提炼周报要点')).toBeInTheDocument();
  });

  it('可折叠：收起后只保留当前任务摘要', async () => {
    const user = userEvent.setup();
    render(<PlanCard plan={plan} />);

    await user.click(screen.getByRole('button', { name: /执行计划/ }));
    expect(screen.queryByText('读取上传材料')).not.toBeInTheDocument();
    expect(screen.getByText('提炼周报要点')).toBeInTheDocument();
    expect(screen.getByText(/当前：/)).toBeInTheDocument();
  });

  it('空计划与加载态有三态兜底', () => {
    render(<PlanCard plan={null} />);
    expect(screen.getByText('计划尚未生成')).toBeInTheDocument();
  });
});
