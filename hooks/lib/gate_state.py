"""gate_state.py: small per-session files of the hooks, under `state/gates/`. `tools/state-cleanup.py` removes them after two weeks.

  safe(text)                 a session or agent id as part of a file name
  load(session, name)        the dict in `<session>.<name>.json`, {} when there is none
  save(session, name, data)  replaces it
  first_time(session, name, key)  True the first time a key is seen for a session

Never raises. Two calls at the same moment may both win: these files keep a hook from repeating itself, nothing more.
"""
from __future__ import annotations

import json
from pathlib import Path

from lib import platform as plat


def safe(text) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(text or ""))[:120]


def path(session: str, name: str) -> Path:
    return plat.state_dir() / "gates" / f"{safe(session) or 'nosession'}.{name}.json"


def load(session: str, name: str) -> dict:
    try:
        data = json.loads(path(session, name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(session: str, name: str, data: dict) -> bool:
    return plat.atomic_write(path(session, name), json.dumps(data))


def first_time(session: str, name: str, key: str) -> bool:
    import hashlib  # 2 ms, and most calls of a gate only load
    data = load(session, name)
    seen = data.get("seen") if isinstance(data.get("seen"), list) else []
    mark = hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]
    if mark in seen:
        return False
    save(session, name, {**data, "seen": (seen + [mark])[-500:]})
    return True


__all__ = ["safe", "path", "load", "save", "first_time"]
