/**
 * 技能页：一个技能一张小卡片（约产物宽度）铺成网格；内置规范包是网格里的同款卡片；
 * 启用/停用是按钮而不是复选框。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
    description: '把会议记录整理成结构化周报（DOCX）',
    triggers: ['周报', '周报生成'],
    enabled: true,
    content_chars: 700,
    ...patch,
  };
}

beforeEach(() => {
  vi.mocked(skillsApi.list).mockResolvedValue({
    data: { skills: [mockSkill()], prompt_chars: 1360 },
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
  it('技能一格一卡；规范包只是列表下方一行文字入口，不占卡片位', async () => {
    renderPage();
    await screen.findByText('weekly-report');

    const grid = screen.getByTestId('skills-grid');
    expect(grid.className).toContain('auto-fill');
    // 技能本身是网格里的一格（article 直属于网格）
    expect(screen.getByText('weekly-report').closest('article')?.parentElement).toBe(grid);

    // 规范包不在网格里，也没有卡片外壳，就是一句可点开的文字
    const packsEntry = screen.getByRole('button', { name: /内置规范包/ });
    expect(grid.contains(packsEntry)).toBe(false);
    expect(packsEntry.closest('article')).toBeNull();

    // 顶部统计还在
    expect(screen.getByText(/系统提示词共 1360 字/)).toBeInTheDocument();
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
