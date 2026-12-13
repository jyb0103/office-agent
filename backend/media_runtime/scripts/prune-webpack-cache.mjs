/**
 * 清理 Remotion 的 webpack 磁盘缓存。
 *
 * 为什么需要这一步：
 *   Remotion 的 bundle() 默认开着 webpack 持久化缓存，缓存目录按
 *   「webpack 配置哈希」分桶，而配置里包含 entry 路径。本项目的每次渲染
 *   都用一个新的 tmp/<随机> 项目目录，哈希因此必然不同 —— 也就是说
 *   每渲染一次就新建一个约 248 MB 的缓存桶，且永远不会被复用。
 *   积累 100 次渲染就是 25 GB。
 *
 * 因此 render.mjs 已经关掉了缓存（enableCaching: false）。这个脚本是
 * 第二道防线：万一缓存被别的入口（remotion studio、旧版本调用）重新写出来，
 * 启动时按「体积上限 + 保留天数」把历史桶裁掉。
 *
 * 用法：
 *   node scripts/prune-webpack-cache.mjs            # 用默认阈值
 *   node scripts/prune-webpack-cache.mjs --max-mb 512 --days 3
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MEDIA_RUNTIME_ROOT = path.resolve(HERE, '..');
const CACHE_ROOT = path.join(MEDIA_RUNTIME_ROOT, 'node_modules', '.cache', 'webpack');

const DEFAULT_MAX_BYTES = 1024 * 1024 * 1024; // 1 GB
const DEFAULT_MAX_AGE_DAYS = 2;
const HASH_DIR = /^[0-9a-f]{32}$/;

/** 递归计算目录字节数。读不了的项按 0 处理，绝不抛错。 */
function dirSize(dir) {
  let total = 0;
  let entries;
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return 0;
  }
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    try {
      if (entry.isDirectory()) {
        total += dirSize(full);
      } else if (entry.isFile()) {
        total += fs.statSync(full).size;
      }
    } catch {
      // 正在被写入或权限不足，跳过
    }
  }
  return total;
}

/** 列出所有缓存桶：{ 环境目录: [{ path, size, mtimeMs }] } */
function collectBuckets() {
  const buckets = [];
  let envDirs;
  try {
    envDirs = fs.readdirSync(CACHE_ROOT, { withFileTypes: true });
  } catch {
    return buckets;
  }
  for (const env of envDirs) {
    if (!env.isDirectory() || !env.name.startsWith('remotion-')) continue;
    const envPath = path.join(CACHE_ROOT, env.name);
    let children;
    try {
      children = fs.readdirSync(envPath, { withFileTypes: true });
    } catch {
      continue;
    }
    for (const child of children) {
      if (!child.isDirectory() || !HASH_DIR.test(child.name)) continue;
      const full = path.join(envPath, child.name);
      let mtimeMs = 0;
      try {
        mtimeMs = fs.statSync(full).mtimeMs;
      } catch {
        mtimeMs = 0;
      }
      buckets.push({ path: full, size: dirSize(full), mtimeMs });
    }
  }
  return buckets;
}

/**
 * 按「保留最新的、且总体积不超上限」的规则裁剪缓存。
 * 返回 { scanned, kept, removed, freedBytes }。
 */
export function pruneWebpackCache(options = {}) {
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_BYTES;
  const maxAgeDays = options.maxAgeDays ?? DEFAULT_MAX_AGE_DAYS;
  const log = options.log ?? (() => {});

  const buckets = collectBuckets();
  if (!buckets.length) {
    return { scanned: 0, kept: 0, removed: 0, freedBytes: 0 };
  }

  // 新的在前：优先保留最近用过的
  buckets.sort((a, b) => b.mtimeMs - a.mtimeMs);

  const cutoff = Date.now() - maxAgeDays * 24 * 60 * 60 * 1000;
  let running = 0;
  let kept = 0;
  let removed = 0;
  let freedBytes = 0;

  for (const bucket of buckets) {
    const tooOld = bucket.mtimeMs < cutoff;
    const overBudget = running + bucket.size > maxBytes;
    if (tooOld || overBudget) {
      try {
        fs.rmSync(bucket.path, { recursive: true, force: true });
        removed++;
        freedBytes += bucket.size;
      } catch (error) {
        log(`缓存清理失败（忽略）：${bucket.path} -> ${error.message}`);
      }
    } else {
      running += bucket.size;
      kept++;
    }
  }

  return { scanned: buckets.length, kept, removed, freedBytes };
}

function main() {
  const args = process.argv.slice(2);
  const readArg = (name) => {
    const idx = args.indexOf(name);
    return idx === -1 ? null : Number(args[idx + 1]);
  };
  const maxMb = readArg('--max-mb');
  const days = readArg('--days');

  const result = pruneWebpackCache({
    maxBytes: Number.isFinite(maxMb) ? maxMb * 1024 * 1024 : undefined,
    maxAgeDays: Number.isFinite(days) ? days : undefined,
    log: (message) => process.stderr.write(`${message}\n`),
  });

  if (!result.scanned) {
    console.log('没有 webpack 缓存需要清理。');
    return;
  }
  console.log(
    `扫描 ${result.scanned} 个缓存桶：保留 ${result.kept}，删除 ${result.removed}，释放 ${(result.freedBytes / 1048576).toFixed(1)} MB。`,
  );
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main();
}
