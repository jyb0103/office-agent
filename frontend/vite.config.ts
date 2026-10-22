import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // 默认代理到本地 8000；联调时可用 VITE_API_TARGET 指向别的后端端口。
  const env = loadEnv(mode, '.', '');
  const apiTarget = env.VITE_API_TARGET || 'http://127.0.0.1:8000';

  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      proxy: {
        // 所有 /api 请求（含 SSE）都走这里。
        // timeout/proxyTimeout 置 0：SSE 连接要长时间保持（运行中 + 审批挂起 180s）。
        // Accept-Encoding: identity：不让中间层压缩/缓冲事件流。
        '/api': {
          target: apiTarget,
          changeOrigin: true,
          timeout: 0,
          proxyTimeout: 0,
          headers: {
            'Accept-Encoding': 'identity',
          },
        },
      },
    },
  };
});
