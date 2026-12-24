"""A cache that trusts the time stamp alone serves the older file after two writes within one tick of the kernel's clock. Here the second write gets the time of
the first by hand, so the size or the inode has to tell them apart."""
import hashlib
import os
import sys
from pathlib import Path

from test_jcodemunch_launcher import Tool

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import index_docs  # noqa: E402
from lib.import_paths import Aliases  # noqa: E402


def write_at_the_same_time(file: Path, text: str) -> None:
    at = file.stat().st_mtime_ns
    file.write_text(text, encoding="utf-8")
    os.utime(file, ns=(at, at))


def test_a_tsconfig_that_changed_within_the_tick_is_read_again(tmp_path):
    config = tmp_path / "tsconfig.json"
    config.write_text('{"compilerOptions": {"paths": {"@/*": ["src/*"]}}}', encoding="utf-8")
    aliases = Aliases(tmp_path)
    aliases.of("")
    assert not aliases.changed()
    write_at_the_same_time(config, '{"compilerOptions": {"paths": {"@/*": ["app/code/*"]}}}')
    assert aliases.changed()


def test_the_signature_of_documents_changes_with_the_size_and_with_another_file_in_the_place(tmp_path):
    page = tmp_path / "page.md"
    page.write_text("one", encoding="utf-8")
    first = index_docs.signature(tmp_path, ["page.md"])
    write_at_the_same_time(page, "longer")
    second = index_docs.signature(tmp_path, ["page.md"])
    other, at = tmp_path / "new.md", page.stat().st_mtime_ns  # an editor that saves writes a new file and moves it into place
    other.write_text("LONGER", encoding="utf-8")
    os.utime(other, ns=(at, at))
    os.replace(other, page)
    assert len({first, second, index_docs.signature(tmp_path, ["page.md"])}) == 3


def test_the_symbol_server_reads_a_file_again_that_changed_within_the_tick(tmp_path):
    t = Tool(tmp_path)
    t.edit("same.ts", "as it was")
    t.index.file_hashes["same.ts"] = hashlib.sha256(b"as it was").hexdigest()
    assert t.refresh_before_read("r") is None  # the index holds it as it is
    write_at_the_same_time(tmp_path / "same.ts", "helper(), and more")
    assert t.refresh_before_read("r") == {"refreshed": 1}


def test_a_file_that_git_does_not_track_is_noticed_although_its_time_is_the_one_of_the_index(tmp_path):
    t = Tool(tmp_path, files=0)
    t.index.source_files.append("user.ts")
    t.untracked = ["user.ts"]
    (tmp_path / "user.ts").write_text("first", encoding="utf-8")
    assert t.refresh_before_read("r") == {"refreshed": 1}
    t.index.file_mtimes["user.ts"] = (tmp_path / "user.ts").stat().st_mtime_ns  # the index has read it now
    assert t.refresh_before_read("r") is None
    write_at_the_same_time(tmp_path / "user.ts", "helper(), and more")
    assert t.refresh_before_read("r") == {"refreshed": 1}
