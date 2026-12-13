"""账号资料：本机工作区只有一个「用户」，名字等资料存在设置表里。

登录体系还没接（也还没有登录页），所以这里不做密码与令牌，只提供
「读资料 / 改名 / 退出」三个动作：

- `auth_mode="local"`：本机免登录，`signed_in` 恒 true；退出是安全的空操作，
  只回一句人话，不制造「已退出」的假状态（没有登录页，退出后用户就卡住了）。
- 将来接账号体系时把 `auth_mode` 改成 `account`、在 `sign_out()` 里清会话即可，
  **接口形状不用变**，前端也不需要重写。

资料存在设置表（key=`account.profile`），因此不新增表、不需要迁移；
`SettingsService.effective()` 只输出白名单字段，这条记录不会漏进设置页。
"""

from __future__ import annotations

from typing import Any

from .. import __version__
from ..core.errors import AppError, ErrorCode
from ..core.utils import now_iso
from ..domain.entities import SettingItem
from ..domain.ports import SettingsRepository

PROFILE_KEY = "account.profile"
DEFAULT_DISPLAY_NAME = "敬一博"
NAME_MAX_CHARS = 24


class AccountService:
    def __init__(self, repo: SettingsRepository) -> None:
        self.repo = repo

    # ---------- 读取 ----------
    def _data(self) -> dict[str, Any]:
        item = self.repo.get(PROFILE_KEY)
        value = item.value if item is not None else None
        return dict(value) if isinstance(value, dict) else {}

    def profile(self) -> dict[str, Any]:
        raw = str(self._data().get("display_name") or "").strip()
        name = raw or DEFAULT_DISPLAY_NAME
        return {
            "display_name": name,
            "initial": name[:1],
            "workspace": "本地工作区",
            "plan": "本地体验版",
            "version": f"V{__version__}",
            "auth_mode": "local",
            "signed_in": True,
            "editable": True,
            "name_max_chars": NAME_MAX_CHARS,
        }

    # ---------- 改名 ----------
    def rename(self, display_name: str) -> dict[str, Any]:
        # 换行会把左栏撑成两行；连续空格看起来像空名字。统一压成单空格。
        name = " ".join(str(display_name).split())
        if not name:
            raise AppError(ErrorCode.BAD_REQUEST, "名称不能为空")
        if len(name) > NAME_MAX_CHARS:
            raise AppError(ErrorCode.BAD_REQUEST, f"名称最多 {NAME_MAX_CHARS} 个字")
        data = self._data()
        data["display_name"] = name
        stamp = now_iso()
        data["updated_at"] = stamp
        self.repo.upsert(
            SettingItem(
                key=PROFILE_KEY,
                value=data,
                updated_at=stamp,
                scope="global",
                is_secret=False,
            )
        )
        return self.profile()

    # ---------- 退出 ----------
    def sign_out(self) -> dict[str, Any]:
        """本机工作区没有登录会话，因此这里不清任何东西、也不改状态。

        将来接账号体系：在这里撤销服务端会话 + 删 Cookie，并把 `signed_in`
        改成 False、`next` 给登录页地址；前端只认这三个字段，不用改代码。
        """
        return {
            "ok": True,
            "auth_mode": "local",
            "signed_in": True,
            "next": "",
            "message": "本机工作区没有登录态，本地数据都保留着；接入账号体系后这里会真正退出",
        }
