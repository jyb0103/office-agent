import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { KnowledgePage } from './KnowledgePage';

describe('KnowledgePage', () => {
  it('页面标题与语料统计在位，且不再有「本机索引」入口', () => {
    render(
      <MemoryRouter>
        <KnowledgePage />
      </MemoryRouter>,
    );

    expect(screen.getByText('企业知识库')).toBeInTheDocument();
    // 本机索引整块已删除：只留一个对读者没用的文档浏览器，入口与弹窗都不该再出现。
    expect(screen.queryByRole('button', { name: '本机索引' })).not.toBeInTheDocument();
  });

  it('点击知识包可以进入详情，看到章节、资料和来源', () => {
    render(
      <MemoryRouter>
        <KnowledgePage />
      </MemoryRouter>,
    );

    fireEvent.click(
      screen.getByRole('button', { name: '查看知识包 Word 排版基础：从页面设置到定稿' }),
    );

    expect(
      screen.getByRole('dialog', { name: 'Word 排版基础：从页面设置到定稿' }),
    ).toBeInTheDocument();
    expect(screen.getByText('本包目录')).toBeInTheDocument();
    expect(screen.getByText('可下载资料')).toBeInTheDocument();
    expect(screen.getByText('参考来源')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /下载整包/ })).toBeInTheDocument();
  });

  it('选领域会把列表换成这个领域的包', () => {
    // 只选领域却不过滤，标题写着「领域 · …」而列表还是随便翻翻，点域等于没点。
    render(
      <MemoryRouter>
        <KnowledgePage />
      </MemoryRouter>,
    );

    expect(screen.getByText('随便翻翻')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /合规与法务/ }));
    expect(screen.getByText('领域 · 合规与法务')).toBeInTheDocument();
    expect(screen.getByText(/数据安全与个人信息合规/)).toBeInTheDocument();
    expect(screen.queryByText(/Word 排版基础：从页面设置到定稿/)).not.toBeInTheDocument();
  });
});
