"""scripts/restore_sessions.py: which sessions come back, in what order, and what stops the run. Opening one is answered by the test
(`world.answers`: "" for "it is back", else the reason why not); that it works with Claude Code and tmux is shown in test_restore_real.py."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "hooks")]
import restore_sessions as rs  # noqa: E402
from lib import prompt_text, session_notices  # noqa: E402
from lib import platform as plat  # noqa: E402

NOW = 1_800_000_000
REAL_SID = rs._SID_OK
pytestmark = pytest.mark.skipif(plat.IS_WINDOWS, reason="tmux: not on Windows")


class World:
    def __init__(self, tmp: Path, mp):
        self.tmp, self.mp, self.state = tmp, mp, tmp / "state"
        (self.state / "live-sessions").mkdir(parents=True)
        self.answers, self.opened, self.sleeps, self.open_elsewhere, self.free = {}, [], [], set(), 20000
        mp.setenv("CLAUDE_HOOK_STATE_DIR", str(self.state))
        mp.setenv("CLAUDE_CONFIG_DIR", str(tmp / "config"))
        mp.setattr(rs, "_SID_OK", re.compile(r"^[a-z]\w{0,5}$|" + REAL_SID.pattern, re.I))  # short names read better here
        for module in (rs, rs._sl): mp.setattr(module, "_now", lambda: NOW)  # noqa: E701
        mp.setattr(rs, "_sleep", self.sleeps.append)
        mp.setattr(rs.shutil, "which", lambda name: f"/usr/bin/{name}")
        mp.setattr(rs.plat, "mem_probe", lambda: {"mem_available_mb": self.free, "mem_total_mb": 30669} if self.free else None)
        mp.setattr(rs.restore_launch, "running", lambda sid: sid in self.open_elsewhere)
        mp.setattr(rs.restore_launch, "bring_back", self.bring_back)

    def bring_back(self, sid, folder, prompt, **_):
        self.opened.append((sid, folder, prompt))
        why = self.answers.get(sid, "")
        why = why() if callable(why) else why
        if not why:  # what its SessionStart hook does
            self.ledger(sid, pid=os.getpid(), boot_id=plat.boot_id(), restores=self.entry(sid)["restores"])
        return why

    def ledger(self, sid, **over):
        """A session that was killed a hundred seconds ago, unless the test says otherwise."""
        e = {"sid": sid, "pid": 4190000, "cwd": str(self.tmp), "transcript": "", "kind": "terminal", "started": NOW - 100, "seen": NOW - 100, "ended": None,
             "restores": [], "boot_id": None, **over}
        (self.state / "live-sessions" / f"{sid}.json").write_text(json.dumps(e), encoding="utf-8")

    def entry(self, sid):
        return json.loads((self.state / "live-sessions" / f"{sid}.json").read_text(encoding="utf-8"))

    def stop(self, sid, ts, resume_at, **over) -> Path:
        """What hooks/stop-failure-log.py saves when a session stops on a usage limit."""
        f = self.state / f"{sid}.stop-failure.json"
        f.write_text(json.dumps({"sid": sid, "reason": "rate_limit", "ts": ts, "resume_at": resume_at, "cwd": str(self.tmp), "transcript": "", **over}), encoding="utf-8")
        return f

    def answered(self, *when) -> str:
        """A transcript in which a turn of Claude ended at these times."""
        t = self.tmp / "t.jsonl"
        stamp = [datetime.fromtimestamp(w, timezone.utc).isoformat() for w in when]
        t.write_text("".join(json.dumps({"type": "assistant", "timestamp": s, "message": {"stop_reason": "end_turn"}}) + "\n" for s in stamp), encoding="utf-8")
        return str(t)

    def tier(self, level, age=0):
        (self.state / "mem-pressure.json").write_text(json.dumps({"ts": NOW - age, "level": level}), encoding="utf-8")

    def events(self):
        f = self.state / "oomguard.events"
        return [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def run(self, *argv) -> dict:
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            assert rs.main(["--state-dir", str(self.state), *argv]) == 0
        out = json.loads(buf.getvalue())
        out["reasons"] = {p["sid"]: p["reason"] for p in out["plan"]}
        return out

    @property
    def sids(self):
        return [o[0] for o in self.opened]


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def test_killed_sessions_come_back_oldest_first_and_nothing_else(world):
    world.ledger("late", started=NOW - 50, seen=NOW - 50)
    world.ledger("early", started=NOW - 90000, seen=NOW - 60)  # an old session that was active a minute ago
    world.ledger("served", kind="bridge")
    world.ledger("old", started=NOW - 9000, seen=None)
    world.ledger("closed", ended=NOW - 10)
    world.ledger("batch", kind="print")  # a `-p` run: nobody waits for it
    world.mp.setattr(rs, "_SID_OK", re.compile(r"^(?!served)"))
    out = world.run()
    assert world.sids == ["early", "late"] and out["stopped_reason"] is None
    assert out["reasons"] == {"early": "ok", "late": "ok", "old": "stale", "batch": "stale", "closed": "ended", "served": "bad sid"}
    assert {o[2] for o in world.opened} == {rs.CONTINUE_PROMPT} and {o[1] for o in world.opened} == {str(world.tmp)}
    assert REAL_SID.match("5F0C3A3E-1d2b-4c5d-9e8f-0a1b2c3d4e5f") and not REAL_SID.match("doctor-fixture")
    assert world.run()["launched"] == 0 and len(world.opened) == 2  # they are open now


def test_the_service_of_version_5_can_still_start_it(world):
    """Its unit file stays until the installer's last steps; with an unknown flag this program gave up without a word."""
    world.ledger("a", started=NOW - 50, seen=NOW - 50)
    assert world.run("--only-if-ok", "--max-age", "7200", "--max", "6", "--per-window", "2")["launched"] == 1 and world.sids == ["a"]


