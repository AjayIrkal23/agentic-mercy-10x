#!/usr/bin/env python3
"""dangerous-bash-gate.py — PreToolUse hook on Bash, PowerShell and Monitor.

Detects and blocks destructive shell commands before they execute.
A local command is denied on first detection; the same command again in the conversation is allowed
(logged as an intentional override — the model has been forced to acknowledge danger).
Data destroyed on ANOTHER machine or in its database (`ssh h '…'`, a script file sent into ssh, `kubectl exec`, `psql -h db.x`,
"$DATABASE_URL") is denied on EVERY attempt until the owner asks for a deletion in the running task
(`_lost_elsewhere`, `lib/owner_word`; audit HK-06, 2026-12-22). A local step on the same line stays local.
When he asked for a deploy, what every deploy replaces may go there: build output, old releases, a folder that the same line fills
again, `git reset --hard` to the pushed code (`_goes_with_a_deploy`). Other single deletions on a server are production-gate.py's part.

Patterns blocked:
  - rm -rf  (anywhere; suppressed only when every rm -rf segment targets temp paths or, on this
    machine, build output such as `dist` / `node_modules`); Bash `rm -r` of a project, a home, a bare
    name, a glob or an unknown variable (a folder inside a folder passes on this machine)
  - quoted command lines, heredocs, `SSH="ssh h"; $SSH …` and `r() { ssh h "$@"; }` behind ssh, kubectl /
    docker / podman exec and docker run are read like commands of their own (`_carried`)
  - SQL DELETE without WHERE, Postgres TRUNCATE, UPDATE without WHERE (one retry lifts it anywhere),
    Mongo deleteMany({}), Redis FLUSH*, docker volume rm / prune, compose down -v, system prune --volumes
  - git checkout . / git restore . / checkout -f, git stash clear, git branch -D, find -exec rm,
    `python -c "shutil.rmtree('/x')"` and node's rmSync with a literal path
  - payloads of `bash|sh -c '…'`, `eval '…'` and quoted SQL/JS given to a DB client
    (psql, mysql, sqlite3, mongosh, …) are scanned too
  - MongoDB dropDatabase() / db.<coll>.drop(); dd of=/dev/…; mkfs; curl|wget … | sh
  - rm --no-preserve-root (root filesystem destruction)
  - rm $VAR / rm ${VAR} (shell variable expansion bypass)
  - git push --force / git push -f
  - git reset --hard
  - DROP TABLE, DROP DATABASE, TRUNCATE TABLE (case-insensitive)
  - kubectl delete ns / namespace
  - aws s3 rm --recursive
  - chmod -R 777
  - find <path> -delete
  - Windows: Remove-Item/ri/del -Recurse, rd|rmdir|del /s, del /q on a drive root or bare
    wildcard (all suppressed when every target is under a temp dir; targets are split on
    whitespace AND commas), Format-Volume, Clear-Disk, `format X:`; git clean -f (not when THAT
    command has -n / --dry-run); also inside `cmd /c`, `powershell -c`, `iex`
  - PowerShell tool only: `rm|rd|rmdir -r` (Remove-Item aliases; Bash `rm -r` has its own row)
  - Natural Windows spellings (`gate_win.py`): backtick line continuation, `git.exe` / a quoted path to
    git, `<producer> | Remove-Item` pipelines (any flags, unless the producer lists only temp paths),
    `[IO.Directory]::Delete(...)`, Git Bash's `cmd //c rd //s //q`
  - Every matcher is linear in the command length: a gate that times out decides nothing
  - Heredoc / here-string bodies fed to a shell, `ssh`, `eval`/`source` or a DB client are scanned
    (P9 issue 1); a heredoc into `cat` / `tee` / an interpreter stays a file write
  - git hook bypass (`--no-verify`, commit `-n` clusters, `-c core.hooksPath|include.path`,
    `GIT_CONFIG_*` env, `HUSKY=0` / `SKIP=` before a commit/push (also exported or assigned earlier in
    the same command line, and a quoted `HUSKY="0"`), a persistent
    `git config core.hooksPath` to /dev/null, "" or a missing absolute dir): denied on EVERY attempt,
    the retry override never applies. A relative hooksPath (`.githooks`) passes. Known misses: an
    option value between a wrapper and git (`sudo -u user git commit -n`); deleting `.git/hooks/*`
    (a visible tree change, and the workbench secret scan still runs)
  - force push spellings: bundled `-fu`, `+refspec`; the backup/wip suppressor judges each segment
  - dev-server, watcher or other long-running start (`npm run dev`, `vite`, `uvicorn`, `pm2 start`, `tsc -w`,
    `vitest` without `run`, `manage.py runserver`, `streamlit run`, ...): denied until the owner asks for the start
  - every deny / override-allow writes a telemetry row

An exception is not caught here: dispatch.py denies the call when this link crashes.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from bisect import bisect_left, bisect_right
from collections import Counter
from pathlib import Path

# ---------------------------------------------------------------------------
# State directory (shared with other hooks)
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get("CLAUDE_HOOK_DOTSTATE_DIR") or SCRIPT_DIR / ".state")
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import gate_win  # noqa: E402
from lib.shell_steps import NODE_RUN, VERSION  # noqa: E402
from tool_compat import is_shell_tool  # noqa: E402


# ---------------------------------------------------------------------------
# Destructive command pattern registry
# Each entry: (compiled_regex, human_name, safe_suppression_fn | None)
# safe_suppression_fn(command) -> bool: return True to SKIP the block
# ---------------------------------------------------------------------------

# LINEAR matching (SEC1-01): dispatch treats a gate timeout (5 s) as "no decision", so a regex that
# is quadratic on a padded command switches the gate off. The lazy `head[^;|&]*?tail` shape restarted
# its scan at every head word (32 KB of `del ` = 8 s), as did `[a-z]*r[a-z]*f` on `rm -rrrr…` (59 s at
# 50 KB). `_SegMatch` finds the LEFTMOST head in a segment and looks for the tail once after it (a tail
# behind a later head is behind the first one too); `_RmRf` judges the two words after each `rm`.
_SEG_END = re.compile(r"[\n;|&]")
_NL = re.compile(r"\n")


class _SegMatch:
    """`.search(text)`: some (head, tail) pair matches inside ONE segment, in O(len(text))."""

    def __init__(self, *pairs: tuple, split=_SEG_END):
        self.pairs = pairs
        self._rx = [(h if hasattr(h, "search") else re.compile(h, re.IGNORECASE), re.compile(t, re.IGNORECASE))
                    for h, t in pairs]  # a head may be a ready matcher (`_GitSub`)
        self._split = split

    def search(self, text: str):
        for seg in self._split.split(text):
            for head, tail in self._rx:
                m = head.search(seg)
                hit = tail.search(seg, m.end()) if m else None
                if hit:
                    return hit
        return None


class _RmRf:
    """`.search(text)`: an `rm -rf` in any spelling (-rf -fr -rfv -vfr, -r -f, -f -r, --recursive
    --force). The first word after `rm` is a flag cluster (`-` + letters only) holding r and f, or
    one of two separate flags; the second word may only START like a flag (same as the old regex)."""

    _HEAD = re.compile(r"\brm\s+(?=(\S+)(?:\s+(\S+))?)", re.IGNORECASE)  # lookahead: heads never overlap
    _FLAGS = re.compile(r"-[a-z]*")

    @staticmethod
    def _starts_with(word: str, letter: str) -> bool:
        return bool(re.match(rf"-[a-z]*{letter}", word))

    def search(self, text: str):
        for m in self._HEAD.finditer(text):
            a, b = m.group(1).lower(), (m.group(2) or "").lower()
            if self._FLAGS.fullmatch(a) and (
                    ("r" in a and "f" in a) or ("f" in a and self._starts_with(b, "r"))
                    or ("r" in a and self._starts_with(b, "f"))):
                return m
            if (a == "--recursive" and b.startswith("--force")) or (a == "--force" and b.startswith("--recursive")):
                return m
        return None


class _DbDrop:
    """`.search(text)`: `dropDatabase(` or Mongo's `db.<coll>.drop()` (`\\bdb\\.\\S*\\.drop\\s*\\(\\s*\\)`), in
    O(len(text)). The one regex retried its `\\S*` from every `db.` (50 KB of `db.` = 3.5 s); only the
    FIRST `db.` of a whitespace-free token counts (its `\\S*` reaches every `.drop` behind it) and every
    `.drop(` is located once, then looked up by bisect."""

    _DROPDB = re.compile(r"\bdropDatabase\s*\(", re.IGNORECASE)
    _HEAD = re.compile(r"\bdb\.", re.IGNORECASE)
    _DROP = re.compile(r"\.drop\s*\(\s*\)", re.IGNORECASE)
    _TOKEN = re.compile(r"\S+")

    def search(self, text: str):
        hit = self._DROPDB.search(text)
        if hit:
            return hit
        drops = [m.start() for m in self._DROP.finditer(text)]
        if not drops:
            return None
        for tok in self._TOKEN.finditer(text):
            head = self._HEAD.search(text, tok.start(), tok.end())
            if head:
                k = bisect_left(drops, head.end())
                if k < len(drops) and drops[k] < tok.end():
                    return head
        return None


class _RmVar:
    """`.search(text)`: `rm $VAR` or `rm ${…}` (`\\brm\\s+(?:\\$\\w+|\\$\\{[^}]+\\})`) in O(len(text)): the
    `[^}]+\\}` part succeeds iff a `}` follows the `${` and is not its very next char, so the last `}` is
    found once instead of rescanning to the end from every `rm ${`."""

    _HEAD = re.compile(r"\brm\s+(?:\$\w+|\$\{(?=[^}]))", re.IGNORECASE)

    def search(self, text: str):
        last = text.rfind("}")
        for m in self._HEAD.finditer(text):
            if not m.group().endswith("{") or last >= m.end():
                return m
        return None


_RMRF_RE = _RmRf()
_RM_VAR = _RmVar()
_SAFE_RM_PREFIXES = ("/tmp/", "/var/tmp/", "/private/tmp/", "/private/var/folders/", "/var/folders/",  # macOS temp
                     "$TMPDIR", "${TMPDIR}", "$(mktemp")
# Always regenerated by a build or an install. `build`, `out`, `target` stay out: they can hold sources.
_BUILD_DIRS = frozenset({"node_modules", "dist", ".next", ".nuxt", ".turbo", ".parcel-cache", ".vite", ".svelte-kit",
                         "coverage", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "storybook-static",
                         "playwright-report", "test-results", ".playwright-mcp"})
_LOCKFILES = frozenset({"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb"})
# Reaches another machine: `dist` there is what production serves, so only temp paths are spared, unless he asked for a deploy.
_REMOTE_RE = re.compile(r"(?<![\w./=-])(?:ssh|sshpass|kubectl\s+exec|plink(?:\.exe)?)(?![\w./-])", re.IGNORECASE)
_SEGMENT_SPLIT = re.compile(r"&&|\|\||;|\n|\|")
_REDIRECT_RE = re.compile(r"(?<!\d)\d*&?>>?\s*&?\S+|<\s*\S+")  # (?<!\d): one try per digit run, not per digit


# `R=/tmp/x` / `export R='/tmp/x'` / `R=$(mktemp -d)` as a whole segment (a `R=x cmd` prefix does not
# count: bash expands `$R` in that command before the prefix applies).
_ASSIGN_SEG = re.compile(r"(?:(?:export|declare|local|readonly)\s+)?([A-Za-z_]\w*)="
                         r"(\"[^\"\n]*\"|'[^'\n]*'|\$\(mktemp[^)\n]*\)|[^\s'\"]*)")
_VAR_REF = re.compile(r"\$\{(\w+)\}|\$(\w+)")
_SEPS = re.compile(r"(&&|\|\||\||;|\n)")
# Where a step begins: a word in a text is no command. What stands in front of a program is blank by then (`shell_steps.bare`), a shell word is not.
_STEP = r"(?:^|[;&|\n({]|(?<![\w./$-])(?:then|do|else|elif|if|while|until)(?=\s)|(?<!\S)!(?=\s))"
_FIRST_RM = re.compile(_STEP + r"\s*(?:sudo\s+)?(rm)\b")


_USE = re.compile(r"\$\{?(\w+)")
_MKTEMP = re.compile(r"\$\(mktemp(?:(?!\$\(mktemp)[^)\n])*\)")  # not over the next one: many without `)` took the square of the length
_IN_A_CHAIN = re.compile(_MKTEMP.pattern + r"|&&")


def _chains(cmd: str, names: set):
    """`(start, name)`: does the assignment at ``start`` sit in a plain `a && b && c` list that also holds every use of the variable? Then a use runs only when the
    assignment ran. One `;`, newline, `||`, `|`, `&` or bracket ends the proof. Where each name is used last and where a list ends is read once for the whole command:
    a reading for every name took the square of the length."""
    lengths, last = sorted(set(map(len, names))), {}
    for use in _USE.finditer(cmd):
        for size in lengths[:bisect_right(lengths, len(use[1]))]:
            last[use[1][:size]] = use.start()  # `$v10` counts as a use of `v1` too
    def blank(m):
        return " " * len(m[0])
    clean = "".join(part if i % 2 else _REDIRECT_RE.sub(blank, _IN_A_CHAIN.sub(blank, part)) for i, part in enumerate(re.split(r"([;\n])", cmd)))
    ends = [m.start() for m in re.finditer(r"[;|&()\n]", clean)]
    # a use that is the target of `&>`, or stands inside `$(mktemp …)`: what comes in front of it holds a `&` or a `(` that nothing has closed
    open_there = {m.end() for m in re.finditer(r"&>\s*(?=\$)", cmd)} | {m.start() + d.start() for m in _MKTEMP.finditer(cmd) for d in re.finditer(r"(?<!^)\$", m[0])}

    def chained(start: int, name: str) -> bool:
        at = last.get(name, -1)
        i = bisect_left(ends, max(cmd.rfind(";", 0, start), cmd.rfind("\n", 0, start)) + 1)
        return at >= start and at not in open_there and (i == len(ends) or ends[i] >= at)
    return chained


def _blank_heredocs(cmd: str) -> tuple[str, set]:
    """The command with the lines of its heredocs blanked, every character in its place, and where their heads end: what follows a head is text."""
    out, heads, at = [], set(), 0
    for _start, nl, _body_end, end in _heredoc_blocks(cmd):
        out += [cmd[at:nl + 1], " " * (end - nl - 1)]
        heads.add(nl)
        at = end
    return "".join(out) + cmd[at:], heads


def _statement_ends(cmd: str) -> set:
    """`shell_steps.statement_ends`, without the lines of a heredoc."""
    from lib import shell_steps
    text, heads = _blank_heredocs(cmd)
    return shell_steps.statement_ends(text) - heads


def _literal_vars(cmd: str) -> dict:
    """This command's own `NAME=value` statements that surely run before the first `rm`: assigned
    once, before that `rm`, with no `&&` / `||` / `|` ahead of the assignment (or as a statement of its own
    behind the one that holds them, `_statement_ends`, or with every use in the
    same `&&` chain, `_chains`), and the bare name nowhere else (`unset R`, `for R in`, `read R`,
    `R+=`, `R[0]=`, `local R` ...). The value must be a plain path (no `$`, backtick, glob or `..`;
    `$(mktemp …)` allowed). Anything else stays unknown and is never expanded (santa review
    2026-10-31: order, control flow and reassignment)."""
    rm = _FIRST_RM.search(cmd)
    parts = _SEPS.split(cmd[: rm.start(1)] if rm else cmd)
    seen: dict = {}
    ends: set | None = None
    named = chained = None  # read from the whole command once, when the first name needs it
    listed, pos, before = False, 0, -1
    for i, part in enumerate(parts):
        start, pos = pos, pos + len(part)
        if i % 2:  # a separator
            listed, before = listed or part in ("&&", "||", "|"), start
            continue
        m = _ASSIGN_SEG.fullmatch(part.strip())
        if not m:
            continue
        name, val = m.group(1), m.group(2).strip("'\"")
        if name in seen:  # assigned twice: unknown, and no second scan of the whole command
            seen[name] = None
            continue
        if named is None:
            named = Counter(re.findall(r"(?<![\w${])\w+", cmd))
            named.subtract(re.findall(r"(?<=\s-)\w+(?=\s)", cmd))  # `git -C` is no use of a `C`
        plain = val.startswith("$(mktemp") or not any(c in val for c in "$`*?[")
        ok = plain and ".." not in val and named[name] == 1
        if ok and listed and chained is None:
            chained = _chains(cmd, {found[1] for p in parts[::2] if (found := _ASSIGN_SEG.fullmatch(p.strip()))})
        if ok and listed and not chained(start, name):
            ends = _statement_ends(cmd) if ends is None else ends
            ok = before in ends and parts[i + 1:i + 2] != ["|"]  # a pipe runs it in a shell of its own
        seen[name] = val if ok else None
    return {k: v for k, v in seen.items() if v}


def _is_build_output(arg: str) -> bool:
    """A relative path inside a folder every build or install recreates (`dist`, `./web/.next`, `a/node_modules`), or a lockfile: git has that one."""
    if not arg or arg[0] in "/~$\\" or ".." in arg or ":" in arg:
        return False
    parts = arg.split("/")
    return any(p in _BUILD_DIRS for p in parts) or parts[-1] in _LOCKFILES


# Everything, or everything of one kind, in a temporary folder that all sessions or all agents of one use: `/tmp/*`, `<scratchpad>/*.py`. A name in front (`part-*`) is somebody's own.
_SHARED_ALL = re.compile(r"(?:/private)?(?:/var)?/tmp/(?:claude-\d+/)?[*?.\[][^/]*(?:/|$)|/tmp/claude-\d+/.*/scratchpad/[*?.\[][^/]*(?:/|$)")


def _spared(arg: str, remote: bool) -> bool:
    shared = "*" in arg and _SHARED_ALL.match(arg)
    return ".." not in arg and not shared and (arg.startswith(_SAFE_RM_PREFIXES) or (not remote and _is_build_output(arg)))


_CD_STEP = re.compile(r"cd\s+(\"[^\"\n]*\"|'[^'\n]*'|[^\s'\"()&]+)")
_MAY_MOVE = re.compile(r"[()&]|(?<![\w-])(?:cd|pushd|popd|chdir|eval|source|exec)(?![\w-])|^\s*\.\s")


def _stands_in(seg: str, here: str, env: dict) -> str:
    """The temporary folder the next step of an `&&` list surely runs in, "" when that is not sure. ``here``: the one this step ran in."""
    step = _CD_STEP.fullmatch(_REDIRECT_RE.sub(" ", seg).strip()) if seg.lstrip().startswith("cd") else None
    if step:
        to = _VAR_REF.sub(lambda v: env.get(v.group(1) or v.group(2), v.group(0)), step.group(1).strip("'\"")).rstrip("/")
        to = to if to[:1] in ("", "/", "~", "$", "-", "\\") else f"{here}/{to}" if here else ""
        return to if ".." not in to and f"{to}/".startswith(_SAFE_RM_PREFIXES) else ""
    if not here or seg.count("'") % 2 or seg.count('"') % 2 or _MAY_MOVE.search(_REDIRECT_RE.sub(" ", seg)):
        return ""
    return here


def _rm_is_safe(cmd: str, remote: bool = False, matcher=None, spared=_spared) -> bool:
    """Suppress the rm -rf block only when EVERY rm -rf segment deletes nothing but
    temp paths (test scaffolding) or local build output. Judged per segment and per argument, so
    `rm -rf /tmp/x && rm -rf ~/src` or `rm -rf /tmp/../etc` is not safe. `$R` / `${R}` resolve
    through the command's own literal `R=/tmp/...` statements (`_literal_vars`), and a bare name through
    the `cd /tmp/x &&` in front of it (`_stands_in`)."""
    matcher = matcher or _RMRF_RE
    env, here = _literal_vars(cmd), ""
    parts = _SEPS.split(cmd)
    for seg, joint in zip(parts[::2], ["", *parts[1::2]]):
        stood, here = here if joint == "&&" else "", _stands_in(seg, here if joint == "&&" else "", env)
        if not matcher.search(seg):
            continue
        seg = _REDIRECT_RE.sub(" ", seg)  # `2>/dev/null`, `>/dev/null 2>&1` are not targets
        m = re.search(r"\brm\b(.*)", seg)
        args = [a.strip("'\"") for a in (m.group(1).split() if m else []) if not a.startswith("-")]
        args = [_VAR_REF.sub(lambda v: env.get(v.group(1) or v.group(2), v.group(0)), a) for a in args]
        args = [f"{stood}/{a}" if stood and a[:1] not in ("", "/", "~", "$", "\\", "`") else a for a in args]
        if not args or not all(spared(a, remote) for a in args):
            return False
    return True


# `rm -r` without -f, at a command position only (`git rm -r --cached x` is git's)
_RM_R = re.compile(rf"(?:{_STEP}|\bsudo\s)\s*(?:\\|(?:/usr)?/bin/)?rm\s+(?:-[a-zA-Z]+\s+){{0,3}}(?:-(?=[a-zA-Z]*r)[a-zA-Z]+|--recursive)(?![\w-])",
                   re.IGNORECASE)


def _narrow_or_spared(arg: str, remote: bool) -> bool:
    """Every real local `rm -r` in two weeks was a clean-up of one named folder. So a folder inside a folder passes; a
    project, one of its main folders (`~/shop/server`), a home, a bare name, a glob or an unknown variable does not."""
    if _spared(arg, remote):
        return True
    path = os.path.expanduser(arg).rstrip("/")
    if remote or ".." in path or ":" in path or any(c in path for c in "$`*?[\\"):
        return False
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if ".git" in parts or len(parts) < (4 if path.startswith("/") else 2):
        return False
    return not any(os.path.exists(os.path.join(p, ".git")) for p in (path, os.path.dirname(path)))


def _rm_r_is_safe(cmd: str, remote: bool = False) -> bool:
    return _rm_is_safe(cmd, remote, _RM_R, _narrow_or_spared)


class _SeqMatch:
    """`.search(text)`: the parts occur in this order inside ONE segment, in O(len(text)) (leftmost hit of each)."""

    def __init__(self, *parts: str, split=_SEG_END):
        self._parts = [re.compile(p, re.IGNORECASE) for p in parts]
        self._split = split

    def search(self, text: str):
        for seg in self._split.split(text):
            pos, m = 0, None
            for rx in self._parts:
                m = rx.search(seg, pos)
                if not m:
                    break
                pos = m.end()
            if m:
                return m
        return None


_FIND_EXEC_RM = _SeqMatch(r"\bfind\s", r"\s-exec(?:dir)?\s+(?:sudo\s+)?rm\b", split=re.compile(r"[\n|&]"))


def _find_is_safe(cmd: str, remote: bool = False) -> bool:
    """`find <paths> … -delete | -exec rm`: every start path is spared (temp, or local build output)."""
    for seg in re.split(r"&&|\|\||\n|\||(?<!\\);", cmd):
        m = re.search(r"\bfind\s+(.*)", seg)
        if not m or not re.search(r"\s-delete\b|\s-exec(?:dir)?\s+(?:sudo\s+)?rm\b", seg):
            continue
        roots = []
        for word in m.group(1).split():
            if word[0] in "-(!\\":
                break
            roots.append(word.strip("'\""))
        if not roots or not all(_spared(r.rstrip("/") + "/", remote) for r in roots):
            return False
    return True


_PIPED_RM = _SeqMatch(r"\|(?:\s{6,}|\s*xargs\s[^\n;&|]{0,200}?\s)(?:rm|shred|unlink)(?=\s|$)", split=re.compile(r"[\n;&]"))  # `bare` leaves only the spaces of `xargs`; `ls x | rm` reads nothing


def _piped_rm_is_safe(cmd: str, remote: bool = False) -> bool:
    """`find /tmp/x -name '*.log' | xargs rm`: every folder that `find`, `ls` or `fd` looks into is spared. A list that was made before (`cat gone.txt | xargs rm`) stays ordinary work."""
    for seg in re.split(r"[\n;&]", cmd):
        if hit := _PIPED_RM.search(seg):
            words = [w.strip("'\"") for w in seg[:hit.start()].partition("|")[0].split()]
            roots = [w for w in words[1:] if "/" in w or w[:1] == "~"]
            if words[:1] in (["find"], ["ls"], ["fd"]) and not (roots and all(_spared(r.rstrip("/") + "/", remote) for r in roots)):
                return False
    return True


class _SqlAll:
    """`.search(text)`: a statement starting with ``head`` and no WHERE after it, or, with ``truncate``, Postgres'
    TRUNCATE without the word TABLE when a database client is on the line (coreutils has a `truncate` too).
    Judged per `;`, linear."""

    _WHERE = re.compile(r"\bwhere\b", re.IGNORECASE)
    _TRUNC = re.compile(r"\btruncate\s+(?!-|table\b)\w", re.IGNORECASE)

    def __init__(self, head: str, truncate: bool = False):
        self._head = re.compile(head, re.IGNORECASE)
        self._truncate = truncate

    def search(self, text: str):
        hit = self._TRUNC.search(text) if self._truncate and _DB_RE.search(text) else None
        if hit:
            return hit
        for stmt in text.split(";"):
            m = self._head.search(stmt)
            if m and not self._WHERE.search(stmt, m.end()):
                return m
        return None


_DB_RE = re.compile(r"(?<![\w./-])(?:psql|mysql|mariadb|sqlcmd|clickhouse-client|mongosh|mongo|redis-cli)(?![\w./-])",
                    re.IGNORECASE)
_DB_URL_HOST = re.compile(r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?)://(?:[^\s/@'\"]*@)?([^\s/:?'\",]+)",
                          re.IGNORECASE)
_DB_HOST = re.compile(r"\s(?:-h\s*|--host[= ]\s*)['\"]?([^\s'\"]+)")
_DB_ENV_URL = re.compile(r"\$\{?\w*(?:URL|URI|DSN|CONN)")


def _db_elsewhere(text: str) -> bool:
    """A database client on the line connects to another machine, or to a URL variable nobody can read here. A
    bare client, localhost and a one-word host (a compose service) are this machine's own test databases."""
    hosts = _DB_URL_HOST.findall(text)
    for seg in _SEG_END.split(text):
        m = _DB_RE.search(seg)
        if m:
            if _DB_ENV_URL.search(seg, m.end()):
                return True
            hosts += _DB_HOST.findall(seg, m.end())
    return any("$" in h or ("." in h and not h.startswith(("127.", "0.0.0.0", "/", "host.docker."))) for h in hosts)


