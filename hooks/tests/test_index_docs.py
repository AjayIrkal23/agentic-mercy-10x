"""lib/index_docs.py: documentation indexes and the module graph."""
from __future__ import annotations

import subprocess
import time

import pytest
from stand_in_engines import DOCUMENTS, GRAPH, calls, git, held, install, later, make, posix, world  # noqa: F401  world is a fixture

from lib import coverage as cov
from lib import index_build as ib
from lib import index_docs, shards


@pytest.fixture
def docs(world):
    (world / "bin").mkdir()
    install(world, "jdocmunch-mcp", DOCUMENTS)
    (world.parent / "bin" / "jcodemunch-mcp").unlink()
    (world / "guide.md").write_text("# One\n", encoding="utf-8")
    (world / "data.json").write_text("{}", encoding="utf-8")
    return world


@posix
def test_documents_are_read_again_only_when_one_changed(docs):
    assert ib.update(docs) == {"jdocmunch": "ok"}
    assert (held(docs, "jdocmunch")["indexed"], held(docs, "jdocmunch")["complete"]) == (1, True)
    assert 'repo="local/repo"' in cov.line(docs)
    ib.update(docs)
    assert len(calls(docs, "docs index")) == 1
    for change in (lambda: (docs / "two.txt").write_text("x", encoding="utf-8"), lambda: later(docs / "guide.md", -500), lambda: (docs / "two.txt").unlink()):
        n = len(calls(docs, "docs index"))
        change()
        ib.update(docs)
        assert len(calls(docs, "docs index")) == n + 1
    assert held(docs, "jdocmunch")["on_disk"] == 1


@posix
def test_test_data_with_half_a_character_does_not_stop_the_updates(docs):
    """In a real repository one such fixture made every update after the first fail."""
    (docs / "fixture.json").write_text('{"text": "a \\ud800 b"}', encoding="utf-8")
    ib.update(docs)
    (docs / "two.md").write_text("# Two\n", encoding="utf-8")
    assert ib.update(docs) == {"jdocmunch": "ok"} and held(docs, "jdocmunch")["indexed"] == 2


@posix
def test_documents_in_folders_the_engine_skips_are_counted_as_refused(docs):
    (docs / "build").mkdir()
    (docs / "build" / "NOTES.md").write_text("# n\n", encoding="utf-8")
    git(docs, "add", "build")
    ib.update(docs)
    assert (held(docs, "jdocmunch")["indexed"], held(docs, "jdocmunch")["refused"], held(docs, "jdocmunch")["complete"]) == (1, 1, True)
    assert "1 of 2 documents (the tool refuses the others)" in cov.line(docs)


@posix
def test_a_failure_with_exit_code_0_is_a_failure(docs, monkeypatch):
    ib.update(docs)
    monkeypatch.setattr(index_docs, "name_of", lambda folder: "another")  # the engine refuses a second name
    (docs / "guide.md").write_text("# New\n", encoding="utf-8")
    assert ib.update(docs)["jdocmunch"].startswith("failed: already indexed")


@posix
def test_every_folder_gets_a_name_the_engine_takes_and_keeps_the_one_it_has(world, tmp_path):
    install(world, "jdocmunch-mcp", DOCUMENTS)
    names = []
    for rel in ("x/docs", "y/docs", "My Notes (new)"):
        root = make(tmp_path / rel, {"a.md": "# A\n"})
        for _ in range(2):
            assert ib.update(root) == {"jdocmunch": "ok"}
        names.append(held(root, "jdocmunch")["repo_ids"][0])
    assert names[0] == "local/docs" and names[1].startswith("local/docs-") and names[2] == "local/My-Notes-new" and len(set(names)) == 3
    (tmp_path / "docs" / "local" / "docs.summary.json").rename(tmp_path / "docs" / "local" / "handbook.summary.json")
    (tmp_path / "x" / "docs" / "b.md").write_text("# B\n", encoding="utf-8")
    assert ib.update(tmp_path / "x" / "docs") == {"jdocmunch": "ok"}
    assert held(tmp_path / "x" / "docs", "jdocmunch")["repo_ids"] == ["local/handbook"]


@posix
def test_a_part_that_is_no_longer_used_is_really_deleted(docs, monkeypatch):
    monkeypatch.setattr(shards, "DOCS_MAX", 2)
    monkeypatch.setattr(shards, "ACTIVE_MAX", 1)
    for part in ("a", "b"):
        (docs / part).mkdir()
        for i in range(2):
            (docs / part / f"{i}.md").write_text("# x\n", encoding="utf-8")
        cov.plat.locked_update(cov.state_path(docs), lambda s, p=part: {**s, "touched": {f"{p}/0.md": time.time()}})
        ib.update(docs)
        assert list(held(docs, "jdocmunch")["units"]) == [part]
    assert sorted(p.name for p in (docs.parent / "docs" / "local").iterdir()) == ["b.json", "b.summary.json"]


