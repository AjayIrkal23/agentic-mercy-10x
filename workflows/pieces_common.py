"""What the pieces*.py files share: git, file choice, cutting, folders, free memory. Standard library, and how git is started from `hooks/lib/safe_git.py`."""
from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.path.append(str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import safe_git  # noqa: E402

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's name for "nothing", the base of a repository without commits
BYTES_PER_LINE = 36  # counting real lines would open every file; at a million files that takes minutes
TEXT = set("""ts tsx js jsx mjs cjs mts cts vue svelte astro py go java kt kts scala rb php cs fs vb rs c h cc cpp hpp m mm swift dart lua pl sh
bash zsh ps1 bat sql prisma graphql proto css scss sass less html hbs ejs tf hcl yaml yml toml json md mdx ex exs erl clj r jl sol zig
conf cnf ini cfg service timer properties gradle cmake mk j2 tmpl csproj xcconfig""".split())
TEXT_NAME = re.compile(r"(?:^|/)(?:(?:Docker|Container|Make|Caddy|Proc|Jenkins|Gem|Rake|Vagrant)file(?:\.[\w-]+)?|\.env\.(?:example|sample|template)|go\.(?:mod|work)"
                       r"|AndroidManifest\.xml)$")
SKIP_FILE = re.compile(r"(?:^|/)(?:package-lock\.json|pnpm-lock\.yaml|yarn\.lock|go\.sum|poetry\.lock|uv\.lock|Cargo\.lock|composer\.lock)$"
                       r"|\.min\.(?:js|css)$|\.(?:map|snap|lock)$|(?:^|/)(?:generated|__generated__)/|\.(?:pb|gen|generated)\.\w+$", re.I)
# folders that a program fills by itself, and that no source folder is called; what they hold is no part of a change, also where git tracks it
TOOLS = ("graphify-out", "node_modules", "__pycache__", ".venv", ".next", ".turbo", ".playwright-mcp")
TOOL_DIR = re.compile(rf"(?:[^/]+/)*?(?:{'|'.join(map(re.escape, TOOLS))})/")


GIT_SECONDS = 180


def git(root: Path, *args: str, must: bool = False, env: dict | None = None) -> str:
    """Output of a git command. When git fails, is missing or takes too long: "", or an error with `must`, where an empty answer
    would read as "nothing changed". A repository of somebody else is always an error: its config can name a program that git starts, so git
    works there only when the owner of this PC has said once that he trusts it."""
    out, why = "", ""
    try:
        cp = subprocess.run(safe_git.argv(root, "-c", "core.quotepath=off", *args), env={**safe_git.env(root), **(env or {})}, capture_output=True, encoding="utf-8",
                            errors="replace", timeout=GIT_SECONDS)
        if cp.returncode in (0, 1):  # `diff --no-index` answers 1 when files differ
            out = cp.stdout
        else:
            why = (cp.stderr.strip().splitlines() or [f"exit code {cp.returncode}"])[0]
            if allow := re.search(r"git config --global --add safe\.directory .+", cp.stderr):
                raise ValueError(f"git does not open this repository, because its folder belongs to another user. If you trust it: {allow[0].strip()}")
    except subprocess.TimeoutExpired:
        why = f"no answer within {GIT_SECONDS} seconds"
    except OSError as exc:
        why = str(exc)
    if why and must:
        raise ValueError(f"git {args[0]} failed: {why}")
    return out


def known_base(root: Path, base: str) -> str:
    """The base when git knows it. An unknown one must not read as "nothing changed"."""
    if not git(root, "rev-parse", "--git-dir").strip():
        raise ValueError(f"{root} is not a git repository")
    for ref in filter(None, re.split(r"\.{2,3}", base)):
        if ref.startswith("-") or not git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}").strip():
            if base == "HEAD":
                return EMPTY_TREE  # no commit yet
            raise ValueError(f"git does not know the base {ref}")
    return base


def top_folder(root: Path) -> Path:
    """The folder git counts its paths from; `root` itself outside a repository."""
    return Path(git(root, "rev-parse", "--show-toplevel").strip() or root)


def changed_names(top: Path, base: str) -> set[str]:
    """Every file of any kind that differs from `base` or is new."""
    text = git(top, "diff", "--name-only", "--no-renames", "-z", base, must=True) + git(top, "ls-files", "-o", "--exclude-standard", "-z", must=True)
    return set(filter(None, text.split("\0")))


def short(rows: list[str], most: int = 20) -> list[str]:
    """The first ones, and how many more there are: a list that is cut without a word reads as complete."""
    return rows[:most] + ([f"and {len(rows) - most} more"] if len(rows) > most else [])


def is_text(name: str) -> bool:
    return (name.rsplit(".", 1)[-1].lower() in TEXT or bool(TEXT_NAME.search(name))) and not SKIP_FILE.search(name)


def about_lines(path: Path) -> int:
    """About how many lines the file has; 0 when it is empty or gone."""
    try:
        size = os.stat(path).st_size
    except OSError:
        return 0
    return max(1, size // BYTES_PER_LINE) if size else 0


def cut(files: list[tuple[str, int]], limit: int) -> list[list[tuple[str, int]]]:
    """Neighbours stay together: files in path order, a new part when the next one no longer fits. A part that is more than half full
    also ends where the top two folders change, so that a part has one subject."""
    parts: list[list[tuple[str, int]]] = []
    cur: list[tuple[str, int]] = []
    size, home = 0, ""
    for name, lines in files:
        folder = "/".join(name.split("/")[:-1][:2])
        if cur and (size + lines > limit or (folder != home and size > limit / 2)):
            parts.append(cur)
            cur, size = [], 0
        cur.append((name, lines))
        size, home = size + lines, folder
    return parts + [cur] if cur else parts


def common(names: list[str]) -> str:
    """A name for a part: its file, or the folder its files share."""
    if len(names) == 1:
        return names[0]
    try:
        return os.path.commonpath([str(PurePosixPath(n).parent) for n in names]).replace("\\", "/") or "top folder"
    except ValueError:
        return "top folder"


def run_dir(given: str | None, kind: str) -> Path:
    """The run folder: the given one, else `.claude/runs/<utc>-<kind>/` where the command runs (a migration's source stays untouched)."""
    d = Path(given).expanduser() if given else Path(".claude", "runs", f"{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}-{kind}")
    d = d.absolute()
    d.mkdir(parents=True, exist_ok=True)
    if d.parent.parts[-2:] == (".claude", "runs") and not (d.parent / ".gitignore").exists():
        write(d.parent / ".gitignore", "*\n")  # his words, notes and patches lie there, and a commit takes what git shows
    return d


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def strs(v) -> list[str]:
    return [str(x) for x in (v if isinstance(v, list) else [v] if v else []) if str(x).strip()]


def _free_windows() -> float:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "a", "b", "c", "d", "e")]
    s = Status()
    s.dwLength = ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):  # type: ignore[attr-defined]
        raise OSError("GlobalMemoryStatusEx")
    return s.avail / 1073741824


def free_gib() -> float:
    """Memory that is free now; half of all memory on a system that does not say (macOS)."""
    try:
        if os.name == "nt":
            return _free_windows()
        try:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1048576
        except OSError:
            pass
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1073741824 / 2
    except Exception:  # noqa: BLE001 - a guess is better than no plan
        return 8.0


def builders_at_once() -> int:
    """Each builder may run its own tests and type check: about two free GiB per builder."""
    return max(1, min(6, int(free_gib() / 2)))
