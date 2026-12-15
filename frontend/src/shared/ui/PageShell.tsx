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
              `nav-item relative rounded-full px-3.5 py-1.5 text-regular font-medium transition-colors ${
                isActive ? 'is-active bg-brand-soft text-brand-strong' : 'text-muted hover:bg-surface-hover hover:text-ink'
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
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  const theme = useTheme();

  return (
    /* 独立窗口里给窗口按钮让位：外壳底色顶到窗口最上沿，不留浏览器画的标题栏
       （网页态 --titlebar-h 是 0，样式与之前完全一致） */
    <div className="oa-canvas flex h-dvh flex-col" style={{ paddingTop: 'var(--titlebar-h, 0px)' }}>
      {/* 顶栏与页面同色（bg-canvas，不再铺一层 surface）：
          标题栏区、顶栏、内容区连成一片，翻页时窗口上方不会出现「亮一档的横条」。
          分隔交给下面这条 1px 描边，层级仍看得出来，但没有色块拼接的割裂感。
          高度 47px → 56px：页面标题从 12.6px 提到 16px 之后，47px 的顶栏
          装不下它，标题被挤得贴边；抬到 56px 才给得起标题的呼吸。 */}
      <header className="oa-topbar relative flex h-14 shrink-0 items-center gap-2.5 border-b border-line px-5">
        <Tooltip label="回到工作台" side="bottom">
          <Link to="/" viewTransition className="flex shrink-0 items-center gap-2">
            <IconLogo size={21} className="oa-logo" />
            {/* 窄屏只留图标：品牌名 + 页面标题 + 右侧动作按钮在 390 下会把顶栏挤出屏幕 */}
            <span className="hidden text-regular font-semibold text-ink sm:inline">
              Office Agent
            </span>
          </Link>
        </Tooltip>
        <span className="h-4 w-px shrink-0 bg-line" />
        {/* 页面标题：12.6px → 16px。原来它和顶部导航项完全同号（字重只差半档），
            切到任何二级页都看不出「这是哪个页面」；现在拉开三档，一眼可辨。 */}
        <h1 className="shrink-0 whitespace-nowrap text-title font-semibold tracking-[-0.01em] text-ink">{title}</h1>

        {/* 导航：相对整个顶栏绝对居中，位置只由窗口宽度决定，跟哪一页无关。
            之前是 flex-1 在剩余空间里居中——剩余空间 = 窗口 − 左侧标题 − 右侧动作组，
            而这两侧每页都不一样（「设置」比「插件与技能」窄 48px，插件页又多两个按钮），
            实测 1600 下切页时导航首项会在 467~580 之间跳 113px。
            改成绝对居中后位置恒定；<1240 空间不够时才退回占位居中，免得压到右侧按钮。 */}
        <NavLinks className="absolute left-1/2 hidden -translate-x-1/2 items-center gap-3.5 md:flex max-[1500px]:gap-2 max-[1240px]:static max-[1240px]:min-w-0 max-[1240px]:flex-1 max-[1240px]:translate-x-0 max-[1240px]:justify-center max-[1240px]:px-4" />

        <div className="oa-topbar-actions ml-auto flex shrink-0 items-center gap-3">
          {/* 每个页面都能一键回工作台，不只靠左上角 logo。
              窄屏这条与 logo 重复且最占地方，收掉。
              1500 以下折中：只留一个圆形返回图标，把 90px 的文字胶囊压到 32px，
              这一段右侧动作组本来就最挤。 */}
          <Link
            to="/"
            viewTransition
            title="返回首页"
            aria-label="返回首页"
            className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-surface text-ink-soft transition-colors hover:border-line-strong hover:bg-surface-hover hover:text-ink sm:inline-flex min-[1500px]:w-auto min-[1500px]:gap-1 min-[1500px]:px-3"
          >
            <IconChevronLeft size={13} />
            <span className="hidden min-[1500px]:inline">返回首页</span>
          </Link>
          <IconButton
            label={theme === 'dark' ? '切换到浅色' : '切换到深色'}
            className="oa-topbar-icon"
            onClick={toggleTheme}
          >
            {theme === 'dark' ? <IconSun size={16} /> : <IconMoon size={16} />}
          </IconButton>
          {actions}
        </div>
      </header>

      <main className="page-main min-h-0 flex-1 overflow-y-auto">
        {/* 顶部导航两侧还有余白，内容区跟着放宽一档：1100 → 1280，产物卡片不至于挤成窄条 */}
        <div className="mx-auto w-full max-w-[1280px] px-7 py-6">
          {description ? (
            /* 页面说明原来限到 640px（约 40 字一行），但页面正文容器有 1280px 宽，
               右边三分之一就这么空着，说明还折成两行。放宽到 1080px：
               产物页那段 82 个字现在一行放得下，右侧不留大片空白。 */
            <p className="mb-5 max-w-[1080px] text-body leading-relaxed text-muted">
              {description}
            </p>
          ) : null}
          {children}
        </div>
      </main>
    </div>
  );
}
