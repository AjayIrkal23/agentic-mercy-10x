"""lib/memwatch_clerk.py: a disk, a desktop and a systemctl that do not answer hold up no look at the memory and no signal."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from types import SimpleNamespace

from memguard import FIX, NOW, env, guard, mw, p, plat, session  # noqa: F401 (env is a fixture)
from lib import memwatch_state as mws
from lib.memwatch_clerk import MOST, Clerk


def test_the_memory_falls_while_nothing_else_answers(env, monkeypatch):  # noqa: F811
    """The service itself on a made-up machine. On 22 December a busy disk held up 62 looks, one of them for nine seconds; from the first kill to a frozen PC it was 13."""
    tree, signals, end = env / "proc", {}, threading.Event()
    shutil.copytree(FIX / "proc-ok", tree)
    for pid, name, unit in ((7001, "tsc", "x.scope"), (7002, "python3", "claude-index-x-1.scope")):
        (tree / str(pid)).mkdir()
        (tree / str(pid) / "status").write_text(f"Name:\t{name}\nPPid:\t1\nUid:\t1000\t1000\t1000\t1000\nVmRSS:\t3000000 kB\n", encoding="utf-8")
        (tree / str(pid) / "cgroup").write_text(f"0::/user.slice/{unit}\n", encoding="utf-8")
        (tree / str(pid) / "cmdline").write_bytes(name.encode() + b"\0-p\0.")

    def hangs(*_, **__):
        end.wait(120)
        return SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(mws, "write_atomic", hangs)
    monkeypatch.setattr(mws, "append_event", hangs)
    monkeypatch.setattr(mw, "psi_trigger", lambda root: None)
    monkeypatch.setattr(mw.shutil, "which", lambda name: None)  # no journal
    monkeypatch.setattr(plat, "pid_alive", lambda pid: False)
    g = guard(env, run=hangs, notify=hangs, spawn=hangs, kill=lambda pid, sig: signals.setdefault(pid, time.monotonic()))
    g.proc_root, g.live, g.once, g.cfg["interval_s"] = str(tree), True, False, 0.2
    g.ladder.proc_root = str(tree)
    loop = threading.Thread(target=mw.run_loop, args=(g,), daemon=True)
    loop.start()
    try:
        time.sleep(0.7)
        text = (tree / "meminfo").read_text(encoding="utf-8").split("\n")
        (tree / "new").write_text("\n".join("MemAvailable:   900000 kB" if line.startswith("MemAvailable") else line for line in text), encoding="utf-8")
        os.replace(tree / "new", tree / "meminfo")
        fell = time.monotonic()
        while len(signals) < 2 and time.monotonic() - fell < 30:
            time.sleep(0.02)
        assert set(signals) == {7001, 7002} and g.iterations > 3 and g.level == "crit"
    finally:
        end.set()
        g.stopping = True
        loop.join(20)
    assert not loop.is_alive()


def test_of_the_states_that_wait_only_the_newest_is_written():
    clerk, written, go = Clerk(print), [], threading.Event()
    clerk.start()
    clerk.do(go.wait, 20)
    for i in range(5):
        clerk.do(written.append, i, only_newest="state")
        clerk.do(written.append, f"event {i}")
    go.set()
    clerk.close(20)
    assert written == [4, *(f"event {i}" for i in range(5))] and not clerk.is_alive()


def test_a_job_that_fails_is_said_and_the_next_one_is_done():
    said: list = []
    clerk, done = Clerk(said.append), []
    clerk.do(lambda: 1 / 0)  # without the thread: at once, as in `--once`
    clerk.do(done.append, "now")
    assert done == ["now"] and "ZeroDivisionError" in said[0]
    clerk.start()
    clerk.do(lambda: 1 / 0)
    clerk.do(done.append, "later")
    clerk.close(20)
    assert done == ["now", "later"] and len(said) == 2


def test_a_disk_that_never_answers_costs_old_notices_first():
    clerk, never, did = Clerk(print), threading.Event(), []
    clerk.start()
    clerk.do(never.wait, 60)
    for i in range(1000):
        clerk.do(did.append, f"shown {i}", notice=True)
        clerk.do(did.append, "state", only_newest="state")
        if i % 10 == 0:
            clerk.do(did.append, f"row {i}")
    assert len(clerk._jobs) <= MOST
    never.set()
    clerk.close(20)
    assert [d for d in did if d.startswith("row")] == [f"row {i}" for i in range(0, 1000, 10)]  # every row of the log
    assert did[-1] == "shown 999" and "shown 0" not in did and did.count("state") == 1


def test_the_end_of_the_service_does_not_wait_for_a_dead_disk():
    clerk, never = Clerk(print), threading.Event()
    clerk.start()
    clerk.do(never.wait, 30)
    began = time.monotonic()
    clerk.close(0.2)
    assert time.monotonic() - began < 15
    never.set()


def test_an_index_builder_hears_it_at_once_and_systemd_ends_the_rest(env):  # noqa: F811
    order: list = []
    g = guard(env, run=lambda cmd, **_: order.append(cmd) or SimpleNamespace(returncode=0, stdout=""), kill=lambda pid, sig: order.append(pid))
    g.by_pid = {5: p(5, "python3", unit="claude-index-a.scope"), 6: p(6, "node", unit="claude-index-a.scope"), 7: p(7, "node", unit="claude-7.scope")}
    g.act([("shed", "claude-index-a.scope")], NOW)
    assert order == [5, 6, ["systemctl", "--user", "--no-block", "stop", "claude-index-a.scope"]]
    g.dry = True
    g.act([("shed", "claude-index-a.scope")], NOW)
    assert len(order) == 3


def test_a_session_that_he_ended_himself_after_a_kill_in_it_stays_closed(env):  # noqa: F811
    """The guard knows the sessions as they were at the last look, so it looks again before it marks one."""
    g, e = guard(env), session(env, "s", 300)
    g.by_pid = {300: p(300, "claude")}
    g.note_dead_sessions([e], NOW)
    g.by_pid, g.hit = {}, {"s": NOW}
    file = env / "state" / "live-sessions" / "s.json"
    file.write_text(json.dumps({**e, "ended": NOW + 3}), encoding="utf-8")
    g.note_dead_sessions([e], NOW + 5)
    assert not g.waiting()
    file.write_text(json.dumps(e), encoding="utf-8")
    g.hit = {"s": NOW}
    g.note_dead_sessions([e], NOW + 5)
    assert g.waiting()


def test_tmux_is_asked_only_when_a_session_may_have_to_go(env, monkeypatch):  # noqa: F811
    asked: list = []
    g = guard(env, "proc-crit", run=lambda cmd, **_: asked.append(cmd[0]) or SimpleNamespace(returncode=0, stdout=""), kill=lambda pid, sig: None, notify=lambda *a: None)
    g.live, g.once = True, False
    monkeypatch.setattr("lib.memwatch_actions.threading.Timer", lambda delay, fn: SimpleNamespace(start=lambda: None))
    g.pass_once(NOW)
    assert g.level == "crit" and "tmux" not in asked
    g.kp = {"stage": 2, "crit_since": NOW - 100, "stage2_since": NOW - 90, "last_kill_ts": NOW - 90}
    monkeypatch.setattr(g.ladder, "candidates", lambda *a, **k: [])
    g.pass_once(NOW + 5)
    assert "tmux" in asked
