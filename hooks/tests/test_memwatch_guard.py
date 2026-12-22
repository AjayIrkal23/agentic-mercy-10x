"""hooks/tools/memwatch.py and lib/memwatch_actions.py: one look, what it writes down and says, how a session is stopped, and what brings it back."""
from __future__ import annotations

import json
import shlex
import signal
import sys
import time
from types import SimpleNamespace

import pytest

from memguard import FIX, NOW, env, events, guard, local, mw, once, p, plat, session  # noqa: F401 (env is a fixture)
from lib import memwatch_actions
from lib import memwatch_state as mws

LEDGER = "state/live-sessions"


def live(env, monkeypatch, **seams):  # noqa: F811
    """A guard that acts like the service, with everything it does written down in `did`."""
    did: list = []
    monkeypatch.setattr(memwatch_actions.threading, "Timer", lambda delay, fn: SimpleNamespace(start=lambda: did.append(("later", delay))))
    g = guard(env, **{"run": lambda cmd, **_: did.append(cmd) or SimpleNamespace(returncode=0, stdout=""), "kill": lambda pid, sig: did.append((pid, sig)),
                      "notify": lambda title, text, urgency: did.append(text), "spawn": lambda cmd: did.append(cmd[1:]), **seams})
    g.live, g.once = True, False
    return g, did


def test_one_look_writes_the_state_and_each_change_once(env):
    st, ev = once(env, "proc-crit", "--dry-run")
    assert st["level"] == "crit" and st["schema"] == 1 and st["kill_policy"]["stage"] >= 1 and [t["name"] for t in st["top"][:2]] == ["python3", "node"]
    assert [(e["from"], e["to"]) for e in ev if e["kind"] == "tier"] == [("ok", "crit")] and len(once(env, "proc-crit", "--dry-run")[1]) == len(ev)


@pytest.mark.parametrize("tree, want", [("proc-ok", "ok"), ("proc-warn", "warn"), ("proc-crit", "crit")])
def test_the_levels_of_the_made_up_machines(env, tree, want):
    assert once(env, tree, "--dry-run")[0]["level"] == want


def test_where_the_system_does_not_say_how_much_is_free(env, monkeypatch, capsys):
    (env / "empty").mkdir()
    assert mw.main(["--once", "--proc-root", str(env / "empty"), "--state", str(env / "s.json")]) == 0
    assert json.loads((env / "s.json").read_text(encoding="utf-8"))["unsupported"] is True
    monkeypatch.setattr(plat, "IS_WINDOWS", True)
    assert mw.main(["--once"]) == 0 and "unsupported" in capsys.readouterr().out and mws.read(stale_s=60).unsupported


def test_old_journal_lines_from_a_command(env, monkeypatch, capsys):
    def py(code, *args):
        return shlex.join([sys.executable, "-c", code, *map(str, args)])
    cat = py("import sys; sys.stdout.write(open(sys.argv[1], encoding='utf-8').read())", FIX / "journal" / "oomd.json")
    assert [e["source"] for e in once(env, "proc-ok", "--journal-cmd", cat)[1]] == ["oomd"]
    (env / "e.jsonl").unlink()
    assert once(env, "proc-ok", "--journal-cmd", py("raise SystemExit(1)"))[1] == [] and "rc=1" in capsys.readouterr().err
    monkeypatch.setattr(mw, "JOURNAL_CMD_TIMEOUT", 1.0)
    began = time.monotonic()
    assert once(env, "proc-ok", "--journal-cmd", py("import time; time.sleep(30)"))[0]["level"] == "ok" and time.monotonic() - began < 15


def test_he_hears_of_a_change_and_of_a_kill_and_warnings_keep_the_quiet_hours(env, monkeypatch):
    g, did = live(env, monkeypatch)
    g.proc_root = str(FIX / "proc-warn")
    g.pass_once(NOW)
    g.pass_once(NOW + 1)
    assert len(did) == 1 and "warn" in did[0]
    noon = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))
    g.cfg["notify"] = {"quiet_hours": "11:00-13:00"}
    g.announce("warn", "w", "normal", noon)
    g.announce("crit", "c", "critical", noon)
    assert did[1:] == ["c"]


