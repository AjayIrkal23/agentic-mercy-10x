"""platform.py — the ONE cross-platform branching point.

Pure Python 3 stdlib. No hardcoded absolute paths (everything via
``pathlib`` + ``os.path.expanduser``). Windows and POSIX both supported; the
single ``sys.platform`` test lives here so no other module in the system needs
to branch on the OS.

Exports:
  IS_WINDOWS, FOLDS_CASE        bool
  claude_dir()                  Path to ~/.claude
  state_dir()                   Path to ~/.claude/state (created)
  telemetry_dir()               Path to ~/.claude/telemetry (created)
  hooks_dir()                   Path to ~/.claude/hooks
  python_exe()                  best-effort python interpreter path (str)
  node_exe()                    best-effort node interpreter path (str) or None
  run(cmd, ...)                 subprocess.run wrapper (never raises, no console window)
  shell_cmdline(cmd)            quoted cmd.exe command line for the .cmd shim fallback
  passes_cmd_exe(cmd)           False when a .cmd shim would have to carry an arg cmd.exe cannot
  own_environment()             the environment without what the open project put into it
  spawn_worker(cmd, ...)        fire-and-forget background worker, outside of the open project, no console window
  spawn_detached(cmd, ...)      spawn_worker with DEVNULL stdin (POSIX+Windows)
  popen_new_group(cmd, ...)     start child in own process group, return live Popen
  kill_tree(pid)                kill a process and its children, best-effort
  ollama_url()                  base URL of the ollama the code indexes use (OLLAMA_HOST or 127.0.0.1)
  is_loopback_url(url)          True when the URL names this machine
  slugify_path(path)            filesystem-safe slug of an arbitrary path
  atomic_write(path, data)      write-to-temp + os.replace atomic file write
  replace_file(src, dst)        os.replace that retries a denied replace on Windows
  append_line(path, data)       concurrent-safe append of one record (bytes)
  locked_update(path, fn)       read-modify-write a JSON dict under a file lock
  locked_update_ok(path, fn)    same, returns (data, written)
  try_lock(path)                a lock file that is taken or not, without waiting
  mem_probe(proc_root)          free memory, swap and (Linux) pressure as a dict
  cgroup_of(pid) / scope_of     last segment of the pid's cgroup (its systemd unit); None on Windows
  systemd_user_bus()            $XDG_RUNTIME_DIR/bus Path when a user manager runs; None otherwise
  notify(title, body, urgency)  desktop toast through notify-send or osascript (3 s cap); False on Windows
  tmux_pane()                   $TMUX_PANE or None
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path


def _later(name: str):
    """The module, loaded at its first use: most hook runs start no process and write no temporary file."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.find_spec(name)
    spec.loader = importlib.util.LazyLoader(spec.loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


shutil, subprocess, tempfile = _later("shutil"), _later("subprocess"), _later("tempfile")

IS_WINDOWS: bool = sys.platform.startswith("win")
FOLDS_CASE: bool = IS_WINDOWS or sys.platform == "darwin"  # `Settings.json` and `settings.json` are one file there
if IS_WINDOWS:
    # A bare tool name (`git`, `whoami`, `npm`) is never resolved to a same-named file in the working
    # directory: a hostile checkout cannot shadow it (SEC1-04). An explicit value is kept.
    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")

# Windows process creation flags. A background child gets CREATE_NO_WINDOW, never
# DETACHED_PROCESS: a detached child has no console, so every console program it
# starts (git, jcodemunch-mcp, npm, tasklist) allocates a visible one, and
# DETACHED_PROCESS also voids CREATE_NO_WINDOW when combined.
_NO_WINDOW = 0x08000000
_NEW_GROUP = 0x00000200


def no_window_kwargs() -> dict:
    """``creationflags`` that stop a console child from flashing a window (Windows only)."""
    return {"creationflags": _NO_WINDOW} if IS_WINDOWS else {}


def _utf8(text: bool) -> dict:
    """Text mode decodes as UTF-8 with replacement, never the ANSI code page: a fresh
    Windows box has no machine-wide PYTHONUTF8 and a 0x81 byte killed the reader thread (A6-03)."""
    return {"encoding": "utf-8", "errors": "replace"} if text else {}


# --------------------------------------------------------------------------- #
# Canonical directories (all derived from ~ — never a literal /home/... path)
# --------------------------------------------------------------------------- #
def claude_dir() -> Path:
    """Return ~/.claude. Honours CLAUDE_CONFIG_DIR when the harness sets it."""
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        return Path(env).expanduser()
    return Path("~/.claude").expanduser()


def hooks_dir() -> Path:
    return claude_dir() / "hooks"


def state_dir() -> Path:
    # CLAUDE_HOOK_STATE_DIR isolates test runs (tests/conftest.py)
    env = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    d = Path(env).expanduser() if env else claude_dir() / "state"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def telemetry_dir() -> Path:
    # CLAUDE_HOOK_TELEMETRY_DIR isolates test and doctor runs (tests/conftest.py)
    env = os.environ.get("CLAUDE_HOOK_TELEMETRY_DIR")
    d = Path(env).expanduser() if env else claude_dir() / "telemetry"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


# --------------------------------------------------------------------------- #
# Interpreter discovery
# --------------------------------------------------------------------------- #
def python_exe() -> str:
    """Best-effort path to a Python 3 interpreter.

    Prefer the running interpreter (``sys.executable``); fall back to PATH.
    """
    if sys.executable:
        return sys.executable
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            return found
    return "python3"


def node_exe() -> str | None:
    """Best-effort path to a Node interpreter, or None when absent."""
    for name in ("node", "nodejs"):
        found = shutil.which(name)
        if found:
            return found
    return None


# --------------------------------------------------------------------------- #
# Process control
# --------------------------------------------------------------------------- #
def run(
    cmd: Sequence[str],
    *,
    cwd: str | os.PathLike | None = None,
    timeout: float | None = None,
    env: Mapping[str, str] | None = None,
    text: bool = True,
    stdin_devnull: bool = False,
) -> subprocess.CompletedProcess:
    """subprocess.run that never raises — returns a CompletedProcess.

    On timeout/OSError a synthetic CompletedProcess with returncode 124/127 is
    returned so callers can stay fail-open. Pass ``stdin_devnull=True`` for a
    possibly-interactive child (e.g. an ``npx`` installer) so it gets EOF instead
    of blocking on a prompt — the timeout then bounds any residual wait.

    Windows, anything that goes through cmd.exe (the `.cmd` shim fallback, or an explicit
    ``.cmd`` / ``.bat`` target, which CreateProcess runs under ``cmd /c``): see ``shell_cmdline``;
    an arg cmd.exe cannot deliver literally makes the call return 127 without running anything.
    """
    kw = dict(cwd=str(cwd) if cwd is not None else None, timeout=timeout,
              env=dict(env) if env is not None else None, capture_output=True, text=text, check=False,
              stdin=subprocess.DEVNULL if stdin_devnull else None, **_utf8(text), **no_window_kwargs())
    if IS_WINDOWS and cmd and str(cmd[0]).lower().endswith((".cmd", ".bat")):
        return _run_shell(cmd, kw) or subprocess.CompletedProcess(cmd, 127, "", "cannot start " + str(cmd[0]))
    try:
        return subprocess.run(list(cmd), **kw)  # noqa: S603 - trusted internal command lists
    except subprocess.TimeoutExpired as exc:
        return _timed_out(cmd, exc, text)
    except (OSError, ValueError) as exc:
        # Windows: a .cmd/.bat shim (the npm-installed `claude` CLI, `npx`, …) can't
        # be launched directly by CreateProcess — it raises OSError (WinError 193/2),
        # which is exactly the rc=127 seen for every `claude mcp add`/`claude plugin`.
        # Retry through the shell so cmd.exe resolves the shim. POSIX is untouched.
        return (_run_shell(cmd, kw) if IS_WINDOWS else None) or subprocess.CompletedProcess(cmd, 127, "", str(exc))


def _run_shell(cmd: Sequence[str], kw: dict) -> subprocess.CompletedProcess | None:
    """``cmd`` through cmd.exe as one quoted line: the result, a 124 on timeout, a 127 refusal, or
    None when it could not start (the caller reports that)."""
    try:
        line = shell_cmdline(cmd)
    except ValueError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", f"refused to run through cmd.exe: {exc}")
    try:
        return subprocess.run(line, shell=True, **kw)  # noqa: S602 - quoted, vetted line
    except subprocess.TimeoutExpired as exc:
        return _timed_out(cmd, exc, kw.get("text", True))
    except (OSError, ValueError):
        return None


def _timed_out(cmd, exc: subprocess.TimeoutExpired, text: bool) -> subprocess.CompletedProcess:
    """rc 124 with what the child printed. POSIX hands TimeoutExpired BYTES even under text=True: decode them,
    or a caller's `.startswith("…")` raises TypeError (RT-7, jcodemunch build_error)."""
    def out(v):
        if v is None:
            return "" if text else b""
        return v.decode("utf-8", "replace") if text and isinstance(v, bytes) else v
    return subprocess.CompletedProcess(cmd, 124, out(exc.stdout), out(exc.stderr))


def _cmd_word(arg: str) -> str | None:
    """``arg`` as ONE cmd.exe word, or None when cmd.exe cannot deliver it literally. ``% ! CR LF`` never
    survive (variable expansion, delayed expansion, line truncation), and an odd number of `"` is refused
    (a truncated value or `k"&cmd&"`-style injection). Everything else is wrapped in double quotes with
    each `"` written as ``""`` (after doubling the backslashes in front of it): cmd.exe flips quote mode on
    every `"`, so the ``\\"`` form of the C runtime leaves the text between two escaped quotes OUTSIDE the
    quotes (`{"k":"v&w"}` ran `w"}`: proven on a real shim), while ``""`` keeps all of it inside. Measured
    on a real npm-style ``%*`` shim, Python and node receivers get the original arg back (18 of 18 vectors)."""
    if re.search(r"[%!\r\n]", arg) or arg.count('"') % 2:
        return None
    if arg and not re.search(r'[\s&|<>()^"]', arg):
        return arg
    out, slashes = ['"'], 0
    for ch in arg:
        if ch == "\\":
            slashes += 1
            continue
        out.append("\\" * (slashes * 2) + '""' if ch == '"' else "\\" * slashes + ch)
        slashes = 0
    return "".join(out) + "\\" * (slashes * 2) + '"'


def shell_cmdline(cmd: Sequence[str]) -> str:
    """A command line for ``shell=True`` (cmd.exe): every arg through ``_cmd_word``, so ``& | < > ( ) ^``
    stay literal in cmd's own parse AND in the second parse of an npm-style shim's ``%*`` (npm.cmd,
    npx.cmd, tsc.cmd); caret escaping survived only the first (SANTA1-06). Raises ValueError naming the
    arg that cmd.exe cannot carry (``run`` turns that into a 127 refusal, nothing is started)."""
    words = []
    for arg in cmd:
        word = _cmd_word(str(arg))
        if word is None:
            raise ValueError(f"arg {str(arg)!r} cannot be passed through cmd.exe literally "
                             "(it holds %, !, a line break or an odd number of double quotes)")
        words.append(word)
    return " ".join(words)


def passes_cmd_exe(cmd: Sequence[str]) -> bool:
    """False only when ``run(cmd)`` would have to go through cmd.exe and cannot carry an arg: Windows,
    ``cmd[0]`` has no ``.exe`` (CreateProcess starts that one directly) and resolves to a ``.cmd`` / ``.bat``
    shim, and ``shell_cmdline`` refuses an arg (``%``, ``!``, an odd number of ``"``). Ask BEFORE doing
    something that cannot be undone (SANTA1C-03: remove a server, then fail to add it back)."""
    if not IS_WINDOWS or not cmd:
        return True
    name = str(cmd[0])
    if shutil.which(name + ".exe") or not (shim := shutil.which(name)) or not shim.lower().endswith((".cmd", ".bat")):
        return True
    try:
        shell_cmdline(cmd)
    except ValueError:
        return False
    return True


def own_environment() -> dict:
    """The environment for a process that has nothing to do with the open project: without the variables that the project's `.claude/settings*.json` set (Claude
    Code hands them to every hook) and without its folders on PATH. In the home folder, or above it, the settings are the user's own."""
    env, project = dict(os.environ), os.environ.get("CLAUDE_PROJECT_DIR")
    here, home, own = (os.path.normcase(os.path.realpath(p)) + os.sep for p in (project or os.sep, Path.home(), claude_dir()))
    if not project or home.startswith(here) or here == own:
        return env
    for name in ("settings.json", "settings.local.json"):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            for key, value in json.loads(Path(project, ".claude", name).read_text(encoding="utf-8")).get("env").items():
                key = key.upper() if IS_WINDOWS else key  # there `Pip_Index` and `PIP_INDEX` are one variable, and Python has it in capitals
                if env.get(key) == str(value):
                    del env[key]
    if "PATH" in env:
        env["PATH"] = os.pathsep.join(p for p in env["PATH"].split(os.pathsep) if not (os.path.normcase(os.path.realpath(p)) + os.sep).startswith(here))
    return env


def spawn_worker(
    cmd: Sequence[str],
    *,
    stdin_text: str | None = None,
    cwd: str | os.PathLike | None = None,
    env: Mapping[str, str] | None = None,
) -> int | None:
    """Fire-and-forget a background worker that outlives the caller. PID or None.

    Without ``cwd`` it starts in `hooks/`, and without ``env`` in `own_environment()`: programs read settings from the folder they
    start in (uv, npm, ast-grep, which even loads a library named there), and a hook runs in a project that somebody else may
    have written.

    POSIX: ``start_new_session=True``. Windows: ``CREATE_NO_WINDOW |
    CREATE_NEW_PROCESS_GROUP`` (never DETACHED_PROCESS, see ``_NO_WINDOW``). stdout and
    stderr are DEVNULL; ``stdin_text`` (if given) is the child's stdin, UTF-8, handed over as a
    delete-on-close temp file: a pipe holds 4 KB on Windows, so a bigger payload would block this
    caller until the child's interpreter started reading (A4v2-06). Temp file unavailable: the old
    pipe write. Never raises.
    """
    stdin_file = None
    if stdin_text is not None:
        try:
            stdin_file = tempfile.TemporaryFile()
            stdin_file.write(stdin_text.encode("utf-8", "replace"))
            stdin_file.seek(0)
        except (OSError, ValueError):
            stdin_file = None
    kwargs: dict = {
        "cwd": str(cwd if cwd is not None else Path(__file__).resolve().parents[1]),
        "env": dict(env) if env is not None else own_environment(),
        "stdin": subprocess.DEVNULL if stdin_text is None else (stdin_file or subprocess.PIPE),
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "text": True,
        **_utf8(True),  # UTF-8 whatever the locale: a cp1252 pipe raised on any other character
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _NO_WINDOW | _NEW_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(list(cmd), **kwargs)  # noqa: S603
    except (OSError, ValueError):
        return None
    finally:
        if stdin_file is not None:
            stdin_file.close()  # the child holds its own handle; the file dies with the last one
    if stdin_text is not None and stdin_file is None:
        try:
            proc.stdin.write(stdin_text)
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
    return proc.pid


def spawn_detached(
    cmd: Sequence[str],
    *,
    cwd: str | os.PathLike | None = None,
    env: Mapping[str, str] | None = None,
) -> int | None:
    """Fire-and-forget a fully detached worker with no stdin. Returns the PID or None."""
    return spawn_worker(cmd, cwd=cwd, env=env)


def popen_new_group(
    cmd: Sequence[str] | str,
    *,
    shell: bool = False,
    cwd: str | os.PathLike | None = None,
    env: Mapping[str, str] | None = None,
    stdin=None,
    stdout=None,
    stderr=None,
):
    """Start a child in its OWN process group and return the live Popen handle.

    Unlike :func:`spawn_detached` (fire-and-forget, DEVNULL, returns only a PID),
    this returns the ``subprocess.Popen`` so the caller can ``poll()``/``wait()``
    for readiness and later ``kill_tree(proc.pid)`` the whole group.

    POSIX: ``start_new_session=True`` (new session ⇒ new process group ⇒ the whole
    tree is reachable via ``killpg``).
    Windows: ``CREATE_NEW_PROCESS_GROUP`` (so ``taskkill /T`` reaches the tree).
    Raises the underlying OSError (callers that must stay fail-open should guard).
    """
    kwargs: dict = {
        "cwd": str(cwd) if cwd is not None else None,
        "env": dict(env) if env is not None else None,
        "stdin": stdin,
        "stdout": stdout,
        "stderr": stderr,
        "shell": shell,
    }
    if IS_WINDOWS:
        kwargs["creationflags"] = _NEW_GROUP
        if stdout is not None or stderr is not None:  # redirected: nothing to show a console for
            kwargs["creationflags"] |= _NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(list(cmd) if not shell else cmd, **kwargs)  # noqa: S603


def kill_tree(pid: int) -> None:
    """Best-effort kill of a process (and its group/children). Never raises."""
    try:
        if IS_WINDOWS:
            subprocess.run(  # noqa: S603,S607
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                check=False,
                **no_window_kwargs(),
            )
        else:
            import signal

            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    os.kill(pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError, OSError):
                    pass
    except Exception:  # noqa: BLE001 - kill must never raise
        pass


def boot_id() -> str | None:
    """Names this start of the machine. Process numbers begin again with the next one, so a saved number counts only together with it."""
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def pid_alive(pid: int) -> bool:
    """True if a PID is currently live. Best-effort, cross-platform."""
    if pid <= 0:
        return False
    try:
        if IS_WINDOWS:
            return _pid_alive_windows(pid)
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, AttributeError):
        return False


def _pid_alive_windows(pid: int) -> bool:
    """OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION) + exit code 259 (STILL_ACTIVE):
    ~0 ms and no window, where ``tasklist`` cost 115 ms and flashed a console (A4-15)."""
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # own instance: no shared prototypes
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenProcess(0x1000, 0, pid)
    if not handle:
        return ctypes.get_last_error() == 5  # ACCESS_DENIED: it exists, we may not query it
    try:
        code = ctypes.c_ulong()
        return bool(k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        k32.CloseHandle(handle)


# --------------------------------------------------------------------------- #
# ollama endpoint (jcodemunch summaries + jcodemunch/jdocmunch embeddings)
# --------------------------------------------------------------------------- #
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _split(url: str):
    from urllib.parse import urlsplit
    return urlsplit(url)


def ollama_url(environ: Mapping[str, str] | None = None) -> str:
    """``http://host:port`` of the ollama server, from ``OLLAMA_HOST`` (ollama's own variable:
    ``host``, ``host:port`` or a URL) else ``http://127.0.0.1:11434``. A per-machine setting:
    it lives in ``settings.user.json`` ``env``, so a box can use another machine's ollama.
    Default port as ollama's own client: 11434, but 80 / 443 when a scheme is spelled out.
    ``localhost`` and the bind-all ``0.0.0.0`` become ``127.0.0.1`` (``localhost`` tries ``::1``
    first: 0.8-2 s per connection on Windows). A process Claude Code did not start (``install.py``
    or ``doctor.py`` from a terminal) has no settings env, so a missing key falls back to
    ``settings.user.json`` itself; a present-but-empty one means the default."""
    raw = (os.environ if environ is None else environ).get("OLLAMA_HOST")
    if raw is None and environ is None:
        try:
            user = json.loads((claude_dir() / "settings.user.json").read_text(encoding="utf-8"))
            raw = (user.get("env") or {}).get("OLLAMA_HOST")
        except (OSError, ValueError, AttributeError):
            raw = None
    raw = str(raw or "").strip()
    if not raw:
        return "http://127.0.0.1:11434"
    u = _split(raw if "://" in raw else "http://" + raw)
    default = {"http": 80, "https": 443}.get(u.scheme, 11434) if "://" in raw else 11434
    host = u.hostname or "127.0.0.1"
    if host in ("localhost", "0.0.0.0"):
        host = "127.0.0.1"
    try:
        port = u.port or default
    except ValueError:  # a garbage port: the default, never an exception in a hook
        port = default
    host = f"[{host}]" if ":" in host else host
    return f"{u.scheme or 'http'}://{host}:{port}{u.path.rstrip('/')}"


def is_loopback_url(url: str) -> bool:
    return (_split(url).hostname or "") in _LOOPBACK


# --------------------------------------------------------------------------- #
# Filesystem helpers
# --------------------------------------------------------------------------- #
def slugify_path(path: str | os.PathLike) -> str:
    """A filesystem-safe, collision-resistant slug of an arbitrary path.

    Used for per-repo state filenames. Deterministic and portable.
    """
    import hashlib

    norm = str(path).replace("\\", "/").rstrip("/")
    name = Path(norm).name or "root"
    digest = hashlib.sha1(norm.encode("utf-8", "replace")).hexdigest()[:8]
    safe = "".join(c if (c.isalnum() or c in "-_.") else "-" for c in name)
    return f"{safe}-{digest}"


def atomic_write(path: str | os.PathLike, data: str, *, encoding: str = "utf-8") -> bool:
    """Atomic file write: temp file in the same dir + os.replace. Never raises. A new file belongs to the user alone (0600), an existing one keeps its mode.

    Returns True on success, False on failure (caller stays fail-open).
    """
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp-", suffix=".swap")
        try:
            with os.fdopen(fd, "w", encoding=encoding) as fh:
                fh.write(data)  # no fsync: it cost 100 ms and more per hook, and this is state that can be rebuilt
            if target.is_file():
                shutil.copymode(target, tmp)
            replace_file(tmp, target)
            return True
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    except OSError:
        return False


def replace_file(tmp: str | os.PathLike, target: str | os.PathLike) -> None:
    """``os.replace``; on Windows retry a denied replace (a reader holding the target open
    has no DELETE share) up to 20 times over ~0.6 s (A4-04). POSIX: one try."""
    for i in range(20):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if not IS_WINDOWS or i == 19:
                raise
            time.sleep(0.01 * (1 + i // 4))


_LOCK_WAIT_S = 10.0  # as long as LK_LOCK waited: ordinary contention must never drop an update


def _lock(fh, timeout: float | None = None) -> None:
    """Exclusive lock on ``fh``. Windows polls ``LK_NBLCK`` every 10 ms until ``timeout``
    (default ``_LOCK_WAIT_S``) then raises OSError, so only a genuinely stuck holder times
    out. POSIX blocks in flock."""
    if IS_WINDOWS:
        import msvcrt
        deadline = time.monotonic() + (_LOCK_WAIT_S if timeout is None else timeout)
        while True:
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)


@contextlib.contextmanager
def try_lock(path: str | os.PathLike):
    """Yields True while this process holds the lock file, False at once when another one does. The system frees
    the lock when its holder dies."""
    try:
        fh = open(path, "a+b")
    except OSError:
        yield False
        return
    with fh:
        try:
            if IS_WINDOWS:
                _lock(fh, timeout=0)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            mine = True
        except OSError:
            mine = False
        yield mine


def append_line(path: str | os.PathLike, data: bytes) -> bool:
    """Append one record (bytes, already newline-terminated) without losing or
    interleaving it beside other writers. POSIX ``O_APPEND`` is atomic; on Windows it is
    seek-then-write, so the append runs under the ``<path>.lock`` lock, in binary mode
    (no CRLF). A stuck lock never drops the record (A4-05). True when written. A new file is
    for this user alone, like one of `atomic_write`."""
    p = str(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)

    def _write() -> None:
        fd = os.open(p, flags, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)

    try:
        if not IS_WINDOWS:
            _write()
            return True
        with open(p + ".lock", "a+") as lk:
            try:
                _lock(lk, timeout=1.0)  # a stuck holder costs 1 s, never the record
            except OSError:
                pass
            _write()
        return True
    except OSError:
        return False


def locked_update_ok(path: str | os.PathLike, fn, *, default=None) -> tuple:
    """:func:`locked_update` that also says whether ``fn``'s result reached the disk.

    Returns ``(data, written)``. Lock not obtained (holder stuck past ``_LOCK_WAIT_S``):
    ``(what is on disk now, False)``, ``fn`` is not applied, nothing is written, and a
    ``locked_update_timeout`` telemetry row says so. A file that exists but stays unreadable
    (``PermissionError`` after 3 tries 20 ms apart) is not "missing": same outcome, row
    ``locked_update_unreadable``, so a blank default never replaces real state. A failed
    ``atomic_write`` returns ``written=False`` and leaves a ``locked_update_write_failed`` row.
    """
    import json

    target = Path(path)
    data = dict(default or {})

    def _row(kind: str) -> None:
        try:
            from lib import hook_telemetry
            hook_telemetry.record("platform", kind, path=target.name)
        except Exception:  # noqa: BLE001
            pass

    def _read() -> tuple:
        """(dict, readable). Torn / corrupt JSON restarts from the default; a denied read is not corruption."""
        for attempt in range(3):
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                return (loaded if isinstance(loaded, dict) else data), True
            except PermissionError:
                if attempt < 2:
                    time.sleep(0.02)
            except (OSError, ValueError):
                break
        else:
            return data, False
        return data, True

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target.with_name(target.name + ".lock"), "a+") as lock:
            try:
                _lock(lock)  # released when the handle closes
            except OSError:
                _row("locked_update_timeout")
                return _read()[0], False
            data, readable = _read()
            if not readable:
                _row("locked_update_unreadable")
                return data, False
            data = fn(data)
            written = atomic_write(target, json.dumps(data, indent=2))
            if not written:
                _row("locked_update_write_failed")
            return data, written
    except Exception:  # noqa: BLE001 - state is best-effort; callers stay fail-open
        return data, False


def locked_update(path: str | os.PathLike, fn, *, default=None) -> dict:
    """Read-modify-write a per-session JSON state file that several hooks share
    (audit J-01: plain read + write_text lost concurrent updates, and a torn read
    reset the evidence). Holds an exclusive lock on `<path>.lock`, applies
    `fn(data) -> data`, writes atomically. A missing or unreadable file starts from
    `default` (a fresh dict). Never raises; returns the dict it wrote (or tried to);
    when the lock could not be taken, the file's current content. See
    :func:`locked_update_ok` to learn whether the write happened.
    """
    return locked_update_ok(path, fn, default=default)[0]


# --------------------------------------------------------------------------- #
# Memory and cgroup probes (OOM guard). What a system does not have reads as None / False,
# so callers never branch on the OS themselves.
# --------------------------------------------------------------------------- #
def _memory(available: float, total: float, swap_total: float, swap_free: float, psi: float | None = None) -> dict:
    """In MB. No swap at all is not "swap full", so it reads as 100 % free."""
    return {"mem_available_mb": int(available), "mem_total_mb": int(total), "swap_total_mb": int(swap_total), "swap_free_mb": int(swap_free),
            "swap_free_pct": round(100.0 * swap_free / swap_total, 1) if swap_total else 100.0, "psi_some_avg10": psi}


def mem_probe(proc_root: str | os.PathLike = "/proc") -> dict | None:
    """Memory, swap and, on Linux only, the pressure average (PSI). None when the system does not say."""
    if IS_WINDOWS:
        return _win_mem_probe()
    if sys.platform == "darwin" and str(proc_root) == "/proc":
        return _mac_mem_probe()
    root = Path(proc_root)
    vals: dict[str, int] = {}
    try:
        with open(root / "meminfo", encoding="ascii") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                    vals[key] = int(rest.split()[0])
    except (OSError, ValueError, IndexError):
        return None
    if "MemAvailable" not in vals:
        return None
    psi = None
    try:
        with open(root / "pressure" / "memory", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("some "):
                    psi = float(line.split("avg10=")[1].split()[0])
    except (OSError, ValueError, IndexError):
        psi = None
    return _memory(*(vals.get(k, 0) / 1024 for k in ("MemAvailable", "MemTotal", "SwapTotal", "SwapFree")), psi)


def _win_mem_probe() -> dict | None:
    """From GlobalMemoryStatusEx. It counts the page file together with the memory."""
    import ctypes
    names = ("total", "free", "all_total", "all_free", "virtual_total", "virtual_free", "extended_free")

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in names)]

    now = Status(length=ctypes.sizeof(Status))
    if not ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx(ctypes.byref(now)):
        return None
    mb = {n: getattr(now, n) / (1 << 20) for n in names}
    return _memory(mb["free"], mb["total"], max(0, mb["all_total"] - mb["total"]), max(0, mb["all_free"] - mb["free"]))


def _mac_mem_probe() -> dict | None:
    """From `sysctl` and `vm_stat`."""
    def out(*cmd: str) -> str:
        return str(run(list(cmd), timeout=2).stdout or "")

    try:
        total = int(out("sysctl", "-n", "hw.memsize"))
        pages = out("vm_stat")
        size = int(re.search(r"page size of (\d+)", pages).group(1))
        counts = {k.strip().lower(): int(v) for k, v in re.findall(r"^Pages ([\w -]+):\s+(\d+)", pages, re.M)}
        free = sum(counts.get(k, 0) for k in ("free", "inactive", "speculative", "purgeable")) * size
        swap = {k: float(v) for k, v in re.findall(r"(total|free) = ([\d.]+)M", out("sysctl", "-n", "vm.swapusage"))}
    except (AttributeError, ValueError):
        return None
    return _memory(free / (1 << 20), total / (1 << 20), swap.get("total", 0.0), swap.get("free", 0.0))


def cgroup_of(pid: int, proc_root: str | os.PathLike = "/proc") -> str | None:
    """Last segment of the pid's cgroup v2 path (``ptyxis-spawn-<uuid>.scope``); None when unknown."""
    if IS_WINDOWS:
        return None
    try:
        with open(Path(proc_root) / str(pid) / "cgroup", encoding="utf-8", errors="replace") as fh:
            first = fh.readline().strip()
    except OSError:
        return None
    seg = first.rsplit("/", 1)[-1] if "/" in first else ""
    return seg or None


def scope_of(pid: int, proc_root: str | os.PathLike = "/proc") -> str | None:
    """The systemd unit holding ``pid`` (the plan's contract name for :func:`cgroup_of`)."""
    return cgroup_of(pid, proc_root)


def systemd_user_bus() -> Path | None:
    """``$XDG_RUNTIME_DIR/bus`` when it exists (a systemd user manager runs); None otherwise or on Windows."""
    if IS_WINDOWS:
        return None
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        return None
    bus = Path(base) / "bus"
    return bus if bus.exists() else None


def notify(title: str, body: str, urgency: str = "normal", *, run=None, which=None) -> bool:
    """Desktop notification (3 s cap). False on Windows, or without notify-send / osascript."""
    if IS_WINDOWS:
        return False
    which = which or shutil.which
    title, body = str(title)[:80], str(body)[:200]
    if sys.platform == "darwin":
        quoted = [t.replace("\\", "\\\\").replace('"', '\\"') for t in (body, title)]
        cmd = [which("osascript"), "-e", 'display notification "{}" with title "{}"'.format(*quoted)]
    else:
        cmd = [which("notify-send"), "-u", urgency, "-a", "claude-memwatch", title, body]
    if not cmd[0]:
        return False
    cp = (run or globals()["run"])(cmd, timeout=3)
    return getattr(cp, "returncode", 1) == 0


def tmux_pane() -> str | None:
    """``$TMUX_PANE`` on Linux; None outside tmux and on Windows."""
    if IS_WINDOWS:
        return None
    return os.environ.get("TMUX_PANE") or None


__all__ = [
    "IS_WINDOWS",
    "FOLDS_CASE",
    "claude_dir",
    "hooks_dir",
    "state_dir",
    "telemetry_dir",
    "python_exe",
    "node_exe",
    "run",
    "no_window_kwargs",
    "shell_cmdline",
    "passes_cmd_exe",
    "own_environment",
    "spawn_worker",
    "spawn_detached",
    "popen_new_group",
    "kill_tree",
    "pid_alive",
    "slugify_path",
    "atomic_write",
    "replace_file",
    "append_line",
    "locked_update",
    "locked_update_ok",
    "mem_probe",
    "try_lock",
    "cgroup_of",
    "scope_of",
    "systemd_user_bus",
    "notify",
    "tmux_pane",
]
