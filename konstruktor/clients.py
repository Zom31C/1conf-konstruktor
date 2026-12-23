"""Настройки запуска сервера из виртуального окружения без привязки к cwd агента."""

import json
import sys
from pathlib import Path


def config(client, root, backend="auto"):
    name = "1conf-konstruktor"
    command = Path(sys.executable).absolute().as_posix()
    args = ["-I", "-X", "utf8", "-m", "konstruktor", "serve", "--root", root.resolve().as_posix()]
    if backend != "auto":
        args.extend(["--backend", backend])
    if client == "codex":
        return (
            f"[mcp_servers.{name}]\n"
            f"command = {json.dumps(command, ensure_ascii=False)}\n"
            f"args = {json.dumps(args, ensure_ascii=False)}\n"
            "startup_timeout_sec = 30\ntool_timeout_sec = 600"
        )
    if client == "opencode":
        local = {
            "type": "local",
            "command": [command, *args],
            "protocol": "legacy",
            "timeout": {"execution": 600000},
        }
        data = {"mcp": {"servers": {name: local}}}
    elif client == "opencode-v1":
        data = {"mcp": {name: {"type": "local", "command": [command, *args], "timeout": 600000}}}
    else:
        data = {"mcpServers": {name: {"command": command, "args": args}}}
    return json.dumps(data, ensure_ascii=False, indent=2)
