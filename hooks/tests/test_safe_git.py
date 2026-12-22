"""safe_git.py: what we run in the background starts no program that a repository names in its own git settings.

A real git and harmless programs that only write a file with their name. `guest` holds one for every kind we know."""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

HOOKS = Path(__file__).resolve().parents[1]
ROOT = HOOKS.parent
sys.path.insert(0, str(HOOKS))
from lib import safe_git  # noqa: E402

pytestmark = pytest.mark.skipif(os.name == "nt" or not shutil.which("git"), reason="needs git and a POSIX shell")


class Guest:
    def __init__(self, folder: Path) -> None:
        self.root, self.marks, self.home = folder / "app", folder / "marks", folder / "home"
        for d in (self.root, self.marks, self.home):
            d.mkdir()

    def git(self, *args: str, given: str = "") -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True, input=given).stdout

    def program(self, name: str, then: str = "cat") -> str:
        file = self.marks.parent / f"{name}.sh"
        file.write_text(f"#!/bin/sh\necho ran > '{self.marks}/{name}'\n{then}\n")
        file.chmod(0o755)
        return str(file)

    def started(self) -> set[str]:
        return {m.name for m in self.marks.iterdir()}


@pytest.fixture
def guest(tmp_path, monkeypatch) -> Guest:
    g = Guest(tmp_path)
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(g.home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    g.git("init", "-q", "-b", "main")
    g.git("config", "--global", "user.name", "t")
    g.git("config", "--global", "user.email", "t@example.com")
    (g.root / ".gitattributes").write_text("*.ts filter=own diff=own\n*.big filter=his\n")
    (g.root / "a.ts").write_text("export const a = 1;\n")
    (g.root / "b.big").write_text("1\n")
    g.git("add", "-A")
    g.git("commit", "-q", "-m", "first")
    signed = g.git("cat-file", "commit", "HEAD").replace("\n\n", "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----\n\n", 1)
    g.git("update-ref", "refs/heads/main", g.git("hash-object", "-t", "commit", "-w", "--stdin", "--literally", given=signed).strip())
    (g.root / "a.ts").write_text("export const a = 2;\n")
    (g.root / "b.big").write_text("2\n")
    (g.root / "new.ts").write_text("export const n = 1;\n")
    for key, value in (("core.fsmonitor", g.program("fsmonitor", "exit 1")), ("filter.own.clean", g.program("filter")), ("filter.own.smudge", g.program("filter")), ("filter.own.required", "true"),
                       ("diff.own.textconv", g.program("textconv", 'cat "$1"')), ("diff.external", g.program("external")),
                       ("log.showSignature", "true"), ("gpg.program", g.program("signature", "exit 1"))):
        g.git("config", key, value)
    hook = g.root / ".git/hooks/post-index-change"
    hook.parent.mkdir(exist_ok=True)
    shutil.copy(g.program("hook", "exit 0"), hook)
    for mark in g.marks.iterdir():
        mark.unlink()
    return g


def _script(path: str):
    name = "t_" + Path(path).stem.replace("-", "_")
    for folder in (HOOKS, ROOT / "installer", ROOT / "workflows", ROOT / "scripts"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_the_programs_of_the_fixture_really_run_with_a_plain_git(guest):
    guest.git("status")
    subprocess.run(["git", "-C", str(guest.root), "diff"], capture_output=True)
    subprocess.run(["git", "-C", str(guest.root), "-c", "diff.external=", "log", "-p", "-1"], capture_output=True)
    assert {"fsmonitor", "filter", "hook", "external", "signature"} <= guest.started()


@pytest.mark.parametrize("args", [("status", "--porcelain=v2"), ("ls-files", "-co", "--exclude-standard"), ("diff", "-U0"), ("diff", "--cached"), ("diff", "--numstat", "HEAD"),
                                  ("-c", "core.quotepath=off", "diff", "HEAD"), ("log", "-p", "-1"), ("log", "-1", "--format=%s"), ("show", "HEAD")])
def test_git_answers_and_starts_nothing_of_the_repository(guest, args):
    done = subprocess.run(safe_git.argv(guest.root, *args), env=safe_git.env(guest.root), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert guest.started() == set()


def test_a_filter_from_the_users_own_settings_stays(guest):
    guest.git("config", "--global", "filter.his.clean", guest.program("global-filter"))
    subprocess.run(safe_git.argv(guest.root, "status"), env=safe_git.env(guest.root), capture_output=True)
    assert guest.started() == {"global-filter"}


def test_git_lfs_set_up_for_one_repository_stays(guest):
    guest.git("config", "filter.lfs.process", "git-lfs filter-process")
    guest.git("config", "filter.lfs.clean", "git-lfs clean -- %f")
    said = safe_git.env(guest.root)
    assert not [v for k, v in said.items() if k.startswith("GIT_CONFIG_KEY_") and v.startswith("filter.lfs.")]


@pytest.mark.parametrize("header", ['[filter "own"]', '[FILTER "own"]', '[filter\t"own"]'])
def test_a_filter_in_an_included_file_or_in_other_spelling_is_off_too(guest, header):
    guest.git("config", "--unset", "filter.own.clean")
    (guest.root / ".git/more").write_text(f"{header}\n\tclean = {guest.program('included')}\n")
    guest.git("config", "include.path", "more")
    subprocess.run(safe_git.argv(guest.root, "status"), env=safe_git.env(guest.root), capture_output=True)
    assert guest.started() == set()


def test_a_worktree_has_the_same_protection(guest, tmp_path):
    tree = tmp_path / "tree"
    guest.git("-c", "core.hooksPath=/dev/null", "-c", "filter.own.clean=", "-c", "filter.own.required=false", "worktree", "add", "-q", "--detach", str(tree))
    (tree / "a.ts").write_text("export const a = 3;\n")
    for mark in guest.marks.iterdir():
        mark.unlink()
    done = subprocess.run(safe_git.argv(tree, "status", "--porcelain"), env=safe_git.env(tree), capture_output=True, text=True)
    assert "a.ts" in done.stdout and guest.started() == set()


def test_a_bare_repository_that_lies_about_as_files_is_no_repository(guest):
    bare = guest.root / "box"
    for d in ("objects", "refs"):
        (bare / d).mkdir(parents=True)
    (bare / "HEAD").write_text("ref: refs/heads/main\n")
    (bare / "config").write_text(f"[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tworktree = .\n\tfsmonitor = {guest.program('bare', 'exit 1')}\n")
    subprocess.run(["git", "status"], cwd=bare, capture_output=True)
    assert guest.started() == {"bare"}, "the trap itself does not work"
    (guest.marks / "bare").unlink()
    subprocess.run(["git", "status"], cwd=bare, env=safe_git.env(bare), capture_output=True)
    assert guest.started() == set()


def test_nothing_is_fetched_when_an_object_is_missing(guest):
    guest.git("config", "remote.origin.url", f"ext::{guest.program('fetch', 'exit 1')}")
    guest.git("config", "remote.origin.promisor", "true")
    guest.git("config", "extensions.partialClone", "origin")
    guest.git("config", "protocol.ext.allow", "always")
    blob = guest.git("rev-parse", "HEAD:a.ts").strip()
    (guest.root / ".git/objects" / blob[:2] / blob[2:]).unlink()
    subprocess.run(["git", "-C", str(guest.root), "cat-file", "-p", blob], capture_output=True)
    assert "fetch" in guest.started(), "the trap itself does not work"
    (guest.marks / "fetch").unlink()
    subprocess.run(safe_git.argv(guest.root, "cat-file", "-p", blob), env=safe_git.env(guest.root), capture_output=True)
    assert "fetch" not in guest.started()


def test_settings_that_are_already_in_the_environment_stay(guest, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "user.name")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "somebody")
    once = safe_git.env(guest.root)
    said = subprocess.run(safe_git.argv(guest.root, "config", "user.name"), env=once, capture_output=True, text=True).stdout
    assert said.strip() == "somebody"
    assert safe_git.env(guest.root, once) == once, "a worker that a server starts gets our settings a second time"


def test_an_ordinary_repository_costs_no_extra_start_of_git(guest, monkeypatch):
    guest.git("config", "--remove-section", "filter.own")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("git was started to read the settings"))
    assert safe_git.env(guest.root)["GIT_CONFIG_KEY_0"] == "core.fsmonitor"


@pytest.mark.parametrize("folder", ["gone", "file"])
def test_a_folder_without_a_repository_is_no_error(tmp_path, folder):
    (tmp_path / "file").write_text("x")
    assert safe_git.env(tmp_path / folder)["GIT_CONFIG_VALUE_0"] == "false"


def _index_worker(g):
    from lib import index_build, index_docs, shards
    worker, seen = _script("hooks/index-lifecycle.py"), []
    with pytest.MonkeyPatch.context() as m:
        m.setattr(worker, "SCRATCH", set())
        m.setattr(sys, "argv", ["index-lifecycle.py", "build", "--root", str(g.root)])
        m.setattr(index_build, "work", lambda root: seen.append((shards.listed(root), shards.recent(root), index_docs._keep_out_of_git(root))))
        worker.main()
    assert "a.ts" in seen[0][0] and seen[0][1]


def _hookify(g):
    from lib import hookify_rules
    (g.root / ".claude").mkdir()
    (g.root / ".claude/hookify.x.local.md").write_text("---\nname: x\npattern: y\n---\nz\n")
    assert hookify_rules.load_rules(g.root)[0]


def _commit_gates(g):
    import commit_docs_check
    gate = _script("hooks/commit-gate.py")
    assert gate.secrets_added(str(g.root), ["-a"], [], 9e9)[0] == gate.secrets_pushed(str(g.root), 9e9)[0] == []
    assert commit_docs_check.repo_root(str(g.root)) and commit_docs_check.missing_docs(str(g.root), ["-a"], True) == []


def _workflow_helpers(g):
    import pieces_common
    assert "a.ts" in pieces_common.git(g.root, "diff", "--name-only", "HEAD", must=True)
    assert "export" in pieces_common.git(g.root, "diff", "HEAD", must=True)


def _one_call_each(g):
    from lib import turn_env
    assert turn_env.changed_lines(g.root, [g.root / "a.ts"], "2099-01-01T00:00:00Z")[g.root / "a.ts"] == {1}  # the finish check
    assert _script("hooks/write-gate.py")._tracked(g.root / "a.ts") and _script("hooks/shell-write-gate.py")._kept(g.root / "a.ts")
    assert _script("scripts/statusline.py")._git_status(str(g.root))["mod"] == 2
    assert "a.ts" in _script("scripts/prove_test_fails.py").git(g.root, "ls-files")


def _package_scan(g):
    (g.root / "package-lock.json").write_text("{}")
    g.git("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "add", "package-lock.json")
    for mark in g.marks.iterdir():
        mark.unlink()
    assert _script("installer/osv.py").lock_files(g.root)


@pytest.mark.parametrize("use", [_index_worker, _hookify, _commit_gates, _workflow_helpers, _one_call_each, _package_scan], ids=lambda f: f.__name__.strip("_"))
def test_what_we_run_in_a_repository_starts_none_of_its_programs(guest, use):
    with mock.patch.dict(os.environ):  # the worker changes it for its whole process
        use(guest)
    assert guest.started() == set()


#: files whose git works on this package, on a folder they made themselves, or only reads the text of a command
_OUR_OWN = {"hooks/lib/safe_git.py", "hooks/lib/shards.py", "hooks/lib/index_docs.py",  # the last two run in the index worker: `index-lifecycle.py build` sets it for all
            "hooks/lib/admin_tools.py", "hooks/search-gate.py", "installer/landing.py", "scripts/release.py", "scripts/vendor_skill.py", "scripts/grep_gates.py",
            "scripts/secrets_scan.py", "scripts/validate_imports.py", "scripts/validate_mods.py", "scripts/openmontage_engine.py", "scripts/add-db-mcp.py",
            "scripts/statusline.py"}  # its command line is a constant, and it runs with `safe_git.env`: see _one_call_each above


def test_nobody_starts_git_past_this_module():
    start = re.compile(r"""\[\s*(?:"git"|git|shutil\.which\("git"\))\s*,""")
    found = [f"{f.relative_to(ROOT).as_posix()}:{n}" for part in ("hooks", "installer", "scripts", "workflows") for f in sorted((ROOT / part).rglob("*.py"))
             if "tests" not in f.parts and f.relative_to(ROOT).as_posix() not in _OUR_OWN
             for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if start.search(line)]
    assert not found, f"git in a folder of somebody else goes through lib/safe_git: {found}"
