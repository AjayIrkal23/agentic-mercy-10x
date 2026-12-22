"""lib/memwatch_sessions.py: which open session is idle, which one hangs, and which one a kill hit."""
from __future__ import annotations

import json
import os
import time

import pytest

from memguard import NOW, SESSION, env, ladder, p, plat, session, table  # noqa: F401 (env is a fixture)
from lib import memwatch_sample
from lib.memwatch_sessions import hit_by, idle_session, open_sessions, stuck_scan
from lib.turns import to_aware

SHELL = "/usr/bin/zsh -c source /h/.claude/shell-snapshots/snapshot-zsh-x.sh 2>/dev/null || true && eval"
STARVED = {"mem_available_mb": 300, "psi_some_avg10": 0.0, "swap_free_pct": 0.0}


@pytest.fixture
def pc(env):  # noqa: F811
    """`who(...)` is the session that stage 3 stops, with a second one beside it that worked a moment ago."""
    def who(*more, kind_of_first="claude", cmd=None, typed=0.0, fg_pid=None, **over):
        entries = [session(env, "quiet", 300, over.pop("quiet_s", 3600), NOW, **over), session(env, "busy", 400, 5, NOW)]
        procs = [*SESSION[:2], p(200, "zsh", 50, 5), p(210, "zsh", 50, 5), p(300, kind_of_first, 200, 600, cmd=cmd), p(400, "claude", 210, 600), *more]
        lad = ladder(procs)
        env_typed[300] = typed
        _, actions = lad.step(NOW, "crit", STARVED, procs, open_sessions(env / "state" / "live-sessions"), {}, fg_pid)
        assert len(entries) == 2
        return next((a[1]["sid"] for a in actions if a[0] == "stop-session"), None)
    env_typed: dict = {}
    who.typed = env_typed
    return who


@pytest.fixture(autouse=True)
def _typed(monkeypatch, request):
    if "pc" in request.fixturenames:
        typed = request.getfixturevalue("pc").typed
        monkeypatch.setattr("lib.memwatch_ladder.typed_at", lambda pid, root: typed.get(pid, 0.0))


def test_a_session_left_alone_is_idle_although_its_status_line_ticks(pc):
    """The status line writes `seen` every ten seconds. Measured by that, nobody was idle in 347 of 347 cases."""
    assert pc(seen=NOW - 3) == "quiet"


def test_a_session_whose_agents_work_is_not_idle(pc, env):  # noqa: F811
    agent = env / "quiet" / "subagents" / "workflows" / "wf_1" / "agent-1.jsonl"
    agent.parent.mkdir(parents=True)
    agent.write_text("{}", encoding="utf-8")
    os.utime(agent, (NOW - 60, NOW - 60))
    assert pc() is None
    os.utime(agent, (NOW - 3000, NOW - 3000))
    assert pc() == "quiet"


def test_a_session_with_a_running_command_is_not_idle(pc):
    assert pc(p(500, "zsh", 300, 5, cmd=f"{SHELL} 'npm run build'")) is None
    assert pc(p(500, "lean-ctx", 300, 5, cmd="/x/lean-ctx -c source /h/.claude/shell-snapshots/s.sh && eval 'sleep 9000'")) is None
    assert pc(p(500, "zsh", 300, 5, cmd=f"{SHELL} 'tail -n0 -F /h/.claude/state/oomguard.events'")) == "quiet"  # each session has this one
    assert pc(p(500, "node", 300, 90, cmd="npm exec @upstash/context7-mcp")) == "quiet"


def test_a_session_he_is_typing_in_is_not_idle(pc):
    assert pc(typed=NOW - 120) is None and pc(typed=NOW - 5000) == "quiet"


def test_the_session_in_the_pane_he_looks_at_is_left_alone(pc):
    assert pc(fg_pid=200) is None and pc(fg_pid=210) == "quiet"


def test_ten_minutes_are_the_limit(pc):
    assert pc(quiet_s=590) is None and pc(quiet_s=610) == "quiet"


def test_the_number_of_a_dead_session_in_another_program_is_no_session(pc):
    """After a crash the entries of the last start remain, and the process numbers begin again. The guard sent SIGTERM to a database."""
    assert pc(kind_of_first="mongod", cmd="mongod --dbpath /data", boot_id=None) is None
    assert pc(boot_id="an-earlier-start") is None


def test_only_a_session_that_would_come_back_is_stopped(pc):
    assert pc(kind="print") is None  # nobody brings a `-p` run back
    assert pc(restores=[NOW - 9000, NOW - 4000]) is None  # brought back twice without getting anywhere
    assert pc(transcript="/nonexistent/t.jsonl") is None
    assert pc(ended=5) is None


def test_the_session_that_worked_last_is_never_stopped(env):  # noqa: F811
    only = session(env, "only", 300, 86400, NOW)
    assert idle_session([only], NOW, 10, table(SESSION)) is None and idle_session([], NOW, 10, {}) is None


def test_an_old_entry_of_the_same_process_does_not_make_it_idle(env):  # noqa: F811
    now_one, old = session(env, "now", 300, 60, NOW), session(env, "old", 300, 90000, NOW)
    assert idle_session([now_one, old, session(env, "other", 400, 5, NOW)], NOW, 10, {}) is None


@pytest.mark.skipif(plat.IS_WINDOWS, reason="terminals of POSIX systems")
def test_the_terminal_says_when_he_typed(tmp_path):
    stdin = tmp_path / "7" / "fd" / "0"
    stdin.parent.mkdir(parents=True)
    assert memwatch_sample.typed_at(7, tmp_path) == 0.0
    stdin.symlink_to("/dev/null")
    assert memwatch_sample.typed_at(7, tmp_path) == 0.0
    stdin.unlink()
    ends = os.openpty()
    try:
        stdin.symlink_to(os.ttyname(ends[1]))
        assert abs(memwatch_sample.typed_at(7, tmp_path) - time.time()) < 60
    finally:
        for fd in ends:
            os.close(fd)


def test_a_command_that_runs_for_half_an_hour_is_reported(tmp_path):
    now, t = time.time(), tmp_path / "t.jsonl"
    call = {"timestamp": "2026-12-16T09:00:00Z", "message": {"content": [{"type": "tool_use", "name": "Bash", "id": "b1"}]}}
    began = to_aware("2026-12-16T09:00:00Z").timestamp()
    t.write_text(json.dumps(call) + "\n", encoding="utf-8")
    assert stuck_scan([{"sid": "s", "transcript": str(t)}], began + 1900) == [{"sid": "s", "since": began}]
    assert stuck_scan([{"sid": "s", "transcript": str(t)}], began + 60) == []
    with t.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"message": {"content": [{"type": "tool_result", "tool_use_id": "b1"}]}}) + "\n")
    assert stuck_scan([{"sid": "s", "transcript": str(t)}, {"sid": "gone", "transcript": None}], now) == []


@pytest.mark.parametrize("ev, want", [({"unit": "claude-300.scope"}, "s"), ({"pid": 300}, "s"), ({"pid": 510}, "s"), ({"pid": 600}, None),
                                      ({"unit": "app-x.scope"}, None), ({"unit": None, "pid": None}, None)])
def test_which_session_a_kill_hit(ev, want):
    procs = [*SESSION, p(300, "claude", 50), p(500, "zsh", 300), p(510, "node", 500), p(600, "node", 50)]
    hit = hit_by(ev, [{"sid": "s", "pid": 300, "scope": "claude-300.scope"}], table(procs))
    assert (hit or {}).get("sid") == want
