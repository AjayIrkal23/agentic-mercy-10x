#!/usr/bin/env python3
"""memwatch.py: the memory guard (claude-memwatch.service). Standard library only. Design and runbook: docs/OOM-GUARD.md.

Every five seconds, and at once when the kernel reports pressure, it looks at the memory, decides the level (lib/memwatch_levels.py), acts at `crit`
(lib/memwatch_ladder.py, lib/memwatch_actions.py), notes what others killed (lib/memwatch_journal.py), and writes state/mem-pressure.json and
state/oomguard.events. Once a minute it starts scripts/restore_sessions.py when a session waits for it.

The loop looks, decides and sends signals. What waits for the disk or the desktop is done in a second thread (lib/memwatch_clerk.py), so a busy disk delays no look.

``--once`` looks once and ends. ``--dry-run`` stops nothing. A ``--proc-root`` other than /proc is a made-up tree: nothing is stopped, started or shown.
``--journal-cmd`` replays old journal lines. Windows: prints ``unsupported``, writes that into the state, exit 0.
"""
from __future__ import annotations

import argparse
import queue
import shlex
import shutil
import signal
import sys
import time
from pathlib import Path

_HOOKS = Path(__file__).resolve().parents[1]
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))

from lib import hook_telemetry, limit_resume  # noqa: E402
from lib import memwatch_state as mws  # noqa: E402
from lib import platform as plat  # noqa: E402
from lib.memwatch_actions import Actions, say  # noqa: E402
from lib.memwatch_journal import CMD_SYSTEM, CMD_USER, JournalReader, Kills, parse_journal_text  # noqa: E402
from lib.memwatch_levels import CONFIG_PATH, decide_level, load_config  # noqa: E402
from lib.memwatch_sample import psi_trigger, sample  # noqa: E402
from lib.memwatch_sessions import hit_by, ledger, open_sessions, stuck_scan  # noqa: E402

JOURNAL_CMD_TIMEOUT = 10.0


