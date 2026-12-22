"""`pieces.py before`: what was red before a build, and what comes from somebody else in the same repository, is shown by running it there. His files stay as they are."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import pytest
from test_workflow_packages import entry, plan
from test_workflow_pieces import git, put, repo, run  # noqa: F401 (repo is a fixture)

import pieces_before  # noqa: E402 (test_workflow_pieces puts workflows/ on the path)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import platform as plat, turn_env  # noqa: E402

pytestmark = pytest.mark.skipif(plat.IS_WINDOWS, reason="the commands of these tests are for sh")
NOW = "cat src/a.ts his.txt src/new.ts src/other.ts 2>/dev/null; test -e src/new.ts && echo built; test -e src/other.ts && echo other; cat node_modules/x .env"


@pytest.fixture
def before(repo, monkeypatch):
    """His open work, then a build that changes and adds files, then a file of somebody else."""
    put(repo, {".gitignore": "ignored/\nnode_modules/\n", "node_modules/x": "installed\n", "src/a.ts": "his open change\n", "his.txt": "his new file\n", ".env": "KEY=1\n", "src/b.ts": "staged\n"})
    git(repo, "add", "src/b.ts")
    plan(repo, entry("a", "src"))
    status = git(repo, "status", "--porcelain")
    first = run(repo, "packages", "--file", "P.json", "--run", ".claude/runs/b")
    assert first["state"] and git(repo, "status", "--porcelain") == status and git(repo, "branch", "--list").count("\n") == 1  # nothing of his has moved
    put(repo, {"src/a.ts": "changed by the build\n", "src/new.ts": "new\n", "src/other.ts": "half done\n"})

    def sh(_kind, cmd, cwd, _cap, **_env):
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8", stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def _before(command: str = NOW, *without: str) -> dict:
        out = pieces_before.before(argparse.Namespace(root=str(repo), run=str(repo / ".claude/runs/b"), without=list(without), command=command))
        assert git(repo, "worktree", "list").count("\n") == 1 and (repo / "node_modules/x").is_file() and (repo / "src/other.ts").read_text(encoding="utf-8") == "half done\n"
        return out

    monkeypatch.setattr(turn_env, "sh", sh)
    return _before


def test_the_state_before_the_build_holds_his_open_work(before):
    out = before()
    assert out["output"].split("\n") == ["his open change", "his new file", "installed", "KEY=1", ""] and out["exit"] == 0
    assert before("exit 3")["exit"] == 3


def test_the_present_state_without_the_files_of_somebody_else(before):
    out = before(NOW, "src/other.ts", "src/a.ts")
    assert out["output"].split("\n")[:4] == ["his open change", "his new file", "new", "built"] and "half done" not in out["output"] and "other" not in out["output"]


def test_a_later_run_keeps_the_first_state(before, repo):
    first = (repo / ".claude/runs/b/state.txt").read_text(encoding="utf-8")
    assert run(repo, "packages", "--file", "P.json", "--run", ".claude/runs/b")["state"] == first.strip()


def test_without_a_kept_state_nothing_counts_as_older(repo):
    (repo / "r").mkdir()
    assert "count nothing as older" in run(repo, "before", "--run", "r", "--command", "true")["error"]


def test_a_repository_without_a_commit_has_a_state_too(tmp_path):
    root = tmp_path / "new"
    put(root, {"a.ts": 3, "P.json": '[{"id": "a", "owned_paths": ["a.ts"]}]'})
    git(root, "init", "-q")
    assert run(root, "packages", "--file", "P.json", "--run", "r")["state"] and "A" not in git(root, "status", "--porcelain")


def test_a_film_beside_the_code_is_not_copied_into_git(repo):
    """The kept state took everything that was not committed. With films or a database beside the code that is gigabytes in his `.git`."""
    put(repo, {"src/new.ts": "x\n"})
    (repo / "take 1 [raw].mp4").write_bytes(b"\0" * 6_000_000)
    plan(repo, entry("a", "src"))
    names = git(repo, "ls-tree", "-r", "--name-only", run(repo, "packages", "--file", "P.json", "--run", "r")["state"])
    assert "src/new.ts" in names and "take 1" not in names


def test_a_command_that_cannot_run_proves_nothing(before, monkeypatch):
    def full(*_a, **_k):
        raise turn_env.Skip("memory is low")
    monkeypatch.setattr(turn_env, "sh", full)
    with pytest.raises(ValueError, match="memory is low.*proves nothing"):
        before("true")
