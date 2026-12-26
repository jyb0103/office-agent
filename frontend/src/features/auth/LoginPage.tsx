import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { errorMessage } from '../../shared/lib/api';
import {
  DEFAULT_PASSWORD_MIN_LENGTH,
  DEFAULT_USERNAME_MIN_LENGTH,
  USERNAME_MAX_LENGTH,
  validatePasswordLocal,
  validateUsernameLocal,
} from './api';
import { useAuth } from './auth-context';
import { SparkleGlyph } from './BrandGlyph';
import { HumanCheck, LoginSteps } from './HumanCheck';
import './login.css';

type Mode = 'login' | 'setup' | 'reset';
type LoginStep = 'form' | 'human';

/**
 * 登录页：一屏居中的表单，只放登录信息本身。
 *
 * 产品能力介绍已经搬到独立的展示页（features/landing），这里不再承载背景演示、
 * 轮播和收起/揭示交互，只剩「跳转之后」的落点：账号、密码、提交、模式切换与必要反馈。
 * 视觉与展示页（frontend/public/welcome.html）同一套浅色渐变语言：极光光斑、网格、
 * 毛玻璃卡片与 135° 渐变主按钮；顶栏只留 Logo 与「返回展示页」。
 * 安全约定沿用后端：这里所有校验与强度提示都只是即时反馈，
 * 真正的判定、会话签发与撤销全部由服务端完成；密码不落到任何本地存储。
 * 「忘记密码」直接在这台电脑上填新账号与新密码完成重置，不需要恢复码、
 * 邮箱或手机验证码；后端会再确认请求来自本机、强制 HTTPS 并撤销全部会话。
 */
