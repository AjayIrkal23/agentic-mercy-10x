"""turn_env.py: what `turn_checks.py` needs around a check: which project a file belongs to, which lines changed, a tool, room on the machine,
and a way to run a command of the project that leaves nothing behind."""
from __future__ import annotations

import codecs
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
_FILE_HEAD = re.compile(r"^--- .*\n\+\+\+ (.*)\n(?=@@ )", re.M)  # of a diff; an added line can begin with `+++ ` too
_HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", re.M)
LOCATED = re.compile(r"^(.+?)(?:\((\d+),\d+\)|:(\d+)(?::\d+)?)\s*:\s*(.+)$")
LINES = 12
_NODE_SCRIPT = re.compile(r"((?:\w+=(?:\"[^\"]*\"|'[^']*'|[^\s\"';&|$]*) +)*)(node(?: --import tsx)? --test|tsx --test|bun test)((?: --[\w-]+=[^\s;&|$]+)*)(?= |$)")


class Skip(Exception):
    """This check cannot run here; the text says why, "" when there is nothing to say."""


class Missing(Skip):
    """The project or this machine has no tool for it. That is said too, or silence would read as "checked", but it does not count as a check that failed to run."""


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


def package(path: Path, root: Path) -> Path:
    """The folder of the nearest manifest at or above a file."""
    return next((d for d in path.parents if d == root or any((d / m).is_file() for m in MANIFESTS)), root)


def projects(files: list[str]) -> dict:
    """{(repository, folder of the manifest): its files}, without what lies outside the session's folder or belongs to somebody else. A file that is gone stays in:
    others may still import it."""
    groups = defaultdict(list)
    for name in files:
        root = repo_context.git_root(name) if not outside(name) else None
        if root and mine(root):
            path = Path(name).resolve()
            groups[(root, package(path, root))].append(path)
    return groups


def changed_lines(root: Path, files: list[Path], since: str) -> dict[Path, set[int] | None]:
    """The line numbers that are new since the last commit before `since`; None means every line (a file git does not know yet)."""
    def git(*args: str) -> str:
        return str(safe_git.run(root, "-c", "core.quotepath=off", *args, timeout=20).stdout or "")

    base = git("rev-list", "-1", f"--before={since}", "HEAD").strip() or "HEAD"
    known = set(git("ls-files", "-z", "--", *map(str, files)).split("\0"))
    lines = {path: set() if path.relative_to(root).as_posix() in known else None for path in files}
    _, *parts = _FILE_HEAD.split(git("diff", "-U0", "--no-renames", "--no-color", "--dst-prefix=b/", base, "--", *map(str, files)))
    for name, hunks in zip(parts[::2], parts[1::2]):
        name = name.rstrip("\t")  # git puts one behind a name with a space, and quotes around one with a quote in it
        if name.startswith('"'):
            name = codecs.escape_decode(name[1:-1].encode())[0].decode("utf-8", "replace")
        for start, count in _HUNK.findall(hunks) if lines.get(root / name[2:]) is not None else ():
            lines[root / name[2:]].update(range(int(start), int(start) + int(count or 1)))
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
    """The project's own copy of a tool, or with `anywhere` the one on PATH."""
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
        raise Missing(f"{name} is not installed")
    return found


def own_runner(folder: Path, root: Path) -> tuple[list[str], dict[str, str]]:
    """(command, variables) of the package's `test` script when it starts the runner of Node or Bun, without the files: `NODE_ENV=test tsx --test "src/**"`."""
    try:
        script = json.loads((folder / "package.json").read_text(encoding="utf-8"))["scripts"]["test"]
        variables, words, options = _NODE_SCRIPT.match(script).groups()
        values = dict(part.split("=", 1) for part in shlex.split(variables))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # another kind of script: what it needs is not known here
        raise Missing("the way the package starts them is not known here") from None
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
    """What a program of the project gets to see: nothing that is named or looks like a key, a token or a password of this login, and no start file for the
    shells it opens (`BASH_ENV`, `ENV`): one of them led every `bash -c` of a test through another tool, and right work was reported as failing."""
    kept = {k: v for k, v in os.environ.items() if k in ("PWD", "OLDPWD") or not _PRIVATE.search(k) and not secret_text.kind(v)}
    for start_file in ("BASH_ENV", "ENV"):
        kept.pop(start_file, None)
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


# --- reading what a tool printed ------------------------------------------------------------------------------------- #
def located(out: str, folder: Path) -> list[tuple[Path, int, str]]:
    hits = [LOCATED.match(line.strip()) for line in out.splitlines()]
    return [((folder / hit[1]).resolve(), int(hit[2] or hit[3]), hit[4]) for hit in hits if hit]


def report(what: str, folder: Path, hits: list[tuple[Path, int, str]], older: int) -> str:
    rows = [f"  {os.path.relpath(p, folder)}:{n}: {text[:220]}" for p, n, text in hits[:LINES]]
    if len(hits) > LINES:
        rows.append(f"  and {len(hits) - LINES} more")
    tail = f"\n{older} older ones are not listed." if older else ""
    return f"{what}\n" + "\n".join(rows) + tail


def on_changed(found: list[tuple[Path, int, str]], lines: dict) -> list[tuple[Path, int, str]]:
    return [f for f in found if f[0] in lines and (lines[f[0]] is None or f[1] in lines[f[0]])]


def as_json(out: str, first: str, last: str):
    """The JSON a tool printed; there may be warnings before and after it."""
    try:
        return json.loads(out[out.index(first):out.rindex(last) + 1])
    except ValueError:
        raise Skip(f"no result ({why_not(out)})") from None


def why_not(out: str) -> str:
    """The line that says most about a tool that gave no result: `SomeError: what is wrong`, else any line about trouble, else the last one."""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    trouble = [line for line in lines if re.search(r"\b(?:\w*error|cannot|failed|not found)\b", line, re.I)]
    return next((line for line in trouble if ": " in line), (trouble or lines[-1:] or ["no output"])[0])[:200]


__all__ = ["Skip", "Missing", "package", "projects", "changed_lines", "room", "tool", "own_runner", "sh", "located", "report", "on_changed", "as_json", "why_not"]
