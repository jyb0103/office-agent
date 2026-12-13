/**
 * 「思路」条数超过阈值时只露最近 2 条，其余收进「展开全部」。
 *
 * 这里不按像素裁切：裁到半行会让人以为内容丢了；按条数折叠更像一个真正的
 * 下拉入口，展开后所有句子都还在。阈值从 3 收到 2 是思路区瘦身的一部分：
 * 完整步骤在「执行明细」里，主对话只留最近两句旁白。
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

describe('MicroThinking', () => {
  it('超过 2 条只露最近 2 条，展开全部后都在', () => {
    render(
      <MicroThinking
        items={[
          micro('m1', '思路一：先看素材'),
          micro('m2', '思路二：再列结构'),
          micro('m3', '思路三：决定模板'),
          micro('m4', '思路四：开始成文'),
        ]}
        active={false}
      />,
    );

    expect(screen.queryByText('思路一：先看素材')).toBeNull();
    expect(screen.queryByText('思路二：再列结构')).toBeNull();
    expect(screen.getByText('思路三：决定模板')).toBeInTheDocument();
    expect(screen.getByText('思路四：开始成文')).toBeInTheDocument();

    const toggle = screen.getByRole('button', { name: '展开全部 4 条' });
    fireEvent.click(toggle);
    expect(screen.getByText('思路一：先看素材')).toBeInTheDocument();
    expect(screen.getByText('思路二：再列结构')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '收起' })).toBeInTheDocument();
  });

  it('2 条以内不出现多余的下拉按钮', () => {
    render(
      <MicroThinking
        items={[micro('m1', '只说一句'), micro('m2', '再说一句')]}
        active={false}
      />,
    );
    expect(screen.queryByRole('button', { name: /展开全部/ })).toBeNull();
  });
});
