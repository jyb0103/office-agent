// 录制：1280x740 工作台真实运行整段（用于展示页 05 区块 flow 实录）
const fs = require('fs');
const { openRecorder, dismissBanner, finish, BASE, OUT } = require('./rec_lib');

const PROMPT = '把这份会议纪要整理成周报，附预算表和汇报 PPT。';
const SAMPLE = 'C:\\Users\\Lenovo\\office-agent\\data\\samples\\meeting_notes.docx';
const MAX_MS = 80000;

(async () => {
  const rec = await openRecorder({ name: 'flow740', width: 1280, height: 740 });
  const { page, mark } = rec;
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2400);
  const had = await dismissBanner(page);
  await page.waitForTimeout(1200);
  mark('story-start banner=' + had);

  await page.getByRole('button', { name: '新建会话' }).first().click();
  await page.waitForTimeout(850);
  mark('new-session');

  try {
    await page.locator('input[type=file]').first().setInputFiles(SAMPLE);
  } catch (e) {
    mark('file input err ' + e.message.slice(0, 80));
  }
  mark('uploaded');
  await page.waitForTimeout(2700);

  const box = page.locator('textarea[aria-label="任务输入框"]').first();
  await box.click();
  await box.type(PROMPT, { delay: 46 });
  await page.waitForTimeout(550);
  mark('typed');
  await page.getByRole('button', { name: '发送' }).click();
  mark('sent');

  const start = Date.now();
  let sawRunning = false;
  let done = 0;
  let approved = 0;
  let lastLog = 0;
  while (Date.now() - start < MAX_MS) {
    await page.waitForTimeout(1000);
    const approve = page.getByRole('button', { name: /批准并继续|批准/ }).first();
    if (await approve.isVisible().catch(() => false)) {
      approved += 1;
      mark('approval#' + approved + ' -> click');
      await page.waitForTimeout(500);
      await approve.click().catch(() => mark('approve click fail'));
      await page.waitForTimeout(400);
      continue;
    }
    const txt = await page.evaluate(() => document.body.innerText || '');
    const running = /执行中/.test(txt);
    if (running) sawRunning = true;
    if (Date.now() - lastLog > 5000) {
      lastLog = Date.now();
      mark('running=' + running + ' | ' + txt.slice(-120).replace(/\n+/g, ' / '));
    }
    if (sawRunning && !running) { done += 1; if (done >= 2) break; }
  }
  mark('run-finished');
  await page.waitForTimeout(1600);
  await page.screenshot({ path: OUT + 'rec\\flow_final.png' });
  fs.writeFileSync(OUT + 'rec\\flow_final.txt', await page.evaluate(() => document.body.innerText || ''));
  await page.waitForTimeout(1200);
  mark('story-end');
  await finish(rec, OUT + 'rec\\flow.webm');
})().catch((e) => { console.error('FATAL', e); process.exit(1); });