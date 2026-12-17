/** 登录接口：前端只负责收集输入与展示错误，判定完全由后端做。 */
import { requestV1 } from '../../shared/lib/api';

export interface AuthStatus {
  authenticated: boolean;
  authRequired: boolean;
  username: string;
  displayName: string;
  /** 后端还没有任何账号时为真：登录页据此自动进入「首次使用」。 */
  bootstrapAvailable: boolean;
  next: string;
}

export interface AuthResult {
  username: string;
  displayName: string;
}

function toStatus(raw: Record<string, unknown>): AuthStatus {
  return {
    authenticated: raw.authenticated === true,
    authRequired: raw.auth_required === true,
    username: typeof raw.username === 'string' ? raw.username : '',
    displayName: typeof raw.display_name === 'string' ? raw.display_name : '',
    bootstrapAvailable: raw.bootstrap_available === true,
    next: typeof raw.next === 'string' ? raw.next : '',
  };
}

function toResult(raw: Record<string, unknown>): AuthResult {
  return {
    username: typeof raw.username === 'string' ? raw.username : '',
    displayName: typeof raw.display_name === 'string' ? raw.display_name : '',
  };
}

export const authApi = {
  async status(signal?: AbortSignal): Promise<AuthStatus> {
    const response = await requestV1<unknown>('/auth/me', 'GET', { signal, quiet: true });
    return toStatus((response.data ?? {}) as Record<string, unknown>);
  },

  async login(username: string, password: string): Promise<AuthResult> {
    const response = await requestV1<unknown>('/auth/login', 'POST', {
      body: JSON.stringify({ username, password }),
    });
    return toResult((response.data ?? {}) as Record<string, unknown>);
  },

  async setup(username: string, password: string, displayName: string): Promise<AuthResult> {
    const response = await requestV1<unknown>('/auth/setup', 'POST', {
      body: JSON.stringify({ username, password, display_name: displayName }),
    });
    return toResult((response.data ?? {}) as Record<string, unknown>);
  },

  /** 忘记密码：在本机直接重置账号与密码；后端重新校验，且不会自动签发会话。 */
  async reset(username: string, password: string): Promise<void> {
    await requestV1<unknown>('/auth/reset', 'POST', {
      body: JSON.stringify({ username, password }),
    });
  },
};

/** 前端校验只是提示，后端会重新校验同一个字段。 */
export function validateUsernameLocal(value: string): string | null {
  const name = value.trim().toLowerCase();
  if (name.length < 3 || name.length > 64) return '账号需要 3–64 位';
  if (!/^[a-z0-9][a-z0-9._-]{1,62}[a-z0-9]$/.test(name)) {
    return '账号只能包含小写字母、数字、点、下划线和短横线';
  }
  return null;
}

export function validatePasswordLocal(value: string): string | null {
  if (value.length < 12 || value.length > 128) return '密码需要 12–128 位';
  const kinds = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^A-Za-z0-9]/].filter((pattern) =>
    pattern.test(value),
  ).length;
  if (kinds < 2) return '密码至少包含两类字符（大小写字母/数字/符号）';
  return null;
}

export interface PasswordStrength {
  /** 0–4，仅用于展示输入反馈；是否合规仍由后端判定。 */
  score: 0 | 1 | 2 | 3 | 4;
  label: string;
  hint: string;
}

/** 纯展示用的强度提示，不参与任何放行判断。 */
export function passwordStrengthLocal(value: string): PasswordStrength {
  if (!value) return { score: 0, label: '', hint: '至少 12 位，建议混合字母、数字与符号' };
  const kinds = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^A-Za-z0-9]/].filter((pattern) =>
    pattern.test(value),
  ).length;
  let score = 0;
  if (value.length >= 12) score += 1;
  if (value.length >= 20) score += 1;
  if (kinds >= 2) score += 1;
  if (kinds >= 3) score += 1;
  const bounded = Math.min(4, score) as PasswordStrength['score'];
  const labels = ['', '偏弱', '尚可', '较强', '很强'];
  const hints = [
    '',
    '长度或字符种类还不够',
    '再加长一些会更稳妥',
    '已满足常见复杂度习惯',
    '长度与字符种类都充足',
  ];
  return { score: bounded, label: labels[bounded] ?? '', hint: hints[bounded] ?? '' };
}
