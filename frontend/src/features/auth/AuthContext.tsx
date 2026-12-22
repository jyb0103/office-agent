import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { requestV1 } from '../../shared/lib/api';
import { onBackendStatus } from '../../shared/lib/backend-status';
import { authApi, type AuthResult, type AuthStatus } from './api';

interface AuthState extends AuthStatus {
  loading: boolean;
  /** 是否已经从服务端拿到过确定的登录态；网络失败时为 false，不能据此判定未登录。 */
  known: boolean;
  /** 首次确认登录态失败（通常是本机服务短暂重启/网络抖动）。 */
  probeFailed: boolean;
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
  known: true,
  probeFailed: false,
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

/** 401 后的复核间隔：避开会话轮换/浏览器写 Cookie 的瞬时窗口。 */
const RECHECK_DELAY_MS = 250;

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [probeFailed, setProbeFailed] = useState(false);
  const seqRef = useRef(0);
  const statusRef = useRef<AuthStatus | null>(null);
  const unauthorizedRef = useRef<Promise<void> | null>(null);
  const refreshingRef = useRef(false);
  const probeFailedRef = useRef(false);

  const applyStatus = useCallback((next: AuthStatus) => {
    statusRef.current = next;
    setStatus(next);
    probeFailedRef.current = false;
    setProbeFailed(false);
  }, []);

  const refresh = useCallback(async (): Promise<AuthStatus> => {
    const seq = ++seqRef.current;
    refreshingRef.current = true;
    try {
      const next = await authApi.status();
      if (seq === seqRef.current) {
        applyStatus(next);
        setLoading(false);
      }
      return next;
    } catch (error) {
      if (seq === seqRef.current) {
        // 查询失败不等于退出登录：保留已有的已登录状态，只标记首次探测失败。
        probeFailedRef.current = true;
        setProbeFailed(true);
        setLoading(false);
      }
      throw error;
    } finally {
      if (seq === seqRef.current) refreshingRef.current = false;
    }
  }, [applyStatus]);

  useEffect(() => {
    void refresh().catch(() => undefined);

    // 普通刷新（退出/改密等明确事件）直接跟随服务端结果。
    const onChange = () => void refresh().catch(() => undefined);

    // 单个业务请求 401 时先复核；两次都明确未登录才切换状态，避免一次瞬时 401 把人踢到展示页。
    const onUnauthorized = () => {
      if (unauthorizedRef.current) return;
      const run = (async () => {
        try {
          let next = await authApi.status();
          if (!next.authenticated && next.authRequired) {
            await new Promise<void>((resolve) => window.setTimeout(resolve, RECHECK_DELAY_MS));
            next = await authApi.status();
          }
          // 复核结果更新，作废之前还在路上的旧 refresh，防止旧响应把状态覆盖回未登录。
          ++seqRef.current;
          applyStatus(next);
          setLoading(false);
        } catch {
          // 复核也失败（网络/服务波动）：维持现状，不要误判为退出登录。
        } finally {
          unauthorizedRef.current = null;
        }
      })();
      unauthorizedRef.current = run;
    };

    window.addEventListener('oa:auth-changed', onChange);
    window.addEventListener('oa:unauthorized', onUnauthorized);
    const offBackend = onBackendStatus((next) => {
      // 首次确认登录态失败后，只要服务恢复在线就自动补拉一次。
      // 注意 requestWithBase 收到 4xx/5xx 也会广播 online；必须避开正在进行的探测，
      // 否则 /auth/me 持续 500 时会自己触发自己形成请求死循环。
      if (
        next === 'online' &&
        statusRef.current === null &&
        probeFailedRef.current &&
        !refreshingRef.current
      ) {
        probeFailedRef.current = false;
        void refresh().catch(() => undefined);
      }
    });
    return () => {
      window.removeEventListener('oa:auth-changed', onChange);
      window.removeEventListener('oa:unauthorized', onUnauthorized);
      offBackend();
    };
  }, [refresh, applyStatus]);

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
      known: status !== null,
      probeFailed,
      refresh,
      signIn,
      signUp,
      resetAccount,
      signOut,
    }),
    [status, loading, probeFailed, refresh, signIn, signUp, resetAccount, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  return useContext(AuthContext);
}