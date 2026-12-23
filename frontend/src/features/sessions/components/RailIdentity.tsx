/**
 * 左栏底部身份卡 + 向上展开的个人菜单。
 *
 * 资料来自 `/api/v1/account/me`（显示名 / 头像首字 / 工作区 / 版本），不再写死常量；
 * 名字点一下就能改，落库到 `/api/v1/account/profile`。
 *
 * 菜单只留「真的会去别处」或「真的会有动作」的项：
 * - 用量与额度 / 设置 / 意见反馈 → 跳页（意见反馈在设置页里，不重复做一个卡片）
 * - 外观 → 就地切深浅，不再跳设置页（原来和「设置」指向同一个地方，属于重复）
 * - 检查更新 → 比一次 dist 构建号；有新版右下角会出现「刷新」提示
 * - 退出登录 → 调后端接口；本机工作区没有登录态时后端会说明，不制造假状态
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { probeDistFreshness } from '../../../shared/lib/dist-freshness';
import { ApiError } from '../../../shared/lib/api';
import { toggleTheme, useTheme } from '../../../shared/lib/theme';
import { FloatingMenu } from '../../../shared/ui/FloatingMenu';
import {
  IconBell,
  IconChevronRight,
  IconChevronUp,
  IconGauge,
  IconInfo,
  IconMonitor,
  IconPencil,
  IconPower,
  IconRefresh,
  IconSettings,
  IconSun,
} from '../../../shared/ui/Icons';
import { useToast } from '../../../shared/ui/toast-context';
import { accountApi } from '../api/account';
import type { AccountProfile } from '../api/account';

/** 后端没起来时的兜底：界面不至于空一块，也不会因为一次失败就报错。 */
const FALLBACK_USER: AccountProfile = {
  displayName: '敬一博',
  initial: '敬',
  workspace: '本地工作区',
  plan: '本地体验版',
  /** 后端没起来时不知道版本，宁可空着也不写死一个数字——写死的那个迟早和 /health 对不上 */
  version: '',
  authMode: 'local',
  signedIn: true,
  editable: true,
  nameMaxChars: 24,
};

export interface RailIdentityProps {
  /** 侧栏收起时只留头像，仍能打开同一份菜单 */
  compact?: boolean;
  /** 当前会话总数：放进「用量与额度」的右侧说明，不再单独占一张卡 */
  total?: number;
}

function Avatar({ size = 32, initial }: { size?: number; initial: string }) {
  return (
    <span
      /* cursor-default：整张身份卡是一枚按钮，但头像不该跟着变成「手」——
         那会让人以为点头像能换头像。点它仍然会打开菜单，只是光标不骗人。 */
      className="relative grid shrink-0 cursor-default select-none place-items-center rounded-full text-white shadow-card"
      style={{
        width: size,
        height: size,
        background:
          'linear-gradient(135deg, var(--color-brand-solid), var(--color-brand-grad-end))',
      }}
      aria-hidden
      data-no-i18n
    >
      <span
        className="font-semibold leading-none"
        style={{ fontSize: Math.max(11, Math.round(size * 0.36)) }}
      >
        {initial}
      </span>
      <span
        className="absolute -right-0.5 -bottom-0.5 rounded-full border-2 border-surface bg-ok"
        style={{ width: Math.max(8, Math.round(size * 0.26)), height: Math.max(8, Math.round(size * 0.26)) }}
      />
    </span>
  );
}

function MenuRow({
  icon: Icon,
  label,
  meta,
  onClick,
  danger = false,
}: {
  icon: typeof IconSettings;
  label: string;
  meta?: string;
  onClick: () => void;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      onClick={onClick}
      className={`group flex h-[34px] w-full items-center gap-2 rounded-control px-2 text-left transition-colors ${
        danger ? 'text-danger hover:bg-danger-soft' : 'text-ink-soft hover:bg-surface-hover hover:text-ink'
      }`}
    >
      <Icon size={15} className="shrink-0" />
      <span className="min-w-0 flex-1 truncate text-mini font-medium">{label}</span>
      {meta ? <span className="shrink-0 text-caption text-faint">{meta}</span> : null}
      <IconChevronRight
        size={11}
        className="shrink-0 text-faint transition-transform duration-150 group-hover:translate-x-0.5"
      />
    </button>
  );
}