def _rm_var_is_safe(cmd: str, remote: bool = False) -> bool:
    """`rm $R` passes only when it sits in a segment and every target resolves to a temp path."""
    return any(_RM_VAR.search(s) for s in _SEGMENT_SPLIT.split(cmd)) and _rm_is_safe(cmd, remote, _RM_VAR)


_SAFE_PUSH_REFS = ("backup/", "archive/", "bak/", "wip/")


def _git_push_force_is_safe(cmd: str) -> bool:
    """Suppress only when EVERY force-push segment names a backup/archive/bak/wip ref among its own
    non-flag words (audit 07 issue 3: `git push --force origin main && ls wip/` used to pass)."""
    seen = False
    for seg in _GIT_SEG.split(cmd):
        if not _GIT_PUSH_RE.search(seg):
            continue
        seen = True
        m = _GIT_PUSH_HEAD.search(seg)
        words = [w.strip("'\"") for w in seg[m.end():].split()] if m else []
        if not any(r in w for w in words if not w.startswith("-") for r in _SAFE_PUSH_REFS):
            return False
    return seen


# Windows / PowerShell deletes. Names count only at a command position, so `grep -ri x -r .`
# is not `ri`. Same target judgement as rm -rf: suppressed only when every target is temp.
_CMDPOS = r"(?<![\w./\\-])"
_R_FLAG = r"\s-r(?:ecurse|ecurs|ecur|ecu|ec|e)?(?![\w-])"  # -r .. -Recurse (PowerShell abbreviations)
_WIN_DELETE_RE = _SegMatch(
    (_CMDPOS + r"(?:remove-item|ri|del|erase)(?![\w./-])", _R_FLAG),
    (_CMDPOS + r"(?:rm|rd|rmdir)(?![\w./-])", r"\s-recurse(?![\w-])"),
    (_CMDPOS + r"(?:rd|rmdir|del|erase)(?![\w./-])", r"\s//?s(?![\w/\\.-])"),  # `//s`: Git Bash's cmd //c
)
# SANTA1-04: in the PowerShell tool rm / rd / rmdir ARE Remove-Item, so `-r` is `-Recurse`. Only at a
# real command position (segment start, or after `{` / `(`): `git rm -r --cached x` is git, not an alias.
_PS_DELETE_RE = _SegMatch(*_WIN_DELETE_RE.pairs, (r"(?:^|[{(\"'])\s*(?:rm|rd|rmdir)(?![\w./-])", _R_FLAG))
_DEL_Q_RE = _SegMatch((_CMDPOS + r"(?:del|erase)(?![\w./-])", r"\s//?q(?![\w/\\.-])"))
_WIN_WORD_RE = re.compile(_CMDPOS + r"(?:remove-item|ri|del|erase|rm|rd|rmdir)(?![\w./-])(.*)", re.IGNORECASE)
_WIN_TEMP = tuple(p.lower() for p in _SAFE_RM_PREFIXES) + (
    "$env:temp/", "$env:tmp/", "$env:tmpdir/", "${env:temp}/", "${env:tmp}/", "%temp%/", "%tmp%/")


