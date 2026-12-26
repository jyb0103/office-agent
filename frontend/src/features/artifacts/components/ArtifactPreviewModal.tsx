// mammoth（docx → HTML）是首屏包里最贵的一块：mammoth 405KB + jszip 98KB，
// 占主包近三成。它只在一个 docx 预览真正打开时才用得上，所以走动态 import，
// 让 Vite 拆成独立 chunk：不点预览就不用下载、不用解析。
import { useState } from 'react';
import { formatBytes, formatDateTime } from '../../../shared/lib/format';
import {
  IconAlertTriangle,
  IconCollapse,
  IconDownload,
  IconExpand,
  IconExternal,
  IconShield,
  IconSpinner,
  IconVolume,
} from '../../../shared/ui/Icons';
import { Button, IconButton, Modal } from '../../../shared/ui/primitives';
import { artifactsApi } from '../api';
import { OpenWithMenu } from './OpenWithMenu';
import { renderCsv, renderMarkdown, renderTextDoc } from './preview-parse';
import { useArtifactPreview } from './useArtifactPreview';
import { VideoPreview } from './VideoPreview';
import type { PreviewTarget } from './preview-parse';
import type { ComponentType, ReactNode } from 'react';

/** 空态 / 错误态统一成一块：图标 + 一句结论 + 一句原因 + 可选动作。 */
function PreviewNotice({
  tone = 'neutral',
  icon: Icon,
  title,
  body,
  actions,
}: {
  tone?: 'neutral' | 'danger';
  icon: ComponentType<{ size?: number; className?: string }>;
  title: string;
  body?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex min-h-[16rem] flex-1 flex-col items-center justify-center gap-3 px-6 py-14 text-center">
      <span
        className={`grid h-11 w-11 place-items-center rounded-panel ${
          tone === 'danger' ? 'bg-danger-soft text-danger' : 'bg-surface-sunken text-muted'
        }`}
      >
        <Icon size={20} />
      </span>
      <div className="max-w-[28rem]">
        <p className="text-regular font-semibold text-ink">{title}</p>
        {body ? <p className="mt-1 text-caption leading-relaxed text-muted">{body}</p> : null}
      </div>
      {actions ? (
        <div className="mt-1 flex flex-wrap items-center justify-center gap-2">{actions}</div>
      ) : null}
    </div>
  );
}

/**
 * 产物预览弹窗：
 * - docx：mammoth 本地转 HTML（保真渲染标题/段落）
 * - md：轻量 Markdown 渲染；txt：识别【小标题】/列表/生成信息后按文档排版
 * - csv：解析成表格（首行当表头），比一串逗号好读
 * - xlsx：后端 openpyxl 读表渲染 HTML 表格（只读前若干行）
 * - pdf：浏览器内置阅读器（iframe 指向下载流，带 `inline=1` 否则会被当附件下载）
 * - 音频（录音/配音/配乐）：浏览器原生播放器（走同一条 inline 流，支持进度拖动与音量）
 * 另外提供「用系统程序打开」：装了 WPS 就会用 WPS 打开原文件，改完直接存盘。
 *
 * 版式（第六十轮）：
 * - 标题栏 = 类型图块（36px）+ 文件名 + 一行副标题（类型/大小/时间/本机预览）；
 * - 正文 = 深一档的底子上铺一张「纸」（.doc-paper），纸上的留白由该类统一给：
 *   窄屏 22/18，≥640px 36/40，正文 15px/27px、每行 40~45 个汉字；
 * - 表格类换宽纸（880px）并允许横向滚动，宽表不再被挤成竖条；
 * - 页脚 = 一句说明（或操作结果）+ 关闭/系统打开/下载，窄屏整组换行。
 *
 * 两个窗口尺寸（第六十四轮）：默认「半窗口」——弹窗 900px、一张纸摆在桌面上，
 * 够看清版式又不压掉背后的对话；标题栏右侧的展开键切成「全窗口」——铺满整个
 * 窗口（只让出桌面端窗口按钮那一条），纸变成一整页、表格换满宽，Esc 退回半窗口。
 * 默认永远是半窗口：全窗口是临时放大来看，不该被记住成下一次的默认。
 *
 * 注意：**文档内部不再写 rem**。阅读区不该跟着「外观 · 基准字号」（默认 90%）
 * 一起缩——14rem 实际只有 12.6px，既小于中文可读下限，又是分数像素（发虚）。
 * 字号/行高/间距的像素值写在 tokens.css 的 .prose-docx 与 .doc-paper 里。
 */
export interface ArtifactPreviewContentProps {
  artifact: PreviewTarget;
  preview: ReturnType<typeof useArtifactPreview>;
  /** 弹窗全窗口：文档纸/表格铺满，视频/PDF 去内边距 */
  full?: boolean;
  /** 右栏内嵌预览：自适应右栏宽度，不再使用弹窗里的固定高度 */
  inline?: boolean;
}

