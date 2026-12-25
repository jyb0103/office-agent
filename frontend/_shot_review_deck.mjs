// 评审汇报版幻灯片的渲染实拍：逐页截图，检查排版是否有溢出/缺字。
// 放在 frontend/ 下是为了让 node 直接解析 frontend/node_modules 里的 playwright。
import { chromium } from 'playwright';
import path from 'node:path';

const repo = 'C:/Users/16650/WorkBuddy/Worktrees/office-agent-mvp/master-d1f26b0f';
const html = 'file:///' + path.join(repo, 'docs/tech/19-project-review-slides.html').replace(/\\/g, '/');
const outDir = path.join(repo, '_work/review-deck-shots');

const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1 });
await page.goto(html, { waitUntil: 'load' });
await page.waitForTimeout(600);

const slides = page.locator('section.slide');
const total = await slides.count();
console.log('slides found:', total);

for (const idx of [0, 1, 2, 3, 4, 6, 8, 11, 12]) {
  if (idx >= total) continue;
  // 幻灯片是「一页一屏」的展示型 deck，只有 .active 可见，直接切类名最稳。
  await page.evaluate((i) => {
    document.querySelectorAll('.slide').forEach((s, k) => s.classList.toggle('active', k === i));
  }, idx);
  await page.waitForTimeout(400);
  const info = await slides.nth(idx).evaluate((el) => {
    const body = el.querySelector('.content-body, .two-col-grid');
    return {
      title: el.querySelector('.slide-title')?.textContent?.trim() ?? '',
      overflow: el.scrollHeight > el.clientHeight + 2,
      bodyChars: body ? body.innerText.trim().length : 0,
      bodyClipped: body ? body.scrollHeight > body.clientHeight + 2 : false,
    };
  });
  console.log(`#${idx + 1}`, JSON.stringify(info));
  await slides.nth(idx).screenshot({ path: path.join(outDir, `slide-${String(idx + 1).padStart(2, '0')}.png`) });
}

await browser.close();
console.log('shots ->', outDir);
