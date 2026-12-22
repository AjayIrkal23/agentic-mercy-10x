"""memwatch_victims.py: which processes the memory guard may stop when the machine runs out of memory.

It may stop tabs of a browser, and test and build processes without a living session or a dev server above them. It never stops Claude Code and what runs
below it, databases, servers, terminals or the desktop. hooks/memwatch.config.json and oomguard.local.json change the lists.
"""
from __future__ import annotations

import os
import re

from lib import oomguard_config as ogc
from lib.memwatch_sample import argv_of, chain, cwd_of, in_project, program_of, size_of

VICTIM_COMMS = ["Isolated Web Co", "Web Content", "WebExtensions", "WebKitWebProcess", "WebKitNetworkProcess"]
BROWSER_PARENTS = ["firefox", "firefox-bin", "chrome", "chromium", "chromium-browser", "brave", "msedge"]
PROTECTED = ["claude", "tmux", "tmux: server", "gnome-shell", "mutter", "Xwayland", "pipewire", "wireplumber", "ptyxis", "ptyxis-agent", "gnome-terminal-",
             "kitty", "alacritty", "sshd", "systemd", "(sd-pam)", "dbus-daemon", "dbus-broker", "ollama"]
_TAB = re.compile(r"--type=renderer\b|(?:^|\s)-contentproc\b")  # a browser shows a dead tab; its other helpers carry every window
# Compared with the program and its script, never with the other arguments.
BUILD_RE = r"(^|/)(tsserver|tsc|vitest|jest|esbuild|webpack|cargo|rustc|gradle|gopls)(\.m?js|\.cjs)?(\s|$)"
# Test and build workers replace their command line by a title: `node (vitest 1)`. On 2026-12-22 four of them, without a
# parent, held 15 GB while BUILD_RE saw only an 11 MB esbuild. Before the title is set, the path of the worker file shows.
_WORKER_TITLE = re.compile(r"^(?:node|bun|deno) \((?:vitest|jest|mocha|ava|tap|playwright|tsc|esbuild|webpack|rollup)(?: \d+)?(?:\)|$)")
_WORKER_PATH = re.compile(r"/(?:vitest/dist|tinypool/dist|jest-worker|jest-runner)/")
# Something he runs and looks at. It and everything below it stays, also the compiler it started.
_DEV_SERVER = re.compile(
    r"(?:^|[\s/])(?:nodemon|webpack-dev-server|metro|ts-node-dev|live-server|storybook)(?:\.\w+)?(?:\s|$)"
    r"|(?:^|[\s/])(?:next|nuxt|nuxi|astro|expo|ng|webpack|rspack|rsbuild|turbo|gatsby|remix|wrangler|vue-cli-service|react-scripts)"
    r"(?:\.\w+)?\s+(?:dev|develop|serve|start|watch)\b"
    r"|(?:^|[\s/])(?:npm|pnpm|yarn|bun)(?:-cli\.js)?\s(?:[^|;&]*\s)?(?:dev|start|serve|preview|watch)(?::\S+)?(?:\s|$)"
    r"|(?:^|[\s/])vite(?:\.js)?(?:\s+(?!build\b)|$)"
    r"|(?:^|[\s/])tsx(?:\.\w+)?\s+watch\b|\s--watch(?:\s|$)|(?:^|/)tsc\s(?:.*\s)?-w(?:\s|$)")
# The installed program has its version as its name (`2.1.312`); the npm one runs as node or bun. Their command line decides.
CLAUDE_CMD_RE = (r"(^|/)claude(\s|$)|/claude/versions/\d|\bclaude bg-pty-host\b|--bg-pty-host\b"
                 r"|@anthropic-ai/claude-code/|(^|/)claude-code/cli\.js\b")
_VERSION_NAME = re.compile(r"^\d+\.\d+(\.\d+)?$")


def _pattern(text, default: str) -> re.Pattern:
    try:
        return re.compile(text or default)
    except re.error:
        return re.compile(default)


