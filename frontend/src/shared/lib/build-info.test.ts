/**
 * 构建指纹的判定规则：只在两边都确定时才说「旧」。
 *
 * 误报比漏报更烦人——每次打开都弹一条「你看到的是旧界面」，用户很快就学会无视它。
 * 所以 `dev` / `nogit` / 后端 `mock` 一律不算旧。
 */
import { describe, expect, it, vi } from 'vitest';
import { BUILD_ID, BUILD_SHA, isStaleBuild, onStaleBuild, probeBuildFreshness } from './build-info';

function mockHealth(gitSha: string, ok = true) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({
      ok,
      json: async () => ({ git_sha: gitSha }),
    })),
  );
}

describe('build-info', () => {
  it('测试环境下没有注入构建号，退回 dev（不会被当成旧构建）', () => {
    expect(BUILD_ID).toBe('dev');
    expect(BUILD_SHA).toBe('dev');
    expect(isStaleBuild('60a4d6a')).toBe(false);
    expect(isStaleBuild(null)).toBe(false);
  });

  it('后端 mock / 空值时不做判断', () => {
    expect(isStaleBuild('mock', '60a4d6a')).toBe(false);
    expect(isStaleBuild('', '60a4d6a')).toBe(false);
  });

  it('前端是正式构建时，sha 不一致就算落后（两个方向都要认）', () => {
    expect(isStaleBuild('60a4d6a', '9b7f7a7')).toBe(true);
    expect(isStaleBuild('9b7f7a7', '60a4d6a')).toBe(true);
    expect(isStaleBuild('60a4d6a', '60a4d6a')).toBe(false);
  });

  it('只比前 7 位：后端给的是长 sha 也能对上', () => {
    expect(isStaleBuild('60a4d6a9f1c2b3d4e5f60718293a4b5c6d7e8f90', '60a4d6a')).toBe(false);
  });

  it('后端健康检查失败时静默返回 false', async () => {
    mockHealth('60a4d6a', false);
    expect(await probeBuildFreshness()).toBe(false);
  });

  it('前端 dev 构建下即便 sha 不同也不提示（本地开发态本来就对不上）', async () => {
    mockHealth('60a4d6a');
    expect(await probeBuildFreshness()).toBe(false);
  });

  it('广播接口能收到事件（供界面挂提示条）', () => {
    const received: Array<{ frontend: string; backend: string }> = [];
    const stop = onStaleBuild((detail) => received.push(detail));
    window.dispatchEvent(
      new CustomEvent('office-agent:stale-build', {
        detail: { frontend: 'aaa1111', backend: 'bbb2222' },
      }),
    );
    stop();
    expect(received).toEqual([{ frontend: 'aaa1111', backend: 'bbb2222' }]);
  });
});