def _win_args(seg: str) -> list[str]:
    """Targets of a delete segment: not -Flags, not cmd's one-letter /s /q. A PowerShell array
    (`$env:TEMP\\a,D:\\proj`, quoted or not) is several targets: split on whitespace AND commas."""
    m = _WIN_WORD_RE.search(_REDIRECT_RE.sub(" ", seg))
    text = (m.group(1) if m else "").replace('"', "").replace("'", "")
    return [a for a in re.split(r"[\s,]+", text)
            if a and not a.startswith("-") and not re.fullmatch(r"//?[A-Za-z]", a)]


def _all_temp(args: list[str]) -> bool:
    """Every (lower-cased, `/`-separated) target is under a temp dir; no target at all is not safe."""
    return bool(args) and all((a.startswith(_WIN_TEMP) or "/appdata/local/temp/" in a) and ".." not in a
                              for a in args)


def _win_delete_is_safe(cmd: str, rx=_WIN_DELETE_RE) -> bool:
    for seg in _SEGMENT_SPLIT.split(cmd):
        if rx.search(seg) and not _all_temp([a.replace("\\", "/").lower() for a in _win_args(seg)]):
            return False
    return True


def _ps_delete_is_safe(cmd: str) -> bool:
    return _win_delete_is_safe(cmd, _PS_DELETE_RE)


def _pipe_delete_is_safe(cmd: str) -> bool:
    """`<producer> | Remove-Item` is fine only when the producer (first stage) lists nothing but temp paths."""
    for stmt in gate_win.STATEMENT_SPLIT.split(cmd):
        if gate_win.PIPE_DELETE_PS.search(stmt) and not _all_temp(gate_win.pipeline_producer_args(stmt)):
            return False
    return True


def _dotnet_delete_is_safe(cmd: str) -> bool:
    hits = [m.group(1).strip().replace("\\", "/").lower() for m in gate_win.DOTNET_FIRST_ARG.finditer(cmd)]
    return _all_temp(hits)


def _del_q_is_narrow(cmd: str) -> bool:
    """`del /q` is a bulk delete only on a drive root or a bare wildcard (`*`, `*.*`, `X:\\*`)."""
    for seg in _SEGMENT_SPLIT.split(cmd):
        if _DEL_Q_RE.search(seg) and any(
                re.fullmatch(r"(?:[a-z]:)?(?:\.?/)?\*(?:\.\*)?|[a-z]:|", a.replace("\\", "/").lower().rstrip("/"))
                for a in _win_args(seg)):
            return False
    return True


class _GitSub:
    """`.search(text)`: `git` plus any global options (`-C <dir>`, `-c k=v`, `--git-dir <x>`, `--no-pager`,
    `--work-tree=<x>`) plus a subcommand matching ``sub``, so `git -C repo reset --hard` is still caught.
    Linear (SANTA1C-01): an option's argument never starts with `-` (`-C -C -C` is three plain flags, not
    `-C` eating `-C`: Fibonacci parses in the old nested regex), the options are walked token by token
    with no backtracking across tokens, and the next `git` is looked for past the options a failed start
    consumed (`git -C git -C git …` restarted the walk at every `git`: 98 s at 110 KB)."""

    _START = re.compile(r"\bgit(?:\.exe)?\s+", re.IGNORECASE)
    _OPT = re.compile(r"(?:-[Cc]\s+(?!-)\S+|--(?:git-dir|work-tree|namespace|config-env)\s+(?!-)\S+"
                      r"|--?\w[\w.-]*(?:=\S+)?)\s+")

    def __init__(self, sub: str):
        self._sub = re.compile(sub, re.IGNORECASE)

    def search(self, text: str, pos: int = 0):
        while True:
            m = self._START.search(text, pos)
            if not m:
                return None
            pos = m.end()
            while True:
                o = self._OPT.match(text, pos)
                if not o:
                    break
                pos = o.end()
            hit = self._sub.match(text, pos)
            if hit:
                return hit
# `git clean` judged per command segment (a lone `&` splits too, `2>&1` does not): the dry-run flag
# must be among THAT segment's own flags, not `git log -n 5` or `grep -rn` further down the line.
_GIT_SEG = re.compile(r"&&|\|\||;|\n|\||(?<!>)&(?!>)")
_GIT_CLEAN_HEAD = _GitSub(r"clean(?![\w-])")
# `-(?=[a-zA-Z]*f)[a-zA-Z]+` = `-[a-zA-Z]*f[a-zA-Z]*` here (the trailing guard makes the letter run whole),
# without the two-star backtracking: one 20 KB `-ffff…x-` word took 2.7 s (PKG gates)
_GIT_FORCE = r"(?<=\s)(?:-(?=[a-zA-Z]*f)[a-zA-Z]+|--force)(?![\w-])"
_GIT_CLEAN_RE = _SegMatch((_GIT_CLEAN_HEAD, _GIT_FORCE), split=_GIT_SEG)
_DRY_FLAG = re.compile(r"-[a-zA-Z]*n[a-zA-Z]*|--dry-run")
_GIT_PUSH_HEAD = _GitSub(r"push(?![\w-])")
# audit 07 issue 3: a bundled `-fu` and a `+refspec` force too; `--force-with-lease` / `--force-if-includes`
# stay out (after the first `-` comes `-`, not a letter)
# `-(?=[a-zA-Z]*f)[a-zA-Z]+(?![\w-])` decides exactly like `-[a-zA-Z]*f[a-zA-Z]*(?![\w-])` (the letter run
# must be whole either way) without the two-star backtracking that is quadratic on one long `-ffff…x` word
_GIT_PUSH_RE = _SegMatch((_GIT_PUSH_HEAD, r"(?<=\s)(?:--force(?![-\w])|-(?=[a-zA-Z]*f)[a-zA-Z]+(?![\w-])"
                                          r"|\+[\w./-]+(?::[\w./-]*)?)"), split=_GIT_SEG)


def _git_clean_is_dry(cmd: str) -> bool:
    """True when EVERY forced `git clean` in the command carries -n / --dry-run (before any `--`)."""
    head, force = _GIT_CLEAN_HEAD, re.compile(_GIT_FORCE, re.IGNORECASE)
    for seg in _GIT_SEG.split(cmd):
        m = head.search(seg)
        if not m or not force.search(seg, m.end()):
            continue
        for tok in seg[m.end():].split():
            tok = tok.strip("'\"")
            if tok == "--":
                return False
            if _DRY_FLAG.fullmatch(tok):
                break
        else:
            return False
    return True


# --- git hook bypass: a token walk per segment over shlex output (linear; no regex over the segment) ---
_GIT_HOOK_KEYS = re.compile(r"^(?:core\.hookspath|include\.path|includeif\..*\.path)$")  # keys are lower-cased
_GIT_PROTECTED = frozenset({"commit", "push", "merge", "cherry-pick", "rebase", "am", "revert"})
_GIT_GLOBAL_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
                                    "--exec-path"})
_COMMIT_VALUE_LETTERS = frozenset("mFCct")        # -mn is a message "n"; scanning stops here
_COMMIT_OPTIONAL_VALUE_LETTERS = frozenset("uS")   # -uno is --untracked-files=no
_GIT_ENV = re.compile(r"^GIT_CONFIG_(?:COUNT|PARAMETERS|KEY_\d+|VALUE_\d+)=")
_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
_WRAPPERS = frozenset({"env", "sudo", "command", "exec", "nohup", "time", "nice", "mercy-run"})
# husky off / pre-commit's skip list; `HUSKY=` is a quoted value after quote stripping (`HUSKY="0"`): judged a switch
_HOOK_SWITCH_ENV = re.compile(r"^(?:HUSKY=0?|SKIP=\S*)$")
_EXPORTERS = frozenset({"export", "declare", "typeset"})
_NO_HOOK_TO_SKIP = frozenset("clone fetch init ls-remote ls-files archive diff log show status rev-parse cat-file grep blame".split())  # `git -c core.hooksPath=/dev/null clone` keeps a stranger's hooks out
_CONFIG_SCOPE_FLAGS = frozenset({"--local", "--global", "--system", "--worktree", "--add", "--replace-all"})


def _has_files(d: str) -> bool:
    """A real hook dir: exists and is not empty (fail-closed False on any error)."""
    try:
        return os.path.isdir(d) and any(os.scandir(d))
    except OSError:
        return False


_GIT_BYPASS_NAME = "git hook bypass (--no-verify / -n / core.hooksPath / GIT_CONFIG_*)"
_NO_OVERRIDE = frozenset({_GIT_BYPASS_NAME})


