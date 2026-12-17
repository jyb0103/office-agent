import { useState } from 'react';
import { useCycle } from './useCycle';

/**
 * 「图片 / 录音 / 文档」三块投料口，右边是读完之后的读数。
 * 不是截图里的一句「支持多模态」，而是把「它到底读到了什么」摆出来。
 */

const PROBES = [
  {
    id: 'image',
    label: '图片',
    file: '会场照片.png · 1920×1080',
    tone: 'blue',
    reads: [
      ['尺寸', '1920 × 1080'],
      ['主色', '#2F6BFF · 占 41%'],
      ['画面文字', '12 行，已识别'],
    ],
  },
  {
    id: 'audio',
    label: '录音',
    file: '评审会.m4a · 03:41',
    tone: 'purple',
    reads: [
      ['时长', '3 分 41 秒'],
      ['转写', '1,240 字'],
      ['说话人', '2 位，已分段'],
    ],
  },
  {
    id: 'doc',
    label: '文档',
    file: '需求说明.pdf · 8 页',
    tone: 'green',
    reads: [
      ['页数', '8 页'],
      ['抽正文', '24 段'],
      ['表格', '3 个，已还原'],
    ],
  },
] as const;

const STEP_MS = 2600;

interface Props {
  playing: boolean;
}

export function MultimodalProbe({ playing }: Props) {
  const [pinned, setPinned] = useState<number | null>(null);
  const t = useCycle(STEP_MS * PROBES.length, playing && pinned === null);
  const active = pinned ?? Math.floor(t / STEP_MS) % PROBES.length;
  const current = PROBES[active] ?? PROBES[0];

  return (
    <div className="oa-vis oa-vis-probe">
      <div className="oa-vis-bar">
        <span className="oa-vis-bar-title">素材解析</span>
        <span className="oa-vis-bar-meta">单次 20 MB 文档 / 200 MB 音视频</span>
      </div>

      <div className="oa-vis-tiles" role="tablist" aria-label="素材类型">
        {PROBES.map((probe, index) => (
          <button
            key={probe.id}
            type="button"
            role="tab"
            aria-selected={index === active}
            className="oa-vis-tile"
            data-tone={probe.tone}
            data-active={index === active || undefined}
            onPointerEnter={() => setPinned(index)}
            onPointerLeave={() => setPinned(null)}
            onFocus={() => setPinned(index)}
            onBlur={() => setPinned(null)}
          >
            <span className="oa-vis-tile-art" data-art={probe.id} aria-hidden="true">
              {probe.id === 'audio'
                ? Array.from({ length: 9 }, (_, bar) => <i key={bar} style={{ height: `${28 + ((bar * 37) % 62)}%` }} />)
                : [0, 1, 2].map((line) => <i key={line} />)}
            </span>
            <span className="oa-vis-tile-name">{probe.label}</span>
            <span className="oa-vis-tile-file">{probe.file}</span>
          </button>
        ))}
      </div>

      <dl className="oa-vis-reads">
        {current.reads.map(([key, value]) => (
          <div key={key} className="oa-vis-read">
            <dt>{key}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>

      <p className="oa-vis-hint">看懂了再动手，不猜</p>
    </div>
  );
}