/**
 * 把服务端文件存到本机。
 *
 * 为什么不直接用 `<a href download>` 或 `window.open(url)`：
 *   - `window.open` 指向「附件」地址会顺手留下一个空白标签页；连着点几次，
 *     浏览器就把后面的当成弹窗拦掉——用户看到的现象正是「第二次点击没反应」；
 *   - 直接 `href` 走浏览器自己的下载通道，同一地址第二次点击还能不能落盘，
 *     取决于各家的缓存与去重策略（Chrome / Edge / 装了 PWA 的窗口各不相同），
 *     我们控制不了，也没法给用户反馈。
 *
 * 现在每次点击都自己取一份 blob，再造一个**全新的** objectURL 点一下：
 * 对浏览器来说每次都是一个新文件，点几次都能落盘；objectURL 用完立刻回收，
 * 不会把整份文件一直挂在内存里，也不会出现「第一次能用，第二次指向已失效地址」。
 */
import { apiAuthHeaders } from '../config/runtime';

export async function fetchRemoteFile(
  url: string,
  options: { signal?: AbortSignal } = {},
): Promise<Blob> {
  const response = await fetch(url, {
    // 产物是同地址重复下载：不吃缓存，才能保证每次拿到的都是完整的这一份
    cache: 'no-store',
    credentials: 'same-origin',
    headers: apiAuthHeaders(),
    signal: options.signal,
  });
  if (!response.ok) {
    throw new Error(`下载失败（HTTP ${response.status}）`);
  }
  return response.blob();
}

export async function saveRemoteFile(
  url: string,
  filename: string,
  options: { signal?: AbortSignal } = {},
): Promise<void> {
  const blob = await fetchRemoteFile(url, options);
  saveBlob(blob, filename);
}

/**
 * 保存前端生成的文本资料（Markdown / CSV / TXT）。
 *
 * 知识库的检查清单和模板不经过服务端：直接在浏览器里拼 Blob，用户点“下载”
 * 就能拿到一份可编辑的文件。和远端下载一样，每次新建 objectURL，用完回收。
 */
export function saveTextFile(
  filename: string,
  content: string,
  mimeType = 'text/plain;charset=utf-8',
): void {
  const blob = new Blob([content], { type: mimeType });
  saveBlob(blob, filename);
}

function saveBlob(blob: Blob, filename: string): void {
  // Windows 文件名不能含 : * ? " < > | 等字符；知识包标题里的“：”直接落盘会被浏览器替换，
  // 这里统一换成下划线，保证下载名和用户看到的资料名一致、可预期。
  const safeName = filename.replace(/[\\/:*?"<>|]/g, '_').trim() || 'download';
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = safeName;
  anchor.rel = 'noopener';
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  // 立刻 revoke 在部分浏览器里会下到空文件；一秒后回收，内存也不会长期占着
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}
