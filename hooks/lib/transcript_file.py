"""transcript_file.py: the rows of a session transcript, newest first, and what came of a tool call. Who said what is in `turns.py`, which hands all of this on.

Transcripts reach hundreds of megabytes, so everything reads backwards from the end and stops as soon as it can. Nothing here raises: an unreadable transcript is an
empty one.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from lib import gate_state

BLOCK = 1 << 20
MAX_BYTES = 96 << 20
SMALL = 4 << 20  # a smaller file is read as it is, in 5 ms
_REFUSED = re.compile(r"doesn't want to (?:proceed|take)|was rejected|interrupted by user|hook error|has been denied|requires approval", re.I)
_UNSURE = re.compile(r"already in use|\bconflict\b|error response from|running in background", re.I)


def to_aware(value) -> datetime | None:
    """ISO 8601 text as an aware datetime (UTC when it names no zone)."""
    try:
        when = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def lines_back(path) -> Iterator[bytes]:
    """The raw lines of a file, last one first."""
    try:
        with open(Path(str(path)), "rb") as fh:
            pos, rest = fh.seek(0, 2), b""
            stop = max(0, pos - MAX_BYTES)
            while pos > stop:
                step = min(BLOCK, pos - stop)
                pos -= step
                fh.seek(pos)
                first, *lines = (fh.read(step) + rest).split(b"\n")
                rest = first
                yield from (line for line in reversed(lines) if line.strip())
            if pos == 0 and rest.strip():
                yield rest
    except (OSError, ValueError):
        return


def row_of(line: bytes) -> dict:
    try:
        row = json.loads(line)
        return row if isinstance(row, dict) else {}
    except ValueError:
        return {}


def blocks_of(row: dict) -> list[dict]:
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _result(path, call: str) -> dict | None:
    for line in lines_back(path) if path and call else ():
        if call.encode() in line:
            blocks = blocks_of(row_of(line))
            found = next((b for b in blocks if b.get("tool_use_id") == call), None)
            if found or any(b.get("id") == call for b in blocks):  # the call itself: no result yet. A note of a hook may name it too
                return found
    return None


def _outcome(path, call: str) -> str:
    """What came of a call: "well", "error", "refused" or "unsure", and "" without a result. It does not change any more, so a large file is searched for it once."""
    file = Path(str(path or ""))
    known = gate_state.load(file.stem, "outcomes")
    if call in known:
        return str(known[call])
    found = _result(path, call)
    if found is None:
        return ""
    text = json.dumps(found.get("content"))
    out = ("refused" if _REFUSED.search(text) else "error") if found.get("is_error") else "unsure" if _UNSURE.search(text) else "well"
    if file.stat().st_size > SMALL:
        gate_state.save(file.stem, "outcomes", dict([*known.items(), (call, out)][-50:]))
    return out


def was_run(path, call: str) -> bool:
    """This tool call has a result, and it is no refusal: neither his in the dialogue nor that of a hook."""
    return _outcome(path, call) not in ("", "refused")


def went_well(payload: dict, call: str, agent: str = "") -> bool:
    """An earlier call of this session, or of its agent ``agent``, came back without an error, also none that a longer line swallowed: "the name is already in use"."""
    main = Path(str(payload.get("transcript_path") or ""))
    files = main.with_suffix("").glob(f"subagents/**/agent-{agent}.jsonl") if re.fullmatch(r"[\w-]+", agent) else [main]
    return next(filter(None, (_outcome(file, call) for file in files)), "") == "well"


def tool_rows(path, since: str) -> Iterator[dict]:
    """The tool calls and results after `since` in the conversation and in every agent that worked for it, newest first per file."""
    main = Path(str(path))
    agents = main.with_suffix("") / "subagents"
    start = to_aware(since)
    files = [main]
    for file in agents.rglob("*.jsonl") if start and agents.is_dir() else ():
        try:
            if file.stat().st_mtime >= start.timestamp():
                files.append(file)
        except OSError:
            continue
    for file in files:
        for line in lines_back(file):
            if b'"tool_use' in line or b'"bashEditDiff"' in line:
                row = row_of(line)
                if str(row.get("timestamp") or since) < since:
                    break
                yield row


__all__ = ["MAX_BYTES", "SMALL", "to_aware", "lines_back", "row_of", "blocks_of", "was_run", "went_well", "tool_rows"]
