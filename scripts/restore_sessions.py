#!/usr/bin/env python3
"""restore_sessions.py: brings Claude Code sessions back that nobody closed on purpose, one after the other, into the tmux session `claude`.

Two kinds, in this order (`--resume-after-limit`: only the second):

  killed       an entry of the session ledger (hooks/session-ledger.py) whose process is gone, whose `ended` is null and that was seen within
               --max-age. A `-p` run is never brought back.
  usage limit  a saved stop (state/<sid>.stop-failure.json, hooks/lib/limit_resume.py) after its reset, when no process holds the session.
               Before the reset it waits, also when it was killed. A stop goes away when the session went on, or after eight days.

A session counts as restored when it has answered, not when tmux has opened a window (restore_launch.py). Each attempt leaves a row
{"kind": "restore", "sid", "name", "ok", "why"} in state/oomguard.events; the next session is told about it.

What keeps a bad start from becoming worse, in every run (`restore_enabled: false` in ~/.claude/oomguard.local.json switches all of it off):
  memory    looked at right before each launch: the guard's level has to be `ok`, and there has to be room for one session with its tool servers
  pace      the next one starts --stagger seconds after the last one has answered; --max launches per run and per hour
  later     a killed session that did not come back, or that did not fit, gets the mark `<sid>.stopped`; the guard starts another run while there is one
  no loop   a session that was brought back twice without coming to the end of a turn is left alone: its own work may bring the machine down
  no twin   nothing is opened that a process has open already; one run at a time; the same session not twice within ten minutes

Called by `claude-restore.service` after a start of the machine and by the memory guard. Windows: unsupported (tmux). Exit 0 always.
"""
from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "hooks"), str(ROOT / "scripts")]
import restore_launch  # noqa: E402
from lib import limit_resume, memwatch_state, oomguard_config  # noqa: E402
from lib import platform as plat  # noqa: E402

_spec = importlib.util.spec_from_file_location("session_ledger", ROOT / "hooks" / "session-ledger.py")
_sl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sl)

# lib/prompt_text.py knows how these begin: they are not the owner's words
_GONE = ("Background tasks, agents and workflows from before are gone. Check real state first (git status, files on disk), "
         "then continue the last step.")
CONTINUE_PROMPT = "Session restored automatically after a crash or OOM kill. " + _GONE
LIMIT_PROMPT = "Session restored automatically after a usage limit reset. " + _GONE
AGAIN_S, HOUR_S = 600, 3600
ROOM_MB = 5000  # a session takes about 2 GB; the rest keeps the machine out of `crit`
# Claude Code session ids are UUIDs; `claude --resume` of anything else cannot resume (fixture and verifier ids)
_SID_OK = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_WHY_NOT = {"gone": "went on, or too old", "live": "live", "waits": "waits for the reset"}


