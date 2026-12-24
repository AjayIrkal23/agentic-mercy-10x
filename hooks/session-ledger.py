#!/usr/bin/env python3
"""session-ledger.py: which Claude Code sessions are alive (SessionStart / SessionEnd link).

  start   writes state/live-sessions/<sid>.json: {"sid","pid","cwd","transcript","tmux","scope","kind","boot_id","source","started",
          "seen","ended":null,"restores":[times]}. When another process has the session open, `twin` keeps that one's entry, and a resume tells
          him and Claude (lib/twin_session.py)
  end     removes the entry (SessionEnd has 1.5 s for all links); when that fails, marks it `ended`. A saved usage-limit stop goes too: he
          closed the session or its window and does not expect it back. It stays when the PC shuts down, which closes every window. The
          entry stays when the memory guard stopped it (`<sid>.stopped` beside the entry, until the next start), because then it has to
          come back; it goes over to another process that holds the same session.

SessionEnd does not run on SIGKILL, so an entry whose pid is dead and whose `ended` is null is a session that nobody closed.
scripts/restore_sessions.py imports this file and brings those back; the memory guard (hooks/tools/memwatch.py) reads the entries. A
different boot_id means the pid belongs to an earlier boot. Windows: no entries, because the restore needs tmux. Any error prints {} and exits 0.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import limit_resume, twin_session  # noqa: E402
from lib import platform as plat  # noqa: E402

_SID_RE = re.compile(r"[^A-Za-z0-9._-]")
# Claude Code session ids are UUIDs (`--session-id` requires one): fixture and verifier ids never enter the ledger.
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
HIS_OWN_EXIT = {"prompt_input_exit", "logout", "clear", "resume"}
MOST_TRIES = 2


def _now() -> int:
    return int(time.time())


def ledger_dir() -> Path:
    d = plat.state_dir() / "live-sessions"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def entry_path(sid) -> Path | None:
    safe = _SID_RE.sub("_", str(sid or ""))[:128]
    return ledger_dir() / f"{safe}.json" if safe else None


def read_entry(sid) -> dict | None:
    p = entry_path(sid)
    if p is None:
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def write_entry(d: dict) -> bool:
    p = entry_path(d.get("sid"))
    return bool(p) and plat.atomic_write(p, json.dumps(d, indent=1))


def mark_file(sid) -> Path:
    """Holds the memory guard's word that this session has to come back: "idle" when the guard stopped it while nothing was going on, else
    "killed". A file of its own, because the status line rewrites the entry every ten seconds."""
    return entry_path(sid).with_suffix(".stopped")


def stop_mark(sid) -> str:
    try:
        return mark_file(sid).read_text(encoding="utf-8")
    except OSError:
        return ""


def _unlink(path: Path) -> None:
    os.unlink(path)


def _claude_pid() -> int | None:
    """Claude Code sets CLAUDE_PID to its own process id for every hook command, on every OS."""
    try:
        return int(os.environ["CLAUDE_PID"])
    except (KeyError, ValueError):
        return None


def _alive(e: dict, boot: str | None) -> bool:
    pid = e.get("pid")
    if e.get("ended") is not None or not isinstance(pid, int) or isinstance(pid, bool):
        return False
    if e.get("boot_id") and boot and e["boot_id"] != boot:
        return False
    return plat.pid_alive(pid)


def _holders(e: dict | None, boot: str | None = None) -> list[dict]:
    """The entry itself and its `twin`, as far as they are not ended, of the same boot, and their process is there."""
    boot = boot or plat.boot_id()
    return [one for one in (e, (e or {}).get("twin")) if isinstance(one, dict) and _alive(one, boot)]


def is_live(e: dict, boot: str | None = None) -> bool:
    return bool(_holders(e, boot))


def _entries():
    try:
        files = sorted(ledger_dir().glob("*.json"))
    except OSError:
        return
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("sid"):
            yield d


def _last_sign(e: dict) -> float:
    """When the session was last known to live. Without a status line (Remote Control) only its transcript tells."""
    try:
        wrote = os.stat(e.get("transcript") or "").st_mtime
    except OSError:
        wrote = 0
    return max(e.get("started") or 0, e.get("seen") or 0, wrote)


def classify(max_age_s: float, now=None) -> dict:
    """{eligible, stale, ended, live}: lists of entries, each sorted by `started`. A `-p` run that died is stale: nobody waits for it."""
    now = _now() if now is None else now
    boot = plat.boot_id()
    out: dict = {"eligible": [], "stale": [], "ended": [], "live": []}
    for e in _entries():
        pid = e.get("pid")
        if e.get("ended") is not None:
            out["ended"].append(e)
        elif is_live(e, boot):
            out["live"].append(e)
        elif not isinstance(pid, int) or isinstance(pid, bool) or e.get("kind") == "print":
            out["stale"].append(e)
        elif _last_sign(e) >= now - max_age_s or stop_mark(e["sid"]):
            out["eligible"].append(e)
        else:
            out["stale"].append(e)
    for v in out.values():
        v.sort(key=lambda e: e.get("started") or 0)
    return out


def may_come_back(e: dict) -> bool:
    """False for a session that was brought back twice without coming to the end of a turn: its own work may be what brings the machine down."""
    return sum(not limit_resume.ended_a_turn(e.get("transcript"), t) for t in e.get("restores") or []) < MOST_TRIES


def amend(sid, known: dict, **fields) -> None:
    """Changes the entry of a session that is not running. One that was closed has none any more: it gets one that says `ended`, with what is `known`."""
    now = _now()
    blank = {"sid": sid, "pid": None, "cwd": known.get("cwd"), "transcript": known.get("transcript"), "started": now, "seen": now, "ended": now}
    write_entry({**(read_entry(sid) or blank), **fields})


def mode_start(payload: dict) -> dict:
    sid = payload.get("session_id")
    if plat.IS_WINDOWS or os.environ.get("CLAUDE_HOOK_DOCTOR") or not _UUID_RE.match(str(sid or "")):
        return {}
    source = payload.get("source") or "startup"
    now = _now()
    new = {"sid": sid, "pid": _claude_pid(), "cwd": payload.get("cwd") or os.getcwd(), "transcript": payload.get("transcript_path"),
           "tmux": plat.tmux_pane(), "scope": plat.scope_of(os.getpid()), "kind": limit_resume.session_kind(),
           "started": now, "seen": now, "ended": None, "restores": [], "boot_id": plat.boot_id(), "source": source}
    old = read_entry(sid) if source != "startup" else None
    for k in ("started", "restores"):
        if old and old.get(k):
            new[k] = old[k]
    # without its own number it cannot tell itself from another one; `/resume` inside a running program keeps the number
    twin = next((e for e in _holders(old) if e["pid"] != new["pid"] and twin_session.holds(e)), None) if old and new["pid"] else None
    if twin:
        new["twin"] = {k: v for k, v in twin.items() if k != "twin"}
    mark_file(sid).unlink(missing_ok=True)
    write_entry(new)
    return twin_session.said(twin, new["kind"]) if twin and source == "resume" else {}


def _going_down() -> bool:
    """The PC is shutting down. The desktop closes its windows first, when only logind knows; later logind is gone and systemd says it."""
    if not shutil.which("systemctl"):
        return False
    login = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PreparingForShutdown")
    try:
        said = [subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=0.5).stdout.strip()
                for cmd in (["systemctl", "is-system-running"], ["busctl", "get-property", *login])]
    except (OSError, subprocess.SubprocessError):
        return True
    return said[0] in ("stopping", "unknown", "") or said[1] == "b true"


def mode_end(payload: dict) -> None:
    sid = payload.get("session_id")
    p = entry_path(sid)
    if p is None:
        return
    mine = _claude_pid()
    other = next((e for e in _holders(read_entry(sid)) if mine and e["pid"] != mine), None)
    if other:  # another process has the same session open: the entry is that one's now
        write_entry({k: v for k, v in other.items() if k != "twin"})
        return
    if payload.get("reason") in HIS_OWN_EXIT:
        mark_file(sid).unlink(missing_ok=True)
    limit = plat.state_dir() / f"{p.stem}{limit_resume.SUFFIX}"
    if limit.exists() and (payload.get("reason") in HIS_OWN_EXIT or not (stop_mark(sid) or _going_down())):
        limit.unlink(missing_ok=True)
    if stop_mark(sid):
        return  # without this entry nobody would bring it back
    try:
        _unlink(p)
    except FileNotFoundError:
        pass
    except OSError:
        if p.exists():
            plat.locked_update(p, lambda d: {**d, "ended": _now()})


def main(argv=None) -> int:
    argv, answer = sys.argv[1:] if argv is None else argv, None
    try:
        payload = json.load(sys.stdin)
        if isinstance(payload, dict):
            answer = (mode_end if argv[:1] == ["end"] else mode_start)(payload)
    except Exception:  # noqa: BLE001 - fail open
        pass
    print(json.dumps(answer or {}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
