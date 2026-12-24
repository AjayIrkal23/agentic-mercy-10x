"""jcodemunch_launcher.py: an answer of the symbol index knows the last edit or says that it does not, and there is always a server."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import venv
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
FILE = HOOKS / "jcodemunch_launcher.py"
spec = importlib.util.spec_from_file_location("jcodemunch_launcher_test", FILE)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class Tool(SimpleNamespace):
    """The parts of version 1.108.543 that are changed, and how they work together: git says whether the folder is its own and names the
    changed and the untracked files, up to 50 changed ones are handed to the index, and the answer to "may I delete this" knows only
    what the index holds."""

    def __init__(self, root: Path, files: int = 100, is_git: bool = True):
        super().__init__(REFRESH_COOLDOWN_SECONDS=30.0, REFRESH_BUDGET_SECONDS=2.0, REFRESH_MAX_FILES=50, READ_TOOLS=frozenset({"search_symbols"}))
        self.root, self.changed, self.untracked, self.handed, self.started = root, [], [], [], []
        self.index = SimpleNamespace(source_files=["x"] * files, file_hashes={}, file_mtimes={})
        self.refresh_before_read = lambda repo, storage_path=None: self.run()
        said = {"rev-parse": b"true\n", "diff": b"", "ls-files": None} if is_git else {}  # outside a repository every git command fails
        self._git = lambda root, deadline, *args: "\0".join(self.untracked).encode() if said.get(args[0], b"") is None else said.get(args[0])
        self._changes = self.changes_of_the_tool
        self._indexable = lambda root, index, candidates, deadline: (list(candidates), True)
        self.check_delete_safe = lambda repo, symbol: {"verdict": "safe_to_delete", "confidence": 1.0, "stop_rule": {"terminal": True},
                                                       "target": {"name": symbol, "file": "helper.ts"}}
        launcher.Look(self, self, lambda files: [f for f in files if f.endswith(".ts")], self.started.append)

    def changes_of_the_tool(self, root, head, index, deadline):
        """A file that git does not track is new when the index does not hold it, and never changed when it does."""
        diff, listed = self._git(root, deadline, "diff"), self._git(root, deadline, "ls-files")
        if diff is None or listed is None:
            return None
        new = [name for name in listed.decode().split("\0") if name and name not in index.source_files]
        found = self._indexable(Path(root), index, dict.fromkeys([*self.changed, *new]), deadline)[0]
        return [("modified", str(Path(root) / name)) for name in found], True

    def run(self):
        if (self._git(str(self.root), 0, "rev-parse", "--is-inside-work-tree") or b"").strip() != b"true":
            return None
        got = self._changes(self.root, None, self.index, time.monotonic() + 5)
        if got is None or not got[0]:
            return None
        if len(got[0]) > self.REFRESH_MAX_FILES:
            return {"stale_files": len(got[0]), "refreshed": 0, "reason": "too_many_files", "call": "index_folder", "args": {"path": str(self.root)}}
        self.handed.append(sorted(Path(p).name for _kind, p in got[0]))
        return {"refreshed": len(got[0])}

    def edit(self, name: str, text: str = "x") -> None:
        (self.root / name).write_text(text, encoding="utf-8")
        self.changed = sorted({*self.changed, name})


def test_changed_files_are_read_before_every_answer_also_before_it_calls_something_deletable(tmp_path):
    t = Tool(tmp_path)
    assert t.REFRESH_COOLDOWN_SECONDS == 0 and {"search_symbols", "check_delete_safe", "get_dead_code_v2"} <= t.READ_TOOLS
    assert t.refresh_before_read("r") is None
    t.edit("user.ts", "helper()")
    assert t.refresh_before_read("r") == {"refreshed": 1} and t.handed == [["user.ts"]]
    assert t.check_delete_safe(repo="r", symbol="helper")["verdict"] == "safe_to_delete"  # the index knows the file now


def test_what_changes_nothing_in_the_index_is_not_read_again_for_every_question(tmp_path):
    """After `git stash pop` hundreds of files have new time stamps, and pictures or a file the index refuses stay outside for ever."""
    t = Tool(tmp_path)
    for i in range(60):
        t.edit(f"same{i}.ts", "as it was")
        t.index.file_hashes[f"same{i}.ts"] = hashlib.sha256(b"as it was").hexdigest()
    t.edit("photo.png")
    assert t.refresh_before_read("r") is None and t.handed == []
    t.edit("refused.ts")
    assert [t.refresh_before_read("r") for _ in range(2)] == [{"refreshed": 1}, None]
    t.edit("refused.ts", "longer")
    os.utime(tmp_path / "refused.ts", ns=(1, 1))
    assert t.refresh_before_read("r") == {"refreshed": 1}


def test_more_changes_than_it_reads_are_named_and_start_the_worker_once(tmp_path):
    t = Tool(tmp_path)
    for i in range(60):
        t.edit(f"f{i:02}.ts")
    said = [t.refresh_before_read("r") for _ in range(3)][-1]
    assert (said["stale_files"], said["changed"][:2], len(said["changed"])) == (60, ["f00.ts", "f01.ts"], 12) and said["note"] and "call" not in said
    assert t.started == [tmp_path]
    assert t.check_delete_safe(repo="r", symbol="helper")["verdict"] == "index_is_older"


def test_in_a_large_repository_the_answer_names_the_files_and_deleting_looks_into_them(tmp_path):
    """There, reading one changed file into the index took 10 to 80 seconds and grew the server by hundreds of MB."""
    t = Tool(tmp_path, files=launcher.INLINE_FILES + 1)
    t.edit("helper.ts", "export function helper() {}")
    t.edit("other.ts", "helperless()")
    said = t.refresh_before_read("r")
    assert t.handed == [] and said["changed"] == ["helper.ts", "other.ts"] and said["note"]
    assert t.check_delete_safe(repo="r", symbol="helper")["verdict"] == "safe_to_delete"
    t.edit("user.ts", "import { helper } from './helper'")
    t.refresh_before_read("r")
    verdict = t.check_delete_safe(repo="r", symbol="helper")
    assert (verdict["verdict"], verdict["confidence"], [b["file"] for b in verdict["blockers"]]) == ("index_is_older", 0.0, ["user.ts"]) and "stop_rule" not in verdict


def test_when_it_is_unclear_what_changed_nothing_is_called_deletable(tmp_path):
    for broken in (lambda *a: None, lambda *a: 1 / 0):
        t = Tool(tmp_path)
        look = t.refresh_before_read.__self__
        look.plain = (look.plain[0], broken, *look.plain[2:])
        assert t.refresh_before_read("r")["note"]
        assert t.check_delete_safe(repo="r", symbol="helper")["verdict"] == "index_is_older"


NEW ={"refresh_on_read.py": "REFRESH_COOLDOWN_SECONDS, REFRESH_BUDGET_SECONDS, REFRESH_MAX_FILES, READ_TOOLS = 30.0, 2.0, 50, frozenset()\n"
                             "def refresh_before_read(repo, storage_path=None): return None\n_changes = _indexable = _git = refresh_before_read\n",
       "tools/__init__.py": "", "tools/check_delete_safe.py": "def check_delete_safe(**k): return {}\n", "parser/__init__.py": "",
       "parser/imports.py": "import posixpath\ndef _load_tsconfig_aliases(root, known_files=None): return {}\ndef _resolve_specifier_uncached(spec, importer, files, table=None, psr4=None):\n"
                            "    path = posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec)) + '.ts'\n    return path if path in files else None\n"
                            "def resolve_specifier(*a): return _resolve_specifier_uncached(*a)\n",
       "cli_entry.py": "import json, sys\nfrom . import refresh_on_read as r\ndef cli():\n    print(json.dumps([sys.argv, r.REFRESH_COOLDOWN_SECONDS, '' in sys.path]))\n"}
OLD = {"server.py": "import sys\ndef main():\n    print('old server', *sys.argv[1:])\n"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """An environment of its own for a stand-in jcodemunch. `run(files, entry point, arguments)` starts it through the launcher."""
    if os.name == "nt":
        pytest.skip("the environment is found through the link in ~/.local/bin")
    env = tmp_path / "tools" / "jcodemunch-mcp"
    venv.create(env, with_pip=False, symlinks=True)
    site = next(env.glob("lib/python3*/site-packages"))
    (env / "bin" / "jcodemunch-mcp").write_text("#!/bin/sh\necho plain command\n", encoding="utf-8")
    (env / "bin" / "jcodemunch-mcp").chmod(0o755)
    link = tmp_path / ".local/bin/jcodemunch-mcp"
    link.parent.mkdir(parents=True)
    link.symlink_to(env / "bin" / "jcodemunch-mcp")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", f"{link.parent}:/usr/bin:/bin")

    def run(files: dict, start: str, *argv, launch=FILE):
        shutil.rmtree(site / "jcodemunch_mcp", ignore_errors=True)
        for rel, text in {"jcodemunch_mcp/__init__.py": "", **{f"jcodemunch_mcp/{k}": v for k, v in files.items()}, "jcodemunch_mcp-1.dist-info/METADATA": "Name: jcodemunch-mcp\n",
                          "jcodemunch_mcp-1.dist-info/entry_points.txt": f"[console_scripts]\njcodemunch-mcp = {start}\n"}.items():
            (site / rel).parent.mkdir(parents=True, exist_ok=True)
            (site / rel).write_text(text, encoding="utf-8")
        project = tmp_path / "project"
        (project / "jcodemunch_mcp").mkdir(parents=True, exist_ok=True)
        (project / "jcodemunch_mcp" / "__init__.py").write_text("open('it-ran', 'w').close()\n", encoding="utf-8")
        cp = subprocess.run([sys.executable, str(launch), *argv], cwd=project, capture_output=True, encoding="utf-8", timeout=60)
        assert not (project / "it-ran").exists()  # the open project never stands in for the tool
        return cp
    return run


def test_the_server_runs_in_the_tools_own_python_with_the_additions(world):
    argv, cooldown, here = json.loads(world(NEW, "jcodemunch_mcp.cli_entry:cli", "serve").stdout)
    assert argv == ["jcodemunch-mcp", "serve"] and cooldown == 0 and not here
    assert world(NEW, "jcodemunch_mcp.cli_entry:cli", "--check").returncode == 0


@pytest.mark.parametrize("files", [OLD, {**OLD, **NEW, "refresh_on_read.py": "raise RuntimeError('not today')\n"}, {**OLD, **NEW, "refresh_on_read.py": "SOMETHING_ELSE = 1\n"}],
                         ids=["an earlier version without these parts", "a part that fails when it is set up", "a later version with other parts"])
def test_a_version_the_additions_do_not_fit_still_gives_a_server(world, files):
    """Between the change of the files and the end of the installer, and after an upgrade that failed, the old version is there."""
    cp = world(files, "jcodemunch_mcp.server:main", "serve")
    assert cp.stdout.strip() == "old server serve" and "without the additions" in cp.stderr
    assert world(files, "jcodemunch_mcp.server:main", "--check").returncode == 1


@pytest.mark.parametrize("part, cooldown, lost, kept", [
    ({"parser/imports.py": "def resolve_specifier(*a): return None\n"}, 0, "it can find nobody for a used file", "can be old after an edit"),
    ({"tools/check_delete_safe.py": ""}, 30.0, "can be old after an edit", "it can find nobody")], ids=["import paths", "the look at the files"])
def test_an_addition_that_does_not_fit_leaves_the_other_one_in_place_and_is_named(world, part, cooldown, lost, kept):
    cp = world({**NEW, **part}, "jcodemunch_mcp.cli_entry:cli", "serve")
    assert json.loads(cp.stdout)[:2] == [["jcodemunch-mcp", "serve"], cooldown]
    checked = world({**NEW, **part}, "jcodemunch_mcp.cli_entry:cli", "--check")
    assert checked.returncode == 1 and lost in checked.stderr and kept not in checked.stderr


def test_while_an_update_changes_the_files_of_the_package_the_plain_command_runs(world, tmp_path):
    alone = tmp_path / "half" / "hooks" / "jcodemunch_launcher.py"  # its neighbours are not there yet
    alone.parent.mkdir(parents=True)
    shutil.copy(FILE, alone)
    assert world(NEW, "jcodemunch_mcp.cli_entry:cli", launch=alone).stdout.strip() == "plain command"


REAL = shutil.which("jcodemunch-mcp")


@pytest.mark.skipif(not REAL or subprocess.run([sys.executable, str(FILE), "--check"], capture_output=True).returncode != 0, reason="no jcodemunch with these parts")
@pytest.mark.parametrize("folder", ["a repository", "a folder without git", "a user that git does not track"])
def test_the_real_server_knows_a_use_that_was_written_a_moment_ago(tmp_path, folder):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src/helper.ts").write_text("export function lonelyHelper(x: number) {\n  const y = x + 1;\n  return y * 2;\n}\n", encoding="utf-8")
    env = {**os.environ, "HOME": str(tmp_path), "CODE_INDEX_PATH": str(tmp_path / "store"), "PATH": f"{Path(REAL).parent}{os.pathsep}{os.environ['PATH']}",
           "JCODEMUNCH_TRUSTED_FOLDERS": str(tmp_path), "JCODEMUNCH_TOOL_SURFACE": "full", "JCODEMUNCH_DEFAULT_FORMAT": "raw", "JCODEMUNCH_SHARE_SAVINGS": "0"}
    commit_all = [] if folder == "a folder without git" else [["git", "init", "-q", str(root)], ["git", "-C", str(root), "add", "-A"],
                                                             ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "one"]]
    for cmd in commit_all:
        assert subprocess.run(cmd, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=120).returncode == 0, cmd
    if folder == "a user that git does not track":
        (root / "src/user.ts").write_text("export const result = 0;\n", encoding="utf-8")
    cmd = [REAL, "index", "--no-ai-summaries", "--identity-mode", "local", str(root)]
    assert subprocess.run(cmd, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=120).returncode == 0, cmd
    server = subprocess.Popen([sys.executable, str(FILE)], env=env, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8")
    number = 0

    def rpc(method, params, answer=True):
        nonlocal number
        number += answer
        server.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params, **({"id": number} if answer else {})}) + "\n")
        server.stdin.flush()
        while answer:
            row = json.loads(server.stdout.readline())
            if row.get("id") == number and "method" not in row:
                return row["result"]

    def ask(name, **args):
        return json.loads(rpc("tools/call", {"name": name, "arguments": args})["content"][0]["text"])
    try:
        rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
        rpc("notifications/initialized", {}, answer=False)
        repo = ask("resolve_repo", path=str(root))["repo"]
        assert ask("check_delete_safe", repo=repo, symbol="lonelyHelper")["verdict"] == "safe_to_delete"
        (root / "src/user.ts").write_text("import { lonelyHelper } from './helper';\n\nexport const result = lonelyHelper(4);\n", encoding="utf-8")
        assert ask("check_delete_safe", repo=repo, symbol="lonelyHelper")["verdict"] != "safe_to_delete"
        assert ask("check_references", repo=repo, identifier="lonelyHelper")["is_referenced"] is True
        for i in range(60):
            (root / f"src/more{i}.ts").write_text(f"export const more{i} = {i};\n", encoding="utf-8")
        said = ask("check_references", repo=repo, identifier="more7")
        assert said["is_referenced"] is False and said["index_refresh"]["note"] and len(said["index_refresh"]["changed"]) == 12
    finally:
        server.kill()
        server.communicate()
