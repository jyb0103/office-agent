/**
 * 页面语言固定为纯中文。
 *
 * 之前的中英运行时切换（字典替换、动态翻译、MutationObserver）已移除：
 * 双语切换与浏览器自动翻译容易互相改写文本，已按需求统一为纯中文界面。
 * 这里保留最小接口（getLang / setLang / t / useLang / initI18n），
 * 避免其它组件的导入路径失效。
 */
import { useSyncExternalStore } from 'react';

export type Lang = 'zh' | 'en';

const listeners = new Set<() => void>();

export function getLang(): Lang {
  return 'zh';
}

/** 已固定为纯中文：保留空实现，忽略任何切换语言的调用。 */
export function setLang(next: Lang): void {
  void next;
}

/** 固定返回中文原文。 */
export function t(zh: string): string {
  return zh;
}

export function initI18n(): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  root.lang = 'zh-CN';
  root.setAttribute('translate', 'no');
  root.classList.add('notranslate');
  document.title = 'Office Agent · 工作台';
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, getLang, () => 'zh' as Lang);
}