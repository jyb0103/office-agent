/**
 * 产物卡与预览弹窗。
 * 预览的分支多：docx 走 mammoth 本地转 HTML，文本类拉原文，pdf/xlsx 引导下载，出错给「改为下载」。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ArtifactCard } from './ArtifactCard';
import { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
import type { ArtifactItem } from '../../shared/types/view';

const mammothMock = vi.hoisted(() => ({ convertToHtml: vi.fn() }));

vi.mock('mammoth', () => ({ default: { convertToHtml: mammothMock.convertToHtml } }));

const AT = '2026-10-24T12:00:00.000Z';

function artifact(patch: Partial<ArtifactItem> = {}): ArtifactItem {
  return {
    artifact_id: 'a1',
    type: 'docx',
    filename: '周报_2026-W43.docx',
    size: 18_234,
    download_url: '/api/v1/artifacts/a1/download',
    preview_url: '/api/v1/artifacts/a1/preview',
    created_at: AT,
    meta_status: 'idle',
    meta_error: null,
    meta: null,
    ...patch,
  };
}

function fetchOk(body: string | ArrayBuffer): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({
      ok: true,
      status: 200,
      text: async () => (typeof body === 'string' ? body : ''),
      arrayBuffer: async () => (typeof body === 'string' ? new ArrayBuffer(0) : body),
    })),
  );
}

function fetchFail(status = 500): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({
      ok: false,
      status,
      text: async () => '',
      arrayBuffer: async () => new ArrayBuffer(0),
    })),
  );
}

beforeEach(() => {
  mammothMock.convertToHtml.mockResolvedValue({ value: '<p>正文</p>', messages: [] });
});

/* ------------------------------------------------------------------ */
/* ArtifactCard                                                        */
/* ------------------------------------------------------------------ */

describe('ArtifactCard', () => {
  it('展示文件名、类型标签、大小与时间', () => {
    render(<ArtifactCard artifact={artifact()} onLoadMeta={vi.fn()} />);
    expect(screen.getByText('周报_2026-W43.docx')).toBeInTheDocument();
    expect(screen.getByText('Word 文档')).toBeInTheDocument();
    expect(screen.getByText('17.8 KB')).toBeInTheDocument();
  });

  it('未知类型回落展示原始扩展名', () => {
    render(<ArtifactCard artifact={artifact({ type: 'pptx' })} onLoadMeta={vi.fn()} />);
    expect(screen.getByText('pptx')).toBeInTheDocument();
  });

  it('未加载校验信息时点击触发 onLoadMeta', () => {
    const onLoadMeta = vi.fn();
    render(<ArtifactCard artifact={artifact()} onLoadMeta={onLoadMeta} />);

    fireEvent.click(screen.getByRole('button', { name: '加载校验信息' }));
    expect(onLoadMeta).toHaveBeenCalledWith('a1');
  });

  it('加载中按钮禁用且文案变「校验中…」', () => {
    render(<ArtifactCard artifact={artifact({ meta_status: 'loading' })} onLoadMeta={vi.fn()} />);
    const button = screen.getByRole('button', { name: '校验中…' });
    expect(button).toBeDisabled();
  });

  it('已有 sha256 时展示前 12 位', () => {
    render(
      <ArtifactCard
        artifact={artifact({ meta: { sha256: '9f2c4a6b8d0e1f3a5c7e9b2d4f6a8c0e' } })}
        onLoadMeta={vi.fn()}
      />,
    );
    expect(screen.getByText('SHA256 9f2c4a6b8d0e…')).toBeInTheDocument();
  });

  it('元数据失败时展示错误文案', () => {
    render(
      <ArtifactCard
        artifact={artifact({ meta_status: 'error', meta_error: '产物不存在' })}
        onLoadMeta={vi.fn()}
      />,
    );
    expect(screen.getByText('产物不存在')).toBeInTheDocument();
  });

  it('下载按钮打开下载地址', () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    render(<ArtifactCard artifact={artifact()} onLoadMeta={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: '下载产物' }));
    expect(open).toHaveBeenCalledWith('/api/v1/artifacts/a1/download', '_blank');
    vi.unstubAllGlobals();
  });

  it('预览按钮打开弹窗，关闭后收起', async () => {
    fetchOk(new ArrayBuffer(8));
    render(<ArtifactCard artifact={artifact()} onLoadMeta={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: '预览产物' }));
    // 假 fetch 立刻返回，loading 态一闪而过，直接等渲染结果
    expect(await screen.findByText('正文')).toBeInTheDocument();

    // 弹窗里有两个「关闭」：标题栏的图标按钮 + 页脚按钮
    const closeButtons = screen.getAllByRole('button', { name: '关闭' });
    expect(closeButtons).toHaveLength(2);
    fireEvent.click(closeButtons[closeButtons.length - 1] as HTMLElement);
    expect(screen.queryByText('正文')).toBeNull();
  });
});

