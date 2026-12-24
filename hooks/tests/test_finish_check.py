"""The finish check: what it blocks, what it stays silent about, and what it tells him instead. How it ends the processes: test_run_contained.py."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import spawn_ledger, turn_checks, turn_env, turn_evidence, turns  # noqa: E402

START = datetime.now(timezone.utc) - timedelta(minutes=30)
FAILED = " Test Files  1 failed (1)\n      Tests  2 failed | 3 passed (5)"
posix = pytest.mark.skipif(os.name == "nt", reason="the stand-in tools are shell scripts")
needs_rg = pytest.mark.skipif(not shutil.which("rg"), reason="the search for users needs ripgrep")


def iso(when):
    return when.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Transcript:
    def __init__(self, path: Path, prompt="fix the totals"):
        self.path, self.n = path, 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if prompt:
            self.prompt(prompt)

    def add(self, row, when=None):
        self.n += 1
        row["timestamp"] = iso(when or START + timedelta(seconds=self.n))
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")

    def prompt(self, text, when=None):
        self.add({"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}, when)

    def call(self, name, args, output="", error=False, **result):
        use = f"u{self.path.stem}{self.n}"
        self.add({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": use, "name": name, "input": args}]}})
        self.add({"type": "user", "toolUseResult": result, "message": {"content": [{"type": "tool_result", "tool_use_id": use, "content": output, "is_error": error}]}})

    def edit(self, path, old="a", new="b"):
        self.call("Edit", {"file_path": str(path), "old_string": old, "new_string": new})

    def bash(self, command, output="", error=False, **result):
        self.call("Bash", {"command": command}, output, error, **result)


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 32000})
    return Transcript(tmp_path / "p" / "s1.jsonl")


@pytest.fixture
def hook(monkeypatch):
    """One hook file as the dispatcher runs it, inside this process: hook("after-write.py", {...}) -> its answer."""
    def run(file, payload, *args):
        spec = importlib.util.spec_from_file_location("hook_under_test", HOOKS / file)
        module, out = importlib.util.module_from_spec(spec), io.StringIO()
        spec.loader.exec_module(module)
        monkeypatch.setattr(sys, "argv", [file, *args])
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"session_id": "s1", **payload})))
        monkeypatch.setattr(sys, "stdout", out)
        monkeypatch.setattr(module, "in_the_background", lambda: None, raising=False)  # it changes its own process, which is the test runner here
        assert module.main() == 0
        return json.loads(out.getvalue() or "{}")
    return run


# --- the task list, and when to be silent -------------------------------------------------------------------------- #
@pytest.fixture
def tasks(hook, session, tmp_path):
    def write(*rows):
        path = tmp_path / "run" / "items.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"items": [dict(zip(("item", "status", "note"), r)) for r in rows]}), encoding="utf-8")
        hook("after-write.py", {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": ""}})
    return write


@pytest.fixture
def stop(hook, session):
    return lambda mode="report", **payload: hook("finish-check.py", {"transcript_path": str(session.path), **payload}, mode)


def test_open_items_block_once_then_he_hears_it_once(tasks, stop):
    tasks(("export button", "open"), ("filter", "done"), ("login", "blocked", "needs his key"), ("mail", "blocked"))
    out = stop()
    assert out["decision"] == "block" and "export button; mail." in out["reason"]
    assert "decision" not in (told := stop()) and "export button" in told["systemMessage"]
    assert stop() == {}


def test_settled_items_and_a_broken_list_do_not_block(tasks, stop, tmp_path):
    tasks(("export button", "done"), ("login", "blocked", "needs his key"))
    assert stop() == {}
    (tmp_path / "run" / "items.json").write_text("{", encoding="utf-8")
    assert stop() == {}


@pytest.mark.parametrize("task", [{"type": "subagent"}, {"type": "workflow"}, {"type": "shell", "command": "npm test"}])
def test_silent_while_work_goes_on(tasks, stop, task):
    tasks(("export button", "open"))
    assert stop(background_tasks=[task]) == {}
    assert stop(background_tasks=[{"type": "shell", "command": "tail -f app.log"}])["decision"] == "block"


@pytest.mark.parametrize("said, silent", [("stop", True), ("ok stop.", True), ("Don't do anything else", True), ("stop the old service and start again", False)])
def test_silent_when_he_said_stop(tasks, stop, session, said, silent):
    tasks(("export button", "open"))
    session.add({"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": said}})
    assert (stop() == {}) is silent


def test_the_list_of_an_earlier_task_is_not_brought_up_at_the_end_of_a_question(tasks, stop, session):
    tasks(("export button", "open"))
    session.prompt("what does the badge mean?", datetime.now(timezone.utc) + timedelta(seconds=5))
    assert stop() == {}


# --- what happened in the turn --------------------------------------------------------------------------------------- #
def evidence(t):
    return turn_evidence.collect(turns.tool_rows(t.path, turns.current_turn(t.path)[0]))


def test_an_agents_work_counts_and_a_parallel_sessions_does_not(session, tmp_path):
    agent = Transcript(tmp_path / "p" / "s1" / "subagents" / "agent-a.jsonl", prompt=None)
    agent.edit("/w/src/a.ts")
    agent.bash("npx tsc --noEmit", "src/a.ts(3,1): error TS2322: no")
    session.bash("git status", "", bashEditDiff={"files": [{"filePath": "/w/src/not-mine.ts"}]})
    session.bash("sed -i s/a/b/ src/mine.ts", "", bashEditDiff={"files": [{"filePath": "/w/src/mine.ts"}]})
    found = evidence(session)
    assert set(found.written) == {"/w/src/a.ts", "/w/src/mine.ts"} and [(c.kind, c.ok) for c in found.checks] == [("types", False)]


@pytest.mark.parametrize("command, kinds", [
    ("cd web && npx vitest run src/a.test.ts | tail", ["test"]), ("npm run typecheck && npm run lint", ["types", "lint"]), ("python3 -m pytest -q", ["test"]),
    ("grep -rn vitest package.json", []), ("cat eslint.config.js", []), ("git commit -m 'npm test passes'", []), ("npm run build", ["build"]),
    ("go vet ./... && go test ./...", ["test", "types"]), ("npm i vitest", []), ("npm run -s typecheck 2>&1 | tail -5", ["types"]),
    ("python3 -m unittest tools/test_tools.py", ["test"])])
def test_which_checks_a_command_runs(command, kinds):
    assert turn_evidence.kinds_of(command) == kinds


@pytest.mark.parametrize("kind, output, error, result", [
    ("lint", "✖ 3 problems (0 errors, 3 warnings)", False, True), ("lint", "✖ 3 problems (1 error, 2 warnings)", False, False),
    ("types", "a.ts(1,2): error TS2304: x", False, False), ("test", " Tests  5 passed (5)", False, True), ("test", "1 error in 0.05s", True, False),
    ("test", "--- FAIL: TestAdd (0.00s)\n    add_test.go:7: wrong sum\nFAIL", True, False), ("test", "FAIL\tfx [build failed]", True, False),
    ("test", "ok\nserver exit 1", False, None), ("test", ".hero{animation-range:exit exit 90%}", False, True), ("lint", "sed: no such file", True, None),
    ("test", "Command running in background with ID: x", False, None)])
def test_what_the_output_of_a_check_says(kind, output, error, result):
    """An exit code may belong to another step of the line, so alone it proves nothing in either direction."""
    assert turn_evidence.verdict(kind, output, error) is result


def test_a_check_counts_as_passed_only_after_the_last_change_and_without_a_later_failure(session):
    session.bash("npx eslint src", "")
    session.edit("/w/src/total.ts")
    last = evidence(session).written["/w/src/total.ts"]
    session.bash("npx tsc --noEmit", "")
    session.bash("npx vitest run src/a.test.ts", " Tests  5 passed (5)")
    session.bash("npx vitest run src/b.test.ts", FAILED, error=True)
    assert evidence(session).passed_after(last) == {"types"}


def test_a_test_is_weaker_only_when_the_whole_turn_took_assertions_away(session):
    session.edit("/w/moved.test.ts", "expect(a).toBe(1)\nexpect(b).toBe(2)", "")
    session.edit("/w/moved.test.ts", "x", "expect(b).toBe(2)\nexpect(a).toBe(1)")
    session.edit("/w/weak.test.ts", "expect(a).toBe(1)\nexpect(b).toBe(2)", "expect(a).toBeDefined()")
    session.edit("/w/more.test.ts", "x", "expect(a).toBe(1)")
    session.edit("/w/off.test.ts", "it('adds', f)", "it.skip('adds', f)")
    session.edit("/w/src/total.ts", "assert(x)", "")
    assert evidence(session).weakened == ["/w/off.test.ts", "/w/weak.test.ts"]


# --- the project's own checks -------------------------------------------------------------------------------------- #
def put(path: Path, text: str, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def tool(root, name, output="", code=0, place="node_modules/.bin"):
    """A stand-in: notes its command line, prints `output` and ends with `code`."""
    put(root / place / f"{name}.out", output)
    put(root / place / name, f'#!/bin/sh\necho {name} "$@" >>"{root}/ran"\ncat "$0.out"\nexit {code}\n', 0o755)


def commit(root, when):
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath="]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base", "--date", when]):
        subprocess.run([*git, *args], check=True, env={**os.environ, "GIT_COMMITTER_DATE": when})


@pytest.fixture
def repo(tmp_path, session):
    root = (tmp_path / "repo").resolve()
    for name, text in (("eslint.config.js", "{}"), ("tsconfig.json", "{}"), ("package.json", '{"devDependencies": {"vitest": "3"}}'), (".gitignore", "node_modules\nran\n"),
                       ("src/total.ts", "one\ntwo\n"), ("src/total.test.ts", "expect(1)\n"), ("src/use.ts", "import { total } from './total'\n")):
        put(root / name, text)
    commit(root, "2020-01-01T00:00:00Z")
    for name in ("eslint", "tsc", "vitest"):
        tool(root, name)
    put(root / "src/total.ts", "one\nchanged\n")
    return root


Checked = namedtuple("Checked", "kind failure skipped ran")


def check(root, *files, done=()):
    """Without the notes about what no check looks at: test_turn_links.py."""
    return Checked(*turn_checks.run([str(root / f) for f in files or ("src/total.ts",)], iso(START), set(done))[:4])


def ran(root):
    return [line.split()[0] for line in (root / "ran").read_text(encoding="utf-8").splitlines()] if (root / "ran").exists() else []


def eslint_says(root, line, code=1):
    tool(root, "eslint", json.dumps([{"filePath": str(root / "src/total.ts"), "messages": [{"line": line, "severity": 2, "message": "bad", "ruleId": "r"}]}]), code)


@posix
def test_a_finding_on_a_changed_line_stops_the_order_and_an_old_one_does_not(repo):
    eslint_says(repo, 2)
    kind, text, *_ = check(repo)
    assert kind == "lint" and "src/total.ts:2: bad" in text and ran(repo) == ["eslint"]
    eslint_says(repo, 1)
    assert check(repo) == ("", "", [], True) and ran(repo) == ["eslint", "eslint", "tsc", "vitest"]


@posix
def test_a_commit_inside_the_turn_does_not_hide_its_lines(repo):
    commit(repo, iso(datetime.now(timezone.utc)))
    eslint_says(repo, 2)
    assert check(repo).kind == "lint"


@posix
@pytest.mark.parametrize("name, setting", [("Waste Dashboard/x.ts", ""), ("Größe/x.ts", ""), ('the "new" one/x.ts', ""), ("src/x.ts", "diff.noprefix=true"), ("src/x.ts", "color.ui=always")])
def test_the_changed_lines_are_found_whatever_the_file_is_called_and_he_set_for_git(repo, name, setting):
    """git puts a tab behind a name with a space. A whole front end lay in such a folder, and nothing on a changed line in it was ever reported."""
    file = put(repo / name, "1\n2\n3\n4\n")
    commit(repo, "2020-01-02T00:00:00Z")
    if setting:
        subprocess.run(["git", "-C", str(repo), "config", *setting.split("=")], check=True)
    put(file, "++ one\n2\n3\nfour\n")  # an added line that looks like the head of the next file
    assert turn_env.changed_lines(repo, [file], iso(START)) == {file: {1, 4}}


@posix
@pytest.mark.parametrize("name, code, output, why", [
    ("eslint", 2, "Oops! Something went wrong!\n\nTypeError: Key \"rules\": no such rule\n    at x (/w/config.js:98:21): y", "TypeError: Key \"rules\": no such rule"),
    ("tsc", 1, "node_modules/x/index.d.ts(3,1): error TS2304: x\nerror TS5083: Cannot read file 'base.json'.", "error TS5083: Cannot read file 'base.json'."),
    ("tsc", 2, "src/total.ts(2,1): error TS2304: x\ntsconfig.json(1,21): error TS5023: Unknown compiler option 'x'.", "TS5023: Unknown compiler option 'x'."),
    ("tsc", 134, "<--- Last few GCs --->\nFATAL ERROR: Reached heap limit", "FATAL ERROR: Reached heap limit"),
    ("vitest", 1, "Error: Cannot find module 'x'", "Error: Cannot find module 'x'")])
def test_a_tool_that_gives_no_result_is_no_failure_and_he_hears_why(repo, name, code, output, why):
    tool(repo, name, output, code)
    kind, _, skipped, _ = check(repo)
    assert kind == "" and len(skipped) == 1 and why in skipped[0] and len(ran(repo)) == 3


@posix
@needs_rg
def test_a_new_type_error_in_an_importer_is_reported_and_an_old_one_never(repo):
    old = "src/use.ts(1,1): error TS1: old\nsrc/far.ts(1,1): error TS1: old"
    tool(repo, "tsc", old, 2)
    assert check(repo).kind == ""
    tool(repo, "tsc", old + "\nsrc/use.ts(1,9): error TS2: new\nsrc/far.ts(4,1): error TS3: another session", 2)
    kind, text, *_ = check(repo)
    assert kind == "types" and "TS2: new" in text and "TS1" not in text and "another session" not in text


@posix
def test_a_failing_test_shows_its_output(repo):
    tool(repo, "vitest", "AssertionError: 3 is not 4\n" + FAILED, 1)
    kind, text, *_ = check(repo)
    assert kind == "test" and "3 is not 4" in text and "total.test.ts" in text


@posix
@pytest.mark.parametrize("script, line", [
    ('TOKEN_KEY=for-tests NODE_ENV=test tsx --test --test-concurrency=1 "src/**/*.test.ts"', "tsx --test --test-concurrency=1"), ("node --test", "node --test"),
    ("node --import tsx --test src/*.test.ts", "node --import tsx --test"), ("bun test", "bun test"),
    ("vitest run", ""), ("npm run test --workspaces", ""), ("tsx --test-only x", ""), ("NODE_ENV=$(cat x) tsx --test", ""), (None, "")])
def test_tests_for_the_runner_of_node_or_bun_never_go_to_vitest(repo, script, line):
    """A server package with `node:test` below a client with Vitest: every change of a server test was reported as failing."""
    put(repo / "package.json", json.dumps({"scripts": {"test": script}} if script else {}))
    put(repo / "src/total.test.ts", "import { test } from 'node:test'\ntest('a', () => {})\n")
    for name in ("tsx", "node", "bun"):
        tool(repo, name)
    assert check(repo) == ("", "", [], True)
    started = (repo / "ran").read_text(encoding="utf-8").splitlines()[2:]
    assert started == ([f"{line} {repo}/src/total.test.ts"] if line else [])


@posix
def test_the_variables_of_the_test_script_are_set_and_no_address_among_them(repo):
    put(repo / "package.json", json.dumps({"scripts": {"test": "TOKEN_KEY='for tests' DB=mongodb://db.example/x tsx --test"}}))
    put(repo / "src/total.test.ts", 'import test from "node:test"\n')
    put(repo / "node_modules/.bin/tsx", f'#!/bin/sh\necho "$TOKEN_KEY|$DB" >"{repo}/seen"\necho "ℹ fail 1"\nexit 1\n', 0o755)
    kind, text, *_ = check(repo)
    assert kind == "test" and "`tsx --test src/total.test.ts`" in text and (repo / "seen").read_text(encoding="utf-8") == "for tests|\n"


@posix
@pytest.mark.parametrize("output, skipped", [
    ("Error: TOKEN_KEY is required\n Test Files  1 failed (1)\n      Tests  no tests", []),
    ("MongooseServerSelectionError: connect ECONNREFUSED 127.0.0.1:27017\n" + FAILED, ["tests in repo: a server it needs is not running"])])
def test_what_is_not_set_up_here_is_no_failure_of_the_code(repo, output, skipped):
    tool(repo, "vitest", output, 1)
    assert check(repo) == ("", "", skipped, True)
    for real in ("AssertionError: 'TOKEN_KEY is required' is not ''\n", "redis: connect ECONNREFUSED 127.0.0.1:6379\nAssertionError: 3 is not 4\n"):
        tool(repo, "vitest", real + FAILED, 1)
        assert check(repo).kind == "test"


@posix
@pytest.mark.parametrize("name, text", [("total.int.test.ts", ""), ("total.it.test.ts", ""), ("total.test.ts", "beforeAll(() => mongoose.connect(process.env.MONGO_URI!))")])
def test_a_test_that_needs_a_database_never_starts(repo, name, text):
    (repo / "src/total.test.ts").unlink()
    put(repo / "src" / name, text)
    check(repo)
    assert ran(repo) == ["eslint", "tsc"]


@pytest.fixture
def seen(repo):
    """What the tests of the project find in their environment, {name: value}."""
    put(repo / "node_modules/.bin/vitest", f'#!/bin/sh\nenv >"{repo}/seen"\n', 0o755)

    def look():
        check(repo)
        return dict(line.split("=", 1) for line in (repo / "seen").read_text(encoding="utf-8").splitlines() if "=" in line)
    return look


@posix
def test_no_test_reaches_a_database_of_another_machine_through_the_env_file(repo, seen):
    """Most setups connect in a helper that nobody sees in the test file; about 1,250 tests in ten real repositories did."""
    put(repo / ".env", "MONGO_URI=mongodb+srv://app:pw@cluster0.acme.example/app\nREDIS_URL='redis://127.0.0.1:6379'\nPUBLIC_URL=https://acme.example\n")
    env = seen()
    assert env["MONGO_URI"].startswith("mongodb://127.0.0.1:9/") and "REDIS_URL" not in env and "PUBLIC_URL" not in env
    tool(repo, "vitest", "MongoServerSelectionError: connect ECONNREFUSED 127.0.0.1:9\n" + FAILED, 1)
    assert check(repo) == ("", "", ["tests in repo: its database is on another machine"], True)


@posix
def test_a_program_of_the_project_sees_no_keys_of_this_login(repo, seen, monkeypatch):
    private = {"GITHUB_TOKEN": "x1", "ANTHROPIC_API_KEY": "x2", "MY_DB_PASSWORD": "x3", "SSHPASS": "x4", "SSH_AUTH_SOCK": "/run/x", "HARMLESS_NAME": "ghp_" + "a1B2" * 9}
    for name, value in private.items():
        monkeypatch.setenv(name, value)
    env = seen()
    assert not set(private) & set(env) and {"PATH", "HOME", "CI"} <= set(env)


@posix
def test_no_start_file_of_this_login_runs_in_the_shells_of_a_test(repo, seen, tmp_path, monkeypatch):
    """A tool had put itself into `BASH_ENV`: every `bash -c` of a test went through it, and right work was reported as failing."""
    for name in ("BASH_ENV", "ENV"):
        monkeypatch.setenv(name, str(tmp_path / "start.sh"))
    assert not {"BASH_ENV", "ENV"} & set(seen())


@posix
def test_the_checks_start_programs_only_in_his_folder_and_only_his_own(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path / "other"))
    assert check(repo) == ("", "", ["files outside the folder this session was started in"], False) and ran(repo) == []
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(turn_env.os, "getuid", lambda: 4711)
    assert check(repo) == ("", "", [], False) and ran(repo) == []
    monkeypatch.undo()
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 32000})
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    assert check(repo).ran


@posix
def test_the_test_of_a_file_may_lie_one_folder_up(repo):
    put(repo / "src/orders/lib/price.ts", "one\n")
    put(repo / "src/orders/__tests__/price.test.ts", "expect(1)\n")
    put(repo / "src/__tests__/price.test.ts", "expect(2)\n")
    for n in range(12):  # a package with fewer tests runs all of them
        put(repo / f"src/far{n}.test.ts", "expect(3)\n")
    check(repo, "src/orders/lib/price.ts")
    line = next(line for line in (repo / "ran").read_text(encoding="utf-8").splitlines() if line.startswith("vitest"))
    assert "src/orders/__tests__/price.test.ts" in line and "src/__tests__" not in line


@posix
def test_python_without_rules_of_its_own_gets_the_mistakes_only(tmp_path, session):
    root = put(tmp_path / "py/pyproject.toml", "[project]\nname='x'\n").parent.resolve()
    put(root / "calc.py", "import os\n")
    put(root / "tests/test_calc.py", "import calc\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    tool(root, "ruff", "calc.py:1:8: F401 `os` imported but unused\nFound 1 error.", 1, ".venv/bin")
    tool(root, "pytest", "E   NameError: name 'x' is not defined\n1 error in 0.05s", 2, ".venv/bin")
    assert "calc.py:1: F401" in check(root, "calc.py").failure and "--isolated --select F,E9" in (root / "ran").read_text(encoding="utf-8")
    put(root / "ruff.toml", "")
    tool(root, "ruff", "", 0, ".venv/bin")
    assert check(root, "calc.py").kind == "test" and "--isolated" not in (root / "ran").read_text(encoding="utf-8").splitlines()[1]
    tool(root, "pytest", "E   ModuleNotFoundError: No module named 'numpy'\n1 error in 0.05s", 2, ".venv/bin")
    assert "numpy" in check(root, "calc.py").skipped[0]


LATE = ("lint", "types", "test")  # the checks that passed already, so that only the security scan runs


@posix
def test_only_scripts_are_also_scanned_with_the_rules_for_web_servers(repo):
    tool(repo, "semgrep", '{"results": [], "errors": []}', 0, ".venv/bin")
    for name in ("src/auth.ts", "auth.py"):
        put(repo / name, "x = 1\n")
    check(repo, "src/auth.ts", done=LATE)
    check(repo, "auth.py", done=LATE)
    script, python = (line.split() for line in (repo / "ran").read_text(encoding="utf-8").splitlines())
    assert "p/expressjs" in script and "p/default" in script
    assert "p/expressjs" not in python and "p/default" in python


@posix
def test_the_real_rules_find_a_query_built_from_a_request(repo, tmp_path, monkeypatch):
    """p/default alone says nothing about this, in Express and in Fastify."""
    if not shutil.which("semgrep"):
        pytest.skip("semgrep is not installed")
    try:  # the rules come from the registry
        urllib.request.urlopen(urllib.request.Request("https://semgrep.dev/c/p/expressjs", headers={"User-Agent": "semgrep"}), timeout=10).close()
    except OSError:
        pytest.skip("the semgrep registry does not answer")
    monkeypatch.setenv("HOME", str(tmp_path))  # semgrep writes its settings there
    put(repo / "src/auth.ts", "import { Pool } from 'pg';\nconst pool = new Pool();\n"
        "export async function login(request: any) {\n  return pool.query(\"SELECT * FROM users WHERE name = '\" + request.query.name + \"'\");\n}\n")
    result = check(repo, "src/auth.ts", done=LATE)
    assert result.kind == "security" and "src/auth.ts:4" in result.failure and "SQL injection" in result.failure, result


@posix
def test_go_code_that_does_not_compile_is_reported_wherever_the_line_is(tmp_path, session):
    root = put(tmp_path / "go/go.mod", "module x\n").parent.resolve()
    put(root / "add.go", "package x\n")
    put(root / "caller.go", "package x\n")
    commit(root, "2020-01-01T00:00:00Z")
    put(root / "add.go", "package x\n\nfunc Add() {}\n")
    tool(root, "go", "# x\nvet: ./caller.go:5:2: undefined: add\n", 1, ".venv/bin")
    kind, text, *_ = check(root, "add.go")
    assert kind == "lint" and "caller.go:5: undefined: add" in text
    tool(root, "go", "caller.go:9:2: unreachable code\n", 1, ".venv/bin")
    assert check(root, "add.go").kind == ""


@posix
def test_a_check_starts_only_when_its_cap_fits_into_the_free_memory(repo, monkeypatch):
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 4500})
    assert check(repo) == ("", "", [f"{n} in repo: memory is low" for n in ("lint", "type check", "tests")], False) and ran(repo) == []
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 7000})  # enough for the small ones
    assert check(repo) == ("", "", ["type check in repo: memory is low"], True) and ran(repo) == ["eslint", "vitest"]


@posix
def test_a_type_check_waits_for_the_suites_of_projects_and_every_check_for_another_check(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(turn_env, "WAIT_S", 0.2)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    suite, ours = tmp_path / "project-heavy.lock", turn_env.plat.state_dir() / "heavy.lock"
    suite.touch()
    (tmp_path / "old-name-heavy.lock").symlink_to(suite)  # the same file under a second name must not block itself
    assert check(repo).skipped == [] and ran(repo) == ["eslint", "tsc", "vitest"]
    with turn_env.plat.try_lock(suite):
        assert check(repo).skipped == ["type check in repo: another heavy job is running"]
    with turn_env.plat.try_lock(ours):
        assert check(repo) == ("", "", [f"{n} in repo: another heavy job is running" for n in ("lint", "type check", "tests")], False)
    monkeypatch.setattr(turn_env, "WAIT_S", 20)
    other = contextlib.ExitStack()
    assert other.enter_context(turn_env.plat.try_lock(ours))
    threading.Timer(0.7, other.close).start()  # the check of another session is over soon
    assert check(repo).skipped == []


# --- the run in the background ------------------------------------------------------------------------------------- #
@posix
def test_a_failure_blocks_once_with_the_weakened_test_then_it_is_one_line(repo, session, stop):
    session.edit(repo / "src/total.test.ts", "expect(a)\nexpect(b)", "expect(a)")
    tool(repo, "vitest", "AssertionError: 3 is not 4\n" + FAILED, 1)
    out = stop("run")
    assert out["decision"] == "block" and "3 is not 4" in out["reason"] and "lost assertions" in out["reason"]
    assert stop("run") == {} and ran(repo).count("vitest") == 1  # nothing changed since
    session.edit(repo / "src/total.ts")
    assert "decision" not in (told := stop("run")) and "total.test.ts" in told["additionalContext"]


@posix
def test_a_check_that_cannot_run_blocks_nothing_and_is_said_once(repo, session, stop, monkeypatch):
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 7000})
    session.edit(repo / "src/total.ts")
    assert "type check in repo: memory is low" in stop("run")["additionalContext"]
    session.edit(repo / "src/total.ts")
    assert stop("run") == {}


@posix
def test_files_whose_check_found_no_room_are_checked_at_a_later_stop(repo, session, stop, monkeypatch):
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 3000})
    eslint_says(repo, 2)
    session.edit(repo / "src/total.ts")
    assert "memory is low" in stop("run")["additionalContext"] and ran(repo) == []
    session.prompt("thanks, and what does the function return?")  # a turn that changes nothing
    monkeypatch.setattr(turn_env.plat, "mem_probe", lambda: {"mem_available_mb": 32000})
    assert "total.ts:2: bad" in stop("run")["reason"]
    session.prompt("ok")
    assert stop("run") == {} and ran(repo) == ["eslint"]


@posix
def test_long_work_is_checked_piece_by_piece_and_a_failure_stays_until_it_is_gone(repo, session, stop):
    """One build of 21 hours: 51 checks, each over every file since his prompt, 1,120 at the end, and the linter never came to its end."""
    def linted_after(*names):
        for name in names:
            session.edit(put(repo / "src" / name, "one\n"))
        stop("run")
        return {Path(word).name for word in [line for line in (repo / "ran").read_text(encoding="utf-8").splitlines() if line.startswith("eslint")][-1].split() if word.endswith(".ts")}

    assert linted_after("a.ts", "b.ts") == {"a.ts", "b.ts"} and linted_after("c.ts") == {"c.ts"}
    eslint_says(repo, 2)
    put(repo / "src/total.ts", "one\nchanged\n")
    session.edit(repo / "src/total.ts")
    assert stop("run")["decision"] == "block" and linted_after("d.ts") == {"total.ts", "d.ts"}
    tool(repo, "eslint")
    assert linted_after("a.ts") == {"total.ts", "d.ts", "a.ts"} and linted_after("b.ts") == {"b.ts"}


@posix
def test_three_blocks_for_one_prompt_are_the_most(repo, session, stop, tasks):
    eslint_says(repo, 2)
    session.edit(repo / "src/total.ts")
    assert stop("run")["decision"] == "block"
    tool(repo, "eslint")
    tool(repo, "tsc", "src/total.ts(2,1): error TS1: bad", 2)
    session.edit(repo / "src/total.ts")
    assert stop("run")["decision"] == "block"
    tasks(("export button", "open"))
    assert stop()["decision"] == "block"
    tool(repo, "tsc")
    tool(repo, "vitest", FAILED, 1)
    session.edit(repo / "src/total.ts")
    assert "decision" not in stop("run")


@posix
@needs_rg
def test_nothing_runs_when_it_passed_after_the_last_change(repo, session, stop):
    session.edit(repo / "src/total.ts")
    for command, output in (("npx eslint src", ""), ("npx tsc --noEmit", ""), ("npx vitest run", " Tests  5 passed (5)")):
        session.bash(command, output)
    assert stop("run") == {} and ran(repo) == []


def test_a_question_and_a_text_run_nothing(session, stop, tmp_path):
    session.bash("rg total src", "src/total.ts")
    session.edit(tmp_path / "README.md")
    assert stop("run") == {}


@posix
def test_through_the_dispatcher_the_failure_reaches_claude_and_the_agent_that_wrote_the_file(repo, session, tmp_path):
    free = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from lib import platform as p; print((p.mem_probe() or {}).get('mem_available_mb', 1 << 20))",
                           str(HOOKS)], capture_output=True, text=True).stdout
    if int(free) < turn_env.CAP_MB["test"] + 2 * turn_env.SPARE_MB:
        pytest.skip("this machine has too little memory free for the checks to start")
    (repo / "tsconfig.json").unlink()  # the type check would need more

    def dispatch(event, **payload):
        body = json.dumps({"session_id": "s1", "transcript_path": str(session.path), **payload})
        return subprocess.run([sys.executable, str(HOOKS / "dispatch.py"), event], input=body, capture_output=True, text=True, timeout=60)

    def blamed():
        return spawn_ledger.failed("s1", "impl", "total formula", "")

    agent = Transcript(tmp_path / "p" / "s1" / "subagents" / "agent-a.jsonl", prompt=None)
    agent.edit(repo / "src/total.ts")
    put(agent.path.with_suffix(".meta.json"), json.dumps({"description": "Correct the total formula"}))
    eslint_says(repo, 2)
    done = dispatch("subagent-stop", hook_event_name="SubagentStop", agent_id="a", agent_type="implementation-engineer", agent_transcript_path=str(agent.path))
    assert done.returncode == 0 and not blamed()
    first = dispatch("stop-checks")
    assert first.returncode == 2 and "total.ts:2: bad" in first.stderr and blamed()
    tool(repo, "eslint")
    time.sleep(0.01)
    session.edit(repo / "src/total.ts")
    assert dispatch("stop-checks").returncode == 0 and not blamed()
