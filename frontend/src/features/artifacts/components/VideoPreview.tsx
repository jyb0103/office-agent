import { useCallback, useEffect, useRef, useState } from 'react';
import {
  IconCollapse,
  IconExpand,
  IconPause,
  IconPlay,
  IconRotate,
  IconVolume,
} from '../../../shared/ui/Icons';

/**
 * 预览里的视频播放器。
 *
 * ## 为什么不用原生 `controls`
 *
 * 原生控制条画在 `<video>` 盒子底部。竖版片子（1080×1920）在半窗口里按原始比例
 * 撑高后，控制条掉到可视区外，用户必须把弹窗滚到底才看得见——于是「点一下画面
 * 能播，却找不到暂停键」。
 *
 * ## 但不能因此把原生那套功能丢掉（2026-12-12 用户反馈）
 *
 * 第一版只用自定义控件换掉了控制条，全屏、画中画、倍速、音量跟着一起没了，
 * 用户原话是「我记得原来不是有全屏显示图标，画中画图标，播放速度等」。
 * 现在这些全部按原生那套补回来：
 *
 * - 底部条：播放/暂停 · 时间 · 进度 · **倍速** · **音量** · **画中画** · **全屏**
 * - 中央启停键：只在指针进入时出现；播放结束换成「重播」
 * - 全屏作用在**容器**上而不是 `<video>` 上，否则自定义控件会被全屏挡在外面
 *
 * ## 控件显隐（用户说「图标固定死了」）
 *
 * 指针停 2.4 秒后收起控件；**播放中**才收，暂停时留着，否则用户找不到播放入口。
 * 指针一进入就重新显形。这一条比原生控制条更积极一点：原生的淡出要等 3 秒，
 * 而这支片只有 15 秒，控件挂太久会一直压着字幕。
 */
const RATES = [1, 1.25, 1.5, 2, 0.75];
const HIDE_DELAY_MS = 2400;