def test_the_prompts_do_not_pass_for_his_words():
    assert prompt_text.is_machine_text(rs.CONTINUE_PROMPT) and prompt_text.is_machine_text(rs.LIMIT_PROMPT)


def test_a_session_that_does_not_answer_is_no_success(world):
    world.ledger("a")
    world.ledger("b")
    world.answers["a"] = "the program ended: No conversation found"
    out = world.run()
    assert (out["launched"], out["failed"], out["reasons"]["a"]) == (1, 1, "the program ended: No conversation found")
    assert [(e["sid"], e["ok"]) for e in world.events()] == [("a", False), ("b", True)]
    said, _ = session_notices.memory_guard()
    assert "1 session not restored" in said and world.tmp.name[:30] in said and "No conversation found" in said and "1 session restored" in said
    assert (rs._sl.stop_mark("a"), rs._sl.stop_mark("b")) == ("killed", "")  # the guard asks for it once more
    rs._sl.amend("a", {}, restores=[NOW - 4000, NOW - 900])
    world.run()
    assert "No conversation found" in world.events()[-1]["why"] and rs._sl.stop_mark("a") == ""  # the reason, also when it gives up


def test_the_next_one_starts_a_while_after_the_last_and_only_with_free_memory(world):
    for sid in "abc":
        world.ledger(sid)
    world.answers["b"] = lambda: world.tier("warn") or ""
    out = world.run("--stagger", "7")
    assert world.sids == ["a", "b"] and world.sleeps == [7, 7] and out["stopped_reason"] == "tier warn after 2"


def test_no_start_under_memory_pressure_but_an_old_level_does_not_count(world):
    world.ledger("a")
    for level in ("warn", "crit"):
        world.tier(level)
        assert world.run()["stopped_reason"] == f"tier {level} after 0"
    world.tier("crit", age=120)
    assert world.run()["launched"] == 1


def test_a_session_needs_room_and_what_does_not_fit_now_is_left_for_the_guard(world):
    """With its tool servers a session takes about 2 GB. Without pressure 3 GB free are no warning yet, but one more session would make them one."""
    for sid in "abc":
        world.ledger(sid)
    world.answers["a"] = lambda: setattr(world, "free", 3000) or ""
    out = world.run()
    assert world.sids == ["a"] and out["stopped_reason"] == "only 3000 MB free"
    assert [rs._sl.stop_mark(sid) for sid in "abc"] == ["", "killed", "killed"]  # the guard asks every minute while there are such marks
    world.free = None  # the system does not say
    assert world.run()["launched"] == 2 and world.sids == ["a", "b", "c"]


def test_the_caps_per_run_and_per_hour(world):
    for sid in "abcd":
        world.ledger(sid)
    assert world.run("--max", "3")["stopped_reason"] == "max 3" and world.sids == ["a", "b", "c"] and rs._sl.stop_mark("d") == "killed"
    assert world.run("--max", "3")["stopped_reason"] == "hourly cap 3" and len(world.sids) == 3
    cursor = world.state / "restore.cursor"
    cursor.write_text(json.dumps({"launches": [NOW - 4000] * 6}), encoding="utf-8")
    assert world.run("--max", "3")["launched"] == 1 and json.loads(cursor.read_text(encoding="utf-8"))["launches"] == [NOW]


