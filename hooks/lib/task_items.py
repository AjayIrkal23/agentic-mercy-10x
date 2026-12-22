"""task_items.py: the list of a task that has several parts, `items.json` in its run folder.

    {"items": [{"item": "export button on the report page", "check": "how it is proven", "status": "open", "note": ""}]}

`status` is `open`, `done` or `blocked` (then `note` says by what). JSON, because a model rewrites free text more readily than a status.
A session owns the list that it wrote last: `after-write.py` notes it, `finish-check.py` and `session-start.py` ask what is still open.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from lib import gate_state, turns

CLOSED = frozenset("done closed complete completed finished fixed dropped skipped cancelled canceled".split())


def remember(session: str, path: Path) -> None:
    gate_state.save(session, "task-items", {"path": str(path), "at": time.time()})


def written_since(session: str, start: str) -> bool:
    """The list changed after that time, so the work of this turn belongs to it."""
    began = turns.to_aware(start)
    return began is not None and began.timestamp() <= (gate_state.load(session, "task-items").get("at") or 0)


def line(session: str) -> str:
    """The items without a result, or "". A blocked one with a reason counts as settled: the report names it, nobody can finish it."""
    path, left = gate_state.load(session, "task-items").get("path"), []
    try:
        data = json.loads(Path(str(path)).read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return ""
    rows = data.get("items") if isinstance(data, dict) else data
    for row in rows if isinstance(rows, list) else []:
        status = str(row.get("status") or "open").strip().lower() if isinstance(row, dict) else "done"
        if status not in CLOSED and not (status == "blocked" and row.get("note")):
            left.append(str(row.get("item") or row.get("title") or row.get("text") or row.get("id") or "")[:120])
    left = [text for text in left if text]
    if not left:
        return ""
    more = f" and {len(left) - 6} more" if len(left) > 6 else ""
    return f"Open items in {path}: {'; '.join(left[:6])}{more}."


__all__ = ["remember", "written_since", "line"]
