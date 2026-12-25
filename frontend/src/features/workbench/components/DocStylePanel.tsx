import {
  DOC_ALIGNS,
  DOC_FONTS,
  DOC_INDENTS,
  DOC_LINES,
  DOC_SIZES,
  docFontLabel,
  hasDocStyle,
} from '../../../shared/config/doc-style';
import type { DocStyle } from '../../../shared/config/doc-style';

/**
 * 「文档格式」二级面板（精简版）：只保留最常动的字体 / 字号 / 对齐 / 行距 / 缩进，
 * 用五个紧凑下拉框承接；B / I / U 三个字形开关压成一行。
 *
 * 下拉框的空值统一表示「跟随文档」——不往请求里塞默认值，交给 Agent 按文档类型判断。
 * 之前的全量 chips 平铺占了 6 行、宽 26rem，点开像一张小报；现在面板高度减半，
 * 既看得到当前值，也不会把输入区菜单撑得满屏都是。
 */
export function DocStylePanel({
  value,
  onChange,
}: {
  value: DocStyle;
  onChange: (next: DocStyle) => void;
}) {
  /** 去掉某一项：键是泛型，动态 delete 会踩 no-dynamic-delete，改成过滤重建。 */
  const omit = (style: DocStyle, key: keyof DocStyle): DocStyle =>
    Object.fromEntries(Object.entries(style).filter(([name]) => name !== key)) as DocStyle;

  const setSelect = <K extends keyof DocStyle>(key: K, next: string) => {
    if (!next) {
      onChange(omit(value, key));
      return;
    }
    onChange({ ...value, [key]: next } as DocStyle);
  };

  const toggle = (key: 'bold' | 'italic' | 'underline') => {
    onChange(value[key] ? omit(value, key) : { ...value, [key]: true });
  };

  const field = (label: string, control: React.ReactNode) => (
    <label className="flex items-center gap-1.5">
      <span className="w-8 shrink-0 text-caption text-muted">{label}</span>
      {control}
    </label>
  );

  const selectClass =
    'h-7 min-w-0 flex-1 rounded-control border border-line bg-surface px-1.5 text-caption text-ink-soft outline-none transition-colors hover:border-line-strong focus:border-brand-line focus:text-ink';

  const markClass = (active: boolean) =>
    `flex h-6 w-7 items-center justify-center rounded-chip border text-caption transition-colors ${
      active
        ? 'border-brand-line bg-brand-soft font-semibold text-brand-strong'
        : 'border-line bg-surface text-ink-soft hover:border-line-strong hover:bg-surface-hover'
    }`;

  return (
    <div className="w-[21rem] max-w-[calc(100vw-2rem)] p-2.5" data-testid="doc-style-panel">
      <div className="flex items-center justify-between gap-2 pb-1.5">
        <div className="flex items-baseline gap-1.5">
          <span className="text-mini font-semibold text-ink">文档格式</span>
          <span className="text-caption text-faint">留空 = 跟随文档</span>
        </div>
        <button
          type="button"
          onClick={() => onChange({})}
          disabled={!hasDocStyle(value)}
          className="rounded-chip px-1.5 py-0.5 text-caption text-muted transition-colors hover:bg-surface-hover hover:text-ink disabled:opacity-40"
        >
          恢复默认
        </button>
      </div>

      <div className="grid grid-cols-2 gap-x-2 gap-y-1.5">
        {field(
          '字体',
          <select
            aria-label="字体"
            className={selectClass}
            value={value.font ?? ''}
            onChange={(event) => setSelect('font', event.target.value)}
          >
            <option value="">跟随文档</option>
            {DOC_FONTS.map((font) => (
              <option key={font} value={font}>
                {docFontLabel(font)}
              </option>
            ))}
          </select>,
        )}
        {field(
          '字号',
          <select
            aria-label="字号"
            className={selectClass}
            value={value.size ?? ''}
            onChange={(event) => setSelect('size', event.target.value)}
          >
            <option value="">跟随文档</option>
            {DOC_SIZES.map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>,
        )}
        {field(
          '行距',
          <select
            aria-label="行距"
            className={selectClass}
            value={value.line ?? ''}
            onChange={(event) => setSelect('line', event.target.value)}
          >
            <option value="">跟随文档</option>
            {DOC_LINES.map((line) => (
              <option key={line.value} value={line.value}>
                {line.label}
              </option>
            ))}
          </select>,
        )}
        {field(
          '缩进',
          <select
            aria-label="首行缩进"
            className={selectClass}
            value={value.indent_chars ?? ''}
            onChange={(event) => setSelect('indent_chars', event.target.value)}
          >
            <option value="">跟随文档</option>
            {DOC_INDENTS.map((indent) => (
              <option key={indent.value} value={indent.value}>
                {indent.value === '0' ? '不缩进' : indent.label}
              </option>
            ))}
          </select>,
        )}
        <div className="col-span-2 grid grid-cols-2 gap-x-2">
          {field(
            '对齐',
            <select
              aria-label="对齐方式"
              className={selectClass}
              value={value.align ?? ''}
              onChange={(event) => setSelect('align', event.target.value)}
            >
              <option value="">跟随文档</option>
              {DOC_ALIGNS.map((align) => (
                <option key={align.value} value={align.value}>
                  {align.label}
                </option>
              ))}
            </select>,
          )}
          <div className="flex items-center justify-end gap-1">
            {(
              [
                ['bold', 'B', '加粗', 'font-bold'],
                ['italic', 'I', '斜体', 'italic'],
                ['underline', 'U', '下划线', 'underline'],
              ] as const
            ).map(([key, mark, label, cls]) => (
              <button
                key={key}
                type="button"
                aria-label={label}
                title={label}
                aria-pressed={Boolean(value[key])}
                className={`${markClass(Boolean(value[key]))} ${cls}`}
                onClick={() => toggle(key)}
              >
                {mark}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}