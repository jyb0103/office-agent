import { createContext, useContext } from 'react';
import {
  DEFAULT_PASSWORD_MIN_LENGTH,
  DEFAULT_USERNAME_MIN_LENGTH,
} from './api';
import type { AuthResult, AuthStatus } from './api';

export interface AuthState extends AuthStatus {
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

export const EMPTY_AUTH: AuthState = {
  authenticated: true,
  authRequired: false,
  username: '',
  displayName: '',
  bootstrapAvailable: false,
  next: '',
  passwordMinLength: DEFAULT_PASSWORD_MIN_LENGTH,
  usernameMinLength: DEFAULT_USERNAME_MIN_LENGTH,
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
    passwordMinLength: DEFAULT_PASSWORD_MIN_LENGTH,
    usernameMinLength: DEFAULT_USERNAME_MIN_LENGTH,
  }),
  signIn: async () => ({ username: '', displayName: '' }),
  signUp: async () => ({ username: '', displayName: '' }),
  resetAccount: async () => undefined,
  signOut: async () => undefined,
};

export const AuthContext = createContext<AuthState>(EMPTY_AUTH);

/** 401 后的复核间隔：避开会话轮换/浏览器写 Cookie 的瞬时窗口。 */
export const RECHECK_DELAY_MS = 250;

export function useAuth(): AuthState {
  return useContext(AuthContext);
}

