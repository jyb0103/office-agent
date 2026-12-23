/**
 * 后端媒体渲染入口。
 *
 * 后端（Python）把一段 JSON 写进 stdin，这里完成「打包 → 渲染 → 产出文件」，
 * 再把 JSON 结果写回 stdout。中间不打印任何东西到 stdout——
 * stdout 只有协议内容，渲染库的日志一律走 stderr，否则后端会解析失败。
 *
 * 用法：
 *   node render.mjs < request.json
 *
 * 请求字段：
 *   project_dir      必填。临时项目目录，里面要有 index.ts / Root.tsx
 *   composition_id   选哪个合成；不填就用目录里的第一个
 *   output           必填。产物文件绝对路径（.mp4 / .png / .webm / .mov）
 *   codec            h264（默认）| vp8 | vp9 | prores | gif
 *   props            传给合成的 inputProps
 *   still            true 时渲染单帧 PNG（output 必须是 .png）
 *   frame            still 时渲第几帧，默认 0。看成品效果应传时长的一半——
 *                    第 0 帧通常还在入场前，渲出来是空画面
 *   width/height     可选，覆盖合成默认尺寸
 *   fps              可选，覆盖合成默认帧率
 *   timeout_sec      可选，渲染超时（秒），默认 900
 */

import os from 'node:os';
import { bundle } from '@remotion/bundler';
import {
  ensureBrowser,
  getCompositions,
  renderMedia,
  renderStill,
} from '@remotion/renderer';
import { pruneWebpackCache } from './scripts/prune-webpack-cache.mjs';

let responded = false;

/**
 * 只允许写一次协议 JSON；stdout 一旦断开（父进程退出）不能把 Node 带崩。
 * exit=true 用于失败路径：写完就让进程退出，避免 Remotion 浏览器/子进程句柄
 * 残留导致 Python 侧一直等到超时（表现为“渲染进程没有回话”）。
 */
function send(payload, options = {}) {
  if (responded) return;
  responded = true;
  const { exit = false } = options;
  let done = false;
  const finish = () => {
    if (done) return;
    done = true;
    if (exit) process.exit(1);
  };
  try {
    process.stdout.write(JSON.stringify(payload), finish);
  } catch {
    finish();
  }
  if (exit) setTimeout(finish, 300);
}

process.stdout.on('error', () => {});
process.stderr.on('error', () => {});

const STABLE_ERROR_RE =
  /FFmpeg quit|while piping frame|\bEPIPE\b|\bEOF\b|Target closed|browser has disconnected|Browser was closed|SIGKILL|SIGSEGV|killed/i;

function isTransient(error) {
  const message = error?.message || String(error);
  return STABLE_ERROR_RE.test(message);
}

function readIntEnv(name, fallback, min, max) {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.min(max, Math.max(min, parsed));
}

function readStdin() {
  return new Promise((resolve, reject) => {
    let buffer = '';
    process.stdin.setEncoding('utf8');
    process.stdin.on('data', (chunk) => {
      buffer += chunk;
    });
    process.stdin.on('end', () => resolve(buffer));
    process.stdin.on('error', reject);
  });
}

function log(message) {
  process.stderr.write(`[render] ${message}\n`);
}

/** 把 Remotion / Node 的报错压成一行人话，前端要直接显示。 */
function explain(error) {
  const message = error?.message || String(error);
  // 0) 循环依赖导致的 TDZ：真实运行里出现过 scene 反向 import Root.tsx 的 THEME，
  //    打包能过、渲染第一帧才报 Cannot access 'THEME' before initialization。
  const tdz = message.match(/Cannot access '([^']+)' before initialization/);
  if (tdz) {
    return (
      `模块循环依赖/初始化顺序错误：Cannot access '${tdz[1]}' before initialization。` +
      `通常是 scene 文件反向 import Root.tsx 里的 THEME/共享常量，形成 Root ↔ scene 循环；` +
      `请把 THEME 移到独立 theme.ts（import { makeMotionTheme } from './motion-kit'），` +
      `Root.tsx 与所有 scene 都从 './theme' 导入，不要从 './Root' 导入变量。` +
      `原始报错：${message.split('\n').slice(0, 2).join(' ').slice(0, 200)}`
    );
  }
  // 1) 素材加载失败：Remotion 报 "Error loading image with src: ..."。这类报错里
  //    常带 "browser may have logged errors" 之类的尾缀，绝不能被当成浏览器坏了
  //    ——2026-12-18 实测：素材别名 404 被误报成「渲染浏览器不可用」，模型信了，
  //    以为自己修不了，连着重试 6 次、干等 5 分钟超时。
  if (/Error loading (image|audio|video|media|file)/i.test(message)) {
    const found = message.match(/Error loading \w+ with src:\s*([^\s]+)/i);
    const src = found ? found[1] : '';
    return (
      `素材加载失败${src ? `（${src}）` : ''}：渲染工程里找不到这个文件。` +
      `请检查分镜里写的素材名是否已在 assets 里建立映射，` +
      `或重新用 media.fetch_asset / 上传文件拿到正确文件名后再试。` +
      `原始报错：${message.split('\n').slice(0, 2).join(' ').slice(0, 300)}`
    );
  }
  // 2) 真正的浏览器不可用只认启动 / 连接类字样，不认泛泛的 "browser"。
  if (
    /Failed to launch|Could not find (a )?(Chrome|Chromium)|browser executable|ensureBrowser|Target closed|browser has disconnected|Browser was not launched|spawn .*ENOENT/i.test(
      message,
    )
  ) {
    return `渲染浏览器不可用：${message}。可在 backend/media_runtime 下跑 node scripts/ensure-browser.mjs 补装。`;
  }
  if (/ENOSPC|EACCES|EPERM/i.test(message)) {
    return `写入产物失败：${message}`;
  }
  return message.split('\n').slice(0, 4).join(' ').slice(0, 600);
}

