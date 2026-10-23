import { IconSpinner } from './Icons';
import type { ButtonHTMLAttributes, ReactNode } from 'react';

/* ------------------------------------------------------------------ */
/* Button                                                              */
/* ------------------------------------------------------------------ */

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'success';
export type ButtonSize = 'sm' | 'md';

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    'bg-brand text-white border border-transparent hover:bg-brand-strong shadow-card focus-visible:outline-brand',
  secondary:
    'bg-surface text-ink-soft border border-line hover:bg-surface-sunken hover:text-ink focus-visible:outline-brand',
  ghost:
    'bg-transparent text-muted border border-transparent hover:bg-surface-sunken hover:text-ink focus-visible:outline-brand',
  danger:
    'bg-surface text-danger border border-danger-line hover:bg-danger-soft focus-visible:outline-danger',
  success:
    'bg-ok text-white border border-transparent hover:bg-[#055d38] shadow-card focus-visible:outline-ok',
};

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: 'h-8 px-2.5 text-mini gap-1.5 rounded-control',
  md: 'h-9 px-3.5 text-regular gap-2 rounded-control',
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  leading?: ReactNode;
  trailing?: ReactNode;
}

export function Button({
  variant = 'secondary',
  size = 'sm',
  loading = false,
  leading,
  trailing,
  className = '',
  disabled,
  children,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex select-none items-center justify-center font-medium transition-colors duration-150 disabled:opacity-50 ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...rest}
    >
      {loading ? <IconSpinner size={size === 'sm' ? 13 : 15} /> : leading}
      {children}
      {trailing}
    </button>
  );
}

/* ------------------------------------------------------------------ */
/* Badge                                                               */
/* ------------------------------------------------------------------ */

export type BadgeTone = 'neutral' | 'brand' | 'ok' | 'warn' | 'danger' | 'accent';

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: 'bg-surface-sunken text-muted border-line',
  brand: 'bg-brand-soft text-brand-strong border-brand-line',
  ok: 'bg-ok-soft text-ok border-ok-line',
  warn: 'bg-warn-soft text-warn border-warn-line',
  danger: 'bg-danger-soft text-danger border-danger-line',
  accent: 'bg-accent-soft text-accent border-[#ddd6fe]',
};

export function Badge({
  tone = 'neutral',
  className = '',
  children,
  dot = false,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
  dot?: boolean;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-chip border px-1.5 py-[1px] text-caption font-medium whitespace-nowrap ${BADGE_TONES[tone]} ${className}`}
    >
      {dot ? <span className="h-1.5 w-1.5 rounded-full bg-current" /> : null}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* Card / Section                                                      */
/* ------------------------------------------------------------------ */

export function Card({
  className = '',
  children,
  as: Tag = 'section',
}: {
  className?: string;
  children: ReactNode;
  as?: 'section' | 'div' | 'article';
}) {
  return (
    <Tag className={`rise-in rounded-card border border-line bg-surface shadow-card ${className}`}>
      {children}
    </Tag>
  );
}

export function SectionLabel({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`text-caption font-semibold tracking-wider text-faint uppercase ${className}`}>
      {children}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* 三态辅助                                                            */
/* ------------------------------------------------------------------ */

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`shimmer rounded-chip ${className}`} />;
}

export function CardLoading({ label = '加载中…', rows = 2 }: { label?: string; rows?: number }) {
  return (
    <div className="space-y-2 px-4 py-3" role="status" aria-live="polite">
      <div className="text-mini text-muted">{label}</div>
      {Array.from({ length: rows }).map((_, index) => (
        <Skeleton key={index} className="h-3.5 w-full" />
      ))}
    </div>
  );
}

export function CardError({
  message,
  onRetry,
  retryLabel = '重试',
}: {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div className="flex items-start justify-between gap-3 px-4 py-3">
      <div className="flex min-w-0 items-start gap-2 text-mini text-danger">
        <span className="mt-[2px] inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-danger-soft text-[10px] font-bold">
          !
        </span>
        <span className="break-words">{message}</span>
      </div>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          {retryLabel}
        </Button>
      ) : null}
    </div>
  );
}

export function CardEmpty({ label, hint }: { label: string; hint?: string }) {
  return (
    <div className="px-4 py-5 text-center">
      <div className="text-mini font-medium text-muted">{label}</div>
      {hint ? <div className="mt-1 text-caption text-faint">{hint}</div> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* IconButton                                                          */
/* ------------------------------------------------------------------ */

export function IconButton({
  label,
  className = '',
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-control text-muted transition-colors hover:bg-surface-sunken hover:text-ink disabled:opacity-40 ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
