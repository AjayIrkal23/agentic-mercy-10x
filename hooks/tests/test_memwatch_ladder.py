"""lib/memwatch_ladder.py: what the memory guard does at `crit`, and in which order. Which process may go: test_memwatch_victims.py."""
from __future__ import annotations

import json
import time

import pytest

from memguard import CFG, FIX, NOWHERE, SESSION, Ladder, env, events, guard, kills, ladder, levels, local, once, p, session  # noqa: F401 (env is a fixture)

DEC22 = json.loads((FIX / "memory-curves.json").read_text(encoding="utf-8"))["crash_2026_12_22"]
TABS = [p(500, "firefox", 1, 800, cmd="/usr/lib/firefox/firefox"), *(p(600 + i, "Isolated Web Co", 500, 900 - i * 100) for i in range(6))]


def replay(pressure: float) -> list[tuple]:
    """The first minute of that day as recorded, with a guard that looks every five seconds. After it the recording is no use, because the PC
    was already standing still; the workers go on growing at the pace they had, 42 MB a second each. What the guard stops gives its memory back.
    One tuple per look: seconds, MB available, what was stopped."""
    out, level, since, kp, sizes, free = [], "ok", 0.0, {}, {}, 0
    lad = ladder([p(201 + i, "node (vitest 1)", 1, 1) for i in range(4)])
    for t in range(0, 300, 5):
        if t <= DEC22[3][0]:
            a, b = next((a, b) for a, b in zip(DEC22, DEC22[1:]) if a[0] <= t < b[0])
            f = (t - a[0]) / (b[0] - a[0])
            free, sizes = round(a[1] + f * (b[1] - a[1])), {i: round(x + f * (y - x)) for i, (x, y) in enumerate(zip(a[3], b[3]))}
        else:
            free, sizes = free - 5 * 42 * len(sizes), {i: mb + 5 * 42 for i, mb in sizes.items()}
        s = {"mem_available_mb": free, "swap_free_pct": 0.0 if t > 41 else 5.0, "psi_some_avg10": pressure}
        new = levels.decide_level(s, level, since, CFG, 1e6 + t)
        level, since = new, 1e6 + t if new != level else since
        kp, actions = lad.step(1e6 + t, level, s, [p(201 + i, "node (vitest 1)", 1, mb) for i, mb in sizes.items()], [], kp)
        stopped = [act[1]["pid"] - 201 for act in actions if act[0] == "kill"]
        out.append((t, free, stopped))
        free += sum(sizes.pop(i) for i in stopped)
    return out


@pytest.mark.parametrize("pressure", [0.0, 30.0])  # nobody recorded the pressure of these minutes: it must not matter
def test_the_crash_of_2026_12_22_is_stopped_before_the_pc_stands_still(pressure):
    looks = replay(pressure)
    assert next(t for t, _, stopped in looks if stopped) < DEC22[4][0]  # from then on it stood still, with 314 MB left
    assert min(free for _, free, _ in looks) > 400 and sum(len(stopped) for *_, stopped in looks) == 4 and looks[-1][1] > 10000
    assert min(free for _, free, _ in looks[:next(i for i, x in enumerate(looks) if x[2])]) < 4600  # nothing was stopped while there was room


def test_stage_1_stops_our_own_index_builders_only(env):
    _, ev = once(env, "proc-crit", "--dry-run")
    assert [e["unit"] for e in ev if e["kind"] == "shed"] == ["claude-index-graphify-ab12cd34.scope"] and not [e for e in ev if e["kind"] == "kill"]
    assert not [e for e in once(env / "root", "proc-crit", "--dry-run", local_cfg=local(env, shed_mode="none"))[1] if e["kind"] == "shed"]


def test_with_almost_nothing_left_the_largest_tab_goes_at_once(env):
    st, ev = once(env, "proc-kill", "--dry-run")
    assert [(e["stage"], e["victim"], e["pid"]) for e in ev if e["kind"] == "kill"] == [(2, "Isolated Web Co", 301)] and st["kill_policy"]["stage"] == 2


@pytest.mark.parametrize("age, stage", [(25, 2), (5, 1)])
def test_otherwise_it_waits_twenty_seconds(env, age, stage):
    now = time.time()
    (env / "s.json").write_text(json.dumps({"ts": now, "level": "crit", "kill_policy": {"stage": 1, "crit_since": now - age}}), encoding="utf-8")
    assert once(env, "proc-crit", "--dry-run")[0]["kill_policy"]["stage"] == stage


