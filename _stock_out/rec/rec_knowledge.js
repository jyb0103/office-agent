// 录制：真实跑一次“查资料”问答（公文格式 · 正文字体）
const fs = require('fs');
const { openRecorder, dismissBanner, finish, BASE, OUT } = require('./rec_lib');

const PROMPT = '公文格式里，正文一般用什么字体？';
const MAX_MS = 200000;

(async () => {
  const rec = await openRecorder({ name: 'knowledge' });
  const { page, mark } = rec;
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2200);
  const had = await dismissBanner(page);
  await page.waitForTimeout(900);
  mark('story-start banner=' + had);

  await page.getByRole('button', { name: '新建会话' }).first().click();
  await page.waitForTimeout(900);
  await page.screenshot({ path: OUT + 'rec\\knowledge_0_new.png' });
  const box = page.locator('textarea[aria-label="任务输入框"]').first();
  await box.click();
  await box.type(PROMPT, { delay: 48 });
  await page.waitForTimeout(600);
  mark('typed');
  await page.getByRole('button', { name: '发送' }).click();
  mark('sent');

  const start = Date.now();
  let sawRunning = false;
  let done = 0;
  let lastLog = 0;
  while (Date.now() - start < MAX_MS) {
    await page.waitForTimeout(1200);
    const txt = await page.evaluate(() => document.body.innerText || '');
    const running = /执行中/.test(txt);
    if (running) sawRunning = true;
    if (Date.now() - lastLog > 6000) {
      lastLog = Date.now();
      mark('running=' + running + ' tail=' + txt.slice(-160).replace(/\n+/g, ' | ').slice(-120));
    }
    if (sawRunning && !running) { done += 1; if (done >= 2) break; } else done = 0;
  }
  mark('run-finished');
  await page.waitForTimeout(1200);
  await page.screenshot({ path: OUT + 'rec\\knowledge_final.png' });
  const finalText = await page.evaluate(() => document.body.innerText || '');
  fs.writeFileSync(OUT + 'rec\\knowledge_final.txt', finalText);
  await page.waitForTimeout(1500);
  mark('story-end');
  await finish(rec);
})().catch((e) => { console.error('FATAL', e); process.exit(1); });