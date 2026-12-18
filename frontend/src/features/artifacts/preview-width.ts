/** 右栏预览展开宽度：三档逻辑 px + localStorage 持久化（跨会话记住用户选择）。
 *  数值只在内部与存储里使用，界面按钮只展示「紧凑 / 标准 / 宽屏」文字，
 *  不把逻辑 px 数字暴露给用户。 */
export type PreviewPanelWidth = 480 | 560 | 620;

export const PREVIEW_WIDTH_OPTIONS: ReadonlyArray<{
  value: PreviewPanelWidth;
  label: string;
}> = [
  { value: 480, label: '紧凑' },
  { value: 560, label: '标准' },
  { value: 620, label: '宽屏' },
];

export const PREVIEW_WIDTH_STORAGE_KEY = 'oa.previewWidth';
export const DEFAULT_PREVIEW_WIDTH: PreviewPanelWidth = 560;

/** 右栏未进入预览时的默认宽度（逻辑 px），与 w-panel 的 288px 一致。 */
export const PREVIEW_REST_WIDTH = 288;
/** 右栏展开/缩回与三档宽度切换的统一动效时长（毫秒）。 */
export const PREVIEW_SLIDE_MS = 320;
/** 动画结束后再多等一小段，确保 CSS 过渡、收尾状态与内容切换都错开动画帧。 */
export const PREVIEW_SLIDE_SETTLE_MS = PREVIEW_SLIDE_MS + 60;
/** 标准缓动：轻起步 → 中段顺滑加速 → 末尾柔和收住，避免前段猛冲后段拖着走。 */
export const PREVIEW_SLIDE_EASING = 'cubic-bezier(0.4, 0, 0.2, 1)';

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