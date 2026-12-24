"""memwatch_journal.py: what others killed for lack of memory: the kernel, systemd-oomd, the user's systemd. Read from the journal.

One kill is told several times: by the kernel, by systemd for the unit and again for each slice around it, and as "Stopped ... scope" when the unit
ends with it. `Kills` makes one row of a kill; a scope that ends later because of it is a second one.
"""
from __future__ import annotations

import json
import queue
import re
import subprocess
import sys
import threading

# "Out of memory: Killed process" (the whole machine) and "Memory cgroup out of memory: Killed process" (a scope at its own limit)
_KERNEL = re.compile(r"[Oo]ut of memory: Killed process (\d+) \((.+)\) total-vm:\d+kB, anon-rss:(\d+)kB")
_WHERE = re.compile(r"^oom-kill:.{0,2000}?\btask_memcg=([^,\s]+),.{0,300}?\bpid=(\d+)")  # the line before it says in which scope
_OOMD = re.compile(r"Killed (/\S+) due to memory (pressure|used)")
_UNIT = re.compile(r"^(\S+?): (?:The kernel OOM killer killed some processes in this unit|A process of this unit has been killed by the OOM killer)")
_STOPPED = re.compile(r"^Stopped (\S+\.scope)\.?")
CMD_SYSTEM = ["journalctl", "-f", "-n0", "-o", "json", "_TRANSPORT=kernel", "+", "_SYSTEMD_UNIT=systemd-oomd.service"]
CMD_USER = ["journalctl", "--user", "-f", "-n0", "-o", "json", "-g", "OOM killer|oom-kill|Stopped .*\\.scope"]
_AFTER = "scope stopped after kill"


def parse_journal_line(obj) -> dict | None:
    if not isinstance(obj, dict):
        return None
    msg, ident = str(obj.get("MESSAGE") or ""), obj.get("SYSLOG_IDENTIFIER")
    if obj.get("_TRANSPORT") == "kernel" or ident == "kernel":
        where = _WHERE.match(msg)
        if where:
            return {"kind": "where", "pid": int(where[2]), "unit": where[1].rstrip("/").rsplit("/", 1)[-1]}
        m = _KERNEL.search(msg)
        return {"kind": "kill", "source": "kernel", "pid": int(m[1]), "victim": m[2], "rss_mb": int(m[3]) // 1024, "unit": None} if m else None
    if ident == "systemd-oomd":
        m = _OOMD.search(msg)
        return {"kind": "kill", "source": "oomd", "unit": m[1].rstrip("/").rsplit("/", 1)[-1], "victim": None, "pid": None, "rss_mb": None,
                "reason": m[2]} if m else None
    if ident == "systemd":
        m = _UNIT.match(msg)
        if m:
            return {"kind": "kill", "source": "user-manager", "unit": obj.get("USER_UNIT") or m[1], "victim": None, "pid": None, "rss_mb": None}
        m = _STOPPED.match(msg)
        if m:
            return {"kind": "stopped", "unit": obj.get("USER_UNIT") or m[1]}
    return None


def parse_journal_text(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        try:
            ev = parse_journal_line(json.loads(line))
        except ValueError:
            continue
        if ev:
            out.append(ev)
    return out


class JournalReader(threading.Thread):
    """Follows one ``journalctl -f`` and queues what it finds. When that ends it starts again, after 5 to 60 seconds."""

    def __init__(self, cmd: list[str], out: queue.Queue):
        super().__init__(daemon=True, name="memwatch-" + ("user" if "--user" in cmd else "system"))
        self.cmd, self.out, self._ended, self._proc = cmd, out, threading.Event(), None

    def run(self) -> None:
        backoff = 5.0
        while not self._ended.is_set():
            try:
                self._proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
                for line in self._proc.stdout:
                    for ev in parse_journal_text(line):
                        self.out.put(ev)
                    backoff = 5.0
            except Exception as exc:  # noqa: BLE001
                print(f"memwatch: reader {self.name}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            if self._ended.wait(backoff):
                break
            backoff = min(60.0, backoff * 2)

    def stop(self) -> None:
        self._ended.set()
        try:
            if self._proc is not None:
                self._proc.terminate()
        except Exception:  # noqa: BLE001
            pass


class Kills:
    """Turns what the journal says into one row per kill."""

    def __init__(self):
        self.recent: list = []
        self.seen: dict = {}
        self.where: dict = {}  # pid -> scope, from the line of the kernel before the kill

    def _again(self, source, what, now: float) -> bool:
        again = (source, what) in self.seen
        self.seen.setdefault((source, what), now)
        return again

    def _behind(self, unit) -> dict | None:
        """The kill that a "Stopped" line belongs to, by its unit. Each kill is used once."""
        return next((k for k in reversed(self.recent) if not k["_used"] and k.get("unit") == unit), None)

    def _told_before(self, source, unit) -> bool:
        """A kill in this unit that this source has not told yet: the kernel and systemd tell one kill each in their own words."""
        for kill in self.recent:
            if unit and kill.get("unit") == unit and source not in kill["_told"] and kill.get("note") != _AFTER:
                kill["_told"].add(source)
                return True
        return False

    def rows(self, events: list[dict], now: float, last_unit: dict) -> list[dict]:
        """``last_unit``: the unit of each process at the last look; a process the kernel killed is gone by now."""
        self.recent = [k for k in self.recent if now - k["ts"] < 60]
        self.seen = {k: t for k, t in self.seen.items() if now - t < 5}
        out = []
        for ev in events:
            if ev.get("kind") == "where":
                self.where = {**dict([*self.where.items()][-50:]), ev["pid"]: ev["unit"]}
                continue
            unit = ev.get("unit") or self.where.get(ev.get("pid")) or last_unit.get(ev.get("pid"))
            if str(unit or "").startswith(("claude-test-", "claude-check-")):
                continue  # a test of this package fills it on purpose; a check of the finish check reached its own limit, and that check says so itself
            if ev.get("source") == "user-manager" and str(unit).endswith(".slice"):
                continue  # a slice holds no process of its own: systemd repeats for it what it said about a unit inside, also about a contained check
            ev = {**ev, "unit": unit}
            if ev.get("kind") == "stopped":
                kill = self._behind(unit)
                if kill is None:
                    continue
                kill["_used"] = True
                if self._again("user-manager", unit, now):
                    continue
                ev = {**{k: v for k, v in kill.items() if not k.startswith("_")}, "source": "user-manager", "unit": unit, "note": _AFTER}
            elif ev.get("kind") != "kill" or self._told_before(ev.get("source"), unit) | self._again(ev.get("source"), ev.get("pid") or unit, now):
                continue  # `|`: both have to note it, a second unit line marks the second kill although it repeats the first
            row = {**ev, "ts": round(now, 3)}
            out.append(row)
            # a row made from a "Stopped" line never explains another one
            self.recent.append({**row, "_told": {row.get("source")}, "_used": row.get("note") == _AFTER})
        return out
