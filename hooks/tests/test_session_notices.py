"""lib/session_notices.daily_run: what the daily run left is said once, problems first; he reads only what needs him. The memory guard: test_memwatch_state.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import session_notices as sn  # noqa: E402


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR", raising=False)


def _daily(tmp_path, **kw) -> Path:
    p = tmp_path / "selfheal-daily.json"
    p.write_text(json.dumps({"at": "2026-12-01T00:00:00Z", "changed": [], "errors": [], "reported": False,
                             "health": {"fail": [], "warn": 2}, "update": "", **kw}), encoding="utf-8")
    return p


def _reported(p: Path) -> bool:
    return json.loads(p.read_text(encoding="utf-8"))["reported"]


def test_it_is_said_once_and_what_repaired_itself_is_not_for_him(tmp_path):
    p = _daily(tmp_path, changed=["dep x: INSTALLED"], errors=["mcp github: token missing"])
    line, his = sn.daily_run()
    assert "dep x: INSTALLED" in line and "token missing" in line and his == ""
    assert _reported(p) and sn.daily_run() == ("", "")


def test_failed_checks_and_an_update_are_named(tmp_path):
    _daily(tmp_path, health={"fail": [[f"row{i}", "long detail"] for i in range(5)], "warn": 0}, update="updated to 6.0.1")
    line, his = sn.daily_run()
    assert "row0, row1, row2 (+2 more)" in line and "row3" not in line and "long detail" not in line and "updated to 6.0.1" in line
    assert his == "agentic-mercy: updated to 6.0.1."


def test_a_release_that_waits_tells_him_what_to_say_and_claude_the_command(tmp_path):
    command = "python3 /srv/homes/of-a-company/somebody-with-a-long-name/.claude/installer/self_update.py --apply"
    _daily(tmp_path, update=f'v6.1.0 is ready. Say "install the update" and Claude does it ({command})')
    line, his = sn.daily_run()
    assert command in line and his == 'agentic-mercy: v6.1.0 is ready. Say "install the update" and Claude does it.'


def test_a_failing_check_reaches_him_when_a_second_run_did_not_repair_it(tmp_path):
    def run(at, *fails):
        _daily(tmp_path, at=at, health={"fail": [[name, "detail", since] for name, since in fails], "warn": 0})
        return sn.daily_run()[1]
    assert run("day 1", ("settings", "day 1")) == ""  # the next run may repair it
    assert "settings" in run("day 2", ("settings", "day 1"), ("plugins", "day 2"))
    his = run("day 3", ("settings", "day 1"), ("plugins", "day 2"))
    assert "plugins" in his and "settings" not in his  # each only once
    assert run("day 9", ("settings", "day 8")) != ""  # it was well in between


def test_a_run_that_waits_for_memory_since_a_week_is_named(tmp_path):
    _daily(tmp_path, errors=["not run for 8 days: disk: only 900 MB free"], postponed=True)
    assert "not run for 8 days: disk: only 900 MB free" in sn.daily_run()[1]


def test_many_changes_never_push_a_failure_out(tmp_path):
    _daily(tmp_path, changed=["c" * 200] * 9, errors=["e" * 200] * 3, health={"fail": [["settings", "d"]]})
    line, _ = sn.daily_run()
    assert "settings" in line and len(line) <= 480


def test_a_quiet_day_says_nothing(tmp_path):
    p = _daily(tmp_path)
    assert sn.daily_run() == ("", "") and _reported(p)


@pytest.mark.parametrize("body", [None, "{not json", "[]", '{"reported": false, "health": "x", "changed": 3}'])
def test_a_missing_or_broken_file_says_nothing(tmp_path, body):
    if body is not None:
        (tmp_path / "selfheal-daily.json").write_text(body, encoding="utf-8")
    assert sn.daily_run() == ("", "")


def test_a_dry_run_does_not_consume_it(tmp_path, monkeypatch):
    p = _daily(tmp_path, changed=["x"])
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    assert sn.daily_run() == ("", "") and not _reported(p)
