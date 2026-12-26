/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(process.cwd(), 'src/styles/tokens.css'), 'utf8');
const emptyState = readFileSync(
  resolve(process.cwd(), 'src/features/workbench/components/EmptyState.tsx'),
  'utf8',
);

describe('窄屏布局（768 / 390）不回退', () => {
  it('输入区底部工具栏允许换行，窄屏不再把发送等按钮挤出面板', () => {
    const start = css.indexOf('.wb-canvas .wb-composer-bottom {');
    const block = css.slice(start, css.indexOf('}', start) + 1);
    expect(start).toBeGreaterThan(-1);
    expect(block).toContain('flex-wrap: wrap');
    expect(block).not.toContain('flex-wrap: nowrap');
  });

  it('审计页两栏网格只在 ≥1024 生效，窄屏单列堆叠不重叠', () => {
    const rule = ".au-canvas div[class*='1.7fr'] {";
    const index = css.indexOf(rule);
    expect(index).toBeGreaterThan(-1);
    const prefix = css.slice(Math.max(0, index - 140), index);
    expect(prefix).toContain('@media (min-width: 1024px)');
  });

  it('快捷提示卡在 768 窄主区单列堆叠，≥1024 才三列', () => {
    expect(emptyState).toContain('wb-sug-grid mt-3 grid w-full gap-2.5 lg:grid-cols-3');
  });
});