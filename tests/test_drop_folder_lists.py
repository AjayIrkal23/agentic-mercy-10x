"""scripts/drop_folder_lists.py: the list that version 5 kept in the root CLAUDE.md of a project goes, and nothing else does."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "drop_folder_lists.py"
spec = importlib.util.spec_from_file_location("drop_folder_lists", SCRIPT)
assert spec and spec.loader
drop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drop)

SAYS = "<!-- dox auto-syncs this block from the tree on disk; edit directories, not these lines -->\n"
LIST = ("<!-- dox:index:start -->\n" + SAYS + "- [`src/`](src/CLAUDE.md)\n  - [`src/app/(auth)/`](src/app/(auth)/CLAUDE.md)\n"
        "_… +3 more documented dir(s) not listed (cap 60)._\n<!-- dox:index:end -->\n")
HEAD = "## dox index (children)\n\n"


@pytest.mark.parametrize("above, block, below, left", [
    ("# App\n\nRules.\n\n", HEAD + LIST + "\n", "## Related docs\n\n- a\n", "# App\n\nRules.\n\n## Related docs\n\n- a\n"),  # the heading held only the list
    ("# App\n\nRules.\n", "\n" + HEAD + LIST, "", "# App\n\nRules.\n"),  # at the end of the file
    ("# App\n\n## Folders\n\nStart from src.\n\n", LIST + "\n", "## Next\n", "# App\n\n## Folders\n\nStart from src.\n\n## Next\n"),  # his words above it
    ("# App\n\n" + HEAD, LIST + "\n", "The rest is in the wiki.\n", "# App\n\n" + HEAD + "The rest is in the wiki.\n"),  # his words below it
    ("# App\n\n" + HEAD, LIST + "\n", "### More\n\ntext\n", "# App\n\n" + HEAD + "### More\n\ntext\n"),  # a part of the same section follows
    ("| a |\n|---|\n", LIST, "", "| a |\n|---|\n"),
    ("", LIST, "", ""),
])
@pytest.mark.parametrize("line_end", ["\n", "\r\n"])
def test_one_piece_is_cut_and_every_other_byte_stays(above, block, below, left, line_end):
    old, want = ((above + block + below).replace("\n", line_end).encode(), left.replace("\n", line_end).encode())
    new, gone, folders = drop.cut(old)
    assert (new, folders) == (want, 2)
    at = old.index(gone)
    assert old[:at] + old[at + len(gone):] == new


def test_a_file_in_another_encoding_keeps_its_bytes():
    above = "# App\n\nCaf\xe9\n\n".encode("latin-1")
    assert drop.cut(above + (HEAD + LIST).encode())[0] == "# App\n\nCaf\xe9\n".encode("latin-1")


@pytest.mark.parametrize("block", [
    LIST.replace("- [`src/`](src/CLAUDE.md)", "- [`src/`](src/CLAUDE.md): start here"),
    LIST.replace("- [`src/`](src/CLAUDE.md)", "- [`src/`](docs/CLAUDE.md)"),
    LIST.replace(SAYS, SAYS + "Read these first.\n"),
    LIST.replace("<!-- dox:index:end -->\n", ""),
    LIST + LIST,
    "See `<!-- dox:index:start -->` and `<!-- dox:index:end -->`.\n",
])
def test_a_block_that_somebody_wrote_in_is_left_alone(block):
    with pytest.raises(drop.LeftAlone):
        drop.cut(("# App\n\n" + HEAD + block).encode())


def _git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def world(tmp_path):
    """Three projects: one clean, one with a change of his own, one with a line of his in the block. And a copy of this package."""
    code = tmp_path / "code"
    for name, text in {"clean": f"# A\n\n{HEAD}{LIST}", "deep/edited": f"# B\n\n{HEAD}{LIST}", "his": f"# C\n\n{LIST}".replace(SAYS, "mine\n")}.items():
        (code / name / "src").mkdir(parents=True)
        (code / name / "CLAUDE.md").write_text(text, encoding="utf-8", newline="\n")
        (code / name / "src" / "CLAUDE.md").write_text("# src\n", encoding="utf-8")
        (code / name / "AGENTS.md").write_text("See CLAUDE.md\n", encoding="utf-8")
        _git(code / name, "init", "-q")
        _git(code / name, "add", "-A")
        _git(code / name, "commit", "-qm", "one")
    with open(code / "deep/edited/CLAUDE.md", "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n## New rule\n")
    for part in ("hooks/dispatch.config.json", "installer/manifest.json", "CLAUDE.md"):
        (code / "package" / part).parent.mkdir(parents=True, exist_ok=True)
        (code / "package" / part).write_text(LIST, encoding="utf-8")
    return code


def _run(world: Path, *args: str) -> tuple[int, str]:
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(world.parent / "claude"), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, str(SCRIPT), str(world), *args], capture_output=True, text=True, encoding="utf-8", env=env, check=False)
    return done.returncode, done.stdout + done.stderr


def test_looking_changes_nothing_and_says_what_would_go(world):
    before = {p: p.read_bytes() for p in world.rglob("*.md")}
    code, said = _run(world, "--skip", "nobody")
    assert {p: p.read_bytes() for p in world.rglob("*.md")} == before and not (world.parent / "claude" / "backups").exists()
    assert "would go    code/clean: " in said and 'a list of 2 folders and its heading "dox index (children)"' in said
    assert "code/deep/edited" in said and "with uncommitted changes before" in said
    assert "LEFT ALONE  code/his: line 4 was not generated: 'mine'" in said and code == 1
    assert "left out    code/package" in said and "--skip nobody: no project of that name" in said


def test_apply_takes_it_out_once_and_keeps_the_file_as_it_was(world):
    note = world / "clean" / "CLAUDE.md"
    old = note.read_bytes()
    if os.name == "posix":
        note.chmod(0o640)
    code, said = _run(world, "--apply", "--skip", "edited")
    assert note.read_bytes() == b"# A\n" and "left out    code/deep/edited" in said
    assert all(drop.START in (world / name / "CLAUDE.md").read_bytes() for name in ("deep/edited", "his", "package"))
    assert os.name != "posix" or note.stat().st_mode & 0o777 == 0o640
    assert _git(world / "clean", "status", "--porcelain").split("\n")[0] == " M CLAUDE.md"  # not committed, and nothing else is touched
    kept = list((world.parent / "claude" / "backups").rglob("*.md"))
    assert [k.read_bytes() for k in kept] == [old]
    assert "code/clean" not in _run(world, "--apply", "--skip", "edited")[1]
