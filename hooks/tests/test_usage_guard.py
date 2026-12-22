"""lib/usage_guard.py: when a rate window counts as nearly used up, for which account, and until when."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
ROOT = HOOKS.parent
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(ROOT / "tests" / "fixtures" / "plan-tier"))
from lib import usage_guard as UG  # noqa: E402
import tier_fixture as TF  # noqa: E402

NOW = 1_800_000_000.0


INACTIVE = {"active": False, "pct": None, "resets_at": None, "window": None}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(UG, "login", lambda: "me")  # never the machine's real account
    TF.set_tier("ultra")
    TF.set_usage(None)
    yield
    TF.clear()


def test_inactive_without_bridge():
    assert UG.state(NOW) == INACTIVE


def test_an_idle_session_beside_a_busy_one_does_not_switch_it_off():
    """Both write every ten seconds, the idle one with the percentage of its last answer."""
    seen = set()
    for i in range(6):
        TF.set_usage(None, week=93.0, week_resets_at=NOW + 86400, sid="busy", age_s=i % 2)
        TF.set_usage(None, week=60.0, week_resets_at=NOW + 86400, sid="idle", age_s=1 - i % 2)
        seen.add((UG.state(NOW + i)["active"], UG.state(NOW + i)["pct"]))
    assert seen == {(True, 93.0)}
    TF.set_usage(None, week=5.0, week_resets_at=NOW + 7 * 86400, sid="busy")  # the window started again: what the idle one saw is over
    assert UG.state(NOW + 10)["active"] is False


def test_old_readings_are_ignored():
    TF.set_usage(None)
    TF.set_usage(60.0, NOW + 3600, sid="stale", age_s=1200)  # older than max_age_s and below the line: says nothing
    assert UG.state(NOW)["pct"] is None and UG.state(NOW)["active"] is False


def test_an_old_reading_over_the_line_counts_until_the_reset():
    """Headless and fresh sessions report no percentage, so the last real reading may be hours old (audit MR-10)."""
    TF.set_usage(None, week=97.0, week_resets_at=NOW + 86400, age_s=12 * 3600)
    assert UG.state(NOW)["active"] is True
    assert UG.state(NOW + 86401)["active"] is False
    TF.set_usage(None, week=97.0, week_resets_at=NOW + 86400, age_s=12 * 3600, login="old-account")
    (TF.state_dir() / "usage-guard.json").unlink(missing_ok=True)
    assert UG.state(NOW)["active"] is False
    TF.set_usage(None, week=97.0, week_resets_at=NOW + 86400, sid="old", age_s=3600)
    TF.set_usage(None, week=20.0, week_resets_at=NOW + 86400, sid="new", age_s=1)
    assert UG.state(NOW)["active"] is False  # a fresh reading decides


def test_a_file_without_percentages_is_not_a_reading():
    # 2026-12-22: a headless session writes only nulls; it counted as a login at -1 %, released the guard at
    # 97 % and kept an old trip alive after a new login at 5 %
    b = TF.state_dir() / "session-bridge"
    b.mkdir(exist_ok=True)
    null = json.dumps({"login": "me", "five_hour_pct": None, "seven_day_pct": None, "seven_day_resets_at": None})
    TF.set_usage(None, week=97.0, week_resets_at=NOW + 300_000, sid="near-limit", age_s=30)
    (b / "null.json").write_text(null, encoding="utf-8")
    assert UG.state(NOW)["active"] is True and UG.state(NOW)["pct"] == 97.0
    TF.set_usage(None)
    TF.set_usage(None, week=5.0, week_resets_at=NOW + 600_000, sid="new-login", age_s=30)
    (b / "null.json").write_text(null, encoding="utf-8")
    assert UG.state(NOW)["active"] is False and UG.state(NOW)["pct"] == 5.0


def test_hysteresis_80_on_70_off():
    TF.set_usage(79.9, NOW + 3600)
    assert UG.state(NOW)["active"] is False
    TF.set_usage(80.0, NOW + 3600)
    s = UG.state(NOW)
    assert s["active"]
    TF.set_usage(75.0, NOW + 3600)
    s = UG.state(NOW)
    assert s["active"]  # between 70 and 80: stays
    TF.set_usage(69.9, NOW + 3600)
    s = UG.state(NOW)
    assert not s["active"]


def test_resets_at_clears_even_while_pct_is_high():
    TF.set_usage(95.0, NOW - 1)
    assert UG.state(NOW)["active"] is False
    TF.set_usage(95.0, NOW + 1)
    assert UG.state(NOW)["active"] is True


@pytest.mark.parametrize("stamp", [NOW + 60, (NOW + 60) * 1000, "2027-01-15T10:00:00Z", "2027-01-15T10:00:00+00:00"])
def test_resets_at_accepts_seconds_ms_and_iso(stamp):
    TF.set_usage(90.0, stamp)
    assert UG.state(NOW)["active"] is True and UG.state(NOW)["resets_at"] > NOW


def test_state_file_written_only_on_flip():
    TF.set_usage(90.0, NOW + 3600)
    UG.state(NOW)
    p = TF.state_dir() / "usage-guard.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["active"] is True and d["five_hour_pct"] == 90.0 and d["since"] == NOW
    assert d["schema"] == 1 and d["window"] == "five_hour"
    m = p.stat().st_mtime_ns
    UG.state(NOW + 10)
    assert p.stat().st_mtime_ns == m  # no rewrite without a flip
    TF.set_usage(10.0, NOW + 3600)
    UG.state(NOW + 20)
    assert json.loads(p.read_text(encoding="utf-8"))["active"] is False


def test_no_fresh_bridge_keeps_active_until_resets_at():
    TF.set_usage(None)
    (TF.state_dir() / "usage-guard.json").write_text(json.dumps(
        {"schema": 1, "active": True, "window": "five_hour", "five_hour_pct": 90.0, "five_hour_resets_at": NOW + 3600, "since": NOW,
         "login": "me"}),
        encoding="utf-8")
    assert UG.state(NOW + 100)["active"] is True  # stored state carries while the window has not reset
    assert UG.state(NOW + 4000)["active"] is False  # past resets_at -> cleared


# --- the weekly window (verified Ultra accounts have no 5-hour window) ----------------------------

def _guard_file() -> dict:
    return json.loads((TF.state_dir() / "usage-guard.json").read_text(encoding="utf-8"))


def test_verified_ultra_weekly_reading_trips_the_guard():
    TF.set_usage(None, week=92.0, week_resets_at=NOW + 5 * 86400)  # no five_hour block at all
    s = UG.state(NOW)
    assert s == {"active": True, "pct": 92.0, "resets_at": NOW + 5 * 86400, "window": "seven_day"}
    d = _guard_file()
    assert d["window"] == "seven_day" and d["seven_day_pct"] == 92.0 and d["five_hour_pct"] is None


def test_five_hour_reading_alone_still_trips_the_guard():
    TF.set_usage(85.0, NOW + 3600, week=10.0, week_resets_at=NOW + 86400)
    s = UG.state(NOW)
    assert s["active"] and s["window"] == "five_hour" and s["pct"] == 85.0


def test_weekly_hysteresis_90_on_85_off():
    TF.set_usage(None, week=89.9, week_resets_at=NOW + 86400)
    assert UG.state(NOW)["active"] is False
    TF.set_usage(None, week=92.0, week_resets_at=NOW + 86400)
    assert UG.state(NOW)["active"] is True
    TF.set_usage(None, week=86.0, week_resets_at=NOW + 86400)
    s = UG.state(NOW + 10)
    assert s["active"] and s["window"] == "seven_day"  # between 85 and 90: stays
    TF.set_usage(None, week=84.0, week_resets_at=NOW + 86400)
    s = UG.state(NOW + 20)
    assert not s["active"] and _guard_file()["active"] is False


def test_both_windows_missing_is_inactive():
    TF.set_usage(None, week=None)
    b = TF.state_dir() / "session-bridge"
    b.mkdir(exist_ok=True)
    (b / "x.json").write_text(json.dumps({"sid": "x", "five_hour_pct": None, "seven_day_pct": None}), encoding="utf-8")
    assert UG.state(NOW) == INACTIVE


def test_weekly_band_does_not_hold_a_guard_the_five_hour_window_tripped():
    TF.set_usage(85.0, NOW + 3600, week=87.0, week_resets_at=NOW + 86400)  # weekly in its band, never >= 90
    assert UG.state(NOW)["window"] == "five_hour"
    TF.set_usage(60.0, NOW + 3600, week=87.0, week_resets_at=NOW + 86400)
    assert UG.state(NOW + 10)["active"] is False


def test_tripped_set_change_rewrites_the_record_without_a_new_flip():
    TF.set_usage(85.0, NOW + 3600, week=50.0, week_resets_at=NOW + 86400)
    UG.state(NOW)
    TF.set_usage(85.0, NOW + 3600, week=95.0, week_resets_at=NOW + 86400)
    s = UG.state(NOW + 10)
    assert s["active"] and s["window"] == "five_hour+seven_day"
    assert s["resets_at"] == NOW + 86400 and s["pct"] == 95.0  # the window that lasts longest governs
    d = _guard_file()
    assert d["window"] == "five_hour+seven_day" and d["since"] == NOW
    TF.set_usage(60.0, NOW + 3600, week=88.0, week_resets_at=NOW + 86400)  # 5h off, weekly held by its band
    s = UG.state(NOW + 20)
    assert s["active"] and s["window"] == "seven_day"


def test_a_tripped_weekly_window_carries_without_a_reading_until_its_reset():
    TF.set_usage(None, week=95.0, week_resets_at=NOW + 86400)
    UG.state(NOW)
    TF.set_usage(None, week=None)
    (TF.state_dir() / "usage-guard.json").write_text(json.dumps(
        {"schema": 1, "active": True, "window": "seven_day", "seven_day_resets_at": NOW + 86400, "login": "me"}),
        encoding="utf-8")
    assert UG.state(NOW + 100)["active"] is True
    assert UG.state(NOW + 86400 + 1)["active"] is False


@pytest.mark.parametrize("stamp", [{"login": "old-account"}, {}])
def test_switching_accounts_clears_the_old_accounts_trip(stamp):
    # 2026-12-22: 97 % read at 10:21, new login at 10:25 (3 % used); the trip was carried to 24 December
    TF.set_usage(None)
    (TF.state_dir() / "usage-guard.json").write_text(json.dumps(
        {"schema": 1, "active": True, "window": "seven_day", "seven_day_pct": 97.0,
         "seven_day_resets_at": NOW + 86400, **stamp}), encoding="utf-8")
    s = UG.state(NOW)
    assert s["active"] is False
    d = _guard_file()
    assert d["active"] is False and d["login"] == "me"  # the mod and the statusline read this file


def test_a_fresh_reading_of_another_login_never_trips():
    p = TF.set_usage(None, week=97.0, week_resets_at=NOW + 86400)
    d = json.loads(p.read_text(encoding="utf-8"))
    p.write_text(json.dumps({**d, "login": "old-account"}), encoding="utf-8")
    assert UG.state(NOW)["active"] is False
    p.write_text(json.dumps({**d, "login": "me"}), encoding="utf-8")
    assert UG.state(NOW)["active"] is True


def test_login_is_a_hash_that_changes_with_the_account(monkeypatch, tmp_path):
    monkeypatch.undo()
    monkeypatch.setattr(UG.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(UG, "_plat", None)
    assert UG.login() is None  # no file, API key
    seen = set()
    for acct, org in (("a-1", "o-1"), ("a-2", "o-1"), ("a-1", "o-2")):
        (tmp_path / ".claude.json").write_text(json.dumps(
            {"oauthAccount": {"accountUuid": acct, "organizationUuid": org}}), encoding="utf-8")
        h = UG.login()
        assert h and acct not in h
        seen.add(h)
    assert len(seen) == 3


def test_fail_open_on_bad_bridge_json():
    b = TF.state_dir() / "session-bridge"
    b.mkdir(exist_ok=True)
    (b / "x.json").write_text("{ nope", encoding="utf-8")
    assert UG.state(NOW)["active"] is False


def test_bridge_without_pct_never_activates():  # API-key users: statusline gets no rate_limits
    b = TF.state_dir() / "session-bridge"
    b.mkdir(exist_ok=True)
    (b / "x.json").write_text(json.dumps({"sid": "x"}), encoding="utf-8")
    assert UG.state(NOW) == INACTIVE


