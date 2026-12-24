"""landing.py: brings a checkout to another commit while sessions are open and start its hooks all the time.

git deletes a file before it writes the new one. A hook whose script is missing at that moment ends with 2, Claude Code reads 2
as "block", and the user's prompt or the call is lost. So the new files are written aside first and moved in with one rename
each, the hooks last and together. Pure standard library.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

_HOOKS = Path(__file__).resolve().parents[1] / "hooks"
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))
from lib import platform as plat  # noqa: E402

GIT = ("git", "-c", "core.autocrlf=false", "-c", "core.longpaths=true")
SPARE_MB = 20


def git(root: Path, *args: str, timeout: int = 300, env: dict | None = None, repo: Path | None = None):
    """``repo``: the .git folder, while it does not lie in ``root`` yet."""
    if repo:
        env = {**(env or os.environ), "GIT_DIR": str(repo), "GIT_WORK_TREE": str(root)}
    return plat.run([*GIT, "-C", str(root), *args], timeout=timeout, env=env)


def _names(root: Path, command: str, *args: str) -> list[str]:
    return [n for n in (git(root, command, "-z", "--name-only", *args).stdout or "").split("\0") if n]


def _sizes(root: Path, commit: str, repo: Path | None) -> dict[str, int]:
    rows = (r.partition("\t") for r in (git(root, "ls-tree", "-r", "-l", "-z", commit, repo=repo).stdout or "").split("\0") if r)
    return {name: int(size) if (size := meta.split()[3]).isdigit() else 0 for meta, _, name in rows}


def in_the_way(root: Path, old: str, commit: str) -> list[str]:
    """Files the user has where ``commit`` brings a new one: ``land`` writes over them."""
    return [n for n in _names(root, "diff", "--no-renames", "--diff-filter=A", old, commit) if (root / n).is_file()]


def hooks_last(name: str) -> tuple:
    return name.startswith("hooks/"), name == "hooks/dispatch.py"


def _unpack(root: Path, commit: str, names: list[str], folder: Path, repo: Path | None) -> Path:
    env, files = {**os.environ, "GIT_INDEX_FILE": str(folder / "index")}, folder / "files"
    steps = [["read-tree", commit]]
    for i in range(0, len(names), 100):  # Windows takes 32,000 characters
        steps.append(["checkout-index", "--quiet", f"--prefix={files.as_posix()}/", "--", *names[i:i + 100]])
    if any(git(root, *step, env=env, repo=repo).returncode for step in steps):
        raise OSError("git could not unpack the new files")
    return files


def land(root: Path, commit: str, old: str = "", repo: Path | None = None) -> str:
    """The files of ``commit`` in place of those of ``old`` (empty: there was no commit before). Edits are overwritten, so
    the caller has looked for them. "" when it is done, else what git said. Without room on the disk nothing is touched: git
    would delete files and leave new ones empty. ``repo``: see ``git``."""
    sizes, gone = _sizes(root, commit, repo), []
    fresh = list(sizes)
    if old:
        fresh, gone = (_names(root, "diff", "--no-renames", f"--diff-filter={kind}", old, commit) for kind in "dD")
    need, free = (sum(sizes.get(name, 0) for name in fresh) >> 20) + SPARE_MB, shutil.disk_usage(root).free >> 20
    if free < need:
        return f"the disk is too full: {need} MB needed, {free} MB free"
    try:
        with tempfile.TemporaryDirectory(prefix="landing-", dir=repo or root / ".git", ignore_cleanup_errors=True) as tmp:
            files = _unpack(root, commit, fresh, Path(tmp), repo)
            for name in sorted(fresh, key=hooks_last):
                try:
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    plat.replace_file(files / name, root / name)
                except OSError:
                    pass  # a folder stands where a file comes, or the file is in use: git tries it at the end
        git(root, "reset", "--mixed", "--quiet", commit, repo=repo)
        # git 2.34 leaves no file times in the index after a quiet reset, and the --hard below would write every file anew
        git(root, "update-index", "-q", "--refresh", repo=repo)
        for name in gone:
            (root / name).unlink(missing_ok=True)
            drop_empty((root / name).parent, root)
    except OSError:
        pass  # nothing was moved: git does it all
    cp = git(root, "reset", "--hard", "--quiet", commit, timeout=900, repo=repo)
    return "" if cp.returncode == 0 else ((cp.stderr or "").strip().splitlines() or ["git reset failed"])[-1][:300]


def drop_empty(folder: Path, root: Path) -> None:
    """``folder`` and those above it, as long as only byte code is left in them."""
    while folder != root and folder.is_dir():
        cache = folder / "__pycache__"
        if [p for p in folder.iterdir() if p != cache]:
            return
        shutil.rmtree(folder, ignore_errors=True)
        folder = folder.parent
