import { execSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv, type Plugin } from 'vite';

/**
 * 构建指纹：`<git 短 sha>-<YYYYMMDDHHmm>`。
 *
 * 为什么需要它：`frontend/dist` 与打包好的 exe 都在 .gitignore 里，`git pull` 只更新源码，
 * 不重新构建的话，本地跑起来看到的还是旧界面——而界面上没有任何东西能说明这一点，
 * 于是很容易被当成「样式/清晰度坏了」。有了指纹，页面里（设置 → 关于）和 /api/v1/health
 * 的 git_sha 一比，就知道是谁旧了。
 */
function gitShortSha(): string {
  try {
    return execSync('git rev-parse --short HEAD', {
      stdio: ['ignore', 'pipe', 'ignore'],
    })
      .toString()
      .trim();
  } catch {
    return 'nogit';
  }
}

/**
 * 前端源码内容指纹：必须与 `backend/app/core/fingerprint.py` 逐字节等价。
 *
 * 2026-12-18 之前界面只比 git sha：元数据被重写（amend / filter-branch）时 sha 变了、
 * 内容一个字节没变，用户明明重新 `npm run build` 过，黄条还是弹「前端和后端都不是这份
 * 代码」。改成比内容指纹后这种误报从根上没了。
 *
 * 两边一致的约定（改任何一边都必须同步改另一边）：
 * - 文件集合：`frontend/src` 下所有文件 + 下面四个固定文件（存在才算）；
 * - 跳过 `__pycache__` / `node_modules` / `.git` 目录与 `.pyc` / `.pyo`；
 * - 只收 ASCII 相对路径（posix 分隔），按码点序排序；
 * - 依次喂 `路径 + \0 + 内容 + \0` 进 sha256，取前 16 位；
 * - 一个文件都没有时返回空串，界面按「拿不到指纹」处理，不做判断。
 */
const FINGERPRINT_SKIP_DIRS = new Set(['__pycache__', 'node_modules', '.git']);
const FINGERPRINT_SKIP_SUFFIXES = ['.pyc', '.pyo'];
const FINGERPRINT_ROOT_FILES = [
  'frontend/index.html',
  'frontend/vite.config.ts',
  'frontend/package.json',
  'frontend/tsconfig.json',
];

function sourceFingerprint(): string {
  const frontendDir = fileURLToPath(new URL('.', import.meta.url));
  const repoRoot = fileURLToPath(new URL('..', import.meta.url));
  const rels: string[] = [];

  const walk = (dir: string) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        if (FINGERPRINT_SKIP_DIRS.has(entry.name)) continue;
        walk(full);
        continue;
      }
      let isFile = entry.isFile();
      if (!isFile && entry.isSymbolicLink()) {
        try {
          isFile = statSync(full).isFile();
        } catch {
          isFile = false;
        }
      }
      if (!isFile) continue;
      if (FINGERPRINT_SKIP_SUFFIXES.some((suffix) => entry.name.endsWith(suffix))) continue;
      rels.push(relative(repoRoot, full).split(sep).join('/'));
    }
  };

  try {
    walk(join(frontendDir, 'src'));
  } catch {
    // 没有 src 目录：下面会因列表为空返回空串
  }
  for (const rel of FINGERPRINT_ROOT_FILES) {
    if (existsSync(join(repoRoot, rel))) rels.push(rel);
  }

  // eslint-disable-next-line no-control-regex -- 只留 ASCII，避免两边排序规则不同
  const ascii = rels.filter((rel) => /^[\x00-\x7F]*$/.test(rel)).sort();
  if (ascii.length === 0) return '';

  const hash = createHash('sha256');
  for (const rel of ascii) {
    hash.update(Buffer.from(rel, 'ascii'));
    hash.update(Buffer.from([0]));
    try {
      hash.update(readFileSync(join(repoRoot, rel)));
    } catch {
      continue;
    }
    hash.update(Buffer.from([0]));
  }
  return hash.digest('hex').slice(0, 16);
}

function stamp(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}${pad(now.getHours())}${pad(now.getMinutes())}`;
}

/**
 * 把构建号写进 `dist/sw.js`。
 *
 * public/ 里的文件是原样拷贝的：之前 sw.js 的 `VERSION` 写死 `v3`，每构建一次字节都一样，
 * 浏览器就认为「这个 Service Worker 没变」，装成桌面端的窗口会一直用缓存里的旧外壳。
 * 每次构建换一个版本号，SW 才会真的走到 install → 清旧缓存 → 换新外壳。
 */
function swVersionPlugin(buildId: string) {
  return {
    name: 'oa-sw-version',
    apply: 'build' as const,
    closeBundle() {
      const target = fileURLToPath(new URL('./dist/sw.js', import.meta.url));
      if (!existsSync(target)) return;
      const source = readFileSync(target, 'utf8');
      if (!source.includes('__SW_VERSION__')) return;
      writeFileSync(target, source.replaceAll('__SW_VERSION__', buildId), 'utf8');
    },
  };
}

/**
 * 开发态把干净的 `/welcome` 指到 `public/welcome.html`；生产由后端 static_site 做同样的事。
 * 两处保持一致，页面里跳转 `/welcome` 就不用分环境。
 */
function welcomeRoutePlugin(): Plugin {
  return {
    name: 'oa-welcome-route',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        if (req.url) {
          const [pathname, query] = req.url.split('?');
          if (pathname.replace(/\/+$/, '') === '/welcome') {
            req.url = `/welcome.html${query ? `?${query}` : ''}`;
          }
        }
        next();
      });
    },
  };
}

// https://vite.dev/config/
export default defineConfig(({ mode, command }) => {
  // 默认代理到本地 8000；联调时可用 VITE_API_TARGET 指向别的后端端口。
  const env = loadEnv(mode, '.', '');
  const apiTarget = env.VITE_API_TARGET || 'http://127.0.0.1:8000';
  const buildId = `${gitShortSha()}-${stamp()}`;
  const buildFp = sourceFingerprint();

  if (command === 'serve') {
    // 启动时把真实代理目标打出来。换了后端端口却忘记同步 VITE_API_TARGET 时，
    // 页面照样渲染成功、只是数据全空——看着像「页面没出来」，而终端这行能一眼抓到。
    console.warn(`\n  [oa] API 代理 → ${apiTarget}`);
    if (!env.VITE_API_TARGET) {
      console.warn('  [oa] 未设 VITE_API_TARGET，用的是默认 8000\n');
    }
  }

  return {
    plugins: [react(), tailwindcss(), swVersionPlugin(buildId), welcomeRoutePlugin()],
    define: {
      __BUILD_ID__: JSON.stringify(buildId),
      __BUILD_FP__: JSON.stringify(buildFp),
    },
    build: {
      // 保留旧构建的 /assets/*：入口带内容哈希，每次构建换名。清空目录时，
      // 还停在旧外壳上的窗口（已安装的桌面端、或构建那几秒里打开的标签页）
      // 去要旧脚本就会 404，页面上只剩一片白。留着旧文件，最多是磁盘多几 MB。
      emptyOutDir: false,
    },
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      proxy: {
        // 所有 /api 请求（含 SSE）都走这里。
        // timeout/proxyTimeout 置 0：SSE 连接要长时间保持（运行中 + 审批挂起 180s）。
        // Accept-Encoding: identity：不让中间层压缩/缓冲事件流。
        '/api': {
          target: apiTarget,
          changeOrigin: true,
          timeout: 0,
          proxyTimeout: 0,
          headers: {
            'Accept-Encoding': 'identity',
          },
        },
      },
    },
  };
});
