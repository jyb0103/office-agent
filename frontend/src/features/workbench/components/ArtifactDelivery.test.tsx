/**
 * 对话里的交付卡（ArtifactDelivery）。
 *
 * 守护的产品约束：
 * 1. 一轮跑完后，文件直接摆在对话里——能看清是什么类型、多大、什么时候生成，
 *    并且点得开预览、点得下下载；
 * 2. 翻旧会话时不要把历史产物铺满一屏：默认折叠成一行「产物 N」；
 * 3. 本次打开期间新产出的那一轮自动展开，下一轮来了就归入折叠区。
 *
 * 下载是颗按钮而不是 `<a href download>`：同一份文件点第二次会不会落盘，
 * 各家浏览器策略不同（老实现用 window.open，第二次直接被当弹窗拦掉）。
 * 现在每点一次都重新取一份文件，所以「连点两次」必须是「下载两次」。
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ArtifactDelivery } from './ArtifactDelivery';
import type { ArtifactItem } from '../../../shared/types/view';

/** 历史产物：时间早于组件挂载，属于「打开会话时不该自动铺开」的那类 */
function historyArtifact(overrides: Partial<ArtifactItem> = {}): ArtifactItem {
  return makeArtifact({ created_at: '2026-10-27T08:55:00Z', run_id: 'r_old', ...overrides });
}

/** 刚产出的产物：created_at 贴着当前时间 */
function freshArtifact(overrides: Partial<ArtifactItem> = {}): ArtifactItem {
  return makeArtifact({
    created_at: new Date().toISOString(),
    run_id: 'r_now',
    ...overrides,
  });
}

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

describe('ArtifactDelivery 折叠与展开', () => {
  it('没有产物时整块不渲染', () => {
    const { container } = render(<ArtifactDelivery artifacts={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('历史产物默认折叠：只留一行计数，不把文件卡铺在对话里', () => {
    render(<ArtifactDelivery artifacts={[historyArtifact()]} />);

    const toggle = screen.getByRole('button', { name: /产物\s*1\s*·\s*点击展开/ });
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(screen.queryByText('24级软件工程_文件摘要_2026-10-27')).toBeNull();
    expect(screen.queryByRole('button', { name: /下载/ })).toBeNull();
  });

  it('点开后能看到文件名、类型、大小与预览/下载入口', () => {
    render(<ArtifactDelivery artifacts={[historyArtifact()]} />);

    fireEvent.click(screen.getByRole('button', { name: /点击展开/ }));

    expect(screen.getByLabelText('本次产物')).toBeTruthy();
    expect(screen.getByText('24级软件工程_文件摘要_2026-10-27')).toBeTruthy();
    expect(screen.getByText('docx')).toBeTruthy();
    expect(screen.getByText('Word 文档')).toBeTruthy();
    expect(screen.getByText('2.0 KB')).toBeTruthy();
    expect(screen.getByRole('button', { name: /下载/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /预览/ })).toBeTruthy();
  });

  it('本次新产出的产物自动展开，不用用户再点一次', () => {
    render(
      <ArtifactDelivery
        artifacts={[historyArtifact({ artifact_id: 'ar_his' }), freshArtifact()]}
      />,
    );

    expect(screen.getByText('24级软件工程_文件摘要_2026-10-27')).toBeTruthy();
    expect(screen.getByRole('button', { name: /新增 1 个/ })).toBeTruthy();
    // 历史那份仍然在折叠区里，只给一句「还有 N 个更早的产物」
    const more = screen.getByRole('button', { name: '还有 1 个更早的产物' });
    fireEvent.click(more);
    expect(screen.getAllByRole('button', { name: /下载/ })).toHaveLength(2);
  });

  it('下一轮产出到来时，上一轮自动归入折叠区，只展最新一轮', () => {
    const { rerender } = render(<ArtifactDelivery artifacts={[freshArtifact()]} />);
    expect(screen.getByText('24级软件工程_文件摘要_2026-10-27')).toBeTruthy();

    rerender(
      <ArtifactDelivery
        artifacts={[
          freshArtifact(),
          freshArtifact({
            artifact_id: 'ar_2',
            filename: '台账.xlsx',
            type: 'xlsx',
            run_id: 'r_next',
          }),
        ]}
      />,
    );

    expect(screen.getByText('台账')).toBeTruthy();
    expect(screen.queryByText('24级软件工程_文件摘要_2026-10-27')).toBeNull();
    expect(screen.getByRole('button', { name: /新增 1 个/ })).toBeTruthy();
  });

  it('用户可以手动收起刚展开的新产物', () => {
    render(<ArtifactDelivery artifacts={[freshArtifact()]} />);
    expect(screen.getByText('24级软件工程_文件摘要_2026-10-27')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /新增 1 个/ }));

    expect(screen.queryByText('24级软件工程_文件摘要_2026-10-27')).toBeNull();
    expect(screen.getByRole('button', { name: /点击展开/ })).toBeTruthy();
  });
});

describe('ArtifactDelivery 下载', () => {
  it('同一份文件连点两次，就要下两次', async () => {
    const { fetchMock, click } = stubDownload();
    render(<ArtifactDelivery artifacts={[freshArtifact()]} />);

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
    render(<ArtifactDelivery artifacts={[freshArtifact()]} />);

    const button = screen.getByRole('button', { name: /下载/ });
    fireEvent.click(button);

    await waitFor(() => expect(button).toBeEnabled());
    expect(button).toHaveTextContent('下载');
  });
});
