/**
 * 左栏「最近会话」的交互约束：
 * 1. Ctrl+D 直接删（菜单里标了快捷键，按了就该立刻生效，不再插一道「删除？✓✕」）；
 * 2. 鼠标走 ⋮ →「删除」仍要确认（防误点）；
 * 3. ⋮ 菜单渲染到 body，不被列表容器裁切。
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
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
    onTemplate: vi.fn(),
    onRename: vi.fn(),
    onTogglePin: vi.fn(),
    onDelete: vi.fn(),
    onPage: vi.fn(),
    onBulkDelete: vi.fn().mockResolvedValue(true),
    onLoadAllIds: vi.fn().mockResolvedValue(['t1']),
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

describe('最近会话：批量清理', () => {
  const many = [
    session(),
    session({ thread_id: 't2', title: '第二份材料' }),
    session({ thread_id: 't3', title: '第三份材料' }),
  ];

  it('点「批量清理会话」进选择模式：整行变复选框，点行不切会话', () => {
    const { props } = renderList({ sessions: many, total: many.length });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));

    const boxes = screen.getAllByRole('checkbox');
    expect(boxes).toHaveLength(3);
    expect(boxes.every((box) => box.getAttribute('aria-checked') === 'false')).toBe(true);

    const firstBox = boxes.at(0);
    if (!firstBox) throw new Error('没有渲染出会话复选框');
    fireEvent.click(firstBox);
    expect(firstBox.getAttribute('aria-checked')).toBe('true');
    // 选择模式下点行是「勾选」，不能顺手把会话切走
    expect(props.onSelect).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /删除选中（1）/ })).toBeInTheDocument();
  });

  it('全选本页 → 第一次点只进确认态，第二次才真删，成功后退出选择模式', async () => {
    const onBulkDelete = vi.fn().mockResolvedValue(true);
    renderList({ sessions: many, total: many.length, onBulkDelete });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    fireEvent.click(screen.getByRole('button', { name: '全选本页' }));
    expect(screen.getByRole('button', { name: /删除选中（3）/ })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /删除选中（3）/ }));
    expect(onBulkDelete).not.toHaveBeenCalled();

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /确认删除 3 个/ }));
    });
    expect(onBulkDelete).toHaveBeenCalledWith(['t1', 't2', 't3']);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: '批量清理会话' })).toBeInTheDocument(),
    );
  });

  it('「选中全部 N 个」走跨页取 ID：分页只有一页 3 条也能选中全部 26 条', async () => {
    const onLoadAllIds = vi.fn().mockResolvedValue(['t1', 't2', 't3', 't9', 't10']);
    const onBulkDelete = vi.fn().mockResolvedValue(true);
    renderList({ sessions: many, total: 26, onLoadAllIds, onBulkDelete });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /选中全部 26 个/ }));
    });

    expect(onLoadAllIds).toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /删除选中（5）/ }));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /确认删除 5 个/ }));
    });
    expect(onBulkDelete).toHaveBeenCalledWith(['t1', 't2', 't3', 't9', 't10']);
  });

  it('没勾任何会话时删除按钮不可用；Esc 退出选择模式', () => {
    renderList({ sessions: many, total: many.length });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    expect(screen.getByRole('button', { name: /删除选中（0）/ })).toBeDisabled();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0);
  });
});

describe('模板：删除与恢复', () => {
  const HIDDEN_KEY = 'office-agent.hidden-templates.v1';

  function reset() {
    window.localStorage.removeItem(HIDDEN_KEY);
    window.localStorage.removeItem('office-agent.user-templates.v1');
  }

  it('内置模板走两步确认：点垃圾桶先问，确认后才消失', () => {
    reset();
    renderList();

    expect(screen.getByText('周报')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '删除模板「周报」' }));
    // 先出 ✓ / ✕，不直接删
    expect(screen.getByRole('button', { name: '确认删除模板「周报」' })).toBeTruthy();
    expect(screen.getByText('周报')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: '确认删除模板「周报」' }));
    expect(screen.queryByText('周报')).toBeNull();
    // 记进本地：下次打开还是删掉的状态
    expect(window.localStorage.getItem(HIDDEN_KEY)).toContain('weekly');
    reset();
  });

  it('模板删光了不是死路：空态里给「恢复默认模板」入口', () => {
    reset();
    // 三个内置全藏起来 = 列表一条不剩
    window.localStorage.setItem(HIDDEN_KEY, JSON.stringify(['weekly', 'minutes', 'summary']));
    renderList();

    expect(screen.queryByText('周报')).toBeNull();
    expect(screen.getByText('模板都删掉了')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /恢复默认模板（3）/ }));
    expect(screen.getByText('周报')).toBeTruthy();
    reset();
  });

  it('批量删除：进多选、勾两条、两步确认后一起消失', () => {
    reset();
    renderList();

    // 平时标题行只有一个「批量管理模板」入口，不摆「恢复默认」那种常驻按钮
    fireEvent.click(screen.getByRole('button', { name: '批量管理模板' }));
    expect(screen.getByText('已选')).toBeTruthy();
    // 删除按钮在没勾选时是禁用的
    expect(screen.getByRole('button', { name: '删除选中模板' })).toBeDisabled();

    fireEvent.click(screen.getByRole('checkbox', { name: '选择模板「周报」' }));
    fireEvent.click(screen.getByRole('checkbox', { name: '选择模板「会议纪要」' }));
    // 点行只是勾选，不能顺手把提示词填进输入框
    expect(window.localStorage.getItem(HIDDEN_KEY)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: '删除选中模板' }));
    // 先问一句，别一键删干净
    expect(screen.getByText('会议纪要')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '确认删除选中的 2 个模板' }));

    expect(screen.queryByText('周报')).toBeNull();
    expect(screen.queryByText('会议纪要')).toBeNull();
    expect(screen.getByText('文件摘要')).toBeTruthy();
    expect(JSON.parse(window.localStorage.getItem(HIDDEN_KEY) ?? '[]')).toEqual([
      'weekly',
      'minutes',
    ]);
    // 删完自动退出多选
    expect(screen.queryByText('已选')).toBeNull();
    reset();
  });

  it('批量删除：全选按钮一把勾上，再点一次全取消', () => {
    reset();
    renderList();

    fireEvent.click(screen.getByRole('button', { name: '批量管理模板' }));
    fireEvent.click(screen.getByRole('button', { name: '全选模板' }));
    expect(screen.getAllByRole('checkbox')).toHaveLength(3);
    expect(
      screen.getAllByRole('checkbox').every((box) => box.getAttribute('aria-checked') === 'true'),
    ).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: '全选模板' }));
    expect(
      screen.getAllByRole('checkbox').every((box) => box.getAttribute('aria-checked') === 'false'),
    ).toBe(true);
    reset();
  });

  it('批量删除同时清掉内置与个人模板，两种来源都进对地方', () => {
    reset();
    window.localStorage.setItem(
      'office-agent.user-templates.v1',
      JSON.stringify([{ id: 'utpl_1', label: '我的模板', prompt: '按我的格式写', created_at: '' }]),
    );
    renderList();

    fireEvent.click(screen.getByRole('button', { name: '批量管理模板' }));
    fireEvent.click(screen.getByRole('checkbox', { name: '选择模板「周报」' }));
    fireEvent.click(screen.getByRole('checkbox', { name: '选择模板「我的模板」' }));
    fireEvent.click(screen.getByRole('button', { name: '删除选中模板' }));
    fireEvent.click(screen.getByRole('button', { name: '确认删除选中的 2 个模板' }));

    expect(screen.queryByText('周报')).toBeNull();
    expect(screen.queryByText('我的模板')).toBeNull();
    // 内置进隐藏名单
    expect(window.localStorage.getItem(HIDDEN_KEY)).toContain('weekly');
    // 个人模板直接从存储里消失
    expect(window.localStorage.getItem('office-agent.user-templates.v1')).not.toContain('我的模板');
    reset();
  });

  it('个人模板删除后不再出现在列表里', () => {
    reset();
    window.localStorage.setItem(
      'office-agent.user-templates.v1',
      JSON.stringify([{ id: 'utpl_1', label: '我的模板', prompt: '按我的格式写', created_at: '' }]),
    );
    renderList();

    expect(screen.getByText('我的模板')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '删除模板「我的模板」' }));
    fireEvent.click(screen.getByRole('button', { name: '确认删除模板「我的模板」' }));
    expect(screen.queryByText('我的模板')).toBeNull();
    reset();
  });
});