/* ------------------------------------------------------------------ */
/* ArtifactPreviewModal                                                */
/* ------------------------------------------------------------------ */

describe('ArtifactPreviewModal', () => {
  it('docx：下载后用 mammoth 转 HTML 渲染', async () => {
    fetchOk(new ArrayBuffer(8));
    const { container } = render(<ArtifactPreviewModal artifact={artifact()} onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByText('正文')).toBeInTheDocument());
    expect(mammothMock.convertToHtml).toHaveBeenCalledTimes(1);
    expect(container.querySelector('.prose-docx')).not.toBeNull();
  });

  it('docx：内嵌脚本 / iframe / on* 事件属性被清洗掉', async () => {
    fetchOk(new ArrayBuffer(8));
    mammothMock.convertToHtml.mockResolvedValue({
      value: '<p onclick="alert(1)">安全</p><script>alert(2)</script><iframe src="x"></iframe>',
      messages: [],
    });
    const { container } = render(<ArtifactPreviewModal artifact={artifact()} onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByText('安全')).toBeInTheDocument());
    const article = container.querySelector('.prose-docx');
    expect(article?.innerHTML).not.toContain('script');
    expect(article?.innerHTML).not.toContain('iframe');
    expect(article?.innerHTML).not.toContain('onclick');
  });

  it('文本类（md / txt / csv）直接拉原文并用 pre 展示', async () => {
    fetchOk('# 标题\n正文');
    render(<ArtifactPreviewModal artifact={artifact({ type: 'md' })} onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByText(/# 标题/)).toBeInTheDocument());
    expect(mammothMock.convertToHtml).not.toHaveBeenCalled();
  });

  it('pdf / xlsx / 未知类型：只给下载引导，不发请求', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    const { unmount } = render(
      <ArtifactPreviewModal artifact={artifact({ type: 'pdf' })} onClose={vi.fn()} />,
    );
    expect(await screen.findByText('PDF 暂不支持内嵌预览，请下载后查看。')).toBeInTheDocument();
    unmount();

    const xlsx = render(
      <ArtifactPreviewModal artifact={artifact({ type: 'xlsx' })} onClose={vi.fn()} />,
    );
    expect(
      await screen.findByText('Excel 表格暂不支持内嵌预览，请下载后查看。'),
    ).toBeInTheDocument();
    xlsx.unmount();

    render(<ArtifactPreviewModal artifact={artifact({ type: 'zip' })} onClose={vi.fn()} />);
    expect(await screen.findByText('该类型暂不支持内嵌预览，请下载后查看。')).toBeInTheDocument();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('下载失败 → 错误态 + 「改为下载」', async () => {
    fetchFail(404);
    render(<ArtifactPreviewModal artifact={artifact()} onClose={vi.fn()} />);

    expect(await screen.findByText('下载不可用（HTTP 404）')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /改为下载/ })).toBeInTheDocument();
  });

  it('文本预览失败提示的是预览不可用', async () => {
    fetchFail(503);
    render(<ArtifactPreviewModal artifact={artifact({ type: 'txt' })} onClose={vi.fn()} />);
    expect(await screen.findByText('预览不可用（HTTP 503）')).toBeInTheDocument();
  });

  it('下载按钮透传 download_url', async () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    fetchOk(new ArrayBuffer(8));
    render(<ArtifactPreviewModal artifact={artifact()} onClose={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: /下载/ }));
    expect(open).toHaveBeenCalledWith('/api/v1/artifacts/a1/download', '_blank', 'noopener');
    vi.unstubAllGlobals();
  });
});
