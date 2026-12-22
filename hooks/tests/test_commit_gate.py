"""commit-gate.py: who may commit, and what never gets into git history. With real repositories; the values are invented."""
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import dispatch  # noqa: E402

TOKEN = "ghp_" + "a1B2" * 9
RANDOM = "f7Kq2ZxN9vLw4TgR8sYh1BcD5mPj3EuA"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=", *args], capture_output=True, text=True, check=True)
    return done.stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    put(root / "README.md", "x\n")
    put(root / ".gitignore", "ignored/\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "first")
    return root


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def said(tmp_path, *texts):
    path = tmp_path / "talk.jsonl"
    path.write_text("".join(json.dumps({"type": "user", "timestamp": f"2026-01-01T00:0{i}:00Z", "origin": {"kind": "human"}, "message": {"content": t}},
                                       separators=(",", ":")) + "\n" for i, t in enumerate(texts)), encoding="utf-8")
    return str(path)


def gate(command, cwd, **payload):
    """("allow" | "deny", what it says)"""
    out = dispatch.run_inline(HOOKS / "commit-gate.py", [], json.dumps({"session_id": "s", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), **payload}))
    out = out.get("hookSpecificOutput", {})
    return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "") + out.get("additionalContext", "")


ALL = "git add -A && git commit -m x"


def test_an_agent_commits_only_when_he_asked(tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path / "elsewhere"))
    push = "git push origin HEAD:fix/badge"  # the branch is named: CI runs this on `main`, where a bare push goes to a live branch
    quiet = said(tmp_path, "fix the badge")  # a scratch folder is free, so HOOKS names a repository outside of it
    assert gate(push, HOOKS, agent_id="a", transcript_path=quiet)[0] == "deny"
    if os.name == "posix":
        assert gate(push, "/var/tmp/claude-1000/x", agent_id="a", transcript_path=quiet)[0] == "allow"
    assert gate(push, HOOKS, transcript_path=quiet)[0] == "allow"
    asked = said(tmp_path, "commit and push everything")
    assert gate(push, HOOKS, agent_id="a", transcript_path=asked)[0] == "allow"


@pytest.mark.parametrize("file, text", [
    ("src/k.py", f'K = "{TOKEN}"'), ("src/db.ts", f"connect('mongodb://root:{RANDOM}@203.0.113.7:27017/app')"), ("server/.env", "A=1"), ("deploy/env.production", f"DATABASE_URL=postgres://a:{RANDOM}@db.acme.co/a"),
    ("id_ed25519", "x"), ("server/firebase.json", '{"private_key": "-----BEGIN ' + 'PRIVATE KEY-----\\nMIIE"}')])
def test_a_commit_that_would_add_a_secret_is_denied_every_time(repo, file, text):
    put(repo / file, text + "\n")
    assert [gate(ALL, repo)[0] for _ in range(2)] == ["deny", "deny"]
    assert file in gate(ALL, repo)[1] and RANDOM not in gate(ALL, repo)[1] and TOKEN not in gate(ALL, repo)[1]
    git(repo, "add", "-A")
    assert gate("git commit -m x", repo)[0] == "deny"


def test_an_ordinary_commit_passes_and_a_guess_costs_one_more_try(repo):
    put(repo / "src/k.py", 'K = os.environ["K"]\n')
    assert gate(ALL, repo) == ("allow", "")
    put(repo / "docker-compose.prod.yml", f"environment:\n  JWT_SECRET: {RANDOM}\n")
    put(repo / "web/.env.production", "VITE_API=https://api.acme.example\n")
    first = gate(ALL, repo)
    assert first[0] == "deny" and "docker-compose.prod.yml:2" in first[1] and "web/.env.production" in first[1] and RANDOM not in first[1]
    assert gate(ALL.replace("x", "another message"), repo)[0] == "allow"  # no question that would stand on his screen all night
    put(repo / "src/login.test.ts", f"const password = '{RANDOM}x'\n")
    git(repo, "add", "src")
    assert gate("git commit -m x", repo)[0] == "allow"  # what looks random in a test is invented


def test_nothing_hides_behind_the_number_of_files_or_lines(repo):
    """The first commit of a project without a .gitignore once took `server/.env` along: only 200 new files were looked at, and 20,000 lines."""
    for i in range(320):
        put(repo / f"client/c{i // 20:02}/C{i:03}.tsx", f"export const C{i} = () => null\n")
    put(repo / "server/.env", "A=1\n")
    assert gate(ALL, repo)[0] == "deny" and "server/.env" in gate(ALL, repo)[1]
    (repo / "server/.env").unlink()
    put(repo / "data/big.sql", "insert into t values (1);\n" * 30_000 + f"-- {TOKEN}\n")
    assert "data/big.sql:30001" in gate(ALL, repo)[1]


