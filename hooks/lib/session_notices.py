"""session_notices.py: what background work did since the last session, for hooks/session-start.py. Each thing is said once.

``selfheal_line()``  the daily run (installer/daily.py) left ``state/selfheal-daily.json`` with ``reported: false``.
``memwatch_line()``  kills and restores in ``state/oomguard.events`` after ``state/oomguard.cursor``.

Both return "" when there is nothing to say or anything goes wrong. A dry run (``CLAUDE_HOOK_DOCTOR``) consumes nothing.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

try:
    from lib import platform as _plat
except Exception:  # pragma: no cover - fail-open
    _plat = None

_MAX_LINE = 480
_ITEM = 90
_OOM_MAX = 480


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _clip(s: object, n: int = _ITEM) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _filled(d: dict, key: str) -> list:
    v = d.get(key)
    return [x for x in v if str(x).strip()] if isinstance(v, list) else []


def _summary(d: dict) -> str:
    """Problems first, so that a long list of changes never pushes them out."""
    health = d.get("health") if isinstance(d.get("health"), dict) else {}
    failed = [r[0] if isinstance(r, list) and r else r for r in _filled(health, "fail")]
    changed, errors, parts = _filled(d, "changed"), _filled(d, "errors"), []
    if failed:
        more = f" (+{len(failed) - 3} more)" if len(failed) > 3 else ""
        parts.append("health check fails: " + ", ".join(_clip(f, 40) for f in failed[:3]) + more)
    if errors:
        parts.append(f"{len(errors)} error(s): " + _clip(errors[0]))
    if str(d.get("update") or "").strip():
        parts.append(_clip(d["update"]))
    if changed:
        more = f" (+{len(changed) - 4} more)" if len(changed) > 4 else ""
        parts.append("; ".join(_clip(c) for c in changed[:4]) + more)
    return _clip("Daily self-check: " + " | ".join(parts), _MAX_LINE) if parts else ""


def selfheal_line() -> str:
    try:
        if _plat is None or os.environ.get("CLAUDE_HOOK_DOCTOR"):
            return ""
        path = _plat.state_dir() / "selfheal-daily.json"
        data = _load(path)
        if not isinstance(data, dict) or data.get("reported") is not False:
            return ""
        taken: dict = {}

        def _take(d: dict) -> dict:
            if d.get("reported") is False:  # re-checked under the lock: another session may have won
                taken.update(d)
                d["reported"] = True
            return d

        _plat.locked_update(path, _take)
        return _summary(taken)
    except Exception:  # noqa: BLE001
        return ""


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _fmt_kill(ev: dict) -> str:
    who = ev.get("victim") or ev.get("unit") or "process"
    rss = ev.get("rss_mb")
    size = f" {rss / 1024:.1f} GB" if isinstance(rss, (int, float)) and rss else ""
    src = ev.get("source")
    if src == "memwatch":
        label = f"memwatch stage {ev.get('stage', '?')}"
    elif src == "toolcap":
        label = ("tool cap " + str(ev.get("limit") or "")).strip()
    else:
        label = str(src or "?")
    return f"{_clip(who, 40)}{size}, {label}"


def memwatch_line() -> str:
    try:
        if _plat is None or os.environ.get("CLAUDE_HOOK_DOCTOR"):
            return ""
        from lib import memwatch_state as mws
        cursor = mws.paths()["cursor"]
        cur = _load(cursor) or {}
        since = float(cur.get("reported_until") or 0) if isinstance(cur, dict) else 0.0
        evs, newest = mws.unreported_events(since, kinds=("kill", "restore"))
        if not evs:
            return ""
        kills = [e for e in evs if e.get("kind") == "kill" and e.get("ok") is not False and not e.get("dry_run")]
        restores = [e for e in evs if e.get("kind") == "restore" and e.get("ok") is not False]
        lost = {e.get("sid"): e for e in evs if e.get("kind") == "restore"}  # the last try of each session counts
        lost = [e for e in lost.values() if e.get("ok") is False]
        parts = []
        if lost:
            parts.append(_plural(len(lost), "session") + " not restored (" + "; ".join(f"{_clip(e.get('name') or '?', 40)}: {_clip(e.get('why') or 'no reason noted')}" for e in lost[:3]) + ")")
        if kills:
            parts.append(_plural(len(kills), "kill") + " (" + "; ".join(_fmt_kill(e) for e in kills[-3:]) + ")")
        if restores:
            parts.append(_plural(len(restores), "session") + " restored")
        _plat.locked_update(cursor, lambda d: {**d, "reported_until": newest}, default={})
        if not parts:
            return ""
        return _clip("OOM guard since last session: " + ", ".join(parts) + ". Details: state/oomguard.events", _OOM_MAX)
    except Exception:  # noqa: BLE001
        return ""


__all__ = ["selfheal_line", "memwatch_line"]
