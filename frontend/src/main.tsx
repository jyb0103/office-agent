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
