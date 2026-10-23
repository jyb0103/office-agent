"""邮件工具：mail.send（高风险，默认需审批；mock 只写本地发件箱）。"""

from __future__ import annotations

from typing import Any

from ..spec import ToolContext, tool


@tool("mail.send", "发送邮件草稿（mock 模式写入本地 outbox，不会真实外发）", risk="high")
def send_mail(
    ctx: ToolContext,
    to: str,
    subject: str,
    body: str,
    attachment: str = "",
) -> dict[str, Any]:
    connector = ctx.mail
    if connector is None:
        return {"ok": False, "error": {"code": "TOOL_ERROR", "message": "邮件连接器未装配"}}
    result = connector.send(
        to=to,
        subject=subject,
        body=body,
        attachment=attachment or None,
    )
    ok = bool(result.get("ok"))
    summary = (
        f"邮件已写入 mock 发件箱（未真实外发）：{result.get('outbox_file', '')}"
        if ok
        else "邮件发送失败：" + str((result.get("error") or {}).get("message", "未知错误"))
    )
    return {**result, "_summary": summary}
