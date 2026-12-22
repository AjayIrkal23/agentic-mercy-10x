"""lib/index_build.py and lib/index_symbols.py: symbol indexes that are complete, that survive a kill, and that never claim more
than they hold. The engine is the stand-in of `stand_in_engines.py`.
"""
from __future__ import annotations

import sqlite3
import subprocess
import time

import pytest
from stand_in_engines import calls, git, held, later, lifecycle, make, posix, world  # noqa: F401  world is a fixture

from lib import coverage as cov
from lib import index_build as ib
from lib import index_run, shards
from lib import index_symbols as sym

pytestmark = posix


def test_a_first_build_is_complete_and_the_second_run_does_nothing(world):
    assert ib.update(world) == {"jcodemunch": "ok"}
    assert (held(world)["indexed"], held(world)["complete"], held(world)["fresh"]) == (25, True, True)
    assert len(calls(world)) == 3 and ib.update(world) == {"jcodemunch": "ok"} and len(calls(world)) == 3


def test_a_build_that_is_stopped_goes_on_where_it_was(world, monkeypatch):
    real, left = sym.engine, [1]

    def stops(*a, **k):
        if not left:
            raise index_run.Stop("memory")
        left.pop()
        return real(*a, **k)
    monkeypatch.setattr(sym, "engine", stops)
    assert ib.update(world) == {"jcodemunch": "later: memory"}
    assert (held(world)["indexed"], held(world)["complete"], held(world)["fresh"]) == (10, False, False)
    assert "10 of 25" in cov.line(world) and cov._state(world)["unfinished"] is True
    monkeypatch.setattr(sym, "engine", real)
    assert ib.update(world) == {"jcodemunch": "ok"}
    assert held(world)["complete"] and len(calls(world)) == 3 and cov._state(world)["unfinished"] is False


def test_edits_deletes_and_a_new_commit_are_found_without_any_event(world):
    ib.update(world)
    (world / "m00.py").unlink()
    (world / "new.py").write_text("y = 1\n", encoding="utf-8")
    (world / "m01.py").write_text("x = 'other'\n", encoding="utf-8")
    git(world, "add", "-A")
    git(world, "commit", "-qm", "two")
    assert held(world)["fresh"] is False
    ib.update(world)
    assert len(calls(world)) == 4 and held(world)["complete"] and held(world)["fresh"]
    paths = sym.held(world)[1]
    assert "m00.py" not in paths and "new.py" in paths


def test_a_file_deleted_without_a_commit_is_not_counted_as_missing(world):
    ib.update(world)
    (world / "m00.py").unlink()
    ib.update(world)
    assert (held(world)["indexed"], held(world)["on_disk"], held(world)["complete"]) == (24, 24, True)


def test_new_content_with_an_older_time_stamp_is_read(world):
    ib.update(world)
    (world / "m03.py").write_text("copied = 'from a backup'\n", encoding="utf-8")
    later(world / "m03.py", -90_000)
    ib.update(world)
    assert sym.held(world)[1]["m03.py"] == (world / "m03.py").stat().st_mtime_ns


def test_new_time_stamps_with_the_old_content_are_looked_at_once(world):
    """After `git checkout other && git checkout -` every file that differs between the branches is new and the same."""
    ib.update(world)
    for i in range(20):
        later(world / f"m{i:02}.py", 50)
    ib.update(world)
    n = len(calls(world))
    assert n == 5 and held(world)["complete"] and held(world)["fresh"]
    ib.update(world)
    assert len(calls(world)) == n


def test_a_file_the_engine_refuses_is_counted_and_not_tried_again(world):
    (world / "huge.py").write_text("#" * 2000, encoding="utf-8")
    ib.update(world)
    assert held(world)["refused"] == 1 and held(world)["complete"] and "25 of 26" in cov.line(world)
    n = len(calls(world))
    ib.update(world)
    assert len(calls(world)) == n


def test_a_first_batch_that_holds_only_refused_files_is_no_failure(world):
    for i in range(12):
        (world / f"a{i:02}.py").write_text("#" * 2000, encoding="utf-8")
    assert ib.update(world) == {"jcodemunch": "ok"}
    assert (held(world)["indexed"], held(world)["refused"], held(world)["complete"]) == (25, 12, True)


def test_a_file_that_breaks_the_engine_is_left_out_and_the_others_are_indexed(world):
    (world / "poison.py").write_text("x = 1\n", encoding="utf-8")
    (world / "zz.py").write_text("x = 1\n", encoding="utf-8")
    assert ib.update(world) == {"jcodemunch": "ok"}
    assert (held(world)["indexed"], held(world)["refused"]) == (26, 1)