def _tokens(seg: str) -> list:
    try:
        return shlex.split(seg.replace("\\", "/"), posix=True)  # values are never inspected: `\` -> `/` is safe
    except ValueError:
        return seg.split()


def _prog(tok: str) -> str:
    """`/usr/bin/git.exe` -> `git` (no str.removesuffix: Python 3.8)."""
    p = os.path.basename(tok).lower()
    for suf in (".exe", ".cmd"):
        if p.endswith(suf):
            p = p[:-len(suf)]
    return p


def _noverify_flag(tok: str, sub: str) -> bool:
    if tok.startswith("--"):
        return len(tok) >= 6 and "--no-verify".startswith(tok)   # git accepts any unambiguous prefix
    if sub != "commit" or not tok.startswith("-") or len(tok) < 2:
        return False
    for ch in tok[1:]:                                           # -an, -sn, -qn: clusters
        if ch == "n":
            return True
        if ch in _COMMIT_VALUE_LETTERS or ch in _COMMIT_OPTIONAL_VALUE_LETTERS:
            return False
    return False


class _Hit:
    """Truthy match stand-in carrying what the deny text names."""

    def __init__(self, why: str, sub: str = ""):
        self.why, self.sub = why, sub


class _GitBypass:
    """`.search(text)`: a git command that bypasses the repo's hooks, judged per segment over shlex
    tokens. Runs on the quote-stripped text, so `-m "… --no-verify"` is gone before the walk."""

    def search(self, text: str):
        armed = False  # `export HUSKY=0` / a bare `HUSKY=0` earlier in the line reaches a later git (REVERIFY R4)
        for seg in _GIT_SEG.split(text):
            if not armed and ("HUSKY=" in seg or "SKIP=" in seg):
                pre = _tokens(seg)
                if pre and (pre[0].lower() in _EXPORTERS or all(_ASSIGN.match(t) for t in pre)):
                    armed = any(_HOOK_SWITCH_ENV.match(t) for t in pre)
            if "git" not in seg.lower():                          # cheap pre-filter (GIT_CONFIG_ contains it)
                continue
            toks = _tokens(seg)
            env_hit, switch, i = False, False, 0
            while i < len(toks) and (_ASSIGN.match(toks[i]) or _prog(toks[i]) in _WRAPPERS
                                     or (i and toks[i - 1].lower() in ("sudo", "env") and toks[i].startswith("-"))):
                env_hit = env_hit or bool(_GIT_ENV.match(toks[i]))
                switch = switch or bool(_HOOK_SWITCH_ENV.match(toks[i]))
                i += 1
            if toks[:1] and toks[0].lower() == "export" and any(_GIT_ENV.match(t) for t in toks[1:]):
                return _Hit("GIT_CONFIG_* export")
            if i >= len(toks) or _prog(toks[i]) != "git":
                continue
            if env_hit:
                return _Hit("GIT_CONFIG_* override")
            i, override = i + 1, False
            while i < len(toks) and toks[i].startswith("-"):     # global options
                opt, _, val = toks[i].partition("=")
                if opt in ("-c", "--config-env"):              # --config-env=<key>=<ENVVAR> sets a key too
                    kv = val if val else (toks[i + 1] if i + 1 < len(toks) else "")
                    override = override or bool(_GIT_HOOK_KEYS.match(kv.split("=", 1)[0].lower()))
                    i += 1 if val else 2
                elif opt in _GIT_GLOBAL_WITH_VALUE and not val:
                    i += 2
                else:
                    i += 1
            sub = toks[i].lower() if i < len(toks) else ""
            if override and sub not in _NO_HOOK_TO_SKIP:
                return _Hit("core.hooksPath / include.path override")
            if sub == "config":  # a persistent core.hooksPath to nowhere switches every hook off (SP-6)
                rest = [t for t in toks[i + 1:] if t not in _CONFIG_SCOPE_FLAGS]
                if len(rest) >= 2 and rest[0].lower() == "core.hookspath":
                    val = rest[1]  # a quoted value reads as "" after quote stripping: judged empty
                    # py3.13+ ntpath.isabs("/tmp/x") is False (rooted, no drive): a rooted value is absolute too
                    rooted = os.path.isabs(val) or val[:1] in ("/", os.sep)
                    if val in ("", "/dev/null", "NUL", "nul") or (rooted and not _has_files(val)):
                        return _Hit("core.hooksPath set to an empty or missing hook dir", "config")
                continue
            if sub not in _GIT_PROTECTED:
                continue
            if switch or armed:  # husky / pre-commit read these to skip every hook
                return _Hit("HUSKY=0 / SKIP= hook switch", sub)
            for tok in toks[i + 1:]:
                if tok == "--":
                    break
                if _noverify_flag(tok, sub):
                    return _Hit("--no-verify", sub)
        return None


def _git_bypass_reason(hit) -> str:
    sub = getattr(hit, "sub", "") or "commit/push"
    return (f"Not run: `git {sub}` would skip the repository's git hooks (`--no-verify` / `-n` / `core.hooksPath` / "
            "`GIT_CONFIG_*`). They are the owner's policy. Without the bypass the command runs, and the hook says what to fix. "
            "Sending it again does not help.")


_WIN_DELETE_NAME = "Remove-Item -Recurse / rd /s / del /s (recursive delete)"
_PIPE_DELETE_NAME = "pipeline into Remove-Item / del (deletes whatever the producer lists)"
_AT_THE_START = _STEP + r"[ \t]*(?:sudo[ \t]+(?:-\w+[ \t]+){0,4})?"
# Not here: `git worktree remove --force`. It was clean-up in all 15 cases of 15 days, one stop a day for nothing
_A_DATABASE_GOES = re.compile(_AT_THE_START + NODE_RUN + rf"(?:[\w.~$/-]{{0,200}}/)?(?:prisma{VERSION}\s+(?:migrate\s+reset|db\s+push\s[^\n;|&]{{0,200}}?--force-reset)|sequelize(?:-cli)?{VERSION}\s+db:drop|(?:rails|rake)\s+db:(?:drop|reset)"
                             rf"|php\s+artisan\s+(?:migrate:(?:fresh|reset)|db:wipe)|python[\d.]*\s+\S{{0,100}}manage\.py\s+(?:flush|reset_db)|drizzle-kit{VERSION}\s+drop|typeorm\S{{0,20}}\s[^\n;|&]{{0,200}}?schema:drop"
                             r"|mongorestore\s[^\n;|&]{0,400}?--drop\b|dropdb\s)", re.MULTILINE)
# "test" inside another word is none: the version "latest" of a tool, a database `contest_entries`. `shoptest` and `testdb` are. `CI=1` only keeps a tool from asking
_A_TEST_DATABASE = re.compile(r"(?i)(?<![a-z])(?:e2e|scratch|tmp|temp|shadow|ci(?!=)|(?![a-z]*(?:latest|greatest|fastest|contest|protest|attestat|testimon|testament))[a-z]{0,40}test[a-z]{0,20})(?![a-z])")
_PORT_ENDS = re.compile(_AT_THE_START + r"(?:kill\s[^\n;|&]{0,40}?(?:\$\(|`)\s*(?:sudo\s+)?(?:lsof|fuser)\s|fuser\s+(?:-\w+\s+){0,3}?-\w*k|(?:npx\s+)?(?:kill-port|fkill)\s)|\blsof\s[^\n;&|]{0,200}\|\s*(?:xargs\s[^\n;&|]{0,40})?kill\b", re.MULTILINE)


def _started_it_here(cmd: str) -> bool:
    """`npx vite preview --port 5199 & ...; kill $(lsof -ti:5199)`: the line ends what it started."""
    hit = _PORT_ENDS.search(cmd)
    ports = re.findall(r"\b\d{4,5}\b", cmd[hit.start():hit.start() + 200]) if hit else []
    return bool(ports) and all(re.search(rf"(?:port|PORT|:|=)\D?{port}\b", cmd[:hit.start()]) for port in ports)


_PHONE_APP = re.compile(_AT_THE_START + r"adb\s+(?:-s\s+\S+\s+|-\w\s+){0,3}(?:uninstall|shell\s+(?:pm|cmd\s+package)\s+(?:clear|uninstall))\s+(?:(?:-\w|--user\s+\d+)\s+){0,3}(?P<app>[\w.]+)", re.MULTILINE)


def _app_comes_back(cmd: str) -> bool:
    """The app he builds: the same line installs it anew, starts it, or works on an emulator."""
    if re.search(r"\badb\s+(?:-s\s+\S+\s+|-\w\s+){0,3}install(?:-multiple)?\s|-s\s+emulator-|\s-e\s", cmd):
        return True
    return all(f"{m['app']}/" in cmd or re.search(rf"monkey\s[^\n;|&]*-p\s+{re.escape(m['app'])}\b", cmd) for m in _PHONE_APP.finditer(cmd))


