/**
 * 前端构建指纹：让「本地看到的是旧界面」这件事自己说出来。
 *
 * 背景（真实的排错经历）：`frontend/dist` 和打包好的 exe 都在 .gitignore 里，
 * `git pull` 只更新源码。没有重新 `npm run build`（或没重打 exe）时，本地跑起来的
 * 还是上一版界面——底部还挂着早就删掉的卡片、项目区没有折叠箭头，看起来就像
 * 「样式/清晰度坏了」，但代码其实是对的，只是跑的不是这份代码。
 *
 * 所以这里做两件事：
 * 1. 首屏在控制台打一行构建号（`<git sha>-<构建时间>`），肉眼可对；
 * 2. 拉一次 `/api/v1/health`，把前端 sha 和后端 git_sha 比一比，不一致就广播出去，
 *    由 `StaleBuildBanner` 提示「刷新一下」。两者来自同一份仓库时必然一致。
 */
import { API_V1_BASE } from '../config/runtime';

declare const __BUILD_ID__: string;

/** 形如 `60a4d6a-202610292215`；开发态或拿不到 git 时退回 `dev`。 */
export const BUILD_ID: string =
  typeof __BUILD_ID__ === 'string' && __BUILD_ID__.length > 0 ? __BUILD_ID__ : 'dev';

/** 构建时所在的 git 提交（短 sha）。 */
export const BUILD_SHA: string = BUILD_ID.split('-')[0] || 'dev';

export const STALE_BUILD_EVENT = 'office-agent:stale-build';

/**
 * 前端构建是否落后于后端。
 *
 * 只在两边都能确定时才判定：开发态（`dev`）、拿不到 git（`nogit`）、后端 mock（`mock`）
 * 一律算「不落后」——宁可少提示，也不要天天误报。
 * `frontendSha` 默认取本构建，留参数是为了能直接测判定本身。
 */
export function isStaleBuild(
  backendSha: string | null | undefined,
  frontendSha: string = BUILD_SHA,
): boolean {
  const back = (backendSha ?? '').slice(0, 7);
  if (!back || back === 'mock') return false;
  if (frontendSha === 'dev' || frontendSha === 'nogit') return false;
  return back !== frontendSha;
}

/** 首屏在控制台留一行构建号：排查「这是哪一版」时不用猜。 */
export function logBuildInfo(): void {
  if (typeof console === 'undefined') return;
  // eslint-disable-next-line no-console -- 这行就是要给人看见的，不是调试残留
  console.info(
    `%c OA 前端构建 ${BUILD_ID} `,
    'background:#0e7a4a;color:#fff;border-radius:3px;padding:2px 4px;font-size:11px',
  );
}

/** 广播「前端构建落后于后端」，由界面决定怎么提示。 */
export function emitStaleBuild(detail: { frontend: string; backend: string }): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent(STALE_BUILD_EVENT, { detail }));
}

/** 订阅落后提示，返回退订函数（React effect 直接 return 它）。 */
export function onStaleBuild(
  handler: (detail: { frontend: string; backend: string }) => void,
): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<{ frontend: string; backend: string }>).detail;
    if (detail?.backend) handler(detail);
  };
  window.addEventListener(STALE_BUILD_EVENT, listener);
  return () => window.removeEventListener(STALE_BUILD_EVENT, listener);
}

/**
 * 拉一次健康检查，比对构建号。失败静默：服务没起来时另有 ServiceDownBanner 负责，
 * 这里再报一遍只会变成噪声。
 */
export async function probeBuildFreshness(timeoutMs = 4000): Promise<boolean> {
  if (typeof fetch !== 'function') return false;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_V1_BASE}/health`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
      cache: 'no-store',
    });
    if (!response.ok) return false;
    const payload = (await response.json()) as { git_sha?: string };
    const backend = (payload.git_sha ?? '').slice(0, 7);
    if (!isStaleBuild(backend)) return false;
    emitStaleBuild({ frontend: BUILD_SHA, backend });
    return true;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
