/**
 * 「下载桌面端」按钮：三种形态（导航小胶囊 / 首屏描边 / 收尾描边）共用一套状态。
 *
 * 有包时它是个真 `<a download>`：交给浏览器自己的下载通道，186 MB 不会先被读进内存
 * 再拼 blob（那是给产物文件用的做法，这里会白占一份内存）；没有包时置灰，
 * 并把后端给的原因挂在 `title` 上——点不动至少知道为什么。
 */
import { formatSize, useDownloadInfo } from './useDownload';
import type { ReactNode } from 'react';

type Variant = 'nav' | 'ghost';

const CLASS: Record<Variant, string> = {
  nav: 'oa-landing-download',
  ghost: 'oa-landing-btn-ghost',
};

export function DownloadButton({
  variant,
  children = '下载桌面端',
}: {
  variant: Variant;
  children?: ReactNode;
}) {
  const { state, info, detail } = useDownloadInfo();

  if (state !== 'ready') {
    return (
      <button
        className={CLASS[variant]}
        type="button"
        disabled
        title={state === 'loading' ? '正在确认安装包' : detail}
        aria-busy={state === 'loading' ? true : undefined}
      >
        {state === 'loading' ? '准备安装包…' : children}
      </button>
    );
  }

  const size = formatSize(info.size);
  return (
    <a
      className={`${CLASS[variant]} is-ready`}
      href={info.url}
      download={info.filename}
      title={`${info.filename} · ${size}${info.version ? ` · v${info.version}` : ''}`}
    >
      {children}
      {detail && <span className="oa-landing-download-meta">{detail}</span>}
    </a>
  );
}