import { Link, NavLink } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../config/feature-flags';
import { toggleTheme, useTheme } from '../lib/theme';
import { IconChevronLeft, IconLogo, IconMoon, IconSun } from './Icons';
import { IconButton, Tooltip } from './primitives';
import type { ReactNode } from 'react';

/** 顶部导航项：位置固定，不随各页右侧动作按钮变化而左右移动。 */
function NavLinks({ className }: { className: string }) {
  const navItems = NAV_ITEMS.filter((item) => FEATURE_FLAGS[item.key]);
  return (
    <nav className={className} aria-label="页面导航">
      {navItems.map((item) => (
        <Tooltip
          key={item.key}
          side="bottom"
          label={item.real ? item.description : `${item.description}（即将上线）`}
        >
          <NavLink
            to={item.path}
            viewTransition
            className={({ isActive }) =>
              `nav-item relative inline-flex h-[34px] items-center rounded-[11px] px-[15px] text-[12.5px] leading-none font-normal transition-colors ${
                isActive ? 'is-active text-ink' : 'text-muted hover:bg-surface-hover hover:text-ink'
              }`
            }
          >
            {item.label}
          </NavLink>
        </Tooltip>
      ))}
    </nav>
  );
}

/** 二级页面统一外壳：顶部导航 + 内容容器（产物/审计/设置/知识库共用）。 */
export function PageShell({
  title,
  description,
  actions,
  className = '',
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  /** 页面级样式作用域钩子（如设置页 .st-canvas） */
  className?: string;
  children: ReactNode;
}) {
  const theme = useTheme();

  return (
    /* 独立窗口里给窗口按钮让位：外壳底色顶到窗口最上沿，不留浏览器画的标题栏
       （网页态 --titlebar-h 是 0，样式与之前完全一致） */
    <div
      className={`oa-canvas flex h-dvh flex-col ${className}`.trim()}
      style={{ paddingTop: 'var(--titlebar-h, 0px)' }}
    >
      {/* 顶栏（R51 照搬预览稿）：品牌区 min-width 250（logo 28 / 品牌名 15-700 / 竖线 / 标题 17-700），
          页签在「品牌区」与「右侧按钮」之间 margin:auto 居中（预览稿 .tabs），不再绝对居中。 */}
      <header className="oa-topbar relative flex h-[62px] shrink-0 items-center gap-2.5 border-b border-line px-[26px]">
        <div className="flex min-w-[250px] shrink-0 items-center gap-2.5">
          <Tooltip label="回到工作台" side="bottom">
            <Link to="/" viewTransition className="flex shrink-0 items-center gap-2.5">
              <IconLogo size={28} className="oa-logo" />
              {/* 窄屏只留图标：品牌名 + 页面标题 + 右侧动作按钮在 390 下会把顶栏挤出屏幕 */}
              <span className="hidden text-[15px] leading-none font-bold tracking-[0.1px] text-ink sm:inline">
                Office Agent
              </span>
            </Link>
          </Tooltip>
          <span className="mx-[2px] h-4 w-px shrink-0 bg-line-strong" />
          <h1 className="shrink-0 whitespace-nowrap text-[17px] leading-none font-bold text-ink">{title}</h1>
        </div>

        {/* 页签：预览稿 .tab（高 34 / r11 / padding 0 15 / 12.5px，gap 6），
            <1240 空间不够时才退回占位居中，免得压到右侧按钮。 */}
        <NavLinks className="mx-auto hidden items-center gap-1.5 md:flex max-[1240px]:static max-[1240px]:min-w-0 max-[1240px]:flex-1 max-[1240px]:justify-center max-[1240px]:px-4" />

        <div className="oa-topbar-actions flex shrink-0 items-center gap-2">
          {/* 每个页面都能一键回工作台，不只靠左上角 logo。
              窄屏这条与 logo 重复且最占地方，收掉。
              1500 以下折中：只留一个圆形返回图标，把 90px 的文字胶囊压到 32px，
              这一段右侧动作组本来就最挤。 */}
          <Link
            to="/"
            viewTransition
            title="返回首页"
            aria-label="返回首页"
            className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-surface-soft text-muted transition-colors hover:border-line-strong hover:text-ink sm:inline-flex min-[1500px]:w-auto min-[1500px]:gap-1 min-[1500px]:px-3"
          >
            <IconChevronLeft size={14} />
            <span className="hidden min-[1500px]:inline">返回首页</span>
          </Link>
          <IconButton
            label={theme === 'dark' ? '切换到浅色' : '切换到深色'}
            className="oa-topbar-icon"
            onClick={toggleTheme}
          >
            {theme === 'dark' ? <IconSun size={14} /> : <IconMoon size={14} />}
          </IconButton>
          {actions}
        </div>
      </header>

      <main className="page-main min-h-0 flex-1 overflow-y-auto">
        {/* 内容区照预览稿铺满版心：1920 下与预览同宽（原来锁 1280 居中，两侧各空 320，
            和预览图对不上）；超宽屏到 1880 封顶，不至于无限拉长。
            R51：内边距改预览稿 .content 的 18 / 26 / 20。 */}
        <div className="mx-auto w-full max-w-[1880px] px-[26px] pt-[18px] pb-[20px]">
          {description ? (
            /* R51：导语改预览稿 .lead（12.5px / 1.5），不限宽，下边距 14（预览稿 .content 的 gap） */
            <p className="mb-[14px] text-[12.5px] leading-[1.5] text-muted">{description}</p>
          ) : null}
          {children}
        </div>
      </main>
    </div>
  );
}
