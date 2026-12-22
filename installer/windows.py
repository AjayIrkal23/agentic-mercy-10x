"""windows.py: the parts of the install only Windows has: Git with its bash, and the user's environment in the registry.

No administrator rights anywhere: programs go into the tools folder of the user, the environment into ``HKCU``. Claude
Code's Bash tool needs a ``bash.exe``; a Git the user already has counts only when it brings one. Registry, processes and
downloads are passed in, so the tests run on every system. Pure standard library (``winreg`` only inside ``winpath``).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import places  # noqa: E402
import winpath  # noqa: E402
import winutil  # noqa: E402

OLLAMA_RUN = "agentic-mercy-ollama"


def our_git() -> Path:
    import deps  # noqa: PLC0415
    return places.tools_dir() / "git" / deps.load_lock()["git"]["version"]


def usable_git(environ=None, registry=None) -> bool:
    """A Git with bash is there: ours, or the user's (also one only the registry names)."""
    environ = os.environ if environ is None else environ
    if places.complete(our_git()):
        return True
    git = winutil.which("git")
    git = None if git and winutil.store_stub(git) else git
    return bool(winutil.git_bash(git, winutil.bash_values(environ, registry)))


def install_git(dep: dict, run: Callable, download: Callable) -> list[Path]:
    import sources  # noqa: PLC0415
    folder = our_git()
    if not places.complete(folder):
        program = sources.fetch_archive("git", places.tools_dir() / "cache", download)
        try:  # a self-extracting program: the pinned hash is the control, a broken signature still stops it
            if bad := winutil.signature_problem(program, run, os.environ):
                raise OSError(bad)
            rc = run([str(program), "-y", f"-o{places.fresh(folder)}"], timeout=1800, stdin_devnull=True).returncode
        finally:
            winutil.drop(program)
        if rc != 0 or not (folder / "bin" / "bash.exe").is_file():
            raise OSError(f"PortableGit did not unpack (rc={rc})")
        places.finish(folder)
    return [folder / "cmd" / "git.exe"]


def environment(registry=None, environ=None) -> list[tuple[str, str]]:
    """The user PATH and ``CLAUDE_CODE_GIT_BASH_PATH``: what a new terminal and Claude Code need."""
    environ = os.environ if environ is None else environ
    registry = winpath.WinRegistry() if registry is None else registry
    dirs = [places.bin_dir(), Path.home() / ".local" / "bin"]
    rows: list[tuple[str, str]] = []
    git = winutil.which("git")
    if places.complete(our_git()) and (not git or places.ours(git)):
        dirs.append(our_git() / "cmd")
        bash = our_git() / "bin" / "bash.exe"
        named = [v for v in winutil.bash_values(environ, registry) if v and Path(v).is_file()]
        if not [v for v in named if not places.ours(v)]:  # a value of the user's own stays
            winpath.set_user_env(winutil.GIT_BASH_VAR, str(bash), registry, environ)
    if (places.bin_dir() / "npm.cmd").is_file() and environ.get("APPDATA"):
        dirs.append(Path(environ["APPDATA"]) / "npm")  # `npm install -g` with our Node, and with everybody else's
    python = places.tools_dir() / "python"  # install.ps1 put it there and on the PATH
    winpath.drop_user_path([places.tools_dir()], keep=[*dirs, python, python / "Scripts"], registry=registry, environ=environ)
    winpath.add_user_path(dirs, registry, environ)
    if winpath.outside_profile(places.tools_dir(), environ):
        rows.append(("tools-folder", f"WARN({places.tools_dir()} is outside your profile: other users of this computer may "
                                     "be able to change the programs in it)"))
    return rows


def autostart_ollama(exe: Path, registry=None) -> None:
    registry = winpath.WinRegistry() if registry is None else registry
    winpath.set_run_value(OLLAMA_RUN, f'conhost.exe --headless "{exe}" serve', registry)


def remove_environment(registry=None, environ=None) -> None:
    """Uninstall: our PATH entries, our bash variable and the ollama autostart. A Python that install.ps1 brought stays (``uninstall.programs``)."""
    environ = os.environ if environ is None else environ
    registry = winpath.WinRegistry() if registry is None else registry
    python = places.tools_dir() / "python"
    winpath.drop_user_path([places.tools_dir()], keep=[python, python / "Scripts"] if python.is_dir() else [], registry=registry, environ=environ)
    value = registry.get(winutil.GIT_BASH_VAR)
    if value and winutil.within(value[0], places.tools_dir()):
        registry.delete(winutil.GIT_BASH_VAR)
    registry.delete(OLLAMA_RUN, winpath.RUN_KEY)
