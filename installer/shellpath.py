"""shellpath.py: one marked block in the shell start files, so that a new terminal finds the programs (Linux, macOS).

The block puts ``bin/`` of the package (the launcher) before ``~/.local/bin`` (the programs). Files that exist get the
block at their end; when the user's login shell has none at all, as on a new Mac, the login file is created. A block of an
older version is replaced between its markers, everything else in the file stays. Pure standard library.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _p in (str(_HERE), str(_HERE.parent / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from lib import platform as plat  # noqa: E402
import receipt  # noqa: E402

BEGIN = "# >>> claude-workbench >>>"
END = "# <<< claude-workbench <<<"


def line(home: Path, claude_dir: Path) -> str:
    folder = "$HOME/.claude" if claude_dir == home / ".claude" else str(claude_dir)
    return f'export PATH="{folder}/bin:$HOME/.local/bin:$PATH"'


def files(home: Path, shell: str) -> list[Path]:
    """What exists, plus the login file of this shell when a login (ssh, a Mac's terminal) would read none of them."""
    names = [".zprofile", ".zshrc", ".bash_profile", ".bash_login", ".bashrc", ".profile"]
    found = [home / n for n in names if (home / n).is_file()]
    zsh = os.path.basename(shell or "") == "zsh"
    if not {f.name for f in found} & ({".zprofile", ".zshrc"} if zsh else {".bash_profile", ".bash_login", ".profile"}):
        found.append(home / (".zprofile" if zsh else ".profile"))
    return found


def with_block(text: str, wanted: str) -> str:
    block = f"{BEGIN}\n{wanted}\n{END}"
    start, end = text.find(BEGIN), text.find(END)
    if 0 <= start < end:
        return text[:start] + block + text[end + len(END):]
    return text + ("" if not text or text.endswith("\n") else "\n") + f"\n{block}\n"


def without_block(text: str) -> str:
    start, end = text.find(BEGIN), text.find(END)
    if not 0 <= start < end:
        return text
    return text[:start].rstrip("\n") + "\n" + text[end + len(END):].lstrip("\n")


def save(path: Path, text: str, new_mode: int = 0o644) -> bool:
    """Atomic, through a link (dotfile managers), with the file's own rights. ``text`` was read with ``surrogateescape``, so a
    byte that is not UTF-8 is written back as it was. The temporary file is private from the start: .npmrc can hold a token."""
    target, tmp = path.resolve(), ""
    try:
        mode = target.stat().st_mode & 0o777 if target.exists() else new_mode
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        plat.replace_file(tmp, target)
        return True
    except OSError:
        if tmp:
            Path(tmp).unlink(missing_ok=True)
        return False


def has_line(path: Path, wanted: str) -> bool:
    return path.is_file() and wanted in path.read_text(encoding="utf-8", errors="surrogateescape").splitlines()


def drop_line(path: Path, wanted: str) -> bool:
    """Take this line out; every other byte stays. A file that held nothing else was made for it and goes."""
    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    rest = "".join(ln for ln in text.splitlines(keepends=True) if ln.rstrip("\r\n") != wanted)
    if rest.strip() or path.is_symlink():
        return save(path, rest)
    path.unlink()
    return True


def ensure(*, dry_run: bool = False, home: Path | None = None, shell: str | None = None) -> list[tuple[str, str]]:
    if plat.IS_WINDOWS:
        return []
    home = home or Path.home()
    wanted = line(home, plat.claude_dir())
    rows = []
    for f in files(home, shell if shell is not None else os.environ.get("SHELL", "")):
        old = f.read_text(encoding="utf-8", errors="surrogateescape") if f.is_file() else ""
        new = with_block(old, wanted)
        if new != old and dry_run:
            rows.append((f.name, "WOULD-ADD the PATH block"))
        elif new != old and not save(f, new):
            rows.append((f.name, "WARN(cannot write; add this line yourself: " + wanted + ")"))
        else:
            if not dry_run:
                receipt.know("block", str(f), created=not old)
            rows.append((f.name, "PRESENT" if new == old else "ADDED the PATH block"))
    return rows


def remove(path: Path, created: bool) -> bool:
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    rest = without_block(text)
    if rest == text:
        return False
    if created and not rest.strip():
        path.unlink()
        return True
    return save(path, rest)
