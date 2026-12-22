"""The real Claude Code program and a real tmux server in a box: its own home, processes and /tmp, no network, no login. So no model is called.

For what only the program itself can show: which hooks run when it is resumed or stopped, and whether it finds a conversation.
Needs Linux, bubblewrap, tmux and an installed Claude Code; elsewhere the tests are skipped.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT / "installer"), str(ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import claude_code  # noqa: E402
import shellpath  # noqa: E402
from lib import platform as plat  # noqa: E402

PROGRAM = claude_code.real() if shutil.which("bwrap") else None  # bubblewrap exists on Linux only
real_program = pytest.mark.skipif(not (PROGRAM and shutil.which("tmux")), reason="needs Linux, bubblewrap, tmux and Claude Code")
KEY = "EXAMPLE-key-for-a-box-without-network-EXAMPLE"  # some value has to be there, or the program asks for a login
# what a unit of the systemd user manager gets: no ~/.local/bin, nothing from the shell files
BARE = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "USER": "somebody"}


class Box:
    def __init__(self, tmp: Path, installed: bool = True):
        self.home, self.repo = tmp / "home", tmp / "work" / "repo"
        self.claude = self.home / ".claude"
        self.state = self.claude / "state"
        for d in (self.home / ".local" / "bin", self.state / "live-sessions", self.repo):
            d.mkdir(parents=True)
        for name in ("hooks", "scripts", "bin"):
            (self.claude / name).symlink_to(ROOT / name)
        if installed:
            (self.home / ".local" / "bin" / "claude").symlink_to(Path(PROGRAM).resolve())
        self.shell = shutil.which("zsh") or "/bin/bash"
        for rc in (".zshrc", ".bash_profile"):
            (self.home / rc).write_text(shellpath.with_block("", shellpath.line(self.home, self.claude)), encoding="utf-8")
        trust = {str(p): {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True, "allowedTools": []} for p in (self.repo, self.home, self.repo.parent)}
        self._json(self.home / ".claude.json", {"hasCompletedOnboarding": True, "theme": "dark", "numStartups": 5, "projects": trust,
                                               "customApiKeyResponses": {"approved": [KEY[-20:]], "rejected": []}})
        hook = f"python3 -B {self.claude}/hooks/session-ledger.py"
        self._json(self.claude / "settings.json", {"hooks": {e: [{"hooks": [{"type": "command", "command": f"{hook} {w}"}]}]
                                                             for e, w in (("SessionStart", "start"), ("SessionEnd", "end"))}})

    @staticmethod
    def _json(path: Path, data: dict) -> None:
        path.write_text(json.dumps(data), encoding="utf-8")

    def transcript(self, sid: str) -> Path:
        return self.claude / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.repo)) / f"{sid}.jsonl"

    def conversation(self, sid: str) -> Path:
        """A short conversation that belongs to `repo`, as the program writes it."""
        f, one, two = self.transcript(sid), str(uuid.uuid4()), str(uuid.uuid4())
        base = {"isSidechain": False, "userType": "external", "entrypoint": "cli", "cwd": str(self.repo), "sessionId": sid, "version": "2.1.355"}
        rows = [{"parentUuid": None, **base, "type": "user", "uuid": one, "timestamp": "2026-12-01T06:00:00.000Z", "message": {"role": "user", "content": "remember pineapple"}},
                {"parentUuid": one, **base, "type": "assistant", "uuid": two, "timestamp": "2026-12-01T06:00:05.000Z",
                 "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [{"type": "text", "text": "Noted."}],
                             "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 5, "output_tokens": 5}}}]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return f

    def run(self, script: str, timeout: float = 150) -> str:
        """Runs a bash script in the box and returns what it printed. Whatever it started ends with it."""
        tmp = self.home.parent
        env = {**BARE, "HOME": str(self.home), "SHELL": self.shell, "ANTHROPIC_API_KEY": KEY, "DISABLE_AUTOUPDATER": "1", "TERM": "xterm-256color"}
        cp = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run", "--bind", str(tmp), str(tmp), "--unshare-pid", "--unshare-net",
                             "--proc", "/proc", "--die-with-parent", "--new-session", "--chdir", str(self.home), "timeout", str(timeout), "bash", "-c", script],
                            env=env, capture_output=True, text=True, encoding="utf-8", timeout=timeout + 20)
        return cp.stdout + cp.stderr


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


@pytest.fixture(autouse=True)
def _room():
    """Two real sessions take 1.5 GB, and the restore itself wants 5 GB free."""
    if (plat.mem_probe() or {}).get("mem_available_mb", 0) < 6500:
        pytest.skip("less than 6.5 GB of memory are free")
