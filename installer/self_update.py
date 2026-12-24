#!/usr/bin/env python3
"""self_update.py: a new release on an installed machine, checked before and undone when it does not work here.

Only a signed release counts (``releases``). It is first tried in a folder of its own with a throwaway home; then the machine
moves forward through git, runs the installer of the new version and its doctor. A check that passed before and fails now
sends everything back to the old commit, and that release is not tried again.

``AGENTIC_MERCY_UPDATE`` in ``settings.user.json`` ``env``: ``notify`` (default) says that a release is there, ``auto``
installs it, ``off`` does not look. Edits on the machine stop an update; they are reported once per release.

    python3 installer/self_update.py            look, and do what the setting says
    python3 installer/self_update.py --apply    install the newest release now
    python3 installer/self_update.py --back     return to the version before the last update
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import landing  # noqa: E402
import lock  # noqa: E402
import package  # noqa: E402
import releases  # noqa: E402

AGE_HOURS = 24  # other people's machines wait a day, so that a bad release can be pulled
MODES = ("notify", "auto", "off")


def state_file() -> Path:
    return plat.state_dir() / "update.json"


def read_state() -> dict:
    """``previous``: the commit before the last update. ``blocked`` and ``reason``: releases that were taken back here.
    ``told``: what the user has heard already."""
    try:
        data = json.loads(state_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(**facts) -> None:
    plat.atomic_write(state_file(), json.dumps({**read_state(), **facts}, indent=1) + "\n")


def _block(tag: str, why: str) -> None:
    remember(blocked=[*read_state().get("blocked", []), tag], reason=why)


def taken_back(root: Path) -> str:
    """The release above this version that does not stay here, and why ("" once a newer one is installed)."""
    seen = read_state()
    tag = releases.highest(root, seen.get("blocked", []))
    return f"{tag} was taken back here: {seen.get('reason', '')}" if tag else ""


def mode(root: Path = _ROOT) -> str:
    value = os.environ.get("AGENTIC_MERCY_UPDATE")
    if value is None:
        try:
            value = (json.loads((root / "settings.user.json").read_text(encoding="utf-8")).get("env") or {}).get("AGENTIC_MERCY_UPDATE")
        except (OSError, ValueError, AttributeError):
            value = None
    return value if value in MODES else "notify"


def _python(root: Path, *args: str, env: dict | None = None, timeout: int = 3600):
    return plat.run([plat.python_exe(), *args], cwd=root, env=env, timeout=timeout, stdin_devnull=True)


def _install(root: Path) -> None:
    _python(root, "install.py", "--headless", env={**os.environ, "AGENTIC_MERCY_RELOCATED": "1"})


def _last(cp) -> str:
    return ((cp.stdout or "").strip().splitlines() or (cp.stderr or "").strip().splitlines() or [f"rc={cp.returncode}"])[-1][:200]


def rehearse(root: Path, tag: str) -> str:
    """The new version in its own folder with an empty home: does it install, render and pass its doctor? "" = yes."""
    with tempfile.TemporaryDirectory(prefix="agentic-mercy-update-") as tmp:
        tree, home = Path(tmp) / "package", Path(tmp) / "home"
        home.mkdir()
        if package.git(root, "worktree", "add", "--detach", "--quiet", str(tree), tag, timeout=600).returncode != 0:
            return "git could not unpack it"
        try:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "AGENTIC_MERCY"))}
            env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"),
                       APPDATA=str(home / "AppData" / "Roaming"), AGENTIC_MERCY_SANDBOX="1")
            cp = _python(tree, "install.py", "--ci", env=env, timeout=1200)
            return "" if cp.returncode == 0 else "its rehearsal failed: " + _last(cp)
        finally:
            package.git(root, "worktree", "remove", "--force", str(tree))


def doctor_rows(root: Path) -> list[dict]:
    """The doctor's rows from a fresh process, so that it is the code on disk that answers."""
    cp = _python(root, "installer/doctor.py", "--json", timeout=900)
    try:
        return [r for r in json.loads(cp.stdout) if r["name"] and r["status"]]
    except (ValueError, KeyError, TypeError):
        return [{"name": "doctor", "status": "FAIL", "detail": f"gave no answer: {_last(cp)}"}]


def failing(root: Path) -> set[str]:
    return {r["name"] for r in doctor_rows(root) if r["status"] == "FAIL"}


def _settings_files(root: Path) -> list[Path]:
    return [root / "settings.json", root / "settings.user.json", plat.state_dir() / "settings.rendered.json"]


def _snapshot(root: Path) -> None:
    folder = plat.state_dir() / "before-update"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(mode=0o700)
    for f in _settings_files(root):
        if f.is_file():
            shutil.copy2(f, folder / f.name)


