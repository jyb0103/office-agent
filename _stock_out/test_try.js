// 验证：展示页 03 卡「在线试用」—— 选音频转写 / 麦克风录音 / 关闭清理 / file:// 提示 / 英文切换
const { chromium } = require('C:/Users/Lenovo/office-agent/frontend/node_modules/playwright');
const fs = require('fs');
const path = require('path');

const OUT = 'C:/Users/Lenovo/office-agent/_stock_out';
const SID = fs.readFileSync(path.join(OUT, '.demo_session'), 'utf8').trim();
const WAV = 'C:/Users/Lenovo/office-agent/backend/media_runtime/template/public/voice_132541_a3e131.wav';
const URL = 'https://127.0.0.1:8000/preview-welcome.html';
const FILE_URL = 'file:///C:/Users/Lenovo/Doubao/chats/2026-12-16/new-chat/' + encodeURIComponent('展示页-录音试用-预览.html');


async function openCard03(page){
  // 卡 03 在叠放的卡组里被别的卡盖住：模拟真实用户先把它拖到最上层再点开
  await page.evaluate(() => {
    const card = document.querySelector('article.hcard[data-i="2"]');
    card.scrollIntoView({ block: 'center' });
    const b = card.getBoundingClientRect();
    const x = b.left + b.width / 2, y = b.top + b.height / 2;
    card.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, pointerId: 7, clientX: x, clientY: y, isPrimary: true }));
    card.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0, pointerId: 7, clientX: x, clientY: y, isPrimary: true }));
    card.click();
  });
  await page.waitForTimeout(700);
}

