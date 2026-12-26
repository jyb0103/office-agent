import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { skillsApi } from '../api';
import { GithubImportDialog } from './GithubImportDialog';
import type { GithubImportResult, GithubSkillItem } from '../api';

vi.mock('../api', () => ({
  skillsApi: {
    importFromGithub: vi.fn(),
  },
}));

const importFromGithub = vi.mocked(skillsApi.importFromGithub);

function makeResult(overrides: Partial<GithubSkillItem> = {}): GithubImportResult {
  return {
    repo: 'remotion-dev/skills',
    target: 'catalog',
    results: [
      {
        name: 'remotion-captions',
        title: 'Remotion 字幕',
        slug: 'remotion-captions',
        verdict: 'pass',
        passed: true,
        issues: [],
        content_chars: 8193,
        triggers: ['字幕'],
        category: '视频制作',
        source: 'remotion-dev/skills@main',
        installed: false,
        skipped: '',
        ...overrides,
      },
    ],
    imported: [],
  };
}

describe('GithubImportDialog', () => {
  beforeEach(() => {
    importFromGithub.mockReset();
  });

  it('默认填上开源仓库地址，方便直接试', () => {
    render(<GithubImportDialog onClose={() => {}} />);
    expect((screen.getByPlaceholderText('owner/repo') as HTMLInputElement).value).toBe(
      'remotion-dev/skills',
    );
  });

  it('点「检查」只审查不落盘：install 传 false', async () => {
    const user = userEvent.setup();
    importFromGithub.mockResolvedValue({
      data: makeResult(),
      traceId: 'tr_1',
    });
    render(<GithubImportDialog onClose={() => {}} />);

    await user.click(screen.getByRole('button', { name: '检查这些技能' }));

    await waitFor(() => {
      expect(importFromGithub).toHaveBeenCalled();
    });
    const call = importFromGithub.mock.calls[0];
    expect(call?.[0]).toBe('remotion-dev/skills');
    expect(call?.[1]).toEqual(expect.objectContaining({ install: false }));
  });

  it('审查结论按技能列出来，含判定与具体意见', async () => {
    const user = userEvent.setup();
    importFromGithub.mockResolvedValue({
      data: makeResult({
        verdict: 'warn',
        passed: true,
        issues: [
          { code: 'too_short', message: '正文太短（120 字符），多半是残片或占位', severity: 'warn' },
        ],
      }),
      traceId: 'tr_1',
    });
    render(<GithubImportDialog onClose={() => {}} />);

    await user.click(screen.getByRole('button', { name: '检查这些技能' }));

    expect(await screen.findByText('Remotion 字幕')).toBeTruthy();
    expect(screen.getByText('有提醒')).toBeTruthy();
    expect(screen.getByText(/正文太短/)).toBeTruthy();
  });

  it('有硬问题时不给导入', async () => {
    const user = userEvent.setup();
    importFromGithub.mockResolvedValue({
      data: makeResult({
        verdict: 'fail',
        passed: false,
        issues: [
          { code: 'dangerous_instruction', message: '要执行递归删除（rm -rf 之类）', severity: 'fail' },
        ],
      }),
      traceId: 'tr_1',
    });
    render(<GithubImportDialog onClose={() => {}} />);

    await user.click(screen.getByRole('button', { name: '检查这些技能' }));

    const importButton = await screen.findByRole('button', { name: /导入/ });
    expect((importButton as HTMLButtonElement).disabled).toBe(true);
  });

  it('拉取失败时把原因显示出来', async () => {
    const user = userEvent.setup();
    importFromGithub.mockRejectedValue(new Error('GitHub 返回 404'));
    render(<GithubImportDialog onClose={() => {}} />);

    await user.click(screen.getByRole('button', { name: '检查这些技能' }));

    expect(await screen.findByText('GitHub 返回 404')).toBeTruthy();
  });
});
