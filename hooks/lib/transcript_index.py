"""transcript_index.py: where the rows stand in a transcript that tell what the owner said, so that a gate reads hundreds of megabytes once and after that only
what was added since.

`rows_back(path, kind, reach, code)` gives the rows of the last `reach` bytes, newest first, without those that no reader can use. `kind(line)` says which is which:

  "his"   words of his, an answer of his, or an interruption
  "asks"  words of Claude at the end of a turn that ask him something
  "said"  other words of Claude. Only the newest before each word of his is kept: a reader takes the first that it meets on its way back.
  ""      nothing that anybody reads

The index holds places and checksums, never text, in `state/gates/<session>.rows.json`. It counts only for the same path, the same `code` (what decides about a row),
a file that it covers as far back as somebody reads, and whose last bytes before the end of the last look are still the same. Else, after a rewrite for example,
everything is read again. `Moved` says that a row is not what it was, although the end is: the caller then reads the file itself.
"""
from __future__ import annotations

import zlib
from pathlib import Path
from typing import Callable, Iterator

from lib import gate_state

BLOCK = 1 << 20
SLACK = 1 << 20  # farther back than the reach: a last row that is taken back or half written moves the edge
TAIL = 4096


class Moved(Exception):
    """A row that the index names is not there any more."""


def _tail(fh, end: int) -> int:
    fh.seek(max(0, end - TAIL))
    return zlib.crc32(fh.read(min(TAIL, end)))


def _known(fh, path: str, size: int, reach: int, code: str) -> dict:
    """What the last look found, or an empty index that begins with the first whole line after `start`."""
    old = gate_state.load(Path(path).stem, "rows")
    if (old.get("path"), old.get("code")) == (path, code) and old["end"] <= size and old["start"] <= max(0, size - reach) and old["tail"] == _tail(fh, old["end"]):
        return old
    start = at = max(0, size - reach - SLACK)
    fh.seek(at)
    while start and at < size and (block := fh.read(BLOCK)):
        newline = block.find(b"\n")
        at += newline + 1 if newline >= 0 else len(block)
        if newline >= 0:
            break
    return {"path": path, "code": code, "start": start, "end": at, "tail": None, "rows": []}


def _add(fh, index: dict, size: int, kind: Callable[[bytes], str]) -> bytes:
    """Takes in the whole lines after `end`, and returns what stands behind the last of them: a row that is being written."""
    rows, at, rest = index["rows"], index["end"], b""
    fh.seek(at)
    while (left := size - at - len(rest)) > 0 and (block := fh.read(min(BLOCK, left))):
        *lines, rest = (rest + block).split(b"\n")
        for line in lines:
            what = kind(line)
            if what:
                if what != "his" and rows and rows[-1][2] == "said":
                    rows.pop()
                rows.append([at, len(line), what, zlib.crc32(line)])
            at += len(line) + 1
    index["end"] = at
    return rest


def rows_back(path: str, kind: Callable[[bytes], str], reach: int, code: str) -> Iterator[bytes]:
    with open(path, "rb", buffering=0) as fh:  # a few hundred short rows in places far apart
        size = fh.seek(0, 2)
        index = _known(fh, path, size, reach, code)
        before = index["tail"], index["end"]
        rest = _add(fh, index, size, kind)
        if before != (index["tail"], index["end"]) or before[0] is None:
            start = max(index["start"], index["end"] - reach - SLACK)
            index.update(start=start, tail=_tail(fh, index["end"]), rows=[row for row in index["rows"] if row[0] > start or not start])
            gate_state.save(Path(path).stem, "rows", index)
        if rest.strip():
            yield rest
        for at, length, _, check in reversed(index["rows"]):
            if at <= size - reach and size > reach:
                return
            fh.seek(at)
            line = fh.read(length)
            if zlib.crc32(line) != check:
                gate_state.path(Path(path).stem, "rows").unlink(missing_ok=True)
                raise Moved
            yield line


__all__ = ["Moved", "rows_back"]
