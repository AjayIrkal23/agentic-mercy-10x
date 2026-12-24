"""jcodemunch_launcher.py where git cannot say what changed: a folder without git, and a file that git does not track."""
from __future__ import annotations

import hashlib
import os

from test_jcodemunch_launcher import Tool, launcher


def holds(t: Tool, name: str, text: str) -> None:
    """A file as the index has it."""
    (t.root / name).write_text(text, encoding="utf-8")
    t.index.source_files.append(name)
    t.index.file_mtimes[name] = (t.root / name).stat().st_mtime_ns
    t.index.file_hashes[name] = hashlib.sha256(text.encode()).hexdigest()


def rewrite(t: Tool, name: str, text: str) -> None:
    (t.root / name).write_text(text, encoding="utf-8")
    os.utime(t.root / name, ns=(1, 1))  # another time stamp than the index noted, however coarse the clock of the disk is


def test_a_folder_without_git_is_read_off_the_disk_before_every_answer(tmp_path):
    """The tool leaves such a folder alone: it called a function that had come into use "safe to delete, confidence 1.0"."""
    t = Tool(tmp_path, files=0, is_git=False)
    holds(t, "helper.ts", "export function helper() {}")
    holds(t, "other.ts", "const x = 1")
    for skipped in (".git", "photos"):
        (tmp_path / skipped).mkdir()
    (tmp_path / "photos" / "a.png").write_text("x", encoding="utf-8")
    assert t.refresh_before_read("r") is None and t.handed == []  # nothing changed, so nothing is read
    rewrite(t, "other.ts", "helper()")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "new.ts").write_text("helper()", encoding="utf-8")
    assert t.refresh_before_read("r") == {"refreshed": 2} and t.handed == [["new.ts", "other.ts"]]
    (tmp_path / "other.ts").unlink()
    assert t.refresh_before_read("r") and "other.ts" in t.handed[-1]


def test_a_folder_without_git_that_is_too_big_to_walk_calls_nothing_deletable(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "INLINE_FILES", 1)  # more than four times as many files are not walked
    t = Tool(tmp_path, files=0, is_git=False)
    for i in range(6):
        (tmp_path / f"f{i}.txt").write_text("x", encoding="utf-8")
    assert t.refresh_before_read("r")["note"]
    assert t.check_delete_safe(repo="r", symbol="helper")["verdict"] == "index_is_older"


def test_a_file_that_git_does_not_track_is_still_noticed_when_it_changes(tmp_path):
    """A new file is in the index long before its first commit, and git names no change of it."""
    t = Tool(tmp_path, files=0)
    holds(t, "user.ts", "export const nothing = 0")
    t.untracked = ["user.ts"]
    assert t.refresh_before_read("r") is None
    rewrite(t, "user.ts", "helper()")
    assert t.refresh_before_read("r") == {"refreshed": 1} and t.handed == [["user.ts"]]
