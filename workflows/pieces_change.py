"""`pieces.py diff`: a change cut into parts for the readers of `review`, without what they have read already.

For each part three files lie in `<run>/review/`: `part-01.patch` for the reader, `part-01.tsv` with the files in it and their content at that moment,
and `part-01.json`, which the reader writes at the end. So the next run knows what was read, also when a fix changed some of the files since then.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import re
import sys
from pathlib import Path

from pieces_common import SKIP_FILE, TOOL_DIR, about_lines, common, cut, git, is_text, known_base, run_dir, short, strs, top_folder, write
from pieces_packages import braces, covers, load_packages, older, outside, owned

SECURITY = re.compile(r"\b(?:auth\w*|login|password|passwd|token|secret|credential|api[_-]?key|session|jwt|oauth|cookie|permission|role|tenant|csrf|cors|"
                      r"crypto|cipher|hmac|exec|eval|subprocess|innerHTML|dangerouslySetInnerHTML|readFile|writeFile|upload|redirect)\b", re.I)


def changed_files(root: Path, base: str, specs: list[str]) -> tuple[dict[str, int], set[str], list[str]]:
    """({path: changed lines}, the untracked ones, what was left out as binary or generated)."""
    changed, new, skipped = {}, set(), []
    for row in git(root, "diff", "--numstat", "--no-renames", "-z", base, "--", *specs, must=True).split("\0"):
        c = row.split("\t")
        if len(c) == 3 and c[2]:
            if c[0] == "-" or SKIP_FILE.search(c[2]):
                skipped.append(c[2])
            else:
                changed[c[2]] = int(c[0]) + int(c[1])
    if ".." not in base:  # a range such as main...HEAD has no uncommitted part
        for name in filter(None, git(root, "ls-files", "-o", "--exclude-standard", "-z", "--", *specs, must=True).split("\0")):
            if is_text(name) and about_lines(root / name):
                changed[name] = about_lines(root / name)
                new.add(name)
            else:
                skipped.append(name)
    return changed, new, sorted(skipped)


def only_owned(changed: dict[str, int], owns: list[str], given: set[str], before: set[str], skipped: list[str]) -> list[str]:
    """Keeps in `changed` what the packages own and what a reader was `given` in an earlier run. Returns what changed during the build and belongs to
    none: somebody else works here at the same time. No reader gets it, and the result names it."""
    nobody = []
    for name in sorted(changed):
        if name in given or any(o and covers(o, name) for o in owns):
            continue
        if name in before:
            skipped.append(f"{name} (was changed before the build)")
        elif "" in owns:  # a package that names no paths may have changed it
            continue
        else:
            nobody.append(name)
        del changed[name]
    return nobody


def content(path: Path) -> str:
    try:
        return hashlib.blake2b(path.read_bytes(), digest_size=8).hexdigest()
    except OSError:
        return "gone"


def files_in(listing: Path) -> dict[str, str]:
    """{file: its content at that moment} of one part."""
    return {n: c for c, n in (ln.split("\t", 1) for ln in listing.read_text(encoding="utf-8").splitlines() if "\t" in ln)}


def read_before(folder: Path, kind: str, now: dict[str, str]) -> tuple[set[str], list[dict], int]:
    """(files that a finished reader saw as they are now, the findings that still stand, the last number in use)."""
    seen, found, last = set(), [], 0
    for listing in sorted(folder.glob(f"{kind}-[0-9]*.tsv")):
        last = max(last, int(listing.stem.rsplit("-", 1)[1]))
        then = files_in(listing)
        try:
            answer = json.loads(listing.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # this reader did not finish: its files are cut again
        if not isinstance(answer, dict) or not isinstance(answer.get("findings"), list):
            continue
        unread = strs(answer.get("not_read"))
        same = {n for n, c in then.items() if now.get(n) == c}
        seen |= {n for n in same if not any(n in u for u in unread)}
        for f in (f for f in answer["findings"] if isinstance(f, dict)):
            its = next((n for n in then if str(f.get("file")).endswith(n)), None)
            if its is None or its in same:  # when the file changed since then, its next reader looks again
                found.append(f)
    return seen, found, last


def patch(root: Path, base: str, names: list[str], new: set[str]) -> str:
    text, old = "", [f":(literal){n}" for n in names if n not in new]
    for i in range(0, len(old), 100):  # a command line has a limit
        text += git(root, "diff", "--no-renames", base, "--", *old[i:i + 100], must=True)
    return text + "".join(git(root, "diff", "--no-index", "--", "/dev/null", n, must=True) for n in names if n in new)


def diff(a) -> dict:
    home = Path(a.root).expanduser().resolve()
    base = known_base(home, a.base or "HEAD")
    root = top_folder(home)  # git prints changed paths from there
    run = run_dir(a.run, "review")
    paths = [q for p in a.paths or [] for q in braces(p)]
    changed, new, skipped = changed_files(root, base, [f":(glob){p}" if any(c in p for c in "*?[") else p for p in paths])
    # reports and patches of a run are no part of the change, nor is what tools write beside the source: the module graph alone would fill every part
    tools = {m[0] for n in [*changed, *skipped] if (m := TOOL_DIR.match(n))}
    mine = {n for n in [*changed, *skipped] if "/.claude/runs/" in f"/{n}" or (root / n).is_relative_to(run.resolve()) or TOOL_DIR.match(n)}
    changed = {n: k for n, k in changed.items() if n not in mine}
    skipped = [n for n in skipped if n not in mine] + sorted(f"{t} (written by a tool)" for t in tools)
    not_read = [f"{p} (there is no such file or folder)" for p in paths if not any(c in p for c in "*?[") and not (root / p).exists()
                and not any(covers(p.strip("/"), n) for n in changed)]
    folder, others = run / "review", []
    if a.packages:
        src = Path(a.packages).expanduser()
        entries = load_packages(src if src.is_absolute() else home / src) + ([{"owned_paths": a.also}] if a.also else [])  # also: files the build changed for no package
        owns = sorted({o for p in entries for o in owned(p, home, root)})
        given = {n for listing in folder.glob("*.tsv") for n in files_in(listing)}  # an earlier run had them read: they belong to the change
        others = only_owned(changed, owns, given, older(run), skipped)
        not_read += [f"{o} (outside this repository)" for o in owns if outside(o)]

    now = {n: content(root / n) for n in changed}

    def part(name: str, files: list[tuple[str, int]], text: str) -> dict:
        names = [n for n, _ in files]
        write(folder / f"{name}.patch", text)
        write(folder / f"{name}.tsv", "".join(f"{now[n]}\t{n}\n" for n in names))
        return {"id": name.removeprefix("part-"), "patch": (folder / f"{name}.patch").as_posix(), "answer": (folder / f"{name}.json").as_posix(),
                "name": common(names), "files": len(names), "lines": sum(k for _, k in files)}

    seen, found, last = read_before(folder, "part", now)
    left = cut([(n, k) for n, k in sorted(changed.items()) if n not in seen], max(200, a.lines))
    parts, later = left[: max(1, a.max)], left[max(1, a.max):]
    rows = [part(f"part-{i:02d}", files, patch(root, base, [n for n, _ in files], new)) for i, files in enumerate(parts, last + 1)]

    # one more reader looks only at security, at the same files; it is asked again when it did not finish, whatever the others did
    safe, more, last = read_before(folder, "security", now)
    waiting = {n for files in later for n, _ in files}
    files = [(n, k) for n, k in sorted(changed.items()) if n not in safe and n not in waiting]
    if files and a.security != "no":
        text = patch(root, base, [n for n, _ in files], new)
        if a.security == "yes" or any(SECURITY.search(s) for s in [*(n for n, _ in files), *(ln for ln in text.splitlines() if ln[:1] in "+-")]):
            rows.append(part(f"security-{last + 1:02d}", files, text))

    earlier = [{**f, "id": f"E{i}"} for i, f in enumerate((f for f in found + more if f.get("severity") != "low"), 1)]
    if earlier:
        write(folder / "earlier.json", json.dumps(earlier, ensure_ascii=False, indent=1) + "\n")
    return {"run": run.as_posix(), "root": root.as_posix(), "base": base, "files": len(changed), "lines": sum(changed.values()), "parts": rows, "count": len(rows),
            "read_before": len(seen), "earlier": len(earlier), "earlier_file": (folder / "earlier.json").as_posix() if earlier else "",
            "later": short([common([n for n, _ in f]) for f in later]), "skipped": short(skipped), "not_read": short(not_read), "others": short(others)}


def screens(a) -> dict:
    """`pieces.py screens`, for the last check of `build`: text nobody can read, a missing picture, a crashing script on the screens that the build
    changed. The hook that measures them when a builder of screens stops has no effect in a workflow, see hooks/ui-quality-autorun.py."""
    root, folder = top_folder(Path(a.root).expanduser().resolve()), Path(a.run).expanduser().resolve() / "review"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
    hook, engine = importlib.import_module("ui-quality-autorun"), importlib.import_module("lib.impeccable_engine")
    names = sorted({n for listing in folder.glob("*.tsv") for n in files_in(listing)})  # what the readers of this run folder were given
    files = [root / n for n in names if n.lower().endswith(hook.UI_EXT) and (root / n).is_file()]
    if files and not engine.cached_binary():
        return {"measured": 0, "faults": [], "note": f"the detector is not installed here, so it measured none of the {len(files)} changed screens: a remark, no open point"}
    return {"measured": len(files), "faults": [f for i in range(0, len(files), hook.MAX_FILES) for f in hook.faults(files[i:i + hook.MAX_FILES], root)]}
