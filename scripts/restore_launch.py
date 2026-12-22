"""restore_launch.py: opens a Claude Code session again in a tmux window and says whether it came back. Used by restore_sessions.py.

tmux only says that a window was opened. The session is back when its own SessionStart hook has written a live process into the ledger;
until then the end of the text in the window is the best answer to "why not".
"""
from __future__ import annotations

import itertools
import json
import os
import re
import shlex
import shutil
import sys
import time
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import platform as plat  # noqa: E402

ENV_STRIP = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT", "CLAUDE_CONFIG_DIR_SESSION",
             "LEAN_CTX_AGENT", "BASH_ENV", "MCP_TIMEOUT", "NoDefaultCurrentDirectoryInExePath",
             "CLAUDE_PID", "MERCY_MODEL_ROUTER", "TMUX", "TMUX_PANE", "AGENTIC_MERCY_STARTED_BY_CLAUDE")
ENV_STRIP_PREFIXES = ("CLAUDE_CODE_", "LEAN_CTX_", "CLAUDE_WORKBENCH_", "MERCY_")  # subprocess env only
ANSWER_S = 240  # a transcript can have a gigabyte
EARLY_S = 20  # by then the program runs, or it has ended again


def clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in ENV_STRIP and not k.startswith(ENV_STRIP_PREFIXES)}


def claude_bin(override=None) -> str:
    wrapper = plat.claude_dir() / "bin" / "claude"
    return str(override) if override else str(wrapper) if os.access(wrapper, os.X_OK) else "claude"


def folder_of(entry: dict) -> str:
    """The folder the conversation belongs to: `claude --resume` finds it only from there. The ledger knows the folder of the last start, and
    after a compaction that is wherever Claude had changed to. So the transcript decides."""
    path, first = str(entry.get("transcript") or ""), None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in itertools.islice(fh, 500):
                try:
                    cwd = json.loads(line).get("cwd")
                except (ValueError, AttributeError):
                    continue
                if cwd and re.sub(r"[^A-Za-z0-9]", "-", cwd) == Path(path).parent.name:  # the name Claude Code gives a project folder
                    first = cwd
                    break
                first = first or cwd
    except OSError:
        pass
    return first or str(entry.get("cwd") or "")


def _args(*which: str) -> list[str]:
    return (plat.run(["ps", *which, "-ww", "-o", "args="], timeout=10).stdout or "").splitlines()


def running(sid: str) -> bool:
    """A Claude has the session open. Sees it seconds before the ledger does. The program itself has to be Claude: a shell, a test or the tmux
    server can hold the same words in their command line."""
    program = re.compile(r"(?:^|/)claude$|/claude/versions/|/claude-code/cli\.js$")
    return any(program.search(ln.partition(" -")[0]) and re.search(rf"(?:--resume|-r)[ =]{re.escape(sid)}\b", ln) for ln in _args("-ax"))


def pane_command(sid: str, prompt: str, bin_: str) -> str:
    """The user's login shell starts the program: this script runs under systemd, whose PATH has neither ~/.local/bin nor what the MCP servers need.
    The shell that keeps the window open afterwards is started inside it. After it, zsh has not given the terminal back and the window closes."""
    argv = ["env", *itertools.chain.from_iterable(("-u", v) for v in ENV_STRIP), bin_, "--resume", sid, *([prompt] if prompt else [])]
    shell = shlex.quote(os.environ.get("SHELL") or "/bin/sh")
    return f"exec {shell} -lic " + shlex.quote(f"{shlex.join(argv)}; exec {shell} -i")


def _scope_prefix() -> list:
    """systemd-run --scope argv for the tmux server's birth, so it lives in its own cgroup and not in the caller's (a oneshot unit's
    control group dies with the unit; memwatch has MemoryMax). [] on Windows, without systemd-run, or without the user bus."""
    bus = Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent")) / "bus"
    if plat.IS_WINDOWS or not shutil.which("systemd-run") or not bus.exists():
        return []
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--unit", f"claude-tmux-{int(time.time())}-{os.getpid()}"]


def tmux(args: list, env: dict, *, scoped: bool = False):
    return plat.run((_scope_prefix() if scoped else []) + ["tmux", *args], timeout=10, env=env)


def open_window(session: str, folder: str, command: str, env: dict) -> list[str]:
    """[window, process number of its shell], or [] when tmux refuses. The first window makes the session, and with it the server. It opens in the background."""
    there = tmux(["has-session", "-t", "=" + session], env).returncode == 0  # "=": exact name, no prefix match
    where = ["new-window", "-d", "-t", f"={session}:"] if there else ["new-session", "-d", "-s", session]
    title = Path(folder).name[:20].replace(" ", "-") or "claude"
    title, folder = (text.replace("#", "##") for text in (title, folder))  # to tmux a single # is the start of a format
    cp = tmux([*where, "-P", "-F", "#{window_id} #{pane_pid}", "-n", title, "-c", folder, command], env, scoped=not there)
    return (cp.stdout or "").split() if cp.returncode == 0 else []


def said(window: str, env: dict) -> str:
    """The end of the text in the window: the program's message when it is gone, or the question it waits with."""
    text = tmux(["capture-pane", "-p", "-t", window], env).stdout or ""
    return " | ".join(" ".join(ln.split()) for ln in text.splitlines() if ln.strip())[-200:]


def bring_back(sid: str, folder: str, prompt: str, *, session: str, bin_: str, is_back: Callable[[], bool],
               now: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> str:
    """Opens the session and waits until it answers. Returns "" when it is back, else why not."""
    if not os.path.isdir(folder):
        return f"its folder {folder or '(unknown)'} is gone"
    env = clean_env()
    opened = open_window(session, folder, pane_command(sid, prompt, bin_), env)
    if len(opened) != 2:
        return "tmux opened no window"
    window, shell = opened
    start = now()
    while now() - start < ANSWER_S:
        if is_back():
            return ""
        if now() - start > EARLY_S and sid not in " ".join(_args("-p", shell)):  # the shell of the window has gone on to its prompt
            return f"the program ended: {said(window, env) or 'without a word'}"
        sleep(1)
    return f"no answer within {ANSWER_S} seconds; its window shows: {said(window, env)}"
