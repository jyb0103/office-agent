import { Fragment, useEffect, useRef, useState } from 'react';
import { IconChevronDown, IconFolder } from '../../../shared/ui/Icons';
import { Button } from '../../../shared/ui/primitives';
import { artifactsApi, type OpenAppOption } from '../api';

const FALLBACK_APPS: OpenAppOption[] = [
  { id: 'system', name: '系统默认程序', hint: '按系统文件关联打开' },
  { id: 'choose', name: '选择其他程序…', hint: '打开系统「打开方式」窗口' },
];

/**
 * 「用系统程序打开」下拉菜单：
 * 点开后列出本机已检测到的可用程序（办公套件 / 播放器 / 看图工具 / 浏览器等），
 * 末尾始终保留「选择其他程序…」，通过系统「打开方式」窗口选任意已安装程序。
 */
export function OpenWithMenu({
  artifactId,
  opening,
  onOpen,
  className = '',
}: {
  artifactId: string;
  opening: boolean;
  onOpen: (appId: string, appName: string) => void | Promise<void>;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [apps, setApps] = useState<OpenAppOption[]>(FALLBACK_APPS);
  const [loaded, setLoaded] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  // 换产物时先回到兜底的两项，等展开菜单再按需拉取当前类型的程序列表
  useEffect(() => {
    setApps(FALLBACK_APPS);
    setLoaded(false);
    setOpen(false);
  }, [artifactId]);

  useEffect(() => {
    if (!open || loaded) return;
    let alive = true;
    artifactsApi
      .openApps(artifactId)
      .then((response) => {
        if (!alive) return;
        const list = response.data?.apps;
        if (Array.isArray(list) && list.length > 0) setApps(list);
        setLoaded(true);
      })
      .catch(() => {
        if (alive) setLoaded(true);
      });
    return () => {
      alive = false;
    };
  }, [open, loaded, artifactId]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation();
      setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative inline-flex shrink-0">
      <Button
        variant="secondary"
        size="sm"
        loading={opening}
        onClick={() => setOpen((value) => !value)}
        leading={<IconFolder size={13} />}
        trailing={
          <IconChevronDown
            size={12}
            className={`transition-transform duration-150 ${open ? 'rotate-180' : ''}`}
          />
        }
        aria-haspopup="menu"
        aria-expanded={open}
        className={className}
      >
        用系统程序打开
      </Button>

      {open ? (
        <div
          role="menu"
          aria-label="选择打开程序"
          className="scroll-quiet absolute right-0 bottom-full z-[70] mb-1.5 max-h-80 w-64 overflow-y-auto rounded-panel border border-line bg-surface p-1.5 shadow-pop"
        >
          <div className="px-2 pt-1 pb-1 text-[calc(10px*var(--font-scale))] font-medium text-faint">
            选择打开程序
          </div>
          {apps.map((app, index) => (
            <Fragment key={app.id}>
              {app.id === 'choose' && index > 0 ? (
                <div className="my-1 border-t border-line" />
              ) : null}
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  void onOpen(app.id, app.name);
                }}
                className="flex w-full items-start gap-2 rounded-control px-2 py-1.5 text-left transition-colors hover:bg-surface-hover"
              >
                <span
                  aria-hidden
                  className={`mt-[5px] h-1.5 w-1.5 shrink-0 rounded-full ${
                    app.id === 'choose' ? 'bg-faint' : 'bg-brand/70'
                  }`}
                />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[calc(12px*var(--font-scale))] font-medium text-ink">
                    {app.name}
                  </span>
                  <span className="mt-0.5 block truncate text-[calc(10.5px*var(--font-scale))] text-muted">
                    {app.hint}
                  </span>
                </span>
              </button>
            </Fragment>
          ))}
        </div>
      ) : null}
    </div>
  );
}