def loaded():
    spec = importlib.util.spec_from_file_location("commit_gate_under_test", HOOKS / "commit-gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def agent_commits(tmp_path, monkeypatch, capsys):
    """Does the commit of an agent pass? Without the free temporary folders, because pytest works in one."""
    cache, talk = tmp_path / "cache", said(tmp_path, "test the hooks")
    cache.mkdir()
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    module = loaded()
    monkeypatch.setattr(module, "_scratch", lambda directory: False)

    def passes(command, cwd, transcript=talk):
        payload = {"session_id": "s", "agent_id": "a", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), "transcript_path": transcript}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        module.main()
        return '"deny"' not in capsys.readouterr().out
    return passes


def test_an_agent_may_commit_in_a_repository_that_the_session_made_for_itself(agent_commits, tmp_path):
    """He allowed it on 2026-12-22, after three testers had been stopped in their own test repositories."""
    mine = tmp_path / "cache/rev/app"
    put(mine / "a.ts", "export {}\n")
    assert agent_commits(f"cd {mine} && git init -q && {ALL}", tmp_path) and agent_commits(f"mkdir -p {mine}2 && cd {mine}2 && git init -q && git commit -qm x --allow-empty", tmp_path)
    git(mine, "init", "-q")
    assert agent_commits(ALL, mine) and agent_commits(f"git -C {mine} commit -am x", tmp_path)
    assert not agent_commits("git push origin fix/a", mine)
    put(mine / "k.ts", f"export const t = '{TOKEN}'\n")
    assert not agent_commits(ALL, mine)  # a live key is stopped everywhere


def test_and_nowhere_that_is_his(agent_commits, repo, tmp_path):
    cache = tmp_path / "cache"
    git(repo, "worktree", "add", "-q", str(cache / "tree"))
    git(tmp_path, "clone", "-q", str(repo), str(cache / "clone"))
    git(cache, "init", "-q", "older")
    later = tmp_path / "later.jsonl"
    later.write_text(json.dumps({"type": "user", "timestamp": "2126-01-01T00:00:00Z", "message": {"content": "go on"}}) + "\n", encoding="utf-8")
    assert not agent_commits(ALL, repo)
    assert not agent_commits(ALL, cache / "tree")  # its commits land in his repository
    assert not agent_commits(ALL, cache / "clone")
    assert agent_commits(ALL, cache / "older") and not agent_commits(ALL, cache / "older", str(later)) and not agent_commits(ALL, cache / "older", "")
    assert not agent_commits(f"git --git-dir={repo}/.git --work-tree={repo} commit -am x", cache / "older") and not agent_commits(f"GIT_DIR={repo}/.git git commit -am x", cache / "older")
    assert not agent_commits(f"git -C {repo} worktree add {cache}/new && cd {cache}/new && {ALL}", tmp_path) and not agent_commits(f"cd {cache}/new && {ALL}", tmp_path)
    (cache / "link").symlink_to(repo) if os.name == "posix" else None
    assert not agent_commits(ALL, cache / "link")


def test_what_was_not_read_in_time_is_said_and_the_names_are_always_checked(repo):
    module = loaded()
    put(repo / "a.ts", "const a = 1\n")
    put(repo / "server/.env", "A=1\n")
    hits, cut = module.secrets_added(str(repo), ["-m", "x"], [(["-A"], str(repo))], until=0.0)
    assert ("server/.env", module.SECRETS_FILE) in hits and cut


def test_a_push_does_not_publish_a_key_that_a_commit_already_holds(repo, tmp_path):
    put(repo / "src/k.ts", f"export const t = '{TOKEN}'\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "by hand")
    answer = gate("git push origin main", repo)
    assert answer[0] == "deny" and "src/k.ts:1" in answer[1]
    assert gate("git push --dry-run", repo)[0] == "allow"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(tmp_path / "remote.git"))
    git(repo, "remote", "add", "origin", str(tmp_path / "remote.git"))
    git(repo, "fetch", "-q", "origin")
    put(repo / "src/b.ts", "export {}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "clean")
    assert gate("git push origin main", repo)[0] == "allow"  # what is on the remote already is no news