def _board_away(root: Path, commit: str) -> None:
    """A version from before the whiteboard knows nothing of it: its service, command, menu entry and server would lead to files that are gone.
    When the way back then stops half way, the next install pass sets the board up again."""
    if package.git(root, "cat-file", "-e", f"{commit}:installer/excalidraw_setup.py").returncode == 0:
        return
    import excalidraw_setup  # noqa: PLC0415
    import mcps  # noqa: PLC0415
    server = [("its server", lambda: mcps._switched_off("excalidraw", mcps.live().get("excalidraw"), "(?!)", dry_run=False))]
    for _what, go in excalidraw_setup.remove(plat.run) + server:
        with contextlib.suppress(OSError):  # what stays is no reason to stay on a version that somebody leaves
            go()


def _go_back(root: Path, commit: str, files=()) -> bool:
    """Not over a file somebody edited meanwhile; the old installer restores what it needs.
    ``files``: come back from the copy made before the update."""
    if package.edits(root):
        return False
    _board_away(root, commit)
    if landing.land(root, commit, package.head(root)):
        return False
    for f in files:
        if (saved := plat.state_dir() / "before-update" / f.name).is_file():
            shutil.copy2(saved, f)
    _install(root)
    return True


def back(root: Path) -> str:
    """The user's own wish, perhaps weeks later: what they set since then stays, and the release they left is not offered again."""
    seen = read_state()
    if not seen.get("previous") or seen["previous"] == package.head(root):
        return "there is no earlier version to go back to"
    left = f"v{package.version(root)}"
    if not _go_back(root, seen["previous"]):
        return "files were edited since the update, so nothing was changed"
    _block(left, "you went back from it")
    return "back on the version before the last update"


def apply(root: Path, tag: str, say=print) -> str:
    """Install ``tag``. Returns one line about how it ended."""
    if why := rehearse(root, tag):
        _block(tag, why)
        return f"{tag} was not installed, and there is nothing to do: {why}"
    before, old = failing(root), package.head(root)
    _snapshot(root)
    try:
        package.forward(root, package.git(root, "rev-parse", f"{tag}^{{commit}}").stdout.strip())
    except package.Refused as why:
        return f"{tag} was not installed: {why}"
    remember(previous=old)
    say(f"installing {tag}")
    _install(root)
    if not (new := ", ".join(sorted(failing(root) - before))):
        return f"updated to {tag}"
    _block(tag, f"these checks failed after it: {new}")
    if _go_back(root, old, _settings_files(root)):  # minutes old: nobody but the installer wrote into them since
        return f"{tag} broke {new} here, so this machine is back on the version before, and there is nothing to do"
    return f'{tag} broke {new} here and could not be taken back. Say "go back to the version before" (python3 {root / "installer" / "self_update.py"} --back)'


def look(root: Path = _ROOT, *, force: bool = False, say=print) -> str:
    """The daily question. "" when there is nothing to tell. The answer also stands on his screen (``hooks/lib/session_notices.py``),
    without a command in brackets: that is for Claude, which gets it too."""
    wish = "auto" if force else mode(root)
    if wish == "off" or not package.is_repo(root):
        return ""
    if not releases.keys(root).is_file():
        return "" if not force else "this version holds no release key, so it cannot check one; pull your clone and run its installer"
    if not releases.fetch(root):
        return "" if not force else "could not reach the repository, or a release tag was moved; nothing was changed"
    seen = read_state()
    tag = releases.newest(root, seen.get("blocked", []))
    if not tag:
        return "" if not force else taken_back(root) or f"version {package.version(root)} is the newest"
    why = releases.problem(root, tag)
    if why or (wish == "auto" and not force and releases.age_hours(root, tag) < AGE_HOURS):
        if not why or (seen.get("told") == f"{tag} {why}" and not force):
            return ""
        remember(told=f"{tag} {why}")
        return f'{tag} is there, but {why}. Nothing was changed; say "install the update" and Claude looks into it'
    if wish == "notify":
        if seen.get("told") == tag:
            return ""
        remember(told=tag)
        return f'{tag} is ready. Say "install the update" and Claude does it (python3 {root / "installer" / "self_update.py"} --apply)'
    return apply(root, tag, say)


def main(argv: list[str]) -> int:
    with lock.hold() as mine:
        if not mine:
            print(lock.BUSY)
            return 1
        said = back(_ROOT) if argv == ["--back"] else look(_ROOT, force=argv == ["--apply"])
        print(said or "nothing to do")
    return 0 if argv != ["--back"] or said.startswith("back") else 1


if __name__ == "__main__":
    import places  # noqa: PLC0415
    places.leave_project()
    raise SystemExit(main(sys.argv[1:]))
