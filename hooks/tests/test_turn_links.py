"""What a change touches beside its own files: the finish check looks there too, and says so when it could not. Each case was silent in a real project."""
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOOKS), str(Path(__file__).resolve().parent)]
from lib import spawn_ledger, turn_checks, turn_evidence, turn_links, turns  # noqa: E402
from test_finish_check import START, commit, hook, iso, posix, put, ran, repo, session, stop, tool  # noqa: E402, F401

pytestmark = [posix, pytest.mark.skipif(not shutil.which("rg"), reason="the search for users needs ripgrep")]
OLD = "2020-01-01T00:00:00Z"


def check(root, *files, done=(), ours=(), since=START):
    return turn_checks.run([str(root / f) for f in files or ("src/total.ts",)], iso(since), set(done), [str(root / f) for f in ours])


def started(root, name):
    """The command lines of a stand-in tool."""
    return [line for line in (root / "ran").read_text(encoding="utf-8").splitlines() if line.startswith(name)] if (root / "ran").exists() else []


@pytest.fixture
def shop(tmp_path, session):  # noqa: F811
    """Workspaces: `api` uses the package `shared` by its name and through a file that passes names on, `web` a file of `api` by an alias."""
    root = (tmp_path / "shop").resolve()
    for name, text in {
        "package.json": '{"name": "shop", "workspaces": ["packages/*"], "devDependencies": {"vitest": "3"}}', ".gitignore": "node_modules\nran\n",
        "packages/shared/package.json": '{"name": "@shop/shared", "exports": {".": "./src/index.ts"}}', "packages/shared/tsconfig.json": "{}",
        "packages/shared/src/index.ts": "export * from './order'\n", "packages/shared/src/order.ts": "export type Order = { id: string }\n",
        "packages/api/package.json": '{"name": "@shop/api"}', "packages/api/tsconfig.json": "{}", "packages/api/src/codes.ts": "export const CODES = ['a']\n",
        "packages/api/src/list.ts": "import type { Order } from '@shop/shared'\nexport const list: Order[] = []\n",
        "packages/web/package.json": '{"name": "@shop/web"}', "packages/web/tsconfig.json": '{"compilerOptions": {"paths": {"@api/*": ["../api/src/*"]}}}',
        "packages/web/src/page.ts": "import { CODES } from '@api/codes'\nconsole.log(CODES)\n",
    }.items():
        put(root / name, text)
    commit(root, OLD)
    for name in ("tsc", "vitest", "oxlint"):
        tool(root, name)
    return root


def tsc_says(root, folder, text):
    """The stand-in finds errors in one package only."""
    put(root / "node_modules/.bin/tsc", f'#!/bin/sh\necho tsc "$@" >>"{root}/ran"\ncase "$*" in *"/{folder}/tsconfig"*) cat <<\'E\'\n{text}\nE\nexit 2;; esac\n', 0o755)


# --- the type check -------------------------------------------------------------------------------------------------- #
def test_the_packages_that_use_a_changed_one_are_checked_too(shop):
    """A field of a shared package got another name: nine errors in two other packages, and nothing was said."""
    put(shop / "packages/shared/src/order.ts", "export type Order = { key: string }\n")
    tsc_says(shop, "api", "src/list.ts(2,1): error TS2339: no id")
    found = check(shop, "packages/shared/src/order.ts")
    assert found.kind == "types" and "src/list.ts:2: error TS2339" in found.failure and "packages/api" in found.failure
    assert check(shop, "packages/shared/src/order.ts", done={"types"}).kind == "types", "a pass in the package itself says nothing about the others"

    def packages(changed):
        put(shop / "ran", "")
        tool(shop, "tsc")
        check(shop, changed)
        return sorted(line.split(" -p ")[1].split("/")[-2] for line in started(shop, "tsc"))
    assert packages("packages/shared/src/order.ts") == ["api", "shared"] and packages("packages/api/src/codes.ts") == ["api", "web"]


def test_the_first_check_of_a_project_reports_the_users_too_or_says_that_it_cannot_tell(shop):
    """After the installation that is every project. What was broken in that turn counted as old for good."""
    only = "src/page.ts(1,10): error TS2305: no CODES"
    tsc_says(shop, "web", only)
    found = check(shop, "packages/api/src/codes.ts")
    assert "src/page.ts:1" in found.failure and "may be older" in found.failure
    for state in (turn_checks.plat.state_dir() / "typecheck").glob("*"):
        state.unlink()
    tsc_says(shop, "web", only + "\nsrc/far.ts(1,1): error TS1: old")
    found = check(shop, "packages/api/src/codes.ts")
    assert not found.kind and "src/page.ts:1" in " ".join(found.notes)


@pytest.mark.parametrize("new_name", ["", "sum.ts"])
def test_a_file_that_is_gone_or_has_another_name_breaks_its_users(repo, new_name):  # noqa: F811
    check(repo)
    text = (repo / "src/total.ts").read_text(encoding="utf-8")
    (repo / "src/total.ts").unlink()
    tool(repo, "tsc", "src/use.ts(1,23): error TS2307: Cannot find module './total'", 2)
    files = ["src/total.ts", *([put(repo / "src" / new_name, text).relative_to(repo).as_posix()] if new_name else [])]
    assert "src/use.ts:1" in check(repo, *files).failure