(async () => {
  const browser = await chromium.launch({
    channel: 'msedge', headless: true, ignoreHTTPSErrors: true,
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--use-file-for-fake-audio-capture=' + WAV, '--autoplay-policy=no-user-gesture-required'],
  });
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 } });
  await ctx.addCookies([{ name: 'oa_session', value: SID, url: 'https://127.0.0.1:8000', httpOnly: true }]);
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', e => errs.push('[pageerror] ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errs.push('[console] ' + m.text()); });

  await page.goto(URL, { waitUntil: 'domcontentloaded', timeout: 90000 });
  await page.waitForSelector('article.hcard[data-i="2"]', { timeout: 30000 });
  await page.waitForTimeout(1200);

  // 卡片 03 文案
  const card = page.locator('article.hcard[data-i="2"]');
  await card.scrollIntoViewIfNeeded();
  console.log('CARD:', (await card.innerText()).replace(/\s+/g, ' | '));
  await page.screenshot({ path: path.join(OUT, 'try_card03.png') });

  // 打开 03
  await openCard03(page);
  await page.waitForSelector('#dmTry', { timeout: 8000 });
  await page.waitForTimeout(450);
  console.log('MODE:', await page.locator('#demoTitle').innerText(), '| k:', await page.locator('#demoKicker').innerText(), '| foot:', await page.locator('#demoFoot').innerText());
  await page.screenshot({ path: path.join(OUT, 'try_idle.png') });

  // ---- A. 选音频文件 → 真实转写 ----
  const t0 = Date.now();
  await page.setInputFiles('#dmTryFile', WAV);
  await page.waitForTimeout(250);
  console.log('TRANSCRIBING:', await page.locator('#dmTryState').innerText(), '| phase=', await page.locator('#dmTry').getAttribute('data-phase'));
  await page.screenshot({ path: path.join(OUT, 'try_transcribing.png') });
  const ok = await page.waitForSelector('#dmTryRes:not([hidden])', { timeout: 150000 }).then(() => true).catch(() => false);
  console.log('FILE RESULT ok:', ok, 'elapsed', ((Date.now() - t0) / 1000).toFixed(1) + 's');
  if (ok) {
    console.log('META:', await page.locator('#dmTryMeta').innerText());
    console.log('TEXT:', (await page.locator('#dmTryText').innerText()).slice(0, 220));
    console.log('STATE:', await page.locator('#dmTryState').innerText());
    await page.screenshot({ path: path.join(OUT, 'try_result.png') });
  } else {
    console.log('ERR:', await page.locator('#dmTryErr').innerText());
  }

  // ---- B. 麦克风录音（Edge 假设备：会给一段 440Hz 音） ----
  await page.locator('#dmTryMic').click();
  await page.waitForFunction(() => { const r = document.getElementById('dmTry'); return r && r.getAttribute('data-phase') === 'recording'; }, null, { timeout: 8000 }).catch(() => console.log('WARN: not recording phase'));
  await page.waitForTimeout(4200);
  console.log('RECORDING phase=', await page.locator('#dmTry').getAttribute('data-phase'), '| timer=', await page.locator('#dmTryTimer').innerText(), '| state=', await page.locator('#dmTryState').innerText());
  await page.screenshot({ path: path.join(OUT, 'try_recording.png') });
  await page.locator('#dmTryMic').click();
  console.log('AFTER STOP phase=', await page.locator('#dmTry').getAttribute('data-phase'));
  // 1.8s 假设备音频会被判太短或走转写：两种结果都打印
  await page.waitForFunction(() => { const r = document.getElementById('dmTry'); const p = r.getAttribute('data-phase'); return p === 'idle'; }, null, { timeout: 60000 }).catch(() => {});
  await page.waitForTimeout(300);
  console.log('MIC END phase=', await page.locator('#dmTry').getAttribute('data-phase'));
  console.log('MIC ERR:', await page.locator('#dmTryErr').isVisible() ? await page.locator('#dmTryErr').innerText() : '(none)');
  console.log('MIC META:', await page.locator('#dmTryRes').isVisible() ? await page.locator('#dmTryMeta').innerText() : '(no result)');
  console.log('MIC TEXT:', await page.locator('#dmTryRes').isVisible() ? (await page.locator('#dmTryText').innerText()).slice(0, 160) : '(no result)');
  await page.screenshot({ path: path.join(OUT, 'try_mic_end.png') });

  // ---- C. 录音中关闭弹窗 → 清理 ----
  await page.locator('#dmTryMic').click();
  await page.waitForTimeout(900);
  const before = await page.locator('#dmTry').getAttribute('data-phase');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(500);
  const openAfter = await page.evaluate(() => !!document.querySelector('.demo-modal.open'));
  console.log('ESC during', before, '→ modal still open?', openAfter, '| cleanup cleared?', await page.evaluate(() => !window.__dmTryCleanup));
  if (openAfter) { await page.locator('.demo-close').click({ force: true }).catch(() => {}); await page.waitForTimeout(300); }

  // ---- D. 英文模式下的试用面板 ----
  await page.evaluate(() => { try { localStorage.setItem('oa-lang', 'en'); } catch (e) {} });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForSelector('article.hcard[data-i="2"]', { timeout: 30000 });
  await page.waitForTimeout(800);
  console.log('EN CARD:', (await page.locator('article.hcard[data-i="2"]').innerText()).replace(/\s+/g, ' | '));
  await openCard03(page);
  await page.waitForSelector('#dmTry', { timeout: 8000 });
  await page.waitForTimeout(450);
  console.log('EN STATE:', await page.locator('#dmTryState').innerText(), '||', await page.locator('#dmTrySub').innerText());
  console.log('EN ALT:', (await page.locator('.dm-try-alt').innerText()).replace(/\s+/g, ' | '));
  console.log('EN TITLE:', await page.locator('#demoTitle').innerText(), '| k:', await page.locator('#demoKicker').innerText(), '| foot:', await page.locator('#demoFoot').innerText());
  await page.screenshot({ path: path.join(OUT, 'try_en.png') });
  await page.evaluate(() => { try { localStorage.removeItem('oa-lang'); } catch (e) {} });

  // ---- E. file:// 独立预览的提示态 ----
  const p2 = await ctx.newPage();
  p2.on('pageerror', e => errs.push('[file pageerror] ' + e.message));
  await p2.goto(FILE_URL, { waitUntil: 'domcontentloaded', timeout: 90000 });
  await p2.waitForSelector('article.hcard[data-i="2"]', { timeout: 30000 });
  await p2.waitForTimeout(800);
  await openCard03(p2);
  await p2.waitForTimeout(600);
  console.log('FILE:// notice:', await p2.locator('.dm-try-fm').count(), '|', (await p2.locator('.dm-try-fm').innerText().catch(() => '(none)')).replace(/\s+/g, ' | '));
  console.log('FILE:// link:', await p2.locator('.dm-try-fm-btn').getAttribute('href').catch(() => '(none)'));
  await p2.screenshot({ path: path.join(OUT, 'try_filemode.png') });

  console.log('ERRORS:', errs.length ? errs.join('\n') : '(none)');
  await browser.close();
})().catch(e => { console.error('TEST FAILED', e); process.exit(1); });