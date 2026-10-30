import { useEffect, useRef, useState } from 'react';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import { formatBytes, formatClock } from '../../../shared/lib/format';
import {
  IconChevronDown,
  IconDownload,
  IconEye,
  IconFile,
  IconSpinner,
} from '../../../shared/ui/Icons';
import { Tooltip } from '../../../shared/ui/primitives';
import { useToast } from '../../../shared/ui/toast-context';
import {
  ARTIFACT_TYPE_LABELS,
  ArtifactPreviewModal,
  artifactTypeStyle,
  artifactsApi,
  stripExtension,
} from '../../artifacts';
import type { ArtifactItem } from '../../../shared/types/view';

/**
 * 对话里的交付卡：一轮跑完，直接把文件摆到对话里。
 *
 * 之前只有一句「可在产物中心下载」，用户还得自己跑到右栏/产物中心去找——
 * 交付物是这个产品的最终产出，就该像附件一样贴在回复下面，能预览、能下载。
 *
 * 右栏的「产物仓库」是另一种用途：按会话翻历史文件，所以那边保持一行一个的紧凑列表。
 *
 * 但「每轮都把所有历史产物铺在对话底部」是另一种噪音：翻旧会话时整屏都是文件卡。
 * 现在的规则是——
 * 1. 打开会话先折叠，只留一行「产物 N」；
 * 2. 本次打开期间新产出的文件自动展开（只展最新那一轮，用户刚等的就是它）；
 * 3. 下一轮产出到来时，上一轮的自动归入折叠区，想看全部再点「还有 N 个更早的产物」。
 *
 * 判定「新」用的是挂载时间 + created_at：同一台机器同一口时钟，比记「见过哪些 id」
 * 更稳——会话历史是异步灌进来的，按 id 做基线会把整批历史误判成新产物。
 */
export function ArtifactDelivery({ artifacts }: { artifacts: ArtifactItem[] }) {
  /** 本组件挂载时刻：比它更早的产物算历史，打开会话时不该自动铺开 */
  const [mountedAt] = useState(() => Date.now());
  /** 用户点开的「全部产物」 */
  const [showAll, setShowAll] = useState(false);
  /** 用户手动收起（连新产物也不看） */
  const [hidden, setHidden] = useState(false);

  // 最新一批 = 最后一条产物所属的那次运行；同一轮里多份文件一起展开
  const latestRunId = artifacts[artifacts.length - 1]?.run_id;
  const fresh = artifacts.filter(
    (artifact) =>
      isFresh(artifact, mountedAt) && (!latestRunId || artifact.run_id === latestRunId),
  );

  const expanded = !hidden && (showAll || fresh.length > 0);
  const cards = expanded ? (showAll ? artifacts : fresh) : [];
  const foldedCount = artifacts.length - cards.length;
  const sectionRef = useRef<HTMLElement>(null);
  /** 最近一次滚动后距底部的距离；展开本身会把 scrollHeight 撑大，必须用滚动时的快照 */
  const distanceRef = useRef(0);
  const hasArtifacts = artifacts.length > 0;

  useEffect(() => {
    const scroller = sectionRef.current?.closest('[data-testid="chat-stream"]');
    if (!(scroller instanceof HTMLElement)) return;
    const onScroll = () => {
      distanceRef.current = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    };
    onScroll();
    scroller.addEventListener('scroll', onScroll, { passive: true });
    return () => scroller.removeEventListener('scroll', onScroll);
  }, [hasArtifacts]);

  /**
   * 展开后要真的看得见：这个区块贴在对话流末尾，卡片是往下长的，
   * 不跟一下滚动位置，用户点开只看到标题变了、卡片还留在折叠线以下。
   * 只跟「本来就在底部」的情况——用户正在往上翻旧消息时不抢滚动条。
   */
  useEffect(() => {
    if (!expanded) return;
    const scroller = sectionRef.current?.closest('[data-testid="chat-stream"]');
    if (!(scroller instanceof HTMLElement)) return;
    if (distanceRef.current > 160) return;
    scroller.scrollTop = scroller.scrollHeight;
    distanceRef.current = 0;
  }, [expanded, cards.length]);

  if (artifacts.length === 0) return null;

  const toggle = () => {
    if (expanded) {
      setHidden(true);
      setShowAll(false);
      return;
    }
    setHidden(false);
    setShowAll(true);
  };

  return (
    <section
      ref={sectionRef}
      aria-label="本次产物"
      className="flex flex-col gap-1.5 pl-[2.375rem]"
    >
      <button
        type="button"
        onClick={toggle}
        aria-expanded={expanded}
        aria-controls="artifact-delivery-cards"
        className="group flex w-fit items-center gap-1.5 rounded-control pr-1 text-caption text-faint transition-colors hover:text-ink-soft"
      >
        <IconFile size={12} />
        <span className="font-medium text-muted">产物</span>
        <span className="tabular-nums">{artifacts.length}</span>
        <span>· {expanded ? (showAll ? '收起' : `新增 ${fresh.length} 个`) : '点击展开'}</span>
        <IconChevronDown
          size={12}
          className={`transition-transform duration-200 ${expanded ? 'rotate-180' : ''}`}
        />
      </button>

      {cards.length > 0 ? (
        <div id="artifact-delivery-cards" className="flex flex-col gap-1.5">
          {cards.map((artifact) => (
            <DeliveryCard key={artifact.artifact_id} artifact={artifact} />
          ))}
        </div>
      ) : null}

      {expanded && !showAll && foldedCount > 0 ? (
        <button
          type="button"
          onClick={() => setShowAll(true)}
          className="w-fit pl-0.5 text-caption text-faint underline decoration-line underline-offset-2 transition-colors hover:text-brand-strong"
        >
          还有 {foldedCount} 个更早的产物
        </button>
      ) : null}
    </section>
  );
}

