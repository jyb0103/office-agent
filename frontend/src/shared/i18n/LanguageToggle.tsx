import { setLang, useLang } from './runtime';

/**
 * 中英切换的胶囊按钮（展示页 welcome.html 里有一枚同款样式的原生版本）。
 * 放在登录页顶栏与工作台顶栏；语言写进 localStorage 的 `oa-lang`，三个入口共享。
 */
export function LanguageToggle({ className = '' }: { className?: string }) {
  const lang = useLang();
  const item = (active: boolean) =>
    `inline-flex h-6 min-w-[26px] items-center justify-center rounded-full px-1.5 text-[11px] font-semibold leading-none transition-colors ${
      active ? 'bg-ink text-surface shadow-sm' : 'text-muted hover:text-ink'
    }`;
  return (
    <div
      className={`inline-flex h-7 shrink-0 items-center gap-0.5 rounded-full border border-line bg-surface p-0.5 ${className}`}
      role="group"
      aria-label={lang === 'zh' ? '切换界面语言' : 'Switch interface language'}
      data-no-i18n
    >
      <button
        type="button"
        aria-label="中文"
        aria-pressed={lang === 'zh'}
        title="中文"
        className={item(lang === 'zh')}
        onClick={() => setLang('zh')}
      >
        中
      </button>
      <button
        type="button"
        aria-label="English"
        aria-pressed={lang === 'en'}
        title="English"
        className={item(lang === 'en')}
        onClick={() => setLang('en')}
      >
        EN
      </button>
    </div>
  );
}