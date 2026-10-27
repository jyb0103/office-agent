import {
  IconChevronDown,
  IconFile,
  IconInbox,
  IconPaperclip,
  IconShield,
} from '../../../shared/ui/Icons';
import { Badge, IconButton, Tooltip } from '../../../shared/ui/primitives';
import { ArtifactCard } from '../../artifacts';
import { DesktopAppCard } from './DesktopAppCard';
import type { ArtifactItem, UploadItem } from '../state/workbench';

/**
 * 右栏：本次会话的工作台侧栏。
 *
 * 上面是产物（这次跑出来哪些文件），下面是本次素材（喂进去的原始文件 + 解析到多少字）——
 * 一进一出，正好对应用户最关心的两件事：「它读到了什么」「它交出了什么」。
 *
 * 之前底部那块「本次运行」（耗时 / tokens / 花费 / 模型）已经撤掉：那些是审计页的活儿，
 * 干活的时候没人盯用量；倒是「素材到底解析了多少字」能解释产出为什么好或不好。
 * 审批在对话流里（谁在等你、批什么，都在消息旁边），这里不重复。
 */
export function RightPanel({
  artifacts,
  materials,
  canAudit,
  onOpenAudit,
  onOpenAllArtifacts,
}: {
  artifacts: ArtifactItem[];
  /** 本次会话的素材：文件名 + 解析字数，说明这轮到底读了什么。 */
  materials: UploadItem[];
  /** 有可审计的运行时才给入口（没有就灰掉，避免点了没反应）。 */
  canAudit: boolean;
  onOpenAudit: () => void;
  onOpenAllArtifacts: () => void;
}) {
  const parsed = materials.filter((item) => item.status === 'parsed');
  const totalChars = parsed.reduce((sum, item) => sum + (item.chars ?? 0), 0);

  return (
    <div className="flex h-full min-w-0 flex-col bg-surface">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
        <IconFile size={15} className="shrink-0 text-muted" />
        <span className="text-regular font-semibold text-ink">产物</span>
        <Badge tone={artifacts.length > 0 ? 'brand' : 'neutral'}>{artifacts.length}</Badge>
        <span className="ml-auto flex items-center gap-1">
          <span className="text-caption text-faint">本次会话</span>
          <IconButton
            label="打开审计用量"
            className="h-6 w-6"
            disabled={!canAudit}
            onClick={onOpenAudit}
          >
            <IconShield size={13} />
          </IconButton>
        </span>
      </div>

      {/*
        产物区：只吃掉「剩下的高度」。
        空态只要一句话说明这里会出现什么——起步示例属于输入框的活儿，
        放在产物栏里既占高度又抢注意力。
      */}
      <div className="flex min-h-0 flex-1 flex-col gap-px overflow-y-auto overscroll-contain px-1.5 py-1.5 [&>*]:shrink-0">
        {artifacts.length === 0 ? (
          <div className="flex flex-1 flex-col justify-center px-2 pb-6">
            <div className="mx-auto w-full max-w-[16.5rem]">
              <span className="grid h-9 w-9 place-items-center rounded-full bg-surface-sunken text-faint">
                <IconInbox size={16} />
              </span>
              <p className="mt-2.5 text-caption leading-snug text-faint">
                暂无产物，文档生成完成后会出现在这里
              </p>
            </div>
          </div>
        ) : (
          artifacts.map((artifact) => (
            <ArtifactCard key={artifact.artifact_id} artifact={artifact} />
          ))
        )}

        {artifacts.length > 0 ? (
          <button
            type="button"
            onClick={onOpenAllArtifacts}
            className="mt-1 inline-flex shrink-0 items-center justify-center gap-1 rounded-control px-2 py-1.5 text-caption text-faint transition-colors hover:bg-surface-hover hover:text-ink"
          >
            查看全部产物
            <IconChevronDown size={11} className="-rotate-90" />
          </button>
        ) : null}
      </div>

      {/* 本次素材：贴在底部，随产物多少上下浮动，不抢产物的高度 */}
      <section className="shrink-0 border-t border-line" aria-label="本次素材">
        <div className="flex items-center gap-1.5 px-3 pt-2 pb-1">
          <IconPaperclip size={12} className="shrink-0 text-muted" />
          <span className="shrink-0 text-caption font-semibold text-ink">本次素材</span>
          <span className="shrink-0 text-[11px] tabular-nums text-faint">{materials.length}</span>
          {totalChars > 0 ? (
            <span className="ml-auto shrink-0 text-[11px] tabular-nums text-faint">
              共 {totalChars.toLocaleString('zh-CN')} 字
            </span>
          ) : null}
        </div>

        {materials.length === 0 ? (
          <p className="px-3 pb-2.5 text-caption leading-snug text-faint">
            这轮没传素材，按模板直接成文
          </p>
        ) : (
          <ul className="max-h-28 overflow-y-auto overscroll-contain px-1.5 pb-2">
            {materials.map((item) => (
              <li
                key={item.local_id}
                className="rounded-control px-1.5 py-1 transition-colors hover:bg-surface-hover"
              >
                {/* 提示用统一的深色圆角气泡：原生 title 是白底直角系统气泡，暗色界面里很扎眼 */}
                <Tooltip
                  label={`${item.filename} · ${materialMeta(item)}`}
                  delayMs={200}
                  className="flex min-w-0 items-center gap-1.5"
                >
                  <IconFile size={11} className="shrink-0 text-faint" />
                  <span className="min-w-0 flex-1 truncate text-caption text-ink-soft">
                    {item.filename}
                  </span>
                  <span
                    className={`shrink-0 text-[11px] tabular-nums ${
                      item.status === 'error' ? 'text-danger' : 'text-faint'
                    }`}
                  >
                    {materialMeta(item)}
                  </span>
                </Tooltip>
              </li>
            ))}
          </ul>
        )}
      </section>
      {/* 桌面端入口贴在最底下：它是「换一种更顺手的方式用这个产品」，
          不是本轮任务的一部分，所以不跟产物/素材抢上面的位置。 */}
      <DesktopAppCard />
    </div>
  );
}

/** 素材右侧的元信息：只说明「解析到没有」，不堆大小/进度这类过程数据。 */
function materialMeta(item: UploadItem): string {
  if (item.status === 'error') return '解析失败';
  if (item.status === 'uploading') return `${Math.round(item.progress ?? 0)}%`;
  if (item.status === 'staged') return '待上传';
  return item.chars ? `${item.chars.toLocaleString('zh-CN')} 字` : '已解析';
}
