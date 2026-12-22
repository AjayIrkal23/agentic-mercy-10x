"""lib/memwatch_state.py, and what the next session is told about the memory guard (lib/session_notices.py)."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import memwatch_state as mws  # noqa: E402
from lib import platform as plat  # noqa: E402
from lib import session_notices as sn  # noqa: E402


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR", raising=False)
    return tmp_path / "state"


def test_write_then_read_round_trip():
    assert mws.read().level == "ok" and mws.read().stale is True  # no file yet
    now = time.time()
    assert mws.write_atomic(mws.State(level="crit", mem_available_mb=2000, ts=now))
    st = mws.read()
    assert st.level == "crit" and st.stale is False and st.mem_available_mb == 2000
    raw = json.loads(mws.paths()["state"].read_text(encoding="utf-8"))
    assert raw["schema"] == 1 and "stale" not in raw and "raw_level" not in raw
    mws.write_atomic(mws.State(level="crit", ts=time.time() - 31))  # stale: ok, raw level kept
    st = mws.read(stale_s=30)
    assert st.level == "ok" and st.stale is True and st.raw_level == "crit"


def test_corrupt_and_wrong_types_are_tolerated():
    p = mws.paths()["state"]
    p.write_text("{oops", encoding="utf-8")
    assert mws.read().level == "ok"
    p.write_text(json.dumps({"ts": time.time(), "level": "melting", "top": "x", "mem_available_mb": "1"}), encoding="utf-8")
    st = mws.read()
    assert st.level == "ok" and st.top == [] and st.mem_available_mb is None


def test_append_event_fills_ts_and_appends_lines():
    for i in range(3):
        assert mws.append_event({"kind": "tier", "n": i})
    lines = mws.paths()["events"].read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and all("ts" in json.loads(x) for x in lines)


def test_unreported_events_filters_by_cursor_and_kind(tmp_path):
    ev = tmp_path / "e.jsonl"
    for ts, kind in ((10, "kill"), (20, "tier"), (30, "restore"), (40, "kill")):
        mws.append_event({"kind": kind, "ts": ts}, path=ev)
    got, newest = mws.unreported_events(15, path=ev)
    assert [e["ts"] for e in got] == [30, 40] and newest == 40
    assert mws.unreported_events(40, path=ev) == ([], 40)


def test_big_events_file_is_read_from_the_tail():
    p = mws.paths()["events"]
    p.write_text("".join(json.dumps({"kind": "kill", "ts": i, "pad": "x" * 80}) + "\n" for i in range(20000)), encoding="utf-8")
    t0 = time.perf_counter()
    got = mws.tail_events()
    assert time.perf_counter() - t0 < 0.2 and got[-1]["ts"] == 19999 and len(got) < 20000


def test_paths_and_windows(monkeypatch):
    assert set(mws.paths()) >= {"state", "events", "cursor", "ledger_dir"}
    monkeypatch.setattr(plat, "IS_WINDOWS", True)  # append_event on Windows needs msvcrt: replica run
    assert mws.write_atomic(mws.State(level="warn", ts=time.time())) and mws.read().level == "warn"


# ---- session_notices --------------------------------------------------------------------------
def _kills():
    mws.append_event({"kind": "tier", "from": "ok", "to": "warn", "ts": 100})
    mws.append_event({"kind": "kill", "victim": "node", "rss_mb": 3994, "unit": "ptyxis-spawn-aaaa.scope",
                      "source": "kernel", "ts": 101})
    mws.append_event({"kind": "kill", "victim": "Isolated Web Co", "rss_mb": 2458, "source": "memwatch",
                      "stage": 2, "ts": 102})
    mws.append_event({"kind": "kill", "victim": "refused", "source": "memwatch", "stage": 2, "ok": False, "ts": 102})
    mws.append_event({"kind": "kill", "victim": "rehearsed", "source": "memwatch", "stage": 2, "ok": True, "dry_run": True, "ts": 102})
    mws.append_event({"kind": "restore", "sid": "abc", "ok": True, "ts": 103})


def test_what_the_guard_did_is_said_once_then_nothing():
    assert sn.memory_guard() == ("", "")
    _kills()
    line, his = sn.memory_guard()
    assert line.startswith("OOM guard since last session: 2 kills (node 3.9 GB, kernel; "
                           "Isolated Web Co 2.4 GB, memwatch stage 2), 1 session restored"), line
    assert his == "1 session came back: `tmux attach -t claude`."  # the kills were on his desktop when they happened
    assert json.loads(mws.paths()["cursor"].read_text(encoding="utf-8"))["reported_until"] == 103
    assert sn.memory_guard() == ("", "")


def test_he_always_hears_of_a_session_that_did_not_come_back():
    for sid, name, ok in (("a", "shop", False), ("b", "blog", False), ("b", "blog", True)):  # b came back at the second try
        mws.append_event({"kind": "restore", "sid": sid, "name": name, "ok": ok, "why": "" if ok else "no answer within 60 seconds"})
    line, his = sn.memory_guard()
    assert "1 session not restored (shop: no answer within 60 seconds), 1 session restored" in line
    assert "shop: no answer" in his and "claude --resume" in his and "blog" not in his and "1 session came back" in his


def test_old_events_and_a_dry_run_say_nothing(monkeypatch):
    mws.paths()["cursor"].write_text(json.dumps({"reported_until": 500}), encoding="utf-8")
    _kills()
    assert sn.memory_guard() == ("", "")
    mws.append_event({"kind": "kill", "victim": "bash", "source": "toolcap", "limit": "6G", "ts": 600})
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    assert sn.memory_guard() == ("", "")
    assert json.loads(mws.paths()["cursor"].read_text(encoding="utf-8"))["reported_until"] == 500
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR")
    assert "tool cap 6G" in sn.memory_guard()[0]