/** 预览正文：弹窗与右栏内嵌预览共用同一套加载、错误、文档、图片、视频和 PDF 分支。 */
export function ArtifactPreviewContent({
  artifact,
  preview,
  full = false,
  inline = false,
}: ArtifactPreviewContentProps) {
  const { state, html, text, message, opening, kind, TypeIcon, download, openWithApp } = preview;
  const isDocContent = kind === 'docx' || kind === 'xlsx' || kind === 'md' || kind === 'txt';
  const isTable = kind === 'xlsx' || kind === 'csv';
  const fallbackActions = (
    <>
      <OpenWithMenu artifactId={artifact.artifact_id} opening={opening} onOpen={openWithApp} />
      <Button
        variant="ghost"
        size="sm"
        onClick={() => void download()}
        leading={<IconExternal size={12} />}
      >
        改为下载
      </Button>
    </>
  );

  return (
    <div
      className={`flex flex-col bg-doc-backdrop ${
        inline ? 'min-h-0 min-w-0 flex-1' : 'h-full min-h-[16rem]'
      }`}
    >
      {state === 'loading' ? (
        <PreviewNotice
          icon={IconSpinner}
          title="正在渲染预览…"
          body="文档只在本机解析，不会上传"
        />
      ) : state === 'error' ? (
        <PreviewNotice
          tone="danger"
          icon={IconAlertTriangle}
          title="预览没能打开"
          body={message}
          actions={fallbackActions}
        />
      ) : kind === 'image' ? (
        // 图片按比例铺满可用区（object-contain）：大的自动缩小、小的适度放大填满留白，
        // 不裁切也不拉伸。2026-12-18 用户反馈：预览窗 840px 宽时竖图四周全是空白，
        // 旁边的预览空间完全没利用上——窗放大 + 图片填满可用区一起解决。
        <div
          className={`flex min-h-0 min-w-0 flex-1 items-center justify-center overflow-hidden ${
            inline ? 'p-2.5' : 'p-3 sm:p-5'
          }`}
        >
          <img
            src={artifactsApi.artifactInlineUrl(artifact.artifact_id)}
            alt={artifact.filename}
            draggable={false}
            className="h-full w-full min-h-0 min-w-0 object-contain"
          />
        </div>
      ) : kind === 'video' ? (
        // 视频舞台由 VideoPreview 按片子比例求内接矩形（contain）：
        // 竖版 9:16 在宽屏里居中显示完整画面，不再用 object-fit: cover 裁掉上下左右。
        <div className="flex min-h-0 w-full flex-1 items-center justify-center overflow-hidden bg-black">
          <VideoPreview
            src={artifactsApi.artifactInlineUrl(artifact.artifact_id)}
            label={artifact.filename}
          />
        </div>
      ) : kind === 'audio' ? (
        // 音频素材（会议录音、配音、配乐）此前落到「不能内嵌预览」，只能下载；
        // 这里直接挂浏览器原生播放器，走与图片/视频相同的 inline 鉴权流。
        <div
          className={`flex min-h-0 min-w-0 flex-1 flex-col items-center justify-center ${
            inline ? 'p-4' : 'p-6 sm:p-10'
          }`}
        >
          <div
            data-testid="preview-audio"
            className={`flex w-full max-w-[34rem] flex-col items-center gap-5 rounded-panel border border-line bg-surface ${
              inline ? 'px-4 py-5' : 'px-6 py-8'
            }`}
          >
            <span className="grid h-14 w-14 place-items-center rounded-full bg-accent-soft text-accent">
              <IconVolume size={24} />
            </span>
            {/* 录音 / 配音没有字幕轨，浏览器对纯音频也不展示字幕入口；规则只针对带画面的媒体，这里按音频语义豁免 */}
            {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
            <audio
              controls
              preload="metadata"
              src={artifactsApi.artifactInlineUrl(artifact.artifact_id)}
              aria-label={`播放 ${artifact.filename}`}
              className="w-full"
            />
          </div>
        </div>
      ) : kind === 'pdf' || kind === 'html' ? (
        <div className={`min-h-0 flex-1 ${full || inline ? '' : 'p-3 sm:p-4'}`}>
          <iframe
            // inline=1：下载接口默认是 attachment，iframe 拉它会让浏览器直接下载
            src={artifactsApi.artifactInlineUrl(artifact.artifact_id)}
            title={artifact.filename}
            // html 只是本地文件，别给它同源脚本权限
            sandbox={kind === 'html' ? '' : undefined}
              className={
                full || inline
                  ? 'h-full w-full border-0 bg-surface'
                  : 'h-full w-full rounded-control border border-line bg-surface'
              }
          />
        </div>
      ) : kind === 'pptx' ? (
        // PPT 幻灯片是宽幅画布，不套 .doc-paper 的 820px 白纸约束：
        // 弹窗全宽与右栏窄屏都能按容器宽度铺开，页内元素按 cqw 等比缩放。
        <div
          className={
            inline
              ? 'min-h-0 flex-1 overflow-auto p-3'
              : full
                ? 'min-h-0 flex-1 overflow-auto px-4 py-4 sm:px-6'
                : 'min-h-0 flex-1 overflow-auto px-4 py-4 sm:px-8'
          }
        >
          <div
            data-testid="preview-pptx"
            data-no-i18n
            translate="no"
            // 服务端 python-pptx 解析，文本全部转义，前端已再次清洗
            dangerouslySetInnerHTML={{ __html: html }}
          />
        </div>
      ) : isDocContent || kind === 'csv' ? (
        <div
          className={
            inline
              ? 'min-h-0 flex-1 overflow-auto p-3'
              : full
                ? 'min-h-0 flex-1 overflow-auto'
                : 'min-h-0 flex-1 overflow-auto px-3 py-3 sm:px-6 sm:py-5'
          }
        >
          <article
            data-testid="preview-doc"
            data-no-i18n
            translate="no"
            className={`prose-docx doc-paper ${isTable ? 'doc-paper--table' : ''} ${
              full ? 'doc-paper--full' : ''
            } ${inline ? 'doc-paper--inline' : ''}`}
            // 两种来源都是服务端/本地解析器产出且已清洗过脚本与事件属性
            dangerouslySetInnerHTML={{
              __html:
                kind === 'docx' || kind === 'xlsx'
                  ? html
                  : kind === 'md'
                    ? renderMarkdown(text)
                    : kind === 'csv'
                      ? renderCsv(text) || renderTextDoc(text)
                      : renderTextDoc(text),
            }}
          />
        </div>
      ) : (
        <PreviewNotice
          icon={TypeIcon}
          title="这个类型还不能内嵌预览"
          body={message || '可以用系统程序打开，或者下载到本机查看。'}
          actions={fallbackActions}
        />
      )}
    </div>
  );
}

export function ArtifactPreviewModal({
  artifact,
  onClose,
}: {
  artifact: PreviewTarget;
  onClose: () => void;
}) {
  const preview = useArtifactPreview(artifact);
  const { typeLabel, style, TypeIcon, notice, opening, download, openWithApp } = preview;
  /** 全窗口阅读：默认半窗口（一张纸摆在桌面上），要细看时再铺满整个窗口 */
  const [full, setFull] = useState(false);

  return (
    <Modal
      title={artifact.filename}
      subtitle={
        full ? undefined : (
          <>
            <span className="shrink-0">{typeLabel}</span>
            <span aria-hidden className="text-line-strong">
              ·
            </span>
            <span className="shrink-0 tabular-nums">{formatBytes(artifact.size)}</span>
            {artifact.created_at ? (
              <>
                <span aria-hidden className="text-line-strong">
                  ·
                </span>
                <span className="shrink-0 tabular-nums">{formatDateTime(artifact.created_at)}</span>
              </>
            ) : null}
            <span aria-hidden className="text-line-strong">
              ·
            </span>
            <span className="truncate">本机预览</span>
          </>
        )
      }
      leading={
        <span
          className={`grid place-items-center ${style.tile} ${
            full ? 'h-6 w-6 rounded-[8px]' : 'h-[36px] w-[36px] rounded-control'
          }`}
        >
          <TypeIcon size={full ? 13 : 17} />
        </span>
      }
      onClose={onClose}
      onEscape={() => {
        // 统一规则：全窗口时 Esc 先退回普通预览窗（像看全屏 PDF 那样），
        // 再按一次就关掉；普通预览窗里 Esc 直接关。
        // 以前视频类被特判成「Esc 永远只切全窗口/半窗口」，在视频预览里按 Esc 老是关不掉，
        // 和别的类型、和用户对 Esc 的直觉都对不上。
        if (full) {
          setFull(false);
          return;
        }
        onClose();
      }}
      size="preview"
      padded={false}
      fullscreen={full}
      actions={
        <IconButton
          label={full ? '还原半窗口' : '全窗口查看'}
          className="h-7 w-7"
          onClick={() => setFull((value) => !value)}
        >
          {full ? <IconCollapse size={14} /> : <IconExpand size={14} />}
        </IconButton>
      }
      footer={
        <>
          <div className="mr-auto flex min-w-0 flex-1 basis-full items-center gap-1.5 sm:basis-auto">
            <IconShield size={12} className="shrink-0 text-faint" />
            <span className="min-w-0 truncate text-caption text-muted">
              {/* 全窗口下顺手说清怎么退出去：展开键只有一枚图标，光靠气泡不好发现 */}
              {notice ??
                (full
                  ? `${typeLabel} · ${formatBytes(artifact.size)} · 按 Esc 退回半窗口`
                  : '预览在本机完成，不会上传文件内容')}
            </span>
          </div>
          <Button variant="ghost" size="sm" data-modal-close onClick={onClose}>
            关闭
          </Button>
          <OpenWithMenu artifactId={artifact.artifact_id} opening={opening} onOpen={openWithApp} />
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void download()}
            leading={<IconDownload size={13} strokeWidth={2.05} />}
            className="oa-download-fresh"
          >
            下载
          </Button>
        </>
      }
    >
      <ArtifactPreviewContent artifact={artifact} preview={preview} full={full} />
    </Modal>
  );
}