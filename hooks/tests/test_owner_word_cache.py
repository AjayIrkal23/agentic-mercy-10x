"""owner_word.py keeps his messages of one process per state of the transcript. Two writes within one tick of the kernel's clock carry the same time stamp, so the
time alone served the older words. The same time stamp is set by hand here."""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import owner_word  # noqa: E402

STAMP = 1_800_000_000_123_456_789


def _write(file: Path, text: str) -> None:
    row = {"type": "user", "origin": {"kind": "human"}, "timestamp": datetime.now(timezone.utc).isoformat(), "message": {"content": text}}
    file.write_text(json.dumps(row) + "\n", encoding="utf-8")
    os.utime(file, ns=(STAMP, STAMP))


def _said(file: Path) -> list:
    return [m.text for m in owner_word.of_the_task({"transcript_path": str(file)})]


def test_a_longer_text_at_the_same_time_stamp_is_read_anew(tmp_path):
    file = tmp_path / "t.jsonl"
    _write(file, "deploy it")
    assert _said(file) == ["deploy it"]
    _write(file, "do not deploy it, not before the morning")
    assert _said(file) == ["do not deploy it, not before the morning"]


def test_another_file_in_its_place_is_read_anew(tmp_path):
    """Same time, same size: only the file itself is another one."""
    file, other = tmp_path / "t.jsonl", tmp_path / "u.jsonl"
    _write(file, "deploy it")
    assert _said(file) == ["deploy it"]
    _write(other, "delete it")
    assert other.stat().st_size == file.stat().st_size
    os.replace(other, file)
    assert _said(file) == ["delete it"]
