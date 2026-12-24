#!/usr/bin/env python3
"""
vendor_skill.py: copy third-party skills from hooks/skills-sources.json at a pinned commit.

  vendor_skill.py <name> [--ref R]   fetch the pinned ref, copy subpath to skills/<name>/, apply the
                                     entry's changes, write .vendored.json and the R10 baseline
  vendor_skill.py --all              every entry at its pinned ref
  vendor_skill.py --all --check      pinned against on disk against upstream. Exit 1 on local DRIFT.
                                     BEHIND means that this skill's own folder changed upstream; MOVED(repo)
                                     that only other parts did; GONE that upstream no longer has the folder.

A name with a slash (`mongoose-patterns/references/mongodb`) puts files into a skill of our own.
Clones live in .cache/vendor/ (ignored by git). Needs git, and PyYAML for frontmatter changes. Nothing
from a fetched tree is ever run.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import skills_lib as sl

SOURCES = sl.HOOKS_DIR / "skills-sources.json"
CACHE = sl.CLAUDE_DIR / ".cache" / "vendor"
MARKER = ".vendored.json"
_SHA = re.compile(r"^[0-9a-f]{40}$")


def load_sources() -> dict:
    """The entries, with `prepend_body: "@name"` replaced by that text of `_texts`."""
    data = json.loads(SOURCES.read_text(encoding="utf-8"))
    texts = data.get("_texts") or {}
    out = {k: dict(v) for k, v in data.items() if not k.startswith("_") and isinstance(v, dict)}
    for entry in out.values():
        body = entry.get("prepend_body")
        if isinstance(body, str) and body.startswith("@"):
            entry["prepend_body"] = texts[body[1:]]
    return out


def _git(*args: str, cwd: Path | None = None) -> str:
    # autocrlf off: Git for Windows' system default (true) would check the files out as CRLF and change every hash
    return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, timeout=300).stdout.strip()


def _slug(repo: str, ref: str) -> str:
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/?$", repo)
    base = f"{m.group(1)}__{m.group(2)}" if m else re.sub(r"\W+", "_", repo)
    return f"{base}@{ref[:12]}"


def fetch(repo: str, ref: str, sparse: str | None = None) -> tuple[Path, str]:
    """Shallow checkout of repo@ref in the cache; returns (dir, commit sha). ``sparse``: only this folder and
    the files in the root (for repositories that are far larger than the skill)."""
    # "cone:" in the name: a clone made without cone mode lacks the root files and must not be used again
    dest = CACHE / (_slug(repo, ref) + (f"-{hashlib.sha256(f'cone:{sparse}'.encode()).hexdigest()[:8]}" if sparse else ""))
    if (dest / ".git").is_dir():
        return dest, _git("rev-parse", "HEAD", cwd=dest)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    _git("init", "-q", cwd=tmp)
    _git("remote", "add", "origin", repo, cwd=tmp)
    if sparse:
        _git("config", "core.sparseCheckoutCone", "true", cwd=tmp)  # the default only since git 2.37
        _git("sparse-checkout", "set", sparse, cwd=tmp)
    _git("fetch", "-q", "--depth", "1", *(["--filter=blob:none"] if sparse else []), "origin",
         ref if _SHA.match(ref) else f"refs/tags/{ref}", cwd=tmp)
    _git("checkout", "-q", "FETCH_HEAD", cwd=tmp)
    tmp.rename(dest)
    return dest, _git("rev-parse", "HEAD", cwd=dest)


# --------------------------------------------------------------------------- #
# our changes to an upstream copy
# --------------------------------------------------------------------------- #
def _deep_merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        elif v is None:
            base.pop(k, None)
        else:
            base[k] = v
    return base


def _split_fm(text: str) -> tuple[str, str]:
    m = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, re.DOTALL)
    if not m:
        raise ValueError("SKILL.md has no frontmatter")
    return m.group(1), text[m.end():]


def apply_overrides(skill_md: Path, overrides: dict, prepend: str, append: str = "") -> None:
    if not overrides and not prepend and not append:
        return  # leave upstream bytes untouched
    fm_text, body = _split_fm(skill_md.read_text(encoding="utf-8"))
    if overrides:
        import yaml  # required only on this write path
        fm = yaml.safe_load(fm_text) or {}
        _deep_merge(fm, json.loads(json.dumps(overrides)))
        fm_text = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=10**6).rstrip("\n")
    if prepend:
        body = "\n" + prepend.rstrip("\n") + "\n\n" + body.lstrip("\n")
    if append:
        body = body.rstrip("\n") + "\n\n" + append.rstrip("\n") + "\n"
    skill_md.write_text(f"---\n{fm_text}\n---\n{body}", encoding="utf-8", newline="\n")


def apply_patches(root: Path, patches: list) -> None:
    for p in patches or []:
        f = root / p["file"]
        text = f.read_text(encoding="utf-8")
        if p["find"] not in text:
            raise ValueError(f"patch target not found in {f}: {p['find'][:60]!r}")
        f.write_text(text.replace(p["find"], p["replace"]), encoding="utf-8", newline="\n")


def apply_split(root: Path, parts: list) -> None:
    """Move each part of SKILL.md, from the heading ``at`` to the heading ``until`` (or the end), into the file
    ``to`` and leave a pointer in its place. A skill is cut after 5,000 tokens when a session is compacted."""
    skill_md = root / "SKILL.md"
    text = skill_md.read_text(encoding="utf-8")
    for part in parts:
        head, found, rest = text.partition(f"\n{part['at']}\n")
        moved, until, tail = rest.partition(f"\n{part['until']}\n") if part.get("until") else (rest, "", "")
        if not found or (part.get("until") and not until):
            raise ValueError(f"split heading not found: {part['at']!r} .. {part.get('until')!r}")
        titles = "; ".join(t.strip() for t in re.findall(r"^##{1,2} +(.+)$", moved, re.M))
        (root / part["to"]).write_text(f"{part['at']}\n{moved.rstrip()}\n", encoding="utf-8", newline="\n")
        text = (f"{head}\n{part['at']}\n\nRead `{part['to']}` for this part{f' ({titles})' if titles else ''}.\n"
                f"{until}{tail}")
    skill_md.write_text(text, encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- #
# vendor
# --------------------------------------------------------------------------- #
class RefMoved(RuntimeError):
    """The pinned ref (a tag) now resolves to another commit than the one vendored."""


def vendor(name: str, entry: dict, ref: str | None = None) -> str:
    """Vendor ``name`` at ``ref`` (default: the sources entry's). Without an explicit ``ref``, a ref
    that resolves to a different sha than the marker recorded raises ``RefMoved`` and changes nothing:
    a moved tag is upstream code nobody reviewed."""
    explicit = ref is not None
    ref = ref or entry["ref"]
    subpath = entry.get("subpath", ".")
    src_root, sha = fetch(entry["repo"], ref, subpath) if entry.get("sparse") else fetch(entry["repo"], ref)
    old = _marker(name)  # read before the tree is replaced: an unchanged sha keeps its vendored_at
    if not explicit and old.get("ref") == ref and old.get("sha") and old["sha"] != sha:
        raise RefMoved(f"{name}: {entry['repo']}@{ref} moved {old['sha'][:12]} -> {sha[:12]}; "
                       f"review upstream, then: vendor_skill.py {name} --ref {ref}")
    src = (src_root / subpath).resolve()
    is_skill = "/" not in name
    if not (src / "SKILL.md").is_file() if is_skill else not src.is_dir():
        raise FileNotFoundError(f"{name}: nothing to vendor at {subpath} in {entry['repo']}@{ref}")
    dst = sl.SKILLS_DIR / name
    # Build in a staging dir and swap only when the bytes differ, so an unchanged skill keeps every mtime.
    # Staging sits in .cache/ (ignored by git, same filesystem for os.replace).
    stage_dir = sl.SKILLS_DIR.parent / ".cache" / "vendor-staging"
    stage_dir.mkdir(parents=True, exist_ok=True)
    flat = name.replace("/", "__")
    staged, prev = stage_dir / flat, stage_dir / f"{flat}.old"
    _remove(staged)
    shutil.copytree(src, staged, symlinks=False,
                    ignore=shutil.ignore_patterns(".git", ".git-upstream", ".gitmodules"))
    for rel in entry.get("prune", []) or []:
        _remove(staged / rel)
    for gp in list(staged.rglob(".git*")):  # .gitignore/.gitattributes etc.
        _remove(gp)
    for rel, to in (entry.get("rename") or {}).items():
        os.replace(staged / rel, staged / to)
    for rel in entry.get("license_files", []) or []:  # repo-root LICENSE/NOTICE sit outside subpath
        shutil.copy2(src_root / rel, staged / Path(rel).name)
    apply_patches(staged, entry.get("patches"))
    if is_skill:
        apply_overrides(staged / "SKILL.md", entry.get("frontmatter_overrides") or {},
                        entry.get("prepend_body") or "", entry.get("append_body") or "")
        if entry.get("split"):
            apply_split(staged, entry["split"])
    stamp = old.get("vendored_at") if old.get("sha") == sha and old.get("vendored_at") else \
        dt.date.today().isoformat()
    (staged / MARKER).write_text(json.dumps({
        "repo": entry["repo"], "ref": ref, "sha": sha, "vendored_at": stamp,
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    runtime = entry.get("runtime_paths") or []
    if dst.is_dir() and not dst.is_symlink() and tree_digest(staged, runtime) == tree_digest(dst, runtime):
        _remove(staged)
        return sha
    _remove(prev)
    dst.parent.mkdir(parents=True, exist_ok=True)
    carried: list[str] = []
    try:
        if runtime and dst.is_dir() and not dst.is_symlink():
            _carry_runtime(dst, staged, runtime, carried)
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        elif dst.exists():
            os.replace(dst, prev)
        os.replace(staged, dst)
    except OSError:  # e.g. a file held open on Windows: put the old tree and its runtime files back
        if prev.exists() and not dst.exists():
            os.replace(prev, dst)
        for rel in reversed(carried):
            if (staged / rel).exists() or (staged / rel).is_symlink():
                (dst / rel).parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged / rel, dst / rel)
        raise
    _remove(prev)
    return sha


def _remove(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p, ignore_errors=True)
    elif p.exists() or p.is_symlink():
        p.unlink()


def _carry_runtime(old: Path, new: Path, patterns, carried: list[str]) -> None:
    """Move the old tree's runtime files (skills-sources ``runtime_paths``: downloads, caches, the user's
    own state; symlinks such as a venv's bin/python as links) into the new tree before the swap; the
    user's copy wins over the upstream one. ``carried`` collects the rel paths for a rollback."""
    for p in sorted(old.rglob("*")):
        rel = p.relative_to(old).as_posix()
        if (p.is_file() or p.is_symlink()) and sl.is_runtime(rel, patterns):
            (new / rel).parent.mkdir(parents=True, exist_ok=True)
            os.replace(p, new / rel)
            carried.append(rel)


def tree_digest(root: Path, ignore=()) -> str:
    """sha256 over sorted (relpath, exec bit, sha256 of bytes) of every file and every dir name.
    ``ignore`` = runtime_paths globs: those files drop out; so do the R10 volatiles (__pycache__, *.pyc),
    which a skill's own scripts create when they run."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        rel_s = p.relative_to(root).as_posix()
        if ignore and sl.is_runtime(rel_s, ignore):
            continue
        if p.suffix in sl._HASH_EXCLUDE_SUFFIX or sl._HASH_EXCLUDE_DIRS.intersection(p.relative_to(root).parts):
            continue
        rel = rel_s.encode("utf-8")
        if p.is_file():
            h.update(b"F" + rel + b"\0" + bytes([bool(p.stat().st_mode & 0o111)]) +
                     hashlib.sha256(p.read_bytes()).digest())
        elif p.is_dir() and not ignore:  # shortcut: runtime dirs (library/me/) would differ, so a skill with
            h.update(b"D" + rel + b"\0")  # runtime_paths skips dir names; empty upstream dirs go unseen.
    return h.hexdigest()


def _marker(name: str) -> dict:
    try:
        return json.loads((sl.SKILLS_DIR / name / MARKER).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def write_provenance(sources: dict, vendored: set[str]) -> None:
    """hooks/skills-provenance.json: the hash of each copy as we wrote it. Only a skill that was just vendored gets a new
    hash, so a hand edit stays visible until its change is in skills-sources.json."""
    path = sl.HOOKS_DIR / "skills-provenance.json"
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        old = {}
    out: dict = {"_meta": {"written_by": "scripts/vendor_skill.py", "checked_by": "scripts/validate_skills.py"}}
    for name in sorted(sources):
        if name in vendored:
            mark = _marker(name)
            out[name] = {"ref": mark["ref"], "sha": mark["sha"],
                         "baselineHash": sl.dir_content_hash(sl.SKILLS_DIR / name, ignore=sl.runtime_paths(name))}
        elif name in old:
            out[name] = old[name]
    if out != old:
        path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #
def _vkey(tag: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", tag)]


def _remote(repo: str, cache: dict) -> dict:
    if repo not in cache:
        try:
            out = _git("ls-remote", "--tags", "--heads", repo)
        except (subprocess.SubprocessError, OSError):
            cache[repo] = {}
            return cache[repo]
        tags, head = [], ""
        for line in out.splitlines():
            sha, ref = line.split("\t", 1)
            if ref.startswith("refs/tags/") and not ref.endswith("^{}"):
                tags.append(ref[len("refs/tags/"):])
            elif ref in ("refs/heads/main", "refs/heads/master"):
                head = sha
        cache[repo] = {"tag": max(tags, key=_vkey) if tags else "", "head": head}
    return cache[repo]


def folder_blobs(repo: str, ref: str, subpath: str, prune=()) -> dict[str, str]:
    """{path below subpath: blob id} at ``ref``, without the pruned parts. Fetches the commit and the trees of this
    folder only (``tree:0``): seconds instead of a minute on a large repository, and nothing for a commit we have."""
    bare = CACHE / (_slug(repo, "trees") + ".git")
    if not bare.is_dir():
        bare.mkdir(parents=True)
        _git("init", "-q", "--bare", cwd=bare)
        _git("remote", "add", "origin", repo, cwd=bare)
        _git("config", "remote.origin.promisor", "true", cwd=bare)
        _git("config", "remote.origin.partialclonefilter", "tree:0", cwd=bare)
    name = f"refs/seen/{ref}"
    try:
        _git("rev-parse", "-q", "--verify", name, cwd=bare)
    except subprocess.CalledProcessError:
        _git("fetch", "-q", "--depth", "1", "--filter=tree:0", "origin",
             f"{ref if _SHA.match(ref) else f'refs/tags/{ref}'}:{name}", cwd=bare)
    out, base = {}, "" if subpath in ("", ".") else subpath.strip("/") + "/"
    for line in _git("ls-tree", "-r", name, *([base] if base else []), cwd=bare).splitlines():
        meta, path = line.split("\t", 1)
        rel = path[len(base):] if path.startswith(base) else None
        if rel is None or Path(rel).name.startswith(".git") or any(rel == p or rel.startswith(p + "/") for p in prune):
            continue
        out[rel] = meta.split()[2]
    return out


def upstream_state(entry: dict, newest: str) -> str:
    """How the entry's own folder at ``newest`` compares with the pin."""
    if not newest or newest == entry["ref"]:
        return "OK"
    sub, prune = entry.get("subpath", "."), entry.get("prune") or []
    try:
        now = folder_blobs(entry["repo"], newest, sub, prune)
        if not now:
            return "GONE"
        return "MOVED(repo)" if now == folder_blobs(entry["repo"], entry["ref"], sub, prune) else "BEHIND"
    except (subprocess.SubprocessError, OSError):
        return "?"


def check(sources: dict) -> int:
    prov = {}
    try:
        prov = json.loads((sl.HOOKS_DIR / "skills-provenance.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    cache: dict = {}
    drift = 0
    width = max([len(n) for n in sources] + [20])
    print(f"{'skill':{width}} {'pinned':14} {'on-disk':14} {'newest':14} status")
    for name, e in sorted(sources.items()):
        ref, disk = e["ref"], _marker(name).get("ref", "-")
        rem = _remote(e["repo"], cache)
        newest = rem.get("head" if _SHA.match(ref) else "tag", "")
        base = (prov.get(name) or {}).get("baselineHash")
        if disk != ref or (sl.SKILLS_DIR / name).is_symlink():
            status, drift = "DRIFT", drift + 1
        elif base and sl.dir_content_hash(sl.SKILLS_DIR / name, ignore=sl.runtime_paths(name)) != base:
            status, drift = "DRIFT(edited)", drift + 1
        else:
            status = upstream_state(e, newest)
        short = lambda r: r[:12] if _SHA.match(r) else r  # noqa: E731
        print(f"{name:{width}} {short(ref):14} {short(disk):14} {short(newest or '?'):14} {status}")
    print(f"\n{len(sources)} vendored, {drift} drift")
    return 1 if drift else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", nargs="?")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--ref")
    a = ap.parse_args()
    sources = load_sources()
    if a.check:
        return check(sources if a.all or not a.name else {a.name: sources[a.name]})
    names = sorted(sources) if a.all else [a.name] if a.name else []
    if not names:
        ap.error("give a skill name or --all")
    unknown = [n for n in names if n not in sources]
    if unknown:
        ap.error(f"not in skills-sources.json: {unknown}")
    if a.ref and len(names) != 1:
        ap.error("--ref needs exactly one skill")
    moved = []
    for n in names:
        try:
            sha = vendor(n, sources[n], a.ref)
        except RefMoved as exc:  # the others still vendor; this one waits for a review
            print(f"WARN {exc}")
            moved.append(n)
            continue
        print(f"vendored {n} @ {a.ref or sources[n]['ref']} ({sha[:12]})")
    names = [n for n in names if n not in moved]
    if not names:
        return 1
    write_provenance(sources, set(names))
    return 1 if moved else 0  # the daily job reports the WARN line


if __name__ == "__main__":
    sys.exit(main())