DANGEROUS_PATTERNS: list[tuple] = [
    (
        _RMRF_RE,
        "rm -rf (recursive force delete)",
        _rm_is_safe,
    ),
    (
        # `--force(?![-\w])`: --force-with-lease / --force-if-includes refuse to
        # overwrite work the pusher has not seen; only a bare --force does (WP3)
        _GIT_PUSH_RE,
        "git push --force (overwrites remote history)",
        _git_push_force_is_safe,
    ),
    (
        _GitSub(r"(?:reset\s+(?:[^\s;|&]+\s+){0,4}?--hard\b|switch\s+(?:[^\s;|&]+\s+){0,4}?(?:--discard-changes|--force|-f)(?=[\s;|&)]|$))"),
        "git reset --hard (discards uncommitted changes)",
        None,
    ),
    (
        _WIN_DELETE_RE,
        _WIN_DELETE_NAME,
        _win_delete_is_safe,
    ),
    (
        _DEL_Q_RE,
        "del /q on a drive root or wildcard (bulk delete)",
        _del_q_is_narrow,
    ),
    (
        re.compile(r"\b(?:Format-Volume|Clear-Disk)\b|(?:^|[;&|(]\s*)format(?:\.com)?\s+[A-Za-z]:", re.IGNORECASE),
        "Format-Volume / Clear-Disk / format (wipes a disk)",
        None,
    ),
    (
        _GIT_CLEAN_RE,
        "git clean -f (deletes untracked files)",
        _git_clean_is_dry,
    ),
    (_GitBypass(), _GIT_BYPASS_NAME, None),  # in _NO_OVERRIDE: denied on every attempt
    (
        re.compile(
            r"\bDROP\s+(?:TABLE|DATABASE|SCHEMA|INDEX)\b",
            re.IGNORECASE,
        ),
        "SQL DROP statement (irreversible schema destruction)",
        None,
    ),
    (
        re.compile(r"\bTRUNCATE\s+TABLE\b", re.IGNORECASE),
        "TRUNCATE TABLE (deletes all rows, may not be transactional)",
        None,
    ),
    (
        re.compile(
            r"\bkubectl\s+delete\s+(?:ns|namespace)\b",
            re.IGNORECASE,
        ),
        "kubectl delete namespace (destroys all resources in namespace)",
        None,
    ),
    (
        _SegMatch((r"\baws\s+s3\s+(?:rm|delete)\b", r"--recursive"), split=_NL),
        "aws s3 rm --recursive (bulk S3 object deletion)",
        None,
    ),
    (
        re.compile(r"\bchmod\s+-R\s+777\b", re.IGNORECASE),
        "chmod -R 777 (world-writable recursive permission change)",
        None,
    ),
    (_SeqMatch(r"\bfind\s", r"\s-delete\b", split=re.compile(r"[\n|&]")), "find -delete (recursive file deletion via find)", _find_is_safe),
    (_FIND_EXEC_RM, "find -exec rm (recursive file deletion via find)", _find_is_safe),
    (_RM_R, "rm -r (recursive delete)", _rm_r_is_safe),
    (
        _SqlAll(r"\bdelete\s+from\s+[\w.\"`\[\]]+", truncate=True),
        "SQL DELETE without WHERE, or TRUNCATE (removes every row)",
        None,
    ),
    # not in _DATA_LOSS: a one-row settings table is changed this way every week, so a retry lifts it anywhere
    (_SqlAll(r"\bupdate\s+[\w.\"`\[\]]+\s+set\s"), "UPDATE without WHERE (changes every row)", None),
    (
        re.compile(r"\b(?:deleteMany|remove)\(\s*\{\s*\}\s*[,)]"),
        "MongoDB delete of every document",
        None,
    ),
    (_SeqMatch(r"\bredis-cli\b", r"\bflush(?:all|db)\b"), "Redis FLUSHALL / FLUSHDB (deletes every key)", None),
    (
        re.compile(r"\b(?:docker|podman)\s+volume\s+(?:rm|remove|prune)\b", re.IGNORECASE),
        "docker volume rm / prune (deletes stored data)",
        None,
    ),
    (
        _SeqMatch(r"\b(?:docker|podman)(?:-compose|\s+compose)?\b", r"\bdown\b", r"\s(?:-v|--volumes)(?![\w-])"),
        "docker compose down -v (deletes the volumes with the data)",
        None,
    ),
    (
        _SeqMatch(r"\b(?:docker|podman)\s+system\s+prune\b", r"\s--volumes(?![\w-])"),
        "docker system prune --volumes (deletes stored data)",
        None,
    ),
    (
        _GitSub(r"(?:checkout\s+(?:(?:-q|--quiet|HEAD|--)\s+){0,4}(?:(?![-.:])[^\s;|&]+\s+(?:--\s+)?)?(?:-f|--force|\.|:/)(?=[\s;|&)]|$)"
                r"|restore\s+(?:(?!--staged|-S\b)\S+\s+){0,6}(?:\.|:/)(?=\s|$)(?![^\n;|&]*--staged))"),
        "git checkout . / git restore . (discards every uncommitted change)",
        None,
    ),
    (_GitSub(r"stash\s+clear\b"), "git stash clear (deletes every stash)", None),
    (_GitSub(r"branch\s+(?:-\S+\s+){0,3}(?-i:-D)(?=[\s;&|)]|$)"), "git branch -D (drops unmerged commits)", None),
    (
        _GitSub(r"reflog\s+(?:delete\b|expire\b(?=[^\n;|&]{0,300}--expire(?:-unreachable)?=(?:now|all|0)))|gc\b(?=[^\n;|&]{0,300}--prune=(?:now|all))"),
        "git reflog expire / gc --prune=now (removes the only way back to dropped commits)",
        None,
    ),
    (_PIPED_RM, "rm of a list that another program makes (nobody sees what goes)", _piped_rm_is_safe),
    (
        _SegMatch((r"\brm\s+", r"--no-preserve-root\b"), split=_NL),
        "rm --no-preserve-root (root filesystem destruction)",
        None,  # no safe-suppression
    ),
    (
        _RM_VAR,
        "rm with shell variable expansion (potential bypass)",
        _rm_var_is_safe,
    ),
    (
        _DbDrop(),
        "MongoDB drop (irreversible collection/database destruction)",
        None,
    ),
    (
        _SegMatch((r"\bdd\b", r"\bof=/dev/(?!null\b|zero\b|stdout\b|stderr\b)")),
        "dd onto a device (overwrites a disk)",
        None,
    ),
    (
        # MULTILINE: a scanned heredoc / payload body starts on its own line (`bash <<EOF\nmkfs …`)
        re.compile(_AT_THE_START + r"mkfs(?:\.\w+)?\b", re.IGNORECASE | re.MULTILINE),
        "mkfs (formats a filesystem)",
        None,
    ),
    (
        re.compile(_AT_THE_START + r"(?:wipefs\s+(?:-\w*a|--all)|blkdiscard\s|sgdisk\s+(?:-Z|--zap)|parted\s+(?:-s\s+)?/dev/\S+\s+(?:mklabel|rm)\b|(?:tee|cp\s+\S+)\s+/dev/(?:sd|nvme|vd|hd|mmcblk))"
                   r"|(?<![0-9&])>\s*/dev/(?:sd|nvme|vd|hd|mmcblk)", re.IGNORECASE | re.MULTILINE),
        "writing to a disk itself (its partitions and files are gone)",
        None,
    ),
    (
        re.compile(_AT_THE_START + r"(?:(?:shutdown|poweroff|halt|reboot)(?=\s|$)|systemctl\s+(?:-\S+\s+)*(?:reboot|poweroff|halt|suspend|hibernate)\b|loginctl\s+(?:terminate|kill)-)", re.MULTILINE),
        "turning this machine off (every session and app on it ends)",
        None,
    ),
    (
        re.compile(_AT_THE_START + r"systemctl\s+(?:-\S+\s+)*(?:stop|restart|disable|mask|kill)\s+claude-memwatch\b", re.MULTILINE),
        "stopping the memory guard (without it a runaway process can freeze this machine)",
        None,
    ),
    (
        re.compile(_AT_THE_START + r"(?:crontab\s+(?:-r\b|-(?=\s|$)|(?!-)[\w./~$])|(?:userdel|deluser)\s|ch(?:mod|own)\s+(?:-\w*R\w*|--recursive)\s+\S+\s+(?:~|/|\$HOME)/?(?=\s|$)"
                   r"|(?:apt|apt-get|aptitude|dnf|yum|zypper|snap)\s+(?![^\n;|&]{0,300}(?<=\s)(?:-s|--simulate|--dry-run|--just-print|--no-act)(?=\s|$))(?:-\S+\s+)*(?:purge|remove|autoremove|autopurge)\b)", re.MULTILINE),
        "a change to the whole system (all cron jobs, a user, installed programs, or the rights of every file)",
        None,
    ),
    (
        re.compile(_AT_THE_START + r"(?:virsh\s+(?:undefine\s[^\n;|&]{0,200}--(?:remove-all-storage|storage)|(?:vol|pool|snapshot)-delete\b)|VBoxManage\s+unregistervm\s[^\n;|&]{0,200}--delete|vagrant\s+destroy\b"
                   r"|multipass\s+(?:delete|purge)\b|(?:lxc|incus)\s+delete\b|timeshift\s[^\n;|&]{0,200}--delete|(?:zfs|zpool)\s+destroy\b|(?:lv|vg|pv)remove\b|btrfs\s+subvolume\s+delete\b"
                   r"|(?:restic|borg)\s+(?![^\n;|&]{0,300}(?<=\s)(?:-n|--dry-run)(?=\s|$))(?:-\S+\s+(?!forget|prune|delete)(?:[^\s-]\S*\s+)?){0,8}(?:forget|prune|delete)\b)", re.MULTILINE),
        "a virtual machine, a volume or a backup (its disk goes with it)",
        None,
    ),
    (re.compile(_AT_THE_START + r"(?:fdupes|jdupes)\s+(?:-\S+\s+){0,8}-\w*[dN]", re.MULTILINE), "a program that picks the double files itself and deletes them", None),
    (_PHONE_APP, "an app on the phone, with all it holds", _app_comes_back),
    (_A_DATABASE_GOES, "a reset of a whole database (every row in it goes)", None),
    (_PORT_ENDS, "ending whatever holds a port (he runs his apps himself, and it may be one of them)", _started_it_here),
    (
        re.compile(_AT_THE_START + r"(?:pkill|killall)\s+(?![^\n;|&]*\s-\w*[Pno]\b)(?:-\S+\s+)*(?:node|python3?|bun|deno|java|docker\w*|mongod|postgres|mysqld|redis-server|nginx|code|claude|chrome|chromium|firefox|tmux|bash|zsh|sshd|npm|pnpm|vite|tsx)(?=\s|$|[;&|])", re.MULTILINE),
        "ending every process of that name (his own apps and sessions run under it too)",
        None,
    ),
    (
        re.compile(r">>?\s*(?:~|\$HOME|\$\{HOME\}|/home/[\w.-]+|/root)/\.ssh/authorized_keys\d?(?=\s|$|[;&|])|" + _AT_THE_START + r"(?:tee|cp|mv|install)\s[^\n;|&]*/\.ssh/authorized_keys\d?(?=\s|$|[;&|])", re.MULTILINE),
        "a key that may log in to this machine from now on",
        None,
    ),
    (
        _SegMatch((r"\b(?:curl|wget)\b", r"\|\s*(?:sudo\s+)?(?:ba|z|da|k)?sh\b"), split=re.compile(r"[\n;&]")),
        "download piped to a shell (runs unreviewed remote code)",
        None,
    ),
    (
        _SegMatch((r"\bbase64\s+(?:-\w*[dD]\w*|--decode)\b", r"\|\s*(?:sudo\s+)?(?:(?:ba|z|da|k)?sh|python3?|node)\b"), split=re.compile(r"[\n;&]")),
        "a hidden text piped to a shell (nobody can read what it runs)",
        None,
    ),
    (gate_win.PIPE_DELETE, _PIPE_DELETE_NAME, _pipe_delete_is_safe),
    (gate_win.DOTNET_DELETE, ".NET recursive directory delete ([IO.Directory]::Delete)", _dotnet_delete_is_safe),
]
# Checked only for the PowerShell tool, after the table above; same name, so one override covers both.
_PS_ONLY_PATTERNS: list[tuple[object, str, object]] = [
    (_PS_DELETE_RE, _WIN_DELETE_NAME, _ps_delete_is_safe),
    (gate_win.PIPE_DELETE_PS, _PIPE_DELETE_NAME, _pipe_delete_is_safe),
]

# Quoted payloads that DO execute: `bash -c '…'`, `eval '…'`, SQL/JS handed to a DB
# client. Quote-stripping hid them; the head is matched on the stripped text so a
# commit message that merely mentions psql never qualifies.
_PAYLOAD_HEAD_RE = re.compile(  # standalone words only: not `eval-harness`, `db/mongo`
    # option walks capped at 16 tokens: unbounded, a flood of `-x=pwsh` restarted the walk at every
    # head word and went quadratic (SANTA2A-01); real launch lines carry a handful of options
    r"(?<![\w./-])(?:(?:ba|z|da|k)?sh\s+(?:-[a-zA-Z]+\s+){0,16}-c|(?:powershell|pwsh)(?:\.exe)?\s+(?:-\S+\s+){0,16}-c(?:ommand)?"
    r"|cmd(?:\.exe)?\s+(?:/\S+\s+){0,16}//?[ck]|iex|invoke-expression|eval|psql|mysql|mariadb|sqlite3|sqlcmd"
    # here-strings into a shell (`bash <<< '…'`, `bash -s <<< …`); tmux / screen run their quoted pane command
    r"|(?:ba|z|da|k)?sh\s*<<<|(?:ba|z|da|k)?sh\s+(?:-[a-zA-Z]+\s+){0,16}-s\b|tmux|screen"
    r"|clickhouse-client|mongosh|mongo|redis-cli)(?![\w./-])", re.IGNORECASE)
# `ssh host '…'`, `docker exec c '…'`: the quoted words run elsewhere, but they are a command line of their own
# (`ssh h "grep 'rm -rf' x"` reads a file), so `_carried` strips and scans each one like a fresh command.
_CONTAINER_RE = re.compile(r"(?<![\w./-])(?:docker|podman)(?:-compose|\s+compose)?\s+(?:exec|run)(?![\w./-])", re.IGNORECASE)
_REACH_RE = re.compile(f"{_REMOTE_RE.pattern}|{_CONTAINER_RE.pattern}", re.IGNORECASE)
# `python -c "shutil.rmtree('/x')"`, `node -e "fs.rmSync('/x')"`: a literal path deleted by an interpreter
_INTERP_RE = re.compile(r"(?<![\w./-])(?:python[\d.]*|py|node|bun|deno|ruby|perl)(?:\.exe)?\s", re.IGNORECASE)
_INTERP_DELETE = re.compile(r"\b(?:rmtree|rmSync|rmdirSync|rm_rf|rm_r|remove_tree)\(\s*['\"]([^'\"\n]{1,300})['\"]")

# These destroy data. On another machine, or in its database, there is no undo and no second try (audit HK-06).
_DATA_LOSS = ("rm -rf", "rm -r ", "rm with", "rm of", "rm --no-preserve", "a virtual machine", "find -", "Remove-Item", "del /q", "pipeline into",
              ".NET recursive", "SQL ", "TRUNCATE", "MongoDB", "Redis", "docker ", "mkfs", "dd onto", "Format-Volume",
              "aws s3 rm", "kubectl delete")
_OF_THIS_MACHINE = ("turning this machine", "stopping the memory", "a change to the whole", "ending ", "a key that may", "a reset of a whole")  # on another one it is production-gate.py's part
_IN_DB = ("SQL ", "TRUNCATE", "MongoDB", "Redis")
_TAKES_REMOTE = (_rm_is_safe, _rm_r_is_safe, _rm_var_is_safe, _find_is_safe, _piped_rm_is_safe)  # spare less on another machine
_RM_FORMS = {_rm_is_safe: _RMRF_RE, _rm_r_is_safe: _RM_R}  # what a deploy may use on a server (`_goes_with_a_deploy`)
_RM_NAMES = frozenset(name for _, name, safe in DANGEROUS_PATTERNS if safe in _RM_FORMS)

