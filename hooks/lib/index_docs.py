"""index_docs.py: brings a documentation index (jdocmunch) and the module graph (graphify) up to date. Both read the whole folder
again on every run, so a run starts only when a file really changed."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import coverage as cov
from . import platform as plat
from . import shards
from .index_run import BATCH_TIMEOUT_S, Damaged, Failed, Stop, engine, server_env
from .index_symbols import real

GRAPH_EVERY_S = 3600  # an update reads the whole graph again (20 to 60 s): at most hourly without a new commit


def signature(root: Path, files: list) -> str:
    """Changes with every added, changed, renamed or deleted file."""
    sums = hashlib.sha1(usedforsecurity=False)
    for f in sorted(files):
        try:
            at = (root / f).stat()  # size and inode too: two writes within one tick of the kernel clock carry one time stamp
            sums.update(f"{f}\0{at.st_mtime_ns}\0{at.st_size}\0{at.st_ino}\0".encode("utf-8", "replace"))
        except OSError:
            continue
    return sums.hexdigest()


def _whole(file: Path) -> bool:
    """Does this JSON file end where it should? After a power cut it can be empty or end anywhere."""
    try:
        with open(file, "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - 64))
            return f.read().rstrip().endswith(b"}")
    except OSError:
        return False


# --- documents ----------------------------------------------------------------------------------------------------------
def _store() -> Path:
    return Path(os.environ.get("DOC_INDEX_PATH") or Path.home() / ".doc-index") / "local"


def _summary(name: str) -> dict:
    try:
        return json.loads((_store() / f"{name}.summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def name_of(folder: Path) -> str:
    """The name of the index that `folder` has, else a free one. The engine takes letters, digits, `.`, `_` and `-`, refuses a
    second name for a folder, and gives one folder's index away when another folder asks for its name."""
    names = [p.name[:-len(".summary.json")] for p in _store().glob("*.summary.json")]
    owned = [n for n in names if real(_summary(n).get("source_root") or "/") == real(folder)]
    plain = re.sub(r"[^A-Za-z0-9._-]+", "-", folder.name).strip("-.") or "docs"
    if owned:
        return plain if plain in owned else sorted(owned)[0]
    return plain if plain not in names else re.sub(r"[^A-Za-z0-9._-]+", "-", cov.rc.repo_key(folder))


def drop(folder: Path) -> None:
    """Delete the index of `folder`, if it has one."""
    name = name_of(folder)
    if _summary(name):
        discard(f"local/{name}")


def discard(repo_id: str) -> bool:
    plat.run(["jdocmunch-mcp", "delete-index", "--repo", repo_id], timeout=120, stdin_devnull=True)
    return True


def answers(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=2).close()  # noqa: S310 - the owner's own http address
        return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False


def build(root: Path, folder: str, files: list, old: dict, save) -> None:
    """Bring the documentation index of `folder` ("" is the whole repository) up to date."""
    base, commit, now = root / folder if folder else root, cov.head(root), signature(root, files)
    name = name_of(base)
    record = {**old, "head": commit, "built_at": int(time.time())}
    if not (_summary(name) and _whole(_store() / f"{name}.json") and old.get("signature") == now):
        vectors = (_store() / f"{name}.embeddings.jsonl").is_file()  # a first embedding of a large set takes hours
        if vectors and not answers(plat.ollama_url()):
            raise Stop("the embedding service does not answer; an update now would drop the vectors of changed sections")
        # Without JSON: in a repository with 5,300 notes, 277 fixtures and lock files were two thirds of the index and the first hits of
        # most searches, and one `\ud800` in one of them made every later update fail.
        out = engine("jdocmunch", ["jdocmunch-mcp", "index-local", "--path", str(base), "--name", name, "--no-ai-summaries",
                                   "--max-files", str(2 * shards.DOCS_MAX), "--extra-ignore-pattern", "graphify-out/**", "--extra-ignore-pattern", "*.json",
                                   *([] if vectors else ["--embeddings", "off"])], server_env("jdocmunch"), 300 + len(files) // 10)
        said = json.loads(out)
        if not said.get("success"):  # its exit code is 0 all the same
            why, other = str(said.get("error") or said.get("hint") or said)[:400], str(said.get("established_handle") or "")
            if other and not _summary(other.removeprefix("local/")):  # this folder has an index, and its summary cannot be read
                raise Damaged(why, other)
            if re.search(r"\(char \d+\)$", why):  # the place where its own file ends too early
                raise Damaged(why, f"local/{name}")
            raise Failed(why)
        held = sum(n for ext, n in (_summary(name).get("doc_types") or {}).items() if ext in shards.DOC_EXTENSIONS)
        record.update(repo_id=f"local/{name}", on_disk=len(files), indexed=min(held, len(files)), signature=now,
                      refused=0 if said.get("truncated") else max(0, len(files) - held))  # it skips folders of some names
    save(record)


# --- the module graph ---------------------------------------------------------------------------------------------------
def graphify_env(**extra) -> dict:
    """An upgraded graphify replaces the owner's `skills/graphify/` on its first command unless the first switch is set. Without the
    second one it starts itself again with `-m graphify`, which takes a folder of that name in the working folder."""
    return {**os.environ, "GRAPHIFY_NO_AUTO_REFRESH": "1", "PYTHONHASHSEED": "0", **extra}


def _keep_out_of_git(root: Path) -> None:
    """A folder of ours in his repository stays out of `git status` and `git add -A`, without a change in a tracked file."""
    git = ["git", "--no-optional-locks", "-C", str(root)]
    if plat.run([*git, "check-ignore", "-q", "--no-index", "graphify-out/graph.json"], timeout=60).returncode == 1:
        file = root / plat.run([*git, "rev-parse", "--git-path", "info/exclude"], timeout=60).stdout.strip()
        file.parent.mkdir(exist_ok=True)
        plat.append_line(file, b"\ngraphify-out/\n")


def _link_in(out: Path) -> str:
    """The first link at or below `graphify-out`, or "". The engine makes none. A clone can bring some, and the engine writes through them to wherever they lead."""
    below = (os.path.join(folder, name) for folder, dirs, names in os.walk(out) for name in (*dirs, *names))
    found = next((p for p in (str(out), *([] if out.is_symlink() else below)) if os.path.islink(p)), "")
    return os.path.relpath(found, out.parent).replace(os.sep, "/") if found else ""


def graph(root: Path, files: list, old: dict) -> None:
    file = root / "graphify-out" / "graph.json"
    commit, now, there = cov.head(root), signature(root, files), _whole(file)
    if file.is_file() and not there:
        old = {}
    young = time.time() - old.get("built_at", 0) < GRAPH_EVERY_S
    if old.get("signature") == now and (there or young):
        cov.save(root, "graphify", {**old, "head": commit})
        return
    if there and young and old.get("head") == commit:
        return
    if link := _link_in(file.parent):
        cov.save(root, "graphify", {})
        raise Failed(f"{link} is a link, and the graph would be written to where it leads")
    _keep_out_of_git(root)
    workers = max(2, min(4, (os.cpu_count() or 4) // 3))
    for again in (True, False):
        try:
            engine("graphify", ["graphify", "update", str(root)], graphify_env(GRAPHIFY_MAX_WORKERS=str(workers)), 300 + len(files) // 4,
                   2 * BATCH_TIMEOUT_S)
            break
        except Failed as exc:  # it cannot read its own file any more, and does not start over by itself
            if not again or not re.search(r"for incremental merge: .*\(char \d+\)", str(exc)):
                raise
            file.unlink()
    cov.save(root, "graphify", {"head": commit, "built_at": int(time.time()), "signature": now})
