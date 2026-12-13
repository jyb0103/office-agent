/**
 * 前端构建新鲜度：页面已经加载了新构建的 JS，还是还挂在旧的那份上？
 *
 * 与 `build-info.ts` 的分工：
 * - `build-info` 比的是 **git 提交**（源码 → 产物 → 后端进程），回答「我是不是没重新构建」；
 * - 这里比的是 **dist 的构建号**（`assets/index-<hash>.js`），回答「产物已经换新了，
 *   但这个还开着的页面有没有跟上」。
 *
 * 后者才是「网页定期更新」的落点：本机部署里 `npm run build` 之后，后端托管的就是新
 * 文件；已经开着的窗口不会自己重新加载，所以要定期问一次 `/update/check`。
 *
 * 只在能拿到 `index-*.js` 时判断（vite 开发态没有这个文件，直接跳过，免得天天误报）。
 */
import { API_V1_BASE } from '../config/runtime';

export const DIST_UPDATE_EVENT = 'office-agent:dist-update';

const ASSET_RE = /\/assets\/index-([A-Za-z0-9_-]+)\.js/;

export interface DistUpdate {
  hasUpdate: boolean;
  /** 服务端 dist 的构建号（前 8 位）；空串表示没构建 */
  latestBuild: string;
  notes: string;
  reloadHint: string;
}

/** 当前页面实际加载的主包 hash；取不到返回空串。 */
export function currentAssetBuild(): string {
  if (typeof performance === 'undefined' || !performance.getEntriesByType) return '';
  const entries = performance.getEntriesByType('resource') as PerformanceResourceTiming[];
  for (const entry of entries) {
    const match = ASSET_RE.exec(entry.name);
    if (match) return match[1] ?? '';
  }
  return '';
}

function emit(info: DistUpdate): void {
  if (typeof window === 'undefined' || !info.hasUpdate) return;
  window.dispatchEvent(new CustomEvent<DistUpdate>(DIST_UPDATE_EVENT, { detail: info }));
}

/** 订阅「服务端换新构建了」，返回退订函数。 */
export function onDistUpdate(handler: (info: DistUpdate) => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<DistUpdate>).detail;
    if (detail?.hasUpdate) handler(detail);
  };
  window.addEventListener(DIST_UPDATE_EVENT, listener);
  return () => window.removeEventListener(DIST_UPDATE_EVENT, listener);
}

/**
 * 问一次后端：我这份构建是不是落后了。
 *
 * 返回 null 表示「这次判断不了」（开发态、网络失败）——调用方据此**不要**提示任何东西。
 */
export async function probeDistFreshness(timeoutMs = 4000): Promise<DistUpdate | null> {
  const build = currentAssetBuild();
  if (!build) return null;
  if (typeof fetch !== 'function') return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(
      `${API_V1_BASE}/update/check?current_build=${encodeURIComponent(build)}`,
      { headers: { Accept: 'application/json' }, signal: controller.signal, cache: 'no-store' },
    );
    if (!response.ok) return null;
    const payload = (await response.json()) as {
      has_update?: boolean;
      latest_build?: string;
      notes?: string;
      reload_hint?: string;
    };
    const info: DistUpdate = {
      hasUpdate: Boolean(payload.has_update),
      latestBuild: String(payload.latest_build ?? ''),
      notes: String(payload.notes ?? ''),
      reloadHint: String(payload.reload_hint ?? ''),
    };
    emit(info);
    return info;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * 定期巡检：首屏稍等一会儿（别和启动时的其它请求抢），之后每 10 分钟一次，
 * 窗口重新回到前台时也补一次（用户切回来最该看到「有新版本」）。
 */
export function startDistWatch(options: { delayMs?: number; intervalMs?: number } = {}): () => void {
  if (typeof window === 'undefined') return () => {};
  const { delayMs = 25_000, intervalMs = 10 * 60 * 1000 } = options;
  const tick = () => {
    void probeDistFreshness();
  };
  const first = window.setTimeout(tick, delayMs);
  const interval = window.setInterval(tick, intervalMs);
  const onVisible = () => {
    if (document.visibilityState === 'visible') tick();
  };
  document.addEventListener('visibilitychange', onVisible);
  return () => {
    window.clearTimeout(first);
    window.clearInterval(interval);
    document.removeEventListener('visibilitychange', onVisible);
  };
}
