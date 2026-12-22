"""memwatch_sessions.py: what the memory guard knows about the open Claude Code sessions: which one is idle, which one hangs, which one a kill hit.

It reads the entries of hooks/session-ledger.py and the transcripts they name.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

from lib import platform as plat
from lib.memwatch_sample import chain
from lib.transcript_file import to_aware

_spec = importlib.util.spec_from_file_location("session_ledger", Path(__file__).resolve().parents[1] / "session-ledger.py")
ledger = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ledger)


def open_sessions(folder: Path) -> list[dict]:
    """The entries of sessions that nobody ended since this start of the machine. An older one names a process number that belongs to another
    program by now."""
    out, boot = [], plat.boot_id()
    try:
        files = sorted(folder.glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            e = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(e, dict) and e.get("ended") in (None, False) and isinstance(e.get("pid"), int) and e.get("boot_id") in (None, boot):
            e.setdefault("sid", f.stem)
            out.append(e)
    return out


def _mtime(path) -> float:
    try:
        return os.stat(path).st_mtime
    except (OSError, TypeError, ValueError):
        return 0.0


def pending_bash_since(transcript, max_bytes: int = 262144) -> float | None:
    """When the oldest shell command at the end of the transcript began that has no result yet; None when all have one, 0.0 when its time is unknown."""
    try:
        with open(transcript, "rb") as fh:
            fh.seek(max(0, fh.seek(0, os.SEEK_END) - max_bytes))
            lines = fh.read().split(b"\n")
    except (OSError, TypeError):
        return None
    pending: dict = {}
    for raw in lines:
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        message = row.get("message") if isinstance(row, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for item in content if isinstance(content, list) else ():
            if not isinstance(item, dict):
                continue
            if item.get("type") == "tool_use" and item.get("name") == "Bash" and item.get("id"):
                when = to_aware(row.get("timestamp"))
                pending[item["id"]] = when.timestamp() if when else 0.0
            elif item.get("type") == "tool_result":
                pending.pop(item.get("tool_use_id"), None)
    return min(pending.values()) if pending else None


def stuck_scan(entries: list[dict], now: float, pending_s: float = 1800) -> list[dict]:
    out = []
    for e in entries:
        since = pending_bash_since(e.get("transcript"))
        if since is not None and since > 0 and now - since >= pending_s:
            out.append({"sid": e["sid"], "since": since})
    return out


def last_work(e: dict) -> float:
    """When the session last wrote something: into its transcript, or one of its agents into its own. While agents work, the main transcript is
    silent for hours. `seen` does not count: the status line writes it every ten seconds, also in a session left alone."""
    main = str(e.get("transcript") or "")
    return max([_mtime(main), *(_mtime(f) for f in Path(main.removesuffix(".jsonl"), "subagents").rglob("*"))] if main else [0.0])


def idle_session(live: list[dict], now: float, idle_min: float, by_pid: dict, fg_pid: int | None = None, busy=lambda pid: False) -> dict | None:
    """The entry of the session that has been idle for longest, of those that would come back: neither it nor its agents wrote anything for
    ``idle_min`` minutes, and it is not ``busy``. Never the one that worked last, nor the one in the tmux pane he looks at."""
    if not live:
        return None
    last: dict = {}
    for e in live:  # by process: an old entry of the same process does not make it idle
        last[e["pid"]] = max(last.get(e["pid"], 0.0), last_work(e))
    newest = max(last, key=last.get)
    idle = [e for e in live if e["pid"] != newest and now - last[e["pid"]] >= idle_min * 60 and e.get("kind") != "print"
            and not (fg_pid and fg_pid in chain(e["pid"], by_pid))  # fg_pid is the shell of the pane; claude is below it
            and os.path.isfile(e.get("transcript") or "") and pending_bash_since(e["transcript"]) is None and not busy(e["pid"])
            and ledger.may_come_back(e)]
    return min(idle, key=lambda e: last[e["pid"]], default=None)


def hit_by(ev: dict, entries: list[dict], by_pid: dict) -> dict | None:
    """The session that a kill hit: the same scope, its own process, or one that was below it at the last look."""
    for e in entries:
        if ev.get("unit") and ev["unit"] == e.get("scope"):
            return e
        pid = ev.get("pid")
        if pid and (pid == e.get("pid") or e.get("pid") in chain(pid, by_pid)):
            return e
    return None
