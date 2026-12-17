/**
 * 展示页的「下载桌面端」：真的去问后端有没有包，真的把那个包下载下来。
 *
 * 走的是公开接口 `/api/v1/download/desktop/info` 与 `/api/v1/download/desktop`
 * （见 backend/app/api/v1/download.py）：展示页在登录之前，不能依赖会话，
 * 也不能借用工作台那套「复制到下载目录 + 记路径」的接口（那组要登录，而且会写本机）。
 *
 * 三种状态都要能落到界面上，不留「点了没反应」：
 *   loading     正在问后端 → 按钮显示「准备中」
 *   ready       有包 → 变成真链接，直接下载，旁边标出版本与体积
 *   unavailable 没包（没构建 / 别的平台）→ 置灰，并把后端给的原因写成 title
 */
import { useEffect, useState } from 'react';
import { API_V1_BASE } from '../../shared/config/runtime';

export interface DownloadInfo {
  available: boolean;
  platform: string;
  filename: string;
  size: number;
  version: string;
  sha256: string | null;
  url: string;
  reason: string | null;
}

interface Body {
  available?: unknown;
  platform?: unknown;
  filename?: unknown;
  size?: unknown;
  version?: unknown;
  sha256?: unknown;
  url?: unknown;
  reason?: unknown;
}

const FALLBACK: DownloadInfo = {
  available: false,
  platform: 'windows',
  filename: 'Office Agent.exe',
  size: 0,
  version: '',
  sha256: null,
  url: `${API_V1_BASE}/download/desktop`,
  reason: '暂时读不到安装包信息，稍后刷新再试',
};

function toInfo(raw: Body): DownloadInfo {
  return {
    available: raw.available === true,
    platform: typeof raw.platform === 'string' && raw.platform ? raw.platform : FALLBACK.platform,
    filename: typeof raw.filename === 'string' && raw.filename ? raw.filename : FALLBACK.filename,
    size: typeof raw.size === 'number' && raw.size > 0 ? raw.size : 0,
    version: typeof raw.version === 'string' ? raw.version : '',
    sha256: typeof raw.sha256 === 'string' ? raw.sha256 : null,
    url: typeof raw.url === 'string' && raw.url ? raw.url : FALLBACK.url,
    reason: typeof raw.reason === 'string' && raw.reason ? raw.reason : null,
  };
}

/** 体积给人看：178.0 MB 比 186199671 好读，也比四舍五入到 200MB 诚实。 */
export function formatSize(bytes: number): string {
  if (!bytes || bytes <= 0) return '';
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  if (mb >= 100) return `${mb.toFixed(0)} MB`;
  return `${mb.toFixed(1)} MB`;
}

export type DownloadState = 'loading' | 'ready' | 'unavailable';

export interface DownloadStatus {
  state: DownloadState;
  info: DownloadInfo;
  /** 按钮右侧那行小字：v0.3.0 · 178 MB */
  detail: string;
}

export function useDownloadInfo(): DownloadStatus {
  const [info, setInfo] = useState<DownloadInfo | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch(`${API_V1_BASE}/download/desktop/info`, {
          credentials: 'same-origin',
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        setInfo(toInfo((await response.json()) as Body));
      } catch (cause) {
        if (controller.signal.aborted) return;
        setFailed(true);
        setInfo({ ...FALLBACK, reason: cause instanceof Error ? cause.message : FALLBACK.reason });
      }
    })();
    return () => controller.abort();
  }, []);

  if (!info) return { state: 'loading', info: FALLBACK, detail: '正在确认安装包…' };
  if (failed || !info.available) return { state: 'unavailable', info, detail: info.reason ?? '安装包未发布' };

  const bits = [info.version ? `v${info.version.replace(/^v/, '')}` : '', formatSize(info.size)].filter(Boolean);
  return { state: 'ready', info, detail: bits.join(' · ') };
}