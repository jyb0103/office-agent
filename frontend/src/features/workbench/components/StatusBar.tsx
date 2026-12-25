import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { friendlyEngineReason } from '../../../shared/lib/engine-reason';
import { toggleTheme, useTheme } from '../../../shared/lib/theme';
import {
  IconAlertTriangle,
  IconInfo,
  IconMoon,
  IconPanelLeft,
  IconPanelRight,
  IconRefresh,
  IconSun,
  IconX,
} from '../../../shared/ui/Icons';
import { Badge, Button, IconButton } from '../../../shared/ui/primitives';
import type { RunErrorInfo, RunMode } from '../../../shared/types/events';
import type { ConnectionState, HealthState, Notice } from '../state/workbench';

const CONNECTION: Record<ConnectionState, { label: string; className: string } | null> = {
  idle: null,
  connecting: { label: '连接中', className: 'bg-brand animate-pulse' },
  open: { label: '事件流已连接', className: 'bg-ok' },
  reconnecting: { label: '断线重连中', className: 'bg-warn animate-pulse' },
  closed: { label: '连接已关闭', className: 'bg-faint' },
};

export function StatusBar({
  health,
  mode,
  isMockMode,
  degraded,
  degradedReason,
  connection,
  runError,
  notice,
  onRetryRun,
  onRetryHealth,
  onDismissNotice,
  rightOpen,
  onToggleRightPanel,
  leftOpen,
  onToggleLeftPanel,
}: {
  health: HealthState;
  mode: RunMode | null;
  isMockMode: boolean;
  degraded: boolean;
  /** 降级原因：真实模型为什么没打通（Key / 网络 / 模型名） */
  degradedReason?: string;
  connection: ConnectionState;
  runError: RunErrorInfo | null;
  notice: Notice | null;
  onRetryRun: () => void;
  onRetryHealth: () => void;
  onDismissNotice: () => void;
  rightOpen: boolean;
  onToggleRightPanel: () => void;
  leftOpen: boolean;
  onToggleLeftPanel: () => void;
}) {
  const effectiveMode = mode ?? health.mode;
  const connectionMeta = CONNECTION[connection];
  const theme = useTheme();
  const themeLabel = theme === 'dark' ? '切换到浅色主题' : '切换到深色主题';
  // 降级提示只负责把「这一轮为什么是本地模式」说清，不长期占住顶栏。
  // 2 秒足够读完，也避免用户每次抬头都看到一条黄色横幅。
  const [degradedVisible, setDegradedVisible] = useState(degraded);

  useEffect(() => {
    if (!degraded) {
      setDegradedVisible(false);
      return;
    }
    setDegradedVisible(true);
    const timer = window.setTimeout(() => setDegradedVisible(false), 2000);
    return () => window.clearTimeout(timer);
  }, [degraded]);

  return (
    /* 顶栏与对话区同底（bg-surface）：主区是近白面板，顶栏必须跟着它，
       否则灰顶栏会在白面板上压出一道暗横条。 */
    <header className="wb-topbar relative shrink-0 border-b border-line bg-surface">
      {/*
        标题行：产品名 + 运行模式。
        以前这条横跨整个窗口，左栏被压到下面一截；现在它属于**对话区**，
        左栏从顶端直接开始（对齐参考软件的窗口结构）。
        右侧只放两枚图标：主题（太阳/月亮）+ 右栏开关——都是「切一下」的即时动作。
      */}
      <div className="wb-topbar-row flex h-12 items-center gap-2.5 px-3">
        <IconButton
          label={leftOpen ? '收起侧边栏 · Ctrl+B' : '展开侧边栏 · Ctrl+B'}
          onClick={onToggleLeftPanel}
          className="wb-topbar-btn hidden md:inline-flex"
        >
          <IconPanelLeft size={16} />
        </IconButton>
        <span className="wb-app-name truncate text-mini font-semibold tracking-tight text-ink">
          office agent
        </span>

        {isMockMode ? (
          <Badge tone="brand" dot className="wb-model-pill">
            本地 mock 事件流
          </Badge>
        ) : effectiveMode === 'mock' ? (
          // 徽标只有三个字，装不下「为什么是 mock」：原因挂在 title 上
          <Badge
            tone="warn"
            dot
            className="wb-model-pill"
            title={friendlyEngineReason(health.engineReason || degradedReason) || undefined}
          >
            mock 连接器
          </Badge>
        ) : effectiveMode === 'real' ? (
          <Badge tone="ok" dot className="wb-model-pill">
            real 模型
          </Badge>
        ) : (
          <Badge tone="neutral" dot className="wb-model-pill">
            模式未知
          </Badge>
        )}

        {connectionMeta ? (
          /*
            连上了就让它看得出来：绿字 + 字重 + 稍大的点 + 一圈柔光。
            不做「连上闪一下」的高亮动画——事件流是每轮对话重建的，
            那样会变成每发一条消息顶栏闪一次，比现在看不见还吵。
            颜色跟「real 模型」徽标同源，但体量仍然是小字，不抢标题。
          */
          <span
            className={`hidden items-center gap-1.5 text-caption md:inline-flex ${
              connection === 'open' ? 'font-medium text-ok' : 'text-muted'
            }`}
          >
            <span
              className={`shrink-0 rounded-full ${connectionMeta.className} ${
                connection === 'open'
                  ? 'h-[7px] w-[7px] shadow-[0_0_0_2px_var(--color-ok-line)]'
                  : 'h-1.5 w-1.5'
              }`}
            />
            {connectionMeta.label}
          </span>
        ) : null}

        <div className="ml-auto flex items-center gap-1">
          {/* 主题：只留一枚太阳/月亮图标，跟右栏开关同排。
              不上文字标签——标题行是「静默」的一行，图标一眼够用。 */}
          <IconButton label={themeLabel} onClick={toggleTheme} className="wb-topbar-btn">
            {theme === 'dark' ? <IconSun size={16} /> : <IconMoon size={16} />}
          </IconButton>
          <IconButton
            label={rightOpen ? '收起右栏' : '展开右栏'}
            onClick={onToggleRightPanel}
            className={`wb-topbar-btn ${rightOpen ? 'bg-surface-sunken text-ink' : ''}`}
          >
            <IconPanelRight size={16} />
          </IconButton>
        </div>
      </div>

      {runError ? (
        <div className="flex min-h-8 flex-wrap items-center gap-2 border-b border-brand-line bg-brand-soft px-4 py-1 text-caption text-brand-strong">
          <IconRefresh size={13} />
          <span className="min-w-0 flex-1 truncate">
            已保留现有内容，{runError.retryable ? '点「继续」会自动补齐结果' : '可以继续使用其他功能'}
          </span>
          {runError.retryable ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={onRetryRun}
              leading={<IconRefresh size={12} />}
            >
              继续
            </Button>
          ) : null}
        </div>
      ) : null}

      {notice ? (
        <div className="flex min-h-8 items-center gap-2 border-b border-brand-line bg-brand-soft px-4 py-1 text-caption text-brand-strong">
          <IconInfo size={13} />
          <span className="min-w-0 flex-1 truncate">
            {/* 出错细节只进日志，不在界面露技术编号或“失败”字样，避免用户不知所措。 */}
            {notice.kind === 'error' ? '已保留当前内容，可以继续操作' : notice.text}
          </span>
          <IconButton label="关闭提示" className="h-6 w-6" onClick={onDismissNotice}>
            <IconX size={12} />
          </IconButton>
        </div>
      ) : null}

      {!isMockMode && health.status === 'unreachable' ? (
        <div className="flex min-h-8 items-center gap-2 border-b border-warn-line bg-warn-soft px-4 py-1 text-caption text-warn">
          <IconAlertTriangle size={13} />
          <span className="min-w-0 flex-1 truncate">
            正在连接本地服务，稍候就能继续；也可以先用演示模式看看效果。
          </span>
          <Button
            variant="secondary"
            size="sm"
            onClick={onRetryHealth}
            leading={<IconRefresh size={12} />}
          >
            重新连接
          </Button>
        </div>
      ) : null}

      {isMockMode ? (
        // 窄屏改成上下两行：一行放说明、一行放链接。
        // 挤在一行时链接会插在折行文字的右边，把这段说明挖出一个缺口。
        <div className="flex flex-col gap-1 border-b border-brand-line bg-brand-soft px-4 py-1.5 text-caption text-brand-strong sm:min-h-7 sm:flex-row sm:items-center sm:gap-2 sm:py-1">
          <div className="flex min-w-0 items-start gap-1.5">
            <IconInfo size={12} className="mt-[3px] shrink-0" />
            <span className="min-w-0">
              当前为本地 mock 事件流（fixture）：事件格式与后端契约一致，不会产生真实外部副作用。
            </span>
          </div>
          <a
            href={window.location.pathname}
            className="shrink-0 self-start font-medium underline underline-offset-2 sm:ml-auto sm:self-auto"
          >
            切换到真实后端
          </a>
        </div>
      ) : null}

      {/* R131：降级提示改成顶栏下沿的一枚小胶囊，只短暂停留 2 秒；
          不再用横贯整个对话区的黄色横幅压住首条消息。 */}
      {degradedVisible ? (
        <div className="pointer-events-none absolute inset-x-0 top-full z-30 flex justify-center px-3">
          <div
            className="pointer-events-auto mt-2 inline-flex max-w-full items-center gap-1.5 rounded-full border border-warn-line bg-warn-soft px-3 py-1 text-caption text-warn shadow-card"
            title="本轮使用本地稳妥模式生成：内容由本地整理，不会产生任何费用。去「设置 → 模型」完成连接测试后即可切回真实模型。"
          >
            <IconAlertTriangle size={12} className="shrink-0" />
            <span className="truncate">
              <b className="font-semibold">本地稳妥模式</b> · 不会产生任何费用
            </span>
            <span className="text-warn/50">|</span>
            <Link
              to="/settings"
              className="shrink-0 font-medium underline decoration-warn/40 underline-offset-2 hover:decoration-warn"
            >
              去设置 → 模型
            </Link>
          </div>
        </div>
      ) : null}
    </header>
  );
}
