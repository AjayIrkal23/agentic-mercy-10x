#!/usr/bin/env python3
"""daily.py: once a day, started by a session and running beside it: update, repair, check, and write down what happened.

A new release is handled first (``self_update``); if one was installed, its own installer already did the rest. Otherwise the
install pass runs, which changes only what differs, and the doctor answers whether this machine is healthy. The result is
``state/selfheal-daily.json``; the session start reads it and tells the user what needs him: ``{"at", "changed", "errors",
"reported", "update", "health": {"fail": [[row, detail, time of the first run in which it failed]], "warn": n}}``. The log beside
it holds names and statuses, no environment values. Nothing here asks for a password or waits for anybody.

He works while it runs. So one run a day for all sessions, at low priority, one download at a time, with systemd in a scope
that has a memory limit, and not while memory is short: then it stays due, and the next session start tries again.
Pure standard library.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import index_run  # noqa: E402
from lib import platform as plat  # noqa: E402
import lock  # noqa: E402

EVERY_H = 24
CHANGED = ("INSTALLED", "UPDATED", "ADDED", "REMOVED", "OK(rendered", "ENABLED", "CREATED", "RESTARTED", "MADE private")
BAD = ("WARN", "FAIL", "MISSING")
NEED_MB = 1000
LIMITS = ("MemoryHigh=1500M", "MemoryMax=2G", "MemorySwapMax=0", "CPUWeight=20", "IOWeight=20")
ONE_BY_ONE = {"UV_CONCURRENT_DOWNLOADS": "1", "UV_CONCURRENT_BUILDS": "1", "UV_CONCURRENT_INSTALLS": "1", "npm_config_maxsockets": "1", "GOMAXPROCS": "1"}
PATIENCE_S = 600
NOTHING = {"changed": [], "errors": [], "update": "", "health": {"fail": [], "warn": 0}}


class Later(BaseException):
    """Memory got short during the run and stayed so. Not an Exception, because the pass catches those and goes on."""


def summary_file() -> Path:
    return plat.state_dir() / "selfheal-daily.json"


def _write(data: dict) -> None:
    plat.atomic_write(summary_file(), json.dumps(data, indent=1) + "\n")


def _read() -> dict:
    try:
        data = json.loads(summary_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def due(now: dt.datetime) -> bool:
    try:
        return now - dt.datetime.fromisoformat(_read()["at"]) >= dt.timedelta(hours=EVERY_H)
    except (KeyError, ValueError, TypeError):
        return True


def not_a_session() -> bool:
    """The doctor and the tests start every hook; neither may repair the live machine."""
    if os.environ.get("CLAUDE_HOOK_DOCTOR") or (os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("DAILY_ALLOW_TEST")):
        return True
    if _ROOT.resolve() != plat.claude_dir().resolve():
        return True  # a worktree or a clone is not the installation
    try:
        payload = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read(65536)
        return bool(payload) and json.loads(payload).get("session_id") == "link-doctor"
    except (OSError, ValueError, AttributeError):
        return False


def postpone(now: dt.datetime, why: str) -> None:
    """Still due. After a week he hears of it, once, because repairs and security updates wait too."""
    old = _read()
    try:
        days = (now - dt.datetime.fromisoformat(old["at"])).days
    except (KeyError, ValueError, TypeError):
        return
    if days >= 7 and not old.get("postponed"):
        _write({**old, **NOTHING, "errors": [f"not run for {days} days: {why}"], "reported": False, "postponed": True})


def hold_back() -> None:
    """Between two steps: stand still while the memory guard asks everybody to; after ten minutes give up for now."""
    end = time.monotonic() + PATIENCE_S
    while index_run.pressed():
        if time.monotonic() >= end:
            raise Later
        time.sleep(5)


def in_scope() -> list[str]:
    """This run in a scope of its own, so that too much memory ends it and not a session; [] without systemd. memwatch stops
    what is called `claude-index-*` first; this has another name, because it may be in the middle of an update."""
    if not shutil.which("systemd-run") or plat.systemd_user_bus() is None:
        return []
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit=claude-daily-{os.getpid()}",
            *(x for limit in LIMITS for x in ("-p", limit)), plat.python_exe(), str(Path(__file__).resolve()), "--inside"]


def work() -> dict:
    import doctor  # noqa: PLC0415
    import osv  # noqa: PLC0415
    import selfheal  # noqa: PLC0415
    import self_update  # noqa: PLC0415
    changed, errors, log = [], [], []

    def emit(kind: str, name: str, status: str) -> None:
        line = f"{kind} {name}: {status}"
        log.append(line)
        if kind != "doctor" and status.startswith(CHANGED):
            changed.append(line)
        elif kind != "doctor" and status.startswith(BAD):
            errors.append(line)
        hold_back()

    update = ""
    try:
        update = self_update.look(_ROOT, say=lambda _s: None)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"update: {type(exc).__name__}: {str(exc)[:160]}")
    if not update.startswith("updated to"):
        try:
            selfheal.run_pass(_ROOT, emit, daily=True)
            osv.weekly(emit)
        except Later:
            return {**NOTHING, "changed": changed, "errors": errors, "update": update, "log": [*log, "stopped: memory is short"], "later": True}
        rows = doctor.run(quick=True)
    else:  # this process still holds the old code
        rows = [(r["name"], r["status"], r["detail"]) for r in self_update.doctor_rows(_ROOT)]
    fails = [[n, d[:200]] for n, s, d in rows if s == "FAIL"]
    log += [f"doctor {n}: {s}: {d}" for n, s, d in rows if s in ("FAIL", "WARN")]
    return {"changed": changed, "errors": errors, "update": update, "log": log,
            "health": {"fail": fails, "warn": sum(1 for r in rows if r[1] == "WARN")}}


def _log(lines: list[str]) -> None:
    f = plat.state_dir() / "selfheal-daily.log"
    try:
        old = f.read_text(encoding="utf-8").splitlines()[-400:] if f.is_file() else []
        stamp = dt.datetime.now().isoformat(timespec="seconds")
        plat.atomic_write(f, "\n".join([*old, *(f"{stamp} {ln}" for ln in lines)]) + "\n")
    except OSError:
        pass


def main(argv: list[str]) -> int:
    force, inside = "--force" in argv, "--inside" in argv
    print("{}", flush=True)  # it is a hook: an empty answer, at once
    now = dt.datetime.now(dt.timezone.utc)
    if not force and not inside:
        if not_a_session() or not due(now):
            return 0
        if why := index_run.obstacle(NEED_MB):
            postpone(now, why)
            return 0
        if cmd := in_scope():
            rc = plat.run(cmd, stdin_devnull=True).returncode
            if rc and not due(now):  # it began, so something ended it
                _write({**_read(), **NOTHING, "errors": [f"ended from outside (code {rc}); its limit is {LIMITS[1]}"], "reported": False})
            if not rc or not due(now):
                return 0  # else no scope could be made here: go on without one
    if not force:
        index_run.step_aside()
        for name, value in ONE_BY_ONE.items():
            os.environ.setdefault(name, value)
    with lock.hold() as mine:
        if not mine or not (force or due(now)):
            return 0
        before, at = _read(), now.isoformat(timespec="seconds")
        _write({**before, "at": at})  # before the work: a crash waits a day
        try:
            out = work()
        except Exception as exc:  # noqa: BLE001
            out = {**NOTHING, "errors": [f"daily run: {type(exc).__name__}: {str(exc)[:200]}"], "log": []}
        _log(out.pop("log") + out["errors"][-1:])
        since = {row[0]: row[2] for row in (before.get("health") or {}).get("fail") or [] if len(row) > 2}
        for row in out["health"]["fail"]:
            row.append(since.get(row[0], at))
        if before.get("reported") is False:
            out["update"] = out["update"] or before.get("update") or ""  # a release is named only once, and nobody has read it yet
        _write({"at": before.get("at") if out.pop("later", False) else at, "reported": False, **out})
    return 0


if __name__ == "__main__":
    import places  # noqa: PLC0415
    places.leave_project()
    raise SystemExit(main(sys.argv[1:]))
