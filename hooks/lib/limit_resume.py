"""limit_resume.py: when a session that stopped on a usage limit may go on, and whether it did.

hooks/stop-failure-log.py writes ``state/<sid>.stop-failure.json`` with the reset time; hooks/tools/memwatch.py looks once a minute whether
one is due; scripts/restore_sessions.py brings the session back. An open session goes on by itself (Claude Code or the mercy mod), so only
sessions without a live process count here.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from lib.transcript_file import lines_back, to_aware

GRACE_S = 90
JUST_NOW = timedelta(minutes=10)  # "resets 7am" can arrive some seconds after seven: that is now, not tomorrow
WINDOW_S = 5 * 3600  # a limit without a readable reset: the length of the short window
MAX_AGE_S = 8 * 86400  # a weekly limit resets within seven days
SUFFIX = ".stop-failure.json"
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
# resets [Mon | Dec 19,] [at] 3:30pm [(Asia/Kolkata)]
_RESET = re.compile(
    rf"\bresets?\s+(?:on\s+)?(?:({'|'.join(_DAYS)})[a-z]*\.?,?\s+|({'|'.join(_MONTHS)})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+)?"
    r"(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?", re.I)


def session_kind(env=None) -> str:
    """``bridge``: served to Remote Control. ``print``: a ``-p`` run, which nobody expects back. ``terminal``: the rest."""
    env = os.environ if env is None else env
    if env.get("CLAUDE_CODE_ENVIRONMENT_KIND") == "bridge":
        return "bridge"
    return "print" if str(env.get("CLAUDE_CODE_ENTRYPOINT") or "").startswith("sdk") else "terminal"


def _zone(name):
    if not name:
        return None
    if name.strip().upper() in ("UTC", "GMT", "Z"):
        return timezone.utc
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name.strip())
    except Exception:  # noqa: BLE001 - no tz database (Windows) or an unknown name: this computer's zone
        return None


def parse_reset(text: str, now: float) -> float | None:
    """The epoch second of "resets Dec 19, 3:30pm (Asia/Kolkata)", "resets 1:30am (Asia/Kolkata)" or "resets Tue 5am"."""
    m = _RESET.search(text or "")
    if not m:
        return None
    weekday, month, day, hour, minute, ampm, zone = m.groups()
    h, mi = int(hour), int(minute or 0)
    if ampm:
        h = h % 12 + (12 if ampm.lower() == "pm" else 0)
    if h > 23 or mi > 59:
        return None
    tz = _zone(zone)
    here = datetime.fromtimestamp(now, tz) if tz else datetime.fromtimestamp(now).astimezone()
    at, past = here.replace(hour=h, minute=mi, second=0, microsecond=0), here - JUST_NOW
    if weekday:
        at += timedelta(days=(_DAYS.index(weekday.lower()) - here.weekday()) % 7)
        if at <= past:
            at += timedelta(days=7)
    elif month:
        try:
            at = at.replace(month=_MONTHS.index(month.lower()) + 1, day=int(day))
            at = at.replace(year=at.year + 1) if at <= past else at
        except ValueError:
            return None
        if at - here > timedelta(days=32):
            return None  # a date already past is old text, not a reset eleven months away
    elif at <= past:
        at += timedelta(days=1)
    return at.timestamp()


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def answers_since(transcript, since: float) -> Iterator[dict]:
    """Claude's answers in this transcript after ``since``, newest first. An API error is no answer, nor are the rows that close a session."""
    for raw in lines_back(transcript) if transcript else ():
        if b'"assistant"' not in raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("type") != "assistant" or row.get("isApiErrorMessage"):
            continue
        when = to_aware(row.get("timestamp"))
        if when is None:
            continue
        if when.timestamp() <= since + 1:
            return
        yield row


def went_on(transcript, since: float) -> bool:
    return next(answers_since(transcript, since), None) is not None


def ended_a_turn(transcript, since: float) -> bool:
    """Whether Claude came to the end of a turn after ``since``, not only to the next tool call."""
    return any((row.get("message") or {}).get("stop_reason") == "end_turn" for row in answers_since(transcript, since))


def look(stop: dict, live, now: float) -> str:
    """``gone`` (too old, or the session went on), ``live``, ``waits`` (before the reset) or ``due``."""
    ts = _num(stop.get("ts"))
    if not ts or now - ts > MAX_AGE_S or went_on(stop.get("transcript"), ts):
        return "gone"
    if stop.get("sid") in live:
        return "live"
    return "due" if now >= (_num(stop.get("resume_at")) or ts + WINDOW_S) + GRACE_S else "waits"


def stops(state: Path) -> list[dict]:
    """Every saved stop with its file as ``path``, oldest first."""
    out = []
    try:
        files = sorted(Path(state).glob("*" + SUFFIX))
    except OSError:
        return out
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out.append({**d, "sid": str(d.get("sid") or f.name[: -len(SUFFIX)]), "path": f})
    return sorted(out, key=lambda d: _num(d.get("ts")))


__all__ = ["GRACE_S", "SUFFIX", "answers_since", "ended_a_turn", "look", "parse_reset", "session_kind", "stops", "went_on"]
