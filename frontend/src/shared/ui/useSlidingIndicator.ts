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
 * 为什么用回调 ref + state 存容器：这几块控件都挂在异步数据的卡片里，
 * 容器可能晚于组件挂载才出现；容器节点进入 state 会让 effect 自动重跑并测量，
 * 不再需要轮询 rAF，也不会在渲染期间暴露/读取 ref 对象。
 */
import { useLayoutEffect, useState } from 'react';

export interface IndicatorBox {
  left: number;
  width: number;
  ready: boolean;
}

export function useSlidingIndicator<T extends HTMLElement = HTMLDivElement>(activeKey: string) {
  const [container, setContainer] = useState<T | null>(null);
  const [box, setBox] = useState<IndicatorBox>({ left: 0, width: 0, ready: false });

  useLayoutEffect(() => {
    if (!container) return;

    const measure = () => {
      const el = container.querySelector<HTMLElement>('[data-active="true"]');
      if (!el) return;
      // 首帧不带上一次的位置，否则滑块会从容器左端飞过来；量到就标记 ready。
      setBox({ left: el.offsetLeft, width: el.offsetWidth, ready: true });
    };

    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    // 字体缩放（设置页的界面缩放滑块）会改按钮宽度，窗口尺寸变化也一并重量。
    window.addEventListener('resize', measure);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [activeKey, container]);

  return { setContainer, box };
}