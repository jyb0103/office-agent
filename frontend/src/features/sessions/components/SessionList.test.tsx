/**
 * 左栏「最近会话」的交互约束：
 * 1. Ctrl+D 直接删（菜单里标了快捷键，按了就该立刻生效，不再插一道「删除？✓✕」）；
 * 2. 鼠标走 ⋮ →「删除」仍要确认（防误点）；
 * 3. ⋮ 菜单渲染到 body，不被列表容器裁切。
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { accountApi } from '../api/account';
import { SessionList } from './SessionList';
import type { SessionListProps } from './SessionList';
import type { ThreadSummary } from '../../../shared/types/api';

const PROFILE = {
  displayName: '敬一博',
  initial: '敬',
  workspace: '本地工作区',
  plan: '本地体验版',
  version: 'V0.3.0',
  authMode: 'local',
  signedIn: true,
  editable: true,
  nameMaxChars: 24,
};

vi.mock('../api/account', () => ({
  accountApi: {
    me: vi.fn(),
    rename: vi.fn(),
    logout: vi.fn(),
  },
}));

vi.mocked(accountApi.me).mockResolvedValue({ data: PROFILE, traceId: null });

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
    collapsed: false,
    onToggleCollapsed: vi.fn(),
    onNew: vi.fn(),
    onSelect: vi.fn(),
    onRetry: vi.fn(),
    onRename: vi.fn(),
    onTogglePin: vi.fn(),
    onDelete: vi.fn(),
    onBulkDelete: vi.fn().mockResolvedValue(true),
    onReorder: vi.fn(),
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

  it('选择模式顶部提供全选入口，Shift 点击可一次连选一段会话', () => {
    renderList({ sessions: many, total: many.length });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    expect(screen.getByTestId('bulk-select-bar')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '全选 3 条' })).toBeInTheDocument();

    const boxes = screen.getAllByRole('checkbox');
    const firstBox = boxes[0];
    const thirdBox = boxes[2];
    if (!firstBox || !thirdBox) throw new Error('批量选择测试需要 3 个会话复选框');
    fireEvent.click(firstBox);
    fireEvent.click(thirdBox, { shiftKey: true });
    expect(screen.getByRole('button', { name: '删除选中（3）' })).toBeInTheDocument();
    expect(boxes.every((box) => box.getAttribute('aria-checked') === 'true')).toBe(true);

    // 再点一次最后一个已选项，只取消该行
    fireEvent.click(thirdBox);
    expect(screen.getByRole('button', { name: '删除选中（2）' })).toBeInTheDocument();
  });

  it('全选 → 第一次点只进确认态，第二次才真删，成功后退出选择模式', async () => {
    const onBulkDelete = vi.fn().mockResolvedValue(true);
    renderList({ sessions: many, total: many.length, onBulkDelete });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    fireEvent.click(screen.getByRole('button', { name: '全选' }));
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

  it('全选覆盖一次加载的全部会话，不再走跨页取 ID', async () => {
    const onBulkDelete = vi.fn().mockResolvedValue(true);
    const all = [
      ...many,
      session({ thread_id: 't9', title: '第四份材料' }),
      session({ thread_id: 't10', title: '第五份材料' }),
    ];
    renderList({ sessions: all, total: all.length, onBulkDelete });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: '全选' }));
    });

    expect(screen.getByRole('button', { name: /删除选中（5）/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /删除选中（5）/ }));
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /确认删除 5 个/ }));
    });
    expect(onBulkDelete).toHaveBeenCalledWith(['t1', 't2', 't3', 't9', 't10']);
  });

  it('会话列表不再渲染上一页/下一页分页条', () => {
    renderList({ sessions: many, total: many.length });

    expect(screen.queryByRole('button', { name: '上一页' })).toBeNull();
    expect(screen.queryByRole('button', { name: '下一页' })).toBeNull();
    expect(screen.queryByText(/第 \d+\/\d+ 页/)).toBeNull();
  });

  it('没勾任何会话时不显示删除按钮，勾选后才出现；Esc 退出选择模式', () => {
    renderList({ sessions: many, total: many.length });

    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    expect(screen.queryByRole('button', { name: /删除选中/ })).toBeNull();
    expect(screen.getByText('勾选会话后可批量删除')).toBeInTheDocument();

    const firstBox = screen.getAllByRole('checkbox')[0];
    if (!firstBox) throw new Error('批量选择测试需要至少 1 个会话复选框');
    fireEvent.click(firstBox);
    expect(screen.getByRole('button', { name: '删除选中（1）' })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0);
    expect(screen.queryByRole('button', { name: /删除选中/ })).toBeNull();
  });
});

/* 模板区已整体下线（改由输入框的空状态/技能入口承担），相关用例随之移除。 */

/* ------------------------------------------------------------------ */
/* 高度分配（R35）：768/960/1080 三组视口，导航与会话区按高度插值      */
/* ------------------------------------------------------------------ */

