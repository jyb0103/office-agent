import { useRef, useState } from 'react';
import {
  buildThreadMarkdown,
  copyText,
  downloadTextFile,
  safeFilename,
  SHARE_CHANNELS,
  shareText,
  systemShare,
  threadLink,
} from '../../../shared/lib/share';
import { FloatingMenu } from '../../../shared/ui/FloatingMenu';
import { IconDownload, IconLink, IconShare } from '../../../shared/ui/Icons';
import { IconButton } from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
import type { ThreadSummary } from '../../../shared/types/api';

/**
 * 会话条目上的「分享」。
 *
 * 参考软件里分享是个竖着排满一屏的渠道面板，落到会话列表这种窄栏里会撑爆，
 * 所以收成一颗图标 + 浮层：上面六个渠道（五个 IM/文档 + 复制链接），下面两个导出动作。
 * 渠道点击的真实动作见 shared/lib/share.ts——复制文案，不假装替用户发送。
 */
export function ShareMenu({ session }: { session: ThreadSummary }) {
  const [open, setOpen] = useState(false);
  const anchorRef = useRef<HTMLSpanElement>(null);
  const toast = useToast();

  const link = threadLink(session.thread_id);
  const title = session.title || '未命名会话';
  const updatedLabel = new Date(session.updated_at).toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const markdown = () =>
    buildThreadMarkdown({
      title,
      link,
      updatedAt: updatedLabel,
      messageCount: session.message_count,
      artifactCount: session.artifact_count ?? 0,
    });

  const start = async (payload: { title: string; text: string; url: string }) => {
    if (await systemShare(payload)) {
      toast.show('已打开系统分享面板', { tone: 'ok' });
      return;
    }
    const ok = await copyText(payload.text);
    return ok;
  };

  const onChannel = async (key: (typeof SHARE_CHANNELS)[number]) => {
    setOpen(false);
    const ok = await start({ title, text: shareText(title, link), url: link });
    if (!ok) {
      toast.show('复制失败：浏览器拒绝了剪贴板权限', { tone: 'warn' });
      return;
    }
    toast.show(key.hint, { tone: 'ok' });
    if (key.open) window.open(key.open, '_blank', 'noopener,noreferrer');
  };

  const onCopyLink = async () => {
    setOpen(false);
    const ok = await copyText(link);
    toast.show(ok ? '会话链接已复制' : '复制失败：浏览器拒绝了剪贴板权限', {
      tone: ok ? 'ok' : 'warn',
    });
  };

  const onCopyMarkdown = async () => {
    setOpen(false);
    const ok = await copyText(markdown());
    toast.show(ok ? '已复制 Markdown' : '复制失败：浏览器拒绝了剪贴板权限', {
      tone: ok ? 'ok' : 'warn',
    });
  };

  const onDownload = () => {
    setOpen(false);
    downloadTextFile(`${safeFilename(title)}.md`, markdown());
    toast.show('已导出 .md 文件', { tone: 'ok' });
  };

  return (
    <>
      <span ref={anchorRef} className="inline-flex">
        <IconButton
          label="分享会话"
          tip={!open}
          className={`h-6 w-6 ${open ? 'bg-surface-sunken text-ink' : ''}`}
          onClick={() => setOpen((value) => !value)}
        >
          <IconShare size={12} />
        </IconButton>
      </span>

      <FloatingMenu
        open={open}
        onClose={() => setOpen(false)}
        anchorRef={anchorRef}
        width={252}
        label="分享会话"
      >
        <div className="px-2.5 pt-0.5 pb-1.5 text-caption text-faint">分享到</div>
        <div className="grid grid-cols-3 gap-0.5 px-1.5">
          {SHARE_CHANNELS.map((channel) => (
            <button
              key={channel.key}
              type="button"
              role="menuitem"
              aria-label={channel.label}
              onClick={() => void onChannel(channel)}
              className="flex flex-col items-center gap-1 rounded-control px-1 py-1.5 transition-colors hover:bg-surface-hover"
            >
              <span
                aria-hidden
                className="grid h-7 w-7 place-items-center rounded-full text-[12px] font-semibold text-white"
                style={{ backgroundColor: channel.color }}
              >
                {channel.mark}
              </span>
              <span className="text-caption text-ink-soft">{channel.label}</span>
            </button>
          ))}
          <button
            type="button"
            role="menuitem"
            onClick={() => void onCopyLink()}
            className="flex flex-col items-center gap-1 rounded-control px-1 py-1.5 transition-colors hover:bg-surface-hover"
          >
            <span className="grid h-7 w-7 place-items-center rounded-full bg-surface-sunken text-muted">
              <IconLink size={13} />
            </span>
            <span className="text-caption text-ink-soft">复制链接</span>
          </button>
        </div>

        <div className="mt-1.5 flex items-center gap-1 border-t border-line px-1.5 py-1">
          <button
            type="button"
            role="menuitem"
            onClick={() => void onCopyMarkdown()}
            className="flex flex-1 items-center justify-center gap-1 rounded-control px-1.5 py-1 text-caption text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
          >
            复制 Markdown
          </button>
          <span className="h-3 w-px bg-line" />
          <button
            type="button"
            role="menuitem"
            onClick={onDownload}
            className="flex flex-1 items-center justify-center gap-1 rounded-control px-1.5 py-1 text-caption text-ink-soft transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <IconDownload size={11} />
            下载 .md
          </button>
        </div>
      </FloatingMenu>
    </>
  );
}