def test_a_stopped_process_is_written_down_with_its_folder_and_said(env, monkeypatch):
    g, did = live(env, monkeypatch)
    g.ladder.cwd, g.kp = lambda pid: "/x/server", {"last_kill_ts": 5.0}
    g.act([("kill", p(77, "node (vitest 1)", 1, 3000), 2)], NOW)
    row = events(env)[0]
    assert (row["ok"], row["cwd"], row["stage"]) == (True, "/x/server", 2) and did[0] == (77, signal.SIGTERM) and "node (vitest 1)" in did[-1]
    assert g.kp["last_kill_ts"] == 5.0


def test_a_refused_signal_is_no_success(env, monkeypatch):
    def refused(pid, sig):
        raise PermissionError(1, "Operation not permitted")
    g, did = live(env, monkeypatch, kill=refused)
    g.ladder.killed, g.kp = {77: NOW}, {"last_kill_ts": NOW}
    e = session(env, "s", 88)
    g.act([("kill", p(77, "x"), 2), ("stop-session", e)], NOW)
    assert [r["ok"] for r in events(env)] == [False, False] and did == []
    assert g.kp["last_kill_ts"] is None and 77 not in g.ladder.killed and not g.waiting()  # the next one may go at once; nothing has to come back


@pytest.mark.parametrize("scope, own", [("app-kitty-4242.scope", False), ("vscode-x.scope", False), ("claude-safe-123.scope", True), ("claude-123.scope", True)])
def test_stopping_a_session_marks_it_first_and_leaves_other_windows_alone(env, monkeypatch, scope, own):
    order = []
    g, did = live(env, monkeypatch, kill=lambda pid, sig: order.append((pid, g.waiting())))
    g.act([("stop-session", session(env, "s-idle", 777, scope=scope))], NOW)
    assert order == [(777, True)] and (env / LEDGER / "s-idle.stopped").read_text(encoding="utf-8") == "idle"
    assert (("later", 5.0) in did) is own and events(env)[0]["scope_stopped"] is own
    assert "s-idle" in did[-1] and "comes back" in did[-1]


@pytest.mark.parametrize("without", ["restore", "tmux"])
def test_it_promises_nothing_that_it_cannot_do(env, monkeypatch, without):
    settings = {"local_cfg": local(env, restore_enabled=False)} if without == "restore" else {}
    if without == "tmux":
        monkeypatch.setattr("lib.memwatch_actions.shutil.which", lambda name: None)
    g, did = live(env, monkeypatch, **settings)
    g.act([("stop-session", session(env, "s-idle", 777))], NOW)
    assert "comes back" not in did[-1] and "claude --resume s-idle" in did[-1] and not g.waiting()


def test_a_rehearsal_stops_shows_and_starts_nothing(env, monkeypatch):
    g, did = live(env, monkeypatch)
    g.dry, g.ok_since = True, 0.0
    g.act([("shed", "claude-index-x.scope"), ("kill", p(77, "sleep"), 2), ("stop-session", session(env, "s", 88))], NOW)
    (env / LEDGER / "s.stopped").write_text("idle", encoding="utf-8")
    assert g.bring_back([], NOW) is False and did == [] and [r["dry_run"] for r in events(env)] == [True] * 3


def kill_in(unit) -> list[dict]:
    return [{"kind": "kill", "source": "kernel", "pid": 5, "victim": "node", "unit": unit}]


@pytest.mark.parametrize("there_before, there_now, unit, comes_back", [
    (True, False, "claude-300.scope", True),
    (True, True, "claude-300.scope", False),    # only a test of the session was killed
    (False, False, "claude-300.scope", False),  # it had ended before, perhaps by himself
    (True, False, "app-other.scope", False)])