function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
  const total = Math.floor(seconds);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${minutes}:${String(rest).padStart(2, '0')}`;
}

/** 画中画图标：Icons.tsx 里没有，只有播放器用得上，就地画一个。 */
function IconPip({ size = 15 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" aria-hidden>
      <rect
        x="1.4"
        y="2.6"
        width="13.2"
        height="10.8"
        rx="1.8"
        stroke="currentColor"
        strokeWidth="1.2"
      />
      <rect x="8.2" y="8.1" width="5.1" height="3.8" rx="1" fill="currentColor" />
    </svg>
  );
}

export function VideoPreview({
  src,
  label,
  onRatioChange,
}: {
  src: string;
  label: string;
  /** 片子比例变了就告诉外面（外面可能还想拿它排版） */
  onRatioChange?: (ratio: number) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const shellRef = useRef<HTMLDivElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const hideTimer = useRef<number | null>(null);

  /**
   * 舞台尺寸自己算，不交给 CSS：按片子比例在宿主可用区里求**内接矩形**（contain）。
   *
   * 2026-12-18 用户反馈：竖版 9:16 视频在放大预览里被 `object-fit: cover` 裁得只剩中间
   * 一条，人物脸部都截断了；窗口一放大更严重。所以这里改回按真实比例内接：
   * - 宽高永远按 `videoWidth / videoHeight` 等比算，绝不拉伸、绝不裁切；
   * - 宿主尺寸变化由 ResizeObserver 跟随（拖窗口 / 拖右栏 / 弹窗改尺寸都自适应）；
   * - 进了全屏（shell.requestFullscreen）后宿主的尺寸不再变化，改用 window 尺寸算，
   *   此时 shell 铺满屏幕、<video> 居中按内接矩形显示。
   */
  const [ratio, setRatio] = useState(16 / 9);
  const [avail, setAvail] = useState({ w: 0, h: 0 });
  const [viewport, setViewport] = useState({ w: 0, h: 0 });
  const [isFull, setIsFull] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const update = () => {
      const style = getComputedStyle(host);
      const padX = (parseFloat(style.paddingLeft) || 0) + (parseFloat(style.paddingRight) || 0);
      const padY = (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
      setAvail({ w: Math.max(0, host.clientWidth - padX), h: Math.max(0, host.clientHeight - padY) });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(host);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const update = () => setViewport({ w: window.innerWidth, h: window.innerHeight });
    update();
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);

  const space = isFull ? viewport : avail;
  const fits = space.w > 4 && space.h > 4;
  const box = fits
    ? space.w / space.h > ratio
      ? { width: Math.max(1, Math.floor(space.h * ratio)), height: Math.floor(space.h) }
      : { width: Math.floor(space.w), height: Math.max(1, Math.floor(space.w / ratio)) }
    : null;
  /** 非全屏：shell 就是视频盒子（严丝合缝，没有黑边）；全屏：shell 铺满屏幕，盒子给 <video>。 */
  const shellBox = isFull ? null : box;
  const videoBox = isFull ? box : null;

  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [scrubbing, setScrubbing] = useState(false);
  const [ended, setEnded] = useState(false);
  /** 控件是否醒着。暂停时永远醒着，见文件头注释。 */
  const [awake, setAwake] = useState(true);
  const [rate, setRate] = useState(1);
  const [muted, setMuted] = useState(false);
  const [volume, setVolume] = useState(1);

  const wake = useCallback(() => {
    setAwake(true);
    if (hideTimer.current !== null) window.clearTimeout(hideTimer.current);
    hideTimer.current = window.setTimeout(() => {
      // 只收「播放中」的控件：暂停时收掉等于把播放键藏起来
      if (videoRef.current && !videoRef.current.paused) setAwake(false);
    }, HIDE_DELAY_MS);
  }, []);

  useEffect(
    () => () => {
      if (hideTimer.current !== null) window.clearTimeout(hideTimer.current);
    },
    [],
  );

  // 全屏状态跟着浏览器走：用户按 Esc 退出时按钮图标要跟着变回去
  useEffect(() => {
    const onChange = () => setIsFull(document.fullscreenElement === shellRef.current);
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  const toggle = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (video.ended) {
      video.currentTime = 0;
      setEnded(false);
    }
    if (video.paused) {
      // play() 返回 promise：自动播放策略拦下时不该冒未处理 rejection
      void video.play().catch(() => setPlaying(false));
      wake();
    } else {
      video.pause();
    }
  }, [wake]);

  // 空格 = 播放/暂停。
  //
  // 挂在 `<video>` 上的 onKeyDown 只有视频自己拿到焦点才生效，而弹窗打开时焦点
  // 落在弹窗容器上——所以那条路从来没被走过，用户按空格一直没反应。
  // 挂到 window 才在整块预览里都管用；焦点在按钮/输入框/下拉上时交回原生，
  // 否则「按空格激活按钮」会被这里吞掉。
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== ' ' && event.code !== 'Space') return;
      const tag = (event.target as HTMLElement | null)?.tagName;
      if (tag === 'BUTTON' || tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      event.preventDefault();
      toggle();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [toggle]);

  const seekByClientX = useCallback((clientX: number) => {    const bar = barRef.current;
    const video = videoRef.current;
    if (!bar || !video || !Number.isFinite(video.duration) || video.duration <= 0) return;
    const rect = bar.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    video.currentTime = ratio * video.duration;
    setCurrent(video.currentTime);
    setEnded(false);
  }, []);

  const nudge = useCallback((delta: number) => {
    const video = videoRef.current;
    if (!video || !Number.isFinite(video.duration)) return;
    video.currentTime = Math.min(video.duration, Math.max(0, video.currentTime + delta));
    setCurrent(video.currentTime);
    setEnded(false);
    wake();
  }, [wake]);

  const cycleRate = () => {
    const video = videoRef.current;
    const index = RATES.indexOf(rate);
    const next = RATES[(index + 1) % RATES.length] ?? 1;
    if (video) video.playbackRate = next;
    setRate(next);
  };

  const applyVolume = (value: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.volume = value;
    video.muted = value === 0 ? true : muted && value > 0 ? false : video.muted;
    setVolume(value);
    setMuted(video.muted);
  };

  const toggleMute = () => {
    const video = videoRef.current;
    if (!video) return;
    video.muted = !video.muted;
    setMuted(video.muted);
    if (!video.muted && video.volume === 0) {
      video.volume = 1;
      setVolume(1);
    }
  };

  const togglePip = async () => {
    const video = videoRef.current;
    if (!video) return;
    try {
      if (document.pictureInPictureElement) await document.exitPictureInPicture();
      else await video.requestPictureInPicture();
    } catch {
      // 不支持画中画（或被策略拦下）时静默失败，别弹错误打断观看
    }
  };

  const toggleFull = async () => {
    const shell = shellRef.current;
    if (!shell) return;
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await shell.requestFullscreen();
    } catch {
      // 全屏被拒（比如权限策略）时保持原状
    }
  };

  const percent = duration > 0 ? Math.min(100, (current / duration) * 100) : 0;
  const shown = awake || !playing;
  const fade = shown ? 'opacity-100' : 'opacity-0';
  const pointer = shown ? 'pointer-events-auto' : 'pointer-events-none';
  // 中央键与底部条分开算：播放中它只会挡住画面，而底部已经有暂停键了。
  // 只有「暂停」和「播完」两种状态下它才该出现。
  const centerShown = shown && (!playing || ended);
  const centerFade = centerShown ? 'opacity-100' : 'opacity-0';
  const centerPointer = centerShown ? 'pointer-events-auto' : 'pointer-events-none';

  return (
    <div ref={hostRef} className="flex h-full w-full items-center justify-center">
      <div
        ref={shellRef}
        onPointerMove={wake}
        onPointerLeave={() => {
          if (hideTimer.current !== null) window.clearTimeout(hideTimer.current);
          if (videoRef.current && !videoRef.current.paused) setAwake(false);
        }}
        style={shellBox ?? undefined}
        className={`group relative flex items-center justify-center overflow-hidden bg-black ${
          shellBox ? '' : 'h-full w-full'
        }`}
      >
      <video
        ref={videoRef}
        src={src}
        playsInline
        preload="metadata"
        tabIndex={0}
        aria-label={`${label} 视频预览`}
        style={videoBox ?? undefined}
        className={`cursor-pointer bg-black object-contain outline-none ${
          videoBox ? '' : 'h-full w-full'
        }`}
        onClick={toggle}
        onKeyDown={(event) => {
          const key = event.key.toLowerCase();
          if (event.key === ' ' || event.key === 'Enter') {
            event.preventDefault();
            toggle();
          } else if (event.key === 'ArrowLeft') {
            event.preventDefault();
            nudge(-5);
          } else if (event.key === 'ArrowRight') {
            event.preventDefault();
            nudge(5);
          } else if (key === 'f') {
            event.preventDefault();
            void toggleFull();
          } else if (key === 'm') {
            event.preventDefault();
            toggleMute();
          }
        }}
        onPlay={() => {
          setPlaying(true);
          setEnded(false);
          wake();
        }}
        onPause={() => setPlaying(false)}
        onEnded={() => {
          setPlaying(false);
          setEnded(true);
        }}
        onTimeUpdate={(event) => {
          const video = event.currentTarget;
          if (!scrubbing) setCurrent(video.currentTime);
        }}
        onLoadedMetadata={(event) => {
          const video = event.currentTarget;
          setDuration(video.duration);
          video.playbackRate = rate;
          video.volume = volume;
          video.muted = muted;
          if (video.videoWidth > 0 && video.videoHeight > 0) {
            const next = video.videoWidth / video.videoHeight;
            setRatio(next);
            onRatioChange?.(next);
          }
        }}
      >
        <track kind="captions" />
        你的浏览器不支持视频预览，请下载后查看。
      </video>

      {/* 中央键：只在指针进入时出现；播放结束后换成「重播」。
          以前暂停时常显一个大圆，正好压在画面中间——用户原话「固定死了」。 */}
      <button
        type="button"
        onClick={toggle}
        aria-label={ended ? '重播' : playing ? '暂停' : '播放'}
        className={`absolute left-1/2 top-1/2 grid h-14 w-14 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-black/55 text-white ring-1 ring-white/25 backdrop-blur-[2px] transition-opacity duration-150 hover:bg-black/75 hover:ring-white/40 ${centerFade} ${centerPointer}`}
      >
        {ended ? <IconRotate size={22} /> : playing ? <IconPause size={22} /> : <IconPlay size={22} />}
      </button>

      {/* 底部条：渐变托底，控件浮在容器底部而不是视频盒子底部 */}
      <div
        className={`absolute inset-x-0 bottom-0 flex h-11 items-center gap-2 bg-gradient-to-t from-black/85 via-black/45 to-transparent px-3 transition-opacity duration-150 ${fade} ${pointer}`}
      >
        <button
          type="button"
          onClick={toggle}
          aria-label={ended ? '重播' : playing ? '暂停' : '播放'}
          className="grid h-6 w-6 shrink-0 place-items-center rounded-full text-white/90 transition-colors hover:bg-white/15 hover:text-white"
        >
          {ended ? (
            <IconRotate size={14} />
          ) : playing ? (
            <IconPause size={14} />
          ) : (
            <IconPlay size={14} />
          )}
        </button>

        <span className="shrink-0 text-[11px] tabular-nums text-white/85">
          {formatTime(current)}
        </span>

        <div
          ref={barRef}
          role="slider"
          aria-label="播放进度"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(current)}
          tabIndex={0}
          onPointerDown={(event) => {
            event.currentTarget.setPointerCapture(event.pointerId);
            setScrubbing(true);
            seekByClientX(event.clientX);
          }}
          onPointerMove={(event) => {
            if (scrubbing) seekByClientX(event.clientX);
          }}
          onPointerUp={(event) => {
            event.currentTarget.releasePointerCapture(event.pointerId);
            setScrubbing(false);
          }}
          onPointerCancel={() => setScrubbing(false)}
          onKeyDown={(event) => {
            if (event.key === 'ArrowLeft') {
              event.preventDefault();
              nudge(-5);
            } else if (event.key === 'ArrowRight') {
              event.preventDefault();
              nudge(5);
            }
          }}
          className="group/bar relative h-4 min-w-0 flex-1 cursor-pointer touch-none outline-none"
        >
          <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-white/25">
            <div
              className="h-full rounded-full bg-white transition-[width] duration-75"
              style={{ width: `${percent}%` }}
            />
          </div>
          <span
            aria-hidden
            className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white opacity-0 shadow transition-opacity group-hover/bar:opacity-100"
            style={{ left: `${percent}%` }}
          />
        </div>

        <span className="shrink-0 text-[11px] tabular-nums text-white/85">
          {formatTime(duration)}
        </span>

        {/* 倍速：点一下换下一档，按钮文字就是当前速度，不用展开菜单 */}
        <button
          type="button"
          onClick={cycleRate}
          aria-label={`播放速度 ${rate} 倍，点一下切换`}
          className="shrink-0 rounded px-1 text-[11px] font-medium tabular-nums text-white/85 transition-colors hover:bg-white/15 hover:text-white"
        >
          {String(rate)}×
        </button>

        {/* 音量：图标管静音，滑条管大小 */}
        <div className="group/vol flex shrink-0 items-center">
          <button
            type="button"
            onClick={toggleMute}
            aria-label={muted || volume === 0 ? '取消静音' : '静音'}
            className="relative grid h-6 w-6 place-items-center rounded-full text-white/90 transition-colors hover:bg-white/15 hover:text-white"
          >
            <IconVolume size={14} />
            {(muted || volume === 0) && (
              <span aria-hidden className="pointer-events-none absolute h-3 w-[1.5px] rotate-45 bg-white" />
            )}
          </button>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={muted ? 0 : volume}
            onChange={(event) => applyVolume(Number(event.target.value))}
            aria-label="音量"
            className="h-1 w-0 cursor-pointer accent-white opacity-0 transition-all duration-150 group-hover/vol:w-16 group-hover/vol:opacity-100"
          />
        </div>

        <button
          type="button"
          onClick={() => void togglePip()}
          aria-label="画中画"
          title="画中画"
          className="grid h-6 w-6 shrink-0 place-items-center rounded-full text-white/90 transition-colors hover:bg-white/15 hover:text-white"
        >
          <IconPip size={14} />
        </button>

        <button
          type="button"
          onClick={() => void toggleFull()}
          aria-label={isFull ? '退出全屏' : '全屏'}
          title={isFull ? '退出全屏（F）' : '全屏（F）'}
          className="grid h-6 w-6 shrink-0 place-items-center rounded-full text-white/90 transition-colors hover:bg-white/15 hover:text-white"
        >
          {isFull ? <IconCollapse size={14} /> : <IconExpand size={14} />}
        </button>
      </div>
      </div>
    </div>
  );
}
