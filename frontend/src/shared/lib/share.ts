/**
 * 分享会话：拼链接、复制文案、导出 Markdown。
 *
 * 微信 / 企业微信 / QQ / 钉钉 / 腾讯文档都没有「网页里一键投递」的公开能力——
 * 要么接各自的企业应用与密钥，要么走分享 SDK。所以这里的渠道按钮做的是**能立刻用**的那一步：
 * 把「标题 + 链接」放进剪贴板（移动端优先交给系统的分享面板），
 * 用户切到对应 App 粘贴即可。按钮上的说明写清楚了这一点，不做假装发送。
 */

export interface ShareChannel {
  key: 'wechat' | 'wecom' | 'qq' | 'dingtalk' | 'docs';
  label: string;
  /** 图标位里的单字：不画各家 logo（会被误认成官方集成），用品牌色 + 单字区分 */
  mark: string;
  color: string;
  /** 点完之后告诉用户下一步做什么 */
  hint: string;
  /** 需要顺手打开的网页（腾讯文档这类有网页端的才有） */
  open?: string;
}

export const SHARE_CHANNELS: ShareChannel[] = [
  {
    key: 'wechat',
    label: '微信',
    mark: '微',
    color: '#07c160',
    hint: '已复制分享文案，打开微信粘贴给同事',
  },
  {
    key: 'wecom',
    label: '企业微信',
    mark: '企',
    color: '#0082ef',
    hint: '已复制分享文案，打开企业微信粘贴',
  },
  { key: 'qq', label: 'QQ', mark: 'Q', color: '#12b7f5', hint: '已复制分享文案，打开 QQ 粘贴' },
  {
    key: 'dingtalk',
    label: '钉钉',
    mark: '钉',
    color: '#1e9eff',
    hint: '已复制分享文案，打开钉钉粘贴',
  },
  {
    key: 'docs',
    label: '腾讯文档',
    mark: '文',
    color: '#2e7cf6',
    hint: '已复制分享文案，并打开腾讯文档，粘贴即可成文',
    open: 'https://docs.qq.com/desktop',
  },
];

/** 会话的可分享链接（绝对地址；SSR / 测试环境退化为相对路径）。 */
export function threadLink(threadId: string): string {
  const path = `/threads/${threadId}`;
  if (typeof window === 'undefined' || !window.location) return path;
  return `${window.location.origin}${path}`;
}

/** 分享文案：标题 + 链接，粘到聊天窗口里对方点开就能进这个会话。 */
export function shareText(title: string, link: string): string {
  return `${title || '未命名会话'}\n${link}`;
}

/** 复制到剪贴板；不安全上下文（http 非 localhost）没有 clipboard API，退回 execCommand。 */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // 继续走退路
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.top = '-1000px';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(area);
    return ok;
  } catch {
    return false;
  }
}

/** 先试系统分享面板（手机上有微信/QQ/钉钉），没有就返回 false 让调用方走复制。 */
export async function systemShare(payload: {
  title: string;
  text: string;
  url: string;
}): Promise<boolean> {
  const nav = navigator as Navigator & { share?: (data: ShareData) => Promise<void> };
  if (typeof nav.share !== 'function') return false;
  try {
    await nav.share(payload);
    return true;
  } catch {
    // 用户取消（AbortError）也算「走过了系统面板」，不再补一次复制
    return true;
  }
}

export interface ShareDocMeta {
  title: string;
  link: string;
  updatedAt?: string;
  messageCount?: number;
  artifactCount?: number;
}

/** 导出成 .md：给对方一份能离线看、也能再编辑的会话摘要。 */
export function buildThreadMarkdown(meta: ShareDocMeta): string {
  const lines = [`# ${meta.title || '未命名会话'}`, ''];
  if (meta.updatedAt) lines.push(`- 最近更新：${meta.updatedAt}`);
  if (typeof meta.messageCount === 'number') lines.push(`- 消息数：${meta.messageCount}`);
  if (typeof meta.artifactCount === 'number' && meta.artifactCount > 0) {
    lines.push(`- 产物数：${meta.artifactCount}`);
  }
  lines.push(`- 会话链接：${meta.link}`, '', '---', '', '由 Office Agent 导出。');
  return lines.join('\n');
}

/** 触发浏览器下载（Blob → a[download]），不上传、不联网。 */
export function downloadTextFile(filename: string, content: string, mime = 'text/markdown') {
  const blob = new Blob([content], { type: `${mime};charset=utf-8` });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  // 给浏览器一点时间取数据再回收，立刻 revoke 在部分浏览器里会下到空文件
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** 文件名里不能出现的字符替换掉，避免下载被浏览器改名成 download(1).md */
export function safeFilename(name: string): string {
  const cleaned = name
    .replace(/[\\/:*?"<>|]+/g, '-')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 40);
  return cleaned || '会话';
}
