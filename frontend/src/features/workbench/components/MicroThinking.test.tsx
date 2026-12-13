/**
 * 「思路」的显示边界：默认两条，多出来的收进一行「⋯ 还有 N 条」。
 *
 * 两种状态两种读法：运行中只看最近两条（新的顶掉旧的），跑完从头读两条。
 * 这里刻意不用虚化——糊成一条像渲染出错，省略号只说「后面还有」。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { MicroThinking } from './MicroThinking';
import type { TimelineItem } from '../state/types';

const AT = '2026-12-09T10:00:00.000Z';

type MicroItem = Extract<TimelineItem, { kind: 'thinking' }>;

function micro(id: string, content: string): MicroItem {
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

const four = [
  micro('m1', '思路一：先看素材'),
  micro('m2', '思路二：再列结构'),
  micro('m3', '思路三：决定模板'),
  micro('m4', '思路四：开始成文'),
];

describe('MicroThinking', () => {
  it('跑完默认从头露两条，剩下的收进「⋯ 还有 2 条」', () => {
    render(<MicroThinking items={four} active={false} />);

    expect(screen.getByText('思路一：先看素材')).toBeInTheDocument();
    expect(screen.getByText('思路二：再列结构')).toBeInTheDocument();
    expect(screen.queryByText('思路三：决定模板')).toBeNull();
    expect(screen.queryByText('思路四：开始成文')).toBeNull();
    expect(screen.getByTestId('micro-thought-more')).toHaveTextContent('还有 2 条');

    fireEvent.click(screen.getByTestId('micro-thought-more'));
    expect(screen.getByText('思路三：决定模板')).toBeInTheDocument();
    expect(screen.getByText('思路四：开始成文')).toBeInTheDocument();
    expect(screen.queryByTestId('micro-thought-more')).toBeNull();
  });

  it('运行中只留最近两条：新的顶掉旧的', () => {
    render(<MicroThinking items={four} active />);

    expect(screen.queryByText('思路一：先看素材')).toBeNull();
    expect(screen.queryByText('思路二：再列结构')).toBeNull();
    expect(screen.getByText('思路三：决定模板')).toBeInTheDocument();
    expect(screen.getByText('思路四：开始成文')).toBeInTheDocument();
  });

  it('展开入口只剩「⋯ 还有 N 条」一个', () => {
    render(<MicroThinking items={four} active={false} />);
    // 标题右侧不再有「展开全部 4 条」：它和下面的省略号做的是同一件事
    expect(screen.queryByRole('button', { name: /展开全部/ })).toBeNull();
    fireEvent.click(screen.getByTestId('micro-thought-more'));
    expect(screen.getByText('思路四：开始成文')).toBeInTheDocument();
    // 展开了还能收回两条
    fireEvent.click(screen.getByTestId('micro-thought-collapse'));
    expect(screen.queryByText('思路四：开始成文')).toBeNull();
  });

  it('两条以内不出现展开入口', () => {
    render(
      <MicroThinking
        items={[micro('m1', '只说一句'), micro('m2', '再说一句')]}
        active={false}
      />,
    );
    expect(screen.queryByRole('button', { name: /展开全部/ })).toBeNull();
    expect(screen.queryByTestId('micro-thought-more')).toBeNull();
  });

  it('每条思路下面挂它真正做的动作', () => {
    render(
      <MicroThinking
        items={[micro('m1', '先看素材'), micro('m2', '再查两个外部案例')]}
        active={false}
        actions={{ m1: ['读取正文'], m2: ['搜索网页 · 3 个来源'] }}
      />,
    );
    expect(screen.getByText('读取正文')).toBeInTheDocument();
    expect(screen.getByText('搜索网页 · 3 个来源')).toBeInTheDocument();
  });
});