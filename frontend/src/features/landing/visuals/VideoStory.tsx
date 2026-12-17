import { useState } from 'react';
import { useCycle } from './useCycle';

/**
 * 视频这块不再塞一个播放器：上面是分镜条 + 播放头，下面是脚本 / 配音 / 字幕三条轨。
 * 想看成片就点「播放成片」，就地换成真的 mp4（页面上唯一保留的视频文件）。
 */

const FILM = '/showcase/card-video.mp4';

const FRAMES = [
  { src: '/showcase/story-2.jpg', at: '00:02', note: '开场' },
  { src: '/showcase/story-12.jpg', at: '00:12', note: '推镜' },
  { src: '/showcase/story-24.jpg', at: '00:24', note: '转场' },
  { src: '/showcase/story-36.jpg', at: '00:36', note: '收尾' },
] as const;

const TRACKS = [
  { label: '脚本', detail: '12 句 · 每句 8 秒内', until: 0.34 },
  { label: '配音', detail: '女声 · 已对齐画面', until: 0.72 },
  { label: '字幕', detail: '18 条 · 压进画面', until: 0.97 },
] as const;

const DURATION_MS = 9000;

interface Props {
  playing: boolean;
}

export function VideoStory({ playing }: Props) {
  const [showFilm, setShowFilm] = useState(false);
  const t = useCycle(DURATION_MS, playing && !showFilm);
  const head = t / DURATION_MS;
  const frameIndex = Math.min(FRAMES.length - 1, Math.floor(head * FRAMES.length));

  return (
    <div className="oa-vis oa-vis-story">
      <div className="oa-vis-bar">
        <span className="oa-vis-bar-title">《太阳为什么东升西落》</span>
        <span className="oa-vis-bar-meta">45s · 1080p · 已压字幕</span>
        <button type="button" className="oa-vis-story-play" onClick={() => setShowFilm((v) => !v)}>
          {showFilm ? '回到分镜' : '播放成片'}
        </button>
      </div>

      {showFilm ? (
        <div className="oa-vis-story-film">
          {/* 字幕是渲染时压进画面的硬字幕，没有独立 text track，所以这里不需要 <track> */}
          {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
          <video src={FILM} poster={FRAMES[0].src} controls autoPlay playsInline preload="metadata" />
        </div>
      ) : (
        <>
          <div className="oa-vis-strip">
            {FRAMES.map((frame, index) => (
              <figure key={frame.src} data-on={index === frameIndex || undefined}>
                <img src={frame.src} alt={`${frame.note}画面，第 ${frame.at} 秒`} loading="lazy" />
                <figcaption>
                  <span>{frame.at}</span>
                  {frame.note}
                </figcaption>
              </figure>
            ))}
            <span className="oa-vis-playhead" style={{ left: `${head * 100}%` }} aria-hidden="true" />
          </div>

          <ul className="oa-vis-tracks">
            {TRACKS.map((track) => {
              const pct = Math.min(1, head / track.until);
              return (
                <li key={track.label}>
                  <span className="oa-vis-track-name">{track.label}</span>
                  <span className="oa-vis-track-bar">
                    <i style={{ width: `${Math.round(pct * 100)}%` }} />
                  </span>
                  <span className="oa-vis-track-detail">{track.detail}</span>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}