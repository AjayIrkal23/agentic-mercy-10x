"""twin_session.py: one conversation, open in two processes. hooks/session-ledger.py knows both when the second one starts, and says so.

After a crash the restore opened a session in a tmux window that nobody looked at, and half a minute later the owner resumed the same one in a terminal. Both went on by
themselves and changed the same files for 45 minutes. Nothing is ended here: which of the two goes on is his decision.

    holds(entry)             the process of this ledger entry is still the one that wrote it
    said(other, this_kind)   what the owner and Claude are told in the session that starts now, about the one that is open already
"""
from __future__ import annotations

import os
import shlex
import time

from lib import platform as plat

_LOOK_S = 2
_SLACK_S = 60  # a clock that was set right in between; no process number comes back as fast


def _process(pid) -> tuple[str, str, float | None]:
    """(state, terminal, when it began); ("", "", None) where `ps` does not say."""
    said = plat.run(["ps", "-o", "stat=", "-o", "tty=", "-o", "lstart=", "-p", str(pid)], timeout=_LOOK_S, env={**os.environ, "LC_ALL": "C"}).stdout or ""
    state, tty, began = [*said.split(None, 2), "", "", ""][:3]
    try:
        return state, tty.strip("?"), time.mktime(time.strptime(began.strip(), "%a %b %d %H:%M:%S %Y"))
    except ValueError:
        return state, tty.strip("?"), None


def holds(entry: dict) -> bool:
    """For an entry whose process number is in use. A program that began after the entry was last written has only got the number, and a dead process that nobody has
    collected yet keeps it."""
    state, _, began = _process(entry["pid"])
    return not state.startswith("Z") and (began is None or began <= (entry.get("seen") or entry.get("started") or 0) + _SLACK_S)


def _where(other: dict) -> tuple[str, str]:
    """(where the other one is open, the command that shows it)"""
    if other.get("kind") == "print":
        return "a `claude -p` run in the background", ""
    if other.get("kind") == "bridge":
        return "a Remote Control session", ""
    tty = _process(other["pid"])[1]
    if other.get("tmux"):
        env = {k: v for k, v in os.environ.items() if k != "TMUX"}  # the usual server, where the restore opens its windows
        window = plat.run(["tmux", "display-message", "-p", "-t", str(other["tmux"]), "#{pane_tty} #{session_name}:#{window_index}"], timeout=_LOOK_S, env=env).stdout or ""
        at, _, window = window.strip().partition(" ")
        if tty and at == f"/dev/{tty}":  # a pane of that number may belong to another server
            return f"the tmux window {window}", f"tmux {'switch-client' if plat.tmux_pane() else 'attach'} -t {shlex.quote(window)}"
    return (f"another terminal ({tty})", "") if tty else ("another window", "")


def said(other: dict, this_kind: str) -> dict:
    where, look = _where(other)
    shows = f" (`{look}` shows it)" if look else ""
    ends = "wait until it is done, or close this one" if other.get("kind") == "print" else "close one of the two"
    fact = (f"This conversation is open twice: process {other['pid']} holds it as well, in {where}{shows}, folder {other.get('cwd') or '(unknown)'}. It goes on by itself and may be "
            "changing the same files right now. ")
    if this_kind == "print":  # nobody reads a screen here, and nobody can answer
        return {"additionalContext": fact + "Nobody can answer in this `-p` run: do what the prompt asks as far as it changes no file, and say in the result what was left out and why."}
    return {
        "systemMessage": f"This conversation is also open in {where}{shows}. Both go on by themselves and change the same files: {ends}.",
        "additionalContext": fact + "Do not change files, and do not start anything that does, before the owner or the other session has settled who goes on: ListAgents shows the other "
                                    "one and SendMessage reaches it. Do not end a process yourself. When this session was brought back automatically (\"Session restored automatically\" "
                                    "stands at the start of its prompt), the owner is most likely in the other one: tell it with SendMessage that this window can be closed, and end the turn."}


__all__ = ["holds", "said"]