/** 挂载之后才生成的产物才算「新」；解析不了时间的当历史处理，宁可折叠也不铺屏。 */
function isFresh(artifact: ArtifactItem, mountedAt: number): boolean {
  const created = Date.parse(artifact.created_at);
  if (!Number.isFinite(created)) return false;
  // 留 2s 余量：事件与本地时钟之间总有几毫秒抖动，历史产物不会卡在这条线上
  return created >= mountedAt - 2_000;
}

function DeliveryCard({ artifact }: { artifact: ArtifactItem }) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const style = artifactTypeStyle(artifact.type);
  const Icon = style.icon;
  const typeLabel = ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type;
  const ext = artifact.filename.split('.').pop() ?? artifact.type;

  /**
   * 下载走「取一份 blob 再存」，不是 <a href download>：
   * 后者在同一地址上点第二次会不会落盘取决于浏览器缓存策略，用户遇到的就是「点了没反应」。
   * 每点一次都给一句可见的反馈，成功失败都不闷着。
   */
  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      await saveRemoteFile(
        artifactsApi.artifactDownloadUrl(artifact.artifact_id),
        artifact.filename,
      );
      toast.show(`已开始下载《${artifact.filename}》`, { tone: 'ok' });
    } catch (error) {
      toast.show(`下载失败：${errorMessage(error)}`, { tone: 'danger' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="group flex items-center gap-2.5 rounded-card border border-line bg-surface px-3 py-2.5 shadow-card transition-colors hover:border-brand-border">
      <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-control ${style.tile}`}>
        <Icon size={16} />
      </span>

      <div className="min-w-0 flex-1">
        <Tooltip
          label={artifact.filename}
          side="top"
          delayMs={200}
          className="block min-w-0 max-w-full"
        >
          <button
            type="button"
            onClick={() => setPreviewOpen(true)}
            className="block w-full truncate text-left text-mini font-medium text-ink hover:text-brand-strong"
          >
            {stripExtension(artifact.filename)}
          </button>
        </Tooltip>
        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-caption text-faint">
          <span
            className={`rounded-chip px-1.5 py-px text-[calc(10px*var(--font-scale))] font-semibold tracking-wide uppercase ${style.chip}`}
          >
            {ext}
          </span>
          <span>{typeLabel}</span>
          <span>·</span>
          <span className="tabular-nums">{formatBytes(artifact.size)}</span>
          <span>·</span>
          <span className="tabular-nums">{formatClock(artifact.created_at)}</span>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          onClick={() => setPreviewOpen(true)}
          className="inline-flex h-7 items-center gap-1 rounded-control border border-line px-2 text-caption text-ink-soft transition-colors hover:border-brand-border hover:bg-brand-soft hover:text-brand-strong"
        >
          <IconEye size={12} />
          预览
        </button>
        <button
          type="button"
          onClick={() => void save()}
          disabled={saving}
          className="inline-flex h-7 items-center gap-1 rounded-control bg-brand-solid px-2 text-caption font-medium text-white transition-colors hover:bg-brand-solid-hover disabled:opacity-70"
        >
          {saving ? <IconSpinner size={12} /> : <IconDownload size={12} />}
          {saving ? '保存中' : '下载'}
        </button>
      </div>

      {previewOpen ? (
        <ArtifactPreviewModal artifact={artifact} onClose={() => setPreviewOpen(false)} />
      ) : null}
    </div>
  );
}
