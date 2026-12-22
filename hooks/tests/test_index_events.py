"""index-lifecycle.py: which events note something, which start the worker, and what a session hears about it."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest
from stand_in_engines import HOOKS, git, lifecycle, make

import dispatch
from lib import coverage as cov


@pytest.fixture
def events(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_DOTSTATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "hookstate"))
    monkeypatch.delenv("CLAUDE_HOOK_DOCTOR", raising=False)
    root = make(tmp_path / "repo", {"src/a.py": "x = 1\n"})
    il, started = lifecycle(), []
    il.plat.locked_update(cov.state_path(root), lambda s: {**s, "unfinished": False})  # a worker was here before
    monkeypatch.setattr(il.plat, "spawn_detached", lambda cmd, cwd=None: started.append(cmd))

    def fire(mode, **payload):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"session_id": "s", "cwd": str(root), **payload})))
        monkeypatch.setattr(sys, "argv", ["index-lifecycle.py", mode])
        assert il.main() == 0
        return len(started)
    return root, il, fire


def write(root, rel):
    return {"tool_name": "Write", "tool_input": {"file_path": str(root / rel)}}


def test_edits_are_noted_and_start_a_worker_only_when_many_wait(events):
    root, _il, fire = events
    for i in range(50):
        n = fire("post-write", **write(root, f"src/{i}.py"))
    assert n == 0 and len(cov._state(root)["journal"]["entries"]) == 50
    assert fire("post-write", **write(root, "src/50.py")) == 1
    assert fire("post-write", **write(root, "src/51.py")) == 1  # not again at once


def test_a_session_in_another_folder_brings_an_index_to_the_repository_it_edits(events, tmp_path):
    """Every third session here starts in the home folder: no start and no end of a turn happens in the repository."""
    root, il, fire = events
    for state, expect in ({}, 1), ({"unfinished": False, "asked": time.time() - 400}, 1), ({"unfinished": False, "asked": time.time() - 700}, 2):
        il.plat.locked_update(cov.state_path(root), lambda s, state=state: state)
        assert fire("post-write", cwd=str(tmp_path), **write(root, "src/a.py")) == expect
    assert fire("post-write", cwd=str(tmp_path), **write(root, "src/b.py")) == 2


def test_a_commit_that_moved_in_another_terminal_starts_a_worker_at_the_end_of_a_turn(events):
    root, _il, fire = events
    cov.save(root, "jcodemunch", {"on_disk": 9, "units": {"": {"repo_id": "local/repo-1", "indexed": 9, "on_disk": 9, "head": cov.head(root)}}})
    assert fire("flush") == 0
    git(root, "commit", "-q", "--allow-empty", "-m", "next")
    assert fire("flush") == 1


def test_the_worker_leaves_the_notes_of_a_project_alone(events, monkeypatch, capsys):
    """Version 5 wrote a list of folders into the root file at every session start: an uncommitted change in his project that he had not asked for."""
    root, il, fire = events
    from lib import index_build
    monkeypatch.setattr(index_build, "work", lambda root: None)
    text = "# Mine\n\n## dox index (children)\n\n<!-- dox:index:start -->\n- [`src/`](src/CLAUDE.md)\n<!-- dox:index:end -->\n"
    (root / "CLAUDE.md").write_text(text, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["index-lifecycle.py", "build", "--root", str(root)])
    monkeypatch.setattr(os, "environ", os.environ.copy())  # the worker is a process of its own and sets git's variables for itself
    il.main()
    for mode in ("session-start", "post-write", "flush", "session-end"):
        fire(mode, **write(root, "src/a.py"))
    assert (root / "CLAUDE.md").read_text(encoding="utf-8") == text and not (root / "src/CLAUDE.md").exists()
    assert capsys.readouterr().out == ""


def test_the_links_work_the_way_the_dispatcher_runs_them(events, monkeypatch):
    """It imports the script and calls `main()` without arguments."""
    root, _il, _fire = events
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(root / "elsewhere"))
    monkeypatch.setattr(Path, "resolve", lambda self, _real=Path.resolve: Path("/nowhere") if str(self) == "/tmp" else _real(self))
    chains = json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]
    links = [(event, link) for event, chain in chains.items() for link in chain if "index-lifecycle" in str(link["cmd"])]
    assert {event for event, _ in links} == {"session-start", "post-tool-use", "stop", "session-end"}
    for _event, link in links:
        script, args = dispatch._script(link)
        dispatch.run_inline(script, args, json.dumps({"session_id": "s", "cwd": str(root), **write(root, "src/new.py")}))
    assert [e["path"] for e in cov._state(root)["journal"]["entries"]] == ["src/new.py"]


def test_a_git_command_that_moves_the_commit_starts_a_worker(events):
    root, _il, fire = events
    link = next(ln for ln in json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]["post-tool-use"] if ln["id"] == "index-git-reprobe")

    def runs(command):
        return dispatch._matches(link, "Bash", {"cwd": str(root), "tool_input": {"command": command}})
    assert not runs("git status && ls") and not runs("grep -n commit notes.md")
    for command in ("git commit -m x", "cd x && git -C . checkout other", "git stash pop", "git pull --rebase"):
        assert runs(command), command
    assert fire("post-write", tool_name="Bash", tool_input={"command": "git commit -m x"}) == 1


def test_turn_and_session_end_only_matter_when_something_waits(events):
    root, il, fire = events
    assert fire("flush") == 0 and fire("session-end") == 0
    il.change(root, str(root / "src" / "a.py"), edited=True)
    assert fire("flush") == 1
    assert fire("flush") == 1  # a run was asked for moments ago
    assert fire("session-end") == 2 and fire("session-start") == 3


def test_a_dozen_sessions_in_a_row_start_one_worker_while_the_index_is_fresh(events):
    root, il, fire = events
    unit = {"repo_id": "local/web-1", "indexed": 9, "on_disk": 9, "head": cov.head(root)}
    cov.save(root, "jcodemunch", {"on_disk": 300_000, "units": {"web": unit}})
    assert [fire("session-start") for _ in range(3)] == [1, 1, 1]
    assert fire("session-start", cwd=str(root / "src")) == 2  # a part without an index
    git(root, "commit", "-q", "--allow-empty", "-m", "next")
    assert fire("session-start") == 3


def test_a_file_that_is_edited_again_during_a_run_keeps_waiting(events):
    root, il, _fire = events
    first = il.change(root, str(root / "src" / "a.py"), edited=True)["journal"]["entries"]
    second = il.change(root, str(root / "src" / "a.py"), edited=True)["journal"]["entries"]
    assert len(second) == 1 and second[0]["ts"] > first[0]["ts"]


def test_a_run_that_was_killed_goes_on_at_the_end_of_a_later_turn(events):
    root, il, fire = events
    il.plat.locked_update(cov.state_path(root), lambda s: {**s, "unfinished": True, "asked": 0})
    assert fire("flush") == 1


def test_folders_that_get_no_index(events, tmp_path, monkeypatch):
    root, il, fire = events
    git(root, "worktree", "add", "-q", "-b", "side", str(tmp_path / "wt"))
    for folder in (HOOKS, tmp_path, Path.home(), tmp_path / "wt"):
        assert il.repository(folder) is None, folder
    assert il.repository(root / "src") == root
    monkeypatch.setattr(il, "SCRATCH", {tmp_path.resolve()})  # a throwaway repository in the temporary folder
    assert il.repository(root) is None and fire("session-start") == 0


@pytest.mark.skipif(not Path("/var/tmp").is_dir(), reason="a folder of Linux and macOS")
def test_a_throwaway_repository_on_the_disk_gets_no_index_either(events, monkeypatch):
    """Where /tmp is memory, Claude Code's scratch folders lie in /var/tmp."""
    _root, il, _fire = events
    monkeypatch.setattr(il, "SCRATCH", il.shipped_scratch)
    with tempfile.TemporaryDirectory(dir="/var/tmp") as folder:
        assert il.repository(make(Path(folder) / "repo", {"a.py": "x = 1\n"})) is None


