"""transcript_wait.py: until his newest word stands in the transcript.

Claude Code writes the transcript in batches, a tenth of a second late and later on a busy disk. A gate that looks at once can miss his last words: with the real
program and a fast answer his "deploy it" was missing, and so was his "don't deploy it yet". The call that is judged is no sign that they are there: its own row
comes only after the hook has ended (Claude Code 2.1.355), and waiting for it cost two seconds at every gated command. The signs are

  the running prompt  every hook is told its id (`prompt_id`), every row of the turn carries it, and the row of the prompt is the first of them
  his aside           a message that he sent while Claude works has the id of the turn it came into. `prompt_hook.py` notes it (`heard`), and it has to be there itself
"""
from __future__ import annotations

import hashlib
import time
from functools import lru_cache

from lib import gate_state

LATE_S = 2.0
TRIES = 3  # an aside that he took back never comes
BLOCK = 1 << 20
FAR = 16 << 20  # pictures and whole requests can follow the last row with the id: 8 MB at most in 2,241 calls of two long sessions


def _digest(text) -> str:
    return hashlib.sha256(" ".join(str(text or "").split()).encode("utf-8", "replace")).hexdigest()[:16]


def _stands(path: str, mark: bytes, far: int) -> bool:
    """Whether the mark is in the last `far` bytes of the file. The newest megabyte comes first."""
    with open(path, "rb") as fh:
        pos, after = fh.seek(0, 2), b""
        stop = max(0, pos - far)
        while pos > stop:
            step = min(BLOCK, pos - stop)
            pos -= step
            fh.seek(pos)
            block = fh.read(step)
            if mark in block + after:
                return True
            after = block[:len(mark)]
    return False


def heard(payload: dict) -> None:
    """Notes a word of his from UserPromptSubmit. It is an aside when the id of its prompt came with the word before, or stands in the transcript already: a turn that a
    notification has started."""
    path, prompt, session = (str(payload.get(key) or "") for key in ("transcript_path", "prompt_id", "session_id"))
    if not prompt or not session:
        return
    try:
        again = gate_state.load(session, "heard").get("prompt") == prompt or bool(path) and _stands(path, prompt.encode(), FAR)
    except OSError:
        again = False
    gate_state.save(session, "heard", {"prompt": prompt, "aside": _digest(payload.get("prompt")) if again else ""})


def _said(path: str, aside: str) -> bool:
    from lib import turns
    return any(_digest(message.text) == aside for message in turns.messages(path, 5))


@lru_cache(maxsize=8)
def _came(path: str, prompt: str, aside: str) -> bool:
    """False when it did not come in `LATE_S`. Asked once per process."""
    end, far, there = time.monotonic() + LATE_S, FAR, False
    try:
        while True:
            there = there or _stands(path, prompt.encode(), far)
            if there and (not aside or _said(path, aside)):
                return True
            if time.monotonic() >= end:
                return False
            far = BLOCK
            time.sleep(0.02)
    except (OSError, ValueError):
        return True


def until_written(path: str, session: str, prompt: str) -> None:
    note = gate_state.load(session, "heard")
    aside = str(note.get("aside") or "") if note.get("prompt") == prompt and note.get("tries", 0) < TRIES else ""
    if not _came(path, prompt, aside) and aside:
        gate_state.save(session, "heard", {**note, "tries": note.get("tries", 0) + 1})


__all__ = ["heard", "until_written"]
