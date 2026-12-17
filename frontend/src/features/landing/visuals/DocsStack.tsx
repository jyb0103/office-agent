import { useState } from 'react';
import { useCycle } from './useCycle';

/**
 * 四份产物不是「一张截图里的四个按钮」，而是四张能翻的纸：
 * 鼠标放上去就抬起来，露出这一份文件自己的样子（表格有格子、PPT 有版式、PDF 有落款）。
 */

const SHEETS = [
  { ext: 'DOCX', name: '秋季项目周报.docx', meta: '8 页 · 3 张表', tone: 'blue', tag: '可直接交' },
  { ext: 'XLSX', name: '预算分解表.xlsx', meta: '6 个表 · 42 条公式', tone: 'green', tag: '能改数' },
  { ext: 'PPTX', name: '周会汇报.pptx', meta: '12 页 · 有备注', tone: 'orange', tag: '带讲稿' },
  { ext: 'PDF', name: '周报定稿.pdf', meta: '8 页 · 已排版', tone: 'red', tag: '发出去' },
] as const;

const STEP_MS = 2400;

interface Props {
  playing: boolean;
}

export function DocsStack({ playing }: Props) {
  const [pinned, setPinned] = useState<number | null>(null);
  const t = useCycle(STEP_MS * SHEETS.length, playing && pinned === null);
  const active = pinned ?? Math.floor(t / STEP_MS) % SHEETS.length;

  return (
    <div className="oa-vis oa-vis-docs">
      <div className="oa-vis-bar">
        <span className="oa-vis-bar-title">产物仓库</span>
        <span className="oa-vis-bar-meta">4 种格式 · 都能预览</span>
      </div>

      <div className="oa-vis-desk">
        {SHEETS.map((sheet, index) => (
          <button
            key={sheet.name}
            type="button"
            className="oa-vis-sheet"
            data-tone={sheet.tone}
            data-active={index === active || undefined}
            aria-label={`${sheet.name}，${sheet.meta}`}
            onPointerEnter={() => setPinned(index)}
            onPointerLeave={() => setPinned(null)}
            onFocus={() => setPinned(index)}
            onBlur={() => setPinned(null)}
          >
            <span className="oa-vis-sheet-paper">
              <span className="oa-vis-sheet-head">
                <span className="oa-vis-sheet-ext">{sheet.ext}</span>
                <span className="oa-vis-sheet-tag">{sheet.tag}</span>
              </span>
              <span className="oa-vis-sheet-title">{sheet.name}</span>
              <span className="oa-vis-sheet-rules" aria-hidden="true">
                <i />
                <i />
                <i />
                <i />
              </span>
              <span className="oa-vis-sheet-foot">{sheet.meta}</span>
            </span>
          </button>
        ))}
      </div>

      <p className="oa-vis-hint">
        <span aria-hidden="true">☝</span> 放上去翻一份，四份是一起交的
      </p>
    </div>
  );
}