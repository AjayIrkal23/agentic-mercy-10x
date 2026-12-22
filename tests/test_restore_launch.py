"""scripts/restore_launch.py: in which folder, with which environment, and when a session counts as back. With the real program: test_restore_real.py."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "hooks")]
import restore_launch as rl  # noqa: E402
from lib import platform as plat  # noqa: E402

posix = pytest.mark.skipif(plat.IS_WINDOWS, reason="tmux: not on Windows")


def transcript(tmp: Path, project: str, *folders: str) -> str:
    f = tmp / "projects" / re.sub(r"[^A-Za-z0-9]", "-", project) / "s.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("not json\n" + "".join(json.dumps({"type": "user", "cwd": c}) + "\n" for c in folders), encoding="utf-8")
    return str(f)


def test_a_session_starts_in_the_folder_that_its_conversation_belongs_to(tmp_path):
    # the ledger has the folder of the last start; after a compaction that is where Claude had changed to
    entry = {"cwd": "/w/other", "transcript": transcript(tmp_path, "/w/my.repo", "/w/my.repo/server", "/w/my.repo", "/w/other")}
    assert rl.folder_of(entry) == "/w/my.repo"
    assert rl.folder_of({"cwd": "/w/other", "transcript": str(tmp_path / "gone.jsonl")}) == "/w/other"
    assert rl.folder_of({}) == ""


@posix
def test_the_login_shell_finds_the_program_and_nothing_of_the_old_session_is_left(tmp_path):
    tools = tmp_path / "only in the shell file"
    tools.mkdir()
    (tools / "claude").write_text('#!/bin/sh\necho "got $# arguments: $3"\nenv\n', encoding="utf-8")
    (tools / "claude").chmod(0o755)
    (tmp_path / ".profile").write_text(f'PATH="{tools}:$PATH"\n', encoding="utf-8")
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "SHELL": "/bin/sh", "CLAUDECODE": "1", "TMUX": "x"}
    command = subprocess.run([sys.executable, "-c", "import restore_launch as r; print(r.pane_command('abc', \"it's a long prompt; $HOME\", 'claude'))"],
                             env={**env, "PYTHONPATH": str(ROOT / "scripts")}, capture_output=True, text=True, check=True).stdout
    out = subprocess.run(["/bin/sh", "-c", command], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20).stdout
    assert "got 3 arguments: it's a long prompt; $HOME" in out
    assert "CLAUDECODE" not in out and "TMUX" not in out and f"HOME={tmp_path}" in out


def test_the_environment_of_the_window_is_clean(monkeypatch):
    for name in ("CLAUDECODE", "CLAUDE_CODE_SSE_PORT", "LEAN_CTX_AGENT", "BASH_ENV", "MERCY_X", "TMUX"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("KEPT", "1")
    names = set(rl.clean_env())
    assert "KEPT" in names and not {n for n in names if n.startswith(("CLAUDECODE", "CLAUDE_CODE_", "LEAN_CTX_", "MERCY_", "TMUX")) or n == "BASH_ENV"}


@posix
def test_our_launcher_is_preferred(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert rl.claude_bin() == "claude"
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "claude").write_text("", encoding="utf-8")
    (tmp_path / "bin" / "claude").chmod(0o755)
    assert rl.claude_bin() == str(tmp_path / "bin" / "claude") and rl.claude_bin("/other") == "/other"


@posix
def test_the_tmux_server_gets_a_scope_of_its_own_where_systemd_can_give_one(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(rl.shutil, "which", lambda name: name)
    assert rl._scope_prefix() == []  # no user bus
    (tmp_path / "bus").write_text("", encoding="utf-8")
    assert rl._scope_prefix()[:3] == ["systemd-run", "--user", "--scope"]
    monkeypatch.setattr(rl.shutil, "which", lambda name: None)
    assert rl._scope_prefix() == []


@pytest.fixture
def window(monkeypatch):
    """bring_back() with a clock of its own; the test says what tmux shows, whether the program runs and when the session answers."""
    w = SimpleNamespace(t=0.0, answers_at=None, runs_until=10 ** 9, text="", there=True, calls=[])
    w.ps = lambda cmd, **_: SimpleNamespace(stdout="zsh -lic 'claude --resume sid go on'" if w.t < w.runs_until and "4711" in cmd else "zsh -i")

    def tmux(args, env, *, scoped=False):
        w.calls.append((args, scoped))
        out = {"has-session": "", "capture-pane": w.text}.get(args[0], "@7 4711\n")
        return SimpleNamespace(returncode=0 if args[0] != "has-session" or w.there else 1, stdout=out)

    monkeypatch.setattr(rl, "tmux", tmux)
    monkeypatch.setattr(rl.plat, "run", w.ps)
    w.bring_back = lambda folder: rl.bring_back("sid", folder, "go on", session="claude", bin_="claude", now=lambda: w.t,
                                                is_back=lambda: w.answers_at is not None and w.t >= w.answers_at, sleep=lambda s: setattr(w, "t", w.t + s))
    return w


def test_back_is_back_only_after_the_answer(window, tmp_path):
    window.answers_at = 95  # a long transcript
    assert window.bring_back(str(tmp_path)) == "" and window.t >= 95


def test_a_program_that_ends_is_reported_with_what_it_said(window, tmp_path):
    window.runs_until, window.text = 3, "welcome\n\nNo conversation found with session ID\n\nme@pc %\n"
    why = window.bring_back(str(tmp_path))
    assert "No conversation found with session ID" in why and window.t < 60


def test_a_program_that_waits_with_a_question_is_reported_with_it(window, tmp_path):
    window.text = "Trust this folder?\n> No, exit\n  Yes, I trust this folder\n"
    why = window.bring_back(str(tmp_path))
    assert "no answer" in why and "I trust this folder" in why


def test_nothing_opens_for_a_folder_that_is_gone(window, tmp_path):
    assert "is gone" in window.bring_back(str(tmp_path / "away")) and window.calls == []


def test_the_window_opens_behind_the_one_he_works_in(window, tmp_path):
    window.answers_at = 0
    window.bring_back(str(tmp_path))
    args, scoped = window.calls[-1]
    assert args[0] == "new-window" and "-d" in args and args[args.index("-c") + 1] == str(tmp_path) and not scoped
    window.there = False
    window.bring_back(str(tmp_path))
    args, scoped = window.calls[-1]
    assert args[:2] == ["new-session", "-d"] and scoped


@pytest.mark.skipif(not shutil.which("tmux"), reason="tmux is not installed")
def test_a_real_tmux_opens_a_folder_with_a_hash_in_its_name(tmp_path, monkeypatch):
    """In a start folder and in a window name tmux replaces `#S` or `#{pid}`. A folder that does not exist then becomes the home folder, without an error."""
    folder, out = tmp_path / "C#Samples #{pid}", tmp_path / "out"
    folder.mkdir()
    monkeypatch.setattr(rl, "_scope_prefix", list)
    with tempfile.TemporaryDirectory(dir="/tmp") as sockets:  # the path of a socket has to be short
        env = {**rl.clean_env(), "TMUX_TMPDIR": sockets}
        try:
            for _ in range(2):  # the first window makes the session, the second one goes into it
                assert len(rl.open_window("t", str(folder), f"pwd >> '{out}'; sleep 20", env)) == 2
            for _ in range(100):
                if out.exists() and out.read_text(encoding="utf-8").count("\n") == 2:
                    break
                time.sleep(0.1)
            names = rl.tmux(["list-windows", "-t", "=t", "-F", "#{window_name}"], env).stdout.splitlines()
        finally:
            rl.tmux(["kill-server"], env)
    assert out.read_text(encoding="utf-8").splitlines() == [str(folder)] * 2 and names == ["C#Samples-#{pid}"] * 2


@posix
def test_only_a_claude_that_has_the_session_open_counts_not_a_shell_that_mentions_it(monkeypatch):
    lines = {"/usr/bin/claude --resume aaa go on": True, "claude -p --resume=aaa": True, "claude -r aaa": True, "claude --resume aaab": False,
             "/home/my name/.local/bin/claude --settings /x.json --model opus --resume aaa": True, "/x/claude/versions/2.1.355 --resume aaa": True,
             "node /x/@anthropic-ai/claude-code/cli.js --resume aaa": True, "claude": False, "vim aaa": False,
             "tmux new-session -d -s claude exec zsh -lic 'claude --resume aaa go'": False,  # a tmux server keeps its first command line for ever
             "/usr/bin/zsh -c for s in aaa bbb; do claude --resume aaa; done": False, "timeout 150 bash -c claude --resume aaa": False}
    for line, found in lines.items():
        monkeypatch.setattr(rl.plat, "run", lambda *a, line=line, **k: SimpleNamespace(stdout=f"ps -axww\n{line}\n\n"))
        assert rl.running("aaa") is found, line
    monkeypatch.undo()
    assert not rl.running("5f0c3a3e-0000-4c5d-9e8f-" + os.urandom(6).hex())
