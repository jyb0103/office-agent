/**
 * 对话里的交付卡（ArtifactDelivery）。
 *
 * 守护的产品约束：一轮跑完后，文件直接摆在对话里——能看清是什么类型、
 * 多大、什么时候生成，并且点得开预览、点得下下载。
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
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

    const download = screen.getByRole('link', { name: /下载/ });
    expect(download.getAttribute('href')).toBe('/api/v1/artifacts/ar_1/download');
    expect(download.getAttribute('download')).toBe('24级软件工程_文件摘要_2026-10-27.docx');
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
    expect(screen.getAllByRole('link', { name: /下载/ })).toHaveLength(2);
  });
});