_now, _sleep = time.time, time.sleep


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Bring killed or limited Claude Code sessions back into tmux.")
    p.add_argument("--dry-run", action="store_true", help="plan only; write nothing, launch nothing")
    p.add_argument("--max", type=int, default=6, help="launches per run and per rolling hour (6)")
    p.add_argument("--max-age", type=int, default=7200, help="a killed session counts while it was seen within this many seconds (7200)")
    p.add_argument("--stagger", type=float, default=15, help="seconds between an answer and the next launch (15)")
    p.add_argument("--tmux-session", default="claude", help="tmux session name (claude)")
    p.add_argument("--resume-after-limit", action="store_true", help="only sessions that a usage limit stopped")
    p.add_argument("--state-dir", help="state folder (overrides CLAUDE_HOOK_STATE_DIR)")
    p.add_argument("--flag-file", help="JSON with restore_enabled (default ~/.claude/oomguard.local.json)")
    p.add_argument("--claude-bin", help="claude program (default ~/.claude/bin/claude, else claude on PATH)")
    # the service of version 5 passes these until the installer has written the new one; a crash in between must not leave the sessions behind
    p.add_argument("--only-if-ok", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--per-window", help=argparse.SUPPRESS)
    return p


def _read_json(path: Path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# --------------------------------------------------------------------------- which sessions
def _skip(out: dict, sid: str, reason: str) -> None:
    out["plan"].append({"sid": sid, "action": "skip", "reason": reason})


def killed(args, out: dict, state: Path) -> Iterator[dict]:
    groups = _sl.classify(args.max_age, now=_now())
    for kind in ("stale", "ended"):
        out["skipped"][kind] = len(groups[kind])
        for e in groups[kind]:
            _skip(out, e["sid"], kind)
    waiting = {s["sid"] for s in limit_resume.stops(state) if limit_resume.look(s, (), _now()) == "waits"}
    for e in groups["eligible"]:
        if e["sid"] in waiting:
            _skip(out, e["sid"], _WHY_NOT["waits"])
        else:  # nothing was going on in a session that the guard stopped as idle: it only has to be there again
            yield {**e, "prompt": "" if _sl.stop_mark(e["sid"]) == "idle" else CONTINUE_PROMPT}


def limited(args, out: dict, state: Path) -> Iterator[dict]:
    for stop in limit_resume.stops(state):
        entry = _sl.read_entry(stop["sid"]) or {}
        # a live session goes on by itself: resuming it would open a second copy. An entry without a pid may be alive.
        live = _sl.is_live(entry) or (bool(entry) and entry.get("pid") is None and entry.get("ended") is None)
        verdict = limit_resume.look(stop, {stop["sid"]} if live else (), _now())
        if verdict == "due":
            yield {**stop, **{k: v for k, v in entry.items() if v is not None}, "sid": stop["sid"], "prompt": LIMIT_PROMPT, "stop": stop["path"]}
            continue
        _skip(out, stop["sid"], _WHY_NOT[verdict])
        if verdict == "gone" and not args.dry_run:
            stop["path"].unlink(missing_ok=True)


# --------------------------------------------------------------------------- one session
def _event(job: dict, why: str) -> None:
    name = Path(restore_launch.folder_of(job)).name
    memwatch_state.append_event({"kind": "restore", "sid": job["sid"], "name": name, "ok": not why, "why": why, "ts": round(_now(), 3)})


def _tried(out: dict) -> int:
    return sum(p["action"] != "skip" for p in out["plan"])


def _hopeless(job: dict, out: dict, dry: bool) -> bool:
    """Not a session, or tried a moment ago, or brought back often enough. The last is said once."""
    sid, before = job["sid"], job.get("restores") or []
    wrong = "bad sid" if not _SID_OK.match(sid) else "tried within the last ten minutes" if before and _now() - before[-1] < AGAIN_S else ""
    if wrong:
        _skip(out, sid, wrong)
        return True
    if _sl.may_come_back(job):
        return False
    why = f"given up after {_sl.MOST_TRIES} tries: {job.get('failed') or 'it came back, but no turn has ended since'}"
    _skip(out, sid, why)
    if not dry:
        if not job.get("given_up"):
            _event(job, why)
            _sl.amend(sid, job, given_up=int(_now()))
        for f in (_sl.mark_file(sid), job.get("stop")):
            if f:
                f.unlink(missing_ok=True)
    return True


def _gate(args, out: dict, state: Path) -> bool:
    """False, with the reason in `stopped_reason`, when a cap or the memory says stop."""
    hour = [t for t in _read_json(state / "restore.cursor").get("launches") or [] if isinstance(t, (int, float)) and t >= _now() - HOUR_S]
    level, mem = memwatch_state.read(stale_s=30, now=_now()).level, plat.mem_probe() or {}  # no guard, or one that stopped: `ok`
    free, room = mem.get("mem_available_mb", ROOM_MB), min(ROOM_MB, 0.4 * mem.get("mem_total_mb", ROOM_MB))
    if _tried(out) >= args.max:
        out["stopped_reason"] = f"max {args.max}"
    elif len(hour) + (_tried(out) if args.dry_run else 0) >= args.max:
        out["stopped_reason"] = f"hourly cap {args.max}"
    elif level != "ok":
        out["stopped_reason"] = f"tier {level} after {out['launched']}"
    elif free < room:
        out["stopped_reason"] = f"only {free} MB free"
    else:
        return True
    return False


def _ask_again(job: dict) -> None:
    """The guard starts another run while there is such a mark. For a saved limit stop it looks anyway."""
    if not job.get("stop") and _SID_OK.match(job["sid"]) and not _sl.stop_mark(job["sid"]):
        _sl.mark_file(job["sid"]).write_text("killed", encoding="utf-8")


def _launch(job: dict, args, out: dict, state: Path) -> None:
    sid = job["sid"]
    if _sl.is_live(_sl.read_entry(sid) or {}) or restore_launch.running(sid):
        _skip(out, sid, "live")  # somebody else was faster, for example a remote control of his own
        return
    now = int(_now())
    plat.locked_update(state / "restore.cursor", lambda d: {"launches": [t for t in d.get("launches") or [] if t >= now - HOUR_S] + [now]})
    _sl.amend(sid, job, restores=[*(job.get("restores") or []), now])
    why = restore_launch.bring_back(sid, restore_launch.folder_of(job), job["prompt"], session=args.tmux_session, bin_=restore_launch.claude_bin(args.claude_bin),
                                    is_back=lambda: _sl.is_live(_sl.read_entry(sid) or {}), sleep=_sleep)
    _event(job, why)
    out["plan"].append({"sid": sid, "action": "failed" if why else "launch", "reason": why or "ok"})
    out["failed" if why else "launched"] += 1
    if why:
        _sl.amend(sid, job, failed=why)
        _ask_again(job)
    elif job.get("stop"):
        job["stop"].unlink(missing_ok=True)


# --------------------------------------------------------------------------- the run
def summary(**more) -> dict:
    return {"launched": 0, "failed": 0, "skipped": {"stale": 0, "ended": 0}, "stopped_reason": None, "dry_run": False, "plan": [], **more}


def _each(args, out: dict, state: Path) -> dict:
    jobs = itertools.chain(() if args.resume_after_limit else killed(args, out, state), limited(args, out, state))
    for job in jobs:
        if _hopeless(job, out, args.dry_run):
            continue
        if _tried(out) and not args.dry_run:
            _sleep(args.stagger)
        if not _gate(args, out, state):
            for left in [job, *jobs] if not args.dry_run else ():
                _ask_again(left)
            break
        if args.dry_run:
            out["plan"].append({"sid": job["sid"], "action": "launch", "reason": "dry-run"})
        else:
            _launch(job, args, out, state)
    return out


def run(args) -> dict:
    out = summary(dry_run=bool(args.dry_run), tmux_session=args.tmux_session)
    state = plat.state_dir()
    enabled = _read_json(args.flag_file).get("restore_enabled", True) if args.flag_file else oomguard_config.restore_enabled()
    if not enabled or plat.IS_WINDOWS:
        return {**out, "stopped_reason": "unsupported" if enabled else "flag_off"}
    if args.dry_run:
        return _each(args, out, state)
    if not shutil.which("tmux"):
        return {**out, "stopped_reason": "no tmux"}
    state.mkdir(parents=True, exist_ok=True)
    with plat.try_lock(state / "restore.lock") as mine:
        return _each(args, out, state) if mine else {**out, "stopped_reason": "locked"}


def main(argv=None) -> int:
    out = summary()
    try:
        args = build_parser().parse_args(argv)
        out["dry_run"] = bool(args.dry_run)
        if args.state_dir:
            os.environ["CLAUDE_HOOK_STATE_DIR"] = str(Path(args.state_dir).resolve())
        out = run(args)
    except SystemExit as exc:  # --help or a bad flag: argparse already printed
        if exc.code in (0, None):
            return 0
        out["stopped_reason"] = "error: usage"
    except Exception as exc:  # noqa: BLE001
        out["stopped_reason"] = f"error: {type(exc).__name__}"
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
