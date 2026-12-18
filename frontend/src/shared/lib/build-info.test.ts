/**
 * 构建指纹的判定规则：只在两边指纹都能确定时才说「不一致」，并分清是谁旧了。
 *
 * 误报比漏报更烦人——每次打开都弹一条「你看到的是旧界面」，用户很快就学会无视它。
 * 所以开发态（没有构建指纹）、老后端（不报指纹）、打包版一律不做判断。
 * 反过来，判断出来是**后端进程**旧了，就不能再让用户去 `npm run build`（干了也没用），
 * 得说「重启」。
 *
 * 2026-12-18 起比的是内容指纹而不是 git sha：sha 会被 amend / filter-branch 带着变，
 * 内容一个字节没变也会被判成「旧」——用户重新构建过却照样弹黄条，就是这么来的。
 */
import { describe, expect, it, vi } from 'vitest';
import {
  BUILD_ID,
  BUILD_SHA,
  classifyBuildMismatch,
  onStaleBuild,
  probeBuildFreshness,
} from './build-info';

function mockHealth(payload: Record<string, unknown>, ok = true) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({
      ok,
      json: async () => payload,
    })),
  );
}

const FP_BUILD = 'aaaa1111bbbb2222';
const FP_LIVE = 'cccc3333dddd4444';

describe('classifyBuildMismatch', () => {
  it('测试环境下没有注入构建号与指纹，一律不做判断', () => {
    expect(BUILD_ID).toBe('dev');
    expect(BUILD_SHA).toBe('dev');
    expect(
      classifyBuildMismatch({
        backend: '60a4d6a',
        live: '9b7f7a7',
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
      }),
    ).toBeNull();
  });

  it('后端不报指纹（老后端 / 打包版）时不提示：宁可不说也不要误报', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        backend: '60a4d6a',
        live: '9b7f7a7',
        fpBackendBoot: '',
        fpBackendLive: '',
      }),
    ).toBeNull();
    expect(
      classifyBuildMismatch({
        buildFp: '',
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
      }),
    ).toBeNull();
  });

  it('两边指纹都对得上 → 不提示', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        frontend: '8195a64',
        backend: '8195a64',
        live: '8195a64',
        fpFrontendLive: FP_BUILD,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
      }),
    ).toBeNull();
  });

  it('前端指纹落后且 dist 比源码旧 → 界面旧（该重建）', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        frontend: '60a4d6a',
        backend: '9b7f7a7',
        live: '9b7f7a7',
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
        distNewerThanSrc: false,
      }),
    ).toEqual({
      frontend: '60a4d6a',
      backend: '9b7f7a7',
      live: '9b7f7a7',
      kind: 'frontend',
      builtAt: null,
      srcAt: null,
    });
  });

  it('前端指纹对不上但 dist 比所有源码都新 → 不提示（算法漂了 / 刚构建过）', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
        distNewerThanSrc: true,
      }),
    ).toBeNull();
  });

  it('后端启动快照 ≠ 现读 → 后端旧（该重启，不是重建）', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        frontend: '8195a64',
        backend: '1daa671',
        live: '8195a64',
        fpFrontendLive: FP_BUILD,
        fpBackendBoot: FP_BUILD,
        fpBackendLive: FP_LIVE,
      }),
    ).toEqual({
      frontend: '8195a64',
      backend: '1daa671',
      live: '8195a64',
      kind: 'backend',
      builtAt: null,
      srcAt: null,
    });
  });

  it('两边都落后于源码 → both', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        frontend: '60a4d6a',
        backend: '1daa671',
        live: '8195a64',
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_BUILD,
        fpBackendLive: FP_LIVE,
        distNewerThanSrc: false,
      }),
    ).toEqual({
      frontend: '60a4d6a',
      backend: '1daa671',
      live: '8195a64',
      kind: 'both',
      builtAt: null,
      srcAt: null,
    });
  });

  it('把构建时间与源码最后改动时间带出来（提示条要摆事实，不能只喊「重新 build」）', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        frontend: '60a4d6a',
        backend: '9b7f7a7',
        live: '9b7f7a7',
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
        distNewerThanSrc: false,
        builtAt: 1_795_000_140,
        srcAt: 1_795_000_320,
      }),
    ).toEqual({
      frontend: '60a4d6a',
      backend: '9b7f7a7',
      live: '9b7f7a7',
      kind: 'frontend',
      builtAt: 1_795_000_140,
      srcAt: 1_795_000_320,
    });
  });

  it('sha 拿不到时，展示字段退回指纹前 7 位（不让提示条出现空编号）', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        fpFrontendLive: FP_LIVE,
        fpBackendBoot: FP_BUILD,
        fpBackendLive: FP_LIVE,
        distNewerThanSrc: false,
      }),
    ).toEqual({
      frontend: 'aaaa111',
      backend: 'aaaa111',
      live: 'cccc333',
      kind: 'both',
      builtAt: null,
      srcAt: null,
    });
  });

  it('只比前 7 位：后端给的是长 sha 也能对上', () => {
    expect(
      classifyBuildMismatch({
        buildFp: FP_BUILD,
        frontend: '60a4d6a',
        backend: '60a4d6a9f1c2b3d4e5f60718293a4b5c6d7e8f90',
        live: '60a4d6a',
        fpFrontendLive: FP_BUILD,
        fpBackendBoot: FP_LIVE,
        fpBackendLive: FP_LIVE,
      }),
    ).toBeNull();
  });
});

describe('probeBuildFreshness', () => {
  it('健康检查失败时静默返回 false', async () => {
    mockHealth({ git_sha: '60a4d6a' }, false);
    expect(await probeBuildFreshness()).toBe(false);
  });

  it('前端 dev 构建下没有指纹，不提示（本地开发态本来就对不上）', async () => {
    mockHealth({
      git_sha: '60a4d6a',
      git_sha_live: '9b7f7a7',
      src_fp_frontend_live: FP_LIVE,
      src_fp_backend: FP_LIVE,
      src_fp_backend_live: FP_LIVE,
    });
    expect(await probeBuildFreshness()).toBe(false);
  });

  it('mock 模式不做判断', async () => {
    mockHealth({
      git_sha: '60a4d6a',
      git_sha_live: '9b7f7a7',
      src_fp_frontend_live: FP_LIVE,
      src_fp_backend: FP_LIVE,
      src_fp_backend_live: FP_LIVE,
      mock: true,
    });
    expect(await probeBuildFreshness()).toBe(false);
  });
});

describe('广播', () => {
  it('广播接口能收到事件（供界面挂提示条）', () => {
    const received = Array<{ backend: string; kind: string }>();
    const stop = onStaleBuild((detail) => received.push(detail));
    window.dispatchEvent(
      new CustomEvent('office-agent:stale-build', {
        detail: { frontend: 'aaa1111', backend: 'bbb2222', live: 'ccc3333', kind: 'both' },
      }),
    );
    stop();
    expect(received).toEqual([
      { frontend: 'aaa1111', backend: 'bbb2222', live: 'ccc3333', kind: 'both' },
    ]);
  });
});
