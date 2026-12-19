/** 账号资料接口：左栏底部身份卡（读资料 / 改名 / 退出）。 */
import { asRecord, requestV1 } from '../../../shared/lib/api';
import type { ApiResponse } from '../../../shared/types/api';

export interface AccountProfile {
  displayName: string;
  /** 头像首字（后端取显示名第一个字） */
  initial: string;
  workspace: string;
  plan: string;
  /** 带 V 前缀，与 /health 的 version 同源 */
  version: string;
  /** local：本机免登录；account：账号体系（待接入） */
  authMode: string;
  signedIn: boolean;
  editable: boolean;
  nameMaxChars: number;
}

export interface LogoutResult {
  ok: boolean;
  authMode: string;
  signedIn: boolean;
  /** 退出后应跳转的地址；没有登录页时为空串 */
  next: string;
  message: string;
}

function toProfile(record: Record<string, unknown>): AccountProfile {
  const name = typeof record.display_name === 'string' ? record.display_name : '';
  return {
    displayName: name,
    initial: typeof record.initial === 'string' ? record.initial : name.slice(0, 1),
    workspace: typeof record.workspace === 'string' ? record.workspace : '本地工作区',
    plan: typeof record.plan === 'string' ? record.plan : '本地体验版',
    version: typeof record.version === 'string' ? record.version : '',
    authMode: typeof record.auth_mode === 'string' ? record.auth_mode : 'local',
    signedIn: record.signed_in !== false,
    editable: record.editable !== false,
    nameMaxChars: typeof record.name_max_chars === 'number' ? record.name_max_chars : 24,
  };
}

export const accountApi = {
  async me(signal?: AbortSignal): Promise<ApiResponse<AccountProfile>> {
    const response = await requestV1<unknown>('/account/me', 'GET', { signal });
    return { data: toProfile(asRecord(response.data) ?? {}), traceId: response.traceId };
  },

  async rename(displayName: string, signal?: AbortSignal): Promise<ApiResponse<AccountProfile>> {
    const response = await requestV1<unknown>('/account/profile', 'PATCH', {
      body: JSON.stringify({ display_name: displayName }),
      signal,
    });
    return { data: toProfile(asRecord(response.data) ?? {}), traceId: response.traceId };
  },

  async logout(signal?: AbortSignal): Promise<ApiResponse<LogoutResult>> {
    return logoutRequest('/account/logout', signal);
  },

  /** 撤销当前账号在所有设备上的服务端会话（含本机），用于怀疑账号泄露时一键下线。 */
  async logoutAll(signal?: AbortSignal): Promise<ApiResponse<LogoutResult>> {
    return logoutRequest('/account/logout-all', signal);
  },
};

async function logoutRequest(
  path: string,
  signal?: AbortSignal,
): Promise<ApiResponse<LogoutResult>> {
  const response = await requestV1<unknown>(path, 'POST', { signal });
  // 后端已撤销会话：通知全局登录态重新拉取，不用每个调用方自己记得刷新。
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('oa:auth-changed'));
  const record = asRecord(response.data) ?? {};
  return {
    data: {
      ok: record.ok !== false,
      authMode: typeof record.auth_mode === 'string' ? record.auth_mode : 'local',
      signedIn: record.signed_in !== false,
      next: typeof record.next === 'string' ? record.next : '',
      message: typeof record.message === 'string' ? record.message : '',
    },
    traceId: response.traceId,
  };
}
