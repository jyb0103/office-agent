import { useEffect, useRef, useState, type RefObject } from 'react';
import { useNavigate } from 'react-router-dom';
import { DownloadButton } from './DownloadButton';
import { HERO, NAV_LINKS, SHOWCASES, type BodyPart, type Showcase } from './showcase';
import {
  AuditLedger,
  DocsStack,
  HeroComposer,
  KnowledgeProbe,
  MultimodalProbe,
  VideoStory,
} from './visuals';
import './landing.css';

/** 尊重系统「减少动态效果」：关掉进场、自播放演示、平滑滚动。 */
function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(
    () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true,
  );

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setReduced(query.matches);
    query.addEventListener?.('change', onChange);
    return () => query.removeEventListener?.('change', onChange);
  }, []);

  return reduced;
}

/**
 * 元素进入视口后才开演。没有 IntersectionObserver（老浏览器 / jsdom）时直接算「已进入」，
 * 免得内容因为动画没触发而永远停在 opacity:0。
 */
function useInView<T extends HTMLElement>(): [RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    if (typeof IntersectionObserver !== 'function') {
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setInView(true);
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.18, rootMargin: '0px 0px -60px 0px' },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  return [ref, inView];
}

/** 顶部阅读进度 + 导航是否需要加深底色。 */
function useScrollState() {
  const [progress, setProgress] = useState(0);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    let frame = 0;
    const read = () => {
      frame = 0;
      const doc = document.documentElement;
      const max = doc.scrollHeight - window.innerHeight;
      setProgress(max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0);
      setScrolled(window.scrollY > 40);
    };
    const onScroll = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(read);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    read();
    return () => {
      window.removeEventListener('scroll', onScroll);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);

  return { progress, scrolled };
}

function Body({ parts }: { parts: BodyPart[] }) {
  return (
    <>
      {parts.map((part, index) =>
        typeof part === 'string' ? (
          <span key={index}>{part}</span>
        ) : (
          <b key={index}>{part.strong}</b>
        ),
      )}
    </>
  );
}

/** 一张卡对应一块演示：按 kind 分发，组件自己演，页面只负责「滚到眼前才开演」。 */
function CardVisual({ item, playing }: { item: Showcase; playing: boolean }) {
  switch (item.kind) {
    case 'docs':
      return <DocsStack playing={playing} />;
    case 'multimodal':
      return <MultimodalProbe playing={playing} />;
    case 'video':
      return <VideoStory playing={playing} />;
    case 'knowledge':
      return <KnowledgeProbe playing={playing} />;
    case 'audit':
      return <AuditLedger playing={playing} stats={item.stats} />;
    default:
      return null;
  }
}

function ShowcaseCard({ item, index, reduced }: { item: Showcase; index: number; reduced: boolean }) {
  const [ref, inView] = useInView<HTMLDivElement>();
  const reversed = index % 2 === 1;

  return (
    <div
      ref={ref}
      id={item.id}
      className={`oa-landing-card${reversed ? ' is-reversed' : ''}${inView ? ' is-in' : ''}`}
    >
      <div className="oa-landing-copy">
        <h3>{item.title}</h3>
        <p>
          <Body parts={item.body} />
        </p>
      </div>
      <div className="oa-landing-vis">
        <CardVisual item={item} playing={inView && !reduced} />
      </div>
    </div>
  );
}

/**
 * 展示页：登录之前先讲清楚这是什么。
 *
 * 与登录页的分工：这里只负责「介绍 + 把人送去登录 + 把桌面端安装包给出来」，
 * 账号密码、重置、首次创建管理员仍然全在登录页里，这里不重复实现一遍。
 */
export function LandingPage() {
  const navigate = useNavigate();
  const reduced = usePrefersReducedMotion();
  const { progress, scrolled } = useScrollState();
  const [heroRef, heroIn] = useInView<HTMLHeadingElement>();
  const [headRef, headIn] = useInView<HTMLDivElement>();
  const [appRef, appIn] = useInView<HTMLDivElement>();

  const goLogin = () => navigate('/login');

  const jumpTo = (id: string) => {
    const target = document.getElementById(id);
    if (!target) return;
    target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
  };

  return (
    <main className="oa-landing">
      <div className="oa-landing-progress" aria-hidden="true">
        <i style={{ width: `${(progress * 100).toFixed(2)}%` }} />
      </div>

      <div className="oa-landing-nav-slot">
        <div className={`oa-landing-nav${scrolled ? ' is-scrolled' : ''}`}>
          <span className="oa-landing-brand">
            <i>A</i>
            <b>Office Agent</b>
          </span>
          <div className="oa-landing-menu">
            {NAV_LINKS.map((link) => (
              <button key={link.id} type="button" onClick={() => jumpTo(link.id)}>
                {link.label}
              </button>
            ))}
          </div>
          <div className="oa-landing-nav-right">
            <DownloadButton variant="nav" />
            <button className="oa-landing-login" type="button" onClick={goLogin}>
              登录
            </button>
          </div>
        </div>
      </div>

      <section className="oa-landing-hero">
        <span className="oa-landing-orb oa-landing-orb-a" aria-hidden="true" />
        <span className="oa-landing-orb oa-landing-orb-b" aria-hidden="true" />
        <span className="oa-landing-orb oa-landing-orb-c" aria-hidden="true" />

        <div className="oa-landing-hero-inner">
          <h1 ref={heroRef} className={heroIn ? 'is-in' : ''}>
            {HERO.title}
            <span className="oa-landing-sub">{HERO.subtitle}</span>
          </h1>

          <div className="oa-landing-cta">
            <div className="oa-landing-cta-row">
              <button className="oa-landing-btn-main" type="button" onClick={goLogin}>
                {HERO.primary} →
              </button>
              <DownloadButton variant="ghost">下载 Windows 版</DownloadButton>
            </div>
            <button className="oa-landing-link" type="button" onClick={() => jumpTo('capability')}>
              {HERO.secondary}
            </button>
          </div>

          <div className="oa-landing-stage" ref={appRef}>
            <HeroComposer playing={appIn && !reduced} />
            <span className="oa-landing-stage-tag" aria-hidden="true">
              现场演示 · 8 秒一轮
            </span>
          </div>
        </div>
      </section>

      <div className="oa-landing-sec-head" id="capability" ref={headRef}>
        <h2 className={headIn ? 'is-in' : ''}>桌面上的全能助手</h2>
        <p className={headIn ? 'is-in' : ''}>
          文字、图片、视频、声音，四类活它都接。在你本机读写文件、调用工具、生成产物，每一步都留痕。
        </p>
      </div>

      <div className="oa-landing-cards">
        {SHOWCASES.map((item, index) => (
          <ShowcaseCard key={item.id} item={item} index={index} reduced={reduced} />
        ))}
      </div>

      <section className="oa-landing-final" id="start">
        <h2>现在开始你的 AI 办公</h2>
        <p>登录后直接进入工作台。说一句话，剩下的交给它：读材料、写文档、出表格、剪视频，最后把文件交到你手上。</p>
        <div className="oa-landing-cta-row">
          <button className="oa-landing-btn-blue" type="button" onClick={goLogin}>
            登录并开始 →
          </button>
          <DownloadButton variant="ghost" />
        </div>
      </section>

      <footer className="oa-landing-foot">
        <div>Office Agent · v0.3.0 · 本地部署</div>
        <div className="oa-landing-foot-right">
          <span>服务条款</span>
          <span>隐私政策</span>
          <span>联系我们</span>
        </div>
      </footer>
    </main>
  );
}