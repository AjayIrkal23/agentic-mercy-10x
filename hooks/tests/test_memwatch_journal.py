"""lib/memwatch_journal.py: what others killed. The lines in fixtures/journal are real ones with other names."""
from __future__ import annotations

import json
import queue
import sys

from memguard import FIX, NOW, env  # noqa: F401 (env is a fixture)
from lib.memwatch_journal import JournalReader, Kills, parse_journal_line, parse_journal_text

KERNEL = {"kind": "kill", "source": "kernel", "pid": 4242, "victim": "node", "rss_mb": 900, "unit": None}


def lines(name) -> list[dict]:
    return [json.loads(x) for x in (FIX / "journal" / name).read_text(encoding="utf-8").splitlines()]


def stopped(unit) -> dict:
    return {"kind": "stopped", "unit": unit}


def test_the_lines_of_the_kernel_of_oomd_and_of_the_users_systemd():
    kernel = lines("kernel.json")[0]
    assert parse_journal_line(kernel) == {"kind": "kill", "source": "kernel", "pid": 67860, "victim": "MainThread", "rss_mb": 3838, "unit": None}
    small = kernel["MESSAGE"].replace("MainThread", "node (vitest 4)").replace("Out of", "Memory cgroup out of")  # a scope at its own limit
    assert parse_journal_line({**kernel, "MESSAGE": small})["victim"] == "node (vitest 4)"
    oomd = parse_journal_line(lines("oomd.json")[0])
    assert (oomd["source"], oomd["unit"], oomd["victim"]) == ("oomd", "snap.firefox.firefox-1111.scope", None)
    unit, end = (parse_journal_line(x) for x in lines("user-manager.json"))
    assert (unit["source"], unit["unit"]) == ("user-manager", "ptyxis-spawn-aaaa.scope") and end == stopped("ptyxis-spawn-aaaa.scope")
    assert parse_journal_line({"SYSLOG_IDENTIFIER": "systemd", "MESSAGE": "Started foo.service"}) is None and parse_journal_text("not json\n[]\n") == []


def test_one_kill_that_is_told_three_times_is_one_kill():
    k, unit = Kills(), {4242: "claude-abc.scope"}  # the unit is known from the look before the process died
    assert len(k.rows([dict(KERNEL), dict(KERNEL)], NOW, unit)) == 1 and k.rows([dict(KERNEL)], NOW + 3, unit) == []


def test_a_scope_that_ends_after_a_kill_in_it_is_a_second_row_once():
    k = Kills()
    k.rows([dict(KERNEL)], NOW, {4242: "claude-abc.scope"})
    rows = k.rows([stopped("app-foo.scope"), stopped("claude-abc.scope"), stopped("claude-abc.scope")], NOW + 20, {})
    assert [(r["unit"], r["source"], r["victim"], r["ts"]) for r in rows] == [("claude-abc.scope", "user-manager", "node", NOW + 20)]
    assert k.rows([stopped("claude-abc.scope")], NOW + 40, {}) == [] and not [key for key in rows[0] if key.startswith("_")]


def test_a_scope_that_ends_by_itself_is_no_kill():
    assert Kills().rows([stopped("x.scope")], NOW, {}) == []
    k = Kills()
    k.rows([dict(KERNEL)], NOW, {4242: "claude-abc.scope"})
    assert k.rows([stopped("claude-abc.scope")], NOW + 61, {}) == []  # a minute later nobody connects the two


def test_the_scopes_of_our_own_tests_are_left_out():
    unit = "claude-test-oom-1.scope"
    assert Kills().rows([{"kind": "kill", "source": "user-manager", "unit": unit, "victim": None, "pid": None}, stopped(unit)], NOW, {}) == []


def oom_line(unit, pid=4242) -> dict:
    """What the kernel writes just before "Killed process": the scope of the process."""
    where = f"/user.slice/user-1000.slice/user@1000.service/app.slice/{unit}"
    return parse_journal_line({"_TRANSPORT": "kernel", "MESSAGE": f"oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset=user.slice,mems_allowed=0,oom_memcg={where},task_memcg={where},task=node,pid={pid},uid=1000"})


def test_the_kernel_says_in_which_scope_it_killed():
    """A process that lived less than five seconds was in no look."""
    assert oom_line("claude-7.scope") == {"kind": "where", "pid": 4242, "unit": "claude-7.scope"}
    k = Kills()
    assert k.rows([oom_line("claude-7.scope")], NOW, {}) == [] and [r["unit"] for r in k.rows([dict(KERNEL)], NOW, {})] == ["claude-7.scope"]


def test_a_check_at_its_own_limit_is_no_news():
    """The finish check caps the checks of a project and says so itself when one needs more. 29 notices in one day came from that."""
    unit = "claude-check-1701484-1.scope"
    told = {"kind": "kill", "source": "user-manager", "unit": unit, "victim": None, "pid": None}
    assert Kills().rows([oom_line(unit), dict(KERNEL), told, stopped(unit)], NOW, {}) == []


def test_the_reader_follows_a_command_and_ends_when_told():
    text = (FIX / "journal" / "oomd.json").read_text(encoding="utf-8")
    out: queue.Queue = queue.Queue()
    reader = JournalReader([sys.executable, "-c", f"import time; print({text!r}, flush=True); time.sleep(60)"], out)
    reader.start()
    assert out.get(timeout=20)["source"] == "oomd"
    reader.stop()
    reader.join(timeout=20)  # `join` calls Thread._stop: an attribute of that name broke it
    assert not reader.is_alive()
