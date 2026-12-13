"""MCP stdio 客户端：用一个假服务器跑通 initialize / tools/list / tools/call。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.mcp import McpClient, load_server_configs  # noqa: E402

FAKE_SERVER = '''
import json
import sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    request_id = message.get("id")
    if method == "initialize":
        print(json.dumps({
            "jsonrpc": "2.0", "id": request_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fake", "version": "1.0"},
            },
        }), flush=True)
    elif method == "tools/list":
        print(json.dumps({
            "jsonrpc": "2.0", "id": request_id,
            "result": {"tools": [{
                "name": "echo",
                "description": "回显输入",
                "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
            }]},
        }), flush=True)
    elif method == "tools/call":
        params = message.get("params") or {}
        print(json.dumps({
            "jsonrpc": "2.0", "id": request_id,
            "result": {
                "content": [{"type": "text", "text": "echo:" + str((params.get("arguments") or {}).get("text", ""))}],
                "isError": False,
            },
        }), flush=True)
'''


def _config(tmp_path: Path) -> SimpleNamespace:
    script = tmp_path / "fake_mcp.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    return SimpleNamespace(
        mcp_servers=json.dumps(
            [
                {
                    "name": "fake",
                    "command": sys.executable,
                    "args": [str(script)],
                    "timeout": 10,
                }
            ]
        ),
        mcp_allowed_commands="python,python3,node",
        mcp_timeout_seconds=10,
    )


def test_load_and_call(tmp_path: Path) -> None:
    configs = load_server_configs(_config(tmp_path))
    assert [item.name for item in configs] == ["fake"]

    with McpClient(configs[0]) as client:
        tools = client.list_tools()
        assert tools[0]["name"] == "echo"
        result = client.call_tool("echo", {"text": "你好"})
        assert result["content"][0]["text"] == "echo:你好"


def test_rejects_command_outside_allowlist(tmp_path: Path) -> None:
    settings = _config(tmp_path)
    settings.mcp_servers = json.dumps([{"name": "bad", "command": "powershell", "args": []}])
    assert load_server_configs(settings) == []
