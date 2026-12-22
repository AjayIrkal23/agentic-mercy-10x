"""turn_env.py: what `turn_checks.py` needs around a check: which project a file belongs to, which lines changed, a tool, room on the machine,
and a way to run a command of the project that leaves nothing behind."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from lib import memwatch_state, platform as plat, repo_context, safe_git, secret_text

CAP_MB = {"types": 6000, "test": 3000, "lint": 3000, "security": 2000}
SPARE_MB = 2000  # a check starts only when its cap and this much more are free, so it cannot fill the memory of the machine
WAIT_S = 30  # for the check of another session; a suite takes longer, then this check is skipped
WAITS = ("another heavy job is running", "memory is low")  # reasons that go away by themselves: the next Stop tries again
MANIFESTS = ("package.json", "pyproject.toml", "go.mod")
_PRIVATE = re.compile(rf"(?i)(?:{secret_text.KEY_WORDS}|{secret_text.PASS_NAME}|_key|_pat|cookie|askpass|^ssh_auth_sock)$")
_NODE_SCRIPT = re.compile(r"((?:\w+=(?:\"[^\"]*\"|'[^']*'|[^\s\"';&|$]*) +)*)(node(?: --import tsx)? --test|tsx --test|bun test)((?: --[\w-]+=[^\s;&|$]+)*)(?= |$)")


class Skip(Exception):
    """This check cannot run here; the text says why, "" when there is nothing to say."""


def mine(path: Path) -> bool:
    """It belongs to this user. What somebody else put into a shared folder, `/tmp/.venv` for one, must not decide which program runs."""
    try:
        return plat.IS_WINDOWS or path.stat().st_uid == os.getuid()
    except OSError:
        return False


def outside(file: str) -> bool:
    """Not in the folder this session was started in. The checks start programs of the project, and he chose only that folder."""
    start = os.environ.get("CLAUDE_PROJECT_DIR")
    return bool(start) and Path(start).resolve() not in Path(file).resolve().parents


def projects(files: list[str]) -> dict:
    """{(repository, folder of the manifest): its files}, without what lies outside the session's folder or belongs to somebody else."""
    groups = defaultdict(list)
    for name in files:
        path = Path(name)
        root = repo_context.git_root(path) if path.is_file() and not outside(name) else None
        if root and mine(root):
            path = path.resolve()
            folder = next((d for d in path.parents if d == root or any((d / m).is_file() for m in MANIFESTS)), root)
            groups[(root, folder)].append(path)
    return groups


def changed_lines(root: Path, files: list[Path], since: str) -> dict[Path, set[int] | None]:
    """The line numbers that are new since the last commit before `since`; None means every line (a file git does not know yet)."""
    def git(*args: str) -> str:
        return str(safe_git.run(root, "-c", "core.quotepath=off", *args, timeout=20).stdout or "")

    base = git("rev-list", "-1", f"--before={since}", "HEAD").strip() or "HEAD"
    known, lines, current = set(git("ls-files", "--", *map(str, files)).splitlines()), {}, None
    for path in files:
        lines[path] = set() if path.relative_to(root).as_posix() in known else None
    for line in git("diff", "-U0", "--no-renames", base, "--", *map(str, files)).splitlines():
        if line.startswith("+++ "):
            current = root / line[6:]
        elif line.startswith("@@") and lines.get(current) is not None:
            start, _, count = re.search(r"\+(\d+)(,(\d+))?", line).groups()
            lines[current].update(range(int(start), int(start) + int(count or 1)))
    return lines


