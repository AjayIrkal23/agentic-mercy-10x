"""When a session that stopped on a usage limit may go on (hooks/lib/limit_resume.py) and what the StopFailure link saves for that."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import limit_resume as lr  # noqa: E402
from lib import platform as plat  # noqa: E402

NOW = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc).timestamp()  # a Wednesday, 14:30 in Asia/Kolkata


def _utc(*a) -> float:
    return datetime(*a, tzinfo=timezone.utc).timestamp()


def _has_tz() -> bool:
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo("Asia/Kolkata")
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.skipif(not _has_tz(), reason="no tz database here")
@pytest.mark.parametrize("text, want", [
    ("You've hit your weekly limit · resets Dec 19, 3:30pm (Asia/Kolkata)", _utc(2026, 12, 19, 10, 0)),
    ("You've hit your 5-hour limit · resets 6pm (Asia/Kolkata)", _utc(2026, 12, 16, 12, 30)),
    ("You've hit your weekly limit · resets 1:30am (Asia/Kolkata)", _utc(2026, 12, 16, 20, 0)),
])
def test_the_messages_he_really_got(text, want):
    assert lr.parse_reset(text, NOW) == want


@pytest.mark.parametrize("text, want", [
    ("resets 9:30am (UTC)", _utc(2026, 12, 16, 9, 30)),
    ("resets 8:00 (UTC)", _utc(2026, 12, 17, 8, 0)),
    ("resets Mon 5am (UTC)", _utc(2026, 12, 21, 5, 0)),
    ("resets Wed 5am (UTC)", _utc(2026, 12, 23, 5, 0)),
    ("resets Jan 2, 12am (UTC)", _utc(2027, 1, 2, 0, 0)),
    ("resets Dec 1, 5am (UTC)", None),
    ("resets Feb 31, 5am (UTC)", None),
    ("resets 9am (UTC)", NOW),  # in the minute of the reset: now, not tomorrow
    ("resets 8:55am (UTC)", _utc(2026, 12, 16, 8, 55)),  # a limit that was noticed late
    ("resets Wed 9am (UTC)", NOW),
    ("resets 8:30am (UTC)", _utc(2026, 12, 17, 8, 30)),
    ("resets 25:00 (UTC)", None),
    ("something else went wrong", None),
    ("", None),
])
def test_other_forms(text, want):
    assert lr.parse_reset(text, NOW) == want


def _row(**over) -> str:
    return json.dumps({"type": "assistant", "timestamp": "2026-12-16T08:59:00Z", **over}) + "\n"


def test_only_an_answer_after_the_stop_means_the_session_went_on(tmp_path):
    t = tmp_path / "t.jsonl"
    since = _utc(2026, 12, 16, 9, 0)
    t.write_text(_row(), encoding="utf-8")
    assert not lr.went_on(t, since)
    late = "2026-12-16T09:05:00Z"
    with t.open("a", encoding="utf-8") as fh:  # the limit message itself, and the rows a closing session writes
        fh.write(_row(timestamp=late, isApiErrorMessage=True) + json.dumps({"type": "last-prompt", "timestamp": late}) + "\n")
    assert not lr.went_on(t, since)
    with t.open("a", encoding="utf-8") as fh:
        fh.write(_row(timestamp=late))
    assert lr.went_on(t, since)
    assert not lr.went_on(tmp_path / "missing.jsonl", since)


def test_the_answer_is_found_behind_a_megabyte_of_other_rows(tmp_path):
    t = tmp_path / "t.jsonl"
    noise = json.dumps({"type": "user", "timestamp": "2026-12-16T09:06:00Z", "toolUseResult": "x" * 1_500_000}) + "\n"
    t.write_text(_row(timestamp="2026-12-16T09:05:00Z") + noise, encoding="utf-8")
    assert lr.went_on(t, _utc(2026, 12, 16, 9, 0))


def test_a_turn_ended_only_when_claude_came_to_its_end(tmp_path):
    t, since = tmp_path / "t.jsonl", _utc(2026, 12, 16, 9, 0)
    done = _row(timestamp="2026-12-16T08:30:00Z", message={"stop_reason": "end_turn"})  # before it
    t.write_text(done + _row(timestamp="2026-12-16T09:05:00Z", message={"stop_reason": "tool_use"}), encoding="utf-8")
    assert lr.went_on(t, since) and not lr.ended_a_turn(t, since)
    with t.open("a", encoding="utf-8") as fh:
        fh.write(_row(timestamp="2026-12-16T09:06:00Z", message={"stop_reason": "end_turn"}) + _row(timestamp="2026-12-16T09:07:00Z", message={"stop_reason": "tool_use"}))
    assert lr.ended_a_turn(t, since)


def test_look():
    stop = {"sid": "s", "ts": NOW, "resume_at": NOW + 3 * 86400}
    assert lr.look(stop, (), NOW + 60) == "waits"
    assert lr.look(stop, (), NOW + 3 * 86400 + 30) == "waits"  # a minute and a half of grace
    assert lr.look(stop, (), NOW + 3 * 86400 + 91) == "due"
    assert lr.look(stop, {"s"}, NOW + 3 * 86400 + 91) == "live"
    assert lr.look(stop, (), NOW + 9 * 86400) == "gone"
    unreadable = {"sid": "s", "ts": NOW, "resume_at": None}
    assert lr.look(unreadable, (), NOW + 4 * 3600) == "waits" and lr.look(unreadable, (), NOW + 5 * 3600 + 91) == "due"


def test_session_kind():
    assert lr.session_kind({"CLAUDE_CODE_ENTRYPOINT": "cli"}) == "terminal"
    assert lr.session_kind({"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}) == "print"
    assert lr.session_kind({"CLAUDE_CODE_ENTRYPOINT": "sdk-cli", "CLAUDE_CODE_ENVIRONMENT_KIND": "bridge"}) == "bridge"
    assert lr.session_kind({}) == "terminal"


# --- the link that saves a stop ------------------------------------------------------------------------------------ #
def _fire(tmp_path, payload, **env) -> tuple[str, list[Path], list[dict]]:
    base = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE_", "CLAUDE_HOOK_"))}
    state, tel = tmp_path / "state", tmp_path / "tel"
    cp = subprocess.run([plat.python_exe(), str(HOOKS / "stop-failure-log.py")], input=payload if isinstance(payload, str) else json.dumps(payload),
                        capture_output=True, text=True, encoding="utf-8", timeout=30,
                        env={**base, "CLAUDE_HOOK_STATE_DIR": str(state), "CLAUDE_HOOK_TELEMETRY_DIR": str(tel), **env})
    assert cp.returncode == 0, cp.stderr
    rows = [json.loads(ln) for f in tel.glob("*.jsonl") for ln in f.read_text(encoding="utf-8").splitlines()] if tel.is_dir() else []
    return cp.stdout.strip(), sorted(state.glob("*" + lr.SUFFIX)) if state.is_dir() else [], rows


LIMIT = {"session_id": "s1", "cwd": "/w", "transcript_path": "/w/t.jsonl", "error": "rate_limit",
         "last_assistant_message": "You've hit your weekly limit · resets 11:59pm (UTC) private words"}


def test_a_limit_saves_when_the_session_may_go_on_and_no_text(tmp_path):
    out, files, rows = _fire(tmp_path, LIMIT)
    d = json.loads(files[0].read_text(encoding="utf-8"))
    assert out == "{}" and files[0].name == "s1.stop-failure.json"
    assert set(d) == {"sid", "reason", "ts", "resume_at", "cwd", "transcript"}
    assert 0 < d["resume_at"] - d["ts"] <= 86400 and d["cwd"] == "/w"
    assert [(r["error"], r["session"]) for r in rows] == [("rate_limit", "s1")]
    assert "private words" not in files[0].read_text(encoding="utf-8") + json.dumps(rows)


@pytest.mark.parametrize("change, env", [
    ({"error": "overloaded"}, {}),
    ({"error": None}, {}),
    ({"agent_id": "agent-1"}, {}),  # a subagent's stop: the main conversation stops on its own
    ({}, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}),  # a -p run
])
def test_other_stops_leave_a_row_but_nothing_to_resume(tmp_path, change, env):
    out, files, rows = _fire(tmp_path, {**LIMIT, **change}, **env)
    assert out == "{}" and files == [] and len(rows) == 1


def test_a_session_served_to_remote_control_is_saved(tmp_path):
    assert _fire(tmp_path, LIMIT, CLAUDE_CODE_ENTRYPOINT="sdk-cli", CLAUDE_CODE_ENVIRONMENT_KIND="bridge")[1]


def test_garbage_and_the_doctor_leave_nothing(tmp_path):
    assert _fire(tmp_path, "x") == ("{}", [], [])
    assert _fire(tmp_path, LIMIT, CLAUDE_HOOK_DOCTOR="1") == ("{}", [], [])


def test_a_session_id_cannot_leave_the_state_folder(tmp_path):
    files = _fire(tmp_path, {**LIMIT, "session_id": "../evil/x"})[1]
    assert [f.name for f in files] == [".._evil_x.stop-failure.json"] and files[0].parent == tmp_path / "state"
