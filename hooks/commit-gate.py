#!/usr/bin/env python3
"""commit-gate.py: PreToolUse check on `git commit` and `git push` in a shell command.

- A subagent's commit or push is denied unless the owner's words asked for one: he says when. Free are temporary folders, and a commit in a repository without a remote that this
  session made itself in a cache folder.
- "Dont push" and "dont commit" hold for every push and commit until he takes it back in the running task (`lib/git_bans.py`); without such a word a push to a dev branch
  and a commit of the main session are free.
- A push that lands on `main` or another live branch needs his word in the running task, from the main session too (`lib/push_target.py`): it can be a deploy.
- A commit that would add a live credential or a `.env` is denied, and so is a push of commits that hold one and are on no remote yet. A value that only
  looks like a credential, or a `.env.<name>` file (Vite commits those), is denied once: he may be away, and a question would stop the night's work.
- In a repository with `server_docs/`, `supabase_docs/` or `frontend_docs/`, a commit that changes that side's code without its docs is denied,
  once per commit command text: sending it again passes, for a change that needs no docs.

The names of all files are looked at first, then every added line, as long as `READ_FOR_S` lasts (about a million lines). What was not read is said.
The command is read by `commit_docs_check.py` (its tokenizer knows `git -C`, `cd x &&`, nested shells and PowerShell).
What git itself cannot answer lets the commit through.
"""
from __future__ import annotations

import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOOKS = Path(__file__).resolve().parent
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from commit_docs_check import _all_flag, _git, git_adds, git_calls, git_commits, git_pushes, missing_docs, repo_root  # noqa: E402
from lib import gate_state, safe_git, secret_text, turns  # noqa: E402
from lib.push_target import lands_on  # noqa: E402

SECRETS_NAME = re.compile(r"(?i)^(?:\.env|\.credentials\.json|\.pgpass|\.netrc|\.git-credentials|id_(?:rsa|ed25519|ecdsa))$")
ENV_NAME = re.compile(r"(?i)^(?:\.env\.(?!example$|sample$|template$|test$|dist$)|[\w.-]+\.env$)")
NOT_TEXT = frozenset(".png .jpg .jpeg .gif .svg .pdf .zip .gz .lock .woff .woff2 .ico .mp4".split())
LOCKFILES = frozenset("package-lock.json pnpm-lock.yaml yarn.lock bun.lockb Cargo.lock poetry.lock uv.lock".split())
TEST_FILE = re.compile(r"(?i)(?:^|/)(?:__tests__|tests?|e2e|fixtures|seeds?)/|\.(?:test|spec)\.")  # the values there are invented: no guesses
SETTINGS_FILE = re.compile(r"(?i)env|config|secret|credential|\.(?:ya?ml|json|toml|ini|conf|properties|sh|tfvars)$")  # new files like these are read first
READ_FOR_S = 8.0  # the whole event has 20 seconds
MAX_HITS = 10
SECRETS_FILE, ENV_VARIANT = "secrets file", ".env.<name> file"
CACHES = (os.environ.get("XDG_CACHE_HOME"), "~/.cache", "~/Library/Caches")
ELSEWHERE = re.compile(r"--git-dir|--work-tree|\bGIT_\w+\s*=")  # the commit may land in another repository than the folder says
TIMESTAMP = re.compile(rb'"timestamp"\s*:\s*"([^"]{10,40})"')


class OutOfTime(Exception):
    """str() is the file that was being read."""


def _new_files(root: str, adds: list) -> list[str]:
    """Files a `git add` on the same line brings in. git reads the pathspec; `--dry-run` leaves the index alone."""
    listed: list[str] = []
    for args, directory in adds[:5]:
        args = [a for a in args if a not in ("-p", "--patch", "-i", "--interactive", "-e", "--edit")]
        listed += [line[5:-1] for line in _git(directory or root, "-c", "core.quotepath=off", "add", "--dry-run", "--ignore-missing", *args)
                   if line.startswith("add '")]
    new = set(_git(root, "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard")) if listed else set()
    if listed and any(re.fullmatch(r"--force|-[a-zA-Z]*f[a-zA-Z]*", a) for args, _ in adds for a in args):  # `git add -f .env` brings in what is ignored
        new |= set(_git(root, "-c", "core.quotepath=off", "ls-files", "--others", "--", *listed[:200]))
    return sorted((f for f in dict.fromkeys(listed) if f in new), key=lambda f: not SETTINGS_FILE.search(f))