async function main() {
  const raw = await readStdin();
  let request;
  try {
    request = JSON.parse(raw);
  } catch (error) {
    send({ ok: false, error: `请求不是合法 JSON：${explain(error)}`, transient: false }, { exit: true });
    return;
  }

  const {
    project_dir: projectDir,
    composition_id: compositionId,
    output,
    codec = 'h264',
    props = {},
    still = false,
    frame = 0,
    probe_only = false,
    width,
    height,
    fps,
    timeout_sec: timeoutSec = 900,
  } = request;

  if (!projectDir || !output) {
    send({ ok: false, error: '缺 project_dir 或 output', transient: false }, { exit: true });
    return;
  }

  const startedAt = Date.now();
  try {
    // 先裁掉历史 webpack 缓存。默认缓存已关（见下方 bundle 调用），
    // 这一步只兜底：万一有别的入口（studio、旧脚本）重新写了缓存桶，
    // 不至于再次堆到几十 GB。
    try {
      const pruned = pruneWebpackCache({ log });
      if (pruned.removed > 0) {
        log(
          `清理历史 webpack 缓存 ${pruned.removed} 个，释放 ${(pruned.freedBytes / 1048576).toFixed(0)} MB`,
        );
      }
    } catch (error) {
      log(`缓存清理跳过：${error.message}`);
    }

    log(`确保渲染浏览器就绪…`);
    await ensureBrowser();

    log(`打包项目：${projectDir}`);
    // publicDir 必须显式给：bundle() 默认不会把项目的 public/ 拷进它自己建的
    // 临时目录，`staticFile('x.wav')` 就会 404（"The requested path
    // ...\\remotion-webpack-bundle-xxx\\public\\x.wav could not be found"）。
    // 人声旁白全靠这条通道进音轨。
    //
    // enableCaching 必须显式关掉。Remotion 默认把 webpack 持久化缓存写到
    // node_modules/.cache/webpack/<版本>/<配置哈希>/，而配置哈希里含 entry
    // 路径；本模块每次渲染都用新的 tmp/<随机> 项目目录，哈希必然不同，
    // 缓存 100% 不会命中。实测：新目录开缓存 36.4 秒并写 248 MB，关掉缓存
    // 27.4 秒且零写入 —— 缓存不但没用，还更慢。此前因此累积到 25 GB。
    const serveUrl = await bundle({
      entryPoint: `${projectDir}/index.ts`,
      publicDir: `${projectDir}/public`,
      enableCaching: false,
    });

    const compositions = await getCompositions(serveUrl);
    if (!compositions.length) {
      send({
        ok: false,
        error:
          '项目里没有可渲染的合成。请确认 Root.tsx 里注册了 <Composition>，且 index.ts 调用了 registerRoot。',
        transient: false,
      }, { exit: true });
      return;
    }

    let composition = compositions[0];
    if (compositionId) {
      const found = compositions.find((item) => item.id === compositionId);
      if (!found) {
        send({
          ok: false,
          error: `项目里没有 id 为「${compositionId}」的合成。可用的有：${compositions
            .map((item) => item.id)
            .join('、')}`,
          transient: false,
        }, { exit: true });
        return;
      }
      composition = found;
    }

    // 只打包不渲染：agent 不知道合成 id 时，先问清楚再动手，省掉一次白渲染。
    if (probe_only) {
      send({
        ok: true,
        output: '',
        composition_id: composition.id,
        width: composition.width,
        height: composition.height,
        fps: composition.fps,
        duration_in_frames: composition.durationInFrames,
        elapsed_ms: Date.now() - startedAt,
        // 以前这里只给 id，agent 想看尺寸帧率还得再渲一次；把四元组一起给出去。
        available: compositions.map((item) => ({
          id: item.id,
          width: item.width,
          height: item.height,
          fps: item.fps,
          duration_in_frames: item.durationInFrames,
        })),
      });
      return;
    }

    // 尺寸/帧率以请求为准（合成默认值之外的覆盖），只改副本不动原对象。
    const target = { ...composition };
    if (width) target.width = Number(width);
    if (height) target.height = Number(height);
    if (fps) target.fps = Number(fps);

    const durationMs = Math.max(30, Number(timeoutSec) * 1000);
    const remaining = () => Math.max(1000, durationMs - (Date.now() - startedAt));

    log(`渲染合成「${composition.id}」→ ${output}`);
    if (still) {
      // frame 不传就渲染第 0 帧，但视频第 0 帧通常还什么都没进场（入场上动画
      // 从 0 开始、opacity 还是 0），渲出来一片黑。调用方想「看一眼成品」时
      // 应传 durationInFrames 的一半。
      await renderStill({
        composition: target,
        serveUrl,
        output,
        frame: Number.isFinite(Number(frame)) ? Number(frame) : 0,
        inputProps: props,
        imageFormat: 'png',
        timeoutInMilliseconds: remaining(),
        chromiumOptions: { gl: process.env.OA_VIDEO_CHROMIUM_GL || 'angle' },
      });
    } else {
      // R126：16GB 机器空闲内存常只剩 ~3GB，Remotion 默认 concurrency≈CPU/2 + 并行编码
      // 会在 1080p 长片上连续触发 FFmpeg 崩溃 / EPIPE / EOF（真实样本 d05356 连续 3 次）。
      // 默认降到 2 并发并关闭并行编码，把内存峰值压下来；可用环境变量覆盖。
      const cpuCount = Math.max(1, os.cpus()?.length || 4);
      const envConcurrency = readIntEnv(
        'OA_VIDEO_RENDER_CONCURRENCY',
        Math.min(2, Math.max(1, Math.floor(cpuCount / 2))),
        1,
        Math.max(1, cpuCount),
      );
      const disallowParallelEncoding =
        (process.env.OA_VIDEO_DISALLOW_PARALLEL_ENCODING || '1') !== '0';
      log(
        `渲染参数：concurrency=${envConcurrency}（CPU ${cpuCount}），disallowParallelEncoding=${disallowParallelEncoding}`,
      );
      await renderMedia({
        composition: target,
        serveUrl,
        codec,
        outputLocation: output,
        inputProps: props,
        timeoutInMilliseconds: remaining(),
        chromiumOptions: { gl: process.env.OA_VIDEO_CHROMIUM_GL || 'angle' },
        concurrency: envConcurrency,
        disallowParallelEncoding,
        onBrowserLog: (logEntry) => {
          if (logEntry.type === 'error') {
            log(`浏览器日志：${logEntry.text}`);
          }
        },
      });
    }

    send({
      ok: true,
      output,
      composition_id: composition.id,
      width: target.width,
      height: target.height,
      fps: target.fps,
      duration_in_frames: target.durationInFrames,
      elapsed_ms: Date.now() - startedAt,
      available: compositions.map((item) => ({
        id: item.id,
        width: item.width,
        height: item.height,
        fps: item.fps,
        duration_in_frames: item.durationInFrames,
      })),
    });
  } catch (error) {
    send({
      ok: false,
      error: explain(error),
      transient: isTransient(error),
      elapsed_ms: Date.now() - startedAt,
    }, { exit: true });
  }
}

process.on('uncaughtException', (error) => {
  send({
    ok: false,
    error: `渲染进程未捕获异常：${explain(error)}`,
    transient: isTransient(error),
  }, { exit: true });
});
process.on('unhandledRejection', (error) => {
  send({
    ok: false,
    error: `渲染进程未处理异步异常：${explain(error)}`,
    transient: isTransient(error),
  }, { exit: true });
});

main().catch((error) => {
  send({
    ok: false,
    error: `渲染入口异常：${explain(error)}`,
    transient: isTransient(error),
  }, { exit: true });
});
