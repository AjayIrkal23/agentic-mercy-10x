"""The daily run: once a day for all sessions, beside the user's work and never in its way."""
import datetime as dt
import json

import pytest


@pytest.fixture
def day(machine, monkeypatch):
    """The run as a session start begins it: no systemd, room in memory. ``day.done`` counts how often the work was done, and
    ``day.work()`` is the real one."""
    import daily
    monkeypatch.setenv("DAILY_ALLOW_TEST", "1")
    monkeypatch.setattr(daily, "_ROOT", machine.claude)
    machine.done, machine.low, machine.short, machine.work = 0, False, "", daily.work
    machine.said = lambda: json.loads(daily.summary_file().read_text(encoding="utf-8"))
    monkeypatch.setattr(daily.index_run, "obstacle", lambda need_mb: machine.short)
    monkeypatch.setattr(daily.index_run, "step_aside", lambda: setattr(machine, "low", True))
    monkeypatch.setattr(daily.plat, "systemd_user_bus", lambda: None)

    def work():
        machine.done += 1
        return {**daily.NOTHING, "changed": ["program rg: UPDATED 14 -> 15"], "log": []}
    monkeypatch.setattr(daily, "work", work)
    machine.last = lambda **ago: daily.summary_file().write_text(
        json.dumps({"at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(**ago)).isoformat(), "reported": True}), encoding="utf-8")
    return machine


def test_it_starts_once_a_day_and_only_for_the_installation(machine, monkeypatch):
    import daily
    now = dt.datetime.now(dt.timezone.utc)
    assert daily.due(now)
    daily.summary_file().write_text(json.dumps({"at": now.isoformat()}), encoding="utf-8")
    assert not daily.due(now + dt.timedelta(hours=23)) and daily.due(now + dt.timedelta(hours=24))
    monkeypatch.setattr(daily, "work", lambda: pytest.fail("a test or the doctor started the repair"))
    assert daily.main([]) == 0
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert daily.main([]) == 0  # this copy is not ~/.claude


def test_a_run_that_breaks_leaves_a_result(machine, monkeypatch):
    import daily
    monkeypatch.setattr(daily, "work", lambda: 1 / 0)
    daily.main(["--force"])
    said = json.loads(daily.summary_file().read_text(encoding="utf-8"))
    assert "ZeroDivisionError" in said["errors"][0] and said["reported"] is False


def test_it_works_once_at_low_priority_with_one_download_at_a_time(day):
    import os

    import daily
    os.environ["UV_CONCURRENT_BUILDS"] = "4"  # his own value stays
    daily.main([])
    daily.main([])  # the next session of the day
    assert day.done == 1 and day.low and day.said()["changed"]
    assert os.environ["UV_CONCURRENT_DOWNLOADS"] == os.environ["npm_config_maxsockets"] == "1" and os.environ["UV_CONCURRENT_BUILDS"] == "4"


@pytest.mark.parametrize("began, code, done, error", [
    (True, 0, 1, None),                  # the work was done inside
    (False, 1, 1, None),                 # no scope could be made: done without one
    (True, -9, 1, "ended from outside (code -9)")])  # it hit the limit: not once more without the limit
def test_with_systemd_it_has_a_scope_with_a_memory_limit(day, monkeypatch, began, code, done, error):
    import subprocess

    import daily
    monkeypatch.setattr(daily.plat, "systemd_user_bus", lambda: day.home / "bus")
    monkeypatch.setattr(daily.shutil, "which", lambda name: f"/usr/bin/{name}")
    seen = []

    def run(cmd, **_kw):
        seen.append(cmd)
        if began:
            daily.main(cmd[cmd.index("--inside"):])
        return subprocess.CompletedProcess(cmd, code, "", "")
    monkeypatch.setattr(daily.plat, "run", run)
    daily.main([])
    assert len(seen) == 1 and seen[0][0] == "systemd-run" and {"MemoryMax=2G", "MemorySwapMax=0"} <= set(seen[0])
    assert day.done == done and day.said()["errors"][:1] == ([] if error is None else [f"{error}; its limit is MemoryMax=2G"])


def test_it_waits_while_memory_is_short_and_says_so_once_after_a_week(day):
    import daily
    day.short = "memory: about 1000 MB needed, 400 MB free"
    day.last(days=2)
    daily.main([])
    assert day.done == 0 and day.said()["reported"] is True  # nothing to tell, and still due
    day.last(days=8)
    daily.main([])
    assert day.said()["errors"] == [f"not run for 8 days: {day.short}"] and day.said()["reported"] is False
    daily.summary_file().write_text(json.dumps({**day.said(), "reported": True}), encoding="utf-8")
    daily.main([])
    assert day.said()["reported"] is True
    day.short = ""
    daily.main([])
    assert day.done == 1 and "postponed" not in day.said()


@pytest.mark.parametrize("pressed, steps, again", [([True, True, False], 2, False), ([True] * 9, 1, True)])
def test_between_two_steps_it_stands_still_while_memory_is_short(day, monkeypatch, pressed, steps, again):
    import daily
    import doctor
    import osv
    import self_update
    import selfheal
    monkeypatch.setattr(daily, "PATIENCE_S", 0.2)
    monkeypatch.setattr(daily.time, "sleep", lambda s, wait=daily.time.sleep: wait(0.05))
    monkeypatch.setattr(daily.index_run, "pressed", lambda: pressed.pop(0) if len(pressed) > 1 else pressed[0])
    monkeypatch.setattr(self_update, "look", lambda *a, **k: "")
    monkeypatch.setattr(osv, "weekly", lambda emit: None)
    monkeypatch.setattr(doctor, "run", lambda **k: [])
    ran = []

    def run_pass(_target, emit, **_kw):
        for name in ("rg", "uv"):
            ran.append(name)
            emit("program", name, "UPDATED 1 -> 2")
    monkeypatch.setattr(selfheal, "run_pass", run_pass)
    out = day.work()
    assert len(ran) == steps and len(out["changed"]) == steps and out.get("later", False) is again


def test_a_failing_check_keeps_its_first_day_and_an_unread_release_is_not_lost(day, monkeypatch):
    import daily

    def run(update, *failing):
        day.said() and daily.summary_file().write_text(json.dumps({**day.said(), "at": "2026-01-01T00:00:00+00:00"}), encoding="utf-8")
        monkeypatch.setattr(daily, "work", lambda: {**daily.NOTHING, "update": update, "health": {"fail": [[n, "x"] for n in failing], "warn": 0}, "log": []})
        daily.main([])
        return day.said(), {row[0]: row[2] for row in day.said()["health"]["fail"]}
    day.last(days=2)
    first, since = run("v6.1.0 is ready", "settings")
    assert since == {"settings": first["at"]}
    first["health"]["fail"][0][2] = "the first day"
    daily.summary_file().write_text(json.dumps(first), encoding="utf-8")
    second, since = run("", "settings", "plugins")
    assert since == {"settings": "the first day", "plugins": second["at"]} and second["update"] == "v6.1.0 is ready"
    daily.summary_file().write_text(json.dumps({**second, "reported": True}), encoding="utf-8")
    assert run("")[0]["update"] == ""


def test_a_run_that_stopped_for_memory_stays_due(day, monkeypatch):
    import daily
    day.last(days=2)
    monkeypatch.setattr(daily, "work", lambda: {**daily.NOTHING, "changed": ["program rg: UPDATED"], "log": [], "later": True})
    daily.main([])
    assert daily.due(dt.datetime.now(dt.timezone.utc)) and day.said()["changed"] and "later" not in day.said()