def test_a_scratch_file_that_came_and_went_starts_nothing(repo):  # noqa: F811
    assert check(repo, "src/try-out.ts") == ("", "", [], False, []) and ran(repo) == []


def test_a_deleted_file_counts_when_the_command_deletes(session):  # noqa: F811
    session.bash("rm -rf ./src/old/ && git mv a.ts b.ts", "", bashEditDiff={"files": [], "moreFiles": 4, "deletedFiles": ["/w/src/old/deep/x.ts", "/w/a.ts"],
                                                                           "createdFiles": ["/w/b.ts"], "changedFiles": ["/w/not-mine.ts"]})
    session.bash("git status", "", bashEditDiff={"files": [{"filePath": "/w/gone.ts", "deleted": True}], "deletedFiles": ["/w/gone.ts"]})
    found = turn_evidence.collect(turns.tool_rows(session.path, turns.current_turn(session.path)[0]))
    assert set(found.written) == {"/w/src/old/deep/x.ts", "/w/a.ts", "/w/b.ts"}


def test_an_error_that_another_session_saw_first_still_reaches_the_one_that_made_it(repo):  # noqa: F811
    """The check of session A filed what session B had just broken as old, and B never heard of it."""
    check(repo)
    put(repo / "src/far.ts", "one\n")
    tool(repo, "tsc", "src/use.ts(1,9): error TS2: broken by B", 2)
    assert not check(repo, "src/far.ts", ours=["src/far.ts"]).kind
    assert "broken by B" in check(repo).failure
    assert "broken by B" in check(repo, since=datetime.now(timezone.utc) + timedelta(minutes=1)).failure, "what was reported stays open until it is gone"


def test_an_error_in_a_file_that_somebody_else_changes_is_named_and_not_blamed_on_this_turn(repo):  # noqa: F811
    check(repo)
    tool(repo, "tsc", "src/use.ts(1,9): error TS2: half done", 2)
    os.utime(put(repo / "src/use.ts", "import { total } from './total'\nmore\n"))
    found = check(repo)
    assert not found.kind and "src/use.ts:1" in " ".join(found.notes)
    assert "half done" in check(repo, ours=["src/use.ts"]).failure, "its own work of the same turn, looked at when an earlier Stop came"


def test_a_project_too_large_for_the_cache_of_the_type_check_gets_one_without_it(repo):  # noqa: F811
    put(repo / "node_modules/.bin/tsc", f'#!/bin/sh\necho tsc "$@" >>"{repo}/ran"\ncase "$*" in *--incremental*) echo "FATAL ERROR: Reached heap limit Allocation failed"; exit 134;; esac\n', 0o755)
    assert "heap limit" in check(repo).skipped[0] and check(repo).skipped == [] and "--incremental" not in started(repo, "tsc")[1]


# --- the tests ------------------------------------------------------------------------------------------------------- #
def far_tests(root, count=12):
    for n in range(count):
        put(root / f"test/far{n:02}.test.ts", "expect(1)\n")


def test_tests_in_a_folder_of_their_own_are_found_by_what_they_import(repo):  # noqa: F811
    """Four servers keep them in `test/`: of 336 source files none had a test by the rule "beside the file"."""
    far_tests(repo)
    put(repo / "src/price.ts", "export const price = 1\n")
    put(repo / "test/orders/rules.test.ts", "import { price } from '../../src/price'\nexpect(price)\n")
    check(repo, "src/price.ts")
    line, = started(repo, "vitest")
    assert "test/orders/rules.test.ts" in line and "far1" not in line
    put(repo / "src/alone.ts", "export const alone = 1\n")
    assert "alone.ts" in " ".join(check(repo, "src/alone.ts").notes)


def test_a_small_package_runs_all_its_tests(repo):  # noqa: F811
    put(repo / "src/deep.ts", "export const deep = 1\n")
    check(repo, "src/deep.ts")
    assert "src/total.test.ts" in started(repo, "vitest")[0]


def test_twelve_tests_at_most_the_nearest_first_and_the_rest_is_said(repo):  # noqa: F811
    for n in range(15):
        put(repo / f"test/a{n:02}/x.test.ts", "import { total } from '../../src/total'\n")
    put(repo / "src/near.test.ts", "import { total } from './total'\n")
    found = check(repo)
    line, = started(repo, "vitest")
    assert line.count(".test.ts") == 12 and "src/total.test.ts" in line and "src/near.test.ts" in line and "(5 more)" in " ".join(found.notes)


