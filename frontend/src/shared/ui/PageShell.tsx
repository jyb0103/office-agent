import { NavLink, Link } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../config/feature-flags';
import { IconLogo } from './Icons';
import { Tooltip } from './primitives';
import type { ReactNode } from 'react';

/** 二级页面统一外壳：顶部导航 + 内容容器（运行/产物/审计/设置共用）。 */
export function PageShell({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const navItems = NAV_ITEMS.filter((item) => FEATURE_FLAGS[item.key]);

  return (
    <div className="flex h-dvh flex-col bg-canvas">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line bg-surface px-4">
        <Tooltip label="返回工作台" side="bottom">
          <Link to="/" className="flex items-center gap-2">
            <IconLogo size={20} />
            <span className="text-regular font-semibold text-ink">Office Agent</span>
          </Link>
        </Tooltip>
        <span className="h-4 w-px bg-line" />
        <h1 className="text-mini font-semibold text-ink">{title}</h1>
        <nav className="ml-4 hidden items-center gap-0.5 md:flex" aria-label="页面导航">
          {navItems.map((item) => (
            <NavLink
              key={item.key}
              to={item.path}
              className={({ isActive }) =>
                `rounded-control px-2 py-1 text-caption transition-colors ${
                  isActive
                    ? 'bg-brand-soft font-medium text-brand-strong'
                    : 'text-muted hover:bg-surface-sunken hover:text-ink'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">{actions}</div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[1100px] px-6 py-5">
          {description ? <p className="mb-3 text-mini text-muted">{description}</p> : null}
          {children}
        </div>
      </main>
    </div>
  );
}
