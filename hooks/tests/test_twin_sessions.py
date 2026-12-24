"""One conversation in two processes: the one that starts second is told, through hooks/session-ledger.py and hooks/lib/twin_session.py. The first process is a real one."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import dispatch  # noqa: E402
from lib import platform as plat  # noqa: E402

_spec = importlib.util.spec_from_file_location("session_ledger_twins", HOOKS / "session-ledger.py")
sl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sl)

pytestmark = pytest.mark.skipif(plat.IS_WINDOWS, reason="the ledger writes nothing on Windows")
SID = "5f0c3a3e-1d2b-4c5d-9e8f-0a1b2c3d4e5f"
ME, DEAD = os.getpid(), 4190000


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    for name in ("CLAUDE_HOOK_DOCTOR", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_ENVIRONMENT_KIND", "TMUX", "TMUX_PANE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / "state"


@pytest.fixture()
def first():
    """The process that has the conversation open already."""
    with subprocess.Popen(["sleep", "60"]) as p:
        yield p
        p.kill()


@pytest.fixture()
def start(tmp_path, monkeypatch):
    def run(pid, source="resume", mode="start", **more):
        monkeypatch.setenv("CLAUDE_PID", str(pid))
        payload = {"session_id": SID, "source": source, "cwd": str(tmp_path), "transcript_path": str(tmp_path / "t.jsonl"), **more}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            assert sl.main([mode]) == 0
        return json.loads(out.getvalue())
    return run


def test_the_second_one_is_told_and_so_is_he(first, start):
    assert start(first.pid, "startup") == {}
    told = start(ME)
    assert "also open in another" in told["systemMessage"] and "close one" in told["systemMessage"]
    assert all(word in told["additionalContext"] for word in (f"process {first.pid}", "Do not change files", "SendMessage", "ListAgents", "Session restored automatically"))
    assert sl.read_entry(SID)["pid"] == ME and first.poll() is None  # nothing was ended


def test_the_second_one_is_told_through_the_shipped_links(first, start, tmp_path, monkeypatch):
    start(first.pid, "startup")
    monkeypatch.setenv("CLAUDE_PID", str(ME))
    links = [one for one in json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]["session-start"] if one["id"] in ("session-ledger-start", "session-start")]
    told = dispatch.run_chain("session-start", {"session_id": SID, "source": "resume", "cwd": str(tmp_path)}, links)
    assert "also open" in told["systemMessage"] and "open twice" in told["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("what", ["the same process", "it has ended", "another boot", "marked as ended", "no entry", "its number belongs to another program", "a dead process that nobody collected",
                                  "Claude Code did not say who it is"])
def test_one_that_is_alone_hears_nothing(first, start, monkeypatch, what):
    start(first.pid, "startup")
    entry = sl.read_entry(SID)
    if what == "it has ended":
        entry["pid"] = DEAD
    elif what == "another boot":
        entry["boot_id"] = "00000000-0000-0000-0000-000000000000"
        monkeypatch.setattr(plat, "boot_id", lambda: "11111111-0000-0000-0000-000000000000")
    elif what == "marked as ended":
        entry["ended"] = entry["seen"]
    elif what == "its number belongs to another program":  # that one began long after the session was last seen
        entry.update(started=entry["started"] - 9000, seen=entry["seen"] - 900)
    sl.write_entry(entry)
    if what == "no entry":
        sl.entry_path(SID).unlink()
    if what == "a dead process that nobody collected":
        os.kill(first.pid, 9)
        os.waitid(os.P_PID, first.pid, os.WEXITED | os.WNOWAIT)
        assert plat.pid_alive(first.pid)
    if what == "Claude Code did not say who it is":
        assert start("") == {}
    else:
        assert start(first.pid if what == "the same process" else ME) == {}


@pytest.mark.parametrize("source", ["startup", "clear", "compact"])
def test_only_a_resume_opens_a_second_one(first, start, source):
    start(first.pid, "startup")
    assert start(ME, source) == {}


def test_a_usual_resume_starts_no_program(start, monkeypatch):
    """The start of a session must not become slower for this."""
    start(DEAD, "startup")

    def none(*_, **__):
        raise AssertionError("a program was started")
    monkeypatch.setattr(plat, "run", none)
    monkeypatch.setattr(plat.subprocess, "Popen", none)
    assert start(ME) == {} and sl.read_entry(SID)["pid"] == ME and start(ME) == {}


def test_a_run_without_a_screen(first, start, monkeypatch):
    start(first.pid, "startup")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "sdk-cli")
    told = start(ME)
    assert "systemMessage" not in told and "`-p` run" in told["additionalContext"]


@pytest.mark.parametrize("env, words", [({"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, "`claude -p` run"), ({"CLAUDE_CODE_ENVIRONMENT_KIND": "bridge"}, "Remote Control")])
def test_the_first_one_may_have_no_terminal(first, start, monkeypatch, env, words):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    start(first.pid, "startup")
    for name in env:
        monkeypatch.delenv(name)
    assert words in start(ME)["systemMessage"]


def test_who_is_left_stays_known(first, start):
    """He closes the second one and opens the conversation again later: the first one is still there."""
    start(first.pid, "startup")
    start(ME)
    start(ME, "prompt_input_exit", mode="end", reason="prompt_input_exit")
    assert sl.read_entry(SID)["pid"] == first.pid
    assert "open twice" in start(ME)["additionalContext"]
    start(first.pid, mode="end", reason="other")  # now the first one ends
    assert sl.read_entry(SID)["pid"] == ME
    start(ME, mode="end", reason="other")
    assert sl.read_entry(SID) is None


def test_a_second_one_that_crashed_is_not_brought_back_beside_the_first(first, start):
    start(first.pid, "startup")
    start(ME)
    sl.write_entry({**sl.read_entry(SID), "pid": DEAD})
    kinds = sl.classify(7200)
    assert [e["sid"] for e in kinds["live"]] == [SID] and not kinds["eligible"]
    assert f"process {first.pid}" in start(ME)["additionalContext"]


def test_a_compaction_does_not_forget_the_other_one(first, start):
    start(first.pid, "startup")
    start(ME)
    start(ME, "compact")
    start(ME, mode="end", reason="other")
    assert sl.read_entry(SID)["pid"] == first.pid


@pytest.mark.skipif(not shutil.which("tmux"), reason="tmux is not installed")
def test_a_window_of_tmux_is_named_with_the_command_that_shows_it(start, tmp_path, monkeypatch):
    """The restore opens the session in a tmux window that nobody looks at. A real server, in a folder of its own."""
    (tmp_path / "t").mkdir()
    monkeypatch.setenv("TMUX_TMPDIR", str(tmp_path / "t"))
    try:
        subprocess.run(["tmux", "-f", "/dev/null", "new-session", "-d", "-s", "my claude", "sleep 60"], check=True)
        subprocess.run(["tmux", "new-window", "-d", "-t", "=my claude:", "sleep 60"], check=True)
        pane, pid = subprocess.run(["tmux", "display-message", "-p", "-t", "=my claude:1", "#{pane_id} #{pane_pid}"], capture_output=True, text=True, check=True).stdout.split()
        monkeypatch.setenv("TMUX_PANE", pane)
        time.sleep(0.1)
        start(pid, "startup")
        monkeypatch.delenv("TMUX_PANE")
        assert "the tmux window my claude:1 (`tmux attach -t 'my claude:1'` shows it)" in start(ME)["systemMessage"]
        monkeypatch.setenv("TMUX_PANE", "%0")  # he sits in tmux himself, where `attach` is refused
        start(pid, "startup")
        assert "in another terminal" in start(ME)["systemMessage"]  # %0 is not the pane that this process is in
        monkeypatch.setenv("TMUX_PANE", pane)
        start(pid, "startup")
        assert "tmux switch-client -t 'my claude:1'" in start(ME)["systemMessage"]
    finally:
        subprocess.run(["tmux", "kill-server"], check=False, capture_output=True)
