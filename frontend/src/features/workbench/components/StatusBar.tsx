import { toggleTheme, useTheme } from '../../../shared/lib/theme';
import {
  IconAlertTriangle,
  IconInfo,
  IconLogo,
  IconMoon,
  IconPanelRight,
  IconRefresh,
  IconSun,
  IconX,
} from '../../../shared/ui/Icons';
import { Badge, Button, IconButton, Tooltip } from '../../../shared/ui/primitives';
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
  connection,
  runError,
  notice,
  onRetryRun,
  onRetryHealth,
  onDismissNotice,
  rightOpen,
  onToggleRightPanel,
  auditEnabled,
  canAudit,
  onOpenAudit,
}: {
  health: HealthState;
  mode: RunMode | null;
  isMockMode: boolean;
  degraded: boolean;
  connection: ConnectionState;
  runError: RunErrorInfo | null;
  notice: Notice | null;
  onRetryRun: () => void;
  onRetryHealth: () => void;
  onDismissNotice: () => void;
  rightOpen: boolean;
  onToggleRightPanel: () => void;
  auditEnabled: boolean;
  canAudit: boolean;
  onOpenAudit: () => void;
}) {
  const effectiveMode = mode ?? health.mode;
  const connectionMeta = CONNECTION[connection];
  const theme = useTheme();

  return (
    <header className="shrink-0 border-b border-line bg-surface">
      <div className="flex h-12 items-center gap-3 px-4">
        <div className="flex items-center gap-2">
          <IconLogo size={22} />
          <span className="text-regular font-semibold tracking-tight text-ink">Office Agent</span>
          <Badge tone="neutral" className="hidden sm:inline-flex">
            MVP
          </Badge>
        </div>
        <span className="h-4 w-px bg-line" />
        <span className="text-mini text-muted">工作台</span>

        <div className="ml-2 flex items-center gap-2">
          {isMockMode ? (
            <Badge tone="brand" dot>
              本地 mock 事件流
            </Badge>
          ) : effectiveMode === 'mock' ? (
            <Badge tone="warn" dot>
              mock 连接器
            </Badge>
          ) : effectiveMode === 'real' ? (
            <Badge tone="ok" dot>
              real 模型
            </Badge>
          ) : (
            <Badge tone="neutral" dot>
              模式未知
            </Badge>
          )}

          {connectionMeta ? (
            <span className="hidden items-center gap-1.5 text-caption text-muted md:inline-flex">
              <span className={`h-1.5 w-1.5 rounded-full ${connectionMeta.className}`} />
              {connectionMeta.label}
            </span>
          ) : null}
        </div>

        <div className="ml-auto flex items-center gap-1.5">
          {auditEnabled ? (
            <Tooltip
              label={canAudit ? '查看本次运行的审计记录' : '查看审计用量（先选择一个会话）'}
              side="top"
            >
              <Button variant="secondary" size="sm" onClick={onOpenAudit}>
                审计
              </Button>
            </Tooltip>
          ) : null}
          <IconButton label={theme === 'dark' ? '切换到浅色' : '切换到深色'} onClick={toggleTheme}>
            {theme === 'dark' ? <IconSun size={16} /> : <IconMoon size={16} />}
          </IconButton>
          <IconButton
            label={rightOpen ? '收起右栏' : '展开右栏'}
            onClick={onToggleRightPanel}
            className={rightOpen ? 'bg-surface-sunken text-ink' : ''}
          >
            <IconPanelRight size={16} />
          </IconButton>
        </div>
      </div>

      {runError ? (
        <div className="flex min-h-8 flex-wrap items-center gap-2 border-b border-danger-line bg-danger-soft px-4 py-1 text-caption text-danger">
          <IconAlertTriangle size={13} />
          <span className="rounded-chip border border-danger-line bg-surface/60 px-1.5 py-[1px] font-mono font-medium">
            {runError.code}
          </span>
          <span className="min-w-0 flex-1 truncate">{runError.message}</span>
          {runError.retryable ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={onRetryRun}
              leading={<IconRefresh size={12} />}
            >
              重试
            </Button>
          ) : null}
        </div>
      ) : null}

      {notice ? (
        <div
          className={`flex min-h-8 items-center gap-2 border-b px-4 py-1 text-caption ${
            notice.kind === 'error'
              ? 'border-danger-line bg-danger-soft text-danger'
              : 'border-brand-line bg-brand-soft text-brand-strong'
          }`}
        >
          <IconInfo size={13} />
          <span className="min-w-0 flex-1 truncate">
            {notice.text}
            {notice.traceId ? (
              <span className="ml-1.5 font-mono text-faint">trace: {notice.traceId}</span>
            ) : null}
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
            后端未连接（/api）：无法发起真实运行。请确认 8000 端口服务已启动，或使用
            <span className="mx-1 font-mono">?mock=1</span>
            体验本地演示。
          </span>
          <Button
            variant="secondary"
            size="sm"
            onClick={onRetryHealth}
            leading={<IconRefresh size={12} />}
          >
            重试
          </Button>
        </div>
      ) : null}

      {isMockMode ? (
        <div className="flex min-h-7 items-center gap-2 border-b border-brand-line bg-brand-soft px-4 py-1 text-caption text-brand-strong">
          <IconInfo size={12} />
          <span>
            当前为本地 mock 事件流（fixture）：事件格式与后端契约一致，不会产生真实外部副作用。
          </span>
          <a
            href={window.location.pathname}
            className="ml-auto shrink-0 font-medium underline underline-offset-2"
          >
            切换到真实后端
          </a>
        </div>
      ) : null}

      {degraded ? (
        <div className="flex min-h-8 items-center gap-2 border-b border-warn-line bg-warn-soft px-4 py-1 text-caption text-warn">
          <IconAlertTriangle size={13} />
          <span>本次运行已降级（degraded）：模型或工具异常，已使用演示数据完成。</span>
        </div>
      ) : null}
    </header>
  );
}
