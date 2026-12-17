#!/usr/bin/env python3
"""本机 HTTPS 启动器：HTTP 8000 只做 307 跳转，应用在 HTTPS 8443 上。

首次运行用 openssl 生成一张自签名证书（放在 data/certs，gitignore 已忽略）。
浏览器第一次打开会提示「证书不受信任」——这是自签名证书的预期提示，不是账号密码
在明文传输；确认指纹后继续即可。生产环境请换成受信任证书并放到反向代理后面。

启动：
    python scripts/serve_https.py
"""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
CERT_DIR = ROOT / "data" / "certs"
CERT = CERT_DIR / "localhost-cert.pem"
KEY = CERT_DIR / "localhost-key.pem"


def ensure_cert() -> None:
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    if CERT.is_file() and KEY.is_file():
        return
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "365",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=DNS:localhost,IP:127.0.0.1",
            "-keyout",
            str(KEY),
            "-out",
            str(CERT),
        ],
        check=True,
        capture_output=True,
    )
    print(f"  已生成自签名证书：{CERT}")


class RedirectToHttps:
    """只做跳转：HTTP 端口不处理任何业务，也不接收账号密码。"""

    def __init__(self, https_port: int) -> None:
        self.https_port = https_port

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            return
        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope.get("headers", [])}
        host = headers.get("host", "127.0.0.1").split(":", 1)[0]
        netloc = f"{host}:{self.https_port}" if self.https_port != 443 else host
        path = scope.get("path", "/")
        query = scope.get("query_string", b"").decode("latin-1")
        target = f"https://{netloc}{path}" + (f"?{query}" if query else "")
        await send(
            {
                "type": "http.response.start",
                "status": 307,
                "headers": [(b"location", target.encode("latin-1")), (b"content-length", b"0")],
            }
        )
        await send({"type": "http.response.body", "body": b""})


def main() -> None:
    ensure_cert()
    os.environ.setdefault("SERVE_FRONTEND", "1")
    os.environ.setdefault("LOG_LEVEL", "WARNING")
    https_port = int(os.environ.get("HTTPS_PORT", "8443"))
    http_port = int(os.environ.get("HTTP_REDIRECT_PORT", "8000"))

    print(f"  HTTP  {http_port} → 仅 307 跳转到 HTTPS（不接收账号密码）")
    print(f"  HTTPS https://127.0.0.1:{https_port}  ← 请用这个地址")

    redirect = uvicorn.Server(
        uvicorn.Config(
            RedirectToHttps(https_port),
            host="127.0.0.1",
            port=http_port,
            log_level="warning",
            access_log=False,
        )
    )
    threading.Thread(target=redirect.run, daemon=True).start()

    app_server = uvicorn.Server(
        uvicorn.Config(
            "backend.app.main:app",
            host="127.0.0.1",
            port=https_port,
            log_level="warning",
            access_log=False,
            ssl_certfile=str(CERT),
            ssl_keyfile=str(KEY),
        )
    )
    try:
        app_server.run()
    finally:
        redirect.should_exit = True


if __name__ == "__main__":
    main()
