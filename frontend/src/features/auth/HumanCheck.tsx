import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react';
import { SparkleGlyph } from './BrandGlyph';

const THUMB_SIZE = 54;
/** 落点允许误差（0–100 百分比刻度）：够宽松让手拖一次过，又不至于随便一放就中。 */
const TOLERANCE = 4.5;

function nextTarget(): number {
  return Math.round((58 + Math.random() * 20) * 10) / 10;
}

/** 登录两步进度条：账号密码 → 人机测验。 */
export function LoginSteps({ active }: { active: 1 | 2 }) {
  return (
    <ol className="oa-login-steps" aria-label="登录进度">
      <li className={`oa-login-step${active > 1 ? ' is-done' : active === 1 ? ' is-active' : ''}`}>
        <i aria-hidden="true">{active > 1 ? '✓' : '1'}</i>
        账号密码
      </li>
      <span className="oa-login-step-line" aria-hidden="true" />
      <li className={`oa-login-step${active === 2 ? ' is-active' : ''}`} aria-current={active === 2 ? 'step' : undefined}>
        <i aria-hidden="true">2</i>
        人机测验
      </li>
    </ol>
  );
}

export interface HumanCheckProps {
  username: string;
  busy: boolean;
  /** 测验通过后由父组件执行真正的登录。 */
  onPass: () => void;
  onBack: () => void;
}

type Status = 'idle' | 'error' | 'passed';

/**
 * 人机测验：拖动星标方块，让它落进虚线卡槽。
 *
 * 用原生 range 承载拖动，鼠标、触屏、键盘方向键都可用；视觉上把 thumb 做成
 * 一块带双星徽标的拼图块。对准后松开自动通过，没对准则回落重来；「换一题」会
 * 重新随机卡槽位置，避免背固定位置。
 */
export function HumanCheck({ username, busy, onPass, onBack }: HumanCheckProps) {
  const [target, setTarget] = useState<number>(nextTarget);
  const [pos, setPos] = useState(0);
  const [status, setStatus] = useState<Status>('idle');
  const [trackWidth, setTrackWidth] = useState(0);

  const trackRef = useRef<HTMLDivElement | null>(null);
  const posRef = useRef(0);
  const statusRef = useRef<Status>('idle');
  const passTimer = useRef<number | null>(null);
  const resetTimer = useRef<number | null>(null);

  const clearTimers = useCallback(() => {
    if (passTimer.current !== null) {
      window.clearTimeout(passTimer.current);
      passTimer.current = null;
    }
    if (resetTimer.current !== null) {
      window.clearTimeout(resetTimer.current);
      resetTimer.current = null;
    }
  }, []);

  useEffect(() => clearTimers, [clearTimers]);

  useEffect(() => {
    const node = trackRef.current;
    if (!node) return undefined;
    const measure = () => setTrackWidth(node.clientWidth);
    measure();
    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(measure);
      observer.observe(node);
      return () => observer.disconnect();
    }
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);

  const applyStatus = useCallback((next: Status) => {
    statusRef.current = next;
    setStatus(next);
  }, []);

  const resetChallenge = useCallback(() => {
    clearTimers();
    posRef.current = 0;
    setPos(0);
    setTarget(nextTarget());
    applyStatus('idle');
  }, [applyStatus, clearTimers]);

  const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
    if (statusRef.current !== 'idle' || busy) return;
    const value = Number(event.target.value);
    posRef.current = value;
    setPos(value);
  };

  const handleRelease = () => {
    if (statusRef.current !== 'idle' || busy) return;
    const value = posRef.current;
    if (Math.abs(value - target) <= TOLERANCE) {
      posRef.current = target;
      setPos(target);
      applyStatus('passed');
      passTimer.current = window.setTimeout(() => {
        passTimer.current = null;
        onPass();
      }, 520);
      return;
    }
    applyStatus('error');
    resetTimer.current = window.setTimeout(() => {
      resetTimer.current = null;
      posRef.current = 0;
      setPos(0);
      applyStatus('idle');
    }, 560);
  };

  const travel = Math.max(0, trackWidth - THUMB_SIZE);
  const slotLeft = (target / 100) * travel;
  const fillWidth = trackWidth > 0 ? (pos / 100) * travel : 0;
  const locked = status !== 'idle' || busy;

  return (
    <section className="oa-login-card oa-login-swap oa-human-card" aria-labelledby="oa-human-title">
      <LoginSteps active={2} />
      <div className="oa-login-head">
        <span className="oa-login-mark" aria-hidden="true">
          <SparkleGlyph />
        </span>
        <p className="oa-login-eyebrow">Office Agent · 安全验证</p>
        <h1 id="oa-human-title">
          人机<span className="oa-login-title-grad">测验</span>
        </h1>
        <p className="oa-login-sub">
          欢迎，{username}。拖动下面的星标方块，让它正好落进虚线卡槽，松开即可完成验证。
        </p>
      </div>

      <div className="oa-login-body">
        <div
          className={`oa-human-box${status === 'passed' ? ' is-passed' : ''}${status === 'error' ? ' is-error' : ''}`}
        >
          <div className="oa-human-box-head">
            <span className="oa-human-title">
              <i aria-hidden="true" />
              {status === 'passed' ? '验证通过' : status === 'error' ? '没有对准卡槽' : '拼合测验'}
            </span>
            <span className="oa-human-badge">拖动对准</span>
          </div>

          <div className="oa-human-track" ref={trackRef}>
            <span className="oa-human-rail" aria-hidden="true" />
            <span
              className="oa-human-fill"
              aria-hidden="true"
              style={{ width: `${fillWidth}px` }}
            />
            {trackWidth > 0 && (
              <span
                className="oa-human-slot"
                aria-hidden="true"
                style={{ left: `${slotLeft}px` }}
              >
                <SparkleGlyph />
              </span>
            )}
            <input
              className="oa-human-range"
              type="range"
              min={0}
              max={100}
              step={0.5}
              value={pos}
              onChange={handleChange}
              onPointerUp={handleRelease}
              onMouseUp={handleRelease}
              onTouchEnd={handleRelease}
              onKeyUp={handleRelease}
              disabled={locked}
              aria-label="人机测验滑块：拖动星标方块到虚线卡槽"
              aria-valuetext={status === 'passed' ? '已对准卡槽' : `当前位置 ${Math.round(pos)}%`}
            />
          </div>

          <div className="oa-human-foot">
            <span
              className={`oa-human-tip${status === 'error' ? ' is-error' : status === 'passed' ? ' is-passed' : ''}`}
              role={status === 'error' ? 'alert' : 'status'}
            >
              {status === 'passed'
                ? '验证通过，正在进入工作台…'
                : status === 'error'
                  ? '还差一点，松手位置没有对准，再试一次。'
                  : busy
                    ? '正在登录…'
                    : '按住方块左右拖动，对准后松手'}
            </span>
            <button
              type="button"
              className="oa-human-retry"
              onClick={resetChallenge}
              disabled={status === 'passed' || busy}
            >
              换一题
            </button>
          </div>
        </div>

        <button
          type="button"
          className="oa-human-back"
          onClick={onBack}
          disabled={status === 'passed' || busy}
        >
          <i aria-hidden="true">←</i> 返回上一步
        </button>
      </div>
    </section>
  );
}