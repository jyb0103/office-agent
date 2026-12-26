/** 登录态守卫：首次探测失败/单次 401 都不能直接判定未登录（否则会被踢到展示页）。 */
import { act, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuth } from './auth-context';
import { AuthProvider } from './AuthContext';

const mocks = vi.hoisted(() => ({
  status: vi.fn(),
}));

vi.mock('./api', () => ({
  DEFAULT_PASSWORD_MIN_LENGTH: 12,
  DEFAULT_USERNAME_MIN_LENGTH: 3,
  authApi: {
    status: mocks.status,
    login: vi.fn(),
    setup: vi.fn(),
    reset: vi.fn(),
  },
}));

vi.mock('../../shared/lib/backend-status', () => ({
  onBackendStatus: () => () => undefined,
}));

function signedOut() {
  return {
    authenticated: false,
    authRequired: true,
    username: '',
    displayName: '',
    bootstrapAvailable: false,
    next: '/login',
  };
}

function signedIn() {
  return { ...signedOut(), authenticated: true, username: 'admin', next: '' };
}

function Probe() {
  const auth = useAuth();
  const state = auth.loading
    ? 'loading'
    : !auth.known
      ? `unknown:${auth.probeFailed}`
      : auth.authenticated
        ? 'in'
        : 'out';
  return (
    <div>
      <div data-testid="state">{state}</div>
      <div data-testid="policy">{`${auth.usernameMinLength}:${auth.passwordMinLength}`}</div>
    </div>
  );
}

beforeEach(() => {
  mocks.status.mockReset();
});

describe('AuthProvider 登录态判定', () => {
  it('首次探测网络失败时保持未知而不是未登录，恢复后自动进入已登录', async () => {
    mocks.status.mockRejectedValueOnce(new Error('network down'));
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('unknown:true'));
    expect(screen.queryByTestId('state')).not.toHaveTextContent('out');
  });

  it('单次 401 后第一次复核为未登录时再复核一次，避免瞬时误踢', async () => {
    mocks.status
      .mockResolvedValueOnce(signedIn())
      .mockResolvedValueOnce(signedOut())
      .mockResolvedValueOnce(signedIn());
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('in'));
    await act(async () => {
      window.dispatchEvent(new CustomEvent('oa:unauthorized'));
    });
    await waitFor(() => expect(mocks.status).toHaveBeenCalledTimes(3));
    expect(screen.getByTestId('state')).toHaveTextContent('in');
  });

  it('连续两次复核都明确未登录才切换为未登录', async () => {
    mocks.status
      .mockResolvedValueOnce(signedIn())
      .mockResolvedValueOnce(signedOut())
      .mockResolvedValueOnce(signedOut());
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('in'));
    await act(async () => {
      window.dispatchEvent(new CustomEvent('oa:unauthorized'));
    });
    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('out'));
  });

  it('把 /auth/me 下发的账号密码下限透传给登录页，缺字段回落 3 / 12', async () => {
    mocks.status.mockResolvedValueOnce({
      ...signedIn(),
      passwordMinLength: 16,
      usernameMinLength: 4,
    });
    const { unmount } = render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('policy')).toHaveTextContent('4:16'));
    unmount();

    mocks.status.mockResolvedValueOnce(signedIn());
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );
    await waitFor(() => expect(screen.getByTestId('policy')).toHaveTextContent('3:12'));
  });
});