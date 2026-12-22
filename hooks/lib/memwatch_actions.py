"""memwatch_actions.py: the hands of the memory guard: it stops what the ladder chose, writes that down in state/oomguard.events, and says it on the desktop.

A signal goes out at once. What can wait for the disk or the desktop is done by the clerk (lib/memwatch_clerk.py).

The seams (run, kill, spawn, notify, root, local_cfg, ledger_dir) keep tests off the live machine. On a made-up process tree nothing is stopped.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path

from lib import memwatch_state as mws
from lib import oomguard_config as ogc
from lib import platform as plat
from lib.memwatch_clerk import Clerk
from lib.memwatch_ladder import Ladder
from lib.memwatch_levels import in_quiet_hours
from lib.memwatch_sessions import ledger, open_sessions

ROOT = Path(__file__).resolve().parents[2]
OWN_SCOPE_RE = re.compile(r"^claude(-safe)?-[^/]*\.scope$")  # made by bin/claude for one session. Any other scope can hold other windows


def say(text: str) -> None:
    """To the journal: stderr of the service."""
    try:
        print(f"memwatch: {text}", file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001
        pass


class Actions:
    def __init__(self, args, cfg: dict, *, run=None, kill=None, spawn=None, notify=None, root=None, local_cfg=None, ledger_dir=None):
        self.args, self.cfg, self.local_cfg = args, cfg, local_cfg
        self.proc_root = str(args.proc_root)
        self.live, self.dry, self.once = os.path.realpath(self.proc_root) == "/proc", bool(args.dry_run), bool(args.once)
        self.events_path = Path(args.events) if args.events else mws.paths()["events"]
        self.ledger_dir = Path(ledger_dir or mws.paths()["ledger_dir"])
        self.root = Path(root or ROOT)
        self.run = run or (plat.run if self.live else lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
        self.kill = kill or (os.kill if self.live else lambda pid, sig: None)
        self.spawn = spawn or (plat.spawn_detached if self.live else lambda cmd: None)
        history = bool(getattr(args, "journal_cmd", None))  # replayed journal lines are no news
        self.notify = notify or (plat.notify if self.live and not history and not self.dry else lambda *a, **k: False)
        self.ladder = Ladder(cfg, self.proc_root, local_cfg)
        self.clerk = Clerk(say)
        self.kp: dict = {}
        self.by_pid: dict = {}

    # --- saying it
    def event(self, ev: dict) -> None:
        self.clerk.do(lambda: mws.append_event(ev, path=self.events_path))

    def announce(self, kind: str, text: str, urgency: str, now: float) -> None:
        self.clerk.do(self._show, kind, text, urgency, now, notice=True)

    def _show(self, kind: str, text: str, urgency: str, now: float) -> None:
        say(text)
        if kind == "warn" and in_quiet_hours(now, (self.cfg.get("notify") or {}).get("quiet_hours") or ""):
            return
        try:
            self.notify(f"Claude memory {kind}", text, urgency)
        except Exception as exc:  # noqa: BLE001
            say(f"notify: {exc}")

    # --- sessions that have to come back
    def can_restore(self) -> bool:
        return bool(ogc.restore_enabled(self.local_cfg) and (self.root / "scripts" / "restore_sessions.py").is_file() and shutil.which("tmux"))

    def mark_file(self, sid: str) -> Path:
        return self.ledger_dir / ledger.mark_file(sid).name

    def mark(self, sid: str, why: str) -> None:
        """This session has to come back: scripts/restore_sessions.py looks for the mark, and the session's next start removes it."""
        self.mark_file(sid).write_text(why, encoding="utf-8")

    def mark_dead(self, sid: str) -> None:
        if any(e["sid"] == sid for e in open_sessions(self.ledger_dir)):  # read again: he may have ended it himself since the last look
            self.mark(sid, "killed")

    def waiting(self) -> bool:
        return any(self.ledger_dir.glob("*.stopped"))

    # --- doing it
    def act(self, actions: list, now: float) -> None:
        for what, *rest in actions:
            try:
                {"shed": self._shed, "kill": self._kill, "stop-session": self._stop_session}[what](*rest, now)
            except Exception as exc:  # noqa: BLE001
                say(f"act {what}: {type(exc).__name__}: {exc}")

    def _shed(self, unit: str, now: float) -> None:
        """One of our own index builders. Its processes hear it now; systemd ends what is left of the scope."""
        for p in self.by_pid.values() if not self.dry else ():
            if p.get("unit") == unit:
                try:
                    self.kill(p["pid"], signal.SIGTERM)
                except OSError:
                    pass  # gone already
        self.clerk.do(self._end_scope, unit, now)

    def _end_scope(self, unit: str, now: float) -> None:
        ok = self.dry or getattr(self.run(["systemctl", "--user", "--no-block", "stop", unit], timeout=10), "returncode", 1) == 0
        self.event({"kind": "shed", "unit": unit, "dry_run": self.dry, "ok": ok, "ts": round(now, 3)})

    def _kill(self, p: dict, stage: int, now: float) -> None:
        cwd = self.ladder.cwd(p["pid"])  # read before the kill: the title no longer names the project
        ok = self.dry or self._signal(p["pid"], 3.0)
        self.event({"kind": "kill", "victim": p["name"], "pid": p["pid"], "rss_mb": p["rss_mb"], "unit": p.get("unit"), "source": "memwatch", "stage": stage,
                    "cmd": self.ladder.cmd(p["pid"])[:100], "cwd": cwd, "signal": "SIGTERM", "dry_run": self.dry, "ok": ok, "ts": round(now, 3)})
        text = f"{p['name']} ({p['rss_mb']} MB)"
        if ok and self.dry:
            say(f"OOM guard stage {stage}: DRY-RUN would kill {text}")
        elif ok:
            self.announce("kill", f"OOM guard stage {stage}: killed {text}", "critical", now)
        elif stage == 2:  # refused: the next one may go at once
            self.ladder.killed.pop(p["pid"], None)
            self.kp["last_kill_ts"] = None

    def _stop_session(self, e: dict, now: float) -> None:
        sid, pid, p = e["sid"], e["pid"], self.by_pid.get(e["pid"], {})
        scope, name, back = e.get("scope") or p.get("unit"), Path(str(e.get("cwd") or "?")).name, self.can_restore()
        own = bool(scope and OWN_SCOPE_RE.match(scope))
        if self.dry:
            say(f"OOM guard stage 3: DRY-RUN would stop the idle session in {name} ({sid[:8]})")
        elif back:  # before the signal: its SessionEnd hook would remove the entry, and nobody would bring it back
            self.mark(sid, "idle")
        ok = self.dry or self._signal(pid, 3.0)
        self.event({"kind": "kill", "victim": p.get("name", "claude"), "sid": sid, "pid": pid, "rss_mb": p.get("rss_mb"), "unit": scope, "source": "memwatch",
                    "stage": 3, "cmd": self.ladder.cmd(pid)[:100], "signal": "SIGTERM", "dry_run": self.dry, "ok": ok, "scope_stopped": own, "ts": round(now, 3)})
        if self.dry:
            return
        if not ok:
            self.mark_file(sid).unlink(missing_ok=True)
            return
        if own and not self.once and self.live:
            threading.Timer(5.0, lambda: self.run(["systemctl", "--user", "stop", scope], timeout=10)).start()
        self.announce("kill", f"OOM guard stage 3: stopped the idle session in {name}. " + (
            "It comes back when memory is free" if back else f"Bring it back with: claude --resume {sid}"), "critical", now)

    def _signal(self, pid: int, grace: float) -> bool:
        """SIGTERM now, SIGKILL after ``grace`` seconds (the service only). True when the first was delivered."""
        try:
            self.kill(pid, signal.SIGTERM)
        except OSError as exc:
            say(f"SIGTERM {pid}: {exc}")
            return False
        if self.once or not self.live:
            return True

        def later():
            if plat.pid_alive(pid):
                try:
                    self.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
                except OSError:
                    pass
        threading.Timer(grace, later).start()
        return True

    def fg_pid(self) -> int | None:
        """The shell in the tmux pane he looks at (the service only). A tmux session that nobody has open has none."""
        if self.once or not self.live or not shutil.which("tmux"):
            return None
        out = (getattr(self.run(["tmux", "display-message", "-p", "#{?session_attached,#{pane_pid},}"], timeout=2), "stdout", "") or "").strip()
        return int(out) if out.isdigit() else None
