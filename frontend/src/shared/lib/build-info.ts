/**
 * 前端构建指纹：让「本地看到的是旧界面」这件事自己说出来。
 *
 * 背景（真实的排错经历）：`frontend/dist` 和打包好的 exe 都在 .gitignore 里，
 * `git pull` 只更新源码。没有重新 `npm run build`（或没重打 exe）时，本地跑起来的
 * 还是上一版界面——底部还挂着早就删掉的卡片、项目区没有折叠箭头，看起来就像
 * 「样式/清晰度坏了」，但代码其实是对的，只是跑的不是这份代码。
 *
 * 所以这里做两件事：
 * 1. 首屏在控制台打一行构建号（`<git sha>-<构建时间>`），肉眼可对；
 * 2. 拉一次 `/api/v1/health`，用**源码内容指纹**判断是谁旧了：
 *    - 前端构建带进来的指纹（本文件里的 `BUILD_FP`，构建时注入）
 *    - 后端进程启动时载入的后端指纹（`src_fp_backend`）
 *    - 两边各自现读的指纹（`src_fp_frontend_live` / `src_fp_backend_live`）
 *
 * 为什么比指纹不比 sha：sha 会被 amend / filter-branch 这类纯元数据重写带着变，
 * 内容一个字节没变也会被判成「旧」——2026-12-18 用户重新 `npm run build` 过却照样
 * 弹「前端和后端都不是这份代码」，根因就在这。
 */
import { API_V1_BASE } from '../config/runtime';

declare const __BUILD_ID__: string;
declare const __BUILD_FP__: string;

/** 形如 `60a4d6a-202610292215`；开发态或拿不到 git 时退回 `dev`。 */
export const BUILD_ID: string =
  typeof __BUILD_ID__ === 'string' && __BUILD_ID__.length > 0 ? __BUILD_ID__ : 'dev';

/** 构建时所在的 git 提交（短 sha）。只用于展示，判断新旧一律看内容指纹。 */
export const BUILD_SHA: string = BUILD_ID.split('-')[0] || 'dev';

/**
 * 构建时的前端源码内容指纹（16 位）；与后端 `src_fp_frontend_live` 逐字节可比。
 * 开发态没有构建产物，这里是空串，界面不做判断。
 */
export const BUILD_FP: string =
  typeof __BUILD_FP__ === 'string' && __BUILD_FP__.length > 0 ? __BUILD_FP__ : '';

export const STALE_BUILD_EVENT = 'office-agent:stale-build';
/** 复检后对上了（比如后端重启完新代码）：让提示条自己收起来，不用用户手点「重新检查」。 */
export const BUILD_FRESH_EVENT = 'office-agent:build-fresh';

/** 谁旧了：界面（产物没重建）/ 后端进程（老进程跨了提交还在跑）/ 两边都旧。 */
export type BuildMismatchKind = 'frontend' | 'backend' | 'both';

export interface BuildMismatch {
  /** 展示用：前端构建标识（拿不到 sha 时是指纹前 7 位）。 */
  frontend: string;
  /** 展示用：后端进程启动时的标识。 */
  backend: string;
  /** 展示用：仓库当前标识。 */
  live: string;
  kind: BuildMismatchKind;
  /** `frontend/dist/index.html` 的修改时间（epoch 秒）。拿不到就不显示。 */
  builtAt?: number | null;
  /** 前端源码里最新一个文件的修改时间（epoch 秒）。拿不到就不显示。 */
  srcAt?: number | null;
}

const short = (value: string | null | undefined): string => (value ?? '').trim().slice(0, 7);

/** 展示用编号：有真 sha 用 sha，没有（dev / nogit / 空）退回指纹前 7 位，别让提示条空着。 */
const display = (sha: string | null | undefined, fingerprint: string): string => {
  const value = short(sha);
  return value && value !== 'dev' && value !== 'nogit' ? value : fingerprint.slice(0, 7);
};

/**
 * 判断「跑起来的这一套」跟仓库源码对不对得上，对不上就说清是谁旧了。
 *
 * 2026-12-18 起改为比**内容指纹**而不是 git sha：sha 会因为 amend / filter-branch 这类
 * 纯元数据重写而变化，内容一个字节没变，用户重新 `npm run build` 过也照样弹黄条。
 * 指纹由后端现读源码算出来（`src_fp_*`），前端构建时把当时的前端指纹带进产物。
 *
 * 拿不到指纹（开发态、老后端、打包版）一律返回 null——误报比漏报更烦人。
 */
