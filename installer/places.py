"""places.py: where the installer puts programs, and how it recognises its own.

Every program the installer brings lives in one folder per version under ``tools_dir()``:

    <tools>/<tool>/<version>/...        a downloaded program (uv, node, gh, rg, ...)
    <tools>/py/<tool>/<version>-<lock>/ one Python environment per tool
    <tools>/npm/<lock>/                 all npm packages, installed from one lockfile

``bin_dir()`` (on PATH) only points at them. So an update never changes files under a running program, going back is
switching the pointer, and "did we install this?" is a question about a path. Linux and macOS use links in
``~/.local/bin``; Windows gets copies of ``.exe`` files in ``<tools>\\bin``, because links need special rights there. The npm
tools start through a small script in ``<tools>/bin`` that names their Node. Pure standard library.
"""
from __future__ import annotations

import filecmp
import functools
import os
import platform as _pf
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import receipt  # noqa: E402
import winpath  # noqa: E402
from winutil import which  # noqa: E402,F401  (never a program from the working directory)

COMPLETE = ".complete"  # written into a version folder after everything in it worked
_ARCH = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}


def os_name() -> str:
    """``linux``, ``darwin`` or ``windows``."""
    return "windows" if plat.IS_WINDOWS else _pf.system().lower()


def platform_key() -> str:
    """``linux-x64``, ``darwin-arm64``, ``windows-x64``: the key of the lock file."""
    if plat.IS_WINDOWS:
        from winutil import win_arch  # noqa: PLC0415
        return f"windows-{win_arch(os.environ)}"
    machine = _pf.machine().lower()
    return f"{os_name()}-{_ARCH.get(machine, machine)}"


def tools_dir() -> Path:
    """A folder that is ours alone: everything below it may be deleted."""
    noted = (receipt.get("place", "tools") or {}).get("path")
    if named := winpath.named_dir() or (Path(noted) if noted else None):
        return named
    return winpath.tools_dir() if plat.IS_WINDOWS else Path.home() / ".local" / "share" / "agentic-mercy"


def note_tools_dir() -> None:
    """The variable may be set for the first run only; the daily run and the uninstaller have to find the same folder."""
    if named := winpath.named_dir():
        receipt.add("place", "tools", path=str(named))


def bin_dir() -> Path:
    return tools_dir() / "bin" if plat.IS_WINDOWS else Path.home() / ".local" / "bin"


def exe(name: str) -> str:
    return name + ".exe" if plat.IS_WINDOWS else name


def leave_project() -> None:
    """Every entry of the installer calls this first. Programs read settings from the folder they start in (uv, npm, Claude Code; ast-grep loads a library that
    ``sgconfig.yml`` names there), and that folder may be a project somebody else wrote. In the home folder the settings are the user's own."""
    os.chdir(Path.home() if Path.home().is_dir() else _HERE)


