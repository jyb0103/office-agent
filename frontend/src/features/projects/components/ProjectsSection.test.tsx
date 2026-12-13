/**
 * 左栏「项目」区：文件数、失效目录提示、点选与添加入口。
 *
 * 这一块最容易出的回归是「点一下没反应」或「目录被删掉后整栏报错」，
 * 所以测试只锁这两条主路径 + 空状态提示。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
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
  beforeEach(() => {
    window.localStorage.setItem('oa:rail-projects-open', '1');
  });

  afterEach(() => {
    window.localStorage.clear();
  });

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

/* ------------------------------------------------------------------ */
/* 折叠与高度分配（第五十五轮）                                        */
/* ------------------------------------------------------------------ */

describe('ProjectsSection 折叠', () => {
  const setHeight = (px: number) => {
    Object.defineProperty(window, 'innerHeight', { value: px, configurable: true, writable: true });
    fireEvent(window, new Event('resize'));
  };

  beforeEach(() => {
    window.localStorage.clear();
    setHeight(800);
  });

  afterEach(() => {
    window.localStorage.clear();
    setHeight(800);
  });

  it('默认固定收起；点开后最多完整露出三行，项目再多就在浮层内部滚', () => {
    const many: ProjectSummary[] = Array.from({ length: 5 }, (_, index) => ({
      ...base,
      id: `p${index}`,
      name: index === 0 ? '合同库' : `项目 ${index}`,
    }));
    renderSection(many);
    const toggle = screen.getByRole('button', { name: /^项目\d*$/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: /合同库/ })).toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: /合同库/ })).toBeInTheDocument();

    const body = document.getElementById('rail-projects-body');
    expect(body).not.toHaveAttribute('aria-hidden');
    // 第 4 个起只在列表内部滚；上限按前三行实测写进内联样式，不写死 rem。
    const scroller = screen.getByText('合同库').closest('.rail-project-scroll');
    expect(scroller).not.toBeNull();
    expect(scroller).toHaveClass('overflow-y-auto');
    expect((scroller as HTMLElement).style.maxHeight).toMatch(/px$/);
  });

  it('三个以内不出现滚动条，也不写 max-height', () => {
    renderSection(
      Array.from({ length: 3 }, (_, index) => ({
        ...base,
        id: `p${index}`,
        name: index === 0 ? '合同库' : `项目 ${index}`,
      })),
    );
    fireEvent.click(screen.getByRole('button', { name: /^项目\d*$/ }));
    const scroller = screen.getByText('合同库').closest('.rail-project-scroll') as HTMLElement;
    expect(scroller).toHaveClass('overflow-hidden');
    expect(scroller.style.maxHeight).toBe('');
  });

  it('矮窗口同样默认收起，不因窗口高度改变结构；添加入口仍在标题行', () => {
    renderSection();
    setHeight(600);

    const toggle = screen.getByRole('button', { name: /^项目\d*$/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(document.getElementById('rail-projects-body')).toHaveAttribute('aria-hidden', 'true');
    // 折叠后项目行退出无障碍树，Tab 也进不去
    expect(screen.queryByRole('button', { name: /合同库/ })).toBeNull();
    // 功能不丢：添加入口常驻标题行
    expect(screen.getByRole('button', { name: '添加项目' })).toBeVisible();
  });

  it('手动点标题行可以展开 / 收起，并记住偏好', () => {
    renderSection();
    const toggle = screen.getByRole('button', { name: /^项目\d*$/ });

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(window.localStorage.getItem('oa:rail-projects-open')).toBe('1');

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(window.localStorage.getItem('oa:rail-projects-open')).toBe('0');
  });

  it('展开后窗口变矮也保持展开，不再按高度自动收起', () => {
    renderSection();
    fireEvent.click(screen.getByRole('button', { name: /^项目\d*$/ })); // 明确表态：展开
    setHeight(560);
    expect(screen.getByRole('button', { name: /^项目\d*$/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
  });
});