def test_a_broken_engine_is_given_up_after_a_few_calls(world, monkeypatch):
    ib.update(world)
    for i in range(20):
        (world / f"new{i}.py").write_text("z = 1\n", encoding="utf-8")
    monkeypatch.setenv("ENGINE_FAILS", "1")
    n = len(calls(world))
    said = ib.update(world)["jcodemunch"]
    assert said.startswith("failed") and "no luck" in said and "abcdefghijkl" not in said and len(calls(world)) <= n + 4
    assert held(world)["indexed"] == 25 and held(world)["complete"] is False
    monkeypatch.delenv("ENGINE_FAILS")
    assert ib.update(world)["jcodemunch"].startswith("later")
    monkeypatch.setattr(ib, "RETRY_S", 0)
    assert ib.update(world)["jcodemunch"] == "ok" and held(world)["complete"]


def damage(db, how: str) -> None:
    """What a power cut leaves behind."""
    if how == "no longer a database":
        db.write_bytes(b"garbage" * 1000)
    elif how == "a page is gone":
        with open(db, "r+b") as f:
            f.seek(8192)
            f.write(b"\xff" * (db.stat().st_size - 8192))
    else:  # emptied, and opened by a server before the builder came: the tables are there, without the name of the repository
        db.unlink()
        with sqlite3.connect(db) as conn:
            conn.execute("create table meta (key text primary key, value text)")


@pytest.mark.parametrize("how", ["no longer a database", "a page is gone", "without a name"])
def test_an_index_that_cannot_be_read_any_more_is_built_again_once_a_day(world, monkeypatch, how):
    monkeypatch.setattr(ib, "RETRY_S", 0)
    ib.update(world)
    db = sym.db_of(world)
    (world / "new.py").write_text("y = 1\n", encoding="utf-8")
    damage(db, how)
    assert ib.update(world) == {"jcodemunch": "ok"}
    assert held(world)["complete"] and held(world)["indexed"] == 26 and len(sym.held(world)[1]) == 26
    damage(db, how)
    assert ib.update(world)["jcodemunch"].startswith("failed") and len(calls(world, "delete-index")) == 1


def test_after_a_start_of_the_machine_the_pages_are_checked_once(world, monkeypatch):
    """Nothing else notices a damaged page while no file changes, and every question gets an error."""
    ib.update(world)
    checks, real = [], sym._sound
    monkeypatch.setattr(sym, "_sound", lambda db: checks.append(db) or real(db))
    ib.update(world)
    assert checks == []
    cov.plat.locked_update(cov.state_path(world), lambda s: (s["coverage"]["jcodemunch"]["units"][""].update(built_at=1), s)[1])
    ib.update(world)
    ib.update(world)
    assert len(checks) == 1 and calls(world, "delete-index") == []
    monkeypatch.setattr(sym, "_sound", lambda db: False)
    cov.plat.locked_update(cov.state_path(world), lambda s: (s["coverage"]["jcodemunch"]["units"][""].update(built_at=1), s)[1])
    assert ib.update(world) == {"jcodemunch": "ok"} and len(calls(world, "delete-index")) == 1 and held(world)["complete"]


def test_an_index_that_is_only_busy_is_not_deleted(world, monkeypatch):
    ib.update(world)
    repo_id = held(world)["repo_ids"][0]
    assert sym.discard(repo_id) is False

    def locked(*_a):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(sym, "read", locked)
    assert sym.discard(repo_id) is False and calls(world, "delete-index") == []


def test_a_new_engine_version_reads_everything_again_once_also_when_the_first_try_dies(world, monkeypatch):
    ib.update(world)
    monkeypatch.setenv("ENGINE_VERSION", "2")
    monkeypatch.setenv("ENGINE_DIES_IN_FULL_RUN", "1")
    monkeypatch.setattr(ib, "RETRY_S", 0)
    assert ib.update(world)["jcodemunch"].startswith("failed")
    monkeypatch.delenv("ENGINE_DIES_IN_FULL_RUN")
    n = len(calls(world))
    assert ib.update(world)["jcodemunch"] == "ok"
    assert "--paths-from" not in calls(world)[n] and len(calls(world)) == n + 1
    ib.update(world)
    assert len(calls(world)) == n + 1


def test_a_new_engine_version_is_asked_again_for_what_the_old_one_refused(world, monkeypatch):
    (world / "fixtures").mkdir()
    (world / "fixtures" / "huge.py").write_text("#" * 2000, encoding="utf-8")
    ib.update(world)
    assert (held(world)["indexed"], held(world)["refused"]) == (25, 1)
    monkeypatch.setenv("ENGINE_VERSION", "2")
    monkeypatch.setenv("ENGINE_TAKES", "5000")
    ib.update(world)
    assert (held(world)["indexed"], held(world)["refused"]) == (26, 0)


def test_a_second_clone_of_the_same_repository_gets_an_index_of_its_own(world, tmp_path):
    other = make(tmp_path / "clone", {"a.py": "x = 1\n"})
    for root in (world, other):
        git(root, "remote", "add", "origin", "o/shop")
        assert ib.update(root) == {"jcodemunch": "ok"} and held(root)["complete"]
    assert held(world)["repo_ids"] != held(other)["repo_ids"]


