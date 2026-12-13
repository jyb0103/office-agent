/**
 * 构建前清理 dist/assets 里的历史产物。
 *
 * 为什么需要它：
 * `vite.config.ts` 故意设了 `emptyOutDir: false` —— 入口文件名带内容哈希，
 * 每次构建换一个名字；如果构建时把旧文件全删了，还停在旧外壳上的窗口
 * （已安装的桌面端、构建那几秒打开的标签页）去要旧脚本就会 404，页面一片白。
 *
 * 代价是文件只增不减：实测 `frontend/dist` 堆到 150.9 MB —— 两天里跑了 93 次
 * 构建，93 份 `index-*.js` 并排躺着，而 `index.html` 只引用其中 1 份。
 *
 * 规则（按"构建批次"保留，而不是按天）：
 * - `index.html` 当前引用的文件一个都不动；
 * - 同一批构建的产物 mtime 只差几秒，按 60 秒聚类成"一次构建"；
 * - 保留最近 KEEP_BUILDS 次构建的整组（桌面端热更新、构建期间打开的旧标签页都在这个范围）；
 * - 更早的删掉。超过 MAX_AGE_DAYS 的一律删（兜住长时间没构建的仓库）。
 *
 * 只动 `dist/assets` 下的 .js / .css，icons、sw.js、manifest 一律不碰。
 */
import { readFileSync, readdirSync, statSync, unlinkSync } from 'node:fs';
import path from 'node:path';

const KEEP_BUILDS = 4;
const BUILD_GAP_MS = 60 * 1000;
const MAX_AGE_DAYS = 7;
const KEEP_EXT = new Set(['.js', '.css']);

/**
 * @param {string} distDir dist 目录绝对路径
 * @returns {{ removed: number, freedBytes: number, kept: number, builds: number }} 摘要
 */
export function pruneDist(distDir) {
  const assetsDir = path.join(distDir, 'assets');
  let names;
  try {
    names = readdirSync(assetsDir);
  } catch {
    return { removed: 0, freedBytes: 0, kept: 0, builds: 0 };
  }

  const files = [];
  for (const name of names) {
    if (!KEEP_EXT.has(path.extname(name).toLowerCase())) continue;
    const full = path.join(assetsDir, name);
    try {
      const stat = statSync(full);
      if (stat.isFile()) files.push({ name, full, mtime: stat.mtimeMs, size: stat.size });
    } catch {
      // 读不到的跳过
    }
  }

  // 当前外壳引用的文件：`assets/index-xxx.js` 里的文件名部分
  const referenced = new Set();
  try {
    const html = readFileSync(path.join(distDir, 'index.html'), 'utf8');
    for (const match of html.matchAll(/assets\/([^"'\s>]+)/g)) referenced.add(match[1]);
  } catch {
    // 没有 index.html（首次构建）就只按批次清
  }

  // 按 mtime 降序聚类：相邻两个相差超过 60s 就是新的一批
  files.sort((a, b) => b.mtime - a.mtime);
  const keep = new Set();
  let builds = 0;
  let lastMtime = 0;
  for (const file of files) {
    if (builds === 0 || lastMtime - file.mtime > BUILD_GAP_MS) {
      builds += 1;
      lastMtime = file.mtime;
    }
    if (builds <= KEEP_BUILDS) keep.add(file.name);
  }

  const maxAgeCutoff = Date.now() - MAX_AGE_DAYS * 24 * 3600 * 1000;
  let removed = 0;
  let freedBytes = 0;
  let kept = 0;

  for (const file of files) {
    if (referenced.has(file.name)) {
      kept += 1;
      continue;
    }
    const inRecentBuild = keep.has(file.name) && file.mtime >= maxAgeCutoff;
    if (inRecentBuild) {
      kept += 1;
      continue;
    }
    try {
      unlinkSync(file.full);
      removed += 1;
      freedBytes += file.size;
    } catch {
      // 文件被前端进程占用时跳过，下次构建再清。
    }
  }

  return { removed, freedBytes, kept, builds };
}

// 允许直接 `node scripts/prune-dist.mjs` 手动跑一次
if (process.argv[1] && import.meta.url.endsWith(path.basename(process.argv[1]))) {
  const distDir = path.resolve(import.meta.dirname, '..', 'dist');
  const result = pruneDist(distDir);
  const mb = (result.freedBytes / 1024 / 1024).toFixed(1);
  console.log(
    `[prune-dist] 构建批次 ${result.builds}，删除 ${result.removed} 个历史产物，回收 ${mb} MB，保留 ${result.kept} 个`,
  );
}