describe('左栏高度分配', () => {
  it('把视口高度换算成 CSS 变量：jsdom 默认 768 → 导航 371 / 会话 285', () => {
    renderList();

    const navigation = screen.getByTestId('rail-navigation');
    const aside = navigation.closest('aside') as HTMLElement;

    expect(aside).toHaveClass('rail-shell');
    expect(aside.style.getPropertyValue('--rail-nav-h')).toBe('371px');
    expect(aside.style.getPropertyValue('--rail-session-h')).toBe('285px');
    expect(navigation.style.height).toBe('var(--rail-nav-h)');
    expect(navigation.style.flexBasis).toBe('var(--rail-nav-h)');
    expect(navigation.className).toContain('shrink-0');

    const sessions = screen.getByTestId('rail-sessions');
    expect(sessions.style.height).toBe('var(--rail-session-h)');
    expect(sessions.style.flexBasis).toBe('var(--rail-session-h)');
    expect(sessions.className).toContain('shrink-0');

    const identity = screen.getByTestId('rail-identity');
    expect(identity).toHaveClass('shrink-0');
    // 64 = 52 的卡片 + 上下各 6 的内边距
    expect(within(identity).getByRole('button', { name: '打开用户菜单' })).toHaveClass('h-[52px]');
  });

  it('会话标题归红框底部，蓝框里只留会话行', () => {
    renderList({ sessions: [session(), session({ thread_id: 't2', title: '第二条会话' })], total: 2 });

    const navigation = screen.getByTestId('rail-navigation');
    const sessions = screen.getByTestId('rail-sessions');

    // 标题和批量清理按钮都在红框内，蓝框只滚会话行
    expect(within(navigation).getByRole('button', { name: '批量清理会话' })).toBeInTheDocument();
    expect(navigation.textContent).toContain('会话');
    expect(within(sessions).queryByRole('button', { name: '批量清理会话' })).toBeNull();
    expect(within(sessions).getByTestId('session-list')).toBeInTheDocument();
  });

  it('导航区按视口高度收紧：行高、新建、搜索、品牌都由变量驱动，项间距 1px', () => {
    renderList();

    const nav = screen.getByRole('navigation', { name: '功能导航' });
    expect(nav).toHaveClass('gap-[1px]');
    expect(nav.style.marginTop).toBe('var(--rail-nav-mt)');

    const first = nav.querySelector('a') as HTMLElement;
    expect(first.style.height).toBe('var(--rail-nav-row-h)');

    const newButton = screen.getByRole('button', { name: /新建会话/ });
    expect(newButton.style.height).toBe('var(--rail-new-h)');
    const search = screen.getByRole('textbox', { name: '搜索会话' });
    expect((search.parentElement as HTMLElement).style.height).toBe('var(--rail-search-h)');

    const brand = screen.getByText('Office Agent').parentElement?.parentElement as HTMLElement;
    expect(brand).toHaveClass('items-center');
    expect(brand.style.height).toBe('var(--rail-brand-h)');
  });

  it('知识库按已实现入口渲染：没有「即将上线」，图标与其它项同色', () => {
    renderList();
    const nav = screen.getByRole('navigation', { name: '功能导航' });
    const knowledge = [...nav.querySelectorAll('a')].find((item) =>
      item.textContent?.includes('知识库'),
    ) as HTMLElement;

    expect(knowledge).not.toBeUndefined();
    expect(knowledge.textContent).not.toContain('即将上线');
    expect(knowledge.className).toContain('text-ink-soft');
    expect(knowledge.className).not.toContain('text-faint');
    expect(knowledge.className).toContain('hover-lift-rail');
  });
});

/* ------------------------------------------------------------------ */
/* 收起态（第五十七轮）：会话条目不给窄条留任何痕迹                    */
/* ------------------------------------------------------------------ */