def test_a_session_that_the_memory_cost_has_to_come_back(env, monkeypatch, there_before, there_now, unit, comes_back):
    g, _ = live(env, monkeypatch)
    e = session(env, "s", 300)
    g.by_pid = {300: p(300, "claude")} if there_before else {}
    g.note_dead_sessions([e], NOW)
    g.by_pid = {300: p(300, "claude")} if there_now else {}
    g.ingest(kill_in(unit), NOW + 5, [e])
    g.note_dead_sessions([e], NOW + 5)
    assert g.waiting() is comes_back
    if comes_back:
        assert (env / LEDGER / "s.stopped").read_text(encoding="utf-8") == "killed"


def test_once_a_minute_and_only_when_memory_is_fine_the_restore_starts(env, monkeypatch):
    g, did = live(env, monkeypatch)
    script = str(env / "root" / "scripts" / "restore_sessions.py")
    g.ok_since = NOW - 61
    assert not g.bring_back([], NOW) and did == []  # nobody waits
    (env / "state" / "s.stop-failure.json").write_text(json.dumps({"sid": "s", "ts": NOW - 9000, "resume_at": NOW - 8000}), encoding="utf-8")
    assert not g.bring_back([], NOW + 30) and g.bring_back([], NOW + 60) and did == [[script, "--resume-after-limit"]]
    (env / LEDGER / "s.stopped").write_text("idle", encoding="utf-8")
    assert g.bring_back([], NOW + 120) and did[1:] == [[script]]
    g.ok_since = NOW + 170
    assert not g.bring_back([], NOW + 180)  # the memory has been fine for ten seconds only
    g.ok_since = None
    assert not g.bring_back([], NOW + 400) and len(did) == 2


def test_a_stopped_session_that_waits_for_a_limit_is_not_asked_for_every_minute(env, monkeypatch):
    g, did = live(env, monkeypatch)
    g.ok_since = NOW - 61
    (env / LEDGER / "s.stopped").write_text("idle", encoding="utf-8")
    stop = env / "state" / "s.stop-failure.json"
    stop.write_text(json.dumps({"sid": "s", "ts": NOW - 60, "resume_at": NOW + 86400}), encoding="utf-8")
    assert not g.bring_back([], NOW) and did == []
    stop.write_text(json.dumps({"sid": "s", "ts": NOW - 9000, "resume_at": NOW - 8000}), encoding="utf-8")
    assert g.bring_back([], NOW + 60)


def test_an_open_session_after_its_limit_needs_nobody(env, monkeypatch):
    g, did = live(env, monkeypatch)
    g.ok_since = NOW - 61
    monkeypatch.setattr(plat, "pid_alive", lambda pid: pid == 300)
    (env / "state" / "s.stop-failure.json").write_text(json.dumps({"sid": "s", "ts": NOW - 9000, "resume_at": NOW - 8000}), encoding="utf-8")
    assert not g.bring_back([session(env, "s", 300)], NOW) and did == []


def test_the_pane_he_looks_at(env, monkeypatch):
    g, _ = live(env, monkeypatch, run=lambda cmd, **_: SimpleNamespace(returncode=0, stdout="4711\n" if "session_attached" in cmd[-1] else ""))
    assert g.fg_pid() == 4711
    g.run = lambda cmd, **_: SimpleNamespace(returncode=0, stdout="\n")  # nobody has the tmux session open
    assert g.fg_pid() is None


def test_the_service_goes_on_after_a_bad_look(env, monkeypatch):
    g = guard(env)
    g.queue = SimpleNamespace(get_nowait=lambda: 1 / 0)
    monkeypatch.setattr(mw, "open_sessions", lambda folder: 1 / 0)
    ticks = iter(range(100))
    assert mw.run_loop(g, max_iterations=3, clock=lambda: NOW + next(ticks), sleep=lambda s: None) == 0 and g.iterations == 3
    assert json.loads((env / "s.json").read_text(encoding="utf-8"))["ts"] > NOW
