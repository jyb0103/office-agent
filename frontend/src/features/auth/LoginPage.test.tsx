/** 登录页的忘记密码路径：不误入创建态、可直接重置账号、本机边界说明可见。 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { LoginPage } from './LoginPage';

const mocks = vi.hoisted(() => ({
  navigate: vi.fn(),
  auth: {} as Record<string, unknown>,
}));

vi.mock('react-router-dom', () => ({ useNavigate: () => mocks.navigate }));
vi.mock('./AuthContext', () => ({ useAuth: () => mocks.auth }));

const PASSWORD = 'Recovered-Pass-2026';

function makeAuth(overrides: Record<string, unknown> = {}) {
  return {
    authenticated: false,
    authRequired: true,
    username: '',
    displayName: '',
    bootstrapAvailable: false,
    next: '/login',
    loading: false,
    refresh: vi.fn(async () => undefined),
    signIn: vi.fn(async () => ({ username: '', displayName: '' })),
    signUp: vi.fn(async () => ({ username: '', displayName: '' })),
    resetAccount: vi.fn(async () => undefined),
    signOut: vi.fn(async () => undefined),
    ...overrides,
  };
}

function fillCredentials(password = PASSWORD) {
  fireEvent.change(screen.getByPlaceholderText('3–64 位字母、数字或点'), {
    target: { value: 'admin' },
  });
  fireEvent.change(screen.getByPlaceholderText('至少 12 位，至少两类字符'), {
    target: { value: password },
  });
}

beforeEach(() => {
  mocks.navigate.mockClear();
  Object.assign(mocks.auth, makeAuth());
});

describe('LoginPage 忘记密码直接重置', () => {
  it('账号已存在时隐藏创建入口，提供忘记密码入口', () => {
    render(<LoginPage />);
    expect(screen.getByRole('heading', { name: '登录工作台' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '首次使用？创建管理员账号' })).toBeNull();
    expect(screen.getByRole('button', { name: '忘记密码？直接重置账号' })).toBeInTheDocument();
    expect(screen.queryByText(/恢复码/)).toBeNull();
  });

  it('首次使用自动进入创建态，且不显示忘记密码', () => {
    Object.assign(mocks.auth, makeAuth({ bootstrapAvailable: true }));
    render(<LoginPage />);
    expect(screen.getByRole('heading', { name: '创建管理员账号' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '忘记密码？直接重置账号' })).toBeNull();
  });

  it('忘记密码进入重置模式，界面仍然只有登录信息', () => {
    render(<LoginPage />);
    fireEvent.click(screen.getByRole('button', { name: '忘记密码？直接重置账号' }));
    expect(screen.getByRole('heading', { name: '重置账号与密码' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '返回登录' })).toBeInTheDocument();
    expect(screen.queryByText(/恢复码/)).toBeNull();
    expect(screen.queryByText(/本机专属/)).toBeNull();
    expect(screen.queryByText(/已生成的文档/)).toBeNull();
  });

  it('登录页只有登录表单：保留返回展示页入口，不再有旧的能力展示区', () => {
    render(<LoginPage />);
    expect(screen.getByRole('link', { name: 'Office Agent 展示页' })).toHaveAttribute('href', '/welcome');
    expect(screen.getByRole('link', { name: /返回展示页/ })).toHaveAttribute('href', '/welcome');
    expect(screen.queryByText('安全连接')).toBeNull();
    expect(screen.queryByText('会话与凭据保护')).toBeNull();
    expect(screen.queryByLabelText('本机实测能力')).toBeNull();
    expect(screen.getAllByRole('textbox')).toHaveLength(1);
    expect(screen.getByRole('button', { name: /登录工作台/ })).toBeInTheDocument();
  });

  it('撞上「管理员账号已存在」时自动切回登录并给出重置指引', async () => {
    Object.assign(
      mocks.auth,
      makeAuth({
        bootstrapAvailable: true,
        signUp: vi.fn(async () => {
          throw new Error('管理员账号已存在，不能重复创建');
        }),
      }),
    );
    render(<LoginPage />);
    fillCredentials();
    fireEvent.click(screen.getByRole('button', { name: /创建并登录/ }));
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: '登录工作台' })).toBeInTheDocument(),
    );
    expect(screen.getByRole('alert')).toHaveTextContent('直接重置');
  });

  it('重置成功后回到登录态并提示用新账号密码登录', async () => {
    const resetAccount = vi.fn(async () => undefined);
    Object.assign(mocks.auth, makeAuth({ resetAccount }));
    render(<LoginPage />);
    fireEvent.click(screen.getByRole('button', { name: '忘记密码？直接重置账号' }));
    fillCredentials();
    fireEvent.click(screen.getByRole('button', { name: /重置并重新登录/ }));
    await waitFor(() => expect(resetAccount).toHaveBeenCalled());
    expect(resetAccount).toHaveBeenCalledWith('admin', PASSWORD);
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('请用新账号密码登录'));
    expect(screen.getByRole('heading', { name: '登录工作台' })).toBeInTheDocument();
  });

  it('登录页不再包含能力展示区', () => {
    render(<LoginPage />);
    expect(screen.queryByLabelText('Office Agent 能力演示')).toBeNull();
    expect(screen.queryByText('OFFICE AGENT · 能力速览')).toBeNull();
    expect(screen.queryByRole('button', { name: '点此登录' })).toBeNull();
  });

  it('创建成功后直接进入工作台，不再展示任何一次性凭据', async () => {
    Object.assign(
      mocks.auth,
      makeAuth({
        bootstrapAvailable: true,
        signUp: vi.fn(async () => ({ username: 'admin', displayName: '' })),
      }),
    );
    render(<LoginPage />);
    fillCredentials();
    fireEvent.click(screen.getByRole('button', { name: /创建并登录/ }));
    await waitFor(() => expect(mocks.navigate).toHaveBeenCalledWith('/', { replace: true }));
    expect(screen.queryByTestId('recovery-issued')).toBeNull();
  });
});
