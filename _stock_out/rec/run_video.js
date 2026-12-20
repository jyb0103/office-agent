// 试跑「生成视频」真实任务：做一条 45 秒的科普短片：太阳为什么东升西落。
const path = require('path');
const fs = require('fs');
const OUT = 'C:\\Users\\Lenovo\\office-agent\\_stock_out\\';
const { chromium } = require(path.join('C:\\Users\\Lenovo\\office-agent\\frontend\\node_modules', 'playwright'));

const PROMPT = process.argv[2] || '做一条 45 秒的科普短片：太阳为什么东升西落。';
const TAG = process.argv[3] || 'video';
const MAX_MS = 9 * 60 * 1000;

(async () => {
  const sid = fs.readFileSync(OUT + '.demo_session', 'utf8').trim();
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, ignoreHTTPSErrors: true, locale: 'zh-CN' });
  await ctx.addCookies([{ name: 'oa_session', value: sid, domain: '127.0.0.1', path: '/', httpOnly: true, secure: true }]);
  const page = await ctx.newPage();
  page.setDefaultTimeout(15000);
  const t0 = Date.now();
  const log = (m) => console.log(`[${((Date.now() - t0) / 1000).toFixed(1).padStart(6)}s] ${m}`);
  await page.goto('https://127.0.0.1:8000/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2600);
  try { await page.getByLabel('忽略旧构建提示').click({ timeout: 2500 }); } catch {}
  await page.waitForTimeout(700);
  await page.getByRole('button', { name: '新建会话' }).first().click();
  await page.waitForTimeout(900);
  const box = page.locator('textarea[aria-label="任务输入框"]').first();
  await box.click();
  await box.type(PROMPT, { delay: 20 });
  await page.waitForTimeout(400);
  await page.getByRole('button', { name: '发送' }).click();
  log('sent: ' + PROMPT);

  const start = Date.now();
  let sawRunning = false, done = 0, approved = 0, lastLog = 0;
  while (Date.now() - start < MAX_MS) {
    await page.waitForTimeout(1500);
    const approve = page.getByRole('button', { name: /批准并继续|批准/ }).first();
    if (await approve.isVisible().catch(() => false)) {
      approved += 1;
      log('approval#' + approved + ' -> click');
      await page.screenshot({ path: OUT + `rec\\${TAG}_approval${approved}.png` });
      await approve.click().catch(() => log('approve click fail'));
      await page.waitForTimeout(600);
      continue;
    }
    const txt = await page.evaluate(() => document.body.innerText || '');
    const running = /执行中/.test(txt);
    if (running) sawRunning = true;
    if (Date.now() - lastLog > 7000) {
      lastLog = Date.now();
      log('running=' + running + ' | ' + txt.slice(-160).replace(/\n+/g, ' / '));
    }
    if (sawRunning && !running) { done += 1; if (done >= 2) break; }
  }
  log('finished done=' + done);
  await page.waitForTimeout(1800);
  await page.screenshot({ path: OUT + `rec\\${TAG}_final.png`, fullPage: false });
  fs.writeFileSync(OUT + `rec\\${TAG}_final.txt`, await page.evaluate(() => document.body.innerText || ''));
  await browser.close();
})().catch((e) => { console.error('FATAL', e); process.exit(1); });