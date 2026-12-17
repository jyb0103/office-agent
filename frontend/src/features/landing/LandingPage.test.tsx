/** 展示页：所有的按钮都必须把人送去 /login，页面本身不碰账号密码。 */
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { LandingPage } from './LandingPage';
import { SHOWCASES, bodyToText } from './showcase';

const mocks = vi.hoisted(() => ({ navigate: vi.fn() }));

vi.mock('react-router-dom', () => ({ useNavigate: () => mocks.navigate }));

beforeEach(() => {
  mocks.navigate.mockClear();
});

describe('LandingPage', () => {
  it('首屏讲清楚卖点，副标题不与主标题同级', () => {
    render(<LandingPage />);
    const heading = screen.getByRole('heading', { level: 1 });
    expect(heading).toHaveTextContent('说一句话，拿走一份成品文件');
    expect(heading).toHaveTextContent('都可在这台电脑上生成');
    // 副标题必须是 h1 里的 span，字号由 .oa-landing-sub 决定
    const sub = heading.querySelector('.oa-landing-sub');
    expect(sub).not.toBeNull();
    expect(sub?.textContent).toContain('文档、表格、PPT、图片、视频、配音');
  });

  it('五张卡片的能力标题全部渲染', () => {
    render(<LandingPage />);
    for (const item of SHOWCASES) {
      expect(screen.getByRole('heading', { level: 3, name: item.title })).toBeInTheDocument();
    }
    // 五张卡片的锚点都能被导航点到，说明 id 没写漏
    for (const item of SHOWCASES) {
      expect(document.getElementById(item.id)).not.toBeNull();
    }
  });

  it('导航、首屏与收尾的登录入口都跳 /login', () => {
    render(<LandingPage />);
    for (const name of ['登录', '立即体验 →', '登录并开始 →']) {
      mocks.navigate.mockClear();
      fireEvent.click(screen.getByRole('button', { name }));
      expect(mocks.navigate).toHaveBeenCalledWith('/login');
    }
  });

  it('安装包还没构建时，下载按钮置灰并说明原因，而不是点了没反应', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        json: async () => ({
          available: false,
          platform: 'windows',
          filename: 'Office Agent.exe',
          size: 0,
          version: '0.3.0',
          sha256: null,
          url: '/api/v1/download/desktop',
          reason: '这个服务端还没有构建好的安装包',
        }),
      })),
    );
    render(<LandingPage />);
    // 导航与收尾各一颗，都必须落到同一个说明上
    const buttons = await screen.findAllByRole('button', { name: '下载桌面端' });
    expect(buttons.length).toBe(2);
    for (const button of buttons) {
      expect(button).toBeDisabled();
      expect(button).toHaveAttribute('title', '这个服务端还没有构建好的安装包');
    }
    expect(screen.getByRole('button', { name: '下载 Windows 版' })).toBeDisabled();
    vi.unstubAllGlobals();
  });

  it('有安装包时下载按钮变成真链接，标出版本与体积', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({
        ok: true,
        json: async () => ({
          available: true,
          platform: 'windows',
          filename: 'Office Agent.exe',
          size: 186_199_671,
          version: '0.3.0',
          sha256: 'x',
          url: '/api/v1/download/desktop',
          reason: null,
        }),
      })),
    );
    render(<LandingPage />);
    const links = await screen.findAllByRole('link', { name: /下载桌面端/ });
    const link = links[0];
    expect(link).toBeDefined();
    if (!link) return;
    expect(link).toHaveAttribute('href', '/api/v1/download/desktop');
    expect(link).toHaveAttribute('download', 'Office Agent.exe');
    expect(link).toHaveTextContent('v0.3.0 · 178 MB');
    vi.unstubAllGlobals();
  });

  it('“看看它能做什么”滚到能力区，不离开当前页', () => {
    const target = document.createElement('div');
    target.id = 'capability';
    target.scrollIntoView = vi.fn();
    document.body.appendChild(target);

    render(<LandingPage />);
    fireEvent.click(screen.getByRole('button', { name: '看看它能做什么' }));
    expect(target.scrollIntoView).toHaveBeenCalled();
    expect(mocks.navigate).not.toHaveBeenCalled();

    target.remove();
  });

  it('文案里被加粗的数字不会在拼接时丢失', () => {
    const audit = SHOWCASES.find((item) => item.id === 'audit');
    expect(audit).toBeDefined();
    const body = audit ? audit.body : [];
    expect(bodyToText(body)).toContain('703 次请求、1872 万 token');
  });
});