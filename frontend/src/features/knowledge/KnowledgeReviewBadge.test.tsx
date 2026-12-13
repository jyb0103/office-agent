import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import {
  KnowledgeReviewBadge,
  KnowledgeReviewSummary,
} from './KnowledgeReviewBadge';
import type { KnowledgeReviewItem } from './contracts';

const PASSED: KnowledgeReviewItem = {
  subject: '一份合格的知识包',
  pack_id: 'KB-A',
  verdict: 'pass',
  passed: true,
  issues: [],
};

const WARNED: KnowledgeReviewItem = {
  subject: '有提醒的知识包',
  pack_id: 'KB-B',
  verdict: 'warn',
  passed: true,
  issues: [{ code: 'global_first_source', message: '第一条来源是国外站点', severity: 'warn' }],
};

const FAILED: KnowledgeReviewItem = {
  subject: '没通过的知识包',
  pack_id: 'KB-C',
  verdict: 'fail',
  passed: false,
  issues: [{ code: 'no_source', message: '没有参考来源', severity: 'fail' }],
};

describe('KnowledgeReviewBadge', () => {
  it('卡片上不给通过的包挂徽标', () => {
    // 整库都过审时，卡片上一圈「已过审」只是噪声。
    const { container } = render(<KnowledgeReviewBadge review={PASSED} />);
    expect(container.textContent).toBe('');
  });

  it('详情里把通过态也说出来', () => {
    render(<KnowledgeReviewBadge review={PASSED} showPass />);
    expect(screen.getByText('已过审')).toBeInTheDocument();
  });

  it('有提醒和没通过要亮出来', () => {
    const { rerender } = render(<KnowledgeReviewBadge review={WARNED} />);
    expect(screen.getByText('有提醒')).toBeInTheDocument();
    rerender(<KnowledgeReviewBadge review={FAILED} />);
    expect(screen.getByText('未通过')).toBeInTheDocument();
  });

  it('没有审查结果时不渲染', () => {
    const { container } = render(<KnowledgeReviewBadge review={undefined} showPass />);
    expect(container.textContent).toBe('');
  });
});

describe('KnowledgeReviewSummary', () => {
  it('全部通过时说全部通过', () => {
    render(<KnowledgeReviewSummary items={[PASSED, { ...PASSED, pack_id: 'KB-D' }]} />);
    expect(screen.getByText('准入审查 · 全部通过')).toBeInTheDocument();
  });

  it('有问题时报出数量', () => {
    render(<KnowledgeReviewSummary items={[PASSED, WARNED, FAILED]} />);
    expect(screen.getByText('准入审查 · 1 项未通过')).toBeInTheDocument();
  });

  it('没有结果时不渲染', () => {
    // 后端没开就不能给一个假的「全部通过」。
    const { container } = render(<KnowledgeReviewSummary items={[]} />);
    expect(container.textContent).toBe('');
  });
});
