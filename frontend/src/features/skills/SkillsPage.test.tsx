/**
 * 技能页：技能商店形态——分类筛选 + 精选位 + 已添加 + 技能库。
 * 关键约束：技能库里的技能没添加前不占提示词；添加/启用/停用都是按钮，不是复选框。
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { promptPacksApi, skillsApi } from './api';
import { SkillsPage } from './SkillsPage';

vi.mock('./api', async () => {
  const actual = await vi.importActual<typeof import('./api')>('./api');
  return {
    ...actual,
    skillsApi: {
      list: vi.fn(),
      catalog: vi.fn(),
      install: vi.fn(),
      setEnabled: vi.fn(),
      deleteSkill: vi.fn(),
      importSkill: vi.fn(),
    },
    promptPacksApi: { list: vi.fn() },
  };
});

function mockSkill(patch: Record<string, unknown> = {}) {
  return {
    name: 'weekly-report',
    title: '周报写作',
    description: '把会议记录整理成结构化周报（DOCX）',
    triggers: ['周报', '周报生成'],
    enabled: true,
    category: '办公文档',
    icon: 'doc',
    badge: '',
    content_chars: 700,
    ...patch,
  };
}

function mockCatalog(patch: Record<string, unknown> = {}) {
  return {
    name: 'meeting-minutes',
    slug: 'meeting-minutes',
    title: '会议纪要',
    description: '把速记压成决议与待办',
    triggers: ['纪要', '会议记录'],
    category: '会议协作',
    icon: 'minutes',
    badge: '必备精选',
    content_chars: 640,
    installed: false,
    ...patch,
  };
}

beforeEach(() => {
  vi.mocked(skillsApi.list).mockResolvedValue({
    data: { skills: [mockSkill()], prompt_chars: 1360 },
    traceId: null,
  });
  vi.mocked(skillsApi.catalog).mockResolvedValue({
    data: {
      skills: [
        mockCatalog(),
        mockCatalog({
          name: 'data-brief',
          slug: 'data-brief',
          title: '数据速览',
          description: '表格读成一页要点',
          triggers: ['汇总', '指标'],
          category: '表格数据',
          icon: 'sheet',
          badge: '新功能推荐',
        }),
        mockCatalog({
          name: 'doc-qc',
          slug: 'doc-qc',
          title: '文档质检',
          description: '成稿前自查',
          triggers: ['校对', '审稿'],
          category: '文件处理',
          icon: 'shield',
          badge: '',
        }),
      ],
      categories: ['会议协作', '表格数据', '文件处理'],
    },
    traceId: null,
  });
  vi.mocked(skillsApi.install).mockResolvedValue({
    data: { name: '会议纪要', slug: 'meeting-minutes', skill: mockSkill() },
    traceId: null,
  });
  vi.mocked(skillsApi.setEnabled).mockResolvedValue({
    data: { name: 'weekly-report', enabled: false, prompt_chars: 660 },
    traceId: null,
  });
  vi.mocked(promptPacksApi.list).mockResolvedValue({
    data: [{ id: 'docx-layout', title: '文档排版规范', keywords: ['排版'], chars: 520 }],
    traceId: null,
  });
});

function renderPage() {
  return render(
    <MemoryRouter>
      <SkillsPage />
    </MemoryRouter>,
  );
}

describe('SkillsPage', () => {
  it('已添加与技能库分成两片网格；规范包只是一行文字，不占卡片位', async () => {
    renderPage();
    await screen.findByText('weekly-report');

    const installed = screen.getByTestId('skills-grid');
    const catalog = await screen.findByTestId('skills-catalog');
    expect(installed.className).toContain('auto-fill');
    expect(catalog.className).toContain('auto-fill');
    // 已添加里只有已安装的那个，技能库里的技能不混进来
    expect(within(installed).getByText('周报写作')).toBeInTheDocument();
    expect(within(installed).queryByText('会议纪要')).toBeNull();
    expect(within(catalog).getByText('会议纪要')).toBeInTheDocument();

    const packsEntry = screen.getByRole('button', { name: /内置规范包/ });
    expect(installed.contains(packsEntry)).toBe(false);
    expect(packsEntry.closest('article')).toBeNull();
    expect(screen.getByText(/系统提示词共 1360 字/)).toBeInTheDocument();
  });

  it('技能库里点「添加」走安装接口', async () => {
    renderPage();
    const catalog = await screen.findByTestId('skills-catalog');
    const card = within(catalog).getByText('会议纪要').closest('article');
    expect(card).not.toBeNull();

    fireEvent.click(within(card as HTMLElement).getByRole('button', { name: '添加' }));
    await waitFor(() => expect(skillsApi.install).toHaveBeenCalledWith('meeting-minutes'));
  });

  it('分类筛选只留下对应类别的技能', async () => {
    renderPage();
    await screen.findByText('weekly-report');

    fireEvent.click(screen.getByRole('button', { name: '表格数据' }));
    const catalog = screen.getByTestId('skills-catalog');
    expect(within(catalog).getByText('数据速览')).toBeInTheDocument();
    expect(within(catalog).queryByText('会议纪要')).toBeNull();
    // 已添加里没有表格类技能，给一句空态而不是空白
    expect(screen.getByText('没有匹配的已添加技能')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '全部' }));
    expect(within(catalog).getByText('会议纪要')).toBeInTheDocument();
  });

  it('搜索按名称/描述/触发词过滤', async () => {
    renderPage();
    await screen.findByText('weekly-report');
    const search = screen.getByLabelText('搜索技能');

    // 触发词也参与匹配：文档质检的名字/描述里没有「校对」
    fireEvent.change(search, { target: { value: '校对' } });
    const catalog = screen.getByTestId('skills-catalog');
    expect(within(catalog).getByText('文档质检')).toBeInTheDocument();
    expect(within(catalog).queryByText('会议纪要')).toBeNull();

    fireEvent.change(search, { target: { value: '表格' } });
    expect(within(catalog).getByText('数据速览')).toBeInTheDocument();
    expect(within(catalog).queryByText('文档质检')).toBeNull();
  });

  it('精选位只在没筛选时出现，带角标文案', async () => {
    renderPage();
    const featured = await screen.findByTestId('skills-featured');
    expect(within(featured).getByText('必备精选')).toBeInTheDocument();
    expect(within(featured).getByText('新功能推荐')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '文件处理' }));
    expect(screen.queryByTestId('skills-featured')).toBeNull();
  });

  it('启用/停用是按钮：已启用的技能给「停用」，点了就停用', async () => {
    renderPage();
    const button = await screen.findByRole('button', { name: '停用' });
    expect(button).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(button);
    await waitFor(() => expect(skillsApi.setEnabled).toHaveBeenCalledWith('weekly-report', false));
  });

  it('停用后的技能给「启用」按钮', async () => {
    vi.mocked(skillsApi.list).mockResolvedValue({
      data: { skills: [mockSkill({ enabled: false })], prompt_chars: 660 },
      traceId: null,
    });
    renderPage();

    const button = await screen.findByRole('button', { name: '启用' });
    expect(button).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(button);
    await waitFor(() => expect(skillsApi.setEnabled).toHaveBeenCalledWith('weekly-report', true));
  });

  it('规范包默认折叠，点开才列出来', async () => {
    renderPage();
    const toggle = await screen.findByRole('button', { name: /内置规范包/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('文档排版规范')).toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('文档排版规范')).toBeInTheDocument();
  });
});
