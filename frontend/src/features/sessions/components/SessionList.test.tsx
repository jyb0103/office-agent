/**
 * 左栏「最近会话」的交互约束：
 * 1. Ctrl+D 直接删（菜单里标了快捷键，按了就该立刻生效，不再插一道「删除？✓✕」）；
 * 2. 鼠标走 ⋮ →「删除」仍要确认（防误点）；
 * 3. ⋮ 菜单渲染到 body，不被列表容器裁切。
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { SessionList } from './SessionList';
import type { SessionListProps } from './SessionList';
import type { ThreadSummary } from '../../../shared/types/api';

function session(patch: Partial<ThreadSummary> = {}): ThreadSummary {
  return {
    thread_id: 't1',
    title: '把这份材料整理成 600 字周报',
    created_at: '2026-10-25T08:00:00Z',
    updated_at: '2026-10-25T09:00:00Z',
    message_count: 3,
    artifact_count: 2,
    pinned: false,
    ...patch,
  };
}

function renderList(patch: Partial<SessionListProps> = {}) {
  const props: SessionListProps = {
    sessions: [session()],
    sessionsStatus: 'ready',
    sessionsError: null,
    activeThreadId: 't1',
    total: 1,
    page: 1,
    pageSize: 20,
    onNew: vi.fn(),
    onSelect: vi.fn(),
    onRetry: vi.fn(),
    onRename: vi.fn(),
    onTogglePin: vi.fn(),
    onDelete: vi.fn(),
    onPage: vi.fn(),
    ...patch,
  };
  const view = render(
    <MemoryRouter>
      <SessionList {...props} />
    </MemoryRouter>,
  );
  return { props, ...view };
}

describe('最近会话：快捷键与菜单', () => {
  it('Ctrl+D 直接删除，不再弹确认条', () => {
    const { props } = renderList();

    fireEvent.keyDown(window, { key: 'd', ctrlKey: true });

    expect(props.onDelete).toHaveBeenCalledWith('t1');
    expect(props.onDelete).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button', { name: '确认删除会话' })).toBeNull();
  });

  it('鼠标走菜单「删除」仍要确认一次（确认态只有 ✓ / ✕ 两个图标）', () => {
    const { props } = renderList();

    fireEvent.click(screen.getByRole('button', { name: '更多操作' }));
    fireEvent.click(screen.getByRole('menuitem', { name: /删除/ }));

    expect(props.onDelete).not.toHaveBeenCalled();
    // 不再有「删除？」红字：确认含义交给图标的 tooltip
    expect(screen.queryByText('删除？')).toBeNull();
    expect(screen.getByRole('button', { name: '确认删除会话' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '取消删除' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '确认删除会话' }));
    expect(props.onDelete).toHaveBeenCalledWith('t1');
  });

  it('⋮ 菜单挂在 body 上，不被列表容器裁掉', () => {
    renderList();

    fireEvent.click(screen.getByRole('button', { name: '更多操作' }));
    const menu = screen.getByRole('menu', { name: '会话操作' });

    expect(menu.parentElement).toBe(document.body);
    expect(menu.className).toContain('fixed');
    // 四个动作都要在，缺一个就是又被裁了
    expect(screen.getByRole('menuitem', { name: /置顶/ })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: /重命名/ })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: /复制标题/ })).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: /删除/ })).toBeInTheDocument();
  });

  it('焦点在输入框里时不抢 Ctrl+D', () => {
    const { props } = renderList();
    const input = document.createElement('input');
    document.body.appendChild(input);
    input.focus();

    fireEvent.keyDown(input, { key: 'd', ctrlKey: true });

    expect(props.onDelete).not.toHaveBeenCalled();
    input.remove();
  });
});
