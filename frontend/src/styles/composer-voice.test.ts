/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(process.cwd(), 'src/styles/tokens.css'), 'utf8');

describe('语音输入蓝色流光边框', () => {
  const start = css.indexOf('.wb-canvas .wb-composer.composer-voice::after');
  const end = css.indexOf('}', start);
  const ring = css.slice(start, end + 1);
  const keyStart = css.indexOf('@keyframes composer-voice-orbit');
  const keyEnd = css.indexOf('\n}', keyStart);
  const orbit = css.slice(keyStart, keyEnd + 2);

  it('流光画在 ::after 上，避开被 display:none 的 ::before', () => {
    expect(start).toBeGreaterThan(0);
    expect(ring).toContain("content: ''");
    expect(ring).toContain('padding: 3px');
    expect(ring).toContain('conic-gradient');
    expect(ring).toContain('animation: composer-voice-orbit 2.4s linear infinite');
    expect(css).not.toContain('.composer-voice::before');
  });

  it('取消呼吸动画，只保留静态淡蓝外晕', () => {
    expect(css).not.toContain('composer-voice-aura');
    const haloStart = css.indexOf('.wb-canvas .wb-composer.composer-voice {');
    const halo = css.slice(haloStart, css.indexOf('}', haloStart) + 1);
    expect(halo).toContain('animation: none');
    expect(halo).toContain('box-shadow');
  });

  it('2.4s 一圈匀速转动，不再分段快起急停', () => {
    expect(orbit).toContain('0%');
    expect(orbit).toContain('--composer-voice-angle: 0deg');
    expect(orbit).toContain('100%');
    expect(orbit).toContain('--composer-voice-angle: 360deg');
    expect(orbit).not.toContain('cubic-bezier');
    expect(orbit).not.toContain('90deg');
    expect(orbit).not.toContain('180deg');
    expect(orbit).not.toContain('270deg');
  });

  it('减少动效模式同步覆盖 ::after', () => {
    const reduced = css.slice(css.indexOf('@media (prefers-reduced-motion: reduce)'));
    const voiceReduced = reduced.slice(reduced.indexOf('composer-voice'), reduced.indexOf('}', reduced.indexOf('composer-voice [aria-label')));
    expect(voiceReduced).toContain('.wb-canvas .wb-composer.composer-voice::after');
  });
});