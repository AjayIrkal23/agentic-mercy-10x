"""turn_checks.py: runs a project's own checks on the files one turn changed.

    kind, failure, skipped, ran, notes = run(files, since, done, ours)

`files` are the changed paths, `since` the time the turn began, `done` the kinds that already passed after the last change, `ours` every file this session changed
in the turn. The order is lint, types, tests, security, and the first failure ends it: `kind` names the check, `failure` is the text for Claude, both "" when
nothing failed. `skipped` says which check did not run and why; `ran` is True when at least one gave a result. `notes` names what no check looked at, because
silence reads as "checked".

Only what this turn can have caused is reported: findings on changed lines, code that does not compile, and type errors that appeared since the turn began in a
changed file or in one that uses it, also in another package (`turn_links.py`). Tools come from the project (`node_modules/.bin`, `.venv`) or from PATH, nothing
is written into the repository. A project without a linter of its own gets only the rules that find real mistakes. A test that needs a database or a live service
does not start here. When no look at the file shows that, it runs, but an address of another machine in the project's `.env` is replaced by one where nobody answers.
"""
from __future__ import annotations

import os
import re
import shutil
import time
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from lib import databases, platform as plat, turn_evidence, turn_links, turn_types
from lib.turn_env import Missing, Skip, as_json, changed_lines, located, on_changed, outside, own_runner, package, projects, report, sh, tool, why_not
from lib.turn_links import JS, Turn, names, read

TOTAL_S = 420  # settings.json ends the hook after 600
CAPS = {"lint": 90, "types": 240, "test": 150, "security": 60}
NAMES = {"lint": "lint", "types": "type check", "test": "tests", "security": "semgrep"}
ESLINT_CONFIG = re.compile(r"eslint\.config\.[cm]?[jt]s|\.eslintrc(?:\.\w+)?")
NOBODY, NO_HOST = "127.0.0.1:9", "shut-by-the-finish-check.invalid"  # nobody listens there; a name that never resolves
NO_VARIABLE = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+ (?:environment variable )?is (?:required|missing|not (?:set|defined))\b|\b[Mm]issing (?:required )?env")
PASSED = re.compile(r"\b[1-9]\d* passed\b|\bpass [1-9]")
OWN_RUNNER = re.compile(r"[\"'](?:node|bun):test[\"']")  # tests that neither Vitest nor Jest can load
BROKEN = "(typecheck)"  # golangci-lint's word for Go code that does not compile
SENSITIVE = re.compile(r"(?:^|[/._-])(?:auth\w*|login|logout|sign-?(?:in|up)|sessions?|passwords?|tokens?|jwt|oauth\w*|cookies?|csrf|cors|crypto|encrypt\w*|secrets?"
                       r"|credentials?|permissions?|rbac|acl|middlewares?|guards?|webhooks?|sanitiz\w*)(?=[/._-])", re.I)
OWN_DATABASES, ROOM_FOR_THEM_MB = 3, 6000  # tests that bring a database of their own: how many at most, and only with this much memory free


class Result(NamedTuple):
    kind: str
    failure: str
    skipped: list[str]
    ran: bool
    notes: list[str]


def run(files: list[str], since: str, done: set[str], ours=()) -> Result:
    deadline, skipped, notes, ran = time.monotonic() + TOTAL_S, [], [], False
    if any(map(outside, files)):
        skipped.append("files outside the folder this session was started in")
    changed, groups, turns = defaultdict(list), defaultdict(list), {}
    for (root, folder), some in projects(files).items():
        changed[root] += some
        for file in some:  # a package can hold several languages
            groups[(root, folder, "js" if JS.search(file.name) else file.suffix)].append(file)
    for root, some in changed.items():
        turns[root] = Turn(since, {Path(f).resolve() for f in (*ours, *files)}, turn_links.users(root, some), notes)
        if not turns[root].users.whole:
            notes.append("who uses the changed files (ripgrep is missing or was too slow)")
    for place, some in list(groups.items()):  # nobody misses a scratch file that came and went
        groups[place] = [f for f in some if f.exists() or turns[place[0]].users.of.get(f)]
        if groups[place] and place[2] not in ("js", ".py", ".go"):
            notes.append(f"{place[2]} files (no check reads them)")
    for kind, check in (("lint", _lint), ("types", turn_types.check), ("test", _tests), ("security", _security)):
        places = [(root, folder, some) for (root, folder, _), some in groups.items() if some and kind not in done]
        if kind == "types":  # a pass in the package itself says nothing about the others that use it
            near = {(root, package(user, root)) for root, turn in turns.items() for user in turn.users.files} - {place[:2] for place in groups}
            places += [(root, folder, changed[root]) for root, folder in sorted(near)]
        for root, folder, some in places:
            cap = min(CAPS[kind], deadline - time.monotonic())
            try:
                if cap < 5:
                    raise Skip("no time left")
                failure = check(root, folder, some, changed_lines(root, some, since), cap, turns[root])
            except Missing as why:
                notes.append(f"{NAMES[kind]} in {folder.name} ({why})")
                continue
            except Skip as why:
                if str(why):
                    skipped.append(f"{NAMES[kind]} in {folder.name}: {why}")
                continue
            ran = True
            if failure:
                return Result(kind, failure, skipped, ran, notes)
    return Result("", "", skipped, ran, notes)


