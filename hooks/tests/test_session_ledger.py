"""hooks/session-ledger.py: which sessions are alive, and which died without a SessionEnd so that restore_sessions.py may bring them back."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_HOOKS))
from lib import platform as plat  # noqa: E402

_spec = importlib.util.spec_from_file_location("session_ledger_under_test", _HOOKS / "session-ledger.py")
sl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sl)

DEAD_PID = 4190000
ZERO_BOOT = "00000000-0000-0000-0000-000000000000"
S1 = "5f0c3a3e-1d2b-4c5d-9e8f-0a1b2c3d4e5f"  # Claude Code session ids are UUIDs; anything else is a fixture
posix_ledger = pytest.mark.skipif(plat.IS_WINDOWS, reason="the ledger writes nothing on Windows")


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_PID", "4242")
    for k in ("CLAUDE_HOOK_DOCTOR", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_ENVIRONMENT_KIND"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path / "state"


def _main(argv, payload) -> None:
    """Runs the link; whatever happens it answers {} and exit 0."""
    old, sys.stdin = sys.stdin, io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))
    try:
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc = sl.main(argv)
    finally:
        sys.stdin = old
    assert rc == 0 and json.loads(buf.getvalue()) == {}


def _entry(state: Path, sid: str):
    p = state / "live-sessions" / f"{sid}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _start(tmp_path, sid=S1, source="startup"):
    _main(["start"], {"session_id": sid, "source": source, "cwd": str(tmp_path), "transcript_path": str(tmp_path / "t.jsonl")})


def _end(sid=S1, reason="other"):
    _main(["end"], {"session_id": sid, "reason": reason})


@posix_ledger
def test_start_writes_the_entry(tmp_path, state):
    _start(tmp_path)
    e = _entry(state, S1)
    assert {"sid", "pid", "cwd", "transcript", "tmux", "scope", "kind", "started", "seen", "ended", "restores"} <= set(e)
    assert e["pid"] == 4242 and e["ended"] is None and e["restores"] == [] and e["cwd"] == str(tmp_path)
    assert e["started"] == e["seen"] and e["kind"] == "terminal"
    assert e["boot_id"] == plat.boot_id()
    assert [p.name for p in (state / "live-sessions").iterdir()] == [f"{S1}.json"]  # no temp file is left


@posix_ledger
def test_a_resume_keeps_the_start_and_refreshes_the_rest(tmp_path, state, monkeypatch):
    monkeypatch.setattr(sl, "_now", lambda: 1000)
    _start(tmp_path)
    sl.amend(S1, {}, restores=[1400])
    monkeypatch.setattr(sl, "_now", lambda: 1500)
    monkeypatch.setenv("CLAUDE_PID", "7")
    _start(tmp_path, source="resume")
    e = _entry(state, S1)
    assert (e["started"], e["seen"], e["pid"], e["restores"]) == (1000, 1500, 7, [1400])


@pytest.mark.parametrize("sid", ["doctor-fixture", "verify-hookrt-r2-ss2", "s1", "5f0c3a3e-1d2b-4c5d-9e8f"])
def test_other_ids_never_enter_the_ledger(tmp_path, state, sid):
    _start(tmp_path, sid=sid)
    assert not list((state / "live-sessions").glob("*.json"))


@posix_ledger
def test_an_uppercase_uuid_counts(tmp_path, state):
    _start(tmp_path, sid=S1.upper())
    assert _entry(state, S1.upper())["sid"] == S1.upper()


def test_doctor_garbage_and_windows_write_nothing(tmp_path, state, monkeypatch):
    for argv in (["start"], ["end"]):
        _main(argv, "not json")
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    _start(tmp_path)
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR")
    monkeypatch.setattr(sl.plat, "IS_WINDOWS", True)
    _start(tmp_path)
    _end()
    assert _entry(state, S1) is None


@posix_ledger
def test_end_removes_the_entry(tmp_path, state, monkeypatch):
    _start(tmp_path)
    _end()
    assert _entry(state, S1) is None
    _end("nope")

    _start(tmp_path)

    def busy(path):
        raise OSError("busy")
    monkeypatch.setattr(sl, "_unlink", busy)
    _end()
    assert isinstance(_entry(state, S1)["ended"], int)


@posix_ledger
def test_the_end_of_a_second_copy_does_not_hide_the_first(tmp_path, state, monkeypatch):
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))
    _start(tmp_path)
    monkeypatch.setenv("CLAUDE_PID", str(DEAD_PID))
    _end(reason="prompt_input_exit")
    assert _entry(state, S1)["pid"] == os.getpid()
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))
    _end()
    assert _entry(state, S1) is None


@posix_ledger
def test_a_session_that_the_guard_stopped_stays_known_until_it_is_back(tmp_path, state, monkeypatch):
    monkeypatch.setenv("CLAUDE_PID", str(DEAD_PID))
    _start(tmp_path)
    sl.mark_file(S1).write_text("idle", encoding="utf-8")
    limit = state / f"{S1}.stop-failure.json"
    limit.write_text("{}", encoding="utf-8")
    _end()
    assert limit.exists()
    limit.unlink()
    monkeypatch.setattr(sl, "_now", lambda: 10 ** 10)  # however long it was idle
    assert _entry(state, S1)["ended"] is None and _sids()["eligible"] == [S1]
    _start(tmp_path, source="resume")
    assert sl.stop_mark(S1) == ""
    _end()  # the next end is a normal one
    assert _entry(state, S1) is None
    _start(tmp_path)
    sl.mark_file(S1).write_text("idle", encoding="utf-8")
    _end(reason="prompt_input_exit")  # he closed it himself in that moment
    assert _entry(state, S1) is None and sl.stop_mark(S1) == ""


@posix_ledger
def test_a_session_without_a_status_line_counts_by_its_transcript(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("{}", encoding="utf-8")
    _hand("served", started=100, seen=100, transcript=str(t))
    assert _sids()["eligible"] == ["served"]
    os.utime(t, (200, 200))
    assert _sids()["stale"] == ["served"]


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("reason, systemd, logind, kept", [
    ("prompt_input_exit", "stopping", "b true", False), ("clear", "running", "b false", False),
    ("other", "degraded", "b false", False),  # he closed the window
    ("other", "stopping", "b true", True), ("other", "", "", True),  # the PC shuts down, which closes every window too
    ("other", "running", "b true", True)])  # the desktop does that first, while systemd still runs
def test_a_saved_limit_stop_goes_with_the_session_he_closes_but_not_when_the_pc_shuts_down(tmp_path, state, monkeypatch, reason, systemd, logind, kept, windows):
    monkeypatch.setattr(sl.plat, "IS_WINDOWS", windows or plat.IS_WINDOWS)
    _start(tmp_path)
    state.mkdir(exist_ok=True)
    stop = state / f"{S1}.stop-failure.json"
    stop.write_text("{}", encoding="utf-8")
    said = {"systemctl": systemd, "busctl": logind}
    monkeypatch.setattr(sl.shutil, "which", lambda name: name)
    monkeypatch.setattr(sl.subprocess, "run", lambda cmd, **_: subprocess.CompletedProcess(cmd, 0, said.get(cmd[0], "") + "\n", ""))
    _end(reason=reason)
    assert stop.exists() is kept


def _hand(sid, **over):
    e = {"sid": sid, "pid": DEAD_PID, "cwd": "/tmp", "started": sl._now() - 100, "seen": sl._now() - 100, "ended": None}
    assert sl.write_entry({**e, **over})


def _sids(max_age=7200, now=None) -> dict:
    return {k: [e["sid"] for e in v] for k, v in sl.classify(max_age, now=now).items()}


def test_classify():
    now = sl._now()
    _hand("late", started=now - 10, seen=None)
    _hand("early", started=now - 500, seen=None)
    _hand("beat", started=now - 20000, seen=now - 60)  # an old session that was active a minute ago
    _hand("old", started=now - 10000, seen=None)
    _hand("live", pid=os.getpid())
    _hand("done", ended=now - 5)
    _hand("print", kind="print")  # a `-p` run that died: nobody waits for it
    g = _sids()
    assert g["eligible"] == ["beat", "early", "late"]
    assert sorted(g["stale"]) == ["old", "print"]
    assert (g["live"], g["ended"]) == (["live"], ["done"])


def test_the_age_limit_is_inclusive():
    now = 10_000_000
    _hand("edge", started=now - 7200, seen=None)
    _hand("over", started=now - 7201, seen=None)
    g = _sids(now=now)
    assert (g["eligible"], g["stale"]) == (["edge"], ["over"])


@pytest.mark.skipif(plat.boot_id() is None, reason="no boot id on this platform")
def test_a_pid_from_another_boot_is_dead():
    _hand("rb", pid=os.getpid(), boot_id=ZERO_BOOT)
    g = _sids()
    assert g["eligible"] == ["rb"] and g["live"] == []


def test_amend_keeps_the_entry_and_makes_one_for_a_closed_session(state):
    _hand("m", cwd="/x")
    sl.amend("m", {"cwd": "/y"}, restores=[5])
    assert (_entry(state, "m")["restores"], _entry(state, "m")["cwd"]) == ([5], "/x")
    sl.amend("closed", {"cwd": "/y", "transcript": "/t"}, restores=[5])
    e = _entry(state, "closed")
    assert (e["cwd"], e["transcript"], e["restores"]) == ("/y", "/t", [5]) and _sids()["ended"] == ["closed"]
