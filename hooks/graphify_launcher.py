#!/usr/bin/env python3
"""graphify_launcher.py: starts the graphify MCP server on an empty graph.

The graph of a repository is loaded when a tool names it (`project_path`), so a session that never asks pays nothing; loading the
open repository's graph at the start cost up to 1.3 GB per session. The server refuses to start without a graph file, hence the
empty one. It runs in graphify's own Python: `GRAPHIFY_PYTHON`, the environment behind the `graphify` command, or the separate one
of earlier versions, whichever has the `mcp` library.

Claude Code starts it in the open project, which somebody else may have written, and `python -m graphify.serve` would take a folder
`graphify/` of that project first. `-I` leaves the working folder out, `PYTHONSAFEPATH` does the same for what the server starts.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import platform as plat  # noqa: E402
from lib import safe_git, tool_env  # noqa: E402


def interpreter() -> str:
    named = os.environ.get("GRAPHIFY_PYTHON")
    if named and Path(named).is_file():
        return named
    return tool_env.python_of("graphify", "graphifyy", "mcp", Path.home() / ".local" / "share" / "claude-graphify-venv") or sys.executable


def empty_graph() -> str:
    base = Path(os.environ.get("CLAUDE_HOOK_DOTSTATE_DIR") or plat.hooks_dir() / ".state") / "graphify"
    file = base / "empty-graph.json"
    if not file.is_file():
        plat.atomic_write(file, '{"nodes": [], "links": []}')
    return str(file)


def command(argv: list) -> tuple:
    graph = next((a for a in argv if a.endswith(".json") and Path(a).is_file()), None) or empty_graph()
    env = safe_git.env(".", {k: v for k, v in os.environ.items() if k not in ("PYTHONEXECUTABLE", "PYTHONHOME")})
    env["GRAPHIFY_NO_AUTO_REFRESH"] = "1"  # an upgraded graphify must not replace the owner's skills/graphify/
    env["PYTHONSAFEPATH"] = "1"
    return [interpreter(), "-I", "-X", "utf8", "-m", "graphify.serve", graph], env  # -I also ignores PYTHONUTF8


def main() -> int:
    argv, env = command(sys.argv[1:])
    if not plat.IS_WINDOWS:
        os.execve(argv[0], argv, env)
    return subprocess.run(argv, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
