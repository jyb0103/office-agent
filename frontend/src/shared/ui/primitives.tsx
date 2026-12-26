import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { IconSpinner, IconX } from './Icons';
import type { ButtonHTMLAttributes, ReactNode } from 'react';

/* ------------------------------------------------------------------ */
/* 输入方式（指针 / 键盘）                                              */
/* ------------------------------------------------------------------ */

/**
 * 最近一次交互是不是键盘。
 *
 * 用来区分「键盘 Tab 过来」和「鼠标点完顺手获得焦点」——两者都会派 focus 事件，
 * 但只有前者该弹提示气泡。不用 `:focus-visible` 判断：那个伪类没法在 jsdom 里
 * 复现，测试和真实浏览器会分成两套行为。
 */
let lastInputWasKeyboard = true;
if (typeof window !== 'undefined') {
  window.addEventListener(
    'keydown',
    () => {
      lastInputWasKeyboard = true;
    },
    true,
  );
  window.addEventListener(
    'pointerdown',
    () => {
      lastInputWasKeyboard = false;
    },
    true,
  );
}

/* ------------------------------------------------------------------ */
/* Button                                                              */
/* ------------------------------------------------------------------ */

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'success';
export type ButtonSize = 'sm' | 'md';

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  // 主按钮禁用时也保持实色（只用 cursor/无阴影区分）：半透明浅蓝看着像「坏掉的按钮」。
  // hover 用 brand-strong（比 brand 更深的蓝）而不是 90% 透明，深浅差看得见。
  primary:
    'bg-brand-solid text-white border border-transparent hover:bg-brand-solid-hover active:bg-brand-solid-hover shadow-card focus-visible:outline-brand disabled:opacity-100 disabled:hover:bg-brand-solid disabled:active:bg-brand-solid disabled:shadow-none',
  secondary:
    'bg-surface text-ink-soft border border-line hover:border-line-strong hover:bg-surface-hover hover:text-ink focus-visible:outline-brand disabled:opacity-50',
  ghost:
    'bg-transparent text-muted border border-transparent hover:bg-surface-hover hover:text-ink focus-visible:outline-brand disabled:opacity-50',
  danger:
    'bg-surface text-danger border border-danger-line hover:border-danger hover:bg-danger-soft focus-visible:outline-danger disabled:opacity-50',
  success:
    'bg-ok text-white border border-transparent hover:brightness-110 shadow-card focus-visible:outline-ok disabled:opacity-100',
};

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: 'h-8 px-2.5 text-mini gap-1.5 rounded-control',
  md: 'h-9 px-3.5 text-regular gap-2 rounded-control',
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  leading?: ReactNode;
  trailing?: ReactNode;
}

export function Button({
  variant = 'secondary',
  size = 'sm',
  loading = false,
  leading,
  trailing,
  className = '',
  disabled,
  children,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex shrink-0 cursor-pointer select-none items-center justify-center font-medium whitespace-nowrap transition-colors duration-150 disabled:cursor-not-allowed ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...rest}
    >
      {loading ? <IconSpinner size={size === 'sm' ? 13 : 15} /> : leading}
      {children}
      {trailing}
    </button>
  );
}

/* ------------------------------------------------------------------ */
/* Badge                                                               */
/* ------------------------------------------------------------------ */

export type BadgeTone = 'neutral' | 'brand' | 'ok' | 'warn' | 'danger' | 'accent';

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: 'bg-surface-sunken text-muted border-line',
  brand: 'bg-brand-soft text-brand-strong border-brand-line',
  ok: 'bg-ok-soft text-ok border-ok-line',
  warn: 'bg-warn-soft text-warn border-warn-line',
  danger: 'bg-danger-soft text-danger border-danger-line',
  // 紫色描边以前写死成 #ddd6fe（暗色下会变成一圈突兀的亮紫），现在走 accent-line 令牌
  accent: 'bg-accent-soft text-accent border-accent-line',
};