class Guard(Actions):
    """What one run carries from look to look."""

    def __init__(self, args, cfg: dict, **seams):
        super().__init__(args, cfg, **seams)
        self.state_path = Path(args.state) if args.state else mws.paths()["state"]
        prev = mws.read(path=self.state_path, stale_s=10 ** 9)
        self.level = prev.raw_level if prev.ts else "ok"
        self.level_ts = prev.ts or 0.0
        self.ok_since = (prev.ts or None) if self.level == "ok" else None
        # after a restart the timers of the ladder count only when they are fresh: old ones would skip the wait before the first kill
        fresh = bool(prev.ts) and time.time() - prev.ts <= float(cfg.get("state_stale_s", 30))
        self.kp = dict(prev.kill_policy) if fresh else {}
        self.ladder.shed_done = {u for u in prev.shed if isinstance(u, str)} if fresh and self.level == "crit" else set()
        self.stuck, self.next_stuck_scan = list(prev.stuck), 0.0
        self.queue, self.readers, self.kills = queue.Queue(), [], Kills()
        self.last_unit: dict = {}  # pid -> unit over the last two looks: a process the kernel killed is gone when the journal says so
        self.hit: dict = {}        # sid -> when a kill hit something of that session
        self.alive: dict = {}      # sid -> when its process was last there
        self.next_restore = 0.0
        self.entries = open_sessions(self.ledger_dir)
        self.iterations, self.stopping = 0, False

    # --- one look
    def pass_once(self, now: float) -> None:
        s = None
        try:
            s = sample(self.proc_root, int(self.cfg.get("top_n", 8)))
            if s is None:
                say("probe failed; keeping the previous level")
            else:
                self.look(s, now)
            self.clerk.do(self.read_sessions, only_newest="sessions")
            entries = self.entries
            if s is not None:
                self.kp, actions = self.ladder.step(now, self.level, s, s["procs"], entries, self.kp, self.fg_pid)
                if self.ladder.nobody_idle:
                    say("stage3: no idle session")
                self.act(actions, now)
            self.ingest(self.poll_journal(), now, entries)
            if now >= self.next_stuck_scan:
                self.next_stuck_scan = now + float((self.cfg.get("stuck") or {}).get("scan_s", 60))
                self.clerk.do(self.scan_stuck, entries, now, only_newest="stuck")
            self.note_dead_sessions(entries, now)
            self.clerk.do(self.bring_back, entries, now, only_newest="restore")
        except Exception as exc:  # noqa: BLE001 - one bad look never ends the guard
            say(f"pass: {type(exc).__name__}: {exc}")
        finally:
            self.iterations += 1
            self.write_state(now, s)

    def read_sessions(self) -> None:
        self.entries = open_sessions(self.ledger_dir)

    def scan_stuck(self, entries: list[dict], now: float) -> None:
        self.stuck = stuck_scan(entries, now, float((self.cfg.get("stuck") or {}).get("pending_bash_s", 1800)))

    def look(self, s: dict, now: float) -> None:
        before = {pid: p.get("unit") for pid, p in self.by_pid.items()}
        self.by_pid = {p["pid"]: p for p in s["procs"]}
        self.last_unit = {**before, **{pid: p.get("unit") for pid, p in self.by_pid.items()}}
        new = decide_level(s, self.level, self.level_ts, self.cfg, now)
        if new != self.level:
            self.event({"kind": "tier", "from": self.level, "to": new, "mem_available_mb": s["mem_available_mb"], "psi_some_avg10": s["psi_some_avg10"],
                        "swap_free_pct": s["swap_free_pct"], "ts": round(now, 3)})
            if new != "ok":
                used = 100 - (s["swap_free_pct"] if s["swap_free_pct"] is not None else 100)
                self.announce(new, f"memory {new}: {s['mem_available_mb'] / 1024:.1f} GB free, swap {used:.0f} % used",
                              "critical" if new == "crit" else "normal", now)
            self.level, self.level_ts = new, now
        self.ok_since = (self.ok_since or now) if self.level == "ok" else None

    def write_state(self, now: float, s: dict | None) -> None:
        st = mws.State(level=self.level, ts=round(now, 3), stuck=self.stuck, kill_policy=dict(self.kp),
                       shed=sorted(u for u in self.ladder.shed_done if isinstance(u, str)))
        if s is not None:
            st.mem_available_mb, st.swap_free_pct, st.psi_some_avg10, st.top = s["mem_available_mb"], s["swap_free_pct"], s["psi_some_avg10"], s["top"]
        self.clerk.do(self.save, st, only_newest="state")

    def save(self, st: mws.State) -> None:
        st.restore_pending = self.waiting()
        mws.write_atomic(st, path=self.state_path)

    # --- what others killed
    def poll_journal(self) -> list[dict]:
        cmd = getattr(self.args, "journal_cmd", None)
        if cmd:
            cp = plat.run(shlex.split(cmd), timeout=JOURNAL_CMD_TIMEOUT)
            if cp.returncode != 0:
                say(f"journal-cmd rc={cp.returncode}")
                return []
            return parse_journal_text(cp.stdout or "")
        out: list = []
        try:
            while True:
                out.append(self.queue.get_nowait())
        except queue.Empty:
            pass
        except Exception as exc:  # noqa: BLE001 - a broken queue must not stop the guard
            say(f"journal queue: {type(exc).__name__}")
        return out

    def ingest(self, events: list[dict], now: float, entries: list[dict]) -> None:
        for row in self.kills.rows(events, now, self.last_unit):
            self.event(row)
            self.clerk.do(lambda row=row: hook_telemetry.record("memwatch", "kill", **{k: v for k, v in row.items() if k != "ts"}))
            self.announce("kill", f"{row.get('source')} killed {row.get('victim') or row.get('unit') or 'a process'}", "critical", now)
            hit = hit_by(row, entries, self.by_pid)
            if hit:
                self.hit[hit["sid"]] = now

    # --- sessions that have to come back
    def note_dead_sessions(self, entries: list[dict], now: float) -> None:
        """A kill inside a session often leaves the session itself alive. When its own process went with it, the session has to come back. One
        that was gone before does not: nobody knows whether he ended it himself."""
        for e in entries:
            sid = e["sid"]
            if e["pid"] in self.by_pid:
                self.alive[sid] = now
            elif now - self.hit.get(sid, 0) < 60 and now - self.alive.get(sid, 0) < 120 and e.get("kind") != "print" and self.can_restore():
                self.clerk.do(self.mark_dead, sid)
                del self.hit[sid]

    def bring_back(self, entries: list[dict], now: float) -> bool:
        """Once a minute, while memory is fine: starts scripts/restore_sessions.py when a session waits for it, one that the memory cost or one
        whose usage limit has reset. Whether and when it opens one is decided there."""
        rcfg = self.cfg.get("restore") or {}
        if self.dry or now < self.next_restore or self.ok_since is None or now - self.ok_since < float(rcfg.get("ok_hold_s", 60)):
            return False
        self.next_restore = now + float(rcfg.get("every_s", 60))
        here = {e["sid"] for e in entries if ledger.is_live(e)}
        limits = {s["sid"]: limit_resume.look(s, here, now) for s in limit_resume.stops(plat.state_dir())}
        stopped = any(limits.get(f.stem) != "waits" for f in self.ledger_dir.glob("*.stopped"))
        if not self.can_restore() or not (stopped or "due" in limits.values()):
            return False
        self.spawn([plat.python_exe(), str(self.root / "scripts" / "restore_sessions.py"), *([] if stopped else ["--resume-after-limit"])])
        return True


