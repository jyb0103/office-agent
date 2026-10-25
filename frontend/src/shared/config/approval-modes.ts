/**
 * 审批策略（approval mode）：把「这个 Agent 能自己干到什么程度」交给用户选。
 *
 * 三种档位对应三种信任程度，和输入框里选的档位一起随本轮请求发出去：
 * - always_ask 始终询问：凡是要写盘、跑代码、对外访问的动作都先停下来问一句；
 * - risky 按需确认（默认）：只问设置里点名的高风险工具（跑代码 / 删文件），日常生成不打断；
 * - all_allow 全部允许：不再弹审批，Agent 全权处理（适合信任的一次性任务）。
 *
 * 存 localStorage：用户选过一次，下个会话沿用，不用每次重选。
 */

export const APPROVAL_MODES = ['always_ask', 'risky', 'all_allow'] as const;

export type ApprovalMode = (typeof APPROVAL_MODES)[number];

export const DEFAULT_APPROVAL_MODE: ApprovalMode = 'risky';

export const APPROVAL_MODE_LABELS: Record<ApprovalMode, string> = {
  always_ask: '始终询问',
  risky: '按需确认',
  all_allow: '全部允许',
};

export const APPROVAL_MODE_HINTS: Record<ApprovalMode, string> = {
  always_ask: '写文件、跑代码、联网前都先问你',
  risky: '只针对有风险的操作询问',
  all_allow: '不再打断，由 Agent 全程自动处理',
};

export const APPROVAL_MODE_STORAGE_KEY = 'oa.approval-mode';

export function isApprovalMode(value: unknown): value is ApprovalMode {
  return typeof value === 'string' && (APPROVAL_MODES as readonly string[]).includes(value);
}

/** 读本地偏好：读不到或值非法都回退默认档（宁可多问一句）。 */
export function readApprovalMode(): ApprovalMode {
  if (typeof window === 'undefined') return DEFAULT_APPROVAL_MODE;
  try {
    const stored = window.localStorage.getItem(APPROVAL_MODE_STORAGE_KEY);
    return isApprovalMode(stored) ? stored : DEFAULT_APPROVAL_MODE;
  } catch {
    return DEFAULT_APPROVAL_MODE;
  }
}

export function writeApprovalMode(mode: ApprovalMode): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(APPROVAL_MODE_STORAGE_KEY, mode);
  } catch {
    // 隐私模式下 localStorage 可能不可写：偏好丢了不影响功能
  }
}
