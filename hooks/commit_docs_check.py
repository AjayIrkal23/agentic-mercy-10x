"""commit_docs_check.py: the git commands in a shell line, and the docs a commit leaves out. For commit-gate.py.

git_calls(command, cwd)  [(subcommand, args after it, directory), ...] in order. The line is tokenised, so quoted text never
    looks like a command or a flag. A newline, `{` and `}` end a command like `;`. `git.exe` and a quoted path to it are git;
    `cd` / `Set-Location` / `sl` / `pushd` move the directory; what `powershell -c`, `bash -c`, `cmd /c`, `iex` or `eval` runs is read too (two levels), and what
    stands behind `A=b`, `sudo`, `timeout` or `then` (`lib/shell_steps.py`). Backtick-newline continues a line. Not resolved: `git -C $var`, UNC paths.
git_commits, git_adds, git_pushes  the calls of one kind.
missing_docs(root, commit_args, add_seen)  the doc trees beside the committed code that the commit does not touch.

settings-protection-gate.py uses the tokenizer as well. An error from git means nothing to check.
"""
from __future__ import annotations

import ntpath
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

_HOOKS = Path(__file__).resolve().parent
if str(_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HOOKS))
try:
    from lib import platform as plat
except Exception:  # noqa: BLE001 - the doc gate stays fail-open without the foundation lib
    plat = type("plat", (), {"IS_WINDOWS": False})
from lib.shell_steps import SHELL_WORDS, bare  # noqa: E402

_PUNCT = ";()<>|&{}\n"  # shlex splits these out of words; a token made only of _SEP_CHARS ends a command
_SEP_CHARS = frozenset(";()&|{}\n")
_CONTINUATION = re.compile(r"`\r?\n|(?<=[ \t])\\\r?\n")  # Windows: `D:\x\` + newline is a path, not a continuation
_CONTINUATION_POSIX = re.compile(r"[`\\]\r?\n")
_DIR_COMMANDS = {"cd", "chdir", "sl", "set-location", "pushd", "push-location"}
_DASH_C_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
_GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
_BE_DIRS = {"server", "backend", "api"}
_FE_DIRS = {"src", "client", "frontend", "web", "apps", "app"}
_BE_DOCS = ("server_docs", "supabase_docs")
_FE_DOCS = ("frontend_docs",)
_CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".go", ".rs", ".java",
             ".kt", ".rb", ".php", ".vue", ".svelte", ".swift", ".cs"}
_GIT_TIMEOUT_S = 3


def _here_strings(command: str) -> str:
    """A PowerShell `@'…'@` / `@"…"@` body becomes one quoted word: a lone `'` inside one broke shlex,
    so the commit was never seen (SANTA2A-02). str.find scan, linear on any input."""
    out, i = [], 0
    while (j := command.find("@", i)) != -1:
        q = command[j + 1:j + 2]
        if q not in ("'", '"') or command[j + 2:j + 3] not in ("\n", "\r"):
            out.append(command[i:j + 1])
            i = j + 1
            continue
        end = command.find("\n" + q + "@", j + 2)
        if end == -1:
            break
        out.append(command[i:j] + '"H"')
        i = end + 3
    out.append(command[i:])
    return "".join(out)


def _segments(command: str) -> list:
    command = _here_strings(command)
    command = (_CONTINUATION if plat.IS_WINDOWS else _CONTINUATION_POSIX).sub(" ", command)
    if plat.IS_WINDOWS:  # POSIX shlex eats the backslashes of D:\Projects\x (A4-07); `x\ ` = tab completion
        command = re.sub(r"(?<![\\\"'])\\(?=[\w.\s-]|$)", "/", command)
    lex = shlex.shlex(bare(command), posix=True, punctuation_chars=_PUNCT)
    lex.whitespace_split = True
    lex.whitespace = " \t\r"  # a newline is punctuation: it ends a command
    lex.commenters = ""  # a `#` must not swallow the newline (and the next command) behind it
    segs, cur = [], []
    for tok in lex:
        if tok and set(tok) <= _SEP_CHARS:
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        segs.append(cur)
    return segs


def _join(base: str, target: str) -> str:
    target = os.path.expanduser(target)
    if plat.IS_WINDOWS:
        msys = re.match(r"/([A-Za-z])(?:/|$)", target)  # Git Bash: /d/Projects/x -> D:/Projects/x
        if msys:
            target = msys.group(1).upper() + ":" + (target[2:] or "/")
        if re.match(r"[A-Za-z]:[\\/]", target):
            return ntpath.normpath(target).replace("\\", "/")
    return os.path.normpath(target if os.path.isabs(target) else os.path.join(base, target))


def _program(token: str) -> str:
    """`& "<dir>\\Git\\cmd\\git.exe"` -> `git`; `Set-Location` -> `set-location`."""
    return ntpath.basename(token).lower().removesuffix(".exe")


def _dir_arg(args: list) -> str | None:
    for i, a in enumerate(args[:-1]):
        if a.lower() in ("-path", "-literalpath"):  # `Set-Location -Path x`
            return args[i + 1]
    return next((a for a in args if not a.startswith("-") and a.lower() != "/d"), None)