describe('左栏收起态', () => {
  it('收起时完全不渲染会话条目：没有列表、没有标题文本、没有滚动容器', () => {
    renderList({ collapsed: true });

    // 会话列整块不渲染：连滚动条都不会冒出来（截图里那条灰色竖条就是它）
    expect(screen.queryByTestId('session-list')).toBeNull();
    expect(screen.queryByText('把这份材料整理成 600 字周报')).toBeNull();
    // 收起态该有的还在：展开入口 + 导航图标（功能一个不少）
    expect(screen.getByRole('button', { name: '展开侧边栏' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '产物与回收' })).toBeInTheDocument();
  });

  it('展开后会话列表照旧出现在列表区', () => {
    renderList();

    expect(screen.getByTestId('session-list')).toBeInTheDocument();
    expect(screen.getByText('把这份材料整理成 600 字周报')).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ */
/* 底部身份卡（R34）：静态登录态 + 向上展开的个人菜单                  */
/* ------------------------------------------------------------------ */

describe('底部身份卡与个人菜单', () => {
  it('显示登录后的头像首字、姓名与工作区，点击向上打开菜单', async () => {
    renderList({ total: 7 });

    const identity = screen.getByTestId('rail-identity');
    const trigger = within(identity).getByRole('button', { name: '打开用户菜单' });
    expect(await within(identity).findByText('敬一博')).toBeInTheDocument();
    expect(within(identity).getByText(/已登录 · 本地工作区/)).toBeInTheDocument();

    fireEvent.click(trigger);
    const menu = await screen.findByRole('menu', { name: '个人信息与设置' });
    expect(within(menu).getByText('本地体验版')).toBeInTheDocument();
    // 版本/会话总数那一整张卡删掉了：会话数改成菜单项的右侧说明
    expect(within(menu).queryByText('会话总数')).toBeNull();
    expect(within(menu).getByRole('menuitem', { name: /用量与额度/ })).toHaveTextContent('7 个会话');
    expect(within(menu).getByRole('menuitem', { name: /设置/ })).toBeInTheDocument();
    expect(within(menu).getByRole('menuitem', { name: /退出登录/ })).toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('menu', { name: '个人信息与设置' })).toBeNull();
  });

  it('点名字改昵称：回车调接口并就地更新', async () => {
    vi.mocked(accountApi.rename).mockResolvedValue({
      data: { ...PROFILE, displayName: '一博同学', initial: '一' },
      traceId: null,
    });
    renderList();
    const identity = screen.getByTestId('rail-identity');
    fireEvent.click(within(identity).getByRole('button', { name: '打开用户菜单' }));
    await screen.findByRole('menu', { name: '个人信息与设置' });

    fireEvent.click(screen.getByRole('button', { name: '修改用户名称' }));
    const input = screen.getByRole('textbox', { name: '用户名称' });
    fireEvent.change(input, { target: { value: '一博同学' } });
    fireEvent.keyDown(input, { key: 'Enter' });

    await waitFor(() => expect(accountApi.rename).toHaveBeenCalledWith('一博同学'));
    await waitFor(() => expect(within(identity).getAllByText('一博同学').length).toBeGreaterThan(0));
  });

  it('退出登录调后端接口，而不是只弹一句占位提示', async () => {
    vi.mocked(accountApi.logout).mockResolvedValue({
      data: {
        ok: true,
        authMode: 'local',
        signedIn: true,
        next: '',
        message: '本机工作区没有登录态，本地数据都保留着',
      },
      traceId: null,
    });
    renderList();
    fireEvent.click(within(screen.getByTestId('rail-identity')).getByRole('button', { name: '打开用户菜单' }));
    await screen.findByRole('menu', { name: '个人信息与设置' });

    fireEvent.click(screen.getByRole('menuitem', { name: /退出登录/ }));
    await waitFor(() => expect(accountApi.logout).toHaveBeenCalledTimes(1));
  });

  it('收起态只留头像，同一份菜单仍可打开', async () => {
    renderList({ collapsed: true, total: 7 });

    const identity = screen.getByTestId('rail-identity');
    fireEvent.click(within(identity).getByRole('button', { name: '打开用户菜单' }));

    const menu = await screen.findByRole('menu', { name: '个人信息与设置' });
    expect(within(menu).getByRole('menuitem', { name: /设置/ })).toBeInTheDocument();
  });
});

/* ------------------------------------------------------------------ */
/* 拖动排序：拖动会话行换位置，顺序交给上层落库                        */
/* ------------------------------------------------------------------ */

describe('拖动排序', () => {
  const dataTransfer = () => ({
    setData: vi.fn(),
    getData: vi.fn(),
    effectAllowed: 'move',
    dropEffect: 'move',
  });

  it('把第一条拖到第二条后面，回传新顺序', () => {
    const { props } = renderList({
      sessions: [
        session({ thread_id: 'a' }),
        session({ thread_id: 'b' }),
        session({ thread_id: 'c' }),
      ],
    });
    const rows = screen.getByTestId('session-list').querySelectorAll('li');

    fireEvent.dragStart(rows.item(0), { dataTransfer: dataTransfer() });
    fireEvent.dragOver(rows.item(1), { dataTransfer: dataTransfer(), clientY: 0 });
    fireEvent.drop(rows.item(1), { dataTransfer: dataTransfer() });

    expect(props.onReorder).toHaveBeenCalledWith(['b', 'a', 'c']);
  });

  it('置顶的会话不参与拖动（拖了也会被排回顶部）', () => {
    const { props } = renderList({
      sessions: [session({ thread_id: 'p', pinned: true }), session({ thread_id: 'b' })],
    });
    const rows = screen.getByTestId('session-list').querySelectorAll('li');

    expect(rows.item(0)).toHaveAttribute('draggable', 'false');
    fireEvent.dragStart(rows.item(0), { dataTransfer: dataTransfer() });
    fireEvent.dragOver(rows.item(1), { dataTransfer: dataTransfer(), clientY: 0 });
    fireEvent.drop(rows.item(1), { dataTransfer: dataTransfer() });

    expect(props.onReorder).not.toHaveBeenCalled();
  });

  it('批量清理模式下整行是复选框，不再响应拖动', () => {
    renderList();
    fireEvent.click(screen.getByRole('button', { name: '批量清理会话' }));
    const row = screen.getByTestId('session-list').querySelector('li');
    expect(row).toHaveAttribute('draggable', 'false');
  });
});
