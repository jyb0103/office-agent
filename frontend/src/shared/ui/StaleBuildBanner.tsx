import { useEffect, useState } from 'react';
import { BUILD_ID, onBuildFresh, onStaleBuild, probeBuildFreshness } from '../lib/build-info';
import { IconRefresh } from './Icons';
import type { BuildMismatch } from '../lib/build-info';
import type { ReactNode } from 'react';

/**
 * 「跑的不是仓库这份代码」提示条。
 *
 * 为什么需要它：前端产物（`frontend/dist`）和 exe 都不进版本库，`git pull` 之后不重新构建，
 * 本地跑起来就是上一版界面——底部还挂着早就删掉的身份卡、项目区没有折叠箭头。用户看到的
 * 是「样式变差了」，其实是跑的不是这份代码。只靠文档提醒靠不住，所以让界面自己比对。
 *
 * 判断依据是**源码内容指纹**（不是 git sha）：sha 会被 amend / filter-branch 这类纯元数据
 * 重写带着变，内容没变也会误报。按 kind 说清是重构建还是重启——后端旧时让人去
 * `npm run build` 是白干。
 *
 * ## 2026-12-18 的两个改动
 *
 * 1. **默认收起成一行**。原来是一整块浮层，直接盖住正在读的那条回复（用户截图里黄条压在
 *    助手消息上）。现在默认只留「一句话 + 按钮」，点「详情」才展开原因和时间。
 * 2. **把两个时间摆出来**。用户「我明明 npm run build 过了」时，光喊「重新 build」等于
 *    把责任推给他——真实情况常常是**构建之后源码又被改了**（比如助手自己又动了两个文件）。
 *    所以只要后端给得出时间，就写清「构建 19:09 · 源码最后改动 19:12」。
 */

const COPY: Record<
  BuildMismatch['kind'],
  { title: string; body: (m: BuildMismatch) => ReactNode; action: 'reload' | 'recheck' }
> = {
  frontend: {
    title: '这个窗口跑的是旧版界面',
    body: () => (
      <>
        界面是在源码改动之前构建的。重新
        <span className="mx-1 rounded-chip bg-surface-soft px-1 py-[1px] font-mono text-[calc(11px*var(--font-scale))] text-ink">
          npm run build
        </span>
        后刷新页面（跑 exe 的话还要重打包），才会换成新界面。
      </>
    ),
    action: 'reload',
  },
  backend: {
    title: '服务端进程还是旧版本',
    body: () => (
      <>
        源码已经改了，但后端进程还在跑启动时那份代码。关掉启动窗口（那个黑窗口）再双击启动器就行，
        前端不用重建。
      </>
    ),
    action: 'recheck',
  },
  both: {
    title: '前端和后端都不是当前源码',
    body: () => (
      <>
        先重新
        <span className="mx-1 rounded-chip bg-surface-soft px-1 py-[1px] font-mono text-[calc(11px*var(--font-scale))] text-ink">
          npm run build
        </span>
        ，再关掉启动窗口重新启动，刷新后就是新界面。
      </>
    ),
    action: 'reload',
  },
};

/** epoch 秒 → `HH:MM`；拿不到时间就返回空串，界面不显示这一段。 */
function clockTime(epochSeconds: number | null | undefined): string {
  if (typeof epochSeconds !== 'number' || !Number.isFinite(epochSeconds) || epochSeconds <= 0) {
    return '';
  }
  const date = new Date(epochSeconds * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function StaleBuildBanner() {
  const [stale, setStale] = useState<BuildMismatch | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => onStaleBuild((detail) => setStale(detail)), []);
  // 后端重启/重新构建后复检对上了：提示条自己收起来，不再挂着等用户点「重新检查」
  useEffect(() => onBuildFresh(() => setStale(null)), []);

  // 首屏对一次就够：这条提示不会自己变来变去，用户切回窗口时再看一次也无害
  useEffect(() => {
    void probeBuildFreshness();
    const onVisible = () => {
      if (document.visibilityState === 'visible') void probeBuildFreshness();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, []);

  // 提示条挂着的时候每 4 秒悄悄复检一次：后端被重启后不用手动点按钮，过几秒它自己消失
  const staleKind = stale?.kind;
  useEffect(() => {
    if (!staleKind || dismissed) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void probeBuildFreshness();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [staleKind, dismissed]);

  if (!stale || dismissed) return null;

  const copy = COPY[stale.kind];
  const builtAt = clockTime(stale.builtAt);
  const srcAt = clockTime(stale.srcAt);
  const timeline =
    builtAt && srcAt ? `构建 ${builtAt} · 源码最后改动 ${srcAt}` : builtAt ? `构建 ${builtAt}` : '';

  /** 后端旧的话刷新页面没有意义：就地再问一次健康检查，对上了就自己收起来。 */
  const recheck = async () => {
    const stillStale = await probeBuildFreshness();
    if (!stillStale) setStale(null);
  };

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="stale-build-banner"
      className="banner-in fixed left-1/2 z-40 w-[min(560px,calc(100vw-32px))] -translate-x-1/2 rounded-card border border-warn-line bg-warn-soft px-3.5 py-2 text-ink shadow-pop"
      style={{ top: 'calc(var(--titlebar-h, 0px) + 12px)' }}
    >
      <div className="flex items-center gap-2.5">
        <span className="shrink-0 text-warn">
          <IconRefresh size={16} />
        </span>
        <p className="min-w-0 flex-1 truncate text-body font-medium">{copy.title}</p>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            className="rounded-control border border-line bg-surface px-2 py-1 text-caption font-medium text-ink transition-colors hover:bg-surface-hover"
            onClick={() => {
              if (copy.action === 'reload') window.location.reload();
              else void recheck();
            }}
          >
            {copy.action === 'reload' ? '刷新' : '重新检查'}
          </button>
          <button
            type="button"
            aria-expanded={expanded}
            className="rounded-control px-2 py-1 text-caption text-ink-soft transition-colors hover:bg-surface-hover"
            onClick={() => setExpanded((value) => !value)}
          >
            {expanded ? '收起' : '详情'}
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
      {expanded ? (
        <div className="mt-1.5 border-t border-warn-line/60 pt-1.5">
          <p className="text-caption leading-relaxed text-ink-soft">{copy.body(stale)}</p>
          <p className="mt-1 text-caption text-faint">
            {timeline ? `${timeline} · ` : ''}当前构建：{BUILD_ID}
          </p>
        </div>
      ) : null}
    </div>
  );
}
