import { useEffect, useState } from 'react';
import { BUILD_ID, onStaleBuild, probeBuildFreshness } from '../lib/build-info';
import { IconRefresh } from './Icons';

/**
 * 「你看到的是旧构建」提示条。
 *
 * 为什么需要它：前端产物（`frontend/dist`）和 exe 都不进版本库，`git pull` 之后不重新构建，
 * 本地跑起来就是上一版界面——底部还挂着早就删掉的身份卡、项目区没有折叠箭头。用户看到的
 * 是「样式变差了」，其实是跑的不是这份代码。只靠文档提醒靠不住，所以让界面自己比对：
 * 前端构建号（注入的 git sha）vs 后端 `/api/v1/health.git_sha`，不一致就明说，并给一个刷新按钮。
 *
 * 同一份仓库、正常构建的情况下两者必然相等，日常不会出现这条提示。
 */
export function StaleBuildBanner() {
  const [stale, setStale] = useState<{ frontend: string; backend: string } | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => onStaleBuild((detail) => setStale(detail)), []);

  // 首屏对一次就够：这条提示不会自己变来变去，用户切回窗口时再看一次也无害
  useEffect(() => {
    void probeBuildFreshness();
    const onVisible = () => {
      if (document.visibilityState === 'visible') void probeBuildFreshness();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, []);

  if (!stale || dismissed) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="stale-build-banner"
      className="rise-in fixed left-1/2 z-40 w-[min(560px,calc(100vw-32px))] -translate-x-1/2 rounded-card border border-warn-line bg-warn-soft px-3.5 py-3 text-ink shadow-pop"
      style={{ top: 'calc(var(--titlebar-h, 0px) + 12px)' }}
    >
      <div className="flex items-start gap-2.5">
        <span className="mt-[1px] shrink-0 text-warn">
          <IconRefresh size={16} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-body font-medium">这个窗口跑的是旧版界面</p>
          <p className="mt-1 text-caption leading-relaxed text-ink-soft">
            前端构建 <span className="font-mono">{stale.frontend}</span>，服务端已经是{' '}
            <span className="font-mono">{stale.backend}</span>。本地改完代码要重新
            <span className="mx-1 rounded-chip bg-surface-soft px-1 py-[1px] font-mono text-[11px] text-ink">
              npm run build
            </span>
            （跑 exe 的话还要重打包），刷新后才会换成新界面。
          </p>
          <p className="mt-1 text-caption text-faint">当前构建：{BUILD_ID}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            className="rounded-control border border-line bg-surface px-2 py-1 text-caption font-medium text-ink transition-colors hover:bg-surface-hover"
            onClick={() => window.location.reload()}
          >
            刷新
          </button>
          <button
            type="button"
            aria-label="忽略旧构建提示"
            className="rounded-control px-1.5 py-1 text-caption text-faint transition-colors hover:bg-surface-hover hover:text-ink"
            onClick={() => setDismissed(true)}
          >
            忽略
          </button>
        </div>
      </div>
    </div>
  );
}
