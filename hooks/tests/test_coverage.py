"""lib/coverage.py and lib/shards.py: the numbers behind "is this index complete", and how a large repository is cut."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import coverage as cov  # noqa: E402
from lib import shards  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_DOTSTATE_DIR", str(tmp_path / "state"))
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "one")
    return root


def unit(root, **over):
    return {"repo_id": "o/repo", "indexed": 10, "on_disk": 10, "refused": 0, "head": cov.head(root), **over}


def test_head_equals_git_in_every_layout(repo, tmp_path):
    assert cov.head(repo) == git(repo, "rev-parse", "HEAD")
    git(repo, "pack-refs", "--all")
    assert cov.head(repo) == git(repo, "rev-parse", "HEAD")
    git(repo, "worktree", "add", "-q", "-b", "side", str(tmp_path / "wt"))
    (tmp_path / "wt" / "b.py").write_text("y = 1\n", encoding="utf-8")
    git(tmp_path / "wt", "add", "-A")
    git(tmp_path / "wt", "commit", "-qm", "two")
    assert cov.head(tmp_path / "wt") == git(tmp_path / "wt", "rev-parse", "HEAD") != cov.head(repo)
    git(repo, "checkout", "-q", "--detach")
    assert cov.head(repo) == git(repo, "rev-parse", "HEAD")


def test_a_repository_without_a_commit_can_be_up_to_date_and_one_that_hides_its_commit_never_is(repo, tmp_path):
    for folder, how in (("new", ()), ("tables", ("--ref-format=reftable",))):
        root = tmp_path / folder
        root.mkdir()
        if subprocess.run(["git", "init", "-q", *how, str(root)], capture_output=True).returncode:
            continue  # an older git
        cov.save(root, "jcodemunch", {"on_disk": 10, "units": {"": unit(root)}})
        assert cov.coverage(root)["jcodemunch"]["fresh"] is (folder == "new")


def test_nothing_known_is_silent(repo):
    assert "jcodemunch" not in cov.coverage(repo) and cov.line(repo) == "" and cov.line(None) == ""


def test_a_full_index_is_complete_until_the_commit_moves(repo):
    cov.save(repo, "jcodemunch", {"on_disk": 10, "units": {"": unit(repo)}})
    j = cov.coverage(repo)["jcodemunch"]
    assert (j["complete"], j["fresh"], j["repo_ids"], j["indexed"]) == (True, True, ["o/repo"], 10)
    assert 'repo="o/repo"' in cov.line(repo) and "all 10" in cov.line(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "next")
    assert cov.coverage(repo)["jcodemunch"]["fresh"] is False
    assert "behind" in cov.line(repo)


def test_a_partial_index_never_claims_to_be_complete(repo):
    cov.save(repo, "jcodemunch", {"on_disk": 29009, "units": {"": unit(repo, indexed=19776, on_disk=29009)}})
    assert cov.coverage(repo)["jcodemunch"]["complete"] is False
    assert "19,776 of 29,009" in cov.line(repo) and "codefind.py" in cov.line(repo)


def test_every_part_is_named_with_its_id_also_when_together_they_are_everything(repo):
    units = {part: unit(repo, repo_id=f"local/{part}-1", indexed=30_000, on_disk=30_000) for part in ("web", "server")}
    for on_disk in (60_000, 90_000):
        cov.save(repo, "jcodemunch", {"on_disk": on_disk, "units": units})
        assert 'web (repo="local/web-1")' in cov.line(repo) and 'server (repo="local/server-1")' in cov.line(repo)
        assert ("proves nothing" in cov.line(repo)) is (on_disk == 90_000)


def test_files_the_engine_refuses_are_named_and_do_not_keep_it_partial(repo):
    cov.save(repo, "jcodemunch", {"on_disk": 12, "units": {"": unit(repo, refused=2, on_disk=12)}})
    assert cov.coverage(repo)["jcodemunch"]["complete"] is True
    assert "10 of 12" in cov.line(repo)


def test_code_that_nobody_indexes_is_counted_and_named(repo):
    files = {"src/a.go": True, "vendor/lib/v.go": True, "attic/old.js": True, "node_modules/x.js": False, "src/x.min.js": True, "vendor/lib/README.md": True}
    assert shards.left_out(files) == 2 and shards.code_files(files) == ["src/a.go"]
    cov.save(repo, "jcodemunch", {"on_disk": 1234, "left_out": 77, "units": {"": unit(repo, indexed=1234, on_disk=1234)}})
    assert "all 1,234" in cov.line(repo) and "without 77 in vendor/" in cov.line(repo)


def test_the_whole_line_fits_and_documents_of_an_earlier_commit_are_named_as_such(repo):
    for name in ("jcodemunch", "jdocmunch"):
        cov.save(repo, name, {"on_disk": 29_009, "units": {"": unit(repo, repo_id="Some-Organisation/a-long-repository-name", indexed=28_000, refused=1009, on_disk=29_009)}})
    (repo / "graphify-out").mkdir()
    (repo / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
    cov.save(repo, "graphify", {"head": cov.head(repo)})
    now = cov.line(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "next")
    later = cov.line(repo)
    assert "earlier" not in now and later.count("earlier") == 2 and len(later) < 700  # what a session is told at its start is cut there


def test_a_large_repository_names_its_indexed_parts(repo):
    cov.save(repo, "jcodemunch", {"on_disk": 300000, "units": {
        "packages/api": unit(repo, repo_id="local/api-1"), "packages/web": unit(repo, repo_id="local/web-2")}})
    text = cov.line(repo)
    assert 'packages/api (repo="local/api-1")' in text and 'packages/web (repo="local/web-2")' in text and len(text) < 700


def test_many_waiting_edits_are_not_fresh(repo):
    cov.save(repo, "jcodemunch", {"on_disk": 10, "units": {"": unit(repo)}})
    cov.plat.locked_update(cov.state_path(repo), lambda s: {**s, "journal": {"entries": [{"path": str(i)} for i in range(51)]}})
    assert cov.coverage(repo)["jcodemunch"]["fresh"] is False


def test_it_is_fast_enough_for_a_gate(repo):
    cov.save(repo, "jcodemunch", {"on_disk": 10, "units": {"": unit(repo)}})
    best = min(_ms(lambda: cov.coverage(repo)) for _ in range(20))
    assert best < 30


def _ms(fn):
    t = time.perf_counter()
    fn()
    return 1000 * (time.perf_counter() - t)


def test_a_small_repository_is_one_unit_and_a_large_one_is_cut_at_folders():
    files = [f"apps/web/src/{i}.ts" for i in range(60)] + [f"apps/api/{i}.ts" for i in range(30)] + ["tools/x.py", "loose.py"]
    assert shards.units(files, whole_max=100) == {"": 92}
    cut = shards.units(files, whole_max=50, unit_max=50)
    assert cut == {"apps/api": 30, "tools": 1}  # apps/web/src holds 60 files directly: no folder below it to cut at
    cut = shards.units(files, whole_max=50, unit_max=70)
    assert cut == {"apps/api": 30, "apps/web": 60, "tools": 1}
    assert shards.unit_of("apps/web/src/1.ts", cut) == "apps/web"
    assert shards.unit_of("loose.py", cut) is None and shards.unit_of("a/b.ts", {"": 1}) == ""


def test_only_files_that_belong_in_an_index_are_counted(repo):
    for rel in ("src/b.ts", "src/c.mts", "node_modules/x.js", "vendor/lib/v.go", "lib/z.min.js", "docs/r.md", "pic.png", "lock.json", "dist/new.js", "coverage/new.js"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("x", encoding="utf-8")
    (repo / "src" / "coverage").mkdir()
    (repo / "src" / "coverage" / "policy.ts").write_text("x", encoding="utf-8")
    git(repo, "add", "src")  # a tracked `coverage/` is a module, an untracked one is a report
    files = shards.listed(repo)
    assert sorted(shards.code_files(files)) == ["a.py", "src/b.ts", "src/c.mts", "src/coverage/policy.ts"] and shards.doc_files(files) == ["docs/r.md"]
    assert shards.listed(repo.parent) is None


def test_files_that_are_not_on_disk_are_not_listed(repo):
    for rel in ("big/one.py", "big/two.py", "small/three.py", "gone.py"):
        (repo / rel).parent.mkdir(exist_ok=True)
        (repo / rel).write_text("x", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "more")
    (repo / "gone.py").unlink()  # deleted, not committed
    assert sorted(shards.listed(repo)) == ["a.py", "big/one.py", "big/two.py", "small/three.py"]
    git(repo, "checkout", "-q", "--", "gone.py")
    git(repo, "config", "core.sparseCheckoutCone", "true")  # keeps the files in the root; the default only since git 2.37
    git(repo, "sparse-checkout", "set", "small")
    assert sorted(shards.listed(repo)) == ["a.py", "gone.py", "small/three.py"]


def test_a_few_files_more_or_less_do_not_change_the_form(repo):
    files = [f"{part}/{i}.py" for part in "ab" for i in range(52)]
    assert set(shards.units(files, 100, 60)) == {"a", "b"} and set(shards.units(files, 100, 60, known={"": {}})) == {""}
    fewer = files[:95]
    assert set(shards.units(fewer, 100, 60)) == {""} and set(shards.units(fewer, 100, 60, known={"a": {}})) == {"a", "b"}
    assert set(shards.units(files, 100, 50, known={"a": {}, "b": {}})) == {"a", "b"} and shards.units(files, 100, 50) == {}


def test_many_small_parts_fit_where_three_large_ones_would(repo, monkeypatch):
    plan, touched = {f"p{i}": 500 for i in range(30)}, {f"p{i}/x.py": float(i) for i in range(30)}
    assert shards.active(plan, touched, {}) == [f"p{i}" for i in range(29, 29 - shards.ACTIVE_MAX, -1)]
    plan = {f"p{i}": shards.UNIT_MAX for i in range(30)}
    assert shards.active(plan, touched, {}) == ["p29", "p28", "p27"]


def test_a_worktree_is_pointed_to_the_index_of_the_main_checkout(repo, tmp_path):
    cov.save(repo, "jcodemunch", {"on_disk": 10, "units": {"": unit(repo)}})
    git(repo, "worktree", "add", "-q", "-b", "side", str(tmp_path / "wt"))
    assert cov.main_checkout(tmp_path / "wt") == repo and cov.main_checkout(repo) is None
    text = cov.line(tmp_path / "wt")
    assert "worktree" in text and str(repo) in text and 'repo="o/repo"' in text and "jcodemunch" not in cov.coverage(tmp_path / "wt")