export function classifyBuildMismatch(input: {
  backend?: string | null;
  live?: string | null;
  frontend?: string;
  buildFp?: string;
  fpFrontendLive?: string | null;
  fpBackendBoot?: string | null;
  fpBackendLive?: string | null;
  distNewerThanSrc?: boolean | null;
  builtAt?: number | null;
  srcAt?: number | null;
}): BuildMismatch | null {
  const buildFp = (input.buildFp ?? BUILD_FP).trim();
  const fpFrontendLive = (input.fpFrontendLive ?? '').trim();
  const fpBackendBoot = (input.fpBackendBoot ?? '').trim();
  const fpBackendLive = (input.fpBackendLive ?? '').trim();
  if (!buildFp || !fpFrontendLive || !fpBackendBoot || !fpBackendLive) return null;

  // 指纹对不上、但 dist 反而比所有源码都新：多半是两边算法漂了或刚构建过，不提示。
  const frontendStale = buildFp !== fpFrontendLive && input.distNewerThanSrc !== true;
  const backendStale = fpBackendBoot !== fpBackendLive;
  if (!frontendStale && !backendStale) return null;

  const frontend = display(input.frontend ?? BUILD_SHA, buildFp);
  const backend = display(input.backend, fpBackendBoot);
  const live = display(input.live, fpFrontendLive);
  const kind: BuildMismatchKind =
    frontendStale && backendStale ? 'both' : frontendStale ? 'frontend' : 'backend';
  return {
    frontend,
    backend,
    live,
    kind,
    builtAt: input.builtAt ?? null,
    srcAt: input.srcAt ?? null,
  };
}

/** 首屏在控制台留一行构建号：排查「这是哪一版」时不用猜。 */
export function logBuildInfo(): void {
  if (typeof console === 'undefined') return;
  // eslint-disable-next-line no-console -- 这行就是要给人看见的，不是调试残留
  console.info(
    `%c OA 前端构建 ${BUILD_ID} `,
    'background:#0e7a4a;color:#fff;border-radius:3px;padding:2px 4px;font-size:11px',
  );
}

/** 广播「跑的不是仓库这份代码」，由界面决定怎么提示。 */
export function emitStaleBuild(detail: BuildMismatch): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent(STALE_BUILD_EVENT, { detail }));
}

function emitBuildFresh(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent(BUILD_FRESH_EVENT));
}

/** 订阅「复检已对齐」，返回退订函数。提示条靠它自动收起。 */
export function onBuildFresh(handler: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = () => handler();
  window.addEventListener(BUILD_FRESH_EVENT, listener);
  return () => window.removeEventListener(BUILD_FRESH_EVENT, listener);
}

/** 订阅落后提示，返回退订函数（React effect 直接 return 它）。 */
export function onStaleBuild(handler: (detail: BuildMismatch) => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<BuildMismatch>).detail;
    if (detail?.backend && detail?.kind) handler(detail);
  };
  window.addEventListener(STALE_BUILD_EVENT, listener);
  return () => window.removeEventListener(STALE_BUILD_EVENT, listener);
}

/**
 * 拉一次健康检查，比对三边的版本号。失败静默：服务没起来时另有 ServiceDownBanner
 * 负责，这里再报一遍只会变成噪声。
 *
 * 返回「是否仍不一致」，让提示条上的「重新检查」能自己收敛。
 */
export async function probeBuildFreshness(timeoutMs = 4000): Promise<boolean> {
  if (typeof fetch !== 'function') return false;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_V1_BASE}/health`, {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
      cache: 'no-store',
    });
    if (!response.ok) return false;
    const payload = (await response.json()) as {
      git_sha?: string;
      git_sha_live?: string;
      src_fp_frontend_live?: string;
      src_fp_backend?: string;
      src_fp_backend_live?: string;
      dist_newer_than_src?: boolean;
      dist_built_at?: number | null;
      src_last_modified_at?: number | null;
      mock?: boolean;
    };
    // mock 模式不做版本比对；如果之前弹过提示，这次也算「已确认无误」收起来
    if (payload.mock) {
      emitBuildFresh();
      return false;
    }
    const mismatch = classifyBuildMismatch({
      backend: payload.git_sha,
      live: payload.git_sha_live,
      fpFrontendLive: payload.src_fp_frontend_live,
      fpBackendBoot: payload.src_fp_backend,
      fpBackendLive: payload.src_fp_backend_live,
      distNewerThanSrc: payload.dist_newer_than_src,
      builtAt: payload.dist_built_at ?? null,
      srcAt: payload.src_last_modified_at ?? null,
    });
    if (!mismatch) {
      emitBuildFresh();
      return false;
    }
    emitStaleBuild(mismatch);
    return true;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
