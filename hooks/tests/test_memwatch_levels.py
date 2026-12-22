"""lib/memwatch_levels.py: when the memory guard says `warn` and `crit`, on a PC with 32 GB unless a test says otherwise."""
from __future__ import annotations

import json
import time

import pytest

from memguard import CFG, FIX, NOW, HOOKS, levels, local, env  # noqa: F401 (env is a fixture)

CURVES = json.loads((FIX / "memory-curves.json").read_text(encoding="utf-8"))


def look(mb, swap=100.0, psi=0.0) -> dict:
    return {"mem_available_mb": mb, "swap_free_pct": swap, "psi_some_avg10": psi}


@pytest.mark.parametrize("mb, swap, psi, want", [
    (8000, 1.0, 0.0, "ok"), (8000, 37.0, 9.0, "ok"),  # a normal afternoon: much swapped out, 8 GB available
    (15000, 40.0, 60.0, "ok"), (12000, 40.0, 27.0, "ok"),  # one group of processes at its own limit makes this pressure
    (4000, 40.0, 0.0, "ok"),  # little memory, but nobody waits for it and there is room in the swap
    (4000, 4.0, 0.0, "warn"), (4000, 40.0, 12.0, "warn"), (4000, 40.0, 30.0, "crit"),
    (2400, 100.0, 0.0, "crit"), (2400, None, None, "crit")])  # almost nothing left: whatever the pressure says
def test_the_level_of_one_look(mb, swap, psi, want):
    assert levels.level_of(look(mb, swap, psi), CFG) == want


def test_the_13th_of_december_every_real_shortage_is_still_seen():
    """The pressure was near zero all day while memory and swap ran out 20 times. A rule that waited for pressure would have slept."""
    rows = CURVES["level_changes_2026_12_13"]
    crit = [r for r in rows if r[3] == "crit"]
    assert len(crit) == 20 and max(r[2] for r in crit) < 1
    assert {levels.level_of(look(*r[:3]), CFG) for r in crit} == {"crit"}


def test_the_same_day_with_enough_memory_it_is_quiet():
    rows = [r for r in CURVES["level_changes_2026_12_13"] if r[0] >= 8000]
    assert len(rows) > 50 and min(r[1] for r in rows) == 0.0  # the swap was full
    assert {levels.level_of(look(*r[:3]), CFG) for r in rows} == {"ok"}


def test_a_level_rises_at_once_and_falls_with_a_margin_after_a_minute():
    def next_level(mb, prev, since, swap=100.0, psi=0.0):
        return levels.decide_level(look(mb, swap, psi), prev, NOW - since, CFG, NOW)
    assert next_level(2400, "ok", 0) == "crit"
    assert next_level(20000, "crit", 30) == "crit" and next_level(20000, "crit", 61) == "ok"
    assert next_level(2453 + 1023, "crit", 61) == "crit" and next_level(2453 + 1024, "crit", 61) == "ok"
    assert next_level(4000, "crit", 61, psi=20) == "crit"  # half the pressure still counts
    assert next_level(4600 + 1023, "warn", 61, swap=0.0) == "warn" and next_level(4600 + 1024, "warn", 61, swap=0.0) == "ok"
    assert next_level(9000, "crit", 61, psi=60) == "ok"  # pressure alone never holds a level: 12 GB were free while it stayed `crit`


def test_a_pc_with_16_gb_has_lower_lines():
    cfg = levels.load_config(total_mb=15650, local_path=FIX / "absent.json")
    got = {mb: levels.level_of(look(mb, 2.0), cfg) for mb in (5700, 2300, 1200)}
    assert got == {5700: "ok", 2300: "warn", 1200: "crit"}


def test_where_the_lines_come_from(env):
    def lines(**kw):
        c = levels.load_config(**{"local_path": env / "absent.json", **kw})
        return c["tiers"]["warn"]["mem_available_mb"], c["tiers"]["crit"]["mem_available_mb"], c["kill_policy"]["emergency_mb"]
    assert lines(total_mb=30669) == (4600, 2453, 1226) and lines(total_mb=15650) == (2347, 1252, 626)
    assert lines(total_mb=0) == (8192, 3072, 1500)  # the system does not say how much there is
    f = env / "c.json"
    f.write_text(json.dumps({"tiers": {"warn": {"mem_available_mb": 9000}}, "kill_policy": {"emergency_mb": 700}}), encoding="utf-8")
    assert lines(path=f, total_mb=30669) == (9000, 2453, 700)
    assert lines(path=f, total_mb=30669, local_path=local(env, tiers={"warn": {"mem_available_mb": 3900}})) == (3900, 2453, 700)
    f.write_text("{broken", encoding="utf-8")
    assert lines(path=f, total_mb=30669) == (4600, 2453, 1226)


def test_the_shipped_file_holds_percents_so_that_it_fits_every_machine():
    raw = json.loads((HOOKS / "memwatch.config.json").read_text(encoding="utf-8"))
    assert {t: set(raw["tiers"][t]) for t in raw["tiers"]} == {"warn": {"mem_available_pct", "psi", "swap_free_pct"}, "crit": {"mem_available_pct", "psi"}}
    assert "emergency_mb" not in raw["kill_policy"]


def test_the_defaults_in_the_code_say_the_same_as_the_shipped_file():
    """They count when the file is broken. `vite` was still a victim there after the file had dropped it."""
    def without_mb(node):
        return {k: without_mb(v) for k, v in node.items() if k not in ("mem_available_mb", "emergency_mb", "victim_min_mb", "_about")} if isinstance(node, dict) else node
    assert without_mb(json.loads((HOOKS / "memwatch.config.json").read_text(encoding="utf-8"))) == without_mb(levels.DEFAULT_CFG)


def test_quiet_hours():
    late, noon = time.mktime((2026, 1, 1, 23, 30, 0, 0, 0, -1)), time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))
    assert levels.in_quiet_hours(late, "23:00-07:00") and not levels.in_quiet_hours(noon, "23:00-07:00")
    assert not levels.in_quiet_hours(late, "") and not levels.in_quiet_hours(late, "late") and levels.in_quiet_hours(noon, "11:00-13:00")
