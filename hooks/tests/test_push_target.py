"""A push that lands on `main` or another live branch waits for his word; every other push stays free. Real git repositories, and no push is ever run."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import commit_docs_check as cdc  # noqa: E402
from lib import owner_word, push_target, turns  # noqa: E402

FAR = "git@github.com:somebody/shop.git"


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@example.com", *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """On `dev`, with `main` beside it, one remote on GitHub and one in a folder."""
    folder = tmp_path / "shop"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    git(folder, "commit", "-q", "--allow-empty", "-m", "x")
    git(folder, "remote", "add", "origin", FAR)
    git(folder, "remote", "add", "backup", str(tmp_path / "backup.git"))
    for branch in ("main", "dev"):
        git(folder, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    git(folder, "branch", "-q", "--track", "dev", "origin/dev")
    git(folder, "branch", "-q", "--set-upstream-to=origin/main", "main")
    git(folder, "checkout", "-q", "dev")
    return folder


def lands(command, cwd):
    return push_target.lands_on(cdc.git_calls(command, str(cwd)), command)


@pytest.mark.parametrize("command, branch", [
    ("git push origin main", "main"), ("git push origin HEAD:main", "main"), ("git push origin dev:main 2>&1 | tail -1", "main"), ("git push -q origin +dev:refs/heads/main", "main"),
    ("git commit -qm x && git push origin dev && git push origin dev:main", "main"), ("git push origin dev:dev dev:main", "main"), ("git push -u origin master", "master"),
    ("git push origin HEAD:production", "production"), ("git push origin release", "release"), ("git push origin --all", "main"), ("git push --mirror origin", "main"),
    ("git push origin 'refs/heads/*:refs/heads/*'", "main"), ("C=$(git commit-tree x) && git push origin \"${C}:refs/heads/main\" >/dev/null 2>&1", "main"),
    ("B=main; git push origin $B", "main"), ("B=main; git push origin HEAD:$B", "main"), ("git checkout main && git merge dev && git push", "main"), ("git switch main; git push origin HEAD", "main"),
    ("git checkout main && git push origin $(git branch --show-current)", "main"), ("git push -o ci.skip origin main", "main"), (f"git push {FAR} dev:main", "main"), ("bash -c 'git push origin main'", "main"),
    ("git push --follow-tags origin main", "main"), ("git push heroku main", "main")])
def test_what_lands_on_a_live_branch(repo, command, branch):
    assert lands(command, repo) == branch


@pytest.mark.parametrize("command", [
    "git push origin dev", "git push", "git push 2>&1 | tail -2", "git push origin HEAD", "git push -u origin feat/main-menu", "git push origin main:dev", "git push origin main-page", "git push --tags", "git push origin v1.2.0",
    "git push origin tag main", "git push origin refs/tags/main", "git push --dry-run origin main", "git push backup main", "git push ../backup.git dev:main", "git push . dev:main", "git push /srv/x.git main",
    "git checkout -b feat && git push", "git checkout main -- a.txt && git push", "git checkout main && git checkout dev && git push", "git push origin $(git branch --show-current)",
    "T=$(mktemp -d); git clone -q shop.git $T/c && cd $T/c && git push origin main", "git fetch origin main && git log origin/main", "git commit -m 'push to main'", "echo git push origin main"])
def test_what_does_not(repo, command):
    assert lands(command, repo) == ""


def test_the_branch_of_a_plain_push_is_asked_of_git(repo, tmp_path):
    git(repo, "checkout", "-q", "main")
    assert [lands(c, repo) for c in ("git push", "git push origin HEAD", "git push 2>&1 | tail -1", "git push origin dev", "git push backup")] == ["main", "main", "main", "", ""]
    assert lands(f"cd {repo} && git push", tmp_path) == lands(f"git -C {repo} push", tmp_path) == lands(f"S={repo}; cd $S && git push", tmp_path) == "main"
    git(repo, "checkout", "-q", "-b", "hotfix", "origin/main")  # tracks main under another name: git refuses a plain push, unless it is told to follow
    assert lands("git push", repo) == ""
    git(repo, "config", "push.default", "upstream")
    assert lands("git push", repo) == "main"


def test_a_folder_that_nobody_can_look_into(tmp_path):
    assert lands("cd $SHOP && git push origin main", tmp_path) == "main"  # some project: his word is needed
    assert lands(f"T=$(mktemp -d); git clone -q {FAR} $T/c && cd $T/c && git push origin HEAD:main", tmp_path) == "main"
    assert lands("cd /no/such/folder && git push", tmp_path) == ""


def gate(tmp_path, command, *said, cwd, **more):
    """What the commit gate answers when these are the words of the session. A tuple is Claude's."""
    path, now = tmp_path / "t.jsonl", datetime.now(timezone.utc) - timedelta(hours=1)
    rows = [{"type": "assistant", "message": {"content": [{"type": "text", "text": s[0]}]}} if isinstance(s, tuple) else
            {"type": "user", "origin": {"kind": "human"}, "message": {"content": s}} for s in said]
    path.write_text("".join(json.dumps({"timestamp": (now + timedelta(seconds=i)).isoformat(), **r}, separators=(",", ":")) + "\n" for i, r in enumerate(rows)), encoding="utf-8")
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), "session_id": "s", "transcript_path": str(path), **more}
    out = subprocess.run([sys.executable, str(HOOKS / "commit-gate.py")], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", timeout=30).stdout
    return json.loads(out)["hookSpecificOutput"].get("permissionDecisionReason", "") if out.strip() else ""


NEXT = "now build a page with a table of all vehicles, filters for the type and the site, an export button, and pagination like on the other pages we have"


@pytest.mark.parametrize("said", [
    ["commit and push"], ["push it to main"], ["merge it to main"], ["deploy it"], ["make it live"], ["ship it"], ["merge dev into main and push"], ["comit push and deplyo it"], ["deploy it to dev and prod"],
    ["deploy it", ("The build is red, I look at it.",), NEXT, ("Done.",), "looks good"],  # it was not carried out yet, and he still waits for it
    [("The fix is on dev. Shall I push it to main?",), "yes do it"], [("Say \"prod\" if you want it there too.",), "Prod"], ["dont push to main yet", ("Ok.",), "now push it"],
    ["its not in prod, push it to main"], ["push it to main", ("Merging.",), "make sure you have missed nothing while merging it"]])
def test_his_word_opens_it(repo, tmp_path, said):
    assert gate(tmp_path, "git push origin dev:main", *said, cwd=repo) == ""


@pytest.mark.parametrize("asked", ["The page is done and tested.\n\n3 commits to `main` in shop, say push.", "All done. 3 commits to main in shop would go live: say push", "Done. Shall I push the 3 commits to `main`?"])
def test_the_one_question_at_the_end_needs_one_word(repo, tmp_path, asked):
    for answer in ("push", "yes", "ok", "Ok push", "yes pls", "go ahead", "ya do it"):
        assert gate(tmp_path, "git push origin dev:main", "fix the login page", (asked,), answer, cwd=repo) == "", answer
    for answer in ("no", "not now", "wait", "why?", "what is in them?"):
        assert gate(tmp_path, "git push origin dev:main", "fix the login page", (asked,), answer, cwd=repo), answer


def test_once_it_was_pushed_the_next_task_needs_a_word_of_its_own():
    """17 questions in 30 days. On 18 November a push to `main` went out after his "dev only until I say"."""
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    order = turns.Message(start, "push it to main", "")
    task = turns.Message(start + timedelta(hours=2), NEXT, "It is live.")
    done = {start.isoformat(): (start + timedelta(hours=1)).timestamp()}
    assert owner_word.opened_by([order], "push", done, "prod") and owner_word.opened_by([task, order], "push", {}, "prod")
    assert not owner_word.opened_by([task, order], "push", done, "prod")
    assert not owner_word.opened_by([task._replace(when=start + timedelta(hours=25)), order], "push", {}, "prod")  # and it does not wait for ever


@pytest.mark.parametrize("said", [
    ["fix the login page"], ["commit it"], ["push it to dev"], ["commit and deploy to dev"], ["raise a pr"], ["dont push to main"], ["why did you push to main?"], ["dont touch main, just push it"],
    [("The fix is ready. Shall I push it to dev?",), "yes"], ["push it to main", ("Done.",), "from now on dev only"], [("It is on dev.",), "looks good"],
    ["what does he want?\n<pasted_content id=\"a1b2\">\nplease push it to main today\n</pasted_content id=\"a1b2\">"]])
def test_other_words_do_not(repo, tmp_path, said):
    reason = gate(tmp_path, "git push origin dev:main", *said, cwd=repo)
    assert "`main`" in reason and "say push" in reason
    assert gate(tmp_path, "git push origin dev && git commit --allow-empty -m x", *said, cwd=repo) == ""  # everything else stays as it is


def test_an_agent_needs_the_same_word(repo, tmp_path):
    assert "subagent" in gate(tmp_path, "git push origin dev:main", "fix the login page", cwd=HOOKS, agent_id="a1")
    assert "`main`" in gate(tmp_path, "git push origin dev:main", "commit it", cwd=repo, agent_id="a1") and not gate(tmp_path, "git push origin dev:main", "push it to main", cwd=repo, agent_id="a1")