@posix
@pytest.mark.parametrize("file", ["repo.json", "repo.summary.json"])
def test_a_document_index_that_cannot_be_read_any_more_is_built_again_once_a_day(docs, monkeypatch, file):
    """Also when no document changed: after a power cut the first question would only get an error."""
    monkeypatch.setattr(ib, "RETRY_S", 0)
    ib.update(docs)
    for said in ("ok", "failed"):
        (docs.parent / "docs" / "local" / file).write_text('{"cut o', encoding="utf-8")
        assert ib.update(docs)["jdocmunch"].startswith(said)
        assert len(calls(docs, "docs delete-index")) == 1
        if said == "ok":
            assert (held(docs, "jdocmunch")["indexed"], held(docs, "jdocmunch")["repo_ids"]) == (1, ["local/repo"])


@posix
@pytest.mark.parametrize("left", ["", '{"nodes": [', '{"nodes": [}'])
def test_a_graph_that_cannot_be_read_any_more_is_built_again(world, left):
    install(world, "graphify", GRAPH)
    (world.parent / "bin" / "jcodemunch-mcp").unlink()
    ib.update(world)
    (world / "graphify-out" / "graph.json").write_text(left, encoding="utf-8")
    if left.endswith("}"):  # damaged somewhere inside: found when the graph is due
        (world / "m00.py").write_text("x = 'new'\n", encoding="utf-8")
        git(world, "commit", "-qam", "two")
    assert ib.update(world) == {"graphify": "ok"} and (world / "graphify-out" / "graph.json").read_text(encoding="utf-8") == "{}"


@posix
def test_the_graph_is_built_once_and_again_after_a_commit(world):
    install(world, "graphify", GRAPH)
    (world.parent / "bin" / "jcodemunch-mcp").unlink()
    ib.update(world)
    ib.update(world)
    assert len(calls(world, "graph")) == 1 and cov.coverage(world)["graphify"]["fresh"]
    (world / "m00.py").write_text("x = 'new'\n", encoding="utf-8")
    ib.update(world)
    assert len(calls(world, "graph")) == 1  # at most hourly while nothing is committed
    git(world, "add", "m00.py")
    git(world, "commit", "-qm", "two")
    assert cov.coverage(world)["graphify"]["fresh"] is False
    ib.update(world)
    assert len(calls(world, "graph")) == 2 and "graphify" in cov.line(world)


@posix
@pytest.mark.parametrize("ignored", ["", "graphify-out/\n"])
def test_the_folder_of_the_graph_never_shows_up_in_git(world, ignored):
    """In two real repositories `git add -A` had put 80 and 722 files of it into the history."""
    install(world, "graphify", GRAPH)
    if ignored:
        (world / ".gitignore").write_text(ignored, encoding="utf-8")
        git(world, "add", ".gitignore")
    exclude = world / ".git" / "info" / "exclude"
    before = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    for text in ("one", "two"):
        (world / "m00.py").write_text(f"x = '{text}'\n", encoding="utf-8")
        git(world, "commit", "-qam", text)
        ib.update(world)
        assert subprocess.run(["git", "-C", str(world), "status", "--porcelain"], capture_output=True, encoding="utf-8").stdout == ""
    assert exclude.read_text(encoding="utf-8") == (before if ignored else before + "\ngraphify-out/\n")  # his lines stay, ours comes once


@posix
@pytest.mark.parametrize("name", ["graphify-out", "graphify-out/GRAPH_REPORT.md", "graphify-out/cache/ast/1.json"])
def test_nothing_is_written_through_a_link_that_a_repository_brought(world, name):
    """git carries links, and the engine writes through them: its report, which holds names from the repository, could land in `~/.bashrc`."""
    install(world, "graphify", GRAPH)
    his = world.parent / "his"
    his.mkdir()
    (his / "graph.json").write_text("his own", encoding="utf-8")
    (world / name).parent.mkdir(parents=True, exist_ok=True)
    (world / name).symlink_to(his if name == "graphify-out" else his / "graph.json")
    assert name in ib.update(world)["graphify"]
    assert calls(world, "graph") == [] and "graphify" not in cov.line(world)
    assert [(f.name, f.read_text(encoding="utf-8")) for f in his.iterdir()] == [("graph.json", "his own")]


@posix
def test_a_repository_above_the_limit_of_the_graph_gets_none(world, monkeypatch):
    install(world, "graphify", GRAPH)
    monkeypatch.setattr(shards, "GRAPH_MAX", 20)
    ib.update(world)
    assert calls(world, "graph") == []
