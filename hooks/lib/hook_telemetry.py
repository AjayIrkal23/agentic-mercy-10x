"""hook_telemetry.py: the log of the hooks, `telemetry/hook-fires-<day>.jsonl`. One row per call, appended whole. Never raises.

`record(event, link_id, **fields)` adds the time. Usual fields: ms, session, agent, tool, decision, chars_out, error.
A refused command or an error text can hold a password, so every text goes through `scrub` first.
"""
from __future__ import annotations

import json
import time

from lib import platform as plat


def record(event: str, link_id: str, **fields) -> None:
    from lib.scrub import scrub
    row = {"ts": round(time.time(), 3), "event": event, "link_id": link_id, **{k: scrub(v) if isinstance(v, str) else v for k, v in fields.items()}}
    try:
        line = json.dumps(row, ensure_ascii=False, default=str) + "\n"
        plat.append_line(plat.telemetry_dir() / f"hook-fires-{time.strftime('%Y%m%d')}.jsonl", line.encode("utf-8", "replace"))
    except (OSError, TypeError, ValueError):
        pass


__all__ = ["record"]
