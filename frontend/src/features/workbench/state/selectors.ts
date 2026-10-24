/** 工作台选择器：从 state 派生视图用的少量布尔/引用查询。 */

import type { ApprovalItem, WorkbenchState } from './types';

/* ------------------------------------------------------------------ */
/* 选择器                                                              */
/* ------------------------------------------------------------------ */

/** 当前阻塞输入的审批（未决议且未失效）。 */
export function selectBlockingApproval(state: WorkbenchState): ApprovalItem | null {
  return state.approvals.find((approval) => approval.decision === null && !approval.error) ?? null;
}

/** 中栏输入是否禁用：运行中或等待审批。 */
export function selectInputDisabled(state: WorkbenchState): boolean {
  return state.status === 'streaming' || state.status === 'waiting_approval';
}

/** 是否正在流式运行（停止按钮可见）。 */
export function selectIsStreaming(state: WorkbenchState): boolean {
  return state.status === 'streaming';
}

export function selectHasContent(state: WorkbenchState): boolean {
  return state.timeline.length > 0;
}
