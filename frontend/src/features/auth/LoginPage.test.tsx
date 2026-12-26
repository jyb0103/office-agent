/** 登录页的忘记密码路径：不误入创建态、可直接重置账号、本机边界说明可见。 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LoginPage } from './LoginPage';

const mocks = vi.hoisted(() => ({
  navigate: vi.fn(),
  auth: {} as Record<string, unknown>,
}));

vi.mock('react-router-dom', () => ({ useNavigate: () => mocks.navigate }));
vi.mock('./auth-context', () => ({ useAuth: () => mocks.auth }));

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
  fireEvent.change(screen.getByPlaceholderText('3–64 位字母、数字、点、_ 或 -'), {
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

afterEach(() => {
  vi.restoreAllMocks();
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
    // R136：密码框改用 text + CSS 掩码抑制浏览器的保存密码弹窗，不再使用 type="password"。
    expect(screen.getAllByRole('textbox')).toHaveLength(2);
    const password = document.querySelector('input[name="password"]');
    expect(password).toHaveAttribute('type', 'text');
    expect(password).toHaveClass('oa-login-secret');
    expect(password).toHaveAttribute('autocomplete', 'off');
    expect(screen.getByRole('button', { name: /登录工作台/ })).toBeInTheDocument();
  });

  it('本地校验失败时把错误关联到对应输入框（aria-invalid / aria-describedby）', () => {
    render(<LoginPage />);
    const username = screen.getByPlaceholderText('3–64 位字母、数字、点、_ 或 -');
    const password = screen.getByPlaceholderText('至少 12 位，至少两类字符');
    expect(username).toHaveAttribute('aria-invalid', 'false');
    expect(password).toHaveAttribute('aria-invalid', 'false');

    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));
    const alert = screen.getByRole('alert');
    expect(alert).toHaveAttribute('id', 'oa-login-error');
    expect(alert).toHaveTextContent('账号需要 3–64 位');
    expect(username).toHaveAttribute('aria-invalid', 'true');
    expect(username).toHaveAttribute('aria-describedby', 'oa-login-error');
    expect(password).toHaveAttribute('aria-invalid', 'false');
    expect(password).not.toHaveAttribute('aria-describedby');

    // 账号合法、密码不足：错误改挂密码框，账号框恢复非错误态
    fireEvent.change(username, { target: { value: 'admin' } });
    fireEvent.change(password, { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));
    expect(screen.getByRole('alert')).toHaveTextContent('密码需要 12–128 位');
    expect(username).toHaveAttribute('aria-invalid', 'false');
    expect(username).not.toHaveAttribute('aria-describedby');
    expect(password).toHaveAttribute('aria-invalid', 'true');
    expect(password).toHaveAttribute('aria-describedby', 'oa-login-error');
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

describe('LoginPage 登录前的人机测验', () => {
  it('点击登录先进入人机测验，拖动对准后才真正登录', async () => {
    // 固定随机数让卡槽位置确定为 68（58 + 0.5 * 20），便于模拟一次对准拖动。
    vi.spyOn(Math, 'random').mockReturnValue(0.5);
    const signIn = vi.fn(async () => ({ username: 'admin', displayName: '' }));
    Object.assign(mocks.auth, makeAuth({ signIn }));
    render(<LoginPage />);

    fillCredentials();
    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));

    expect(screen.getByRole('heading', { name: '人机测验' })).toBeInTheDocument();
    expect(signIn).not.toHaveBeenCalled();

    const slider = screen.getByRole('slider', { name: /人机测验滑块/ });
    fireEvent.change(slider, { target: { value: '68' } });
    fireEvent.mouseUp(slider);

    expect(screen.getByText('验证通过，正在进入工作台…')).toBeInTheDocument();
    await waitFor(() => expect(signIn).toHaveBeenCalledWith('admin', PASSWORD), { timeout: 2000 });
    await waitFor(() => expect(mocks.navigate).toHaveBeenCalledWith('/', { replace: true }));
  });

  it('没有对准卡槽时不通过，可以换一题或返回上一步修改账号密码', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0.5);
    const signIn = vi.fn();
    Object.assign(mocks.auth, makeAuth({ signIn }));
    render(<LoginPage />);

    fillCredentials();
    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));
    const slider = screen.getByRole('slider', { name: /人机测验滑块/ });
    fireEvent.change(slider, { target: { value: '10' } });
    fireEvent.mouseUp(slider);

    expect(screen.getByRole('alert')).toHaveTextContent('没有对准');
    expect(screen.getByRole('heading', { name: '人机测验' })).toBeInTheDocument();
    expect(signIn).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: '换一题' }));
    expect(screen.getByText('按住方块左右拖动，对准后松手')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /返回上一步/ }));
    expect(screen.getByRole('heading', { name: '登录工作台' })).toBeInTheDocument();
    expect(screen.getByPlaceholderText('3–64 位字母、数字、点、_ 或 -')).toHaveValue('admin');
    expect(signIn).not.toHaveBeenCalled();
  });

  it('人机测验通过但密码错误时退回登录表单并保留账号', async () => {
    vi.spyOn(Math, 'random').mockReturnValue(0.5);
    const signIn = vi.fn(async () => {
      throw new Error('账号或密码不正确');
    });
    Object.assign(mocks.auth, makeAuth({ signIn }));
    render(<LoginPage />);

    fillCredentials();
    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));
    const slider = screen.getByRole('slider', { name: /人机测验滑块/ });
    fireEvent.change(slider, { target: { value: '68' } });
    fireEvent.mouseUp(slider);

    await waitFor(() => expect(signIn).toHaveBeenCalled(), { timeout: 2000 });
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: '登录工作台' })).toBeInTheDocument(),
    );
    expect(screen.getByRole('alert')).toHaveTextContent('账号或密码不正确');
    expect(mocks.navigate).not.toHaveBeenCalled();
  });
});

describe('LoginPage 最小长度跟随后端 /auth/me 策略', () => {
  it('按配置渲染提示并本地拦住不足下限的密码', () => {
    Object.assign(
      mocks.auth,
      makeAuth({ passwordMinLength: 16, usernameMinLength: 4 }),
    );
    render(<LoginPage />);

    const username = screen.getByPlaceholderText('4–64 位字母、数字、点、_ 或 -');
    const password = screen.getByPlaceholderText('至少 16 位，至少两类字符');

    fireEvent.change(username, { target: { value: 'abc' } });
    fireEvent.change(password, { target: { value: 'Abcdef123456' } });
    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));
    expect(screen.getByRole('alert')).toHaveTextContent('账号需要 4–64 位');
    expect(username).toHaveAttribute('aria-invalid', 'true');

    fireEvent.change(username, { target: { value: 'admin' } });
    fireEvent.click(screen.getByRole('button', { name: /登录工作台/ }));
    expect(screen.getByRole('alert')).toHaveTextContent('密码需要 16–128 位');
    expect(screen.getByRole('heading', { name: '登录工作台' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '人机测验' })).toBeNull();
    expect(password).toHaveAttribute('aria-invalid', 'true');
  });
});
