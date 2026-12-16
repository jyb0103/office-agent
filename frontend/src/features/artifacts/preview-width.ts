/** 右栏预览展开宽度：三档逻辑 px + localStorage 持久化（跨会话记住用户选择）。 */
export type PreviewPanelWidth = 480 | 560 | 620;

export const PREVIEW_WIDTH_OPTIONS: ReadonlyArray<{
  value: PreviewPanelWidth;
  label: string;
}> = [
  { value: 480, label: '紧凑 480' },
  { value: 560, label: '标准 560' },
  { value: 620, label: '宽屏 620' },
];

export const PREVIEW_WIDTH_STORAGE_KEY = 'oa.previewWidth';
export const DEFAULT_PREVIEW_WIDTH: PreviewPanelWidth = 560;

/** 读用户上次选定的展开宽度；存储不可用或值非法时回到默认 560。 */
export function readPreviewWidth(): PreviewPanelWidth {
  try {
    const raw = window.localStorage.getItem(PREVIEW_WIDTH_STORAGE_KEY);
    const value = Number(raw);
    if (value === 480 || value === 560 || value === 620) return value;
  } catch {
    // 无痕模式 / 禁用存储：静默回退默认档
  }
  return DEFAULT_PREVIEW_WIDTH;
}

export function writePreviewWidth(width: PreviewPanelWidth): void {
  try {
    window.localStorage.setItem(PREVIEW_WIDTH_STORAGE_KEY, String(width));
  } catch {
    // 不影响预览本身
  }
}