# --- the checks ---------------------------------------------------------------------------------------------------- #


def _lint(root: Path, folder: Path, files: list[Path], lines: dict, cap: float, turn: Turn) -> str:
    js, py = ([str(f) for f in files if f.is_file() and shape.search(f.name)] for shape in (JS, re.compile(r"\.py$")))
    go = sorted({"./" + f.parent.relative_to(folder).as_posix() for f in files if f.suffix == ".go" and any(f.parent.glob("*.go"))})
    above = [d for d in (folder, *folder.parents) if d == root or root in d.parents]

    def has(*wanted: str) -> bool:
        return any((d / n).is_file() for d in above for n in wanted)

    if js and any(ESLINT_CONFIG.fullmatch(p.name) for d in above for p in d.iterdir()):
        what, cmd = "eslint", [tool("eslint", folder, root), "--format", "json", *js]
    elif js:
        rules = [] if has(".oxlintrc.json") else ["-A", "all", "-D", "correctness"]
        what, cmd = "oxlint", [tool("oxlint", folder, root, anywhere=True), *rules, "--format", "unix", *js]
    elif py:
        own = has("ruff.toml", ".ruff.toml") or any("[tool.ruff" in read(d / "pyproject.toml") for d in above)
        rules = [] if own else ["--isolated", "--select", "F,E9"]
        what, cmd = "ruff", [tool("ruff", folder, root, anywhere=True), "check", *rules, "--output-format", "concise", *py]
    elif go:
        what, cmd = "go vet", [tool("go", folder, root, anywhere=True), "vet", *go]
        if has(".golangci.yml", ".golangci.yaml", ".golangci.toml") and shutil.which("golangci-lint"):
            what, cmd = "golangci-lint", ["golangci-lint", "run", "--concurrency=2", *go]
    else:
        raise Skip("")
    code, out = sh("lint", cmd, folder, cap)
    if what == "eslint":
        said = as_json(out, "[{", "]") if "[{" in out else []
        found = [(Path(f["filePath"]), m.get("line") or 1, f"{m['message']} ({m.get('ruleId')})") for f in said for m in f["messages"] if m["severity"] == 2]
        if said and all(m["message"].startswith("File ignored") for f in said for m in f["messages"] or [{"message": ""}]):
            raise Missing("the project's eslint leaves these files out")
    else:
        found = located(re.sub(r"(?m)^vet: (.+)$", rf"\1 {BROKEN}", out), folder)
        found = [f for f in found if "[Warning" not in f[2] and not re.match(r":?\s*#", f[2])]
    if code and not found:
        raise Skip(f"no result ({why_not(out)})")
    changed = on_changed(found, lines)
    hits = [f for f in found if f in changed or f[2].endswith(BROKEN)]
    return report(f"`{what}` in {folder} reports, on changed lines:", folder, hits, len(found) - len(hits)) if hits else ""