# --------------------------------------------------------------------------- the service
def run_loop(guard: Guard, *, max_iterations: int | None = None, clock=time.time, sleep=time.sleep) -> int:
    if guard.live and not getattr(guard.args, "journal_cmd", None) and shutil.which("journalctl"):
        guard.readers = [JournalReader(CMD_SYSTEM, guard.queue), JournalReader(CMD_USER, guard.queue)]
    for r in guard.readers:
        r.start()
    if max_iterations is None:
        guard.clerk.start()
    trigger = psi_trigger(guard.proc_root) if guard.live and max_iterations is None else None
    interval, slow_said = float(guard.cfg.get("interval_s", 5)), 0.0
    try:
        while not guard.stopping:
            t0 = clock()
            guard.pass_once(t0)
            took = clock() - t0
            if took > 2 and t0 - slow_said > 60:
                slow_said = t0
                say(f"slow pass: {took:.1f} s")
            if max_iterations is not None and guard.iterations >= max_iterations:
                break
            try:
                trigger[1].poll(int(interval * 1000)) if trigger else sleep(interval)
            except OSError:
                sleep(interval)
    finally:
        for r in guard.readers:
            r.stop()
        guard.clerk.close(2.0)
    return 0


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="The memory guard for Claude Code sessions (docs/OOM-GUARD.md)")
    ap.add_argument("--once", action="store_true", help="one look, then exit")
    ap.add_argument("--dry-run", action="store_true", help="write down what it would do, stop nothing")
    ap.add_argument("--proc-root", default="/proc")
    ap.add_argument("--config", default=str(CONFIG_PATH))
    ap.add_argument("--journal-cmd", help="read journal lines (JSON) from this command once per look")
    ap.add_argument("--events")
    ap.add_argument("--state")
    ap.add_argument("--interval", type=float)
    return ap


def main(argv=None, **seams) -> int:
    args = _parser().parse_args(argv)
    try:
        probe = None if plat.IS_WINDOWS else plat.mem_probe(args.proc_root)
        if probe is None:
            mws.write_atomic(mws.State(unsupported=True, ts=round(time.time(), 3)), path=Path(args.state) if args.state else None)
            print("unsupported")
            return 0
        cfg = load_config(args.config, total_mb=probe.get("mem_total_mb"), local_path=seams.get("local_cfg"))
        cfg["interval_s"] = args.interval or cfg["interval_s"]
        guard = Guard(args, cfg, **seams)
        if args.once:
            guard.pass_once(time.time())
            return 0

        def stop(*_):
            guard.stopping = True
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, stop)
        return run_loop(guard)
    except Exception as exc:  # noqa: BLE001
        say(f"fatal: {type(exc).__name__}: {exc}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
