"""邮件工具：mail.send（高风险，默认需审批；mock 只写本地发件箱）。

审批策略不在工具里写死：工具声明 risk="high"，是否阻塞由 APPROVAL_RULES 决定，
由 pipeline 在执行前读取注册表与配置，避免漏配。
"""

from __future__ import annotations

from .registry import ToolContext, tool


@tool(
    "mail.send",
    "发送邮件草稿（mock 模式写入本地 outbox，不会真实外发）",
    risk="high",
)
def send_mail(
    ctx: ToolContext,
    to: str,
    subject: str,
    body: str,
    attachment: str = "",
) -> dict:
    connector = ctx.mail_connector
    if connector is None:
        return {
            "ok": False,
            "error": {"code": "TOOL_ERROR", "message": "邮件连接器未装配"},
        }
    result = connector.send(
        to=to,
        subject=subject,
        body=body,
        attachment=attachment or None,
    )
    ok = bool(result.get("ok"))
    if ok:
        summary = f"邮件已写入 mock 发件箱（未真实外发）：{result.get('outbox_file', '')}"
    else:
        summary = "邮件发送失败：" + str((result.get("error") or {}).get("message", "未知错误"))
    return {
        **result,
        "_summary": summary,
    }
