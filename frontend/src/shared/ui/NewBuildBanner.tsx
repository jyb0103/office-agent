import { useEffect, useState } from 'react';
import { onDistUpdate, startDistWatch } from '../lib/dist-freshness';
import { IconRefresh } from './Icons';
import type { DistUpdate } from '../lib/dist-freshness';

/**
 * 「服务端已经重新构建了，这个页面还跑着旧 JS」的提示。
 *
 * 与顶部居中的 `StaleBuildBanner` 区分开：那条说的是**源码/产物/进程**三者对不上，
 * 要人去 build 或重启；这条说的是**产物已经是新的**，只需要刷新一下页面。
 * 放在右上角：右下角是 toast 的地盘，那条位置会和「已是最新构建」这类提示叠住。
 */
export function NewBuildBanner() {
  const [info, setInfo] = useState<DistUpdate | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => onDistUpdate((detail) => setInfo(detail)), []);
  // 定时巡检：首屏 25s 后一次，之后每 10 分钟，切回窗口时补一次
  useEffect(() => startDistWatch(), []);

  if (!info?.hasUpdate || dismissed) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="new-build-banner"
      className="banner-in fixed right-4 z-40 w-[min(360px,calc(100vw-32px))] rounded-card border border-brand-line bg-surface px-3.5 py-3 text-ink shadow-pop"
      style={{ top: 'calc(var(--titlebar-h, 0px) + 14px)' }}
    >
      <div className="flex items-start gap-2.5">
        <span className="mt-[1px] shrink-0 text-brand">
          <IconRefresh size={16} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-body font-medium">界面有新版本</p>
          <p className="mt-1 text-caption leading-relaxed text-ink-soft">
            {info.reloadHint || '刷新页面即可加载最新构建'}
            {info.latestBuild ? `（构建 ${info.latestBuild}）` : ''}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            className="rounded-control border border-transparent bg-brand-solid px-2 py-1 text-caption font-semibold text-white transition-colors hover:bg-brand-solid-hover"
            onClick={() => window.location.reload()}
          >
            刷新
          </button>
          <button
            type="button"
            aria-label="稍后再说"
            className="rounded-control px-1.5 py-1 text-caption text-faint transition-colors hover:bg-surface-hover hover:text-ink"
            onClick={() => setDismissed(true)}
          >
            稍后
          </button>
        </div>
      </div>
    </div>
  );
}
