// 演示录像公共工具：启动带录像的 Edge、注入登录 cookie、时间线记录。
const path = require('path');
const fs = require('fs');
const { chromium } = require(path.join('C:\\Users\\Lenovo\\office-agent\\frontend\\node_modules', 'playwright'));

const OUT = 'C:\\Users\\Lenovo\\office-agent\\_stock_out\\';
const REC = OUT + 'rec\\';
const BASE = 'https://127.0.0.1:8000';

function readSession() {
  return fs.readFileSync(OUT + '.demo_session', 'utf8').trim();
}

async function openRecorder({ name, width = 1280, height = 800, storage = {} }) {
  fs.mkdirSync(REC + name, { recursive: true });
  const browser = await chromium.launch({
    channel: 'msedge',
    headless: true,
    args: ['--force-device-scale-factor=1', '--hide-scrollbars', '--autoplay-policy=no-user-gesture-required'],
  });
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 1,
    locale: 'zh-CN',
    recordVideo: { dir: REC + name, size: { width, height } },
  });
  await context.addCookies([
    { name: 'oa_session', value: readSession(), domain: '127.0.0.1', path: '/', httpOnly: true, secure: true },
  ]);
  await context.addInitScript((kv) => {
    try {
      Object.entries(kv).forEach(([k, v]) => localStorage.setItem(k, v));
    } catch {}
  }, storage);
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const tPage = Date.now();
  const events = [];
  const mark = (tag) => {
    const t = Date.now() - tPage;
    events.push({ tag, ms: t });
    console.log(`[${(t / 1000).toFixed(1).padStart(6)}s] ${tag}`);
    return t;
  };
  return { browser, context, page, name, tPage, mark, events };
}

async function dismissBanner(page, timeout = 3500) {
  try {
    await page.getByLabel('忽略旧构建提示').click({ timeout });
    return true;
  } catch {
    return false;
  }
}

async function finish(rec, saveAs) {
  const { page, context, browser, name, tPage, events } = rec;
  const video = page.video();
  const file = saveAs || path.join(OUT, 'rec', name + '.webm');
  await context.close(); // 关闭上下文时 Playwright 才会把 webm 收尾
  if (video) await video.saveAs(file);
  await browser.close();
  const meta = { name, file, tPage, durationMs: Date.now() - tPage, events };
  fs.writeFileSync(path.join(OUT, 'rec', name + '.timeline.json'), JSON.stringify(meta, null, 1));
  console.log('saved', file, 'events', events.length);
  return meta;
}

module.exports = { openRecorder, dismissBanner, finish, BASE, OUT };