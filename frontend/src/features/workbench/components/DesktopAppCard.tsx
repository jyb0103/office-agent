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
 * 这是真的安装，不是演示：index.html 挂了 manifest、public/sw.js 注册了 Service Worker，
 * 浏览器判定这个站可安装之后才会抛 `beforeinstallprompt`，这时点「一键安装」
 * 走的就是浏览器原生安装流程——装完在开始菜单/启动台有图标，打开是独立窗口，
 * 不占浏览器标签，断网也能开外壳（SW 缓存）。
 *
 * 只在电脑上出现：这个产品要读写本机文件夹，手机/平板上的浏览器拿不到这些能力，
 * 硬给一份「添加到主屏幕」的步骤只会让人装上一个用不了的壳子，所以移动端整块不渲染。
 *
 * 三种落地方式，按浏览器能力自动选：
 *   1. 支持 `beforeinstallprompt` → 一键安装（Windows / macOS 的 Edge、Chrome）
 *   2. 已经以独立窗口打开 → 显示「桌面端已就绪」
 *   3. 不支持（Firefox、Safari 旧版本、部分内嵌浏览器）→ 给出电脑端手动添加的步骤
 * 部署时配了真实安装包地址（VITE_DESKTOP_DOWNLOAD_URL）就再补一个下载按钮。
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
  // 手机 / 平板没有本机文件夹可写，装上去也是个用不了的壳子——整块不渲染
  const isMobile = platform === 'ios' || platform === 'android';
  /** 装完之后去哪儿找图标：Windows 是开始菜单，macOS 是启动台 */
  const launchSpot =
    platform === 'macos' ? '启动台' : platform === 'linux' ? '应用菜单' : '开始菜单';

  const install = async () => {
    const outcome = await promptInstall();
    if (outcome === 'accepted') {
      setInstallable(false);
      setInstalled(true);
      setOpen(false);
    }
  };

  if (isMobile) return null;

  return (
    <>
      <section className="shrink-0 border-t border-line" aria-label="桌面端">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="group flex w-full items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-surface-hover"
        >
          <span className="grid h-6 w-6 shrink-0 place-items-center rounded-control bg-surface-sunken text-muted group-hover:bg-brand-soft group-hover:text-brand">
            <IconMonitor size={13} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-caption font-medium text-ink">
              {installed ? '桌面端已就绪' : '安装桌面端'}
            </span>
            <span className="block truncate text-[11px] text-faint">
              {installed
                ? '当前就是独立窗口，可直接读写本地文件夹'
                : `装到本机，从${launchSpot}直接打开`}
            </span>
          </span>
          <IconDownload size={13} className="shrink-0 text-faint group-hover:text-ink" />
        </button>
      </section>

      {open ? (
        <Modal
          title={installed ? '桌面端已安装' : '安装 Office Agent 桌面版'}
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
              这个浏览器可以直接安装：点「一键安装」走系统原生流程，装好后{launchSpot} /
              桌面上会有图标， 打开是独立窗口，不占浏览器标签；断网也能打开界面。
            </p>
          ) : (
            <p className="text-caption leading-relaxed text-ink-soft">
              当前浏览器没给出安装入口（Firefox、旧版 Safari 或应用内浏览器常见）， 换成 Chrome /
              Edge 打开就能直接装，或者照下面手动添加：
            </p>
          )}

          <ul className="mt-2.5 space-y-2">
            <InstallStep
              title="Chrome / Edge（Windows、macOS）"
              body="地址栏右侧的「安装」图标，或菜单 →「安装应用 / 创建快捷方式」。"
            />
            <InstallStep
              title="Safari（macOS 14 及以上）"
              body="菜单栏「文件」→「添加到程序坞」。"
            />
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
