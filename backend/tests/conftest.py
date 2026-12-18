"""pytest 配置：真起 uvicorn（随机端口）+ tmp_path 隔离数据目录。

- 每个测试会话使用独立临时目录（DATABASE_URL / UPLOAD_DIR / ARTIFACT_DIR / OUTBOX_DIR）；
- --basetemp=.pytest-tmp 保证临时文件不落到仓库根，session 结束整体删除；
- httpx 统一 trust_env=False，规避 Windows NO_PROXY=[::1] 的 InvalidURL 问题。
"""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from app.core.config import Settings
from app.main import create_app

# 单测默认不联网找 PPT 模板：generate_report 走内置兜底引擎，保持离线确定性。
# 在线模板路径由 test_r81_online_ppt_templates.py 用 monkeypatch 打开 + mock 网络覆盖。
os.environ.setdefault("OFFICE_AGENT_PPT_ONLINE", "0")

# Windows 本机 TEMP ACL 异常，且多人可能并发跑 pytest：统一用仓库内按 PID 隔离的临时根。
_SESSION_TMP = Path(__file__).resolve().parents[1] / ".pytest-tmp" / f"pid{os.getpid()}"
_SESSION_TMP.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_SESSION_TMP)


@pytest.fixture(scope="session")
def settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    root = tmp_path_factory.mktemp("oam-data")
    return Settings(
        engine="mock",
        model_provider="mock",
        model_name="mock-scripted",
        model_fallback_chain="mock",
        mock_mode=True,
        mock_model_speed=0,
        # 固定 Key 规则，避免依赖本机 .env：deepseek 走 OPENAI_API_KEY 兼容，
        # qwen/glm 无 Key（用于断言 configured 一致性）
        deepseek_api_key="",
        qwen_api_key="",
        dashscope_api_key="",
        glm_api_key="",
        openai_api_key="test-openai-key",
        approval_rules="doc.generate_report,file.delete,code.run_python",
        approval_timeout_seconds=3,
        # 测试不读仓库里的 frontend/dist：有没有构建过不该影响接口断言。
        serve_frontend=False,
        database_url=f"sqlite:///{root / 'app.db'}",
        env_path=str(root / ".env"),
        upload_dir=str(root / "uploads"),
        artifact_dir=str(root / "artifacts"),
        trash_dir=str(root / "trash"),
        templates_file=str(root / "templates.json"),
        # 真实用户可能在设置页改过上传/产物目录（data/storage-overrides.json），
        # 不隔离的话单测会写到他的真实目录里，文件名去重断言也会随机挂。
        storage_overrides_file=str(root / "storage-overrides.json"),
        feedback_dir=str(root / "feedback"),
        auto_migrate=True,
        # 这套用例测的是业务链路，不是登录页；显式关掉会话/HTTPS 守卫。
        auth_required=False,
        https_only=False,
        allow_insecure_auth=True,
        log_level="WARNING",
        log_format="text",
    )


@pytest.fixture(scope="session")
def data_dir(settings: Settings) -> Path:
    settings.ensure_dirs()
    return Path(settings.upload_dir).resolve().parent


@pytest.fixture(scope="session")
def app(settings: Settings):
    # 兜底断言：测试绝不能连仓库里的生产库。
    # 那里存着用户真实的 engine / mock_mode / 模型 Key 引用，一次
    # `PUT /settings` 就会把「现在用哪个模型」改掉，而跑测试的人毫无察觉——
    # 表现就是「我明明切成 mock 了，跑完测试又开始烧钱」。
    assert "data/app.db" not in settings.database_url.replace("\\", "/"), (
        f"测试连到了生产库：{settings.database_url}"
    )
    return create_app(settings)


@pytest.fixture(scope="session")
def base_url(app) -> Iterator[str]:
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(300):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "uvicorn 未能启动"
    # 出厂默认是「插件与技能全部未启用」。集成测试要覆盖完整能力面，先全开；
    # 开关本身的行为由 test_tool_service / test_skills_manage 自己摆。
    container = app.state.container
    for name in container.tools.registry.names():
        container.tools.set_enabled(name, True)
    if container.skills.runtime is not None:
        for name in list(container.skills.runtime.skills):
            container.skills.set_enabled(name, True)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(autouse=True)
def tools_all_on() -> Iterator[None]:
    """单测基线：全局注册表全开。

    `REGISTRY` 是模块级单例，app 一旦启动就会按 `tools.disabled` 把它切成
    「全部未启用」；而注册类单测（test_tools / test_code_tool / …）验证的是
    「工具注册进来了」，不该被出厂开关连坐。启停行为本身有独立单测守着。
    """
    from app.tools.registry import REGISTRY

    REGISTRY.set_disabled(set())
    yield


@pytest.fixture()
def client(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, timeout=60, trust_env=False) as instance:
        yield instance


@pytest.fixture()
def thread(client: httpx.Client) -> dict:
    response = client.post("/api/v1/threads", json={"title": "测试会话"})
    assert response.status_code == 201, response.text
    return response.json()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """清理 pytest basetemp，保证仓库根/后端目录无残留。

    本进程的目录直接删；兄弟目录只带走 24 小时前的——`Ctrl+C` 或超时被杀时
    这个钩子根本不会跑，只靠"结束时删自己"仍会攒出几十个 `pid*` / `matrix*`
    （实测堆到 150 个目录、5.9 万个文件、1.09 GB）。留一天是为了不误删
    另一个正在并发跑的测试进程的目录。
    """
    root = _SESSION_TMP.parent
    shutil.rmtree(_SESSION_TMP, ignore_errors=True)
    cutoff = time.time() - 24 * 3600
    for child in root.glob("*"):
        try:
            if child != _SESSION_TMP and child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            continue
