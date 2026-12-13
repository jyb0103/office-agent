/**
 * 预装渲染用的 headless Chromium（约 130MB）。
 *
 * 首次渲染时 Remotion 会自动下载，但那时候用户正等着出片，
 * 下载失败的报错又很难懂。这里提供一步到位的预装命令：
 *   node backend/media_runtime/scripts/ensure-browser.mjs
 */
import { ensureBrowser } from '@remotion/renderer';

try {
  await ensureBrowser();
  console.log('渲染浏览器已就绪。');
} catch (error) {
  console.error(`浏览器预装失败：${error?.message || error}`);
  process.exit(1);
}
