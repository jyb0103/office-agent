/**
 * 推理强度：只暴露 DeepSeek `reasoning_effort` 真正支持的三个档位（low / high / max）。
 *
 * 旧版本存过四档（medium），读到时按 high 处理——DeepSeek 会把 medium 映射到 high，
 * 保留 medium 按钮只会让「中」和「高」看起来是两个选项、实际效果却一样。
 * 本机偏好只是 UI 记忆，真正生效靠随每轮请求发送的 `reasoning_effort` 字段。
 */
export type ReasoningEffort = 'low' | 'high' | 'max';

export const REASONING_EFFORT_KEY = 'oa:reasoning-effort';

export const REASONING_EFFORTS: { key: ReasoningEffort; label: string; note: string }[] = [
  { key: 'low', label: '低', note: '默认' },
  { key: 'high', label: '高', note: '更细' },
  { key: 'max', label: '极高', note: '最细' },
];

export function readReasoningEffort(): ReasoningEffort {
  try {
    const saved = window.localStorage.getItem(REASONING_EFFORT_KEY);
    if (saved === 'low' || saved === 'high' || saved === 'max') return saved;
    if (saved === 'medium') return 'high';
  } catch {
    // 隐私模式 / 禁用 localStorage：退回默认，不影响面板使用
  }
  return 'low';
}

export function writeReasoningEffort(effort: ReasoningEffort): void {
  try {
    window.localStorage.setItem(REASONING_EFFORT_KEY, effort);
  } catch {
    // 存不下也不影响本次选择
  }
}