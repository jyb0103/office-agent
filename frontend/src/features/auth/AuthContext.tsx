import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { requestV1 } from '../../shared/lib/api';
import { authApi, type AuthResult, type AuthStatus } from './api';

interface AuthState extends AuthStatus {
  loading: boolean;
  refresh: () => Promise<AuthStatus>;
  signIn: (username: string, password: string) => Promise<AuthResult>;
  signUp: (username: string, password: string, displayName: string) => Promise<AuthResult>;
  resetAccount: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const EMPTY: AuthState = {
  authenticated: true,
  authRequired: false,
  username: '',
  displayName: '',
  bootstrapAvailable: false,
  next: '',
  loading: false,
  refresh: async () => ({
    authenticated: true,
    authRequired: false,
    username: '',
    displayName: '',
    bootstrapAvailable: false,
    next: '',
  }),
  signIn: async () => ({ username: '', displayName: '' }),
  signUp: async () => ({ username: '', displayName: '' }),
  resetAccount: async () => undefined,
  signOut: async () => undefined,
};

const AuthContext = createContext<AuthState>(EMPTY);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    const next = await authApi.status();
    setStatus(next);
    setLoading(false);
    return next;
  }, []);

  useEffect(() => {
    void refresh().catch(() => {
      // 后端还没起来：先当未登录，等 ServiceDownBanner / 重试再拉一次。
      setLoading(false);
    });
    const onChange = () => void refresh().catch(() => undefined);
    window.addEventListener('oa:auth-changed', onChange);
    window.addEventListener('oa:unauthorized', onChange);
    return () => {
      window.removeEventListener('oa:auth-changed', onChange);
      window.removeEventListener('oa:unauthorized', onChange);
    };
  }, [refresh]);

  const signIn = useCallback(async (username: string, password: string) => {
    const result = await authApi.login(username, password);
    await refresh();
    return result;
  }, [refresh]);

  const signUp = useCallback(
    async (username: string, password: string, displayName: string) => {
      const result = await authApi.setup(username, password, displayName);
      await refresh();
      return result;
    },
    [refresh],
  );

  const resetAccount = useCallback(
    async (username: string, password: string) => {
      await authApi.reset(username, password);
      // 后端撤销了全部会话，前端登录态跟着刷新，不自己宣布「已登录」。
      await refresh();
    },
    [refresh],
  );

  const signOut = useCallback(async () => {
    // 后端撤销会话 + 清 Cookie；前端状态只是跟随，不自己决定「已退出」。
    await requestV1('/account/logout', 'POST');
    window.dispatchEvent(new CustomEvent('oa:auth-changed'));
    await refresh();
  }, [refresh]);

  const value = useMemo<AuthState>(
    () => ({
      authenticated: status?.authenticated ?? false,
      authRequired: status?.authRequired ?? true,
      username: status?.username ?? '',
      displayName: status?.displayName ?? '',
      bootstrapAvailable: status?.bootstrapAvailable ?? false,
      next: status?.next ?? '/login',
      loading,
      refresh,
      signIn,
      signUp,
      resetAccount,
      signOut,
    }),
    [status, loading, refresh, signIn, signUp, resetAccount, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  return useContext(AuthContext);
}