def _from_git(root: str, *args: str):
    """Lines of a diff."""
    with subprocess.Popen(safe_git.argv(root, "-c", "core.quotepath=off", *args), env=safe_git.env(root), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as git:
        try:
            for raw in git.stdout:
                yield raw.decode("utf-8", "replace").rstrip("\r\n")
        finally:
            git.kill()


def _from_files(root: str, names: list[str]):
    """New files, as the lines a diff of them would have."""
    for name in names:
        try:
            with open(Path(root) / name, "rb") as fh:
                yield f"+++ b/{name}"
                if b"\0" in fh.read(8192):
                    continue
                fh.seek(0)
                yield "@@ -0,0 +1 @@"
                for raw in fh:
                    yield "+" + raw.decode("utf-8", "replace").rstrip("\r\n")
        except OSError:
            continue


def _by_name(name: str) -> list[tuple[str, str]]:
    base = name.rsplit("/", 1)[-1]
    kind = SECRETS_FILE if SECRETS_NAME.match(base) else ENV_VARIANT if ENV_NAME.match(base) else ""
    return [(name, kind)] if kind else []


def _held(lines, until: float):
    """(file:line, kind) for every added line of a diff that holds a credential; never the value."""
    name, line_no, skip = "", 0, False
    for i, line in enumerate(lines):
        if i % 256 == 0 and time.monotonic() > until:
            raise OutOfTime(name)
        if line.startswith("+++ "):
            name = line[4:].strip().strip('"').removeprefix("b/")
            base = name.rsplit("/", 1)[-1]
            yield from _by_name(name)
            skip = base in LOCKFILES or os.path.splitext(base)[1].lower() in NOT_TEXT or bool(_by_name(name))
        elif line.startswith("@@"):
            start = re.search(r"\+(\d+)", line)
            line_no = int(start.group(1)) - 1 if start else 0
        elif line.startswith("+") and not skip:
            line_no += 1
            kind = secret_text.kind(line[1:])
            if kind and not (kind == secret_text.GUESS and TEST_FILE.search(name)):
                yield f"{name}:{line_no}", kind


def _collect(sources, until: float, hits: list) -> tuple[list[tuple[str, str]], str]:
    try:
        for lines in sources:
            for hit in _held(lines, until):
                if hit not in hits:
                    hits.append(hit)
                if len(hits) >= MAX_HITS:
                    return hits, ""
    except OutOfTime as at:
        return hits, str(at) or "the first file"
    return hits, ""


def secrets_added(root: str, args: list, adds: list, until: float) -> tuple[list[tuple[str, str]], str]:
    """([(file or file:line, kind)], the file where the time ended or "") for one commit."""
    diffs = [("diff", "--cached")] + ([("diff",)] if adds or _all_flag(args) else [])
    names = [n for d in diffs for n in _git(root, "-c", "core.quotepath=off", *d, "--name-only", "--diff-filter=ACMR")]
    new = _new_files(root, adds)
    hits = [hit for name in dict.fromkeys([*names, *new]) for hit in _by_name(name)][:MAX_HITS]
    return _collect([*(_from_git(root, *d, "-U0", "--no-color", "--diff-filter=ACMR") for d in diffs), _from_files(root, new)], until, hits)


def secrets_pushed(root: str, until: float) -> tuple[list[tuple[str, str]], str]:
    """The same for the commits that no remote has yet."""
    log = ("log", "-p", "-U0", "--no-color", "--no-merges", "--diff-filter=ACMR", "--format=", "HEAD", "--not", "--remotes")
    return _collect([_from_git(root, *log)], until, [])


def _sure(hits: list) -> list[str]:
    return [f"  {where}: {kind}" for where, kind in hits if kind in secret_text.SURE or kind == SECRETS_FILE]


def _scratch(directory: str) -> bool:
    folder = os.path.realpath(directory)
    return any(folder.startswith(os.path.realpath(t) + os.sep) for t in {tempfile.gettempdir(), "/tmp", "/var/tmp"} if os.path.isdir(t))


def _session_began(payload: dict) -> float:
    try:
        with open(str(payload.get("transcript_path") or ""), "rb") as fh:
            when = next(filter(None, (turns.to_aware(m[1].decode()) for line in itertools.islice(fh, 50) if (m := TIMESTAMP.search(line)))), None)
    except OSError:
        when = None
    return when.timestamp() if when else time.time()  # unknown: then nothing is older than now, and nothing counts as made by it


def _made_here(directory: str, command: str, cwd: str, payload: dict) -> bool:
    """A commit there touches no history of his (his answer of 2026-12-22): a repository in a cache folder, without a remote, younger than this session or made on this line. In a linked
    worktree and a submodule `.git` is a file, and the commits land in the repository that they belong to."""
    folder = os.path.realpath(directory)
    cache = next((c for c in (os.path.realpath(os.path.expanduser(c)) + os.sep for c in CACHES if c) if folder.startswith(c)), "")
    if not cache or ELSEWHERE.search(command):
        return False
    root = repo_root(directory) if os.path.isdir(folder) else None
    if root is None:
        did = {sub for sub, _, _ in git_calls(command, cwd)}
        return "init" in did and not did & {"worktree", "clone", "submodule"}
    inside = os.path.join(os.path.realpath(root), ".git")
    if not inside.startswith(cache) or not os.path.isdir(inside) or _git(root, "remote"):
        return False
    return min(os.stat(os.path.join(inside, name)).st_mtime for name in ("HEAD", "config", "description") if os.path.exists(os.path.join(inside, name))) > _session_began(payload)


def _deny(reason: str, decision: str = "deny") -> int:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}))
    return 0


