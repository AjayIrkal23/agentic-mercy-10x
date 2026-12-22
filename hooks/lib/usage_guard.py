"""usage_guard.py: is one of the plan's rate windows nearly used up? Then automatic Opus choices run on Sonnet.

state() reads the newest state/session-bridge/<sid>.json (written by scripts/statusline.py from what Claude Code reports) and
answers {"active", "pct", "resets_at", "window"}. Two windows, each with its own switch-on and switch-off percentage in
model-policy.json `usage_guard`: five_hour and seven_day (Ultra has only the weekly one). Either one is enough.

A window that is over its limit stays so until its reset, because use never falls before that. So an old reading above
the switch-on line still counts, and so does an earlier trip; an old reading below it says nothing. Every open session writes
its reading again and again, an idle one with the percentage of its last answer: of several for one reset the highest counts.
Readings and trips carry `login`, a short hash of the account, and count for that account only: after an account switch
the old limit is gone at the next check.

state/usage-guard.json (`active` is what the mod and the status line read) is rewritten when the answer changes.
What the guard does to a model is one line in lib/model_mode.decide(). Every error means inactive. Never raises.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

try:
    from lib import platform as _plat
except Exception:  # noqa: BLE001
    _plat = None  # type: ignore

STATE_NAME, BRIDGE_DIR = "usage-guard.json", "session-bridge"
_DEF = {"on_pct": 80.0, "off_pct": 70.0, "week_on_pct": 90.0, "week_off_pct": 85.0, "max_age_s": 600.0}
# window -> (pct key, reset key, switch-on key, switch-off key)
_WINDOWS = {"five_hour": ("five_hour_pct", "five_hour_resets_at", "on_pct", "off_pct"),
            "seven_day": ("seven_day_pct", "seven_day_resets_at", "week_on_pct", "week_off_pct")}
_POLICY_PATH = Path(__file__).resolve().parents[1] / "model-policy.json"
_INACTIVE = {"active": False, "pct": None, "resets_at": None, "window": None}


def _load(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _epoch(stamp) -> float | None:
    """Seconds, milliseconds (> 1e11) or ISO-8601 (Z or offset) -> epoch seconds; else None."""
    n = _num(stamp)
    if n is not None:
        return n / 1000.0 if n > 1e11 else n
    if isinstance(stamp, str) and stamp.strip():
        try:
            return datetime.fromisoformat(stamp.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _state_dir() -> Path:
    env = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    if env:
        return Path(env).expanduser()
    return (_plat.claude_dir() if _plat else Path("~/.claude").expanduser()) / "state"


def login() -> str | None:
    """Short hash of the logged-in account and organization (~/.claude.json oauthAccount); None without one
    (API key). The ids themselves are never stored."""
    paths = [Path.home() / ".claude.json"]
    if _plat is not None:
        paths.append(_plat.claude_dir() / ".claude.json")
    for p in paths:
        a = _load(p).get("oauthAccount")
        if isinstance(a, dict) and a.get("accountUuid"):
            raw = f"{a['accountUuid']}/{a.get('organizationUuid') or ''}"
            return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:12]
    return None


def _readings(me: str | None) -> list[tuple[float, dict]]:
    """(age in seconds, reading) of this account, newest first. A file without a percentage is no reading."""
    out = []
    try:
        for p in (_state_dir() / BRIDGE_DIR).glob("*.json"):
            d = _load(p)
            if d.get("login") == me and any(_num(d.get(k[0])) is not None for k in _WINDOWS.values()):
                out.append((time.time() - p.stat().st_mtime, d))
    except OSError:
        pass
    return sorted(out, key=lambda r: r[0])


def _window(w: str, fresh: list[dict], old: list[dict], trip: dict, cfg: dict, now: float) -> tuple[float | None, float | None, bool]:
    """(percent, reset, tripped) of one window."""
    pct_key, reset_key, on, off = _WINDOWS[w]
    was = w in str(trip.get("window") or "").split("+")
    seen = [(_epoch(d.get(reset_key)), pct) for d in fresh if (pct := _num(d.get(pct_key))) is not None]
    if seen:
        resets = max((r for r, _ in seen if r is not None), default=None)  # the window that is running
        pct = max(p for r, p in seen if r == resets)
        if resets is not None and now >= resets:
            return pct, resets, False
        return pct, resets, pct >= cfg[on] or (was and pct >= cfg[off])
    for d in old:
        pct, resets = _num(d.get(pct_key)), _epoch(d.get(reset_key))
        if pct is not None and pct >= cfg[on] and resets is not None and now < resets:
            return pct, resets, True
    resets = _epoch(trip.get(reset_key))
    return None, resets, was and resets is not None and now < resets


def state(now: float | None = None) -> dict:
    """{"active", "pct", "resets_at", "window"}: the tripped window with the latest reset, else the reading there is."""
    try:
        now = time.time() if now is None else now
        raw = _load(_POLICY_PATH).get("usage_guard") or {}
        cfg = {**_DEF, **{k: float(v) for k, v in raw.items() if k in _DEF and _num(v) is not None}}
        prev, me = _load(_state_dir() / STATE_NAME), login()
        trip = prev if prev.get("active") and prev.get("login") == me else {}
        seen = _readings(me)
        fresh, old = ([d for age, d in seen if (age <= cfg["max_age_s"]) is new] for new in (True, False))
        read = {w: _window(w, fresh, old, trip, cfg, now) for w in _WINDOWS}
        tripped = [w for w in _WINDOWS if read[w][2]]
        active, window = bool(tripped), "+".join(tripped) or None
        shown = (max(tripped, key=lambda w: read[w][1] or 0) if tripped
                 else "five_hour" if read["five_hour"][0] is not None else "seven_day")
        if active != bool(prev.get("active")) or (active and (window != prev.get("window") or me != prev.get("login"))):
            body = {"schema": 1, "active": active, "window": window, "login": me, "resets_at": read[shown][1],
                    "since": now if active and not trip else prev.get("since")}
            for w, (pct_key, reset_key, _, _) in _WINDOWS.items():
                body[pct_key], body[reset_key] = read[w][:2]
            if _plat is not None:
                _plat.atomic_write(_state_dir() / STATE_NAME, json.dumps(body, sort_keys=True) + "\n")
        pct, resets, _ = read[shown]
        return {"active": active, "pct": pct, "resets_at": resets if pct is not None or active else None, "window": window}
    except Exception:  # noqa: BLE001
        return dict(_INACTIVE)


__all__ = ["login", "state"]
