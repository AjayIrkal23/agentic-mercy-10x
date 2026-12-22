"""memwatch_ladder.py: what the memory guard does at `crit`, one step after the other. It only decides; lib/memwatch_actions.py acts.

  stage 1   stop our own index builders, at once
  stage 2   stop the largest process that may go (lib/memwatch_victims.py), one every ``victim_interval_s``; from ``stage_holdoff_s`` on, or at once
            when almost nothing is left
  stage 3   nothing left to stop: the session that has been idle for longest. It comes back later
"""
from __future__ import annotations

from lib import oomguard_config as ogc
from lib.memwatch_levels import level_of
from lib.memwatch_sample import typed_at
from lib.memwatch_sessions import idle_session
from lib.memwatch_victims import Victims


class Ladder(Victims):
    def __init__(self, cfg: dict, proc_root="/proc", local_cfg=None):
        super().__init__(cfg["kill_policy"], proc_root, local_cfg)
        self.cfg = cfg
        own = ogc.load(local_cfg).get("kill_policy")  # only what the local file really says goes over the shipped policy
        own = {k: v for k, v in ogc.kill_policy(local_cfg).items() if k in own} if isinstance(own, dict) else {}
        self.kp = {**cfg["kill_policy"], **own}
        self.shed_mode = ogc.shed_mode(local_cfg)
        self.shed_done: set = set()
        self.killed: dict = {}
        self.stopped_sids: set = set()
        self.nobody_idle = False

    def _is_idle_candidate(self, e: dict, by_pid: dict) -> bool:
        return e.get("sid") not in self.stopped_sids and e.get("pid") in by_pid and self.is_claude(by_pid[e["pid"]])

    def _shed(self, procs: list[dict], by_pid: dict) -> list:
        actions = []
        for p in procs if self.shed_mode != "none" else ():
            unit = str(p.get("unit") or "")
            if unit.startswith("claude-index-") and unit not in self.shed_done:
                self.shed_done.add(unit)
                actions.append(("shed", unit))
            elif self.shed_mode == "known-heavy" and ("pid", p["pid"]) not in self.shed_done and self.heavy_helper(p, by_pid):
                self.shed_done.add(("pid", p["pid"]))
                actions.append(("kill", p, 1))
        return actions

    def step(self, now: float, level: str, s: dict, procs: list[dict], entries: list[dict], prev_kp: dict, fg_pid=None) -> tuple[dict, list]:
        """The timers for the next look, and what to do now. ``fg_pid``: the pane he looks at, or who can tell; only stage 3 asks."""
        self._argv, self.nobody_idle = {}, False
        prev_kp = prev_kp if isinstance(prev_kp, dict) else {}
        kp = {"stage": 0, "crit_since": None, "stage2_since": None, "last_kill_ts": prev_kp.get("last_kill_ts")}
        if level != "crit":
            self.shed_done.clear()
            self.stopped_sids.clear()
            return kp, []
        kp["crit_since"] = prev_kp.get("crit_since") or now
        if not self.kp.get("enabled", True):
            return kp, []
        by_pid = {p["pid"]: p for p in procs}
        kp["stage"], actions = 1, self._shed(procs, by_pid)
        # The level stays `crit` for a while after the memory is back. From here on only the sample counts.
        if level_of(s, self.cfg) != "crit":
            return kp, actions
        emergency = s["mem_available_mb"] < float(self.kp.get("emergency_mb", 1500))
        if not (emergency or now - kp["crit_since"] >= float(self.kp.get("stage_holdoff_s", 20))):
            return kp, actions
        kp["stage"], kp["stage2_since"] = 2, prev_kp.get("stage2_since") or now
        self.killed = {pid: t for pid, t in self.killed.items() if now - t < 60}
        found = self.candidates(procs, by_pid, float(self.kp.get("victim_min_mb", 100)), self.killed)
        ready = now - float(kp["last_kill_ts"] or 0) >= float(self.kp.get("victim_interval_s", 10))
        if found and ready:
            self.killed[found[0]["pid"]] = kp["last_kill_ts"] = now
            return kp, [*actions, ("kill", found[0], 2)]
        if now - kp["stage2_since"] >= float(self.kp.get("stage3_after_s", 40)) or (emergency and not found):
            kp["stage"] = 3
            if ready:
                idle_min, fg_pid = float(self.kp.get("idle_min", 10)), fg_pid() if callable(fg_pid) else fg_pid
                pick = idle_session([e for e in entries if self._is_idle_candidate(e, by_pid)], now, idle_min, by_pid, fg_pid,
                                    lambda pid: self.runs_command(pid, by_pid) or now - typed_at(pid, self.proc_root) < idle_min * 60)
                self.nobody_idle = pick is None
                if pick:
                    self.stopped_sids.add(pick["sid"])
                    kp["last_kill_ts"] = now
                    actions.append(("stop-session", pick))
        return kp, actions