def test_a_repository_outside_the_trusted_folders_is_added_to_them(world):
    (world.parent / "store" / "trusted.json").write_text('["/somewhere/else"]', encoding="utf-8")
    assert ib.update(world) == {"jcodemunch": "ok"} and held(world)["complete"]
    assert "/somewhere/else" in (world.parent / "store" / "trusted.json").read_text(encoding="utf-8")


@pytest.fixture
def large(world, monkeypatch):
    """The same repository with five parts of 8 files; an index holds at most 20 files, three of 8 are kept."""
    for k, v in {"WHOLE_MAX": 20, "UNIT_MAX": 8, "ACTIVE_FILES": 24}.items():
        monkeypatch.setattr(shards, k, v)
    for part in "abcde":
        (world / part).mkdir()
        for i in range(8):
            (world / part / f"f{i}.py").write_text("x = 1\n", encoding="utf-8")
    return world


def test_a_large_repository_indexes_the_parts_in_use_and_drops_the_oldest(large):
    il = lifecycle()
    ib.update(large)
    assert held(large)["repo_ids"] == [] and "no symbol index yet" in cov.line(large)  # nothing touched, nothing built
    for part in "abc":
        il.change(large, str(large / part / "f0.py"), edited=True)
        time.sleep(0.01)
    ib.update(large)
    assert set(held(large)["units"]) == {"a", "b", "c"} and held(large)["complete"] is False
    il.change(large, str(large / "d" / "f0.py"), edited=True)
    ib.update(large)
    assert set(held(large)["units"]) == {"d", "c", "b"}
    assert sym.db_of(large / "a") is None and sym.db_of(large / "d")


def test_a_large_repository_nobody_has_touched_starts_with_the_part_of_the_last_commits(large):
    git(large, "add", "c")
    git(large, "commit", "-qm", "work on c")
    ib.update(large)
    assert list(held(large)["units"]) == ["c"]


def test_a_repository_that_outgrows_one_index_replaces_it(world, monkeypatch):
    git(world, "remote", "add", "origin", "o/shop")
    subprocess.run(["jcodemunch-mcp", "index", str(world)], check=True)  # as an earlier version left it, unknown to the state
    monkeypatch.setattr(shards, "WHOLE_MAX", 20)
    (world / "a").mkdir()
    (world / "a" / "f.py").write_text("x = 1\n", encoding="utf-8")
    lifecycle().change(world, str(world / "a" / "f.py"), edited=True)
    assert ib.update(world) == {"jcodemunch": "ok"}
    assert list(held(world)["units"]) == ["a"] and sym.db_of(world) is None


def test_the_index_of_a_deleted_repository_goes_after_a_week(world, tmp_path, monkeypatch):
    (tmp_path / "disk").mkdir()
    gone, unmounted = (make(tmp_path / rel, {"a.py": "x = 1\n"}) for rel in ("gone", "disk/away"))
    for root in (gone, unmounted):
        ib.update(root)
    gone.rename(tmp_path / "bin" / "gone")
    unmounted.parent.rename(tmp_path / "bin" / "disk")
    ib.work(world)
    assert sym.db_of(gone) and sym.db_of(unmounted)  # not at once: a folder may come back
    monkeypatch.setattr(ib, "FORGET_AFTER_S", 0)
    ib.work(world)
    assert sym.db_of(gone) is None and not cov.state_path(gone).exists() and sym.db_of(unmounted) and sym.db_of(world)


def test_the_tools_are_found_without_the_profile_of_his_shell(world, monkeypatch, tmp_path):
    (tmp_path / "home" / ".local").mkdir()
    (tmp_path / "bin").rename(tmp_path / "home" / ".local" / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "plain"))
    (tmp_path / "plain").mkdir()
    (tmp_path / "home/.local/bin/git").rename(tmp_path / "plain" / "git")
    ib.work(world)
    assert held(world)["complete"]


def test_only_one_worker_per_repository(world):
    with ib.lock(cov.state_path(world).with_suffix(".lock")) as mine:
        assert mine
        ib.work(world)
    assert calls(world) == []
    ib.work(world)
    assert len(calls(world)) == 3


def test_edits_keep_waiting_until_a_run_has_really_taken_them_in(world, monkeypatch):
    il = lifecycle()
    ib.work(world)
    for i in range(60):
        il.change(world, str(world / f"new{i}.py"), edited=True)
    monkeypatch.setattr(ib, "update", lambda root: {"jcodemunch": "later: memory"})
    ib.work(world)
    assert held(world)["fresh"] is False and len(cov._state(world)["journal"]["entries"]) == 60
    monkeypatch.setattr(ib, "update", lambda root: il.change(root, str(root / "during.py"), edited=True) and {"jcodemunch": "ok"})
    ib.work(world)
    assert [e["path"] for e in cov._state(world)["journal"]["entries"]] == ["during.py"]
