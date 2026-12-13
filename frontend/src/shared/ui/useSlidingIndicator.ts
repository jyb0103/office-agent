/**
 * 分段控件的「滑动指示块」测量。
 *
 * 分段控件（全部产物 / 回收站、产物回收 / 插件与技能回收、折线型 / 柱状型）
 * 原来靠给选中项自己加底色，切换时是「这块灭、那块亮」的硬跳。
 * 现在改成容器里放一块绝对定位的白滑块，跟着选中项的位置和宽度走，
 * 切换时 left / width 过渡，视觉上是滑块平移过去。
 *
 * 为什么不用等分：两个分段的文案长度差得多（「回收站 6」vs「插件与技能回收 4」），
 * 等分会让滑块比文字宽或窄，压不住。这里按真实按钮的 offsetLeft / offsetWidth 量。
 *
 * 为什么要等元素出现：这几块控件都挂在异步数据的卡片里。首屏数据还没回来时
 * 容器根本不存在，之前 `if (!container) return` 直接退出，effect 又只依赖 activeKey，
 * 于是滑块永远停在 `ready=false`（透明、0 宽）——表现就是「默认选中那一档没有白底，
 * 手动点一下才出来」。这里改成等容器挂上来再量，最多等 3 秒。
 */
import { useLayoutEffect, useRef, useState } from 'react';

export interface IndicatorBox {
  left: number;
  width: number;
  ready: boolean;
}

export function useSlidingIndicator<T extends HTMLElement = HTMLDivElement>(activeKey: string) {
  const containerRef = useRef<T>(null);
  const [box, setBox] = useState<IndicatorBox>({ left: 0, width: 0, ready: false });

  useLayoutEffect(() => {
    let frame = 0;
    let observer: ResizeObserver | null = null;
    /** 当前被观察的节点：容器被整块替换过（条件渲染）时要换观测对象。 */
    let watched: HTMLElement | null = null;

    const measure = () => {
      const host = containerRef.current;
      const el = host?.querySelector<HTMLElement>('[data-active="true"]');
      if (!host || !el) return;
      // 首帧不带上一次的位置，否则滑块会从容器左端飞过来；量到就标记 ready。
      setBox({ left: el.offsetLeft, width: el.offsetWidth, ready: true });
      if (watched !== host) {
        observer?.disconnect();
        observer = new ResizeObserver(measure);
        observer.observe(host);
        watched = host;
      }
    };

    // 卡片随数据异步挂载：ref 为空时逐帧重试，避免「默认态没有滑块」。
    const startedAt = performance.now();
    const boot = () => {
      if (containerRef.current) {
        measure();
        return;
      }
      if (performance.now() - startedAt < 3000) frame = requestAnimationFrame(boot);
    };
    boot();

    // 字体缩放（设置页的界面缩放滑块）会改按钮宽度，窗口尺寸变化也一并重量。
    window.addEventListener('resize', measure);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [activeKey]);

  return { containerRef, box };
}