def test_a_session_that_dies_each_time_is_left_alone_and_that_is_said_once(world):
    world.ledger("a", restores=[NOW - 100])
    assert world.run()["reasons"]["a"] == "tried within the last ten minutes" and world.opened == []
    world.ledger("a", restores=[NOW - 4000, NOW - 1000], transcript=world.answered(NOW - 5000))
    for _ in range(2):
        assert "no turn has ended" in world.run()["reasons"]["a"]
    assert world.opened == [] and [e["ok"] for e in world.events()] == [False]
    world.ledger("a", restores=[NOW - 4000, NOW - 1000], transcript=world.answered(NOW - 500))  # it did real work since
    assert world.run()["launched"] == 1 and world.entry("a")["restores"] == [NOW - 4000, NOW - 1000, NOW]


def test_what_the_guard_stopped_as_idle_only_has_to_be_there_again(world):
    world.ledger("a", started=NOW - 90000, seen=NOW - 90000)
    rs._sl.mark_file("a").write_text("idle", encoding="utf-8")
    assert world.run()["launched"] == 1 and world.opened[0][2] == ""
    world.ledger("a", restores=[NOW - 4000, NOW - 1000])  # it keeps being stopped
    assert world.run()["launched"] == 0 and rs._sl.stop_mark("a") == ""


def test_no_second_copy_of_a_session_that_is_open_by_now(world):
    for sid in "abc":
        world.ledger(sid)
    world.answers["a"] = lambda: world.ledger("b", pid=os.getpid()) or world.open_elsewhere.add("c") or ""
    out = world.run()
    assert world.sids == ["a"] and out["reasons"]["b"] == out["reasons"]["c"] == "live"


def test_one_run_at_a_time(world):
    world.ledger("a")
    with plat.try_lock(world.state / "restore.lock") as mine:
        assert mine and world.run()["stopped_reason"] == "locked"
    assert world.run()["launched"] == 1


def test_a_dry_run_changes_nothing(world):
    world.ledger("a", started=NOW - 200)
    world.ledger("b")
    old = world.stop("c", ts=NOW - 86400 * 9, resume_at=NOW - 86400 * 2)
    before = {p: p.read_bytes() for p in world.state.rglob("*") if p.is_file()}
    out = world.run("--dry-run")
    assert [(p["sid"], p["action"]) for p in out["plan"]] == [("a", "launch"), ("b", "launch"), ("c", "skip")] and old.exists()
    assert world.opened == [] and {p: p.read_bytes() for p in world.state.rglob("*") if p.is_file()} == before


def test_what_switches_it_off(world):
    world.ledger("a")
    assert world.run("--flag-file", str(ROOT / "tests" / "fixtures" / "oomguard.off.json"))["stopped_reason"] == "flag_off"
    world.mp.setattr(rs.plat, "IS_WINDOWS", True)
    assert world.run()["stopped_reason"] == "unsupported"
    world.mp.setattr(rs.plat, "IS_WINDOWS", False)
    world.mp.setattr(rs.shutil, "which", lambda name: None)
    assert world.run()["stopped_reason"] == "no tmux" and world.opened == []


def test_a_limit_stop_waits_for_the_reset_and_then_goes_on_once(world):
    world.stop("closed", ts=NOW - 3600, resume_at=NOW + 3600)  # closed: no ledger entry is left
    world.ledger("shot")
    world.stop("shot", ts=NOW - 60, resume_at=NOW + 86400 * 3)
    assert world.run()["reasons"] == {"closed": "waits for the reset", "shot": "waits for the reset"}
    stop = world.stop("closed", ts=NOW - 7200, resume_at=NOW - 100)
    out = world.run("--resume-after-limit")
    assert world.opened == [("closed", str(world.tmp), rs.LIMIT_PROMPT)] and out["launched"] == 1 and not stop.exists()


def test_an_open_session_goes_on_by_itself_and_an_old_stop_is_forgotten(world):
    world.ledger("open", pid=os.getpid())
    still = world.stop("open", ts=NOW - 7200, resume_at=NOW - 3600)
    went = world.stop("went", ts=NOW - 7200, resume_at=NOW - 3600, transcript=world.answered(NOW - 1800))
    old = world.stop("old", ts=NOW - 86400 * 9, resume_at=NOW - 86400 * 2)
    assert world.run("--resume-after-limit")["launched"] == 0
    assert still.exists() and not went.exists() and not old.exists()


def test_a_limit_stop_that_never_comes_back_ends_after_two_tries(world):
    stop = world.stop("a", ts=NOW - 9000, resume_at=NOW - 8000)
    world.answers["a"] = "the program ended: without a word"
    assert world.run()["failed"] == 1 and stop.exists()  # a later run tries again
    for tried in ([NOW - 900], [NOW - 4000, NOW - 900]):
        world.ledger("a", ended=NOW - 9000, restores=tried)
        world.run()
    assert len(world.opened) == 2 and not stop.exists() and "no turn has ended" in world.events()[-1]["why"]
