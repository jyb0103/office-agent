"""响应安全头：给所有 HTTP 响应补最小的一组浏览器侧防线。

不启用 CSP 是有意的：前端是 Vite 打包的单页应用，风格里还有运行时注入的
内联样式，贸然上 `default-src 'self'` 会把界面打坏。先把不会误伤的几项
（禁止 MIME 嗅探、禁止被 iframe 嵌套、不泄露来源）固定下来，CSP 等前端
把内联样式收干净再单独开。
"""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    # 语音输入要 getUserMedia：只放开同源麦克风，摄像头/定位仍全禁
    (b"permissions-policy", b"camera=(), microphone=(self), geolocation=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
)


class SecurityHeadersMiddleware:
    """纯 ASGI：只改响应头，不碰请求体与状态码。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                existing = {key.lower() for key, _ in headers}
                headers.extend((key, value) for key, value in _HEADERS if key not in existing)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
