"""doctor_hook.py: doctor rows ``hook-command`` and ``statusline``: what Claude Code would really start, started once.

link-doctor runs the hook scripts with its own Python. Only this file runs the command out of ``settings.json``: a Python
that moved, or a path with a space that lost its quotes, shows up nowhere else, because hooks fail open and a status line
just goes blank. Hooks are in exec form (``command`` plus ``args``, no shell); an older string form and the status line go
through the shell Claude Code uses. State goes to a throwaway folder. Pure standard library.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import winutil  # noqa: E402

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
PAYLOAD = {"hook_event_name": "PreToolUse", "session_id": "hook-command-doctor",
           "tool_name": "Bash", "tool_input": {"command": "true"}}


def _shell(command: str):
    """A command string the way Claude Code runs it: Git Bash on Windows, ``sh`` elsewhere."""
    bash = winutil.git_bash(winutil.which("git"), [os.environ.get(winutil.GIT_BASH_VAR, "")]) if plat.IS_WINDOWS else ""
    return [str(bash), "-c", command] if bash else command


def _run(argv, payload: str, env: dict) -> tuple[int, str]:
    try:
        cp = subprocess.run(argv, shell=isinstance(argv, str), input=payload, capture_output=True, encoding="utf-8",
                            errors="replace", timeout=30, env=env, check=False)
        return cp.returncode, cp.stdout or ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except (OSError, ValueError):
        return 127, ""


def _settings(root: Path) -> dict | None:
    try:
        return json.loads((Path(root) / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _env(scratch: str) -> dict:
    env = dict(os.environ, CLAUDE_HOOK_DOCTOR="1", CLAUDE_STATUSLINE_CACHE_DIR=os.path.join(scratch, "cache"))
    for var in ("CLAUDE_HOOK_STATE_DIR", "CLAUDE_HOOK_TELEMETRY_DIR", "CLAUDE_HOOK_DOTSTATE_DIR"):
        env[var] = os.path.join(scratch, var.lower())
    return env


def check_hook_command(root: Path, run: Callable = _run) -> tuple[str, str]:
    settings = _settings(root)
    if settings is None:
        return SKIP, "settings.json is not written yet"
    try:
        hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]
        command, args = str(hook["command"]), hook.get("args")
    except (KeyError, IndexError, TypeError):
        return FAIL, "settings.json starts no hook before a tool call"
    with tempfile.TemporaryDirectory(prefix="hook-command-") as scratch:
        rc, out = run([command, *args] if args is not None else _shell(command), json.dumps(PAYLOAD), _env(scratch))
    if rc != 0:
        return FAIL, f"{command} exited {rc}" + (" (it is not there)" if rc == 127 else "")
    try:
        json.loads(out)
    except ValueError:
        return FAIL, f"{command} printed no JSON: {out.strip()[:80]!r}"
    return PASS, f"{command} answers"


def check_statusline(root: Path, run: Callable = _run) -> tuple[str, str]:
    settings = _settings(root)
    if settings is None:
        return SKIP, "settings.json is not written yet"
    command = (settings.get("statusLine") or {}).get("command")
    if not command:
        return SKIP, "no status line in settings.json"
    with tempfile.TemporaryDirectory(prefix="statusline-") as scratch:
        payload = {"session_id": "statusline-doctor", "cwd": scratch, "model": {"display_name": "doctor"},
                   "workspace": {"current_dir": scratch}}
        rc, out = run(_shell(str(command)), json.dumps(payload), _env(scratch))
    if rc != 0:
        return FAIL, f"it exited {rc}" + (" (its Python is not there)" if rc == 127 else "")
    return (PASS, "it prints a line") if out.strip() else (FAIL, "it printed nothing, so the line stays blank")
