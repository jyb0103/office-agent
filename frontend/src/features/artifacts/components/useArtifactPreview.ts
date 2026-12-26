/**
 * 产物预览数据加载与下载 / 系统打开动作：弹窗预览与右栏内嵌预览共用。
 */
import { useEffect, useState } from 'react';
import { apiAuthHeaders } from '../../../shared/config/runtime';
import { errorMessage } from '../../../shared/lib/api';
import { saveRemoteFile } from '../../../shared/lib/download';
import { ARTIFACT_TYPE_LABELS, artifactsApi } from '../api';
import { artifactTypeStyle } from '../type-style';
import {
  decorateDocxFigures,
  docxOptions,
  markDocxMeta,
  previewKind,
  sanitizeHtml,
  stripInlineCitations,
} from './preview-parse';
import type { MammothLib, PreviewState, PreviewTarget } from './preview-parse';

/** 预览数据加载 + 下载 / 系统打开动作：弹窗预览与右栏内嵌预览共用。 */
export function useArtifactPreview(
  artifact: PreviewTarget,
  options?: { deferHeavyMs?: number },
) {
  const [state, setState] = useState<PreviewState>('loading');
  const [html, setHtml] = useState('');
  const [text, setText] = useState('');
  const [message, setMessage] = useState('');
  const [opening, setOpening] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const kind = previewKind(artifact.type, artifact.filename);
  const typeLabel =
    kind === 'audio'
      ? (ARTIFACT_TYPE_LABELS.audio ?? '音频')
      : (ARTIFACT_TYPE_LABELS[artifact.type] ?? artifact.type.toUpperCase());
  const style = artifactTypeStyle(kind === 'audio' ? 'audio' : artifact.type);
  const TypeIcon = style.icon;
  const deferHeavyMs = options?.deferHeavyMs ?? 0;

  useEffect(() => {
    const controller = new AbortController();
    const startedAt = performance.now();
    setState('loading');
    setNotice(null);

    /**
     * 重解析（docx 的 mammoth 转换、xlsx 表格注入）是同步吃主线程的大活：
     * 右栏内嵌预览展开时先让它避开 340ms 的宽度动画，等面板滑到位再渲染正文，
     * 避免文档渲染和面板展开抢主线程造成动画中段卡死。网络请求本身不等，照常并发。
     */
    const waitForHeavySlot = async () => {
      if (deferHeavyMs <= 0) return;
      const remaining = deferHeavyMs - (performance.now() - startedAt);
      if (remaining <= 0) return;
      await new Promise<void>((resolve, reject) => {
        const onAbort = () => {
          clearTimeout(timer);
          reject(new Error('preview-aborted'));
        };
        const timer = setTimeout(() => {
          controller.signal.removeEventListener('abort', onAbort);
          resolve();
        }, remaining);
        if (controller.signal.aborted) {
          onAbort();
          return;
        }
        controller.signal.addEventListener('abort', onAbort, { once: true });
      });
    };

    const load = async () => {
      const type = kind;
      try {
        if (type === 'docx') {
          const response = await fetch(artifactsApi.artifactDownloadUrl(artifact.artifact_id), {
            headers: apiAuthHeaders(),
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`下载不可用（HTTP ${response.status}）`);
          const arrayBuffer = await response.arrayBuffer();
          await waitForHeavySlot();
          if (controller.signal.aborted) return;
          // 到这一刻才加载 mammoth+jszip（约 500KB）：首屏和普通对话都不该为它付费
          // mammoth 是 CJS + `export =`：动态 import 拿到的是模块对象，真身可能在 .default
          const mod = (await import('mammoth')) as unknown as { default?: MammothLib } & MammothLib;
          const mammoth = (mod.default ?? mod) as MammothLib;
          if (controller.signal.aborted) return;
          const result = await mammoth.convertToHtml(
            { arrayBuffer },
            // mammoth 的类型定义没覆盖 convertImage 的完整签名，这里按库的公开用法传
            docxOptions(mammoth) as never,
          );
          setHtml(
            decorateDocxFigures(
              markDocxMeta(sanitizeHtml(stripInlineCitations(result.value))),
            ),
          );
          setState('ready');
          return;
        }
        if (type === 'xlsx' || type === 'pptx') {
          // 表格/幻灯片的版式交给后端（openpyxl / python-pptx → HTML），前端只负责清洗并注入。
          // PPTX 的样式全部走 class 与允许的 inline style，sanitizeHtml 不会破坏版式。
          const response = await fetch(artifactsApi.artifactPreviewUrl(artifact.artifact_id), {
            headers: apiAuthHeaders(),
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`预览不可用（HTTP ${response.status}）`);
          const previewHtml = await response.text();
          await waitForHeavySlot();
          if (controller.signal.aborted) return;
          setHtml(sanitizeHtml(previewHtml));
          setState('ready');
          return;
        }
        if (type === 'md' || type === 'txt' || type === 'csv') {
          const response = await fetch(artifactsApi.artifactDownloadUrl(artifact.artifact_id), {
            headers: apiAuthHeaders(),
            signal: controller.signal,
            cache: 'no-store',
          });
          if (!response.ok) throw new Error(`预览不可用（HTTP ${response.status}）`);
          const rawText = stripInlineCitations(await response.text()).slice(0, 200_000);
          await waitForHeavySlot();
          if (controller.signal.aborted) return;
          setText(rawText);
          setState('ready');
          return;
        }
        if (
          type === 'pdf' ||
          type === 'html' ||
          type === 'image' ||
          type === 'video' ||
          type === 'audio'
        ) {
          // PDF/HTML/图片/视频/音频同样等宽度动画落位后再挂载，避免首帧解码与展开动画重叠
          await waitForHeavySlot();
          if (controller.signal.aborted) return;
          setState('ready');
          return;
        }
        setMessage('该类型暂不支持内嵌预览，可以用系统程序打开或下载。');
        setState('ready');
      } catch (error) {
        if (controller.signal.aborted) return;
        setMessage(error instanceof Error ? error.message : '预览失败');
        setState('error');
      }
    };

    void load();
    return () => controller.abort();
    // 只认产物 id 与预览类型：父组件每次渲染都传新对象（内联 { artifact_id, ... }）时，
    // 依赖对象本身会让 effect 反复重跑 → setState('loading') → 再渲染，预览窗就一直频闪。
  }, [artifact.artifact_id, kind, deferHeavyMs]);

  const download = async () => {
    setNotice(null);
    try {
      await saveRemoteFile(
        artifactsApi.artifactDownloadUrl(artifact.artifact_id),
        artifact.filename,
      );
      setNotice('已开始下载，文件在浏览器的下载目录里');
    } catch (error) {
      setNotice(`下载失败：${errorMessage(error)}`);
    }
  };

  const openWithApp = async (appId = 'system', appName = '') => {
    setOpening(true);
    setNotice(null);
    try {
      const response =
        appId === 'system'
          ? await artifactsApi.openArtifact(artifact.artifact_id)
          : await artifactsApi.openArtifact(artifact.artifact_id, appId);
      if (response.data.opened) {
        if (appId === 'system') {
          setNotice('已交给系统默认程序打开（装了 WPS 就会用 WPS）');
        } else if (appId === 'choose') {
          setNotice('已打开系统「打开方式」窗口，选择本机任意可用程序');
        } else {
          setNotice(`已交给${appName || response.data.app_name || '所选程序'}打开`);
        }
      } else {
        setNotice(`打开失败：${response.data.error ?? '未知原因'}`);
      }
    } catch (error) {
      setNotice(`打开失败：${errorMessage(error)}`);
    } finally {
      setOpening(false);
    }
  };

  const openWithSystem = () => openWithApp('system');

  return {
    state,
    html,
    text,
    message,
    opening,
    notice,
    kind,
    typeLabel,
    style,
    TypeIcon,
    download,
    openWithSystem,
    openWithApp,
  };
}