def _tests(root: Path, folder: Path, files: list[Path], lines: dict, cap: float, turn: Turn) -> str:
    chosen = turn_links.tests(root, folder, files, turn.users, lambda path: package(path, root))
    room = ((plat.mem_probe() or {}).get("mem_available_mb") or 0) >= ROOM_FOR_THEM_MB
    brought = chosen.bring_database[:OWN_DATABASES if room else 0]
    for what, some in (("tests that need a database", [t for t in (*chosen.need_database, *chosen.bring_database) if t not in brought]), ("files that no test uses", chosen.without)):
        if some:
            turn.notes.append(f"{what} ({names(t.name for t in some)})")
    if chosen.left_out:
        turn.notes.append(f"all tests that use the changed files ({chosen.left_out} more)")
    js, py = [str(t) for t in (*chosen.run, *brought) if JS.search(t.name)], [str(t) for t in chosen.run if t.suffix == ".py"]
    packages = {f.parent: list(f.parent.glob("*_test.go")) for f in files if f.suffix == ".go"}
    go = sorted("./" + d.relative_to(folder).as_posix() for d, tests in packages.items() if tests and not any(turn_links.DATABASE.search(read(t)) for t in tests))
    own, env = [t for t in js if OWN_RUNNER.search(read(Path(t)))], {}
    if js and js != own:
        manifest = read(folder / "package.json")
        if not re.search(r"\b(?:vitest|jest)\b", manifest + read(root / "package.json")):
            raise Missing("the way the package starts them is not known here")
        runner = "jest" if '"jest' in manifest and '"vitest"' not in manifest else "vitest"
        cmd = [tool(runner, folder, root), *(["run"] if runner == "vitest" else ["--maxWorkers=1"]), *(t for t in js if t not in own)]
    elif own:
        cmd, env = own_runner(folder, root)
        cmd += own
    elif py:  # as `python -m pytest` does it: the modules of the project are found from its folder
        cmd, env = [tool("pytest", folder, root, anywhere=True), "-q", "-x", *py], {"PYTHONPATH": os.pathsep.join(filter(None, (str(folder), os.environ.get("PYTHONPATH"))))}
    elif go:
        cmd = [tool("go", folder, root, anywhere=True), "test", "-p=1", *go]
    else:
        raise Skip("")
    # Vitest 4 dropped --minWorkers, and before it --maxWorkers alone clashes with the default minimum; the variables work in both
    one = {f"VITEST_{k}": "1" for k in ("MAX_WORKERS", "MAX_FORKS", "MIN_FORKS", "MAX_THREADS", "MIN_THREADS")}
    code, out = sh("test", cmd, folder, cap, **{**env, **one, **_shut_databases(folder, root)})
    if not code:
        return ""
    if NOBODY in out or NO_HOST in out:
        raise Skip("its database is on another machine")
    if "ECONNREFUSED" in out and "AssertionError" not in out:
        raise Skip("a server it needs is not running")
    if NO_VARIABLE.search(out) and not PASSED.search(out):  # what it needs to start is not set here: nothing about his code
        raise Missing("a variable they need is not set here")
    module = re.search(r"ModuleNotFoundError: No module named '(\w+)", out)
    absent = module and not ((folder / module[1]).is_dir() or (folder / f"{module[1]}.py").is_file())
    if not turn_evidence.shows_failure("test", out) or absent:  # an environment without its packages is not a failing test
        raise Skip(f"no result ({why_not(out)})")
    shown = " ".join([Path(cmd[0]).stem, *(os.path.relpath(c, folder) if os.path.isabs(c) else c for c in cmd[1:])])
    last = [line.rstrip() for line in out.splitlines() if line.strip()][-40:]
    return f"`{shown}` in {folder} fails now, the last lines:\n" + "\n".join(last)[-2400:]


def _shut_databases(folder: Path, root: Path) -> dict[str, str]:
    """{variable: an address where nobody answers} for every database of another machine that the environment or a `.env` of the project names. What stands in the
    environment wins over a `.env`."""
    return {name: NO_HOST if kind == "host" else f"{kind}://{NOBODY}/shut-by-the-finish-check" for name, (kind, _) in databases.elsewhere((folder, root)).items()}


def _security(root: Path, folder: Path, files: list[Path], lines: dict, cap: float, turn: Turn) -> str:
    targets = [str(f) for f in files if f.is_file() and SENSITIVE.search("/" + f.relative_to(root).as_posix())
               and not re.search(r"\.(?:test|spec)\.|(?:^|/)tests?/|_test\.go$", f.as_posix())]
    if not targets:
        raise Skip("")
    # p/default found none of ten queries built from `req.query` in Express and Fastify (semgrep 1.189), p/expressjs all ten
    more = ["--config", "p/expressjs"] if any(map(JS.search, targets)) else []
    code, out = sh("security", [tool("semgrep", folder, root, anywhere=True), "scan", "--config", "p/default", *more, "--json", "--quiet", "--metrics=off", *targets], folder, cap)
    said = as_json(out, "{", "}")
    if code and not said["results"]:
        raise Skip(f"no result ({why_not(chr(10).join(e['message'] for e in said['errors']))})")
    found = [((folder / r["path"]).resolve(), r["start"]["line"], f"{r['extra']['message'].strip()} ({r['check_id'].rsplit('.', 1)[-1]})") for r in said["results"]]
    hits = on_changed(found, lines)
    return report(f"semgrep in {folder} reports, on changed lines:", folder, hits, len(found) - len(hits)) if hits else ""


__all__ = ["run", "Result"]
