"""lib/session_notices.selfheal_line: what the daily run left is said once, problems first. The memory guard line: test_memwatch_state.py."""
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


def test_it_is_said_once(tmp_path):
    p = _daily(tmp_path, changed=["dep x: INSTALLED"], errors=["mcp github: token missing"])
    line = sn.selfheal_line()
    assert "dep x: INSTALLED" in line and "token missing" in line
    assert _reported(p) and sn.selfheal_line() == ""


def test_failed_checks_and_an_update_are_named(tmp_path):
    _daily(tmp_path, health={"fail": [[f"row{i}", "long detail"] for i in range(5)], "warn": 0}, update="updated to 6.0.1")
    line = sn.selfheal_line()
    assert "row0, row1, row2 (+2 more)" in line and "row3" not in line and "long detail" not in line and "updated to 6.0.1" in line


def test_many_changes_never_push_a_failure_out(tmp_path):
    _daily(tmp_path, changed=["c" * 200] * 9, errors=["e" * 200] * 3, health={"fail": [["settings", "d"]]})
    line = sn.selfheal_line()
    assert "settings" in line and len(line) <= 480


def test_a_quiet_day_says_nothing(tmp_path):
    p = _daily(tmp_path)
    assert sn.selfheal_line() == "" and _reported(p)


@pytest.mark.parametrize("body", [None, "{not json", "[]", '{"reported": false, "health": "x", "changed": 3}'])
def test_a_missing_or_broken_file_says_nothing(tmp_path, body):
    if body is not None:
        (tmp_path / "selfheal-daily.json").write_text(body, encoding="utf-8")
    assert sn.selfheal_line() == ""


def test_a_dry_run_does_not_consume_it(tmp_path, monkeypatch):
    p = _daily(tmp_path, changed=["x"])
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    assert sn.selfheal_line() == "" and not _reported(p)
