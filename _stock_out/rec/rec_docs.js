// 录制：真实跑一次“交付四件套”（上传会议纪要 → 一句话 → 审批 → 产物）
const fs = require('fs');
const { openRecorder, dismissBanner, finish, BASE, OUT } = require('./rec_lib');

const PROMPT = '把这份会议纪要整理成周报，附预算表和汇报 PPT。';
const SAMPLE = 'C:\\Users\\Lenovo\\office-agent\\data\\samples\\meeting_notes.docx';
const MAX_MS = 360000;

(async () => {
  const rec = await openRecorder({ name: 'docs' });
  const { page, mark } = rec;
  await page.goto(BASE + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2200);
  const had = await dismissBanner(page);
  await page.waitForTimeout(900);
  mark('story-start banner=' + had);

  await page.getByRole('button', { name: '新建会话' }).first().click();
  await page.waitForTimeout(900);

  // 上传会议纪要
  try {
    await page.locator('input[type=file]').first().setInputFiles(SAMPLE);
  } catch (e) {
    mark('file input err ' + e.message.slice(0, 80));
  }
  mark('uploaded');
  await page.waitForTimeout(2600);
  await page.screenshot({ path: OUT + 'rec\\docs_1_uploaded.png' });

  const box = page.locator('textarea[aria-label="任务输入框"]').first();
  await box.click();
  await box.type(PROMPT, { delay: 46 });
  await page.waitForTimeout(500);
  mark('typed');
  await page.screenshot({ path: OUT + 'rec\\docs_2_typed.png' });
  await page.getByRole('button', { name: '发送' }).click();
  mark('sent');

  const start = Date.now();
  let sawRunning = false;
  let done = 0;
  let approved = 0;
  let lastLog = 0;
  let lastTxt = '';
  while (Date.now() - start < MAX_MS) {
    await page.waitForTimeout(1100);
    // 审批卡：出现就点
    const approve = page.getByRole('button', { name: /批准并继续|批准/ }).first();
    if (await approve.isVisible().catch(() => false)) {
      approved += 1;
      mark('approval#' + approved + ' -> click');
      await page.screenshot({ path: OUT + 'rec\\docs_3_approval' + approved + '.png' });
      await page.waitForTimeout(700);
      await approve.click().catch(() => mark('approve click fail'));
      await page.waitForTimeout(500);
      continue;
    }
    const txt = await page.evaluate(() => document.body.innerText || '');
    const running = /执行中/.test(txt);
    if (running) sawRunning = true;
    if (Date.now() - lastLog > 6000) {
      lastLog = Date.now();
      mark('running=' + running + ' | ' + txt.slice(-150).replace(/\n+/g, ' / ').slice(-120));
    }
    if (sawRunning && !running && txt !== lastTxt) { lastTxt = txt; done += 1; if (done >= 2) break; }
    else if (txt !== lastTxt) done = 0;
  }
  mark('run-finished');
  await page.waitForTimeout(1400);
  await page.screenshot({ path: OUT + 'rec\\docs_final.png' });
  const finalText = await page.evaluate(() => document.body.innerText || '');
  fs.writeFileSync(OUT + 'rec\\docs_final.txt', finalText);
  await page.waitForTimeout(1500);
  mark('story-end');
  await finish(rec, OUT + 'rec\\docs_raw.webm');
})().catch((e) => { console.error('FATAL', e); process.exit(1); });