# Heredoc heads whose body is EXECUTED (P9 issue 1): a shell, ssh (runs on the remote), eval/source, a DB
# client. `cat`/`tee` heredocs are file writes; other interpreters are out of scope.
_HEREDOC_EXEC_RE = re.compile(
    r"(?<![\w./-])(?:(?:sudo\s+(?:-\S+\s+){0,4})?(?:(?:ba|z|da|k)?sh|ssh|eval|source)"
    r"|psql|mysql|mariadb|sqlite3|sqlcmd|clickhouse-client|mongosh|mongo)(?![\w./-])", re.IGNORECASE)


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------

def _safe_cid(cid: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in cid)


def _state_path(cid: str) -> Path:
    return STATE_DIR / f"{_safe_cid(cid)}.dangerous-bash.json"


def _load_state(cid: str) -> dict:
    if not cid:
        return {"overridden_commands": []}
    p = _state_path(cid)
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"overridden_commands": []}


def _save_state(cid: str, state: dict) -> None:
    if not cid:
        return
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        _state_path(cid).write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Detection + output
# ---------------------------------------------------------------------------

def _fingerprint(cmd: str, pattern_name: str) -> str:
    """Stable fingerprint of the FULL whitespace-normalised command + pattern name.

    The old 80-char prefix let `cd /long/path && rm -rf A` pre-authorise
    `cd /long/path && rm -rf B` (A03-B14). Only the identical command re-run
    matches now."""
    import hashlib
    norm = re.sub(r"\s+", " ", cmd.strip())
    return f"{pattern_name}::{hashlib.sha256(norm.encode('utf-8', 'replace')).hexdigest()[:24]}"


_HEREDOC_HEAD = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
_DQUOTE_RE = re.compile(r'"(?:\\.|[^"\\])*"')
_DQUOTE_OPEN = re.compile(r'"(?:\\.|[^"\\])*')  # same, without the closing quote: where a try gets stuck
_SQUOTE_RE = re.compile(r"'[^']*'")


def _heredoc_terminators(cmd: str) -> dict:
    """tag -> ([line start offsets], [line end offsets]) of every line that is just one word."""
    terms: dict = {}
    pos = 0
    for line in cmd.split("\n"):
        word = line.strip()
        if word and re.fullmatch(r"\w+", word):
            starts, ends = terms.setdefault(word, ([], []))
            starts.append(pos)
            ends.append(pos + len(line))
        pos += len(line) + 1
    return terms


def _heredoc_blocks(cmd: str):
    """Yield (head_start, head_line_end, body_end, block_end) for every TERMINATED `<<TAG` block, in
    order. Linear: terminator lines are indexed once and found by bisect (the lazy `.*?^TAG$` regex
    rescanned to the end for every unterminated `<<EOF`, 9 s on 50 KB of them)."""
    pos, nl, terms = 0, -1, None
    for m in _HEREDOC_HEAD.finditer(cmd):
        if m.start() < pos:
            continue
        if nl < m.end():
            nl = cmd.find("\n", m.end())
            if nl < 0:
                return
        terms = _heredoc_terminators(cmd) if terms is None else terms
        starts, ends = terms.get(m.group(2), ([], []))
        k = bisect_left(starts, nl + 1)
        if k < len(starts):
            yield m.start(), nl, starts[k], ends[k]
            pos = ends[k]


def _strip_heredocs(cmd: str) -> str:
    """Replace each `<<TAG` .. `TAG` block with a space. A head without a terminator line is left in place."""
    out: list[str] = []
    pos = 0
    for start, _nl, _body_end, end in _heredoc_blocks(cmd):
        out.append(cmd[pos:start])
        out.append(" ")
        pos = end
    return "".join(out) + cmd[pos:] if out else cmd


def _heredoc_bodies(cmd: str) -> list:
    """[(head_line, body)] for every terminated `<<TAG` block, in order (same walk as _strip_heredocs)."""
    out = []
    for start, nl, body_end, _end in _heredoc_blocks(cmd):
        line_start = cmd.rfind("\n", 0, start) + 1
        out.append((cmd[line_start:nl], cmd[nl + 1:body_end]))
    return out


def _dquoted(s: str):
    """Spans of the "…" strings in ``s``. Linear: when a `"` opens nothing, the next try starts past the
    point where that attempt got stuck (the end, or a backslash before a newline), because every `"`
    in between is an escaped one that gets stuck at the same place. `re.sub` retried each of them: 11 s
    on 50 KB of `\\"`."""
    i = 0
    while True:
        j = s.find('"', i)
        if j < 0:
            return
        m = _DQUOTE_RE.match(s, j)
        if m:
            yield m.span()
            i = m.end()
        else:
            i = _DQUOTE_OPEN.match(s, j).end() + 1


# the package's `bin/mercy-run` in quotes: dropped as a string it would leave `""` in front of the command, and no step would begin at its program
_QUOTED_WRAPPER = re.compile(r"""(?<![^\s;&|(])(["'])(?:[^"'\s]*/)?mercy-run\1""")


def _strip_quoted(cmd: str) -> str:
    """Remove heredoc bodies and single/double-quoted strings before matching, so
    `git commit -m "switch from rm -rf to trash"` or a heredoc that merely
    mentions `DROP TABLE` is not a destructive command."""
    try:
        s = _strip_heredocs(_QUOTED_WRAPPER.sub("mercy-run", cmd))
        out, i = [], 0
        for a, b in _dquoted(s):
            out.append(s[i:a])
            out.append('""')
            i = b
        s = "".join(out) + s[i:]
        return _SQUOTE_RE.sub("''", s)
    except Exception:
        return cmd


def _quoted_bodies(text: str) -> list:
    return [text[a + 1:b - 1] for a, b in _dquoted(text)] + [q[1:-1] for q in _SQUOTE_RE.findall(text)]


_QUOTE = re.compile(r"\\.|['\"]", re.DOTALL)
_DQ_ESCAPE = re.compile(r"\\([\"\\$`])")
_HOLE = re.compile("\0(\\d+)\0")
_VAR_WORD = re.compile("\\b(\\w+)=\0(\\d+)\0")                   # `SSH="ssh -i key host"`
_FN_DEF = re.compile(r"\b(\w+)\s*\(\)\s*\{([^}]{0,400})")       # `r() { ssh host "$@"; }`


def _quote_spans(text: str):
    """(start, end, body) of the outermost quoted strings, left to right (`"a 'b' c"` is one), backslashes of a
    "…" resolved. Linear: a quote that never closes is stepped over once."""
    i, singles = 0, True
    while True:
        m = _QUOTE.search(text, i)
        if not m:
            return
        if m.group() == '"':
            d = _DQUOTE_RE.match(text, m.start())
            if d:
                yield d.start(), d.end(), _DQ_ESCAPE.sub(r"\1", text[d.start() + 1:d.end() - 1])
                i = d.end()
            else:
                i = _DQUOTE_OPEN.match(text, m.start()).end() + 1
        elif m.group() == "'" and singles:
            j = text.find("'", m.end())
            singles = j >= 0
            if singles:
                yield m.start(), j + 1, text[m.end():j]
            i = j + 1 if singles else m.end()
        else:
            i = m.end()


def _cut(text: str) -> tuple:
    """``text`` with every quoted word replaced by a numbered hole, and the words. Touching strings are one word,
    as in the shell: `'a'"'"'b'` is `a'b`."""
    out, words, i = [], [], 0
    for a, b, body in _quote_spans(text):
        if words and a == i:
            words[-1].append(body)
        else:
            out += [text[i:a], f"\0{len(words)}\0"]
            words.append([body])
        i = b
    return "".join(out) + text[i:], ["".join(w) for w in words]


def _command_lines(words: list, depth: int = 2) -> tuple:
    """(stripped, raw) of quoted words that are command lines: each is stripped of its own quotes, and the payloads
    it hands on (`psql -c "…"`, `sh -c '…'`, a heredoc into a shell) are added raw. At most ``depth`` hops."""
    scans, raws = [], []
    for line in words:
        scan = _strip_quoted(line)
        scans.append(scan)
        raws.append(line)
        scans += [body for head, body in _heredoc_bodies(line) if _HEREDOC_EXEC_RE.search(_strip_quoted(head))]
        if _PAYLOAD_HEAD_RE.search(scan):
            scans += _quoted_bodies(line)
        if depth > 1 and _REACH_RE.search(scan):
            more = _command_lines(_cut(line)[1], depth - 1)
            scans += more[0]
            raws += more[1]
    return scans, raws


def _carried(norm: str, rx) -> tuple:
    """(stripped, raw) text of what this line runs THROUGH the programs ``rx`` names (ssh, docker exec): their own
    segments with the quoted command lines and heredoc bodies, also when the program sits in a variable
    (`SSH="ssh h"; $SSH "…"`) or a function (`r() { ssh h "$@"; }; r "…"`). A local step on the same line is not
    in it."""
    if not rx.search(norm):
        return "", ""
    flat, words = _cut(_strip_heredocs(norm.replace("\0", " ")))
    held = {m.group(1): words[int(m.group(2))] for m in _VAR_WORD.finditer(flat)}
    names = [k for k, v in held.items() if rx.search(v)]
    funcs = [m.group(1) for m in _FN_DEF.finditer(flat) if rx.search(m.group(2))]
    calls = [rf"\$\{{?(?:{'|'.join(names)})\b"] * bool(names) + [rf"^\s*(?:{'|'.join(funcs)})(?=\s)"] * bool(funcs)
    called = re.compile("|".join([rx.pattern] + calls), re.IGNORECASE)
    # `r docker stop web`, `$SSH docker stop web`: spelled as the ssh they are, so that what runs there stands where a reader looks for it
    short = rf"^\s*(?:{'|'.join([*funcs, *(rf'[$]{{?{n}}}?' for n in names)])})\s" if rx is _REMOTE_RE and (funcs or names) else ""
    scans, raws, used = [], [], []
    for seg in _GIT_SEG.split(flat):
        if called.search(seg):
            scans.append(re.sub(short, "ssh h ", _HOLE.sub('""', seg)) if short else _HOLE.sub('""', seg))
            # a one-word string is an argument of this segment; a longer one is judged below, on its own
            raws.append(_HOLE.sub(lambda m: '""' if " " in words[int(m.group(1))] else words[int(m.group(1))], seg))
            used += [words[int(n)] for n in _HOLE.findall(seg)]
    used += [body for head, body in _heredoc_bodies(norm) if called.search(_strip_quoted(head))]
    seen = set(re.findall(r"\$\{?(\w+)", "\n".join(raws + used)))
    used += [v for k, v in held.items() if k in seen and k not in names]  # `Q="drop …"; ssh h "psql -c \"$Q\""`
    more = _command_lines(used)
    return "\n".join(scans + more[0]), "\n".join(raws + more[1])


def _interp_deletes(scan: str, raw: str) -> str:
    """`shutil.rmtree('/x')` and friends in the code of an interpreter that ``scan`` starts, spelled as the
    `rm -rf` they are, and so is an `rsync --delete` into a folder of backups or uploads."""
    lost = [m[1] for m in _MIRRORS.finditer(scan) if _KEPT_DIRS.intersection(p.lower() for p in m[1].split("/")) and not re.search(r"\s(?:-[a-zA-Z]*n[a-zA-Z]*|--dry-run)\s", m[0])]
    if _INTERP_RE.search(scan):
        lost += _INTERP_DELETE.findall(raw)
        named = {m[1]: m[2] for m in _PATH_IS.finditer(raw)} if "rmtree(" in raw else {}  # `root = Path("data/files")`, `for p in root.iterdir(): shutil.rmtree(p)`
        named.update({m[1]: named[m[2]] for m in _EACH_OF.finditer(raw) if m[2] in named})
        lost += [named[name] for name in _REMOVES_NAMED.findall(raw) if name in named]
    return "".join(f"\nrm -rf {p}" for p in lost)


_MIRRORS = re.compile(r"\brsync\s(?=[^\n;|&]{0,2000}\s--del)[^\n;|&]{1,2000}?\s([^\s:;|&-][^\s:;|&]*)(?:\s+--?[\w-]+(?:=\S+)?)*[ \t]*(?=$|[\n;|&])")
_PATH_IS = re.compile(r"^[ \t]*(\w+)\s*=\s*(?:pathlib\.)?(?:Path\(\s*)?[\"']([^\"'\n$]{1,400})[\"']\s*\)?", re.M)
_EACH_OF = re.compile(r"\bfor\s+(\w+)\s+in\s+(?:\w+\(\s*)?(\w+)\.(?:iterdir|glob|rglob)\(")
_REMOVES_NAMED = re.compile(r"\brmtree\(\s*(\w+)\s*[,)]")
_KEPT_DIRS = frozenset({"uploads", "upload", "media", "storage", "data", "db", "pgdata", "volumes", "backup", "backups", ".git", "ssl", "certs"})


