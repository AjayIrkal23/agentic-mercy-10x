"""Fakes for the tests of the memory guard: a systemctl that answers and remembers, and a package, a home and a /proc under tmp_path."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT / "installer"), str(ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

LIVE = {"is-enabled:claude-memwatch": "enabled", "is-active:claude-memwatch": "active", "is-enabled:claude-restore": "enabled"}
MUTATING = ("daemon-reload", "enable", "disable", "start", "try-restart", "busctl")


class FakeRun:
    """Records every command; answers systemctl verbs from ``answers`` ({'<verb>:<unit>' or 'show:<unit>': stdout})."""

    def __init__(self, **answers):
        self.calls, self.answers, self.rc = [], answers, answers.pop("rc", 0)

    def __call__(self, cmd, timeout=None, **_):
        self.calls.append(list(cmd))
        if cmd[:2] == ["systemctl", "--user"] and cmd[2] in ("is-enabled", "is-active"):
            out = self.answers.get(f"{cmd[2]}:{cmd[3]}", "disabled" if cmd[2] == "is-enabled" else "inactive")
        elif cmd[:3] == ["systemctl", "--user", "show"]:
            out = f"{cmd[-1]}=" + self.answers.get("default" if cmd[3] == "-p" else f"show:{cmd[3]}", "stop")
        else:  # "bash -lc" answers before "bash" (the doctor asks login shells too)
            out = self.answers.get(" ".join(cmd[:2]), self.answers.get(cmd[0], ""))
        return subprocess.CompletedProcess(cmd, self.rc if cmd[0] == "busctl" else 0, out + "\n", "")

    def mutating(self):
        return [c for c in self.calls if any(m in c for m in MUTATING)]


def which(name):
    return "/usr/bin/" + name


@pytest.fixture
def guard(tmp_path):
    """``root`` (the package), ``home``, ``proc``, and ``linger``, where this user already lingers: the host never decides a test."""
    import oomguard_setup
    g = SimpleNamespace(root=tmp_path / "root", home=tmp_path / "home", proc=tmp_path / "proc", linger=tmp_path / "linger")
    shutil.copytree(ROOT / "hooks" / "tools" / "oomguard", g.root / "hooks" / "tools" / "oomguard")
    for folder in (g.root / "scripts", g.home / ".claude", g.proc, g.linger):
        folder.mkdir(parents=True)
    (g.root / "scripts" / "restore_sessions.py").write_text("", encoding="utf-8")
    (g.linger / oomguard_setup._user()).write_text("", encoding="utf-8")
    g.units = g.home / ".config" / "systemd" / "user"
    return g


def ensure(g, dry=False, run=None, **kw):
    import oomguard_setup
    run = run or FakeRun()
    kw = {"linger_dir": g.linger, "bus": Path("/bus"), **kw}
    return oomguard_setup.ensure(dry, home=g.home, run=run, which=which, root=g.root, proc_root=g.proc, **kw), run


def daemon(g, started_ago: float, code_ago: float = 60, pid: int = 4242) -> FakeRun:
    """A running memwatch that started ``started_ago`` seconds ago, with a memwatch.py written ``code_ago`` seconds ago."""
    now = time.time()
    boot = int(now - 100000)
    (g.proc / "stat").write_text(f"cpu  1 2 3\nbtime {boot}\n", encoding="utf-8")
    (g.proc / str(pid)).mkdir(exist_ok=True)
    fields = ["0"] * 18 + [str(int((now - started_ago - boot) * os.sysconf("SC_CLK_TCK"))), "0", "0"]
    (g.proc / str(pid) / "stat").write_text(f"{pid} (python3) S {' '.join(fields)}\n", encoding="utf-8")
    code = g.root / "hooks" / "tools" / "memwatch.py"
    code.write_text("# code\n", encoding="utf-8")
    os.utime(code, (now - code_ago, now - code_ago))
    return FakeRun(**LIVE, **{"show:claude-memwatch": str(pid)})
