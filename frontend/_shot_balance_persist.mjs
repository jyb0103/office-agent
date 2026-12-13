/**
 * 余额常驻 + 「约 N 轮」实机复核。
 * 1) 新会话（没跑过）：只该有余额那一行；
 * 2) 跑一轮之后：余额前面接上「运行完成 · 产物 N 个」。
 * 真模式跑一轮，余额会掉几分钱。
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

const bar = page.locator('[aria-label="账户与运行摘要"]').first();

// 等余额真的出来（异步查询）
for (let i = 0; i < 30; i += 1) {
  const text = (await bar.count()) ? await bar.innerText() : '';
  if (/余额\s*¥/.test(text)) break;
  await page.waitForTimeout(500);
}
console.log('[1] 空会话那一行:', JSON.stringify((await bar.innerText()).replace(/\n/g, ' | ')));
await bar.screenshot({ path: `${OUT}/bal_persist_idle.png` });
await page.screenshot({ path: `${OUT}/bal_persist_idle_full.png` });

const box = page.locator('textarea[aria-label="任务输入框"]');
await box.fill('一句话说明你能做什么');
await page.locator('button[aria-label="发送"]').click();
try {
  await page.locator('text=运行完成').first().waitFor({ timeout: 180000 });
} catch {
  console.log('[!] 没等到运行完成');
}
await page.waitForTimeout(3000);
console.log('[2] 跑完那一行:', JSON.stringify((await bar.innerText()).replace(/\n/g, ' | ')));
await bar.screenshot({ path: `${OUT}/bal_persist_done.png` });
await page.screenshot({ path: `${OUT}/bal_persist_done_full.png` });

await browser.close();