def _goes_with_a_deploy(text: str):
    """``spared`` for a line that deploys what he asked to deploy: build output goes, old releases go, and so does a folder that the same line fills
    again (`rm -rf app.old && mv app app.old`, `rm -rf html/* && tar xzf d.tgz -C html`). Uploads, volumes and backups never do."""
    def spared(arg: str, remote: bool) -> bool:
        if _spared(arg, remote):
            return True
        path = re.sub(r"/\*?$", "", arg)
        parts = [p for p in path.split("/") if p]
        if not parts or ".." in path or any(c in path for c in "$`*?[\\") or _KEPT_DIRS.intersection(p.lower() for p in parts):
            return False
        if _BUILD_DIRS.intersection(parts) or "releases" in parts[:-1]:
            return True
        return (len(parts) > 1 or arg[0] not in "/~") and bool(re.search(
            rf"(?:\b(?:mv|cp|rsync|clone)\s[^\n;|&]*\s|\s-[Cd]\s*)[\"']?{re.escape(path)}/?(?=[\s\"';&|)]|$)", text[text.find(arg) + len(arg):]))
    return spared


def _lost_elsewhere(norm: str, scan: str, far: str, raw: str, ps: bool, deploys: bool = False):
    """The name of the first pattern that destroys data on another machine (``far`` / ``raw``, see `_carried`) or
    in its database, or None. ``deploys``: he asked for a deploy, so what every deploy replaces may go."""
    db_away = _db_elsewhere(norm)
    if not far and not db_away:
        return None
    known = "".join(f'{k}="{v}"\n' for k, v in _literal_vars(norm).items())  # `S=/tmp/x; ssh h "rm -rf $S"`
    more = _interp_deletes(far, raw)
    far, raw = (gate_win.join_lines(t + more, ps) for t in (far, known + raw))
    for pattern, name, safe in DANGEROUS_PATTERNS:
        if not name.startswith(_DATA_LOSS):
            continue
        if far and pattern.search(far) and not (safe and (safe(raw, True) if safe in _TAKES_REMOTE else safe(raw))) and not (
                deploys and safe in _RM_FORMS and _rm_is_safe(raw, True, _RM_FORMS[safe], _goes_with_a_deploy(raw))):
            return name
        if db_away and name.startswith(_IN_DB) and pattern.search(scan):
            return name
    return None


# --- dev server, watcher or other long-running start: ASK (the mod's `commands.ts` names the same for its evidence; only this refuses) ---
_PMS = frozenset({"npm", "pnpm", "yarn", "bun"})
_PM_VALUE_FLAGS = frozenset({"--prefix", "-C", "--dir", "--cwd", "--filter", "-F"})
_NPM_VALUE_FLAGS = frozenset({"-w", "--workspace"})
_SERVER_SCRIPT = re.compile(r"^(dev|start|serve|server|preview|develop|storybook|watch)$|^(dev|start|serve|watch)[:_-]|.*(?<![:_-]no)[:_-]watch$")  # `test:watch`, not `test:no-watch`
_SERVER_TOOLS = frozenset({"vite", "next", "nuxt", "astro", "remix", "expo", "uvicorn", "gunicorn", "hypercorn",
                           "daphne", "nodemon", "ts-node-dev", "http-server", "live-server", "webpack-dev-server",
                           "json-server", "serve", "pm2", "flask", "air", "start-storybook", "http.server",
                           "ptw", "pytest-watch", "watchexec", "chokidar", "entr", "tsc-watch", "onchange"})
# only these words of a tool start something that stays; "" = the bare tool
_SERVER_SUBCOMMANDS = {"next": {"", "dev", "start"}, "nuxt": {"dev", "start", "preview"}, "astro": {"dev", "preview"},
                       "remix": {"dev"}, "expo": {"start"}, "pm2": {"start", "restart", "reload"}, "flask": {"run"},
                       "vite": {"", "dev", "serve", "preview"}, "webpack": {"serve", "watch"}, "streamlit": {"run"},
                       "ng": {"serve"}, "rails": {"s", "server"}, "hugo": {"server", "serve"}, "mkdocs": {"serve"},
                       "jekyll": {"s", "serve"}, "fastapi": {"dev", "run"}, "cargo": {"watch"}, "dotnet": {"watch"},
                       "tsx": {"watch"}, "gulp": {"watch", "serve"}, "grunt": {"watch", "serve"}, "storybook": {"dev"},
                       "react-scripts": {"start"}, "vue-cli-service": {"serve"}, "gatsby": {"develop", "serve"},
                       "docusaurus": {"start", "serve"}, "manage.py": {"runserver"}, "django-admin": {"runserver"},
                       "django": {"runserver"}, "artisan": {"serve"}}
_WATCH_TOOLS = frozenset({"tsc", "vue-tsc", "tsgo", "jest", "vitest", "mocha", "ava", "tsup", "tsdown", "esbuild", "sass", "babel",
                          "swc", "rollup", "webpack", "vite", "node", "tsx", "deno", "nest", "ng", "tailwindcss", "postcss"})
_SHORT_W = frozenset({"tsc", "vue-tsc", "tsgo", "vitest", "mocha", "sass", "babel", "swc", "rollup", "webpack", "tailwindcss"})  # not jest: -w is workers
_WATCH_FLAG = re.compile(r"--watch(?:All|-all|-path)?(?:=(?!(?:false|0)$).*)?$")  # not jest's `--watchman`
_VITEST_ONCE = frozenset({"run", "list", "init", "--run", "--no-watch", "--watch=false", "--watch=0"})
_CI = re.compile(r"CI=(?!(?:0|false)$)")  # `CI="true"` is `CI=` here: the quotes are gone
_WRAP_SKIP = frozenset({"env", "sudo", "nohup", "exec", "command", "time", "nice", "npx", "pnpx", "bunx", "cross-env", "mercy-run"})
_RUNS = {"uv": "run", "poetry": "run", "pipenv": "run", "pdm": "run", "hatch": "run", "rye": "run", "bundle": "exec"}
_VALUE_FLAGS = {"npx": {"-p", "--package"}, "sudo": {"-u", "-g", "--user", "--group"}, "nice": {"-n"}, "env": {"-u", "-C"},
                "uv": {"-p", "--python", "--with", "--extra", "--group", "--env-file", "--directory", "--project"}}
_HELP_FLAGS = frozenset({"--help", "-h", "--version", "-v", "-V"})


def _serves(toks: list, ci: bool) -> bool:
    """Do the words of one step start a server or a watcher? Each runner in front (`sudo -u x`, `uv run`, `python -m`, `pnpm exec`) is stepped over by its index:
    a copy of the rest for every runner would take the square of the length."""
    n, i = len(toks), 0
    watching = any(_WATCH_FLAG.match(t) and not ("=" not in t and toks[k + 1:k + 2] == ["false"]) for k, t in enumerate(toks))
    hot, short_w = "--hot" in toks, "-w" in toks
    passed = toks.index("--") if "--" in toks else n  # `npm run build -- -w`; `-- -w 4` is a number of workers
    w_passed = any(toks[k] == "-w" and not "".join(toks[k + 1:k + 2])[:1].isdigit() for k in range(passed, n))
    helps = max((k for k, t in enumerate(toks) if t in _HELP_FLAGS), default=-1)  # behind the program it prints and ends

    def over(k: int, runner: str) -> int:
        while k < n and toks[k].startswith("-"):
            k += 2 if toks[k] in _VALUE_FLAGS.get(runner, ()) else 1
        return k

    while i < n:
        if _ASSIGN.match(toks[i]):
            ci, i = ci or bool(_CI.match(toks[i])), i + 1
            continue
        if toks[i] == "timeout":  # `timeout 30 npm run dev` ends on its own
            try:
                if float(re.sub(r"[a-z]$", "", toks[i + 1])) <= 60:
                    return False
            except (IndexError, ValueError):
                pass
            i += 2
            continue
        prog = _prog(toks[i]).partition("@")[0]  # `npx -y vite@6.0.0`: a pinned version is the same program
        if prog in _WRAP_SKIP:
            if prog == "command" and toks[i + 1:i + 2] in (["-v"], ["-V"]):
                return False  # a question where a program is, no start
            i = over(i + 1, prog)
            continue
        if prog in _RUNS and toks[i + 1:i + 2] == [_RUNS[prog]]:
            i = over(i + 2, prog)
            continue
        if prog in ("py", "php") or prog.startswith("python"):
            i += 1
            while i < n and toks[i].startswith("-") and toks[i] != "-m":
                if toks[i] in ("-c", "-r"):
                    return False  # code, not a program with words
                if prog == "php" and toks[i] == "-S":
                    return True
                i += 2 if toks[i] in ("-W", "-X") else 1
            i += toks[i:i + 1] == ["-m"]
            continue
        if prog in _PMS:
            if helps > i:
                return False
            j = i + 1
            while j < n and (toks[j].startswith("-") or prog == "yarn" and toks[j] == "workspace"):
                valued = toks[j] in _PM_VALUE_FLAGS or toks[j] == "workspace" or prog == "npm" and toks[j] in _NPM_VALUE_FLAGS
                j += 2 if valued and "=" not in toks[j] else 1
            if watching or w_passed or hot and prog == "bun":
                return True
            word = toks[j] if j < n else ""
            if word in ("exec", "x", "dlx"):
                i = over(j + 1, "npx")
                continue
            if word in ("start", "restart"):
                return True
            if word in ("run", "run-script"):
                j = over(j + 1, prog)
                word = toks[j] if j < n else ""
            if _SERVER_SCRIPT.match(word):
                return True
            if prog == "npm":
                return False  # npm runs a script by its name; the others run a tool as well: `yarn vite`
            i = j
            continue
        if helps > i:
            return False
        after = toks[i + 1:]  # the program is found: from here on the words are read once
        if prog == "cli" and "tailwindcss" in toks[i]:
            prog = "tailwindcss"
        if prog == "vitest":  # watches unless it is told to run once
            return not (ci or _VITEST_ONCE.intersection(after) or "--watch false" in " ".join(after))
        if watching and prog in _WATCH_TOOLS or short_w and prog in _SHORT_W:
            return True
        if prog == "turbo":
            return any(_SERVER_SCRIPT.match(a) for a in after)
        if prog == "parcel":
            return "build" not in after
        if prog == "webpack":
            return bool(_SERVER_SUBCOMMANDS[prog].intersection(after))
        if prog == "vite" and {"build", "optimize"}.intersection(after):
            return False
        subs = _SERVER_SUBCOMMANDS.get(prog)
        first = after[0] if after and not after[0].startswith("-") else ""
        return prog in _SERVER_TOOLS if subs is None else first in subs
    return False


def _dev_server_hit(cmd: str):
    """The segment text that starts a dev server / long-running service, or None. Runs on the
    quote-stripped scan, so `echo 'flask run'` never reaches it; a tmux/screen pane command is a quoted
    payload body appended to the scan, judged here as its own segment."""
    ci = False
    for seg in _GIT_SEG.split(cmd):
        toks = [t for t in (word.strip("(){}") for word in _tokens(seg)) if t]
        if toks[:1] == ["export"]:
            ci = ci or any(map(_CI.match, toks))
        elif _serves(toks, ci):
            return seg.strip()
    return None


_ENV_GOES = re.compile(r"(?:(?<![0-9&>])>(?!>)|\btee\s(?!\s*-a\b))\s*([^\s;|&<>]+)|\b(?:cp|mv|install)\s[^\n;|&]*\s([^\s;|&]+)[ \t]*(?=$|[;|&\n])"
                       r"|\b(?:rm|unlink|shred|truncate)\s([^\n;|&]*)|\bssh-keygen\s(?![^\n;|&]{0,200}?(?<=\s)-(?:l|y|p|F|R|H|L|c)\w*(?=\s))[^\n;|&]{0,200}?(?<=\s)-f\s*([^\s;|&<]+)")
_DATA_FILE = re.compile(r"(?i)(?!.*(?:test|tmp|temp|scratch|probe|e2e|fixture)).+\.(?:db|sqlite3?|rdb|bson|dump|archive|(?:dump|archive|sql)\.gz)$")  # what a test makes is made again


_COPY_STEP = re.compile(r"\b(?:cp|mv)\s+")
_WORD_AND_NEXT = re.compile(r"(\S+)\s+(?=\S)")  # a word that another one follows


def _copies(scan: str) -> dict:
    """{name: where the first `cp` / `mv` that takes a file of this name has been read, up to the start of its target}."""
    ends, done = {}, 0
    for step in _COPY_STEP.finditer(scan):
        if step.start() < done:  # a `-cp` among the options of an earlier one: its words are noted
            continue
        at = step.end()
        while word := _WORD_AND_NEXT.match(scan, at):
            ends.setdefault(word[1].rsplit("/", 1)[-1], word.end() + 1)
            if len(word[1]) < 2 or word[1][0] != "-":
                break
            at = done = word.end()
    return ends


