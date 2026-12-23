/* 验证：工作台运行中切到别的页面，任务不中断；回来自动续上并拿到结果。 */
const fs = require('node:fs');
const { chromium } = require('C:/Users/Lenovo/office-agent/frontend/node_modules/playwright');

(async () => {
  const sid = fs.readFileSync('C:/Users/Lenovo/office-agent/_stock_out/.demo_session', 'utf8').trim();
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addCookies([{ name: 'oa_session', value: sid, domain: '127.0.0.1', path: '/' }]);
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));

  await page.goto('http://127.0.0.1:8000/?run_mode=mock', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('textarea', { timeout: 25000 });
  await page.waitForTimeout(1200);

  const textarea = page.locator('textarea').first();
  await textarea.click();
  await textarea.fill('帮我整理一份本周工作周报');
  const respPromise = page.waitForResponse((r) => r.url().includes('/runs/stream'), { timeout: 15000 }).catch(() => null);
  await textarea.press('Enter');
  const resp = await respPromise;
  console.log('stream response:', resp ? resp.status() : 'none');
  await page.waitForTimeout(1000);

  const threadId = await page.evaluate(() => localStorage.getItem('oa:last-thread'));
  console.log('threadId=', threadId);
  if (!threadId) throw new Error('没有拿到 threadId，可能没发出去');

  // 切到其他页面（整页导航 → 工作台卸载、SSE 断开）
  let abortedAt = 0;
  page.on('requestfailed', (r) => {
    if (r.url().includes('/runs/stream')) abortedAt = Date.now();
  });
  await page.goto('http://127.0.0.1:8000/artifacts');
  await page.waitForTimeout(1200);

  const mid = await page.evaluate(async (tid) => {
    const r = await fetch('/api/v1/runs?thread_id=' + tid + '&status=running');
    const j = await r.json();
    return { running: (j.runs || []).length, statuses: (j.runs || []).map((x) => x.status) };
  }, threadId);
  console.log('on /artifacts, backend running runs =', JSON.stringify(mid));

  // 回到工作台：应恢复会话并自动续上正在跑的任务
  await page.goto('http://127.0.0.1:8000/?run_mode=mock', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('textarea', { timeout: 25000 });

  // 等后端这一轮真正结束（completed），再留时间给前端对齐
  let final = null;
  for (let i = 0; i < 90; i++) {
    await page.waitForTimeout(1000);
    const res = await page.evaluate(async (tid) => {
      const r = await fetch('/api/v1/threads/' + tid);
      const j = await r.json();
      const msgs = (j.messages || []).filter((m) => m.role === 'assistant');
      return { count: msgs.length, last: msgs.length ? msgs[msgs.length - 1].content : '' };
    }, threadId);
    if (res.count > 0) {
      final = res;
      break;
    }
  }
  await page.waitForTimeout(3000);
  const bodyText = await page.evaluate(() => document.body.innerText);
  console.log('assistant messages:', final ? final.count : 0);
  console.log('last reply head:', final ? final.last.slice(0, 40) : '(none)');
  console.log('UI has interrupted text?', /已中断|这一轮没有跑完/.test(bodyText));
  const tail = final ? final.last.replace(/\s+/g, '').slice(-16) : '';
  console.log('UI shows final reply tail?', tail ? bodyText.replace(/\s+/g, '').includes(tail) : false);
  console.log('pageerrors:', JSON.stringify(errors));
  await page.screenshot({ path: 'C:/Users/Lenovo/office-agent/_stock_out/e2e_back.png' });
  await browser.close();
})().catch((e) => {
  console.error('E2E FAILED:', e);
  process.exit(1);
});