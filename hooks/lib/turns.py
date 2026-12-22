"""turns.py: the owner's messages and the current turn, read from a session transcript.

The only reader of "his latest message". A turn starts at his last prompt. Messages he sends while Claude works
and his answers to a question Claude asked are his words too. Tool results, task notifications, hook feedback,
skill bodies and messages of other sessions are not, and neither is the question he answered: Claude wrote it.

The rows come from `transcript_file.py`. What he said is found through an index of them (`transcript_index.py`), so that a gate costs the same in the tenth
hour of a session as in the first. Nothing here raises: an unreadable transcript is an empty one.
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator, NamedTuple, TypeVar

from lib import transcript_index, transcript_wait
from lib.prompt_text import is_machine_text
from lib.transcript_file import BLOCK, MAX_BYTES, SMALL, blocks_of, lines_back, row_of, to_aware, tool_rows, was_run, went_well

T = TypeVar("T")
LATE_S = 2.0
THERE_S = 8 * 60  # 30 days: up to here he writes again within ten minutes in most cases, later every fourth question stands for more than an hour


class Message(NamedTuple):
    when: datetime | None
    text: str
    said_before: str  # the last thing Claude wrote before it; for an answer, its question
    answer: bool = False  # he answered a question Claude asked with a form; each question of a form is a message of its own
    aside: bool = False  # said while Claude was at work, or after he had interrupted it
    asked: str = ""  # with `asks`: the last text of Claude before it that asked him something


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
    """The transcript for a gate that asks what he said, once his newest word is written: Claude Code writes the file a moment after the hook has started. The call of
    an agent stands in another file, and his word is long there by then. A version that does not tell the id of the prompt leaves only the call itself as a sign."""
    path, call = payload.get("transcript_path"), payload.get("tool_use_id")
    if path and call and not payload.get("agent_id"):
        if payload.get("prompt_id"):
            transcript_wait.until_written(str(path), str(payload.get("session_id") or ""), str(payload["prompt_id"]))
        else:
            _wait_for(str(path), str(call))
    return path


def _prompt(row: dict) -> str:
    """Text of a prompt he typed, "" for every other row."""
    if row.get("type") != "user" or row.get("isMeta") or row.get("isCompactSummary") or row.get("isSidechain"):  # the last one: the brief of an agent
        return ""
    origin = row.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return ""
    blocks = blocks_of(row)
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


def _said(row: dict) -> str:
    """The words of Claude in a row of the conversation."""
    if row.get("type") != "assistant" or row.get("isSidechain"):
        return ""
    return "\n".join(str(b.get("text") or "") for b in blocks_of(row) if b.get("type") == "text")


def _may_be_his(line: bytes) -> bool:
    # a quoted key inside a string has escaped quotes, so these match real keys only
    if b'"type":"user"' in line or b'"type": "user"' in line:
        return b'"tool_use_id"' not in line or b'"answers"' in line
    return b'"queued_command"' in line


def _order_of_claude(row: dict) -> bool:
    """The prompt of a `claude -p` that a shell of Claude started (`bin/claude` leaves the variable). What he types there or sends from his phone is his."""
    return row.get("promptSource") == "sdk" and not row.get("origin") and bool(os.environ.get("AGENTIC_MERCY_STARTED_BY_CLAUDE"))


def _kind(line: bytes) -> str:
    """For the index: what a row is to `_messages` and `_turn`, "" when it changes nothing for them on their way back. Of the ends of turns only those count that ask him
    something, which `asks_him` decides: hundreds of others can stand between two words of his."""
    if b'"assistant"' in line and b'"text"' in line and (text := _said(row_of(line))):
        from lib.order_words import asks_him
        return "asks" if b'"end_turn"' in line and asks_him(text) else "said"
    if not _may_be_his(line):
        return ""
    row = row_of(line)
    return "his" if _prompt(row) or _aside(row) or _answers(row) or b'"[Request interrupted' in line else ""


@lru_cache(maxsize=1)
def _code() -> str:
    """Another one after every change of the package, and with it another index: what `_kind` answers hangs on half a dozen modules."""
    stats = [entry.stat() for entry in os.scandir(Path(__file__).parent) if entry.name.endswith(".py")]
    return f"{max(s.st_mtime_ns for s in stats)}.{sum(s.st_size for s in stats)}"


def _back(path, use: Callable[[Iterator[bytes]], T], asks: Callable | None = None) -> T:
    """`use` with the rows that can matter to it, newest first. In a small file, for another `asks`, and when the index turns out wrong on the way, that is every row."""
    try:
        if os.path.getsize(path) > SMALL and (asks is None or asks.__module__ == "lib.order_words" and asks.__name__ == "asks_him"):
            return use(transcript_index.rows_back(str(path), _kind, MAX_BYTES, _code()))
    except (OSError, TypeError, ValueError, transcript_index.Moved):
        pass
    return use(lines_back(path) if path else iter(()))


def messages(path, limit: int = 4, asks: Callable[[str], bool] | None = None) -> list[Message]:
    """His last messages, newest first. ``asks`` tells whether a text asks him for something, for `Message.asked`: when an agent reports after Claude had put its
    question, another text stands behind it, and his "yes" in the morning still means the question. That was so for every sixth "yes" of 30 days."""
    return _back(path, lambda lines: _messages(lines, limit, asks), asks)


def _messages(lines: Iterator[bytes], limit: int, asks: Callable[[str], bool] | None) -> list[Message]:
    found: list[list] = []
    for line in lines:
        if found and b'"assistant"' in line and (not found[-1][2] or asks and not found[-1][5] and b'"end_turn"' in line):
            if text := _said(row_of(line)):
                found[-1][2] = found[-1][2] or text
                found[-1][5] = text if asks and asks(text) else ""
        elif _may_be_his(line):
            row = row_of(line)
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
    return _back(path, _turn)


def _turn(lines: Iterator[bytes]) -> tuple[str, list[str]]:
    said: list[str] = []
    for line in lines:
        if _may_be_his(line):
            row = row_of(line)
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


__all__ = ["Message", "to_aware", "lines_back", "transcript", "messages", "current_turn", "is_there", "was_run", "went_well", "tool_rows"]