@contextlib.contextmanager
def room(kind: str):
    """Raises Skip unless the machine has room for this check. One check runs at a time, whatever the session. A type check of a whole project is as
    heavy as a build, so it also holds the locks that projects keep for such jobs in the user's runtime folder (`*heavy*.lock`)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") if kind == "types" else None
    locks = sorted({p.resolve() for p in Path(runtime).glob("*heavy*.lock")}) if runtime else []  # two names may be one file
    until = time.monotonic() + WAIT_S
    with contextlib.ExitStack() as held:
        for path in (*locks, plat.state_dir() / "heavy.lock"):
            while not held.enter_context(plat.try_lock(path)):
                if time.monotonic() > until:
                    raise Skip(WAITS[0])
                time.sleep(0.5)
        free = (plat.mem_probe() or {}).get("mem_available_mb")
        if memwatch_state.read().level != "ok" or (free is not None and free < CAP_MB[kind] + SPARE_MB):
            raise Skip(WAITS[1])
        yield


def tool(name: str, folder: Path, root: Path, *, anywhere: bool = False) -> str:
    """The project's own copy of a tool, or with `anywhere` the one on PATH. No tool, no check, nothing to say."""
    names = (f"{name}.cmd", f"{name}.exe") if plat.IS_WINDOWS else (name,)
    for d in (folder, *folder.parents):
        for place in ("node_modules/.bin", ".venv/Scripts" if plat.IS_WINDOWS else ".venv/bin"):
            for n in names:
                if (d / place / n).is_file() and mine(d / place / n):
                    return str(d / place / n)
        if d == root:
            break
    found = shutil.which(name) if anywhere else None
    if not found:
        raise Skip("")
    return found


def own_runner(folder: Path, root: Path) -> tuple[list[str], dict[str, str]]:
    """(command, variables) of the package's `test` script when it starts the runner of Node or Bun, without the files: `NODE_ENV=test tsx --test "src/**"`."""
    try:
        script = json.loads((folder / "package.json").read_text(encoding="utf-8"))["scripts"]["test"]
        variables, words, options = _NODE_SCRIPT.match(script).groups()
        values = dict(part.split("=", 1) for part in shlex.split(variables))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # another kind of script: what it needs is not known here
        raise Skip("") from None
    first, *rest = [*words.split(), *options.split()]
    return [tool(first, folder, root, anywhere=first != "tsx"), *rest], {name: value for name, value in values.items() if "://" not in value}


def _contained(kind: str, cap: float) -> list[str]:
    """The start of the command line: `run_contained.py`, on Linux inside a scope of its own with a memory cap."""
    guard = [plat.python_exe(), str(Path(__file__).resolve().parents[1] / "run_contained.py"), str(cap), str(CAP_MB[kind])]
    if plat.systemd_user_bus() and shutil.which("systemd-run"):
        unit = f"claude-check-{os.getpid()}-{time.time_ns()}"
        return ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", f"--property=MemoryMax={CAP_MB[kind]}M",
                "--property=MemorySwapMax=0", f"--property=RuntimeMaxSec={cap + 30:.0f}", "--property=TimeoutStopSec=10", "--", *guard]
    return guard


def _environment(extra: dict) -> dict:
    """What a program of the project gets to see: nothing that is named or looks like a key, a token or a password of this login."""
    kept = {k: v for k, v in os.environ.items() if k in ("PWD", "OLDPWD") or not _PRIVATE.search(k) and not secret_text.kind(v)}
    return {**kept, "CI": "1", "NO_COLOR": "1", **extra}


def sh(kind: str, cmd: list[str], cwd: Path, cap: float, **env: str) -> tuple[int, str]:
    """(exit code, output) of one check, when there is room for it. No process of it outlives this call, or this hook."""
    if plat.IS_WINDOWS and not plat.passes_cmd_exe(cmd):
        raise Skip("a path that cmd.exe cannot carry")
    with room(kind):
        try:
            guard = plat.popen_new_group([*_contained(kind, cap), *cmd], cwd=cwd, env=_environment(env),
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError as exc:
            raise Skip(str(exc)) from None
        try:
            out = guard.stdout.read()  # its stdin stays open: when this hook dies it closes, and the guard ends the check
        finally:  # also when this hook is told to end: closing the stdin and waiting for the guard is what ends the check
            try:
                guard.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                plat.kill_tree(guard.pid)
    code, _, text = out.partition(b"\n")
    if not code.lstrip(b"-").isdigit():
        raise Skip({b"timeout": f"stopped after {cap:.0f} s", b"memory": f"stopped at its memory cap of {CAP_MB[kind] / 1000:g} GB",
                    b"": "it was ended from outside"}.get(code) or code.decode("utf-8", "replace")[:200])
    return int(code), re.sub(r"\x1b\[[0-9;]*m", "", text.decode("utf-8", "replace"))


__all__ = ["Skip", "projects", "changed_lines", "room", "tool", "own_runner", "sh"]