def test_the_doctor_builds_nothing(events, monkeypatch):
    _root, _il, fire = events
    monkeypatch.setenv("CLAUDE_HOOK_DOCTOR", "1")
    assert fire("session-start") == 0


def test_a_long_folder_note_is_named_once_and_never_changed(events, capsys):
    """An agent that hears it rewrites a note nobody asked it about, and in a large repository each folder has a long one: 120 times a day before."""
    root, _il, fire = events
    note, other = root / "src" / "CLAUDE.md", root / "web" / "CLAUDE.md"
    other.parent.mkdir()
    for file in (note, other):
        file.write_text("x" * 6001, encoding="utf-8")
    fire("post-write", agent_id="a1", **write(root, "src/a.py"))
    assert capsys.readouterr().out == ""
    fire("post-write", **write(root, "src/a.py"))
    assert "src/CLAUDE.md holds 6,001 characters" in json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    fire("post-write", **write(root, "src/a.py"))
    fire("post-write", **write(root, "web/b.py"))
    assert capsys.readouterr().out == "" and note.read_text(encoding="utf-8") == "x" * 6001
    assert not (root / "src" / "AGENTS.md").exists()


def test_a_session_hears_the_id_of_a_part_that_was_indexed_meanwhile(events, capsys):
    root, _il, fire = events
    old = {"repo_id": "local/web-1", "indexed": 20000, "on_disk": 20000, "built_at": 1}
    cov.save(root, "jcodemunch", {"on_disk": 300_000, "units": {"web": old}})
    assert fire("session-start") == 1
    assert fire("post-write", **write(root, "src/a.py")) == 1  # a worker was asked for moments ago
    fire("post-write", **write(root, "web/x.py"))
    assert capsys.readouterr().out == ""
    new = {**old, "repo_id": "local/src-2", "on_disk": 1234}
    cov.save(root, "jcodemunch", {"on_disk": 300_000, "units": {"web": old, "src": {**new, "indexed": 1000}}})
    fire("post-write", **write(root, "src/a.py"))
    assert capsys.readouterr().out == ""  # half of it
    cov.save(root, "jcodemunch", {"on_disk": 300_000, "units": {"web": old, "src": {**new, "indexed": 1234}}})
    fire("post-write", agent_id="a1", **write(root, "src/a.py"))
    assert capsys.readouterr().out == ""  # an agent hears it when it starts
    fire("post-write", **write(root, "src/a.py"))
    assert 'repo="local/src-2", 1,234 files' in json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    fire("post-write", **write(root, "src/a.py"))
    assert capsys.readouterr().out == ""


def test_the_first_index_of_a_small_repository_is_named_once_when_it_is_finished(events, capsys):
    root, _il, fire = events
    fire("session-start")
    cov.save(root, "jcodemunch", {"on_disk": 900, "units": {"": {"repo_id": "local/repo-1", "indexed": 898, "refused": 2, "on_disk": 900}}})
    for _ in range(2):
        fire("post-write", **write(root, "src/a.py"))
    assert capsys.readouterr().out.count('This repository has a symbol index now: jcodemunch repo=\\"local/repo-1\\", 898 files.') == 1


def test_an_edit_in_a_part_without_an_index_starts_the_worker(events):
    root, il, fire = events
    cov.save(root, "jcodemunch", {"on_disk": 300_000, "units": {"web": {"repo_id": "local/web-1"}}})
    assert fire("post-write", **write(root, "web/x.py")) == 0
    assert fire("post-write", **write(root, "src/a.py")) == 1
    cov.save(root, "jcodemunch", {"on_disk": 300, "units": {}})
    il.plat.locked_update(cov.state_path(root), lambda s: {**s, "asked": 0})
    assert fire("post-write", **write(root, "src/b.py")) == 1  # a small repository: the server reads the file itself
