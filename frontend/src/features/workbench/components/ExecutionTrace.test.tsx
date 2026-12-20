/**
 * 运行中与完成态的默认姿态。
 *
 * 两条约定，别再改回去（R80 用户明确要求）：
 * - 运行中：默认折叠成一行（「执行中 + 计时」），不把过程铺满主对话、不挤占输入框；
 *   用户想看点开即可看到计划、思路、明细、深度思考入口。
 * - 跑完：收成「已完成 + 计时」，点开才看细节——历史会话不该被过程挤满。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ExecutionTrace } from './ExecutionTrace';
import type { TimelineItem } from '../state/types';

const AT = '2026-12-15T10:00:00.000Z';

type ThinkingItem = Extract<TimelineItem, { kind: 'thinking' }>;

function micro(id: string, content: string): ThinkingItem {
  return {
    kind: 'thinking',
    id,
    thinking: {
      id,
      content,
      streaming: false,
      collapsed: false,
      kind: 'micro',
      started_at: AT,
      ended_at: AT,
      created_at: AT,
    },
  };
}

function reasoning(id: string, content: string): ThinkingItem {
  return {
    kind: 'thinking',
    id,
    thinking: {
      id,
      content,
      streaming: false,
      collapsed: false,
      kind: 'reasoning',
      started_at: AT,
      ended_at: AT,
      created_at: AT,
    },
  };
}

const micros = [micro('m1', '先看官网首页有没有当天条目。'), micro('m2', '日期对不上就退回栏目页核对。')];
const items = [reasoning('r1', '先把入口定下来，再看日期能不能追到具体一天。'), ...micros];

describe('ExecutionTrace 默认姿态', () => {
  it('运行中默认折叠成一行，点开才看思路', () => {
    render(<ExecutionTrace items={items} micros={micros} phase="running" />);

    // 默认折叠：思路区不直接铺开，按钮标题是「展开执行过程」
    expect(screen.queryByRole('region', { name: '思路' })).toBeNull();
    const toggle = screen.getByTitle('展开执行过程');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(toggle);

    const thought = screen.getByRole('region', { name: '思路' });
    expect(thought).toHaveTextContent('先看官网首页有没有当天条目。');
    // 深度思考仍然是「入口」，点开才看正文。
    expect(screen.queryByRole('region', { name: '深度思考原文' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /展开深度思考/ }));
    expect(screen.getByRole('region', { name: '深度思考原文' })).toHaveTextContent(
      '先把入口定下来',
    );
  });

  it('跑完默认收成一行，点开才看过程', () => {
    render(<ExecutionTrace items={items} micros={micros} phase="done" />);

    expect(screen.queryByRole('region', { name: '思路' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    expect(screen.getByRole('region', { name: '思路' })).toHaveTextContent(
      '先看官网首页有没有当天条目。',
    );
  });

  it('跑完执行明细折叠，点开才铺工具行', () => {
    const details = [
      { key: 'd1', kind: 'tool' as const, toolName: 'web.search', node: <span>检索资料 · 6 条</span> },
      { key: 'd2', kind: 'tool' as const, toolName: 'web.fetch', node: <span>读取网页 · 2 篇</span> },
    ];
    render(<ExecutionTrace items={items} details={details} micros={micros} phase="done" />);

    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    // 跑完只剩「执行明细 · 2 次」这一行，工具行不能自己铺出来。
    expect(screen.getByText('执行明细')).toBeInTheDocument();
    expect(screen.queryByText('检索资料 · 6 条')).toBeNull();

    fireEvent.click(screen.getByText('执行明细'));
    expect(screen.getByText('检索资料 · 6 条')).toBeInTheDocument();
    expect(screen.getByText('读取网页 · 2 篇')).toBeInTheDocument();
  });

  it('只看主要步骤档：跑完明细与深度思考入口都还在', () => {
    render(<ExecutionTrace items={items} micros={micros} phase="done" />);

    fireEvent.click(screen.getByRole('button', { name: /已完成/ }));
    expect(screen.getByRole('region', { name: '思路' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /展开深度思考/ })).toBeInTheDocument();
  });
});