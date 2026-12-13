/**
 * R104 复核：余额 3 秒淡出 + 右栏图片视频区新的 hover / 预览。
 * 右栏默认是收起的，先点「展开右栏」；主题默认深色，切浅色再截图。
 */
import { chromium } from 'playwright';

const OUT = 'E:/office_agent_review/round41';
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const ctx = await browser.newContext({
  viewport: { width: 1280, height: 720 },
  deviceScaleFactor: 1.5,
  locale: 'zh-CN',
});
const page = await ctx.newPage();
await page.goto('http://127.0.0.1:8000/', { waitUntil: 'domcontentloaded', timeout: 60000 });

// --- 1. 余额 3 秒 ---
const bar = page.locator('[aria-label="账户与运行摘要"]').first();
try {
  await bar.waitFor({ state: 'visible', timeout: 8000 });
  console.log('[出现] 余额行:', JSON.stringify((await bar.innerText()).replace(/\n/g, ' | ')));
  await bar.screenshot({ path: `${OUT}/bal_3s_before.png` });
} catch {
  console.log('[!] 8 秒内没等到余额行');
}
const t0 = Date.now();
await page.waitForTimeout(3600);
const left = await page.locator('[aria-label="账户与运行摘要"]').count();
console.log(`[+${((Date.now() - t0) / 1000).toFixed(1)}s] 余额行数量:`, left, left === 0 ? '（已淡出，对）' : '（还在，不对）');

// --- 2. 展开右栏 + 切浅色 ---
const toggle = page.locator('[aria-label="展开右栏"]').first();
await toggle.waitFor({ timeout: 15000 });
await toggle.click();
await page.waitForTimeout(500);

try {
  await page.locator('button[aria-label="切换到浅色主题"]').first().click({ timeout: 4000 });
  await page.waitForTimeout(700);
} catch {
  console.log('[!] 没切到浅色，保持深色截图');
}

// --- 3. 打开有视频产物的会话 ---
const row = page.locator('text=r100-photo-10s').first();
if (await row.count()) {
  await row.click();
  await page.waitForTimeout(2600);
  console.log('[会话] 已切到 r100-photo-10s');
}

// --- 4. 图片与视频分组 ---
const media = page.locator('text=图片与视频').first();
if (await media.count()) {
  const grid = media.locator('xpath=ancestor::section[1]');
  await grid.scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await grid.screenshot({ path: `${OUT}/media_idle.png` });

  const tile = grid.locator('[aria-label^="预览 "]').first();
  const parent = tile.locator('xpath=..');
  const box = await parent.boundingBox();
  console.log('[缩略图格子]', box ? `${Math.round(box.width)}×${Math.round(box.height)}` : '无');

  await parent.hover();
  await page.waitForTimeout(450);
  await grid.screenshot({ path: `${OUT}/media_hover.png` });

  await tile.click();
  await page.waitForTimeout(1600);
  await page.screenshot({ path: `${OUT}/media_preview.png` });
  console.log('[预览] 已点开');
} else {
  const panelText = await page.locator('text=产物仓库').first().count();
  console.log('[!] 没有图片与视频分组；产物仓库在吗:', panelText);
}

await browser.close();
