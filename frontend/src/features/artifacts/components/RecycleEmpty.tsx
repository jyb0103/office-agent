import type { ReactNode } from 'react';

/** 回收站空态：不用一块灰底大卡片压住页面，只留一个轻量虚线框和图标。 */
export function RecycleEmpty({
  icon,
  label,
  hint,
}: {
  icon: ReactNode;
  label: string;
  hint: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-card border border-dashed border-line bg-surface/55 px-6 py-8 text-center">
      <span className="grid h-9 w-9 place-items-center rounded-full bg-surface-sunken text-faint">
        {icon}
      </span>
      <div className="mt-2.5 text-mini font-medium text-muted">{label}</div>
      <p className="mt-1 max-w-[28rem] text-caption leading-relaxed text-faint">{hint}</p>
    </div>
  );
}
