import { Link, NavLink } from 'react-router-dom';
import { FEATURE_FLAGS, NAV_ITEMS } from '../config/feature-flags';
import { toggleTheme, useTheme } from '../lib/theme';
import { IconChevronLeft, IconLogo, IconMoon, IconSun } from './Icons';
import { IconButton, Tooltip } from './primitives';
import { usePageCanvasScale } from './usePageCanvasScale';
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
  fill = false,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  /** 页面级样式作用域钩子（如设置页 .st-canvas） */
  className?: string;
  /** 内容区把视口剩余高度吃满（产物页 / 知识库做「一屏铺满」时打开；默认关，其它页版式不变） */
  fill?: boolean;
  children: ReactNode;
}) {
  const theme = useTheme();
  /* 宽屏整页缩放：>1920 的视口按 vw / --page-design-width 放大，≤1920 恒为 1（版式原样） */
  const scale = usePageCanvasScale();

  return (
    /* 独立窗口里给窗口按钮让位：外壳底色顶到窗口最上沿，不留浏览器画的标题栏
       （网页态 --titlebar-h 是 0，样式与之前完全一致） */
    <div
      className={`oa-canvas h-dvh ${className}`.trim()}
      style={{ paddingTop: 'var(--titlebar-h, 0px)' }}
    >
      {/* 万屏缩放框：布板先按 1/scale 放大、再缩回 scale，视觉上铺满窗口、四周不露灰边。
          scale=1 时不写内联样式，与改造前一模一样。 */}
      <div
        className="flex h-full w-full flex-col"
        data-testid="page-scale-frame"
        data-scale={scale}
        style={
          scale === 1
            ? undefined
            : {
                width: `${100 / scale}%`,
                height: `${100 / scale}%`,
                transform: `scale(${scale})`,
                transformOrigin: 'top left',
              }
        }
      >
      {/* 顶栏（R51 照搬预览稿）：品牌区在 ≥1024 时 min-width 250（logo 28 / 品牌名 15-700 / 竖线 / 标题 17-700）。
          R131：页签在 ≥1024 时相对整条顶栏固定居中；两侧品牌区与动作区用 justify-between 分居两端。
          R132：<1024 改成两行 grid——第一行品牌 + 动作，第二行页签独占整行居中，
          避免 768 档位页签被两侧挤成竖排；同时品牌区不再强制 250 宽，375 下不再溢出。 */}
      <header className="oa-topbar relative grid shrink-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2.5 gap-y-1.5 border-b border-line px-4 py-2 lg:flex lg:h-[62px] lg:justify-between lg:gap-2.5 lg:px-[26px] lg:py-0">
        <div className="flex min-w-0 shrink-0 items-center gap-2.5 max-[1023px]:col-start-1 max-[1023px]:row-start-1 lg:min-w-[250px]">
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

        {/* 页签：预览稿 .tab（高 34 / r11 / padding 0 15 / 12.5px，gap 6）。
            R131：≥1024 时脱离左右两侧的 flex 流，按整条顶栏绝对居中——
            各页右侧动作按钮宽度不同（如 /skills 多一个「导入技能」），
            用 mx-auto 会被挤偏，导致切页时页签左右移动。
            R132：768–1023 档位不再塞进第一行，而是独占第二行、整行居中；
            各页页签中心都与页面中心对齐，也不再把文字压成竖排。 */}
        <NavLinks className="relative mx-auto hidden items-center justify-center gap-1.5 md:flex max-[1023px]:col-span-2 max-[1023px]:row-start-2 max-[1023px]:w-full max-[1023px]:px-0 min-[1024px]:absolute min-[1024px]:left-1/2 min-[1024px]:top-1/2 min-[1024px]:-translate-x-1/2 min-[1024px]:-translate-y-1/2" />

        <div className="oa-topbar-actions flex shrink-0 items-center gap-2 max-[1023px]:col-start-2 max-[1023px]:row-start-1 max-[1023px]:justify-end">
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
            R51：内边距改预览稿 .content 的 18 / 26 / 20。
            fill=true 时容器至少撑满主区高度，页面内部用 flex-1 把剩余空间吃干净（底部不留白）。 */}
        <div
          className={`mx-auto w-full max-w-[1880px] px-[26px] pt-[18px] pb-[20px] ${
            fill ? 'flex min-h-full flex-col' : ''
          }`.trim()}
        >
          {description ? (
            /* R51：导语改预览稿 .lead（12.5px / 1.5），不限宽，下边距 14（预览稿 .content 的 gap） */
            <p className="mb-[14px] text-[12.5px] leading-[1.5] text-muted">{description}</p>
          ) : null}
          {children}
        </div>
      </main>
      </div>
    </div>
  );
}