def _payload(head: str, args: list):
    """The command a nested shell runs: a string to scan, a ready segment (cmd /c), or None."""
    low = [a.lower() for a in args]
    if head in ("powershell", "pwsh"):
        for i, a in enumerate(low):
            if len(a) > 1 and "-command".startswith(a) and a.startswith("-c"):
                return " ".join(args[i + 1:])
    elif head in _DASH_C_SHELLS:
        for i, a in enumerate(args[:-1]):
            if re.fullmatch(r"-[a-z]*c[a-z]*", a):
                return args[i + 1]
    elif head == "cmd":
        for i, a in enumerate(low):
            if a in ("/c", "/k", "//c", "//k"):
                return args[i + 1:]
    elif head in ("iex", "invoke-expression", "eval"):
        return " ".join(args)
    return None


def _scan(command: str, here: str, depth: int) -> list:
    calls: list = []
    for seg in _segments(command):
        found, here = _scan_segment(seg, here, depth)
        calls += found
    return calls


def _scan_segment(seg: list, here: str, depth: int) -> tuple:
    """(git calls, the directory after this segment)."""
    seg = seg[next((i for i, word in enumerate(seg) if word not in SHELL_WORDS), 0):]  # `then git push`
    head, args = _program(seg[0]), seg[1:]
    if head in _DIR_COMMANDS:
        target = _dir_arg(args)
        return [], _join(here, target) if target else here
    if head != "git":
        body = _payload(head, args) if depth < 2 else None
        if not body:
            return [], here
        if isinstance(body, list):  # cmd /c git commit ...: the rest of the line is one command
            return _scan_segment(body, here, depth + 1)[0], here
        return _scan(body, here, depth + 1), here
    i, directory = 1, here
    while i < len(seg) and seg[i].startswith("-"):
        opt = seg[i].split("=", 1)[0]
        if opt in _GIT_OPTS_WITH_VALUE and "=" not in seg[i]:
            if opt == "-C" and i + 1 < len(seg):
                directory = _join(directory, seg[i + 1])
            i += 2
        else:
            i += 1
    return ([(seg[i], seg[i + 1:], directory)] if i < len(seg) else []), here


def git_calls(command: str, cwd: str) -> list:
    try:
        return _scan(command, cwd, 0)
    except ValueError:  # unbalanced quotes: nothing parseable
        return []


def _of_kind(command: str, cwd: str, *subs: str) -> list:
    return [(args, directory) for sub, args, directory in git_calls(command, cwd) if sub in subs]


def git_commits(command: str, cwd: str) -> list:
    return _of_kind(command, cwd, "commit")


def git_adds(command: str, cwd: str) -> list:
    return _of_kind(command, cwd, "add", "stage")  # `git stage` is git's own synonym


def git_pushes(command: str, cwd: str) -> list:
    return _of_kind(command, cwd, "push")


def _git(root: str, *args: str) -> list:
    from lib import safe_git
    proc = subprocess.run(safe_git.argv(root, *args), env=safe_git.env(root), capture_output=True, text=True,  # noqa: S603
                          timeout=_GIT_TIMEOUT_S, check=False)
    if proc.returncode != 0:
        raise OSError(proc.stderr.strip())
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def repo_root(directory: str) -> str | None:
    try:
        out = _git(directory, "rev-parse", "--show-toplevel")
    except (OSError, subprocess.SubprocessError):
        return None
    return out[0] if out else None


def _all_flag(args: list) -> bool:
    for a in args:
        if a in ("--all", "-a"):
            return True
        if a.startswith("-") and not a.startswith("--") and "a" in a[1:].split("m", 1)[0]:
            return True  # combined short flags: -am, -av
    return False


def _doc_home(root: str, file: str) -> str | None:
    """The nearest folder above ``file`` that holds a doc tree, relative to the root ("" is the root itself)."""
    folder = os.path.dirname(file)
    while True:
        if any(os.path.isdir(os.path.join(root, folder, tree)) for tree in _BE_DOCS + _FE_DOCS):
            return folder
        if not folder:
            return None
        folder = os.path.dirname(folder)


def missing_docs(root: str, commit_args: list, add_seen: bool) -> list:
    """What the commit leaves out, as text: for every doc tree beside its code files, the side whose code changed alone."""
    try:
        files = set(_git(root, "diff", "--cached", "--name-only"))
        if add_seen or _all_flag(commit_args):
            files |= set(_git(root, "diff", "--name-only"))
        if add_seen:
            files |= set(_git(root, "ls-files", "--others", "--exclude-standard"))
    except (OSError, subprocess.SubprocessError):
        return []
    sides: dict = {}
    for f in files:
        if os.path.splitext(f)[1].lower() in _CODE_EXT and (home := _doc_home(root, f)) is not None:
            sides.setdefault(home, set()).add(os.path.relpath(f, home or ".").replace("\\", "/").split("/", 1)[0])
    missing = []
    for home, tops in sides.items():
        prefix = f"{home}/" if home else ""
        for dirs, trees, side in ((_BE_DIRS, _BE_DOCS, "backend"), (_FE_DIRS, _FE_DOCS, "frontend")):
            trees = [t for t in trees if os.path.isdir(os.path.join(root, home, t))]
            if trees and tops & dirs and not any(f.startswith(tuple(f"{prefix}{t}/" for t in trees)) for f in files):
                missing.append(f"{prefix}{' or '.join(t + '/' for t in trees)} ({side} code changed)")
        link = f"{prefix}PROJECT_LINKAGES.md"
        if missing and os.path.isfile(os.path.join(root, link)) and link not in files:
            missing.append(link)
    return missing