export function RailIdentity({ compact = false, total = 0 }: RailIdentityProps) {
  const [open, setOpen] = useState(false);
  const [profile, setProfile] = useState<AccountProfile>(FALLBACK_USER);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [saving, setSaving] = useState(false);
  const anchorRef = useRef<HTMLButtonElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const theme = useTheme();
  const toast = useToast();
  const avatarInitial = profile.initial;

  // 资料拉一次就够：改了名自己更新状态，不靠轮询
  useEffect(() => {
    let alive = true;
    accountApi
      .me()
      .then((response) => {
        if (alive) setProfile(response.data);
      })
      .catch(() => {
        // 后端没起来时保持兜底值：身份卡不该变成一块报错
      });
    return () => {
      alive = false;
    };
  }, []);

  const go = (to: string) => {
    closeMenu();
    navigate(to, { viewTransition: true });
  };

  const startEdit = () => {
    if (!profile.editable) return;
    setDraft(profile.displayName);
    setEditing(true);
  };

  /* 聚焦交给「编辑态真的挂上去之后」：原来在点击回调里 requestAnimationFrame 抢焦点，
     第一下点击时输入框往往还没挂载，focus/select 全落空——用户得点第二下才进得去，
     看起来就像「第一次点编辑，界面自己刷了一下」。 */
  useEffect(() => {
    if (!editing) return;
    inputRef.current?.focus();
    inputRef.current?.select();
  }, [editing]);

  const commitName = async () => {
    if (saving) return;
    const name = draft.trim();
    if (!name || name === profile.displayName) {
      setEditing(false);
      return;
    }
    if (name.length > profile.nameMaxChars) {
      toast.show(`名称最多 ${profile.nameMaxChars} 个字`, { tone: 'warn' });
      return;
    }
    setSaving(true);
    try {
      const response = await accountApi.rename(name);
      setProfile(response.data);
      setEditing(false);
      toast.show('名称已更新', { tone: 'ok' });
    } catch (error) {
      /* 失败也要收掉输入框：原来只弹 toast、editing 保持 true，输入框和那圈蓝边就
         一直留在菜单里，用户看到的是「编辑完了边框还在」。收起后名字还是原来的。 */
      setEditing(false);
      toast.show(error instanceof ApiError ? error.message : '改名失败，请稍后再试', {
        tone: 'danger',
      });
    } finally {
      setSaving(false);
    }
  };

  /**
   * 关菜单的统一入口：正在改名就先把名字交上去。
   *
   * 这轮修的 bug 就出在这：菜单一关，输入框整个被卸载，React 不会补发 blur，
   * `commitName` 永远等不到调用——用户输完名字顺手点一下别处（或再点一下头像），
   * 菜单关了、名字没变，看起来就是「改名改不了」。
   *
   * 用 ref 取最新的 editing/commit，`closeMenu` 本身保持稳定：
   * FloatingMenu 的「点击外部」「Esc」监听依赖 onClose，每次渲染换引用会反复重装监听。
   */
  const latest = useRef({ editing: false, commit: async () => {} });
  latest.current = { editing, commit: commitName };
  const closeMenu = useCallback(() => {
    if (latest.current.editing) void latest.current.commit();
    setOpen(false);
  }, []);

  /** manual=false 是定时巡检，不弹「已是最新」这类噪声。 */
  const checkUpdate = async (manual: boolean) => {
    if (manual) closeMenu();
    const info = await probeDistFreshness();
    if (!manual) return;
    if (!info) {
      toast.show('当前是开发态构建，没有可比对的 dist 版本', { tone: 'info' });
      return;
    }
    if (info.hasUpdate) {
      // 有新构建时不再弹 toast：右上角那条提示自带「刷新」按钮，两处一起说反而吵
      return;
    }
    toast.show(profile.version ? `已是最新构建 ${profile.version}` : '已是最新构建', {
      tone: 'ok',
    });
  };

  const signOut = async () => {
    closeMenu();
    try {
      const response = await accountApi.logout();
      toast.show(response.data.message || '已退出', { tone: 'info' });
      // 接了账号体系后后端会给 next（登录页地址）；本机模式为空，不跳
      if (response.data.next) navigate(response.data.next, { viewTransition: true });
    } catch {
      toast.show('退出失败：本机服务没有响应', { tone: 'danger' });
    }
  };

  const signOutAll = async () => {
    closeMenu();
    try {
      const response = await accountApi.logoutAll();
      toast.show(response.data.message || '已退出全部设备', { tone: 'info' });
      if (response.data.next) navigate(response.data.next, { viewTransition: true });
    } catch {
      toast.show('退出全部设备失败：本机服务没有响应', { tone: 'danger' });
    }
  };

  const menu = (
    <FloatingMenu
      open={open}
      onClose={closeMenu}
      anchorRef={anchorRef}
      align="start"
      width={292}
      label="个人信息与设置"
      className="p-2"
    >
      <div className="flex items-center gap-2 px-1 pb-2">
        <Avatar size={36} initial={avatarInitial} />
        <div className="min-w-0 flex-1">
          {editing ? (
            <input
              ref={inputRef}
              value={draft}
              maxLength={profile.nameMaxChars}
              aria-label="用户名称"
              readOnly={saving}
              onChange={(event) => setDraft(event.target.value)}
              onBlur={() => void commitName()}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  void commitName();
                } else if (event.key === 'Escape') {
                  event.preventDefault();
                  /* 只退出这一次改名，不把整个菜单一起关掉（FloatingMenu 在 document
                     上也监听了 Esc）。 */
                  event.stopPropagation();
                  setEditing(false);
                }
              }}
              className="h-[22px] w-full rounded-[6px] border border-brand-line bg-surface px-1 text-mini font-semibold text-ink outline-none focus:border-brand"
            />
          ) : (
            <button
              type="button"
              onClick={startEdit}
              aria-label="修改用户名称"
              title={profile.editable ? '点一下改名字' : undefined}
              /* h-[22px]：和编辑态输入框同高。菜单高度不因「进入编辑」变 3px，
                 浮层就不会跟着重新定位、整块往上一跳。 */
              className="group/name flex h-[22px] w-full items-center gap-1 text-left"
            >
              <span className="truncate text-mini font-semibold text-ink">
                {profile.displayName}
              </span>
              {profile.editable ? (
                <IconPencil
                  size={11}
                  className="shrink-0 text-faint opacity-0 transition-opacity group-hover/name:opacity-100"
                />
              ) : null}
            </button>
          )}
          <div className="mt-0.5 truncate text-caption text-faint">
            {profile.signedIn ? '已登录' : '未登录'} · {profile.workspace}
          </div>
        </div>
        <span className="rounded-chip bg-brand-soft px-1.5 py-0.5 text-[calc(10px*0.9*var(--font-scale))] font-medium text-brand-strong">
          {profile.plan}
        </span>
      </div>

      <div className="mt-0.5 border-t border-line/70 pt-1.5">
        <MenuRow
          icon={IconGauge}
          label="用量与额度"
          meta={total > 0 ? `${total} 个会话` : '本地统计'}
          onClick={() => go('/audit')}
        />
        <MenuRow icon={IconSettings} label="设置" meta="Ctrl+," onClick={() => go('/settings')} />
        <MenuRow
          icon={IconSun}
          label="外观"
          meta={theme === 'dark' ? '深色' : '浅色'}
          onClick={() => toggleTheme()}
        />
        <MenuRow icon={IconInfo} label="意见反馈" onClick={() => go('/settings')} />
        <MenuRow
          icon={IconRefresh}
          label="检查更新"
          meta={profile.version}
          onClick={() => void checkUpdate(true)}
        />
      </div>

      <div className="mt-1.5 border-t border-line/70 pt-1.5">
        <MenuRow icon={IconPower} label="退出登录" danger onClick={() => void signOut()} />
        <MenuRow
          icon={IconPower}
          label="退出全部设备"
          meta="全部下线"
          danger
          onClick={() => void signOutAll()}
        />
      </div>
    </FloatingMenu>
  );

  if (compact) {
    return (
      <div data-testid="rail-identity" className="relative mt-auto flex w-full justify-center pb-0.5">
        <button
          ref={anchorRef}
          type="button"
          aria-label="打开用户菜单"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => (open ? closeMenu() : setOpen(true))}
          className={`grid h-9 w-9 place-items-center rounded-control border transition-colors ${
            open
              ? 'border-brand-line bg-brand-soft'
              : 'border-transparent hover:border-line hover:bg-surface-hover'
          }`}
        >
          <Avatar size={27} initial={avatarInitial} />
        </button>
        {menu}
      </div>
    );
  }

  return (
    <div
      data-testid="rail-identity"
      className="wb-user-row relative shrink-0 bg-surface px-2 py-1.5 shadow-[inset_0_1px_0_var(--color-line)]"
    >
      <button
        ref={anchorRef}
        type="button"
        aria-label="打开用户菜单"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => (open ? closeMenu() : setOpen(true))}
        className={`wb-user-btn flex h-[52px] w-full items-center gap-2 rounded-control border px-2 text-left transition-colors ${
          /* 只描边、不铺底色：铺了 bg-brand-soft / surface-soft 之后，头像和名字周围
             会整片变色，看起来像头像自己在变。描边已足够说明「这里能点」。 */
          open ? 'border-brand-line' : 'border-transparent hover:border-line'
        }`}
      >
        <Avatar size={33.33} initial={avatarInitial} />
        <span className="min-w-0 flex-1">
          <span className="wb-user-name block truncate text-mini font-semibold leading-tight text-ink">
            {profile.displayName}
          </span>
          <span className="wb-user-sub mt-0.5 block truncate text-[calc(10px*0.9*var(--font-scale))] leading-tight text-faint">
            {profile.signedIn ? '已登录' : '未登录'} · {profile.workspace}
          </span>
        </span>
        <span className="wb-user-icons flex shrink-0 items-center gap-1.5 text-faint">
          <IconBell size={14} />
          <IconMonitor size={14} />
          <IconChevronUp
            size={12}
            className={`transition-transform duration-150 ${open ? 'rotate-180' : ''}`}
          />
        </span>
      </button>
      {menu}
    </div>
  );
}