def ask_terminal() -> str:
    """The PATH of a new terminal, "" when there is none to ask. In a session of its own: an interactive shell would take over the terminal the installer runs in."""
    shell = os.environ.get("SHELL") or "bash"
    if plat.IS_WINDOWS or os.path.basename(shell) not in ("bash", "zsh"):
        return ""
    try:
        said = subprocess.run([shell, "-lic", 'printf "\\n__P=%s\\n" "$PATH"'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,  # noqa: S603
                              stderr=subprocess.DEVNULL, timeout=8, start_new_session=True, text=True, errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return next((ln[4:] for ln in reversed(said.splitlines()) if ln.startswith("__P=")), "")


@functools.lru_cache(maxsize=None)
def _terminal(_shell: str | None, _home: str) -> str:
    return ask_terminal()


def put_on_path() -> None:
    """``bin_dir()`` first on the PATH of this process and its children, and at the end what only a new terminal has. A session that an editor or a service started
    does not see the user's programs in ~/go/bin or below nvm: ours would come in front of them, another version for all their projects."""
    have, more = os.environ.get("PATH", ""), _terminal(os.environ.get("SHELL"), str(Path.home()))
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(p for p in (str(bin_dir()), *have.split(os.pathsep), *more.split(os.pathsep)) if p))


def ours(path) -> bool:
    """The program behind ``path`` lies in our folder (links are followed)."""
    try:
        return tools_dir().resolve() in Path(path).resolve().parents
    except OSError:
        return False


def our_version(path) -> str:
    """The version folder of one of our programs: ``<tools>/<tool>/<version>/...`` or ``<tools>/py/<tool>/<version>/...``."""
    try:
        parts = Path(path).resolve().relative_to(tools_dir().resolve()).parts
        return parts[2] if parts[0] == "py" else parts[1]
    except (OSError, ValueError, IndexError):
        return ""


def complete(folder: Path) -> bool:
    """Everything was unpacked, and a Python environment can still start."""
    return (folder / COMPLETE).is_file() and (not (folder / "pyvenv.cfg").is_file() or _has_python(folder))


def _has_python(folder: Path) -> bool:
    """An environment names its Python by the full path, in ``pyvenv.cfg`` and in every command. That path is gone when the home
    folder was moved, or when somebody deleted uv's Python."""
    try:
        base = re.search(r"(?m)^home\s*=\s*(.+?)\s*$", (folder / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace"))
        if base and not Path(base[1]).is_dir():
            return False
        if plat.IS_WINDOWS or set("'\"") & set(str(folder)):  # commands are programs there; uv quotes such a path in its own way
            return True
        for f in (folder / "bin").iterdir():
            if f.is_file() and not f.is_symlink():
                with f.open("rb") as fh:
                    head = fh.read(600).decode("utf-8", "replace")
                named = re.search(r"/[^\n\"']*/bin/python[\w.]*", head) if head.startswith("#!") else None
                if named and not os.path.exists(named[0]):
                    return False
    except OSError:
        pass
    return True


def fresh(folder: Path) -> Path:
    """An empty version folder; what an interrupted run left there goes first."""
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    return folder


def finish(folder: Path, note: str = "") -> None:
    (folder / COMPLETE).write_text(note + "\n", encoding="utf-8", newline="\n")


def _set_aside(path: Path) -> None:
    """A command of the user in the way of ours, a file or a link, is moved to ``<tools>/replaced``; ``unpoint`` puts it back."""
    keep = tools_dir() / "replaced" / path.name
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.unlink(missing_ok=True)  # the one before
    shutil.move(str(path), str(keep))


def starter(name: str, script: Path, node: str) -> tuple[Path, str]:
    """(file, text) of a command that runs a JavaScript file on this Node. On Linux and macOS the one on the PATH helps out until the next pass when
    this Node is gone (``nvm uninstall``)."""
    if plat.IS_WINDOWS:
        return tools_dir() / "bin" / f"{name}.cmd", f'@"{node}" "{script}" %*\r\n'
    return tools_dir() / "bin" / name, (f'#!/bin/sh\nnode={shlex.quote(node)}\n[ -x "$node" ] || node=node\n'
                                        f'exec "$node" {shlex.quote(str(script))} "$@"\n')


def point(name: str, target: Path, node: str = "") -> Path:
    """Make the command ``name`` run ``target``. With ``node``, the target is a JavaScript file."""
    folder = bin_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if node:
        start, text = starter(name, target, node)
        start.parent.mkdir(parents=True, exist_ok=True)
        part = start.with_name(f".{start.name}.new")
        part.write_text(text, encoding="utf-8", newline="")
        part.chmod(0o755)
        plat.replace_file(part, start)
        if plat.IS_WINDOWS:
            return start
        target = start
    if plat.IS_WINDOWS:
        return _point_windows(folder, name, target)
    link, tmp = folder / name, folder / f".{name}.new"
    if link.is_symlink() and os.readlink(link) == str(target):
        return link
    if os.path.lexists(link) and not ours(link):
        _set_aside(link)
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(target)
    os.replace(tmp, link)
    return link


def unpoint(name: str, give_back: bool = False) -> None:
    """Take our command away again. ``give_back``: with what stood there before, which may be older than what the user has by now."""
    command = bin_dir() / name
    for f in (command, bin_dir() / f"{name}.exe", bin_dir() / f"{name}.cmd"):
        if os.path.lexists(f) and ours(f):
            try:
                f.unlink()
            except PermissionError:  # Windows: it runs
                os.replace(f, f.with_name(f"{f.name}.old{os.getpid()}"))
    kept = tools_dir() / "replaced" / name
    if give_back and os.path.lexists(kept) and not os.path.lexists(command):
        shutil.move(str(kept), str(command))
        if not command.exists():  # a link, and what it led to is gone by now
            command.unlink()


def _point_windows(folder: Path, name: str, target: Path) -> Path:
    out = folder / f"{name}.exe"
    if out.is_file() and filecmp.cmp(target, out, shallow=False):
        return out
    for old in folder.glob(f"{name}.exe.old*"):  # left by an update while the program ran
        try:
            old.unlink()
        except OSError:
            pass
    if out.exists():  # a running .exe cannot be overwritten, but it can be renamed
        os.replace(out, folder / f"{name}.exe.old{os.getpid()}")
    shutil.copyfile(target, out)
    return out


def prune(parent: Path, keep: set[str], newest: int = 2) -> list[str]:
    """Delete version folders nobody points at, except the ``newest`` ones (the way back). Returns the names."""
    if not parent.is_dir():
        return []
    dirs = sorted((d for d in parent.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    gone = []
    for d in [d for i, d in enumerate(dirs) if i >= newest and d.name not in keep]:
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists():
            gone.append(d.name)
    return gone