def test_one_process_every_ten_seconds():
    lad, kp, got = ladder(TABS), {}, []
    for t in (0, 3, 6, 11, 14, 22):
        kp, actions = lad.step(1e6 + t, "crit", {"mem_available_mb": 300}, TABS, [], kp)
        got += [(t, a[1]["pid"]) for a in actions]
    assert got == [(0, 600), (11, 601), (22, 602)]


def test_nothing_under_a_hundred_mb_is_stopped():
    small = [TABS[0], p(600, "Isolated Web Co", 500, 99), p(601, "Isolated Web Co", 500, 101)]
    assert kills(ladder(small), small) == [601]


def test_when_the_memory_is_back_nobody_else_is_stopped_although_the_level_still_says_crit():
    """One dip below the line, then 3 GB free. The level holds for a minute, so that it does not flicker."""
    lad, level, since, kp, procs, got = ladder(TABS), "ok", 0.0, {}, list(TABS), []
    for t in range(0, 95, 5):
        s = {"mem_available_mb": 2000 if t <= 20 else 3000, "psi_some_avg10": 2.0, "swap_free_pct": 100.0}
        new = levels.decide_level(s, level, since, CFG, 1e6 + t)
        level, since = new, 1e6 + t if new != level else since
        kp, actions = lad.step(1e6 + t, level, s, procs, [], kp)
        got += [a[1]["pid"] for a in actions]
        procs = [q for q in procs if q["pid"] not in got]
    assert level == "crit" and got == [600] and kp["stage2_since"] is None


def test_pressure_alone_stops_nobody():
    """With 12 GB free the old rule stopped twelve tabs in two minutes, because a test filled a small group of its own."""
    s = {"mem_available_mb": 12000, "psi_some_avg10": 45.0, "swap_free_pct": 37.0}
    assert levels.decide_level(s, "ok", 0, CFG, 1e6) == "ok" and kills(ladder(TABS), TABS, 300, s) == []


def test_stage_3_comes_last_and_takes_the_session_that_was_idle_for_longest(env):
    now = 1e6
    procs = [*SESSION, *(p(pid, "claude", 50, 600) for pid in (110, 120, 130)), TABS[1]]
    entries = [session(env, "working", 110, 5, now), session(env, "an-hour", 120, 3600, now), session(env, "a-day", 130, 86400, now)]
    lad, kp, got = ladder(procs), {}, []
    for t in range(0, 90, 5):
        kp, actions = lad.step(now + t, "crit", {"mem_available_mb": 300 if t < 5 else 2000}, procs, entries, kp)
        got += [(a[0], a[1].get("sid") or a[1]["pid"], t) for a in actions]
        procs = [q for q in procs if q["pid"] not in [g[1] for g in got]]
    assert [g[:2] for g in got] == [("kill", 600), ("stop-session", "a-day"), ("stop-session", "an-hour")] and got[1][2] >= 40


def test_he_can_switch_it_off(env):
    _, ev = once(env, "proc-kill", local_cfg=local(env, kill_policy={"enabled": False}), kill=lambda *a: 1 / 0, run=lambda *a, **k: 1 / 0)
    assert [e["kind"] for e in ev] == ["tier"]


def test_a_local_file_that_says_nothing_about_it_does_not_switch_it_on(env):
    cfg = json.loads(json.dumps(CFG))
    cfg["kill_policy"]["enabled"] = False
    assert Ladder(cfg, "/nonexistent", NOWHERE).kp["enabled"] is False
    assert Ladder(cfg, "/nonexistent", local(env, kill_policy={"enabled": True})).kp["enabled"] is True


def test_timers_from_before_a_long_break_do_not_count(env):
    old = time.time() - 86400
    (env / "s.json").write_text(json.dumps({"ts": old, "level": "crit", "shed": ["claude-index-x.scope"],
                                            "kill_policy": {"stage": 2, "crit_since": old, "stage2_since": old}}), encoding="utf-8")
    st, ev = once(env, "proc-crit", "--dry-run")
    assert st["kill_policy"]["stage"] == 1 and not [e for e in ev if e["kind"] == "kill"]