class Victims:
    def __init__(self, kill_policy: dict, proc_root="/proc", local_cfg=None):
        self.proc_root = proc_root
        # a made-up tree has made-up owners; on the real one only processes of this account count
        self.uid = os.getuid() if hasattr(os, "getuid") and os.path.realpath(str(proc_root)) == "/proc" else None
        extra = set(ogc.protected_extra(local_cfg))
        self.protected = set(kill_policy.get("protected") or PROTECTED) | extra
        self.victims_extra = set(ogc.victims_extra(local_cfg)) - extra
        self.victims = set(kill_policy.get("victims") or VICTIM_COMMS)
        self.parents = set(kill_policy.get("browser_parents") or BROWSER_PARENTS)
        self.victim_re = _pattern(kill_policy.get("victim_cmd_re"), BUILD_RE)
        self.claude_re = _pattern(kill_policy.get("claude_cmd_re"), CLAUDE_CMD_RE)
        self._argv: dict = {}  # for one look at the machine

    def argv(self, pid: int) -> list[str]:
        if pid not in self._argv:
            self._argv[pid] = argv_of(pid, self.proc_root)
        return self._argv[pid]

    def cmd(self, pid: int) -> str:
        return " ".join(self.argv(pid))

    def cwd(self, pid: int) -> str:
        return cwd_of(pid, self.proc_root)

    def is_claude(self, p: dict) -> bool:
        name = p.get("name") or ""
        if name == "claude":
            return True
        # node 24 names the main thread of an npm Claude "MainThread"
        return bool((_VERSION_NAME.match(name) or name in ("node", "bun", "MainThread")) and self.claude_re.search(self.cmd(p["pid"])))

    def runs_command(self, pid: int, by_pid: dict) -> bool:
        """A shell command of this session runs, in front or in the background. Our own monitor, which listens to this guard, does not count."""
        return any(p.get("ppid") == pid and "/shell-snapshots/" in self.cmd(p["pid"]) and "oomguard.events" not in self.cmd(p["pid"])
                   for p in by_pid.values())

    def is_worker(self, p: dict) -> bool:
        """A test or build process: by its program, or by the title it gave itself together with its working folder."""
        program = program_of(self.argv(p["pid"]))
        if self.victim_re.search(program) or _WORKER_PATH.search(program):
            return True
        return bool(_WORKER_TITLE.match(self.cmd(p["pid"])) or _WORKER_TITLE.match(p.get("name") or "")) and in_project(self.cwd(p["pid"]))

    def in_claude_tree(self, p: dict, by_pid: dict) -> bool:
        above = [by_pid[a] for a in chain(p.get("ppid"), by_pid)]
        if any(self.is_claude(a) for a in above):
            return True
        if not str(p.get("unit") or "").startswith("claude-"):
            return False
        # In a session's scope without a session above it: the parent died. A worker left alone like that belongs to nobody;
        # what was detached on purpose has something else at the top (`timeout ...`, an index builder) and stays.
        line = [p, *above]
        top = next((a for a, b in zip(line, [*line[1:], None]) if b is None or b["pid"] == 1 or b["name"].startswith("systemd")), p)
        return not self.is_worker(top)

    def under_dev_server(self, p: dict, by_pid: dict) -> bool:
        for pid in chain(p["pid"], by_pid):
            if by_pid[pid]["name"] in self.protected:
                return False  # a terminal or tmux: its command line says nothing about this process
            if _DEV_SERVER.search(self.cmd(pid)):
                return True
        return False

    def classify(self, p: dict, by_pid: dict) -> str:
        """`victim`, `protected`, or `other`: nothing says that it may go, so it stays."""
        name = p["name"]
        if name in self.protected or name.startswith("systemd") or self.is_claude(p) or self.in_claude_tree(p, by_pid):
            return "protected"
        if name in self.victims_extra:
            return "victim"
        if name in self.parents:
            return "victim" if _TAB.search(self.cmd(p["pid"])) else "protected"
        if name in self.victims:
            return "victim"
        if self.is_worker(p):
            return "protected" if self.under_dev_server(p, by_pid) else "victim"
        return "other"

    def heavy_helper(self, p: dict, by_pid: dict) -> bool:
        """What stage 1 stops too with `shed_mode: known-heavy`: headless browsers and the test workers of a session."""
        cmd = self.cmd(p["pid"])
        if p["name"] in ("chrome", "chromium", "chromium-browser") and "--headless" in cmd:
            return True
        return "vitest" in cmd and self.in_claude_tree(p, by_pid)

    def candidates(self, procs: list[dict], by_pid: dict, floor_mb: float, but=()) -> list[dict]:
        """What may be stopped, largest first. Below the floor a kill frees nothing and only breaks somebody's compiler."""
        below: dict = {}
        for p in procs:
            below.setdefault(p.get("ppid"), []).append(p["pid"])

        def shelters_claude(pid: int) -> bool:  # the terminal host of an editor with a claude below it
            seen, stack = set(), list(below.get(pid, ()))
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                if cur in by_pid and self.is_claude(by_pid[cur]):
                    return True
                stack.extend(below.get(cur, ()))
            return False

        found = [p for p in procs if p["pid"] not in but and size_of(p) >= floor_mb and (self.uid is None or p.get("uid") == self.uid)
                 and self.classify(p, by_pid) == "victim" and not shelters_claude(p["pid"])]
        return sorted(found, key=lambda p: -size_of(p))
