// 录制 展示页用 的三个页面实录：产物与回收(docs) / 知识库(knowledge) / 审计用量(audit)
const { openRecorder, dismissBanner, finish } = require('./rec_lib.js');

const which = process.argv[2] || 'docs';

async function smoothScroll(page, total, stepMs = 40, stepPx = 30) {
  const steps = Math.ceil(Math.abs(total) / stepPx);
  const sign = Math.sign(total);
  for (let i = 0; i < steps; i++) {
    await page.mouse.wheel(0, sign * stepPx);
    await page.waitForTimeout(stepMs);
  }
}

async function recordDocs() {
  const rec = await openRecorder({ name: 'page_docs', width: 1280, height: 800 });
  const { page, mark } = rec;
  await page.goto('https://127.0.0.1:8000/artifacts', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=全部产物', { timeout: 15000 });
  await dismissBanner(page);
  await page.waitForTimeout(1200);
  mark('STORY_START');
  // 静置看清单
  await page.waitForTimeout(1500);
  // 移到第一张卡（刚生成的 产品周报）的「预览」按钮并点击
  const prevBtn = page.locator('button', { hasText: '预览' }).first();
  const box = await prevBtn.boundingBox();
  if (box) {
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 18 });
    await page.waitForTimeout(450);
    await page.mouse.down();
    await page.mouse.up();
  } else {
    await prevBtn.click();
  }
  mark('CLICK_PREVIEW');
  await page.waitForTimeout(2600); // 等预览渲染完成
  mark('PREVIEW_SHOWN');
  // 鼠标放到预览正文区，缓慢滚动看正文
  await page.mouse.move(640, 430, { steps: 14 });
  await page.waitForTimeout(300);
  await smoothScroll(page, 330, 45, 15);
  await page.waitForTimeout(1500);
  mark('END');
  await finish(rec, 'C:\\Users\\Lenovo\\office-agent\\_stock_out\\rec\\page_docs.webm');
}

async function recordKnowledge() {
  const rec = await openRecorder({ name: 'page_knowledge', width: 1280, height: 800 });
  const { page, mark } = rec;
  await page.goto('https://127.0.0.1:8000/knowledge', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=大家常搜', { timeout: 15000 });
  await dismissBanner(page);
  await page.waitForTimeout(1200);
  mark('STORY_START');
  await page.waitForTimeout(700);
  const inp = page.getByLabel('检索知识库');
  const ib = await inp.boundingBox();
  await page.mouse.move(ib.x + 160, ib.y + ib.height / 2, { steps: 16 });
  await page.waitForTimeout(250);
  await page.mouse.down(); await page.mouse.up();
  await page.waitForTimeout(350);
  await inp.type('公文格式', { delay: 160 });
  mark('TYPED');
  await page.waitForTimeout(350);
  await page.keyboard.press('Enter');
  mark('SEARCHED');
  await page.waitForTimeout(1700);
  // 移到第一条结果并点「查看详情」
  const det = page.getByRole('button', { name: /查看知识包 公文文种与格式/ }).first();
  await page.waitForTimeout(300);
  const row = page.locator('text=公文文种与格式').first();
  const rb = await row.boundingBox();
  if (rb) await page.mouse.move(rb.x + 120, rb.y + 10, { steps: 12 });
  await page.waitForTimeout(500);
  const det2 = page.getByRole('button', { name: /查看知识包 公文文种与格式/ }).first();
  const db = await det2.boundingBox();
  if (db) {
    await page.mouse.move(db.x + db.width / 2, db.y + db.height / 2, { steps: 14 });
    await page.waitForTimeout(350);
    await page.mouse.down(); await page.mouse.up();
  } else {
    await det.click();
  }
  mark('CLICK_DETAIL');
  await page.waitForTimeout(2300);
  await page.mouse.move(700, 420, { steps: 10 });
  await smoothScroll(page, 180, 50, 12);
  await page.waitForTimeout(1400);
  mark('END');
  await finish(rec, 'C:\\Users\\Lenovo\\office-agent\\_stock_out\\rec\\page_knowledge.webm');
}

async function recordAudit() {
  const rec = await openRecorder({ name: 'page_audit', width: 1280, height: 800 });
  const { page, mark } = rec;
  await page.goto('https://127.0.0.1:8000/audit', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('text=审计用量', { timeout: 15000 });
  await page.waitForTimeout(2500);
  await dismissBanner(page);
  await page.mouse.move(680, 430, { steps: 8 });
  await page.waitForTimeout(1300);
  mark('STORY_START');
  await page.waitForTimeout(1700); // 首屏（消费金额等大数字）
  await smoothScroll(page, 420, 45, 16);
  await page.waitForTimeout(1400);
  await smoothScroll(page, 430, 45, 16);
  await page.waitForTimeout(1500);
  mark('END');
  await finish(rec, 'C:\\Users\\Lenovo\\office-agent\\_stock_out\\rec\\page_audit.webm');
}

(async () => {
  if (which === 'docs') await recordDocs();
  else if (which === 'knowledge') await recordKnowledge();
  else if (which === 'audit') await recordAudit();
  else throw new Error('unknown ' + which);
})().catch((e) => { console.error('FAIL', e); process.exit(1); });