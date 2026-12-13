/**
 * 版本号同步复核：左栏品牌角标 + 身份卡菜单里的「检查更新」。
 * 两处都该是 V0.3.0，且都从 /health 与 /account/me 来，不是写死的。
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
await page.goto('http://127.0.0.1:8000/', { waitUntil: 'networkidle', timeout: 60000 });
await page.waitForTimeout(3000);

const isDark = await page.evaluate(() => document.documentElement.classList.contains('dark'));
if (isDark) {
  await page.locator('button[aria-label="切换到浅色主题"]').first().click();
  await page.waitForTimeout(800);
}

const badge = page.locator('text=V0.3.0 · 本地').first();
await badge.waitFor({ timeout: 20000 });
console.log('[品牌角标]', await badge.innerText());
await page.locator('header, body').first().screenshot({ path: `${OUT}/_ver_full.png` }).catch(() => {});

// 品牌区那一小块
const brand = badge.locator('xpath=ancestor::div[3]');
await brand.screenshot({ path: `${OUT}/ver_brand.png` });

// 打开身份卡菜单
await page.locator('button[aria-label="打开用户菜单"]').first().click();
await page.waitForTimeout(600);
const updateRow = page.locator('text=检查更新').first();
await updateRow.waitFor({ timeout: 10000 });
const rowText = await updateRow.locator('xpath=..').innerText();
console.log('[检查更新行]', JSON.stringify(rowText.replace(/\n/g, ' | ')));
await updateRow.locator('xpath=..').screenshot({ path: `${OUT}/ver_update_row.png` });

const menu = page.locator('[role="menu"]').first();
if (await menu.count()) await menu.screenshot({ path: `${OUT}/ver_menu.png` });

await page.screenshot({ path: `${OUT}/ver_page_full.png` });
await browser.close();
