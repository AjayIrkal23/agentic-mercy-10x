"""session_notices.py: what background work did since the last session, for hooks/session-start.py. Each thing is said once.

``daily_run()``     the daily run (installer/daily.py) left ``state/selfheal-daily.json`` with ``reported: false``.
``memory_guard()``  kills and restores in ``state/oomguard.events`` after ``state/oomguard.cursor``.

Both return two texts: the details for Claude, and one sentence for him on the screen, because Claude does not pass its own on. He reads only what
concerns him and what to do then: a release that waits, what the repair could not fix in two runs, sessions that came back or did not. What
repairs itself and what the guard stopped (it said so at once, on the desktop) stay with Claude.

Both are "" when there is nothing to say or anything goes wrong. A dry run (``CLAUDE_HOOK_DOCTOR``) consumes nothing.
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
_UPDATE = 240  # with the command that installs it
_OOM_MAX = 480
_SILENT = "", ""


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


def _failed(d: dict) -> list:
    return _filled(d["health"], "fail") if isinstance(d.get("health"), dict) else []


def _summary(d: dict) -> str:
    """Problems first, so that a long list of changes never pushes them out."""
    failed = [r[0] if isinstance(r, list) and r else r for r in _failed(d)]
    changed, errors, parts = _filled(d, "changed"), _filled(d, "errors"), []
    if failed:
        more = f" (+{len(failed) - 3} more)" if len(failed) > 3 else ""
        parts.append("health check fails: " + ", ".join(_clip(f, 40) for f in failed[:3]) + more)
    if errors:
        parts.append(f"{len(errors)} error(s): " + _clip(errors[0]))
    if str(d.get("update") or "").strip():
        parts.append(_clip(d["update"], _UPDATE))
    if changed:
        more = f" (+{len(changed) - 4} more)" if len(changed) > 4 else ""
        parts.append("; ".join(_clip(c) for c in changed[:4]) + more)
    return _clip("Daily self-check: " + " | ".join(parts), _MAX_LINE) if parts else ""


def _daily_for_him(d: dict) -> str:
    from lib import gate_state
    said = []
    # installer/daily.py puts the time of the first failing run behind a row: with the time of this run the next one may still repair it
    stuck = [r[0] for r in _failed(d) if isinstance(r, list) and len(r) > 2 and r[2] != d.get("at")
             and gate_state.first_time("daily", "said", f"{r[0]} {r[2]}")]
    if stuck:
        said.append(f'the daily repair cannot fix this by itself: {", ".join(_clip(r, 40) for r in stuck[:3])}. Say "repair the Claude setup".')
    if str(d.get("update") or "").strip():
        said.append(_clip(d["update"], _UPDATE).split(" (python3 ")[0] + ".")  # the command is for Claude
    if d.get("postponed") and _filled(d, "errors"):
        said.append(f"the daily check was {_clip(d['errors'][0])}. It runs at the next start with more room.")
    return "\n".join(f"agentic-mercy: {s}" for s in said)


def daily_run() -> tuple[str, str]:
    try:
        if _plat is None or os.environ.get("CLAUDE_HOOK_DOCTOR"):
            return _SILENT
        path = _plat.state_dir() / "selfheal-daily.json"
        data = _load(path)
        if not isinstance(data, dict) or data.get("reported") is not False:
            return _SILENT
        taken: dict = {}

        def _take(d: dict) -> dict:
            if d.get("reported") is False:  # re-checked under the lock: another session may have won
                taken.update(d)
                d["reported"] = True
            return d

        _plat.locked_update(path, _take)
        return _summary(taken), _daily_for_him(taken)
    except Exception:  # noqa: BLE001
        return _SILENT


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


def memory_guard() -> tuple[str, str]:
    try:
        if _plat is None or os.environ.get("CLAUDE_HOOK_DOCTOR"):
            return _SILENT
        from lib import memwatch_state as mws
        cursor = mws.paths()["cursor"]
        cur = _load(cursor) or {}
        since = float(cur.get("reported_until") or 0) if isinstance(cur, dict) else 0.0
        evs, newest = mws.unreported_events(since, kinds=("kill", "restore"))
        if not evs:
            return _SILENT
        kills = [e for e in evs if e.get("kind") == "kill" and e.get("ok") is not False and not e.get("dry_run")]
        last = {e.get("sid"): e for e in evs if e.get("kind") == "restore"}  # the last try of each session counts
        lost, back = [e for e in last.values() if e.get("ok") is False], [e for e in last.values() if e.get("ok") is not False]
        parts, his = [], []
        if lost:
            names = "; ".join(f"{_clip(e.get('name') or '?', 40)}: {_clip(e.get('why') or 'no reason noted')}" for e in lost[:3])
            parts.append(_plural(len(lost), "session") + f" not restored ({names})")
            his.append(_plural(len(lost), "session") + f" did not come back ({names}). `claude --resume` in the folder opens it.")
        if kills:
            parts.append(_plural(len(kills), "kill") + " (" + "; ".join(_fmt_kill(e) for e in kills[-3:]) + ")")
        if back:
            parts.append(_plural(len(back), "session") + " restored")
            his.append(_plural(len(back), "session") + " came back: `tmux attach -t claude`.")
        _plat.locked_update(cursor, lambda d: {**d, "reported_until": newest}, default={})
        if not parts:
            return _SILENT
        return _clip("OOM guard since last session: " + ", ".join(parts) + ". Details: state/oomguard.events", _OOM_MAX), "\n".join(his)
    except Exception:  # noqa: BLE001
        return _SILENT


__all__ = ["daily_run", "memory_guard"]
