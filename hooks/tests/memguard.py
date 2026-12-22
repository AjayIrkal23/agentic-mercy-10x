"""A made-up machine for the tests of the memory guard (test_memwatch_*.py): rows of processes, their command lines, a guard on a fixture tree."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import memwatch_levels as levels  # noqa: E402
from lib import platform as plat  # noqa: E402
from lib.memwatch_ladder import Ladder  # noqa: E402

FIX = HOOKS / "tests" / "fixtures"
_spec = importlib.util.spec_from_file_location("memwatch", HOOKS / "tools" / "memwatch.py")
mw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mw)
NOWHERE = Path("/nonexistent/oomguard.local.json")
CFG = levels.load_config(total_mb=30669, local_path=NOWHERE)  # a PC with 32 GB: warn below 4600 MB, crit below 2453, emergency below 1226
NOW = 1_800_000_000.0
LOW = {"mem_available_mb": 300, "psi_some_avg10": 30.0, "swap_free_pct": 0.0}


def p(pid, name, ppid=1, rss=900, unit=None, uid=1000, cmd=None) -> dict:
    return {"pid": pid, "name": name, "ppid": ppid, "rss_mb": rss, "unit": unit, "uid": uid, "cmd": name if cmd is None else cmd}


SESSION = [p(1, "systemd", 0, 12), p(50, "tmux: server", 1, 20, cmd="tmux new -d npm run dev"), p(100, "claude", 50, 900, "claude-100.scope")]


def ladder(procs, cwds=None, local=NOWHERE, cfg=CFG) -> Ladder:
    lad = Ladder(cfg, "/nonexistent", local)
    lad.uid = 1000
    cmds = {q["pid"]: q["cmd"] for q in procs}
    lad.argv = lambda pid: [c for c in ([cmds.get(pid, "")] if "(" in cmds.get(pid, "") else cmds.get(pid, "").split(" ")) if c]
    lad.cwd = lambda pid: (cwds or {}).get(pid, "")
    return lad


def table(procs) -> dict:
    return {q["pid"]: q for q in procs}


def kills(lad, procs, seconds=60, s=LOW, entries=()) -> list[int]:
    """What a guard stops that looks every five seconds while the memory stays like this. A stopped process is gone."""
    kp, out, procs = {}, [], list(procs)
    for t in range(0, seconds, 5):
        kp, actions = lad.step(1e6 + t, "crit", s, procs, list(entries), kp)
        for a in actions:
            if a[0] == "kill":
                out.append(a[1]["pid"])
                procs = [q for q in procs if q["pid"] != a[1]["pid"]]
    return out


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR", raising=False)
    monkeypatch.setattr(plat, "IS_WINDOWS", False)  # the made-up trees work on every system
    monkeypatch.setattr("lib.memwatch_actions.shutil.which", lambda name: f"/usr/bin/{name}")
    (tmp_path / "state" / "live-sessions").mkdir(parents=True)
    (tmp_path / "root" / "scripts").mkdir(parents=True)
    (tmp_path / "root" / "scripts" / "restore_sessions.py").write_text("", encoding="utf-8")
    return tmp_path


def local(env, **settings) -> Path:
    (env / "cfg").mkdir(exist_ok=True)
    f = env / "cfg" / "oomguard.local.json"
    f.write_text(json.dumps(settings), encoding="utf-8")
    return f


def guard(env, tree="proc-ok", *args, **seams):
    a = mw._parser().parse_args(["--once", "--proc-root", str(FIX / tree), "--state", str(env / "s.json"), "--events", str(env / "e.jsonl"), *args])
    return mw.Guard(a, json.loads(json.dumps(CFG)), **{"root": env / "root", **seams})


def events(env) -> list[dict]:
    f = env / "e.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def once(env, tree, *args, **seams) -> tuple[dict, list[dict]]:
    """One look of the real program at a tree: the state file and all events so far."""
    assert mw.main(["--once", "--proc-root", str(FIX / tree), "--state", str(env / "s.json"), "--events", str(env / "e.jsonl"), *args], **{"root": env / "root", **seams}) == 0
    return json.loads((env / "s.json").read_text(encoding="utf-8")), events(env)


def session(env, sid, pid, quiet_s=0.0, now=None, **over) -> dict:
    """An open session that wrote its last row `quiet_s` seconds ago."""
    import os
    import time
    now = time.time() if now is None else now
    t = env / f"{sid}.jsonl"
    t.write_text("{}\n", encoding="utf-8")
    os.utime(t, (now - quiet_s, now - quiet_s))
    e = {"sid": sid, "pid": pid, "cwd": f"/w/{sid}", "transcript": str(t), "scope": f"claude-{pid}.scope", "kind": "terminal", "started": now - 90000, "seen": now,
         "ended": None, "restores": [], "boot_id": plat.boot_id(), **over}
    (env / "state" / "live-sessions" / f"{sid}.json").write_text(json.dumps(e), encoding="utf-8")
    return e