export function LoginPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<Mode>('login');
  const [step, setStep] = useState<LoginStep>('form');
  const [humanRound, setHumanRound] = useState(0);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [visible, setVisible] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  /** 错误归属字段：本地账号/密码校验把错误态挂到对应输入框（aria-invalid / aria-describedby），
   *  后端/网络等整表错误保持为 null 只走 role="alert"。 */
  const [errorField, setErrorField] = useState<'username' | 'password' | null>(null);
  const [errorKey, setErrorKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  const hasAccount = !auth.loading && !auth.bootstrapAvailable;
  // 最小长度策略由后端 /auth/me 下发（Settings.auth_*_min_length），
  // 旧测试桩/旧响应缺字段时回落到默认 12 / 3，避免提示与校验写死在后端调策略后失真。
  const passwordMinLength = auth.passwordMinLength ?? DEFAULT_PASSWORD_MIN_LENGTH;
  const usernameMinLength = auth.usernameMinLength ?? DEFAULT_USERNAME_MIN_LENGTH;

  useEffect(() => {
    if (!auth.loading && auth.bootstrapAvailable && !auth.authenticated) setMode('setup');
    // 账号已存在时不允许停在「创建管理员」态，避免撞上「不能重复创建」。
    if (hasAccount && mode === 'setup') setMode('login');
  }, [auth.loading, auth.bootstrapAvailable, auth.authenticated, hasAccount, mode]);

  useEffect(() => {
    if (mode !== 'login' && step !== 'form') setStep('form');
  }, [mode, step]);

  useEffect(() => {
    if (!auth.loading && auth.authRequired && auth.authenticated) {
      navigate('/', { replace: true });
    }
  }, [auth.loading, auth.authRequired, auth.authenticated, navigate]);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 10);
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  // 已登录或还在查登录态时不要先把登录表单闪出来：以前会先渲染表单再 navigate，
  // 用户看到的是「明明登录了还让我再登一次」。这里直接在守卫态等待跳转。
  if (auth.loading) {
    return (
      <div className="route-frame grid place-items-center text-sm text-muted">正在检查登录态…</div>
    );
  }
  if (auth.authRequired && auth.authenticated) {
    return (
      <div className="route-frame grid place-items-center text-sm text-muted">
        已登录，正在进入工作台…
      </div>
    );
  }

  const clearError = () => {
    setError('');
    setErrorField(null);
  };

  const fail = (message: string, field: 'username' | 'password' | null = null) => {
    setNotice('');
    setError(message);
    setErrorField(field);
    setErrorKey((value) => value + 1);
  };

  const switchMode = (next: Mode) => {
    setMode(next);
    setStep('form');
    clearError();
    setNotice('');
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    clearError();
    setNotice('');
    const nameError = validateUsernameLocal(username, usernameMinLength);
    if (nameError) {
      fail(nameError, 'username');
      return;
    }
    const passwordError = validatePasswordLocal(password, passwordMinLength);
    if (passwordError) {
      fail(passwordError, 'password');
      return;
    }
    if (mode === 'login') {
      // 账号密码格式先过本地校验，点击登录后进入人机测验；测验通过才真正提交登录。
      setHumanRound((value) => value + 1);
      setStep('human');
      return;
    }
    setBusy(true);
    const name = username.trim().toLowerCase();
    try {
      if (mode === 'setup') {
        await auth.signUp(name, password, displayName);
        setPassword('');
        navigate('/', { replace: true });
      } else {
        await auth.resetAccount(name, password);
        setPassword('');
        switchMode('login');
        setNotice('账号与密码已重置，请用新账号密码登录；原有会话已全部失效。');
      }
    } catch (cause) {
      // 不回显密码；只显示后端给人看的错误文本。
      const message = errorMessage(cause);
      if (mode === 'setup' && message.includes('已存在')) {
        switchMode('login');
        fail('账号已存在，请直接登录；忘记密码可点「忘记密码？」直接重置。');
      } else {
        fail(message);
      }
    } finally {
      setBusy(false);
    }
  };

  const completeLogin = async () => {
    setBusy(true);
    clearError();
    setNotice('');
    const name = username.trim().toLowerCase();
    try {
      await auth.signIn(name, password);
      setPassword('');
      navigate('/', { replace: true });
    } catch (cause) {
      // 人机测验已过，失败说明账号密码或网络有问题：退回登录表单保留输入，方便修改重试。
      setStep('form');
      fail(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  };

  const backToForm = () => {
    setStep('form');
    clearError();
    setNotice('');
  };

  const trackCapsLock = (event: KeyboardEvent<HTMLInputElement>) => {
    setCapsLock(Boolean(event.getModifierState?.('CapsLock')));
  };

  const titles: Record<Mode, { title: { lead: string; accent: string }; action: string }> = {
    login: { title: { lead: '登录', accent: '工作台' }, action: '登录工作台' },
    setup: { title: { lead: '创建', accent: '管理员账号' }, action: '创建并登录' },
    reset: { title: { lead: '重置', accent: '账号与密码' }, action: '重置并重新登录' },
  };
  const subtitles: Record<Mode, string> = {
    // R133：登录标题已说明一切，不再放“欢迎回来…”的重复副标题
    login: '',
    setup: '第一次使用，先创建一个只属于这台电脑的管理员账号。',
    reset: '忘记密码时直接在这台电脑上重置，原有会话会全部失效。',
  };
  const copy = titles[mode];

  return (
    <main className="oa-login">
      <div className="oa-login-bg" aria-hidden="true">
        <div className="oa-login-grid" />
        <div className="oa-login-aurora oa-login-aurora-a" />
        <div className="oa-login-aurora oa-login-aurora-b" />
        <div className="oa-login-aurora oa-login-aurora-c" />
        <svg className="oa-login-ring" viewBox="0 0 900 900">
          <circle cx="450" cy="450" r="430" />
        </svg>
      </div>

      <header className={`oa-login-top${scrolled ? ' is-scrolled' : ''}`}>
        <div className="oa-login-top-inner">
          <a className="oa-login-logo" href="/welcome" aria-label="Office Agent 展示页">
            <span className="oa-login-logo-mark" aria-hidden="true">
              <SparkleGlyph />
            </span>
            <span>Office Agent</span>
          </a>
          <div className="oa-login-top-actions">
            <a className="oa-login-back" href="/welcome">
              <i aria-hidden="true">←</i> 返回展示页
            </a>
          </div>
        </div>
      </header>

      <section
        className="oa-login-panel"
        aria-label={mode === 'login' && step === 'human' ? '人机测验面板' : '登录面板'}
      >
        <div className="oa-login-halo" aria-hidden="true" />
        {mode === 'login' && step === 'human' ? (
          <HumanCheck
            key={humanRound}
            username={username.trim().toLowerCase()}
            busy={busy}
            onPass={() => void completeLogin()}
            onBack={backToForm}
          />
        ) : (
        <form
          className="oa-login-card oa-login-swap"
          onSubmit={(event) => void submit(event)}
          autoComplete="off"
          noValidate
        >
          {mode === 'login' && <LoginSteps active={1} />}
          <div className="oa-login-head">
            <span className="oa-login-mark" aria-hidden="true">
              <SparkleGlyph />
            </span>
            {/* R133：去掉与页脚重复的 eyebrow 与登录重复副标题，只留有信息量的标题 */}
            <h1>
              {copy.title.lead}
              <span className="oa-login-title-grad">{copy.title.accent}</span>
            </h1>
            {subtitles[mode] ? <p className="oa-login-sub">{subtitles[mode]}</p> : null}
          </div>

          <div className="oa-login-body">
            <label className="oa-login-field">
              <span className="oa-login-label">{mode === 'login' ? '账号' : '新账号'}</span>
              <span className="oa-login-input-wrap">
                <input
                  type="text"
                  name="username"
                  autoComplete="off"
                  autoCapitalize="off"
                  spellCheck={false}
                  placeholder={`${usernameMinLength}–${USERNAME_MAX_LENGTH} 位字母、数字、点、_ 或 -`}
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  aria-invalid={errorField === 'username'}
                  aria-describedby={errorField === 'username' ? 'oa-login-error' : undefined}
                  disabled={busy}
                />
              </span>
            </label>

            {mode === 'setup' && (
              <label className="oa-login-field">
                <span className="oa-login-label">
                  显示名称 <em className="oa-login-opt">可选</em>
                </span>
                <span className="oa-login-input-wrap">
                  <input
                    type="text"
                    name="displayName"
                    autoComplete="nickname"
                    placeholder="留空则使用账号名"
                    value={displayName}
                    onChange={(event) => setDisplayName(event.target.value)}
                    disabled={busy}
                  />
                </span>
              </label>
            )}

            <label className="oa-login-field">
              <span className="oa-login-label">{mode === 'login' ? '密码' : '新密码'}</span>
              <span className="oa-login-input-wrap has-eye">
                {/* 本机管理员账号密码只在本机校验，不交给浏览器密码库：
                    用 text + CSS 掩码代替 type="password"，Edge/Chrome 不会再把这里
                    识别成可保存的登录表单（之前每次登录后都会弹「保存 browser 登录记录」）。 */}
                <input
                  type="text"
                  name="password"
                  className={visible ? undefined : 'oa-login-secret'}
                  autoComplete="off"
                  autoCapitalize="off"
                  autoCorrect="off"
                  spellCheck={false}
                  data-lpignore="true"
                  placeholder={`至少 ${passwordMinLength} 位，至少两类字符`}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  aria-invalid={errorField === 'password'}
                  aria-describedby={errorField === 'password' ? 'oa-login-error' : undefined}
                  onKeyUp={trackCapsLock}
                  onKeyDown={trackCapsLock}
                  disabled={busy}
                />
                <button
                  type="button"
                  className="oa-login-eye"
                  onClick={() => setVisible((value) => !value)}
                  aria-label={visible ? '隐藏密码' : '显示密码'}
                >
                  {visible ? '隐藏' : '显示'}
                </button>
              </span>
            </label>

            {capsLock && (
              <p className="oa-login-hint" role="status">
                大写锁定已开启
              </p>
            )}

            {notice && (
              <p className="oa-login-notice" role="status">
                {notice}
              </p>
            )}

            {error && (
              <p className="oa-login-error" id="oa-login-error" role="alert" key={errorKey}>
                {error}
              </p>
            )}

            <button className="oa-login-submit" type="submit" disabled={busy}>
              <span>{busy ? '请稍候…' : copy.action}</span>
              <i aria-hidden="true">→</i>
            </button>

            <div className="oa-login-links">
              {mode === 'login' && hasAccount && (
                <button
                  className="oa-login-switch"
                  type="button"
                  onClick={() => switchMode('reset')}
                  disabled={busy}
                >
                  忘记密码？直接重置账号
                </button>
              )}
              {mode !== 'login' && (
                <button
                  className="oa-login-switch"
                  type="button"
                  onClick={() => switchMode('login')}
                  disabled={busy}
                >
                  返回登录
                </button>
              )}
              {/* 账号已存在时不再提供创建入口，避免撞上「不能重复创建」。 */}
              {mode === 'login' && auth.bootstrapAvailable && (
                <button
                  className="oa-login-switch"
                  type="button"
                  onClick={() => switchMode('setup')}
                  disabled={busy}
                >
                  首次使用？创建管理员账号
                </button>
              )}
            </div>
          </div>
        </form>
        )}
      </section>

      <div className="oa-login-trust">
        <i aria-hidden="true" />
        只在这台电脑上运行 · 账号与文件不会离开本机
      </div>
      <p className="oa-login-foot">© 2026 Office Agent · 本机工作台</p>
    </main>
  );
}