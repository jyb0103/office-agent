/**
 * 站点徽标：优先用站点自己的 favicon，抓不到就回退字母。
 *
 * 图标由后端代抓并按域名缓存（`/api/v1/sites/icon`），前端不直连目标站点——
 * 否则每一条检索结果都会拿到用户的 IP，首屏还会被一串 404 抖一下。
 * 实测教育机构的子站常年不配 icon link，回退不是兜底，而是常态。
 */
import { useEffect, useState } from 'react';

import { API_V1_BASE } from '../../../shared/config/runtime';

/** 字母徽标的取法：`www.zknu.edu.cn` 取「zk」，`jgx.zknu.edu.cn` 取「jg」。 */
export function siteBadge(host: string): string {
  const parts = host.split('.').filter(Boolean);
  const pick = (parts[0] === 'www' ? parts[1] : parts[0]) || host;
  const alnum = pick.replace(/[^a-z0-9]/gi, '');
  return (alnum || pick).slice(0, 2).toLowerCase();
}

/** 同一主机名固定一个色相，让字母徽标在多次运行之间也能认出来。 */
const HUES = [212, 262, 158, 32, 348, 190, 282, 96];

export function siteHue(host: string): number {
  let acc = 0;
  for (let index = 0; index < host.length; index += 1) {
    acc = (acc * 31 + host.charCodeAt(index)) % 9973;
  }
  return HUES[acc % HUES.length] ?? 212;
}

/**
 * 本题会话内已经问过的站点。
 *
 * 一个站点确认没有图标之后，别的地方再渲染同一站点就不该再发一次请求：
 * 明细里同一个站常常出现两三次，来回切会话还会重渲染，`<img>` 会一次次
 * 打到后端。这里记一笔「没有」，后续直接出字母，零请求。
 */
const knownIcons = new Map<string, 'ok' | 'none'>();

const initialMarkState = (host: string): 'loading' | 'ok' | 'failed' =>
  knownIcons.get(host) === 'none' ? 'failed' : 'loading';

export function SiteMark({ host, size = 16 }: { host: string; size?: number }) {
  const [state, setState] = useState<'loading' | 'ok' | 'failed'>(() => initialMarkState(host));

  // 同一组件从 A 站换到 B 站复用时，别让上一张图的成功态粘过来。
  useEffect(() => {
    setState(initialMarkState(host));
  }, [host]);

  const hue = siteHue(host);
  const badge = siteBadge(host);

  return (
    <span
      className="relative inline-flex shrink-0"
      style={{ width: size, height: size }}
      aria-hidden
    >
      {/* 字母始终垫在底下：图片没加载完或根本没有图标时，这里就是最终样子。 */}
      <span
        className="absolute inset-0 inline-flex items-center justify-center rounded-[4px] font-mono text-[7.5px] leading-none lowercase"
        style={{
          background: `hsl(${hue} 30% 23%)`,
          color: `hsl(${hue} 58% 80%)`,
          boxShadow: `inset 0 0 0 1px hsl(${hue} 30% 34%)`,
        }}
      >
        {badge}
      </span>
      {state !== 'failed' ? (
        <img
          src={`${API_V1_BASE}/sites/icon?host=${encodeURIComponent(host)}`}
          alt=""
          width={size}
          height={size}
          loading="lazy"
          decoding="async"
          onLoad={() => {
            knownIcons.set(host, 'ok');
            setState('ok');
          }}
          onError={() => {
            // 404 之后这个站点本轮不再问：抓不到就永远走字母，这是常态。
            knownIcons.set(host, 'none');
            setState('failed');
          }}
          className={`absolute inset-0 h-full w-full rounded-[4px] object-contain transition-opacity duration-150 ${
            state === 'ok' ? 'opacity-100' : 'opacity-0'
          }`}
        />
      ) : null}
    </span>
  );
}