export function Badge({
  tone = 'neutral',
  className = '',
  children,
  dot = false,
  title,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
  dot?: boolean;
  /** 悬停说明：徽标本身只有两三个字，原因写不下，放这儿 */
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 rounded-chip border px-1.5 py-[1px] text-caption font-medium whitespace-nowrap ${BADGE_TONES[tone]} ${className}`}
    >
      {dot ? <span className="h-1.5 w-1.5 rounded-full bg-current" /> : null}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* Card / Section                                                      */
/* ------------------------------------------------------------------ */

export function Card({
  className = '',
  children,
  as: Tag = 'section',
}: {
  className?: string;
  children: ReactNode;
  as?: 'section' | 'div' | 'article';
}) {
  return (
    <Tag className={`rise-in rounded-card border border-line bg-surface shadow-card ${className}`}>
      {children}
    </Tag>
  );
}

export function SectionLabel({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  /* 区块标题档（13px / 600）：原来这一档是 text-caption 的 10.8px 大写小字——
     一个标题级的东西，却比卡片正文还小，层级是倒的。
     改成 13px 后，它与卡片标题（14px）之间仍差一档，但已经不再「比正文还小」。 */
  return (
    <div className={`text-block font-semibold text-ink-soft ${className}`}>{children}</div>
  );
}

/* ------------------------------------------------------------------ */
/* 三态辅助                                                            */
/* ------------------------------------------------------------------ */

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`shimmer rounded-chip ${className}`} />;
}

/**
 * 列表骨架。
 *
 * 两处和以前不一样：
 * 1. **默认不写「加载中…」**。那句话既笼统又是废话——用户看见灰条就知道在加载，
 *    真正该说话的是顶部那条光带（RouteProgress）。需要说明清楚时（比如"正在解析素材"）
 *    再由调用方传 label。
 * 2. **延迟 150ms 才显形**（`.oa-skeleton-paper` 的 animation-delay）。本机接口大多
 *    几十毫秒就回来，骨架还没来得及出现就换成了内容，切换过程不会再"闪一下灰"。
 *    这一条由 CSS 完成，组件始终在 DOM 里，无障碍状态与测试断言都不受影响。
 */
export function CardLoading({ label = '', rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div
      className="oa-skeleton-paper space-y-2 px-4 py-3"
      role="status"
      aria-live="polite"
      aria-label="正在加载"
    >
      {label ? <div className="oa-loading-hint text-mini text-muted">{label}</div> : null}
      {Array.from({ length: rows }).map((_, index) => (
        <Skeleton
          key={index}
          className={
            index === 0 ? 'h-3 w-[42%]' : index % 3 === 1 ? 'h-2.5 w-[92%]' : 'h-2.5 w-[74%]'
          }
        />
      ))}
    </div>
  );
}

export function CardError({
  message,
  onRetry,
  retryLabel = '重试',
}: {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div className="flex items-start justify-between gap-3 px-4 py-3">
      <div className="flex min-w-0 items-start gap-2 text-mini text-danger">
        <span className="mt-[2px] inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-danger-soft text-[calc(10px*var(--font-scale))] font-bold">
          !
        </span>
        <span className="break-words">{message}</span>
      </div>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          {retryLabel}
        </Button>
      ) : null}
    </div>
  );
}

export function CardEmpty({ label, hint }: { label: string; hint?: string }) {
  return (
    <div className="px-4 py-5 text-center">
      <div className="text-mini font-medium text-muted">{label}</div>
      {hint ? <div className="mt-1 text-caption text-faint">{hint}</div> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Tooltip（统一 hover 提示：浅色浮层气泡 + 可选快捷键）                    */
/* ------------------------------------------------------------------ */

/** 气泡与目标元素的间距 */
const TIP_GAP = 6;
/** 气泡距视口边缘的最小留白 */
const TIP_MARGIN = 8;
/** 上方/下方剩余空间不足该值时就翻到另一侧 */
const TIP_MIN_SPACE = 34;

type TipPlacement = 'top' | 'bottom';

/**
 * 富提示气泡的圆角档。
 *
 * 默认 control（10px）是「小方卡」那一档；卡片级长提示（触发词、工具清单）改成
 * panel（16px）后圆角明显得多，才像参考图里那颗胶囊，而不是一块直角系统气泡。
 * 类名写成字面量映射：Tailwind 只扫源码里的字面量，拼字符串会漏生成。
 */
const TIP_RADIUS = {
  control: 'rounded-control',
  card: 'rounded-card',
  panel: 'rounded-panel',
} as const;

/**
 * 统一 hover 提示（浅色浮层气泡 + 可选快捷键）。
 *
 * 用 fixed + portal 渲染：顶栏按钮、被 `overflow-hidden` 裁剪的卡片里的提示
 * 都不会再被裁掉或顶出视口；上方空间不足时自动翻到下方。
 *
 * 两种形态：
 * - 默认单行（label）：按钮/图标用，居中、单行截断；
 * - 富内容（content）：传 ReactNode，渲染成左上对齐的圆角小卡片，支持多行元信息；
 *   相比浏览器原生 title，圆角/内边距/配色都跟主题走，不会蹦出一块白底直角系统气泡。
 */
/* ------------------------------------------------------------------ */
/* 浮层遮蔽：弹窗打开期间，页面底下的提示一律不许冒                      */
/* ------------------------------------------------------------------ */

/**
 * 弹窗这类全屏浮层的挂载数。
 *
 * 气泡 portal 到 body 的 z-80，比弹窗（z-50）还高一层。用户在页面上把鼠标停在
 * 某张卡片上、顺手点开预览时，鼠标位置没变，`mouseleave` 不会触发，那个气泡就
 * 一直挂着；再按任意键（浏览器补发一次重排），它整块浮到视频上面挡住画面。
 *
 * 所以弹窗一挂上就广播一次收掉所有已浮出的气泡，挂载期间页面底下的 `show()`
 * 直接短路——只有弹窗内部（`role="dialog"` 里的锚点）还能弹。
 */
let overlayDepth = 0;
export const TOOLTIP_DISMISS_EVENT = 'oa:tooltip-dismiss';

function noteOverlayOpen(): () => void {
  overlayDepth += 1;
  if (overlayDepth === 1) window.dispatchEvent(new Event(TOOLTIP_DISMISS_EVENT));
  return () => {
    overlayDepth = Math.max(0, overlayDepth - 1);
  };
}

function isInsideDialog(node: HTMLElement | null): boolean {
  return Boolean(node?.closest('[role="dialog"]'));
}

export function Tooltip({
  label,
  content,
  shortcut,
  side = 'bottom',
  delayMs = 0,
  enabled = true,
  radius,
  suppressOn,
  followPointer = false,
  className = 'inline-flex',
  children,
}: {
  label?: string;
  /** 多行富提示：给了它就忽略 label（原生 title 做不到圆角与多行排版） */
  content?: ReactNode;
  shortcut?: string;
  side?: 'bottom' | 'top';
  /** 出现前的迟疑时间：整行/大块区域用 200ms 上下，鼠标划过时才不会一路弹气泡 */
  delayMs?: number;
  /**
   * 关掉提示。气泡是 portal 到 body 的 z-80，比弹窗还高一层：
   * 在「点开预览后仍压着原行」这种场景下必须主动关，否则会浮在弹窗上面挡内容。
   */
  enabled?: boolean;
  /** 富提示气泡的圆角档；不给就用 control（单行胶囊不受影响） */
  radius?: keyof typeof TIP_RADIUS;
  /**
   * 指针压在这些后代上时收起气泡（CSS 选择器）。
   *
   * 整张卡片挂一个提示、卡里的按钮/子元素又有自己的提示时，两层气泡会叠在一起；
   * 传 `button, a, [role='switch'], [data-tip]` 就能只留最里面那层。
   * 锚点自己带 `data-tip`，所以命中锚点本身不算「压到后代」。
   */
  suppressOn?: string;
  /**
   * 跟着鼠标光标走：气泡落在光标「右下方」，不再压在目标上方。
   *
   * 整张卡片挂提示时必须开——按元素居中定位时，气泡会从卡片顶上冒出来，
   * 正好盖住上面的搜索框/标题（实测图里就是这样）；跟着指针就不会遮住
   * 用户正在看的那一行。右边/下边空间不够时自动翻到左侧/上方，始终留在视口里。
   */
  followPointer?: boolean;
  /** 包裹层样式：默认 inline-flex（跟按钮/链接同宽）；
   *  包整行按钮时传 `block w-full`，否则内部 w-full 只有文字那么宽，
   *  鼠标划过的底色会短一截（这就是「框架那么宽、背景阴影那么短」的原因）。 */
  className?: string;
  children: ReactNode;
}) {
  const anchorRef = useRef<HTMLSpanElement>(null);
  const tipRef = useRef<HTMLSpanElement>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [pos, setPos] = useState<{
    top: number;
    left: number;
    placement: TipPlacement;
    /** center：按锚点居中；start：从左边起（跟随指针时用，气泡才不会一半跑到光标左边） */
    align: 'center' | 'start';
  } | null>(null);
  /** 指针最后一次落点：跟随模式下用它算气泡位置（延迟到点时才读） */
  const pointerRef = useRef<{ x: number; y: number } | null>(null);
  // 关闭开关一落下就把已经浮出来的气泡收掉（不能只靠下一次 mouseleave）
  useEffect(() => {
    if (!enabled) setPos(null);
  }, [enabled]);

  /**
   * 依据锚点与气泡尺寸计算位置：
   * - 优先 side，空间不足则翻面；
   * - 水平按「气泡实际宽度」夹取到视口内，避免贴边时只露出一半；
   * - 跟随指针时落在光标右下方，右边/下边放不下再翻到左侧/上方。
   */
  const place = () => {
    const anchor = anchorRef.current;
    if (!anchor) return;
    const rect = anchor.getBoundingClientRect();
    const tipWidth = tipRef.current?.offsetWidth ?? 0;
    const tipHeight = tipRef.current?.offsetHeight ?? 0;

    if (followPointer && pointerRef.current) {
      const { x, y } = pointerRef.current;
      // 先算右侧，再夹到视口内；两侧都放不下时宁可压住光标左边一点，也不出界
      let left = x + TIP_GAP;
      if (left + tipWidth > window.innerWidth - TIP_MARGIN) {
        left = Math.max(TIP_MARGIN, x - TIP_GAP - tipWidth);
      }
      let top = y + TIP_GAP + 2;
      if (top + tipHeight > window.innerHeight - TIP_MARGIN) {
        top = Math.max(TIP_MARGIN, y - TIP_GAP - tipHeight);
      }
      setPos({ top, left, placement: 'bottom', align: 'start' });
      return;
    }

    const spaceAbove = rect.top;
    const spaceBelow = window.innerHeight - rect.bottom;
    let placement: TipPlacement = side;
    if (side === 'top' && spaceAbove < TIP_MIN_SPACE && spaceBelow > spaceAbove) {
      placement = 'bottom';
    } else if (side === 'bottom' && spaceBelow < TIP_MIN_SPACE && spaceAbove > spaceBelow) {
      placement = 'top';
    }
    const half = tipWidth / 2;
    const center = rect.left + rect.width / 2;
    const minLeft = TIP_MARGIN + half;
    const maxLeft = Math.max(window.innerWidth - TIP_MARGIN - half, minLeft);
    setPos({
      top: placement === 'top' ? rect.top - TIP_GAP : rect.bottom + TIP_GAP,
      left: Math.min(Math.max(center, minLeft), maxLeft),
      placement,
      align: 'center',
    });
  };

  const clearTimer = () => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  /**
   * 指针现在是不是压在「该让位」的后代上。
   * `closest` 会把锚点自己也算进去（锚点带 data-tip），所以要排除掉。
   */
  const isSuppressedTarget = (target: HTMLElement | null) => {
    if (!suppressOn || !target) return false;
    const hit = target.closest(suppressOn);
    return Boolean(hit) && hit !== anchorRef.current;
  };
  // 指针当前压着的元素 / 是否在锚点内：给 show() 到点时复查用
  const pointerTargetRef = useRef<HTMLElement | null>(null);
  const pointerInsideRef = useRef(false);
  // 只在「压进 / 离开」受控元素的那一下动计时器：鼠标在卡片里普通移动时
  // mouseover 会一直派发，每次都重新 show() 会把延迟无限顺延，气泡永远不出现。
  const suppressedRef = useRef(false);

  const show = () => {
    if (!enabled) return;
    // 有弹窗压在上面时，页面底下的锚点不该再冒气泡（见 noteOverlayOpen 的注释）
    if (overlayDepth > 0 && !isInsideDialog(anchorRef.current)) return;
    clearTimer();
    // 计时器到点再确认一次：指针此刻是不是压在卡内按钮 / 子提示上。
    // React 的 mouseover 先于 mouseenter 派发，只在 mouseover 里收起会被紧接着的
    // mouseenter 重新弹出来（实测标题上会同时冒出两层气泡），所以到点再判一次才稳。
    const reveal = () => {
      if (pointerInsideRef.current && isSuppressedTarget(pointerTargetRef.current)) return;
      place();
    };
    if (delayMs <= 0) {
      reveal();
      return;
    }
    timerRef.current = setTimeout(reveal, delayMs);
  };

  const hide = () => {
    clearTimer();
    setPos(null);
  };

  // 卸载时清掉未触发的延时，避免对已卸载组件 setState
  useEffect(() => clearTimer, []);

  // 弹窗打开时把已经浮出来的气泡收掉（指针没离开锚点，靠 mouseleave 收不了）
  useEffect(() => {
    const close = () => setPos(null);
    window.addEventListener(TOOLTIP_DISMISS_EVENT, close);
    return () => window.removeEventListener(TOOLTIP_DISMISS_EVENT, close);
  }, []);

  // 首次渲染后气泡才有宽度：布局阶段再夹一次，避免贴边裁切（不会闪烁）
  useLayoutEffect(() => {
    if (pos) place();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 仅在气泡首次出现时重新夹取
  }, [pos?.placement]);

  // 滚动/缩放时直接收起，避免气泡与目标错位
  useEffect(() => {
    if (!pos) return;
    const hideOnMove = () => setPos(null);
    window.addEventListener('scroll', hideOnMove, true);
    window.addEventListener('resize', hideOnMove);
    return () => {
      window.removeEventListener('scroll', hideOnMove, true);
      window.removeEventListener('resize', hideOnMove);
    };
  }, [pos]);

  const placementClass = `${pos?.placement === 'top' ? '-translate-y-full' : ''} ${
    pos?.align === 'start' ? '' : '-translate-x-1/2'
  }`;

  return (
    <span
      ref={anchorRef}
      // 锚点标记：外层提示用它识别「指针压在另一个提示的锚点上」，好让位给里面那层
      data-tip=""
      className={className}
      onMouseEnter={() => {
        pointerInsideRef.current = true;
        show();
      }}
      onMouseMove={(event) => {
        // 跟随模式只记落点、不重排：气泡一旦浮出来就停在原处，
        // 否则鼠标一抖气泡就跟着跳，读不了。
        if (!followPointer) return;
        pointerRef.current = { x: event.clientX, y: event.clientY };
      }}
      onMouseLeave={() => {
        pointerInsideRef.current = false;
        pointerTargetRef.current = null;
        suppressedRef.current = false;
        hide();
      }}
      onMouseOver={(event) => {
        const target = event.target as HTMLElement | null;
        pointerTargetRef.current = target;
        if (!suppressOn) return;
        const suppressed = isSuppressedTarget(target);
        if (suppressed) hide();
        // 从按钮/子气泡移回卡片本体：重新计时再弹，别让提示「消失」到下次移入
        else if (suppressedRef.current) show();
        suppressedRef.current = suppressed;
      }}
      // 点下去就收起：气泡是在「你要对这东西做点什么」之前给提示的，
      // 手已经按下去了还留着，关掉浮层之后它就变成光标上的一句残影。
      onPointerDown={hide}
      onFocus={() => {
        // 鼠标点完按钮浏览器同样会派 focus，紧接着冒出一个「预览」气泡停在
        // 按钮上，看着就像关掉的窗口留下了残影。只有键盘过来才弹。
        if (!lastInputWasKeyboard) return;
        show();
      }}
      onBlur={hide}
    >
      {children}
      {enabled && pos
        ? createPortal(
            content ? (
              <span
                ref={tipRef}
                role="tooltip"
                style={{ top: pos.top, left: pos.left }}
                className={`tip-in pointer-events-none fixed z-[80] block w-max max-w-[260px] ${TIP_RADIUS[radius ?? 'control']} border border-line bg-tooltip/95 px-3 py-2 text-left text-caption leading-relaxed text-tooltip-ink shadow-pop backdrop-blur-[2px] ${placementClass}`}
              >
                {content}
              </span>
            ) : (
              <span
                ref={tipRef}
                role="tooltip"
                style={{ top: pos.top, left: pos.left }}
                className={`pointer-events-none fixed z-[80] inline-flex max-w-[300px] items-center gap-1.5 rounded-full border border-line bg-tooltip/95 px-2.5 py-1.5 text-mini font-medium leading-snug text-tooltip-ink shadow-pop backdrop-blur-[2px] ${placementClass}`}
              >
                <span className="truncate">{label}</span>
                {shortcut ? <span className="shrink-0 text-faint">{shortcut}</span> : null}
              </span>
            ),
            document.body,
          )
        : null}
    </span>
  );
}

/* ------------------------------------------------------------------ */
/* Modal（居中弹窗：Esc / 点击遮罩关闭）                                */
/* ------------------------------------------------------------------ */

/** 弹窗内可聚焦元素：焦点陷阱与初始焦点都按这个顺序取 */
const FOCUSABLE =
  'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])';

export function Modal({
  title,
  subtitle,
  leading,
  actions,
  onClose,
  onEscape,
  children,
  footer,
  size = 'sm',
  padded = true,
  fullscreen = false,
}: {
  title: string;
  /** 标题下的第二行（类型 / 大小 / 时间）：和标题一起构成弹窗的信息头 */
  subtitle?: ReactNode;
  /** 标题左侧的类型图块（产物预览用），不传就是纯文字标题 */
  leading?: ReactNode;
  /** 标题栏右侧、关闭键左边的额外操作（预览的「全窗口」开关就放这儿） */
  actions?: ReactNode;
  onClose: () => void;
  /**
   * 接管 Esc。传了就不再直接关闭，由调用方决定——比如预览想「全窗口时先退回半窗口，
   * 再按一次才关」。要关就在里面调 onClose。
   */
  onEscape?: () => void;
  children: ReactNode;
  footer?: ReactNode;
  /**
   * sm：确认类小弹窗；md：带说明/示例的引导类弹窗（太窄会把每行都挤断）；
   * lg：文档预览这类需要横向空间的内容；
   * preview：产物预览专用——大窗（最高 1200px 宽、接近整屏高），图片 / 视频 / 文档都能看全；
   * reader：左目录 + 右正文的阅读器（技能 / 插件详情），左栏要占掉两百多像素，
   *   正文才不会被挤成一列窄字。
   */
  size?: 'sm' | 'md' | 'lg' | 'xl' | 'reader' | 'preview';
  /** 正文是否套用默认内边距。预览类内容自己排布留白时传 false */
  padded?: boolean;
  /**
   * 铺满整个窗口（预览的「全窗口」）：去圆角、去外边距、高度吃掉整屏，
   * 只让出桌面端窗口按钮那一条（--titlebar-h）。正文自己负责滚动。
   */
  fullscreen?: boolean;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeTimer = useRef<number | null>(null);
  const closingRef = useRef(false);
  const [closing, setClosing] = useState(false);

  /** 遮罩 / Esc / 右上角关闭都走这里：先播 140ms 退场，再让父组件卸载。 */
  const requestClose = () => {
    if (closingRef.current) return;
    closingRef.current = true;
    setClosing(true);
    closeTimer.current = window.setTimeout(onClose, 140);
  };

  useEffect(
    () => () => {
      if (closeTimer.current !== null) window.clearTimeout(closeTimer.current);
    },
    [],
  );

  const onFooterClickCapture = (event: React.MouseEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement | null;
    if (!target?.closest('[data-modal-close]')) return;
    // 页脚里的「关闭/取消」也走退场动画，避免只有右上角 X 有过渡。
    event.preventDefault();
    event.stopPropagation();
    requestClose();
  };

  // 注意：这里监听的是 window 原生事件，必须用 DOM 的 KeyboardEvent，
  // 不能用 React 的合成事件类型（两者结构不兼容）。
  const onKeyDown = (event: globalThis.KeyboardEvent) => {
    if (event.key === 'Escape') {
      if (onEscape) onEscape();
      else requestClose();
      return;
    }
    // 焦点陷阱：Tab 走到头就绕回弹窗内第一个元素，焦点不会跑到背后的页面上
    if (event.key !== 'Tab') return;
    const nodes = dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE);
    if (!nodes || nodes.length === 0) return;
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    // noUncheckedIndexedAccess：查不到节点就当作没有可聚焦元素
    if (!first || !last) return;
    const active = document.activeElement;
    if (event.shiftKey && (active === first || active === dialogRef.current)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  };
  useEffect(() => {
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- onKeyDown 每次渲染重建，依赖这两个回调即可
  }, [onClose, onEscape]);

  // 打开时把焦点搬进弹窗容器（不是第一个按钮：多数弹窗第一个可聚焦元素是「关闭」，
  // 焦点落那儿既念不出标题、回车还容易误关）。
  useEffect(() => {
    const restoreOverlay = noteOverlayOpen();
    const previous = document.activeElement as HTMLElement | null;
    // 按「怎么打开的」判断要不要还焦点，而不是「怎么关的」：
    // 鼠标点开、Esc 关掉很常见，但那次还原出来的 focus() 已经脱离用户手势，
    // 浏览器一律判成 :focus-visible——按钮上留一圈焦点环、依赖 focus-visible 的
    // 悬浮条也一直挂着，「窗口关了、框和按钮还在」就是这么来的。
    // 只有键盘打开的（回车/空格进弹窗），关闭时才把焦点还回去，这是无障碍该有的。
    const restoreFocus = lastInputWasKeyboard;
    dialogRef.current?.focus();
    return () => {
      restoreOverlay();
      if (!restoreFocus) return;
      previous?.focus?.({ preventScroll: true });
    };
  }, []);

  // 挂到 body 上（portal）：工作台整页套了一层 transform: scale() 的设计画布，
  // 弹窗如果还渲染在画布里面，position:fixed 会以画布为参照系再被放大一遍，
  // 100dvh 又按真实视口算——结果弹窗比窗口还高、标题栏的 × 被顶到屏幕外面点不到
  // （2026-12-20 用户反馈「预览窗口太大、打开后关不上」）。portal 出去后
  // inset-0 / dvh / 标题栏留白全都按真实视口生效，工作台里的弹窗、别的页面的弹窗走同一套。
  return createPortal(
    /* 独立窗口里窗口按钮浮在最上面一条：弹窗容器让出这条高度，
       否则弹窗标题行会压到 — □ ✕ 底下（遮罩不需要让，background 仍铺满整屏） */
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center ${
        fullscreen ? 'p-0' : 'p-4'
      }`}
      data-closing={closing ? 'true' : undefined}
      style={{
        paddingTop: fullscreen ? 'var(--titlebar-h, 0px)' : 'calc(var(--titlebar-h, 0px) + 1rem)',
      }}
    >
      <button
        type="button"
        aria-label="关闭弹窗"
        className="modal-backdrop absolute inset-0 cursor-default bg-[#101828]/35 backdrop-blur-[1px]"
        onClick={requestClose}
      />
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        data-fullscreen={fullscreen ? 'true' : undefined}
        className={`modal-panel rise-in relative flex w-full flex-col bg-surface ${
          fullscreen
            ? 'h-full max-h-none max-w-none rounded-none border-0'
            : `rounded-card border border-line shadow-pop ${
                size === 'preview'
                  ? // 预览窗是「放大的卡片」，不是第二个全屏：
                    // R71d 用户反馈：预览窗太扁太长（980px 宽、高度封顶 46rem），16:9 的 PPT 一页都露不全。
                    // 收窄到 820px、纵向几乎占满（上下各只留约 1.25rem 遮罩），整页幻灯片能一屏看全；
                    // 真要铺满细节仍可点标题栏的「全窗口查看」。
                    'h-[min(calc(100dvh-var(--titlebar-h,0px)-2.5rem),56rem)] max-h-none max-w-[min(92vw,820px)]'
                  : `max-h-[calc(100dvh-2rem)] ${
                      /*
                        宽档也给固定像素：文档预览要在弹窗里留出「桌面上一张纸」的关系，
                        max-w-[54rem] 被 90% 基准压到 778px 后，720px 的纸只剩 7px 边，桌面的感觉就没了。
                      */
                      size === 'reader'
                        ? 'max-w-[900px]'
                        : size === 'xl'
                          ? 'max-w-[720px]'
                          : size === 'lg'
                            ? 'max-w-[900px]'
                            : size === 'md'
                              ? 'max-w-[520px]'
                              : 'max-w-[380px]'
                    }`
              }`
        }`}
      >
        <div
          className={`flex items-start gap-2.5 border-b border-line ${
            fullscreen ? 'px-4 py-1' : 'px-5 py-3'
          }`}
        >
          {leading ? <div className="mt-0.5 shrink-0">{leading}</div> : null}
          <div className="min-w-0 flex-1">
            {/*
              标题写 15px 而不是 text-regular：Tailwind 字号走 rem，默认 90% 基准下
              regular 只有 11.7px，弹窗标题比正文还小，层级是反的。
              这里按「标题 15 > 界面正文 13 > 副信息 12」给固定像素，不随界面缩放漂移。
              全窗口时压到 14px：省下的高度还给正文。
            */}
            <h2
              className={`truncate font-semibold text-ink ${
                fullscreen
                  ? 'text-[calc(14px*var(--font-scale))]'
                  : 'text-[calc(15px*var(--font-scale))]'
              }`}
              title={title}
            >
              {title}
            </h2>
            {/* 全窗口只留标题：副标题在三行里各占一行，正文却没多高，
                这里让位给内容；信息仍在普通弹窗里可见。 */}
            {subtitle && !fullscreen ? (
              <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-[calc(12px*var(--font-scale))] text-muted">
                {subtitle}
              </div>
            ) : null}
          </div>
          <div className="-mr-1 -mt-0.5 ml-auto flex shrink-0 items-start gap-1">
            {actions}
            <IconButton label="关闭" className="h-7 w-7" onClick={requestClose}>
              <IconX size={14} />
            </IconButton>
          </div>
        </div>
        {/* 内容可能比窗口高（引导类弹窗），正文自己滚，标题与底部按钮始终可见。
            全窗口时不再套一层滚动：内容区（纸 / iframe）自己滚，两层滚动会互相抢滚轮。 */}
        <div
          className={`min-h-0 flex-1 ${
            fullscreen ? 'overflow-hidden' : 'overflow-y-auto'
          } ${padded && !fullscreen ? 'max-h-[calc(100dvh-9rem)] px-5 py-4' : ''}`}
        >
          {children}
        </div>
        {footer ? (
          <div
            className={`flex flex-wrap items-center justify-end gap-2 border-t border-line ${
              fullscreen ? 'px-4 py-1' : 'px-5 py-3'
            }`}
            onClickCapture={onFooterClickCapture}
          >
            {footer}
          </div>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}

/* ------------------------------------------------------------------ */
/* IconButton                                                          */
/* ------------------------------------------------------------------ */

export function IconButton({
  label,
  className = '',
  wrapperClassName = '',
  children,
  tone = 'default',
  tip = true,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  label: string;
  /**
   * 危险动作（删除 / 移除）用 `danger`：图标常驻红色、hover 走危险底色。
   * 不能靠外部 className 传 `text-danger` —— 它和基类的 `text-muted` 同权重，
   * 谁生效只看 Tailwind 产出顺序（实测被 muted 盖掉，红色的确认键看着像普通灰图标）。
   */
  tone?: 'default' | 'danger';
  /** 是否带 hover 气泡。菜单打开时传 false：气泡会压在刚展开的菜单上，看着像两条提示打架。 */
  tip?: boolean;
  /**
   * 带气泡时按钮外面会多一层 span（气泡锚点），`ml-auto` 这类**布局**类必须传给它，
   * 传在 className 上只会作用到 span 内部的按钮，推不开外层——弹窗关闭键就一直贴在标题后面。
   */
  wrapperClassName?: string;
}) {
  const toneClass =
    tone === 'danger'
      ? 'text-danger hover:bg-danger-soft hover:text-danger'
      : 'text-muted hover:bg-surface-hover hover:text-ink';
  const button = (
    <button
      type="button"
      aria-label={label}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-control transition-colors disabled:opacity-40 ${toneClass} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
  // 统一 hover 提示：所有图标按钮自带浮层气泡 tooltip（label 即提示文案）
  if (!tip) return button;
  return (
    <Tooltip label={label} side="top" className={`inline-flex shrink-0 ${wrapperClassName}`}>
      {button}
    </Tooltip>
  );
}
