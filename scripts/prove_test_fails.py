#!/usr/bin/env python3
"""prove_test_fails.py [--base REF] <test file>...: do new tests really fail on the code before the change?

Each test file (Vitest, Jest, pytest, Go) runs on the present code and then, copied as it is now, in a temporary git
worktree of the base commit (HEAD unless --base says otherwise). A new test that passes there does not test the change.
Paths that are no test files (fixtures, helpers) are copied along. Installed packages and local `.env` files are linked, not
copied. Exit 0: every new test fails on the old code and passes now. 1: one does not. 2: it could not be judged.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import platform as plat, safe_git  # noqa: E402

JS_TEST = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$")
Result = tuple[dict, str]  # ({test name: passed}, why nothing ran)


def git(root: Path, *args: str) -> str:
    done = safe_git.run(root, *args, timeout=600)
    if done.returncode:
        raise SystemExit(f"cannot judge: git {args[0]}: {done.stderr.strip()[-300:]}")
    return done.stdout


def up(start: Path, root: Path, name: str) -> Path | None:
    """The nearest `name` in `start` or above it, up to `root`."""
    for folder in (start, *start.parents):
        if (folder / name).exists():
            return folder / name
        if folder == root:
            return None
    return None


def _tail(done) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", f"{done.stdout}\n{done.stderr}")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    hits = [ln for ln in lines if re.search(r"error|cannot|not found|undefined|failed", ln, re.I)]
    return " | ".join((hits or lines)[:2])[:300] or f"exit {done.returncode}"


def run_js(test: Path, root: Path, out: Path, timeout: int) -> Result:
    here = test.parent
    vitest, jest = up(here, root, "node_modules/vitest/vitest.mjs"), up(here, root, "node_modules/jest/bin/jest.js")
    tool = vitest or jest
    if not tool or not plat.node_exe():
        return {}, "no installed vitest or jest found"
    package = (up(here, root, "package.json") or root / "x").parent
    args = ["run", str(test.relative_to(package)), "--reporter=json"] if vitest else ["--runTestsByPath", str(test), "--json"]
    done = plat.run([plat.node_exe(), str(tool), *args, f"--outputFile={out}"], cwd=package, timeout=timeout,
                    env={**os.environ, "CI": "1"}, stdin_devnull=True)
    try:
        files = json.loads(out.read_text(encoding="utf-8")).get("testResults", [])
    except (OSError, ValueError):
        return {}, _tail(done)
    rows = [a for f in files for a in f.get("assertionResults", []) if a.get("status") in ("passed", "failed")]
    why = next((str(f.get("message")) for f in files if f.get("message")), "") or _tail(done)
    return {a["title"]: a["status"] == "passed" for a in rows}, "" if rows else " ".join(why.split())[:300]


def run_py(test: Path, root: Path, out: Path, timeout: int, venv_root: Path) -> Result:
    venv = next((p for d in (".venv", "venv") for p in (venv_root / d / "bin/python", venv_root / d / "Scripts/python.exe")
                 if p.is_file()), None)
    first = os.pathsep.join([str(root), str(root / "src"), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    done = plat.run([str(venv or sys.executable), "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={out}", str(test)],
                    cwd=root, timeout=timeout, env={**os.environ, "PYTHONPATH": first, "PYTHONDONTWRITEBYTECODE": "1"},
                    stdin_devnull=True)
    try:
        cases = list(ET.parse(out).getroot().iter("testcase"))
    except (OSError, ET.ParseError):
        return {}, _tail(done)
    broken = next((e for c in cases for e in c.findall("error") if "collection" in (e.get("message") or "")), None)
    if broken is not None:
        return {}, (([ln[2:].strip() for ln in (broken.text or "").splitlines() if ln.startswith("E ")] or [_tail(done)])[-1])[:300]
    names: dict = {}
    for c in cases:
        if c.find("skipped") is None:
            name = (c.get("name") or "").split("[")[0]
            names[name] = names.get(name, True) and c.find("failure") is None and c.find("error") is None
    return names, "" if names else _tail(done)


def run_go(test: Path, root: Path, timeout: int) -> Result:
    module = up(test.parent, root, "go.mod")
    names = re.findall(r"^func (Test\w+)\(", test.read_text(encoding="utf-8"), re.M)
    if not module or not names or not shutil.which("go"):
        return {}, "no go.mod, no Test function or no go command"
    package = "./" + test.parent.relative_to(module.parent).as_posix()
    done = plat.run(["go", "test", "-count=1", "-json", "-run", f"^({'|'.join(names)})$", package], cwd=module.parent,
                    timeout=timeout, stdin_devnull=True)
    seen, printed = {}, []
    for line in done.stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            printed.append(line)
            continue
        printed.append(str(row.get("Output") or ""))
        if row.get("Action") in ("pass", "fail") and row.get("Test") in names:
            seen[row["Test"]] = row["Action"] == "pass"
    done.stdout = "\n".join(printed)
    return seen, "" if seen else _tail(done)


def run_test(rel: Path, root: Path, real_root: Path, timeout: int) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result"
        if JS_TEST.search(rel.name):
            return run_js(root / rel, root, out, timeout)
        if rel.suffix == ".py":
            return run_py(root / rel, root, out, timeout, real_root)
        return run_go(root / rel, root, timeout)


def is_test(p: Path) -> bool:
    return bool(JS_TEST.search(p.name)) or p.name.endswith("_test.go") or (
        p.suffix == ".py" and (p.name.startswith("test_") or p.stem.endswith("_test")))


def _link(src: Path, dst: Path) -> bool:
    try:
        if plat.IS_WINDOWS and src.is_dir():
            import _winapi
            _winapi.CreateJunction(str(src), str(dst))
        else:
            dst.symlink_to(src, target_is_directory=src.is_dir())
        return True
    except OSError:
        return False


def link_untracked(root: Path, old: Path, rels: list[Path]) -> list[Path]:
    """Installed packages and .env files are not in git: link them where the old tree lacks them."""
    made = []
    for folder in sorted({d for rel in rels for d in rel.parents}, key=str):
        here = root / folder
        for src in (here / "node_modules", *here.glob(".env*")):
            dst = old / folder / src.name
            if src.exists() and dst.parent.is_dir() and not dst.exists() and _link(src, dst):
                made.append(dst)
    return made


def judge(rel: Path, now: Result, before: Result, old_text: str) -> tuple[str, str]:
    """(verdict, sentence) for one test file: proven, unproven or unknown."""
    if not now[0]:
        return "unknown", f"does not run on the present code: {now[1]}"
    if red := [n for n, ok in now[0].items() if not ok]:
        return "unproven", f"fails on the present code: {', '.join(red[:5])}"
    if not before[0]:
        return "proven", f"cannot load on the old code ({before[1]}). That proves the code is new, not that its behaviour is checked"
    known = {n for n in before[0] if n in old_text}
    if known and not any(before[0][n] for n in known) and len(known) > 1:
        return "unknown", "the tests that existed before fail on the old code too, so the old tree does not run properly here"
    new = [n for n in before[0] if n not in old_text]
    if weak := [n for n in new if before[0][n]]:
        return "unproven", f"{len(weak)} of {len(new)} new tests pass on the old code: {', '.join(weak[:5])}"
    if failing := [n for n, ok in before[0].items() if not ok]:
        return "proven", f"{len(failing)} of {len(before[0])} tests fail on the old code and pass now"
    return "unproven", "every test passes on the old code too, so none of them tests the change"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="HEAD", help="commit before the change (default HEAD: the change is uncommitted)")
    ap.add_argument("--timeout", type=int, default=300, help="seconds per run")
    ap.add_argument("files", nargs="+", type=Path)
    a = ap.parse_args(argv)
    files = [f.resolve() for f in a.files]
    if missing := [str(f) for f in files if not f.is_file()]:
        raise SystemExit(f"cannot judge: no such file: {', '.join(missing)}")
    root = Path(git(files[0].parent, "rev-parse", "--show-toplevel").strip()).resolve()
    rels = [f.relative_to(root) for f in files]
    tests = [r for r in rels if is_test(r)]
    if not tests:
        raise SystemExit("cannot judge: none of these is a Vitest, Jest, pytest or Go test file")
    work = Path(tempfile.mkdtemp(prefix="prove-"))
    old, links, worst = work / "old", [], 0
    (work / "nohooks").mkdir()
    try:
        git(root, "-c", f"core.hooksPath={work / 'nohooks'}", "worktree", "add", "--quiet", "--detach", str(old), a.base)
        links = link_untracked(root, old, rels)
        for rel in rels:
            (old / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, old / rel)
        for rel in tests:
            shown = safe_git.run(root, "show", f"{a.base}:{rel.as_posix()}")
            now = run_test(rel, root, root, a.timeout)
            before = run_test(rel, old, root, a.timeout) if now[0] and all(now[0].values()) else ({}, "")
            verdict, why = judge(rel, now, before, shown.stdout if shown.returncode == 0 else "")
            worst = max(worst, {"proven": 0, "unproven": 1, "unknown": 2}[verdict])
            print(f"{verdict}: {rel.as_posix()}: {why}")
    finally:
        for link in links:  # before the tree goes: a delete must never follow a link into the real folders
            (os.rmdir if plat.IS_WINDOWS and link.is_dir() else os.unlink)(link)
        shutil.rmtree(work, ignore_errors=True)
        safe_git.run(root, "worktree", "prune")
    return worst


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as stop:
        if isinstance(stop.code, str):
            print(stop.code, file=sys.stderr)
            raise SystemExit(2) from None
        raise