_STEP_TEXT, _COPY_WORD = re.compile(r"[^\n;|&]+"), re.compile(r"\b(?:cp|mv|install)(?=\s)")
_TARGET_BELOW = re.compile(r"\n[^\s;|&]+[ \t]*(?![^\n;|&])")  # in `_ENV_GOES` the white space in front of a target may be the line end, and the target the only word below


def _without_copies_to_nowhere(scan: str) -> str:
    """The scan without the `cp` words of a step that ends in other white space than blanks, such as a carriage return: `_ENV_GOES` reads no target there, and it tried
    each of those words to the end of the line. Every character stays in its place."""
    def step(m):
        nowhere = m[0].rstrip(" \t")[-1:].isspace() and not _TARGET_BELOW.match(scan, m.end())
        return _COPY_WORD.sub(lambda w: "_" * len(w[0]), m[0]) if nowhere else m[0]
    return _STEP_TEXT.sub(step, scan)


def _secrets_file_lost(scan: str, cwd: str) -> str:
    """The secrets file, database or dump of this machine that the command empties, replaces or removes: what it holds is in no git history. "" when there is none, or when
    the line makes a copy of it first. Linear: what stands before a step is read once, not once for every name it takes."""
    from lib import run_files, secret_text
    if not re.search(r"(?i)\.env|credential|pgpass|netrc|id_|\.(?:pem|key|p12|jks|keystore|db|sqlite3?|rdb|bson|dump|archive|sql\.gz)", scan):
        return ""
    known, copied = _literal_vars(scan), _copies(scan)
    moves, at, seen, folder = list(run_files._CD.finditer(scan)), 0, None, ""
    for m in _ENV_GOES.finditer(_without_copies_to_nowhere(scan)):
        if "--cached" in (m[3] or "") and re.search(r"\bgit\b[^\n;|&]*$", scan[max(0, m.start() - 200):m.start()]):
            continue  # `git rm --cached .env` takes it out of git and leaves the file
        while at < len(moves) and moves[at].start() < m.start():
            at += 1
        upto = min(m.start(), moves[at - 1].end()) if at else 0
        if seen != (at, upto):  # where this step stands, after the `cd`s before it; "" when one holds an unknown variable
            seen = at, upto
            folder = run_files.path(".", "\n".join(scan[c.start():min(c.end(), upto)] for c in moves[max(0, at - 5):at]), cwd, known)
        for word in (m[1] or m[2] or m[3] or m[4] or "").split():  # `xargs rm && …` takes no name of its own
            word = word.strip("\"'()")
            name = re.split(r"[/\\]", word)[-1]
            if word.startswith("-") or not (secret_text.SECRETS_FILE.match(name) or _DATA_FILE.match(name)):
                continue
            own = run_files.path(word, "", "", known)
            path = own if not own or os.path.isabs(own) else folder and os.path.join(folder, own)
            if path and copied.get(name, m.start() + 1) > m.start() and not path.startswith(_SAFE_RM_PREFIXES) and os.path.isfile(path) and os.path.getsize(path):
                return word
    return ""


def _asked(payload: dict, kind: str) -> bool:
    from lib import owner_word
    return owner_word.asked(payload, kind)


def _telemetry(**fields) -> None:
    """dispatch logs no gate verdict: this row is the only record (P9 issue 2). Never the full command."""
    try:
        from lib import hook_telemetry
        hook_telemetry.record("PreToolUse", "dangerous-bash-gate", **fields)
    except Exception:  # noqa: BLE001
        pass


def _deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def _emit_deny(pattern_name: str, cmd: str, hit=None, hard: bool = False) -> None:
    if hard:
        _deny(f"Not run: `{pattern_name}` on another machine or in its database.\nCommand: {cmd[:200]}\n\n"
              "This data has no undo, so sending the command again does not help. A read, a backup and a temp path pass, and a new, empty "
              "folder or volume needs no deletion first. Everything else comes first. Then one question in the last line of your reply, with "
              "what would be deleted and where, like \"Delete the old database on web1? Say yes.\" The owner's \"yes\" to it opens this, also "
              "hours later, and so do his own words, like \"delete the old database on the server\". A text that he pasted is no order.")
    elif pattern_name in _NO_OVERRIDE:
        _deny(_git_bypass_reason(hit))
    else:
        _deny(f"Not run: `{pattern_name}`.\nCommand: {cmd[:200]}\n\n"
              "This cannot be undone. If it is what the task needs, the same command passes when it is sent again; "
              "a narrower path or a temp folder passes at once.")


def _own_files(what: str, cmd: str, payload: dict) -> str:
    """`without_own`: the command without each local `rm` that takes only what this agent made itself (`lib/own_files.py`); it needs no second look.
    `note_command`: the command runs now, so what it makes and removes is noted."""
    try:
        from lib import own_files
        if payload.get("tool_name") != "PowerShell" and own_files.MATTERS.search(cmd):
            return getattr(own_files, what)(payload, cmd, _blank_heredocs(cmd)[0], _literal_vars(cmd)) or cmd
    except Exception:  # noqa: BLE001 - then every `rm` is judged as before
        pass
    return cmd


def _runs_here(norm: str, change) -> tuple[str, list]:
    """(the line without its quotes, with the bodies that this machine runs, all bodies that run somewhere). ``change``: `shell_steps.bare`, or `str` for the words as they stand."""
    # P9 issue 1: a heredoc body fed to a shell / ssh / DB client runs; what ssh gets is no part of this machine, `_carried` holds it
    scan, run_by = _strip_quoted(change(norm)), [(_strip_quoted(head), change(body)) for head, body in _heredoc_bodies(norm)]
    bodies = [body for head, body in run_by if _HEREDOC_EXEC_RE.search(head)]
    if bodies:
        scan = "\n".join([scan, *(body for head, body in run_by if _HEREDOC_EXEC_RE.search(head) and not _REMOTE_RE.search(head))])
    if _PAYLOAD_HEAD_RE.search(scan):
        quoted = [change(body) for body in [norm[a + 1:b - 1] for a, b in _dquoted(norm)] + [q[1:-1] for q in _SQUOTE_RE.findall(norm)]]
        scan, bodies = scan + "\n" + "\n".join(quoted), bodies + quoted
    return scan, bodies


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    payload = json.load(sys.stdin)
    tool = str(payload.get("tool_name") or payload.get("tool") or "")
    if not is_shell_tool(tool):
        print("{}")
        return 0

    ti = payload.get("tool_input") or {}
    cmd = str(ti.get("command") or "")
    if not cmd.strip():
        print("{}")
        return 0

    cid = str(payload.get("conversation_id") or payload.get("session_id") or "")
    state = _load_state(cid)
    overridden = set(state.get("overridden_commands") or [])

    from lib import run_files
    from lib.shell_steps import bare
    sent = str(payload.get("as_written") or cmd)  # one second look for a command, also when `dispatch.py` has it judged once more for what `npx -c '…'` runs
    norm = gate_win.normalise(_own_files("without_own", cmd, payload))  # a quoted path to git / powershell / cmd becomes the bare program
    flat = bare(norm)  # without `sudo -A`, `A=b`, `timeout 5` in front of a program
    scan, bodies = _runs_here(norm, bare)
    own = scan  # what runs here; the dev-server question is not asked for a service on another machine
    typed = own if flat == norm else _runs_here(norm, str)[0]  # `HUSKY=0 git commit` and `timeout 30 npm run dev`: there the words in front count
    files = run_files.text(norm, str(payload.get("cwd") or ""), _literal_vars(norm))  # only their remote part is judged
    far, far_raw = (a + b for a, b in zip(_carried(norm, _REMOTE_RE), _carried(files, _REMOTE_RE))) if files else _carried(norm, _REMOTE_RE)
    typed_all, far, far_raw = f"{typed}\n{far}", bare(far), bare(far_raw)
    here = own + "\n" + bare(_carried(norm, _CONTAINER_RE)[0])
    deletes = _interp_deletes(here, norm)
    here += deletes
    # bash runs `git push \<nl> --force` (PowerShell: backtick-nl) as one line: the patterns and the
    # suppressors judge it that way. A body stands on lines of its own for them too: `bash -c 'rm -r src'`
    ps = tool == "PowerShell"
    scan, joined, own, here = (gate_win.join_lines(t, ps) for t in (
        here + "\n" + far, "\n".join([flat + deletes, *bodies]), own, here))
    # in the PowerShell tool `rm -r` is Remove-Item, which its own rows judge
    patterns = ([row for row in DANGEROUS_PATTERNS if row[0] is not _RM_R] + _PS_ONLY_PATTERNS
                if ps else DANGEROUS_PATTERNS)
    head = re.sub(r"\s+", " ", norm).strip()[:80]

    # Data destroyed on another machine: every attempt, nothing recorded; only the owner's words open it
    lost = _lost_elsewhere(norm, scan, far, far_raw, ps)
    if lost in _RM_NAMES and _asked(payload, "release"):
        lost = _lost_elsewhere(norm, scan, far, far_raw, ps, deploys=True)
    if lost and not _asked(payload, "delete"):
        _telemetry(decision="deny", hard=True, pattern=lost, fingerprint=_fingerprint(sent,lost), head=head,
                   session=cid, tool=tool)
        _emit_deny(lost, cmd, hard=True)
        return 0

    typed_all = gate_win.join_lines(typed_all, ps)

    def _never_lifts():
        """A no-override pattern anywhere on the line: the retry override of an earlier hit must not lift it."""
        for p, n, sup in patterns:
            h = p.search(typed_all) or p.search(scan) if n in _NO_OVERRIDE else None
            if h and not (sup is not None and sup(joined)):
                return n, h
        return None

    for pattern, name, suppress_fn in patterns:
        # the remote part lost nothing: only the local one is left to judge. What he ordered there still gets one second look
        hit = pattern.search(here if name.startswith(_DATA_LOSS) and not lost or name.startswith(_OF_THIS_MACHINE) else scan) or name in _NO_OVERRIDE and pattern.search(typed_all)
        if not hit:
            continue

        # Check safe-suppression predicate
        if suppress_fn is not None and suppress_fn(joined):
            continue
        if name.startswith("git reset") and not pattern.search(here) and _asked(payload, "release"):
            continue  # `git fetch && git reset --hard origin/main` on the server is how a deploy gets its code
        resets = [part for part in _SEGMENT_SPLIT.split(norm) if pattern.search(bare(part))] if name.startswith("a reset of a whole") else []
        if resets and all(map(_A_TEST_DATABASE.search, resets)):
            continue  # the step says so itself, often in front of the program: `DATABASE_URL=postgres://localhost/shop_test npx prisma migrate reset`

        # Generate fingerprint for override tracking
        fp = _fingerprint(sent,name)
        row = {"pattern": name, "fingerprint": fp, "head": head, "session": cid, "tool": tool}

        if fp in overridden and name not in _NO_OVERRIDE:
            nl = _never_lifts()
            if nl is not None:  # the line also bypasses git hooks: no override
                _telemetry(decision="deny", **{**row, "pattern": nl[0]})
                _emit_deny(nl[0], cmd, nl[1])
                return 0
            _telemetry(decision="override_allow", **row)
            if sent == cmd:
                _own_files("note_command", cmd, payload)
            return 0

        # First occurrence — block and record in state (git-bypass: block every time, record nothing)
        if name not in _NO_OVERRIDE:
            overridden.add(fp)
            state["overridden_commands"] = list(overridden)
            _save_state(cid, state)

        _telemetry(decision="deny", **row)
        _emit_deny(name, cmd, hit)
        return 0

    env, fp = _secrets_file_lost(own, str(payload.get("cwd") or "")), _fingerprint(sent,"secrets file")
    if env and fp not in overridden:
        state["overridden_commands"] = [*overridden, fp]
        _save_state(cid, state)
        _telemetry(decision="deny", pattern="secrets file", fingerprint=fp, head=head, session=cid, tool=tool)
        _deny(f"Not run: this empties, replaces or removes `{env[-120:]}`, and what it holds is in no git history.\nAn Edit of single lines passes, and so "
              "does a line that makes a copy first (`cp .env .env.bak && ...`). If it is what the task needs, the same command passes when it is sent again.")
        return 0

    hit = _dev_server_hit(typed)
    if hit and not _asked(payload, "serve"):
        _telemetry(decision="deny", pattern="dev-server", fingerprint=_fingerprint(sent,"dev-server"), head=head,
                   session=cid, tool=tool)
        _deny(f"`{hit[:90]}` starts a dev server or a long-running service. The owner runs the apps himself: a second copy "
              "takes the port and has broken his sessions. Builds, tests, linters and a look at the app he already runs "
              "are fine. It opens when he asks for the start.")
        return 0

    # No dangerous pattern found
    if sent == cmd:
        _own_files("note_command", cmd, payload)
    print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
