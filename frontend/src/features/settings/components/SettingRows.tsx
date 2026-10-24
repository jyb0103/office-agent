/**
 * 设置页的行式骨架（参照桌面端设置面板）：
 * - 分区卡片：标题 + 说明在顶栏，行与行之间用细分割线；
 * - 每一行左侧是「名称 + 一句说明」，右侧是控件（下拉 / 输入 / 开关 / 滑块）；
 * - 全区统一 8px 圆角、无重描边，视觉上比表单更安静。
 */
import type { ReactNode } from 'react';

export function SettingSection({
  title,
  description,
  action,
  children,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="overflow-hidden rounded-card border border-line bg-surface shadow-card">
      <div className="flex items-start gap-3 border-b border-line px-5 py-3.5">
        <div className="min-w-0 flex-1">
          <h2 className="text-regular font-semibold text-ink">{title}</h2>
          {description ? (
            <p className="mt-0.5 text-caption leading-relaxed text-muted">{description}</p>
          ) : null}
        </div>
        {action ? <div className="shrink-0">{action}</div> : null}
      </div>
      <div>{children}</div>
    </section>
  );
}

export function SettingRow({
  title,
  description,
  error,
  children,
  stacked = false,
}: {
  title: string;
  description?: ReactNode;
  error?: string;
  /** 右侧控件；默认靠右单行，`stacked` 时换行放到说明下面（宽控件用） */
  children?: ReactNode;
  stacked?: boolean;
}) {
  return (
    <div className="border-b border-line px-5 py-3.5 last:border-b-0">
      <div className={stacked ? 'space-y-2' : 'flex items-start gap-6'}>
        <div className="min-w-0 flex-1">
          <div className="text-mini font-medium text-ink">{title}</div>
          {description ? (
            <div className="mt-0.5 text-caption leading-relaxed text-muted">{description}</div>
          ) : null}
          {error ? <div className="mt-1 text-caption text-danger">{error}</div> : null}
        </div>
        {children ? (
          <div className={stacked ? '' : 'flex w-[15rem] shrink-0 items-center justify-end gap-2'}>
            {children}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
        checked ? 'bg-brand' : 'bg-line-strong'
      }`}
    >
      <span
        className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform ${
          checked ? 'translate-x-[1.15rem]' : 'translate-x-[0.2rem]'
        }`}
      />
    </button>
  );
}

/** 主题二选一：太阳 / 月亮（与顶栏开关联动）。 */
export function ThemeSwitch({
  value,
  onChange,
  lightIcon,
  darkIcon,
}: {
  value: 'light' | 'dark';
  onChange: (next: 'light' | 'dark') => void;
  lightIcon: ReactNode;
  darkIcon: ReactNode;
}) {
  const options = [
    { key: 'light' as const, label: '浅色', icon: lightIcon },
    { key: 'dark' as const, label: '深色', icon: darkIcon },
  ];
  return (
    <div
      role="radiogroup"
      aria-label="主题"
      className="inline-flex items-center gap-0.5 rounded-full border border-line bg-surface-sunken p-0.5"
    >
      {options.map((option) => {
        const active = option.key === value;
        return (
          <button
            key={option.key}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={option.label}
            onClick={() => onChange(option.key)}
            className={`inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-mini transition-colors ${
              active ? 'bg-brand-soft text-brand-strong' : 'text-muted hover:text-ink'
            }`}
          >
            {option.icon}
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
