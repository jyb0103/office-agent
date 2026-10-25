/**
 * 技能页：技能与内置规范包装在同一个框里；启用/停用是按钮而不是复选框。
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
  it('技能与内置规范包装在同一个框里（不再单独拎一节）', async () => {
    renderPage();
    const packs = await screen.findByText('内置规范包');
    const installed = screen.getByText('已安装技能');

    expect(installed.closest('section')).toBe(packs.closest('section'));
    // 顶部说明与「系统提示词共 X 字」都还在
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
