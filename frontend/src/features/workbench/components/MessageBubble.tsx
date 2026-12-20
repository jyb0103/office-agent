import { formatBytes, formatClock } from '../../../shared/lib/format';
import { IconFile, IconInfo, IconLogo } from '../../../shared/ui/Icons';
import { Markdown } from '../../../shared/ui/Markdown';
import type { ChatMessage } from '../state/workbench';

/**
 * 助手标记：18px 品牌图标，与侧边栏、桌面端应用图标同源。
 *
 * 头像属于「聊天软件」的语言，会把回答压成一条条消息；这一列要读的是文档，
 * 抬头越小，正文越像落在纸上。方形 + 品牌图形只承担「谁在说话」的定位。
 */
function AssistantMark() {
  return <IconLogo size={18} className="mt-[3px] shrink-0" />;
}

export function MessageBubble({
  message,
  showHeader = true,
}: {
  message: ChatMessage;
  /** 一轮只让第一条回复署名；后续几条接着上文写，不再重复抬头 */
  showHeader?: boolean;
}) {
  if (message.role === 'system') {
    return (
      <div className="flex justify-center">
        <div className="inline-flex max-w-[90%] items-center gap-1.5 rounded-full border border-line bg-surface-sunken px-3 py-1 text-caption text-muted">
          <IconInfo size={12} />
          <span className="whitespace-pre-wrap">{message.content}</span>
        </div>
      </div>
    );
  }

  if (message.role === 'user') {
    const attachments = message.attachments ?? [];
    return (
      <div className="flex flex-col items-end gap-1">
        {attachments.length > 0 ? (
          <div className="flex max-w-[74%] flex-wrap justify-end gap-1.5">
            {attachments.map((file) => (
              <span
                key={file.id}
                className="inline-flex max-w-full items-center gap-1.5 rounded-control border border-line bg-surface px-2 py-1 text-caption shadow-card"
              >
                <IconFile size={12} className="shrink-0 text-muted" />
                <span className="max-w-[11.25rem] truncate text-ink-soft">{file.filename}</span>
                <span className="shrink-0 tabular-nums text-faint">
                  {file.chars ? `${formatBytes(file.size)} · ${file.chars} 字` : formatBytes(file.size)}
                </span>
              </span>
            ))}
          </div>
        ) : null}
        {/* 浅底深字：用户的话是「提问」，不该比回答更重。实心品牌蓝留给发送键与
            当前选择，整段对话里只保留一个视觉焦点。 */}
        <div
          className="max-w-[74%] rounded-lg rounded-br-sm border border-user-bubble-line bg-user-bubble px-3.5 py-2 text-regular text-ink"
          data-no-i18n
          translate="no"
        >
          <div className="whitespace-pre-wrap break-words">{message.content}</div>
        </div>
        <div className="pr-1 text-caption text-faint">你 · {formatClock(message.created_at)}</div>
      </div>
    );
  }

  return (
    // data-streaming：滚动跟随用——正文后面还挂着思考过程与产物，贴容器底部会看不见正在输出的字
    <div
      className="flex items-start gap-2.5"
      data-streaming={message.streaming ? 'true' : undefined}
    >
      {showHeader ? (
        <AssistantMark />
      ) : (
        // 占位保持正文左边缘一致，但不画第二枚标记
        <span className="h-[18px] w-[18px] shrink-0" aria-hidden />
      )}
      <div className="min-w-0 flex-1">
        {showHeader ? (
          <div className="flex items-center gap-2">
            <span className="text-mini font-semibold text-ink-soft">Office Agent</span>
            <span className="text-caption text-faint">{formatClock(message.created_at)}</span>
            {message.streaming ? (
              <span className="inline-flex items-center gap-1 text-caption text-brand">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brand" />
                正在输出
              </span>
            ) : null}
          </div>
        ) : null}
        {/* 不再套白卡：主区本身就是白底，再叠一层 border + shadow 只会变成
            「卡中卡」。回答直接落在面板上，靠字号、行高和段间距建立层级。 */}
        <div
          className={`${showHeader ? 'mt-1.5' : ''} max-w-[44rem] text-ink-soft`}
          data-no-i18n
          translate="no"
        >
          <Markdown text={message.content} variant="reading" streaming={message.streaming} />
          {message.streaming ? <span className="caret" aria-hidden /> : null}
        </div>
      </div>
    </div>
  );
}
