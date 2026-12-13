/**
 * 身份卡改名的提交时机。
 *
 * 这里守的是 R79 修的 bug：菜单一关输入框就被卸载，React 不会补发 blur，
 * 用户输完名字点一下别处——菜单关了、名字没变。四条路径都要钉住：
 * 点外面保存、按头像保存、回车保存、Esc 取消。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ToastProvider } from '../../../shared/ui/Toast';
import { RailIdentity } from './RailIdentity';

const api = vi.hoisted(() => ({
  me: vi.fn(),
  rename: vi.fn(),
  logout: vi.fn(),
}));

vi.mock('../api/account', () => ({ accountApi: api }));

vi.mock('../../../shared/lib/dist-freshness', () => ({
  probeDistFreshness: vi.fn(async () => null),
}));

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

function renderIdentity() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <RailIdentity />
      </ToastProvider>
    </MemoryRouter>,
  );
}

async function openEditor(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: '打开用户菜单' }));
  await user.click(await screen.findByRole('button', { name: '修改用户名称' }));
  return screen.getByRole('textbox', { name: '用户名称' });
}

describe('身份卡改名', () => {
  beforeEach(() => {
    api.me.mockReset();
    api.rename.mockReset();
    api.logout.mockReset();
    api.me.mockResolvedValue({ data: PROFILE, traceId: null });
    api.rename.mockResolvedValue({
      data: { ...PROFILE, displayName: '利斯为', initial: '利' },
      traceId: null,
    });
  });

  it('输完点菜单外面：先把名字交上去再关菜单', async () => {
    const user = userEvent.setup();
    renderIdentity();
    await screen.findByText('敬一博');

    const input = await openEditor(user);
    await user.clear(input);
    await user.type(input, '利斯为');

    fireEvent.mouseDown(document.body);

    await waitFor(() => expect(api.rename).toHaveBeenCalledWith('利斯为'));
    expect(await screen.findByText('利斯为')).toBeTruthy();
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('输完再点一下头像：同样要保存', async () => {
    const user = userEvent.setup();
    renderIdentity();
    await screen.findByText('敬一博');

    const input = await openEditor(user);
    await user.clear(input);
    await user.type(input, '利斯为');

    await user.click(screen.getByRole('button', { name: '打开用户菜单' }));

    await waitFor(() => expect(api.rename).toHaveBeenCalledWith('利斯为'));
    expect(screen.queryByRole('menu')).toBeNull();
  });

  it('按回车保存', async () => {
    const user = userEvent.setup();
    renderIdentity();
    await screen.findByText('敬一博');

    const input = await openEditor(user);
    await user.clear(input);
    await user.type(input, '利斯为{Enter}');

    await waitFor(() => expect(api.rename).toHaveBeenCalledWith('利斯为'));
  });

  it('按 Esc 是取消：不发请求、收起输入框、菜单留着', async () => {
    const user = userEvent.setup();
    renderIdentity();
    await screen.findByText('敬一博');

    const input = await openEditor(user);
    await user.clear(input);
    await user.type(input, '不该保存的名字');
    await user.keyboard('{Escape}');

    expect(api.rename).not.toHaveBeenCalled();
    expect(screen.queryByRole('textbox', { name: '用户名称' })).toBeNull();
    expect(screen.getByRole('menu')).toBeTruthy();
  });

  it('什么都没改就关菜单：不发请求、不弹「已更新」', async () => {
    const user = userEvent.setup();
    renderIdentity();
    await screen.findByText('敬一博');

    await openEditor(user);
    fireEvent.mouseDown(document.body);

    await waitFor(() => expect(screen.queryByRole('menu')).toBeNull());
    expect(api.rename).not.toHaveBeenCalled();
    expect(screen.queryByText('名称已更新')).toBeNull();
  });
});