def main() -> int:
    payload = json.load(sys.stdin)
    command = str((payload.get("tool_input") or {}).get("command") or "")
    cwd, session = str(payload.get("cwd") or os.getcwd()), str(payload.get("session_id") or "")
    commits, pushes = git_commits(command, cwd), git_pushes(command, cwd)
    from lib import git_bans, owner_word
    live = lands_on(git_calls(command, cwd), command) if pushes else ""
    for act, calls in (("push", pushes), ("commit", commits)):
        real = [d for args, d in calls if not {"--dry-run", "-n" if act == "push" else ""}.intersection(args) and not _scratch(d) and not _made_here(d, command, cwd, payload)]
        how, said = git_bans.stands(payload, act, to_dev=act == "push" and not live) if real else ("", "")
        if not how or how == "ask" and (act == "push" and live or owner_word.clicked(payload, f"a {act}")):  # a push to a live branch gets its question below
            continue
        if how == "ask" and owner_word.ask(payload, f"a {act}"):
            return _deny(f"You said \"{said}\". This would {act} in {os.path.basename(repo_root(real[-1]) or cwd)}.", "ask")
        return _deny(f"He said in this task: \"{said}\". So nothing is {act}{'ed' if act == 'push' else 'ted'} until he takes that back, for example with \"{act} it\". "
                     "The finished work can stay as it is, and the reply says what waits.")
    if payload.get("agent_id") and not (all(_scratch(d) for _, d in pushes) and all(_scratch(d) or _made_here(d, command, cwd, payload) for _, d in commits)):
        if not owner_word.asked(payload, "commit"):
            return _deny("This would commit or push from a subagent. The owner decides when work is committed, and he has not "
                         "asked for it in this task. The finished files can stay uncommitted; the main conversation reports them.")
    adds, until = git_adds(command, cwd), time.monotonic() + READ_FOR_S
    guesses, unread = [], []
    for args, directory in [*commits, *(p for p in pushes if not {"--delete", "-d", "--dry-run", "-n"}.intersection(p[0]))]:
        root, commit = repo_root(directory), (args, directory) in commits
        try:
            hits, cut = (secrets_added(root, args, adds, until) if commit else secrets_pushed(root, until)) if root else ([], "")
        except (OSError, subprocess.SubprocessError):  # git failed: it will tell the same to the command itself
            hits, cut = [], ""
        if _sure(hits):
            what = "This commit would add secrets to git history" if commit else "This push would publish secrets that stand in commits which are on no remote yet"
            return _deny(f"{what}:\n" + "\n".join(_sure(hits)) + "\nA value kept in an ignored `.env`, or a test value that says EXAMPLE, passes.")
        guesses += [f"  {where}: {kind}" for where, kind in hits] if commit else []
        unread += [cut] if cut else []
    if guesses and gate_state.first_time(session, "commit-secrets", "\n".join(guesses)):
        return _deny("This commit adds what may be credentials:\n" + "\n".join(guesses) + "\nIf none of them is one, the same commit passes when it is sent again.")
    answer = owner_word.answer(payload, "push", "prod") if live else "yes"
    if answer == "ask":
        shop = os.path.basename(repo_root(pushes[-1][1]) or cwd)
        return _deny(f"This push lands on `{live}` of {shop}. A yes also covers other pushes to it until your next task.", "ask")
    if answer == "no":
        return _deny(f"This push would land on `{live}`. The owner decides when something goes there, and he has not asked for it in the running task. Everything else comes first. "
                     f"Then one question at the end, in one line with what would go live: \"3 commits to {live} in <repository>, say push\". His \"push\", \"yes\" or \"ok\" to it opens "
                     "this, and so does \"commit and push\" or \"deploy it\".")
    for args, directory in commits:
        root = repo_root(directory) if "--amend" not in args else None
        missing = missing_docs(root, args, bool(adds)) if root else []
        if missing and gate_state.first_time(session, "commit-docs", str(payload.get("as_written") or command)):
            return _deny("This repository keeps its docs next to the code, and this commit changes code without them: " + "; ".join(missing)
                         + ". The same commit passes when it is sent again, for a change that makes no doc wrong.")
    if pushes:
        owner_word.asked(payload, "release")  # where a push deploys, his "deploy it" is carried out now (`owner_word.opened_by`)
    if unread:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": (
            f"This is too large to be read for credentials in {READ_FOR_S:.0f} seconds: the names of all files were checked, their lines only up to `{unread[0]}`.")}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
