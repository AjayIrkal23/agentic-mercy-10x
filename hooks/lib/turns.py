"""turns.py: the owner's messages and the current turn, read from a session transcript.

The only reader of "his latest message". A turn starts at his last prompt. Messages he sends while Claude works
and his answers to a question Claude asked are his words too. Tool results, task notifications, hook feedback,
skill bodies and messages of other sessions are not, and neither is the question he answered: Claude wrote it.

Transcripts reach hundreds of megabytes, so everything reads backwards from the end and stops as soon as it can.
Nothing here raises: an unreadable transcript is an empty one.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator, NamedTuple

from lib.prompt_text import is_machine_text

BLOCK = 1 << 20
MAX_BYTES = 96 << 20
LATE_S = 2.0
THERE_S = 8 * 60  # 30 days: up to here he writes again within ten minutes in most cases, later every fourth question stands for more than an hour
_REFUSED = re.compile(r"doesn't want to (?:proceed|take)|was rejected|interrupted by user|hook error|has been denied|requires approval", re.I)
_UNSURE = re.compile(r"already in use|\bconflict\b|error response from|running in background", re.I)


class Message(NamedTuple):
    when: datetime | None
    text: str
    said_before: str  # the last thing Claude wrote before it; for an answer, its question
    answer: bool = False  # he answered a question Claude asked with a form; each question of a form is a message of its own
    aside: bool = False  # said while Claude was at work, or after he had interrupted it
    asked: str = ""  # with `asks`: the last text of Claude before it that asked him something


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


@lru_cache(maxsize=8)
def _wait_for(path: str, call: str) -> None:
    """Until this tool call stands in the last megabyte of the file, `LATE_S` at most and once per process."""
    end = time.monotonic() + LATE_S
    try:
        while time.monotonic() < end:
            with open(path, "rb") as fh:
                fh.seek(max(0, fh.seek(0, 2) - BLOCK))
                if call.encode() in fh.read():
                    return
            time.sleep(0.02)
    except (OSError, ValueError):
        return


def transcript(payload: dict):
    """The transcript for a gate that asks what he said. Claude Code writes the file a moment after the hook has started (0.07 s, longer on a busy disk), and in
    order: once the call that is judged stands there, his newest word does too. The call of an agent stands in another file, and his word is long there by then."""
    path, call = payload.get("transcript_path"), payload.get("tool_use_id")
    if path and call and not payload.get("agent_id"):
        _wait_for(str(path), str(call))
    return path


def _row(line: bytes) -> dict:
    try:
        row = json.loads(line)
        return row if isinstance(row, dict) else {}
    except ValueError:
        return {}


def _blocks(row: dict) -> list[dict]:
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _prompt(row: dict) -> str:
    """Text of a prompt he typed, "" for every other row."""
    if row.get("type") != "user" or row.get("isMeta") or row.get("isCompactSummary") or row.get("isSidechain"):  # the last one: the brief of an agent
        return ""
    origin = row.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return ""
    blocks = _blocks(row)
    if any(b.get("type") == "tool_result" for b in blocks):
        return ""
    text = "\n".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text").strip()
    return "" if is_machine_text(text) else text


def _aside(row: dict) -> str:
    """Text of a message he sent while Claude worked."""
    note = row.get("attachment")
    if not isinstance(note, dict) or note.get("type") != "queued_command":
        return ""
    origin = note.get("origin") if isinstance(note.get("origin"), dict) else {}
    prompt = note.get("prompt")
    if isinstance(prompt, list):
        prompt = "\n".join(str(b.get("text") or "") for b in prompt if isinstance(b, dict))
    return str(prompt or "").strip() if origin.get("kind") == "human" else ""


def _answers(row: dict) -> list[tuple[str, str]]:
    """(his answer, the question) for each question of a form that he filled in."""
    result = row.get("toolUseResult")
    answers = result.get("answers") if isinstance(result, dict) else None
    return [(str(answer), str(question)) for question, answer in answers.items()] if isinstance(answers, dict) else []


def _may_be_his(line: bytes) -> bool:
    # a quoted key inside a string has escaped quotes, so these match real keys only
    if b'"type":"user"' in line or b'"type": "user"' in line:
        return b'"tool_use_id"' not in line or b'"answers"' in line
    return b'"queued_command"' in line


def _order_of_claude(row: dict) -> bool:
    """The prompt of a `claude -p` that a shell of Claude started (`bin/claude` leaves the variable). What he types there or sends from his phone is his."""
    return row.get("promptSource") == "sdk" and not row.get("origin") and bool(os.environ.get("AGENTIC_MERCY_STARTED_BY_CLAUDE"))


def messages(path, limit: int = 4, asks: Callable[[str], bool] | None = None) -> list[Message]:
    """His last messages, newest first. ``asks`` tells whether a text asks him for something, for `Message.asked`: when an agent reports after Claude had put its
    question, another text stands behind it, and his "yes" in the morning still means the question. That was so for every sixth "yes" of 30 days."""
    found: list[list] = []
    for line in lines_back(path) if path else ():
        if found and b'"assistant"' in line and (not found[-1][2] or asks and not found[-1][5] and b'"end_turn"' in line):
            row = _row(line)
            if row.get("type") == "assistant" and not row.get("isSidechain"):
                text = "\n".join(str(b.get("text") or "") for b in _blocks(row) if b.get("type") == "text")
                found[-1][2] = found[-1][2] or text
                found[-1][5] = text if asks and asks(text) else ""
        elif _may_be_his(line):
            row = _row(line)
            when, prompt = to_aware(row.get("timestamp")), "" if _order_of_claude(row) else _prompt(row)
            text = prompt or _aside(row)
            new = [[when, text, "", False, not prompt, ""]] if text else [[when, answer, question, True, False, question] for answer, question in _answers(row)]
            if not new and found and not found[-1][2] and b'"[Request interrupted' in line:
                found[-1][4] = True
            if new and len(found) >= limit:
                break
            found += new
        if len(found) >= limit and found[-1][2] and (not asks or found[-1][5]):
            break
    return [Message(*f) for f in found[:limit]]


def current_turn(path) -> tuple[str, list[str]]:
    """(timestamp of the prompt that started this turn, everything he said since, oldest first). ("", []) without a prompt."""
    said: list[str] = []
    for line in lines_back(path) if path else ():
        if _may_be_his(line):
            row = _row(line)
            prompt = _prompt(row)
            said += [text for text in (prompt or _aside(row), *(answer for answer, _ in _answers(row))) if text]
            if prompt:
                return str(row.get("timestamp") or ""), said[::-1]
    return "", []


def is_there(payload: dict) -> bool:
    """He can answer a question on the screen: his last message is younger than eight minutes, and this is his own session, no agent and no `claude -p`."""
    from lib import limit_resume
    if payload.get("agent_id") or limit_resume.session_kind() == "print":
        return False
    last = messages(transcript(payload), 1)
    return bool(last and last[0].when and time.time() - last[0].when.timestamp() < THERE_S)


def _result(path, call: str) -> dict | None:
    for line in lines_back(path) if path and call else ():
        if call.encode() in line:
            blocks = _blocks(_row(line))
            found = next((b for b in blocks if b.get("tool_use_id") == call), None)
            if found or any(b.get("id") == call for b in blocks):  # the call itself: no result yet. A note of a hook may name it too
                return found
    return None


def was_run(path, call: str) -> bool:
    """This tool call has a result, and it is no refusal: neither his in the dialogue nor that of a hook."""
    found = _result(path, call)
    return found is not None and not (found.get("is_error") and _REFUSED.search(json.dumps(found.get("content"))))


def went_well(payload: dict, call: str, agent: str = "") -> bool:
    """An earlier call of this session, or of its agent ``agent``, came back without an error, also none that a longer line swallowed: "the name is already in use"."""
    main = Path(str(payload.get("transcript_path") or ""))
    files = main.with_suffix("").glob(f"subagents/**/agent-{agent}.jsonl") if re.fullmatch(r"[\w-]+", agent) else [main]
    found = next(filter(None, (_result(file, call) for file in files)), None)
    return found is not None and not found.get("is_error") and not _UNSURE.search(json.dumps(found.get("content")))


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
                row = _row(line)
                if str(row.get("timestamp") or since) < since:
                    break
                yield row


__all__ = ["Message", "to_aware", "lines_back", "transcript", "messages", "current_turn", "is_there", "was_run", "went_well", "tool_rows"]
