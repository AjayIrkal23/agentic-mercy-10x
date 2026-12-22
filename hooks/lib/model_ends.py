"""model_ends.py: when what the owner said about models and effort is over: with a stated day, or with a new task.

expire(d, key, now, new_task) takes it out of `d`, what is stored for a session. The slots are described in lib/model_state."""
from __future__ import annotations

from datetime import datetime, timedelta

from lib import model_pin as _pins
from lib.model_mode import EFFORTS, MODES, named


def day_ends(now: float) -> float:
    """"Today" is over at five in the morning: he often works past midnight. A word after midnight means the day that begins."""
    here = datetime.fromtimestamp(now)
    end = here.replace(hour=5, minute=0, second=0, microsecond=0)
    while end - here < timedelta(hours=5):
        end += timedelta(days=1)
    return end.timestamp()


def _ended(since: float, heard: float | None, now: float, strong: bool) -> bool:
    """Whether a new request ends what he chose for the task. One sentence does not tell where a task ends: 20 of 27 such choices fell by a word about the
    same page. In doubt it stays: until he was silent for an hour, at most for twelve; what makes the work weaker, and would hold critical work down, for ten minutes."""
    return now - since >= (43_200 if strong else 600) or strong and now - (heard or since) >= 3600


def _turn_over(d: dict, key: str | None, now: float) -> bool:
    """Below a standing order ("opus only", "dont use sonnet") the first new request ends a weaker model for the task."""
    turn, standing = d["turn"], d.get("only") or _pins.read(key)
    rank = MODES.index(turn.get("model") or MODES[0])
    weaker = standing and rank < MODES.index(standing["model"]) or any(b["model"] in named(turn) for b in d.get("bans") or [])
    return bool(weaker) or _ended(turn["since"], d.get("heard"), now, rank >= MODES.index("opus"))


def expire(d: dict, key: str | None, now: float, new_task: bool) -> None:
    """Takes out what is over: a stated day, and with a new request what he said for the last task."""
    for slot in ("only", "effort", "levels"):
        until = (d.get(slot) or {}).get("until")
        if isinstance(until, (int, float)) and now >= until:
            d[slot] = None
    d["bans"] = [b for b in d.get("bans") or [] if not (new_task and b["task"]) and not now >= (b.get("until") or now + 1)] or None
    if not new_task:
        return
    if d.get("turn") and _turn_over(d, key, now):
        d["turn"] = None
    for slot in ("effort", "levels", "named"):
        held = d.get(slot)
        if held and (slot == "named" or held.get("until") == "task"):
            low = slot != "named" and any(EFFORTS.index(x) < EFFORTS.index("xhigh") for x in ([held["level"]] if slot == "effort" else held["of"].values()) if x in EFFORTS)
            if _ended(held["since"], d.get("heard"), now, not low):
                d[slot] = None


def for_the_task(d: dict) -> bool:
    return bool(d.get("turn") or d.get("named") or any((d.get(slot) or {}).get("until") == "task" for slot in ("effort", "levels")))


__all__ = ["day_ends", "expire", "for_the_task"]
