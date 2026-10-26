/** 工作台选择器：从 state 派生视图用的少量布尔/引用查询。 */

import type { ApprovalItem, UploadItem, WorkbenchState } from './types';

/* ------------------------------------------------------------------ */
/* 选择器                                                              */
/* ------------------------------------------------------------------ */

/** 当前阻塞输入的审批（未决议且未失效）。 */
export function selectBlockingApproval(state: WorkbenchState): ApprovalItem | null {
  return state.approvals.find((approval) => approval.decision === null && !approval.error) ?? null;
}

/** 当前是否「忙」：运行中或等审批。忙的时候发送不丢弃，而是进队列。 */
export function selectRunBusy(state: WorkbenchState): boolean {
  return state.status === 'streaming' || state.status === 'waiting_approval';
}

/** 是否正在流式运行（停止按钮可见）。 */
export function selectIsStreaming(state: WorkbenchState): boolean {
  return state.status === 'streaming';
}

export function selectHasContent(state: WorkbenchState): boolean {
  return state.timeline.length > 0;
}

/**
 * 右栏「本次素材」的数据源。
 *
 * 优先用输入区还在手上的素材（还没发出去时能看到马上要喂什么）；
 * 发出去之后输入框就清空了，这时候先看会话自带的素材（打开历史会话也有），
 * 再回落到最近一次 file.list 的结果——它记着这轮真正读到的文件名和字数。
 */
export function selectMaterials(state: WorkbenchState): UploadItem[] {
  if (state.uploads.length > 0) return state.uploads;
  if (state.threadUploads.length > 0) return state.threadUploads;

  for (let index = state.timeline.length - 1; index >= 0; index -= 1) {
    const item = state.timeline[index];
    if (item.kind !== 'tool' || item.tool.tool !== 'file.list') continue;
    const files = item.tool.output?.files;
    if (!Array.isArray(files)) continue;
    return files.flatMap((raw, fileIndex) => {
      const record = (raw ?? {}) as { filename?: string; chars?: number; ext?: string };
      if (!record.filename) return [];
      return [
        {
          local_id: `run-${fileIndex}-${record.filename}`,
          filename: record.filename,
          size: 0,
          status: 'parsed' as const,
          chars: record.chars,
          ext: record.ext,
          error: null,
        },
      ];
    });
  }
  return [];
}
