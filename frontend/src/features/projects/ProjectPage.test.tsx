/**
 * 项目页（/projects/:projectId）：
 * - 项目不存在时只给错误卡片与重试，不再同时挂搜索框、0 / 0 个文档和「打开文件夹」按钮；
 * - 正常加载时文件计数、行内容与底部「点右上角『开始』按钮后」说明一致。
 */
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { projectsApi } from './api';
import { ProjectPage } from './ProjectPage';

vi.mock('./api', async () => {
  const actual = await vi.importActual<typeof import('./api')>('./api');
  return { ...actual, projectsApi: { ...actual.projectsApi, files: vi.fn(), reveal: vi.fn() } };
});

function renderPage(projectId = 'prj_test') {
  return render(
    <MemoryRouter initialEntries={[`/projects/${projectId}`]}>
      <Routes>
        <Route path="/projects/:projectId" element={<ProjectPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('ProjectPage', () => {
  beforeEach(() => {
    vi.mocked(projectsApi.files).mockReset();
  });

  it('项目不存在时只显示错误卡片，隐藏搜索行并禁用打开文件夹', async () => {
    vi.mocked(projectsApi.files).mockRejectedValue(new Error('项目不存在：prj_missing'));
    renderPage('prj_missing');

    expect(await screen.findByText(/项目不存在：prj_missing/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '重试' })).toBeInTheDocument();
    expect(screen.queryByLabelText('按文件名筛选')).toBeNull();
    expect(screen.queryByText(/0 \/ 0 个文档/)).toBeNull();
    expect(screen.getByRole('button', { name: '打开文件夹' })).toBeDisabled();
  });

  it('正常加载显示文档计数与底部开始按钮说明', async () => {
    vi.mocked(projectsApi.files).mockResolvedValue({
      data: {
        project: {
          id: 'prj_ok',
          name: '测试项目',
          path: 'E:\\demo',
          created_at: '2026-12-26T10:00:00+08:00',
          pinned: false,
          file_count: 1,
          missing: false,
        },
        files: [
          { name: '报告.txt', rel_path: '报告.txt', ext: 'txt', size: 70, modified_at: '2026-12-26T10:00:00+08:00' },
        ],
      },
      traceId: null,
    });
    renderPage('prj_ok');

    expect(await screen.findByText('报告.txt')).toBeInTheDocument();
    expect(screen.getByText('1 / 1 个文档')).toBeInTheDocument();
    expect(screen.getByLabelText('按文件名筛选')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '打开文件夹' })).toBeEnabled();
    expect(screen.getByText(/点右上角「开始」按钮后/)).toBeInTheDocument();
  });
});