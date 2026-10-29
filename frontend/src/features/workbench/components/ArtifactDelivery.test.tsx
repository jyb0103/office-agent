/**
 * 对话里的交付卡（ArtifactDelivery）。
 *
 * 守护的产品约束：一轮跑完后，文件直接摆在对话里——能看清是什么类型、
 * 多大、什么时候生成，并且点得开预览、点得下下载。
 *
 * 下载是颗按钮而不是 `<a href download>`：同一份文件点第二次会不会落盘，
 * 各家浏览器策略不同（老实现用 window.open，第二次直接被当弹窗拦掉）。
 * 现在每点一次都重新取一份文件，所以「连点两次」必须是「下载两次」。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ArtifactDelivery } from './ArtifactDelivery';
import type { ArtifactItem } from '../../../shared/types/view';

function makeArtifact(overrides: Partial<ArtifactItem> = {}): ArtifactItem {
  return {
    artifact_id: 'ar_1',
    type: 'docx',
    filename: '24级软件工程_文件摘要_2026-10-27.docx',
    size: 2048,
    download_url: '/api/v1/artifacts/ar_1/download',
    preview_url: '/api/v1/artifacts/ar_1/preview',
    created_at: '2026-10-27T08:55:00Z',
    meta_status: 'idle',
    meta_error: null,
    meta: null,
    ...overrides,
  };
}

function stubDownload() {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    blob: async () => new Blob(['bytes']),
  });
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('URL', {
    ...URL,
    createObjectURL: vi.fn(() => 'blob:fake'),
    revokeObjectURL: vi.fn(),
  });
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  return { fetchMock, click };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('ArtifactDelivery', () => {
  it('没有产物时整块不渲染', () => {
    const { container } = render(<ArtifactDelivery artifacts={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('列出文件名（去扩展名）、类型标签、大小，并给预览/下载入口', () => {
    render(<ArtifactDelivery artifacts={[makeArtifact()]} />);

    expect(screen.getByLabelText('本次产物')).toBeTruthy();
    expect(screen.getByText('24级软件工程_文件摘要_2026-10-27')).toBeTruthy();
    expect(screen.getByText('docx')).toBeTruthy();
    expect(screen.getByText('Word 文档')).toBeTruthy();
    expect(screen.getByText('2.0 KB')).toBeTruthy();

    expect(screen.getByRole('button', { name: /下载/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /预览/ })).toBeTruthy();
  });

  it('多个产物各占一张卡，计数写在标题里', () => {
    render(
      <ArtifactDelivery
        artifacts={[
          makeArtifact(),
          makeArtifact({
            artifact_id: 'ar_2',
            type: 'xlsx',
            filename: '台账.xlsx',
          }),
        ]}
      />,
    );

    expect(screen.getByText('2')).toBeTruthy();
    expect(screen.getByText('台账')).toBeTruthy();
    expect(screen.getByText('xlsx')).toBeTruthy();
    expect(screen.getAllByRole('button', { name: /下载/ })).toHaveLength(2);
  });

  it('同一份文件连点两次，就要下两次', async () => {
    const { fetchMock, click } = stubDownload();
    render(<ArtifactDelivery artifacts={[makeArtifact()]} />);

    const button = screen.getByRole('button', { name: /下载/ });
    fireEvent.click(button);
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(button).toHaveTextContent('下载'));

    fireEvent.click(button);
    await waitFor(() => expect(click).toHaveBeenCalledTimes(2));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/artifacts/ar_1/download',
      expect.objectContaining({ cache: 'no-store' }),
    );
  });

  it('下载失败时说明原因，按钮回到可点状态（不能一次失败就卡死）', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, status: 500, blob: async () => new Blob([]) }),
    );
    vi.stubGlobal('URL', { ...URL, createObjectURL: vi.fn(), revokeObjectURL: vi.fn() });
    render(<ArtifactDelivery artifacts={[makeArtifact()]} />);

    const button = screen.getByRole('button', { name: /下载/ });
    fireEvent.click(button);

    await waitFor(() => expect(button).toBeEnabled());
    expect(button).toHaveTextContent('下载');
  });
});
