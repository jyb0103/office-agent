import { useEffect, useState } from 'react';
import {
  canInstall,
  desktopDownloadUrl,
  detectPlatform,
  isStandalone,
  PLATFORM_LABEL,
  promptInstall,
  subscribeInstall,
} from '../../../shared/lib/desktop';
import { IconDownload, IconMonitor } from '../../../shared/ui/Icons';
import { Button, Modal } from '../../../shared/ui/primitives';

/**
 * 右栏底部的「桌面端」入口。
 *
 * 为什么要它：这个产品最有用的一步是「读写本机文件夹」，而网页版每次都要重新选目录。
 * 装成桌面端之后文件夹能记住、窗口能单独摆一边。
 *
 * 两种落地方式，按浏览器能力自动选：
 *   1. 浏览器支持 `beforeinstallprompt` → 一键安装（Edge / Chrome 桌面版、安卓）
 *   2. 不支持（Safari、部分内嵌浏览器）→ 给出各平台手动添加的步骤，和参考软件的提示一致
 * 如果部署时配了真实安装包地址（VITE_DESKTOP_DOWNLOAD_URL），再补一个下载按钮。
 */
export function DesktopAppCard() {
  const [open, setOpen] = useState(false);
  const [installable, setInstallable] = useState(() => canInstall());
  const [installed, setInstalled] = useState(() => isStandalone());

  useEffect(() => {
    // 安装事件在模块层就监听好了，这里只跟着更新状态
    return subscribeInstall(() => {
      setInstallable(canInstall());
      setInstalled(isStandalone());
    });
  }, []);

  const platform = detectPlatform();
  const packageUrl = desktopDownloadUrl();

  const install = async () => {
    const outcome = await promptInstall();
    if (outcome === 'accepted') {
      setInstallable(false);
      setInstalled(true);
      setOpen(false);
    }
  };

  return (
    <>
      <section className="shrink-0 border-t border-line" aria-label="桌面端">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="group flex w-full items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-surface-hover"
        >
          <span className="grid h-6 w-6 shrink-0 place-items-center rounded-[6px] bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand">
            <IconMonitor size={13} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-caption font-medium text-ink">
              {installed ? '桌面端已就绪' : '下载桌面端'}
            </span>
            <span className="block truncate text-[11px] text-faint">
              {installed
                ? '当前就是独立窗口，可直接读写本地文件夹'
                : '装到本机，直接打开本地文件夹'}
            </span>
          </span>
          <IconDownload size={13} className="shrink-0 text-faint group-hover:text-ink" />
        </button>
      </section>

      {open ? (
        <Modal
          title={installed ? '桌面端已安装' : '安装为独立应用'}
          onClose={() => setOpen(false)}
          footer={
            <>
              <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>
                关闭
              </Button>
              {installable ? (
                <Button variant="primary" size="sm" onClick={() => void install()}>
                  一键安装
                </Button>
              ) : null}
              {packageUrl ? (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    window.open(packageUrl, '_blank', 'noopener,noreferrer');
                  }}
                >
                  下载 {PLATFORM_LABEL[platform]} 安装包
                </Button>
              ) : null}
            </>
          }
        >
          {installed ? (
            <p className="text-caption leading-relaxed text-ink-soft">
              你现在就在桌面端里运行，文件夹和窗口都归本机管。想再装一份到别的电脑，按下面的步骤来。
            </p>
          ) : installable ? (
            <p className="text-caption leading-relaxed text-ink-soft">
              当前浏览器支持一键安装。装好后会有独立图标和窗口，不用再开浏览器找地址。
            </p>
          ) : (
            <p className="text-caption leading-relaxed text-ink-soft">
              当前浏览器不支持一键安装，可以手动添加：
            </p>
          )}

          <ul className="mt-2.5 space-y-2">
            <InstallStep
              title="Chrome / Edge（电脑）"
              body="地址栏右侧的「安装」图标，或菜单 →「安装应用 / 创建快捷方式」。"
            />
            <InstallStep title="iPhone / iPad（Safari）" body="底部「分享」→「添加到主屏幕」。" />
            <InstallStep title="Android（Chrome）" body="菜单 →「添加到主屏幕 / 安装应用」。" />
          </ul>

          <p className="mt-3 text-[11px] leading-relaxed text-faint">
            桌面端与本机文件打交道：产物直接写进你选的目录，不上传云端。
          </p>
        </Modal>
      ) : null}
    </>
  );
}

function InstallStep({ title, body }: { title: string; body: string }) {
  return (
    <li className="rounded-control border border-line bg-surface-sunken/50 px-2.5 py-1.5">
      <div className="text-caption font-medium text-ink-soft">{title}</div>
      <div className="mt-0.5 text-caption leading-relaxed text-muted">{body}</div>
    </li>
  );
}
