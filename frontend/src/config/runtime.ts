/** 运行时开关（演示/联调）。 */

const params = new URLSearchParams(window.location.search);

/**
 * 本地 mock 事件流：
 * - 显式 `?mock=1` 或 `VITE_MOCK=1` 时启用；
 * - 用与 SSE 完全相同的事件序列驱动同一套 reducer，便于演示兜底与无后端截图。
 */
export const IS_MOCK_MODE = params.get('mock') === '1' || import.meta.env.VITE_MOCK === '1';

/** 后端 base（开发走 Vite 代理；生产由 Nginx 反代）。 */
export const API_BASE = '/api';

/** 非流式请求默认超时。 */
export const REQUEST_TIMEOUT_MS = 15_000;

/** 文件上传超时（解析大文件更慢）。 */
export const UPLOAD_TIMEOUT_MS = 120_000;