@pytest.mark.parametrize("helper, free, runs", [("mongoose.connect(process.env.MONGO_URI!)", 32000, 0), ("MongoMemoryServer.create()", 32000, 3), ("MongoMemoryServer.create()", 5500, 0)])
def test_a_database_through_a_helper(repo, monkeypatch, helper, free, runs):  # noqa: F811
    """One that the test starts itself in memory is fine for three files when there is room; every other test that needs one is named and not run."""
    monkeypatch.setattr(turn_checks.plat, "mem_probe", lambda: {"mem_available_mb": free})
    far_tests(repo)
    put(repo / "src/price.ts", "export const price = 1\n")
    put(repo / "test/helpers/db.ts", f"export const start = () => {helper}\n")
    put(repo / "test/helpers/app.ts", "export { start } from './db'\n")
    for n in range(4):
        put(repo / f"test/orders{n}.test.ts", "import { start } from './helpers/app'\nimport { price } from '../src/price'\n")
    found = check(repo, "src/price.ts", done={"types"})
    assert sum(line.count("orders") for line in started(repo, "vitest")) == runs and "a database (orders" in " ".join(found.notes)


# --- Python and Go --------------------------------------------------------------------------------------------------- #
def test_python_tests_find_the_modules_of_the_project(tmp_path, session):  # noqa: F811
    """`python -m pytest` puts the project's folder on the path, `pytest` alone does not: no test of that project ever started."""
    root = put(tmp_path / "py/pyproject.toml", "[project]\nname='x'\n").parent.resolve()
    put(root / "calc.py", "def add(a, b):\n    return a - b\n")
    put(root / "tests/test_sums.py", "from calc import add\n")
    commit(root, OLD)
    put(root / ".venv/bin/pytest", f'#!/bin/sh\necho "$PYTHONPATH" >"{root}/ran"\necho "1 failed in 0.01s"\nexit 1\n', 0o755)
    found = check(root, "calc.py")
    assert found.kind == "test" and "test_sums.py" in found.failure and (root / "ran").read_text(encoding="utf-8").strip().split(os.pathsep)[0] == str(root)
    put(root / ".venv/bin/pytest", "#!/bin/sh\necho \"E   ModuleNotFoundError: No module named 'calc.more'\n1 error in 0.05s\"\nexit 2\n", 0o755)
    assert check(root, "calc.py").kind == "test", "a module of the project that is not there is a fault, not a missing installation"


def test_go_packages_that_use_the_changed_one_have_to_compile(tmp_path, session):  # noqa: F811
    root = put(tmp_path / "go/go.mod", "module x\n").parent.resolve()
    put(root / "text/like.go", "package text\n\nfunc Like() {}\n")
    put(root / "store/store.go", 'package store\n\nimport "x/text"\n\nvar _ = text.Like\n')
    commit(root, OLD)
    put(root / "text/like.go", "package text\n\nfunc Similar() {}\n")
    put(root / ".venv/bin/go", '#!/bin/sh\ncase "$*" in build*store*) echo "# x/store\nstore/store.go:5:14: undefined: text.Like"; exit 1;; esac\n', 0o755)
    found = check(root, "text/like.go")
    assert found.kind == "types" and "store/store.go:5: undefined: text.Like" in found.failure


# --- what it could not look at --------------------------------------------------------------------------------------- #
def test_what_no_check_looked_at_is_said_once_for_a_session_and_reason(repo, session, stop):  # noqa: F811
    """Silence reads as "checked"."""
    for name in ("eslint", "tsc", "vitest"):
        (repo / "node_modules/.bin" / name).unlink()
    session.edit(put(repo / "src/page.css", "a{}\n"))
    session.edit(repo / "src/total.ts")
    said = stop("run")["additionalContext"]
    assert ".css files" in said and "eslint is not installed" in said and "tsc is not installed" in said and "vitest is not installed" in said
    session.edit(put(repo / "src/other.css", "b{}\n"))
    session.edit(repo / "src/total.ts")
    assert stop("run") == {}


def test_a_note_does_not_keep_a_pass_from_the_agent_that_repaired_it(repo, session, stop, monkeypatch):  # noqa: F811
    booked = []
    monkeypatch.setattr(spawn_ledger, "check", lambda sid, ok, out: booked.append(ok))
    session.edit(put(repo / "src/page.css", "a{}\n"))
    session.edit(repo / "src/total.ts")
    assert ".css files" in stop("run")["additionalContext"] and booked == [True]


def test_without_the_search_tool_the_answer_is_incomplete_not_empty(shop, monkeypatch):
    monkeypatch.setattr(turn_links.importers, "importers", lambda *_: turn_links.importers.Answer([], False, "ripgrep (rg) is not installed"))
    assert "who uses the changed files" in " ".join(check(shop, "packages/shared/src/order.ts").notes)


def test_what_does_not_fit_into_the_line_is_said_the_next_time(hook, session):  # noqa: F811
    import importlib.util
    spec = importlib.util.spec_from_file_location("finish_check", HOOKS / "finish-check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    state, many = {"causes": [], "skipped": []}, [f"reason {n} ({'x' * 200})" for n in range(5)]
    first, second = (module.answer([], many, state, 0)[1] for _ in range(2))
    assert "reason 0" in first and "reason 4" not in first and "reason 4" in second and "reason 0" not in second and json.dumps(state)
