"""turn_checks.py: runs a project's own checks on the files one turn changed.

    kind, failure, skipped, ran = run(files, since, done)

`files` are the changed paths, `since` the time the turn began, `done` the kinds that already passed after the last change. The order is lint, types,
tests, security, and the first failure ends it: `kind` names the check, `failure` is the text for Claude, both "" when nothing failed. `skipped` says
which check did not run and why; `ran` is True when at least one gave a result.

Only what this turn can have caused is reported: findings on changed lines, code that does not compile, and type errors that are new since the last run in
a changed file or in one that imports it. Tools come from the project (`node_modules/.bin`, `.venv`) or from PATH, nothing is written into the repository.
A project without a linter of its own gets only the rules that find real mistakes. A test that names a database or a live service does not start here. Many
reach theirs through a helper that no look at the file shows: they run, but an address of another machine in the project's `.env` is replaced by one where
nobody answers.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import NamedTuple

from lib import databases, platform as plat, turn_evidence
from lib.turn_env import Skip, changed_lines, outside, own_runner, projects, sh, tool

TOTAL_S = 420  # settings.json ends the hook after 600
CAPS = {"lint": 90, "types": 240, "test": 150, "security": 60}
NAMES = {"lint": "lint", "types": "type check", "test": "tests", "security": "semgrep"}
JS = re.compile(r"\.[cm]?[jt]sx?$")
ESLINT_CONFIG = re.compile(r"eslint\.config\.[cm]?[jt]s|\.eslintrc(?:\.\w+)?")
OUTSIDE = re.compile(r"(?:^|[._-])(?:it|int|integration|e2e|live|mongo|db|pg|smoke|contract)(?=[._-])", re.I)
DATABASE = re.compile(r"MONGO\w*_UR[IL]|DATABASE_URL|\bDB_(?:HOST|URL|NAME)\b|\bmongoose\.connect\(|\bMongoClient\(|MongoMemory|\bcreateConnection\("
                      r"|\bcreate_engine\(|\bpsycopg|\bsql\.Open\(|\b(?:pgx|pgxpool|mongo)\.(?:Connect|New)\(|testcontainers", re.I)
NOBODY, NO_HOST = "127.0.0.1:9", "shut-by-the-finish-check.invalid"  # nobody listens there; a name that never resolves
NO_VARIABLE = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+ (?:environment variable )?is (?:required|missing|not (?:set|defined))\b|\b[Mm]issing (?:required )?env")
PASSED = re.compile(r"\b[1-9]\d* passed\b|\bpass [1-9]")
OWN_RUNNER = re.compile(r"[\"'](?:node|bun):test[\"']")  # tests that neither Vitest nor Jest can load
LOCATED = re.compile(r"^(.+?)(?:\((\d+),\d+\)|:(\d+)(?::\d+)?)\s*:\s*(.+)$")
CONFIG_ERROR = re.compile(r"^(?:\S*\.json\(\d+,\d+\): )?error TS\d+: .+", re.M)
BROKEN = "(typecheck)"  # golangci-lint's word for Go code that does not compile
SENSITIVE = re.compile(r"(?:^|[/._-])(?:auth\w*|login|logout|sign-?(?:in|up)|sessions?|passwords?|tokens?|jwt|oauth\w*|cookies?|csrf|cors|crypto|encrypt\w*|secrets?"
                       r"|credentials?|permissions?|rbac|acl|middlewares?|guards?|webhooks?|sanitiz\w*)(?=[/._-])", re.I)
LINES = 12


class Result(NamedTuple):
    kind: str
    failure: str
    skipped: list[str]
    ran: bool


def run(files: list[str], since: str, done: set[str]) -> Result:
    deadline, skipped, ran = time.monotonic() + TOTAL_S, [], False
    groups = projects(files)
    if any(map(outside, files)):
        skipped.append("files outside the folder this session was started in")
    for kind, check in (("lint", _lint), ("types", _types), ("test", _tests), ("security", _security)):
        for (root, folder), changed in groups.items() if kind not in done else ():
            cap = min(CAPS[kind], deadline - time.monotonic())
            try:
                if cap < 5:
                    raise Skip("no time left")
                failure = check(root, folder, changed, changed_lines(root, changed, since), cap)
            except Skip as why:
                if str(why):
                    skipped.append(f"{NAMES[kind]} in {folder.name}: {why}")
                continue
            ran = True
            if failure:
                return Result(kind, failure, skipped, ran)
    return Result("", "", skipped, ran)


# --- the checks ---------------------------------------------------------------------------------------------------- #
def _located(out: str, folder: Path) -> list[tuple[Path, int, str]]:
    hits = [LOCATED.match(line.strip()) for line in out.splitlines()]
    return [((folder / hit[1]).resolve(), int(hit[2] or hit[3]), hit[4]) for hit in hits if hit]


def _report(what: str, folder: Path, hits: list[tuple[Path, int, str]], older: int) -> str:
    rows = [f"  {os.path.relpath(p, folder)}:{n}: {text[:220]}" for p, n, text in hits[:LINES]]
    if len(hits) > LINES:
        rows.append(f"  and {len(hits) - LINES} more")
    tail = f"\n{older} older ones are not listed." if older else ""
    return f"{what}\n" + "\n".join(rows) + tail


def _on_changed(found: list[tuple[Path, int, str]], lines: dict) -> list[tuple[Path, int, str]]:
    return [f for f in found if f[0] in lines and (lines[f[0]] is None or f[1] in lines[f[0]])]


def _lint(root: Path, folder: Path, files: list[Path], lines: dict, cap: float) -> str:
    js, py, go = [f for f in files if JS.search(f.name)], [f for f in files if f.suffix == ".py"], [f for f in files if f.suffix == ".go"]
    above = [d for d in (folder, *folder.parents) if d == root or root in d.parents]

    def has(*names: str) -> bool:
        return any((d / n).is_file() for d in above for n in names)

    if js and any(ESLINT_CONFIG.fullmatch(p.name) for d in above for p in d.iterdir()):
        what, cmd = "eslint", [tool("eslint", folder, root), "--format", "json", *map(str, js)]
    elif js:
        rules = [] if has(".oxlintrc.json") else ["-A", "all", "-D", "correctness"]
        what, cmd = "oxlint", [tool("oxlint", folder, root, anywhere=True), *rules, "--format", "unix", *map(str, js)]
    elif py:
        own = has("ruff.toml", ".ruff.toml") or any("[tool.ruff" in _read(d / "pyproject.toml") for d in above)
        rules = [] if own else ["--isolated", "--select", "F,E9"]
        what, cmd = "ruff", [tool("ruff", folder, root, anywhere=True), "check", *rules, "--output-format", "concise", *map(str, py)]
    elif go:
        packages = sorted({"./" + f.parent.relative_to(folder).as_posix() for f in go})
        what, cmd = "go vet", [tool("go", folder, root, anywhere=True), "vet", *packages]
        if has(".golangci.yml", ".golangci.yaml", ".golangci.toml") and shutil.which("golangci-lint"):
            what, cmd = "golangci-lint", ["golangci-lint", "run", "--concurrency=2", *packages]
    else:
        raise Skip("")
    code, out = sh("lint", cmd, folder, cap)
    if what == "eslint":
        report = _json(out, "[{", "]") if "[{" in out else []
        found = [(Path(f["filePath"]), m.get("line") or 1, f"{m['message']} ({m.get('ruleId')})") for f in report for m in f["messages"] if m["severity"] == 2]
    else:
        found = _located(re.sub(r"(?m)^vet: (.+)$", rf"\1 {BROKEN}", out), folder)
        found = [f for f in found if "[Warning" not in f[2] and not re.match(r":?\s*#", f[2])]
    if code and not found:
        raise Skip(f"no result ({_why(out)})")
    changed = _on_changed(found, lines)
    hits = [f for f in found if f in changed or f[2].endswith(BROKEN)]
    return _report(f"`{what}` in {folder} reports, on changed lines:", folder, hits, len(found) - len(hits)) if hits else ""


def _types(root: Path, folder: Path, files: list[Path], lines: dict, cap: float) -> str:
    config = next((folder / n for n in ("tsconfig.app.json", "tsconfig.json") if (folder / n).is_file()), None)
    if not config or not any(re.search(r"\.[cm]?tsx?$", f.name) for f in files):
        raise Skip("")
    state = plat.state_dir() / "typecheck" / hashlib.sha256(str(config).encode()).hexdigest()[:16]
    state.parent.mkdir(parents=True, exist_ok=True)
    heap = re.search(r"--max-old-space-size=\d+", _read(folder / "package.json"))
    code, out = sh("types", [tool("tsc", folder, root), "--noEmit", "--pretty", "false", "--incremental", "--tsBuildInfoFile", f"{state}.tsbuildinfo", "-p", str(config)],
                   folder, cap, NODE_OPTIONS=heap[0] if heap else "--max-old-space-size=4096")
    found, config_error = _located(out, folder), CONFIG_ERROR.search(out)
    if config_error or code and not found:  # with an error in the settings tsc does not look at the code, or looks at it with the wrong rules
        raise Skip(f"no result ({config_error[0][:200] if config_error else _why(out)})")
    seen, new = Path(f"{state}.json"), _on_changed(found, lines)
    if seen.is_file():
        known, imports = set(json.loads(_read(seen))), re.compile("|".join(rf"[/'\"]{re.escape(f.stem)}(?:\.\w+)?['\"]" for f in files))
        new += [f for f in found if f not in new and f"{f[0]}: {f[2]}" not in known and (f[0] in lines or imports.search(_read(f[0])))]
    plat.atomic_write(seen, json.dumps(sorted({f"{p}: {text}" for p, n, text in found if (p, n, text) not in new})))
    return _report(f"The type check in {folder} reports new errors:", folder, new, len(found) - len(new)) if new else ""


def _tests(root: Path, folder: Path, files: list[Path], lines: dict, cap: float) -> str:
    beside = sorted({t for f in files for t in _test_files(f, folder) if not OUTSIDE.search(t.name) and not DATABASE.search(_read(t))})[:12]
    js, py = [str(t) for t in beside if JS.search(t.name)], [str(t) for t in beside if t.suffix == ".py"]
    packages = {f.parent: list(f.parent.glob("*_test.go")) for f in files if f.suffix == ".go"}
    go = sorted("./" + d.relative_to(folder).as_posix() for d, tests in packages.items() if tests and not any(DATABASE.search(_read(t)) for t in tests))
    own, env = [t for t in js if OWN_RUNNER.search(_read(Path(t)))], {}
    if js and js != own:
        manifest = _read(folder / "package.json")
        runner = "jest" if '"jest' in manifest and '"vitest"' not in manifest else "vitest"
        cmd = [tool(runner, folder, root), *(["run"] if runner == "vitest" else ["--maxWorkers=1"]), *(t for t in js if t not in own)]
    elif own:
        cmd, env = own_runner(folder, root)
        cmd += own
    elif py:
        cmd = [tool("pytest", folder, root, anywhere=True), "-q", "-x", *py]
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
        raise Skip("")
    if not turn_evidence.shows_failure("test", out) or "ModuleNotFoundError" in out:  # an environment without its packages is not a failing test
        raise Skip(f"no result ({_why(out)})")
    shown = " ".join([Path(cmd[0]).stem, *(os.path.relpath(c, folder) if os.path.isabs(c) else c for c in cmd[1:])])
    last = [line.rstrip() for line in out.splitlines() if line.strip()][-40:]
    return f"`{shown}` in {folder} fails now, the last lines:\n" + "\n".join(last)[-2400:]


def _shut_databases(folder: Path, root: Path) -> dict[str, str]:
    """{variable: an address where nobody answers} for every database of another machine that the environment or a `.env` of the project names. What stands in the
    environment wins over a `.env`."""
    return {name: NO_HOST if kind == "host" else f"{kind}://{NOBODY}/shut-by-the-finish-check" for name, (kind, _) in databases.elsewhere((folder, root)).items()}


def _test_files(file: Path, folder: Path) -> list[Path]:
    """The tests that sit beside a file, in `__tests__` there or one folder up, or the file itself when it is a test."""
    stem = re.sub(r"(?:\.test|\.spec)$", "", file.stem)
    if file.suffix == ".py":
        name = f"test_{stem.replace('-', '_')}.py"
        near = [file] if file.name.startswith("test_") else [d / sub / name for d in file.parents if d == folder or folder in d.parents for sub in ("", "tests")]
    elif JS.search(file.name):
        up = [file.parent.parent / "__tests__"] if folder in file.parents[1:] and stem != "index" else []
        near = [file] if stem != file.stem else [p for d in (file.parent, file.parent / "__tests__", *up) if d.is_dir() for p in d.glob(f"{stem}.*")
                                                 if re.search(r"\.(?:test|spec)\.[cm]?[jt]sx?$", p.name)]
    else:
        near = []
    return [p for p in near if p.is_file()]


def _security(root: Path, folder: Path, files: list[Path], lines: dict, cap: float) -> str:
    targets = [str(f) for f in files if SENSITIVE.search("/" + f.relative_to(root).as_posix()) and not re.search(r"\.(?:test|spec)\.|(?:^|/)tests?/|_test\.go$", f.as_posix())]
    if not targets:
        raise Skip("")
    code, out = sh("security", [tool("semgrep", folder, root, anywhere=True), "scan", "--config", "p/default", "--json", "--quiet", "--metrics=off", *targets], folder, cap)
    report = _json(out, "{", "}")
    if code and not report["results"]:
        raise Skip(f"no result ({_why(chr(10).join(e['message'] for e in report['errors']))})")
    found = [((folder / r["path"]).resolve(), r["start"]["line"], f"{r['extra']['message'].strip()} ({r['check_id'].rsplit('.', 1)[-1]})") for r in report["results"]]
    hits = _on_changed(found, lines)
    return _report(f"semgrep in {folder} reports, on changed lines:", folder, hits, len(found) - len(hits)) if hits else ""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _json(out: str, first: str, last: str):
    """The JSON a tool printed; there may be warnings before and after it."""
    try:
        return json.loads(out[out.index(first):out.rindex(last) + 1])
    except ValueError:
        raise Skip(f"no result ({_why(out)})") from None


def _why(out: str) -> str:
    """The line that says most about a tool that gave no result: `SomeError: what is wrong`, else any line about trouble, else the last one."""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    trouble = [line for line in lines if re.search(r"\b(?:\w*error|cannot|failed|not found)\b", line, re.I)]
    return next((line for line in trouble if ": " in line), (trouble or lines[-1:] or ["no output"])[0])[:200]


__all__ = ["run", "Result"]
