"""package.py: the package's own files in ~/.claude: the first copy, and every later version.

A machine that has the package under git is only ever moved forward through git: fast-forward, or not at all. Edits on
that machine are never overwritten; with edits, or with commits of its own, nothing changes and the message says why.
The first install puts the files over a user's own ``~/.claude`` and keeps each file it replaces in one folder under
``backups/``. A source without git (a downloaded ZIP), or a ``~/.claude`` the user keeps in a repository of their own, is
copied with a list of hashes, so that a later copy knows which files the user edited. Pure standard library.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path, PurePosixPath

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import landing  # noqa: E402
import receipt  # noqa: E402
from landing import GIT, git  # noqa: E402

# version 5 wrote these tracked files on every machine by itself: a difference there is not the user's edit
GENERATED_BY_V5 = {"hooks/skills-index.json", "hooks/skills-provenance.json", "hooks/trigger-floor.json", "library/INDEX.json",
                   "skills/mcp-usage-standards/references/mcp-inventory.md"}
_SKIP = {".git", "__pycache__", "node_modules", ".venv", ".pytest_cache"}


class Refused(Exception):
    """Nothing was changed; the text says what stands in the way."""


def head(root: Path) -> str:
    return (git(root, "rev-parse", "HEAD").stdout or "").strip() if (root / ".git").exists() else ""


def version(root: Path) -> str:
    try:
        return str(json.loads((root / "installer" / "manifest.json").read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError):
        return ""


def is_repo(root: Path) -> bool:
    """``root`` is a checkout of this package (not a repository the user keeps their own ~/.claude in)."""
    return bool(head(root)) and git(root, "cat-file", "-e", "HEAD:installer/manifest.json").returncode == 0


def edits(root: Path) -> list[str]:
    """Tracked files with changes on this machine."""
    out = git(root, "status", "--porcelain", "-z", "--untracked-files=no").stdout or ""
    names, parts = [], [p for p in out.split("\0") if p]
    while parts:
        row = parts.pop(0)
        names.append(row[3:])
        if row[0] in "RC" and parts:
            parts.pop(0)  # the old name of a rename
    return names


def drop_generated(root: Path) -> None:
    mine = [f for f in edits(root) if f in GENERATED_BY_V5]
    if mine:
        git(root, "checkout", "--", *mine)


def _numbers(v: str) -> tuple:
    return tuple(int(x) for x in v.split(".") if x.isdigit())


def forward(root: Path, commit: str) -> None:
    """Fast-forward ``root`` to ``commit`` (already fetched)."""
    if git(root, "merge-base", "--is-ancestor", commit, "HEAD").returncode == 0:
        return
    drop_generated(root)
    if changed := edits(root):
        raise Refused(f"{root} has changes of its own in {len(changed)} file(s), for example {changed[0]}. Commit or undo them, "
                      "then run this again. Nothing was changed.")
    if git(root, "merge-base", "--is-ancestor", "HEAD", commit).returncode != 0:
        raise Refused(f"{root} has commits that this version does not contain. Merge them first. Nothing was changed.")
    here = head(root)
    if why := landing.land(root, commit, here):
        landing.land(root, here, commit)
        raise Refused(f"git could not move {root} forward: {why}. The version before is in place.")


def _backup_folder(target: Path) -> Path:
    return target / "backups" / f"replaced-{time.strftime('%Y%m%dT%H%M%S')}"


def _keep(target: Path, rel: str, folder: Path) -> None:
    if not folder.exists():  # noted before the first copy: the uninstaller has to find it however this run ends
        receipt.add("backup", folder.name, path=str(folder))
    if (target / rel).is_symlink():
        receipt.add("link", rel, to=os.readlink(target / rel))
    (folder / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target / rel, folder / rel)


def _blobs(src: Path, commit: str = "HEAD") -> dict[str, str]:
    """{path: blob hash} of everything in a commit of the source ({} when it has no such commit)."""
    rows = [r for r in (git(src, "ls-tree", "-r", "-z", commit).stdout or "").split("\0") if r]
    return {name: meta.split()[2] for meta, _, name in (r.partition("\t") for r in rows)}


def _blob(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's own name for a file


def _first_checkout(src: Path, target: Path, say) -> None:
    """The user's files that we replace go to the backup folder, then git writes exactly the committed bytes. Over a copy
    of an older version without git, files of that version nobody edited are not the user's: they are just replaced, and
    those the new version no longer has go away (old agents and skills would still be offered). ``.git`` comes in last: until
    then the next run begins again, however this one ended."""
    folder, kept, new = _backup_folder(target), 0, _blobs(src)
    if shut := next((d for d in sorted({(target / rel).parent for rel in new}) if not _can_write(d)), None):
        raise Refused(f"No right to write into {shut}. Nothing was changed.")
    for left in target.glob(".git-new-*"):
        shutil.rmtree(left, ignore_errors=True)
    old = _blobs(src, f"v{version(target)}") if version(target) else {}
    gone = [rel for rel, blob in old.items() if rel not in new and (target / rel).is_file() and _blob(target / rel) == blob]
    tmp = target / f".git-new-{os.getpid()}"
    try:
        cp = plat.run([*GIT, "clone", "--quiet", "--no-checkout", "--no-hardlinks", str(src), str(tmp)], timeout=900)
        if cp.returncode != 0:
            raise Refused(f"git clone failed: {(cp.stderr or '').strip()[-200:]}. Nothing was changed.")
        if origin := (git(src, "remote", "get-url", "origin").stdout or "").strip():
            git(tmp, "remote", "set-url", "origin", origin)
        _unfold(src, target, say)
        for rel, blob in new.items():
            if (target / rel).is_file() and _blob(target / rel) not in (blob, old.get(rel)):
                _keep(target, rel, folder)
                kept += 1
        if kept:
            say(f"kept {kept} of your files in {folder}")
        if why := landing.land(target, "HEAD", repo=tmp / ".git"):
            raise Refused(f"The files could not be written: {why}. When that is solved, run this again.")
        getattr(os, "sync", int)()  # a power cut now must not leave empty files beside a .git that calls them finished; Windows has no sync
        os.replace(tmp / ".git", target / ".git")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for rel in gone:
        (target / rel).unlink()
        landing.drop_empty((target / rel).parent, target)


def _can_write(folder: Path) -> bool:
    while not folder.exists():
        folder = folder.parent
    return os.access(folder, os.W_OK)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _files(src: Path) -> list[str]:
    if (src / ".git").exists():
        return list(_blobs(src))
    out = []
    for folder, dirs, names in os.walk(src):
        dirs[:] = [d for d in dirs if d not in _SKIP]
        out += [(Path(folder) / n).relative_to(src).as_posix() for n in names]
    return out


def _plain_copy(src: Path, target: Path, say) -> None:
    known = (receipt.get("files", "package") or {}).get("sha256") or {}
    folder, kept, now = _backup_folder(target), 0, {}
    for rel in sorted(_files(src), key=landing.hooks_last):
        a, b = src / rel, target / rel
        now[rel] = _sha(a)
        if b.is_file() and _sha(b) not in (now[rel], known.get(rel)):
            _keep(target, rel, folder)
            kept += 1
        b.parent.mkdir(parents=True, exist_ok=True)
        if b.exists() and not os.access(b, os.W_OK):
            b.chmod(0o644)
        part = b.with_name(f".{b.name}.{os.getpid()}")  # a session may start this hook right now
        shutil.copyfile(a, part)  # not copy2: a ZIP from a browser marks every file on Windows
        shutil.copymode(a, part)
        plat.replace_file(part, b)
    for rel in set(known) - set(now):  # no longer part of the package, and not edited here
        if (target / rel).is_file() and _sha(target / rel) == known[rel]:
            (target / rel).unlink()
            landing.drop_empty((target / rel).parent, target)
    receipt.add("files", "package", sha256=now)
    if kept:
        say(f"kept {kept} of your files in {folder}")


def inside(link_to: str, name: str) -> str:
    """Where ``name`` lies behind a linked folder, seen from inside a real folder in the place of that link."""
    return os.path.join(link_to if os.path.isabs(link_to) else os.path.join("..", link_to), name)


def _unfold(src: Path, target: Path, say) -> None:
    """A folder of the package that is a link here, mostly into somebody's dotfiles, becomes a real folder with a link to each thing
    of theirs; the uninstaller folds it again. git would replace the link with a folder of its own, and their skills and
    agents would be gone from Claude Code; a hook of theirs whose file is missing blocks every session."""
    for name in sorted({str(f) for rel in _files(src) for f in PurePosixPath(rel).parents if f.name}):  # outer folders first
        link = target / name
        if not link.is_symlink() or not link.is_dir():
            continue
        to, new = os.readlink(link), link.with_name(f".{link.name}.new")
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir()
        for thing in link.iterdir():
            (new / thing.name).symlink_to(inside(to, thing.name))
        receipt.add("folder", name, to=to)
        link.unlink()
        os.replace(new, link)
        say(f"{link} was a link to {to}; it is a folder now, with a link to each thing you have there")


def place(src: Path, target: Path, say=print) -> None:
    """Bring ``target`` to the version in ``src``."""
    target.mkdir(parents=True, exist_ok=True)
    have, new = version(target), version(src)
    if have and new and _numbers(new) < _numbers(have):
        raise Refused(f"{target} already runs version {have}; this folder holds {new}. Nothing was changed.")
    if is_repo(target):
        if not head(src):
            raise Refused(f"{target} is kept up to date through git, and {src} is a copy without git. Install from a clone "
                          "of the repository. Nothing was changed.")
        cp = git(target, "fetch", "--quiet", "--no-tags", str(src), "HEAD")
        if cp.returncode != 0:
            raise Refused(f"git fetch from {src} failed: {(cp.stderr or '').strip()[-200:]}")
        forward(target, head(src))
    elif head(src) and not (target / ".git").exists() and shutil.which("git"):
        _first_checkout(src, target, say)
    else:
        _unfold(src, target, say)
        _plain_copy(src, target, say)
    if is_repo(target):
        receipt.add("commit", head(target))


def only_here(root: Path) -> bool:
    """The repository in ``root`` holds commits or stashes that are neither ours nor on a server: work of the user."""
    ours = [c for c in receipt.of("commit") if git(root, "cat-file", "-e", c).returncode == 0]
    more = git(root, "rev-list", "--count", "HEAD", "--branches", "--not", "--remotes", "--tags", *ours)
    return (more.stdout or "").strip() != "0" or git(root, "rev-parse", "--quiet", "--verify", "refs/stash").returncode == 0
