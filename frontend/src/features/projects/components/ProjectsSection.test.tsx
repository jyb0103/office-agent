/**
 * 左栏「项目」区：文件数、失效目录提示、点选与添加入口。
 *
 * 这一块最容易出的回归是「点一下没反应」或「目录被删掉后整栏报错」，
 * 所以测试只锁这两条主路径 + 空状态提示。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ProjectsSection } from './ProjectsSection';
import type { ProjectSummary } from '../types';

const base: ProjectSummary = {
  id: 'p1',
  name: '合同库',
  path: 'D:/合同库',
  created_at: '2026-10-20T09:00:00Z',
  pinned: false,
  file_count: 12,
  missing: false,
  modified_at: '2026-10-24T09:00:00Z',
};

function renderSection(overrides: Partial<ProjectSummary>[] = []) {
  const projects = overrides.length > 0 ? (overrides as ProjectSummary[]) : [base];
  const onSelect = vi.fn();
  const onAdd = vi.fn(async () => null);
  render(
    <ProjectsSection
      projects={projects}
      status="ready"
      error={null}
      activeId={null}
      onSelect={onSelect}
      onOpenPage={vi.fn()}
      onAdd={onAdd}
      onRemove={vi.fn(async () => true)}
      onRename={vi.fn(async () => true)}
      onReveal={vi.fn(async () => ({ opened: true, error: null }))}
      onNotice={vi.fn()}
    />,
  );
  return { onSelect, onAdd };
}

describe('ProjectsSection', () => {
  it('显示项目名与文档数，点击后选中', () => {
    const { onSelect } = renderSection();
    expect(screen.getByText('合同库')).toBeInTheDocument();
    expect(screen.getByText('12 个文档')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /合同库/ }));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: 'p1' }));
  });

  it('目录被移走时给出明确提示', () => {
    renderSection([{ ...base, missing: true, file_count: 0 }]);
    expect(screen.getByText('文件夹不在了')).toBeInTheDocument();
  });

  it('没有项目时给「添加文档文件夹」入口', () => {
    render(
      <ProjectsSection
        projects={[]}
        status="ready"
        error={null}
        activeId={null}
        onSelect={vi.fn()}
        onOpenPage={vi.fn()}
        onAdd={vi.fn(async () => null)}
        onRemove={vi.fn(async () => true)}
        onRename={vi.fn(async () => true)}
        onReveal={vi.fn(async () => ({ opened: true, error: null }))}
        onNotice={vi.fn()}
      />,
    );
    expect(screen.getByText('添加文档文件夹')).toBeInTheDocument();
  });
});
