"""memwatch_levels.py: the settings of the memory guard, and what a sample means: `ok`, `warn` or `crit`.

The defaults stand here. hooks/memwatch.config.json goes over them, and the `tiers` of oomguard.local.json over both.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path

from lib import oomguard_config as ogc
from lib.memwatch_victims import BROWSER_PARENTS, BUILD_RE, CLAUDE_CMD_RE, PROTECTED, VICTIM_COMMS

CONFIG_PATH = Path(__file__).resolve().parents[1] / "memwatch.config.json"
RANK = {"ok": 0, "warn": 1, "crit": 2}
DEFAULT_CFG = {
    "interval_s": 5,
    # percent of the machine's memory; the MB numbers count only when its size is unknown
    "tiers": {"warn": {"mem_available_pct": 15, "mem_available_mb": 8192, "psi": 10, "swap_free_pct": 5},
              "crit": {"mem_available_pct": 8, "mem_available_mb": 3072, "psi": 25}},
    "hysteresis": {"margin_mb": 1024, "holdoff_s": 60},
    "top_n": 8,
    "state_stale_s": 30,
    "notify": {"quiet_hours": ""},
    "kill_policy": {"enabled": True, "stage_holdoff_s": 20, "emergency_pct": 4, "emergency_mb": 1500, "idle_min": 10, "victim_interval_s": 10,
                    "victim_min_mb": 100, "stage3_after_s": 40, "victims": VICTIM_COMMS, "victim_cmd_re": BUILD_RE, "claude_cmd_re": CLAUDE_CMD_RE,
                    "browser_parents": BROWSER_PARENTS, "protected": PROTECTED},
    "stuck": {"scan_s": 60, "pending_bash_s": 1800},
    "restore": {"ok_hold_s": 60, "every_s": 60},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif not str(k).startswith("_"):
            out[k] = v
    return out


def load_config(path=None, *, total_mb=None, local_path=None) -> dict:
    """A missing or broken file gives the defaults. Percents become MB with ``total_mb`` (this machine's memory when None). An MB number in the
    file is absolute and beats its percent; the `tiers` of oomguard.local.json, in MB, beat both."""
    try:
        data = json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    cfg = _merge(DEFAULT_CFG, data)
    total = ogc.mem_total_mb() if total_mb is None else int(total_mb or 0)

    def written(*keys) -> bool:
        node = data
        for k in keys:
            node = node.get(k) if isinstance(node, dict) else None
        return node is not None

    if total > 0:
        for tier in ("warn", "crit"):
            line = cfg["tiers"][tier]
            if "mem_available_pct" in line and not written("tiers", tier, "mem_available_mb"):
                line["mem_available_mb"] = int(total * float(line["mem_available_pct"]) / 100)
        kp = cfg["kill_policy"]
        if "emergency_pct" in kp and not written("kill_policy", "emergency_mb"):
            kp["emergency_mb"] = int(total * float(kp["emergency_pct"]) / 100)
    cfg["tiers"] = _merge(cfg["tiers"], ogc.tiers_override(local_path))
    return cfg


def level_of(s: dict, cfg: dict, margin_mb: float = 0, psi_part: float = 1.0) -> str:
    """What this sample says by itself. The free memory decides: below its line it is `crit`. Pressure and a full swap only count while there is
    little of it, because one group of processes at its own limit makes pressure for the whole machine (15 GB were free while the file said `crit`)."""
    warn, crit = cfg["tiers"]["warn"], cfg["tiers"]["crit"]
    mem, psi, swap = s["mem_available_mb"] - margin_mb, (s.get("psi_some_avg10") or 0.0) / psi_part, s.get("swap_free_pct")
    little = mem < warn["mem_available_mb"]
    if mem < crit["mem_available_mb"] or (little and psi > crit["psi"]):
        return "crit"
    return "warn" if little and (psi > warn["psi"] or (swap is not None and swap < warn["swap_free_pct"])) else "ok"


def decide_level(s: dict, prev: str, prev_change_ts: float, cfg: dict, now: float) -> str:
    """Up at once. Down after ``holdoff_s``, by the same rule with a margin: ``margin_mb`` more memory and half the pressure. Pure."""
    prev, target, hy = prev if prev in RANK else "ok", level_of(s, cfg), cfg["hysteresis"]
    if RANK[target] >= RANK[prev]:
        return target
    if now - (prev_change_ts or 0) < hy["holdoff_s"]:
        return prev
    return min(prev, level_of(s, cfg, hy["margin_mb"], 0.5), key=RANK.get)


def in_quiet_hours(now: float, spec: str) -> bool:
    """``"HH:MM-HH:MM"`` in local time, also over midnight; "" or a bad text is never quiet."""
    try:
        a, b = (int(h) * 60 + int(m) for h, m in (x.strip().split(":") for x in str(spec).split("-")))
    except (ValueError, TypeError):
        return False
    t = time.localtime(now)
    cur = t.tm_hour * 60 + t.tm_min
    return (a <= cur < b) if a <= b else (cur >= a or cur < b)
