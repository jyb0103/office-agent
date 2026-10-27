import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './app/App';
import { initTheme } from './shared/lib/theme';
import './styles/tokens.css';

// 首屏渲染前定好主题与缩放，避免浅色闪一下再切深色
initTheme();

const container = document.getElementById('root');
if (!container) {
  throw new Error('root element not found');
}

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

/**
 * 注册 Service Worker：安装成桌面端的前提（浏览器要求有 SW + manifest 才允许安装）。
 *
 * 开发态也注册：不然在 localhost 上看不到「一键安装」，无从验证。
 * sw.js 里对 /src/、/@vite、HMR 带 ?t= 的请求一律直连不缓存，改代码照样即时生效。
 */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js').catch(() => {
      /* 注册失败（隐私模式 / 老浏览器）：安装入口自动回落到手动指引 */
    });
  });
}
