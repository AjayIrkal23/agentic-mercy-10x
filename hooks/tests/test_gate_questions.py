"""While he is there, a gate asks him with one click instead of refusing, and the click counts like his word for the running task. A deletion is never a click."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
NEXT = "now build a page with a table of all vehicles, filters for the type and the site, an export button, and pagination like on the other pages we have"
RESTART, STOP, ROWS = "ssh root@web1 'docker restart api'", "ssh root@web1 'docker stop api'", "ssh root@web1 'docker exec db psql -c \"update users set plan=1 where id=2\"'"
SETTING, REMOVE, READ = "ssh root@web1 'sudo ufw allow 443'", "ssh root@web1 'docker rm -f api'", "ssh root@web1 'docker logs api'"


class Session:
    """His messages, the calls he was asked about, and what became of them, in the file that Claude Code writes."""

    def __init__(self, tmp_path):
        self.file, self.rows, self.calls, self.state = tmp_path / "t.jsonl", [], 0, tmp_path / "state"

    def _row(self, minutes, **row):
        self.rows.append({"timestamp": (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(), **row})
        self.file.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in self.rows), encoding="utf-8")

    def he(self, text, minutes=1.0):
        self._row(minutes, type="user", origin={"kind": "human"}, message={"content": text})
        return self

    def claude(self, text="Ok.", minutes=1.0):
        self._row(minutes, type="assistant", message={"content": [{"type": "text", "text": text}]})
        return self

    def call(self, command, gate="production-gate.py", cwd="/", env=None, **more):
        """(decision, reason) for a command."""
        self.calls += 1
        self.id = f"toolu_{self.calls}"
        self._row(0, type="assistant", message={"content": [{"type": "tool_use", "id": self.id, "name": "Bash", "input": {"command": command}}]})
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), "session_id": "s", "transcript_path": str(self.file), "tool_use_id": self.id, **more}
        env = {**{k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_ENVIRONMENT_KIND")}, "CLAUDE_HOOK_STATE_DIR": str(self.state), **(env or {})}
        out = subprocess.run([sys.executable, str(HOOKS / gate)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", env=env, timeout=30).stdout
        said = json.loads(out)["hookSpecificOutput"] if out.strip() else {}
        return said.get("permissionDecision", "allow"), said.get("permissionDecisionReason", "")

    def result(self, text="api", error=False):
        self._row(0, type="user", message={"content": [{"type": "tool_result", "tool_use_id": self.id, "is_error": error, "content": text}]})
        return self


@pytest.fixture
def session(tmp_path):
    return Session(tmp_path)


@pytest.mark.parametrize("command, says", [(RESTART, "docker restart"), (STOP, "docker stop"), (ROWS, "update"), (SETTING, "ufw")])
def test_he_is_asked_in_one_line_with_what_and_where(session, command, says):
    decision, reason = session.he("check why the page is slow").call(command)
    assert decision == "ask" and says in reason and "root@web1" in reason and "\n" not in reason and len(reason) < 330


def test_who_cannot_answer_is_not_asked(session):
    session.he("check why the page is slow", minutes=16)
    assert session.call(RESTART)[0] == "deny"  # he left
    session.he("still slow")
    assert session.call(RESTART, agent_id="a1")[0] == "deny" and session.call(RESTART, env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})[0] == "deny"
    assert session.call(RESTART, env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli", "CLAUDE_CODE_ENVIRONMENT_KIND": "bridge"})[0] == "ask"  # his phone
    assert session.call(READ)[0] == "allow"
    session.claude().he("i am not in front of the pc now, whatever is left should be done by you", minutes=0)
    assert session.call(RESTART)[0] == "deny"


@pytest.mark.parametrize("text, decision", [
    ("i am going to check it now", "ask"), ("keep going", "ask"), ("i am out of ideas for this page", "ask"),
    ("dont wait for me", "deny"), ("im out now, finish it", "deny"), ("then ill go to sleep", "deny"), ("good night", "deny"), ("dont ask me anything, finish it", "deny"),
    ("when something is unclear dont ask me. or no, do ask me, but in the next ten minutes", "ask")])
def test_what_he_says_when_he_leaves(session, text, decision):
    assert session.he("check why the page is slow").claude().he(text, minutes=0).call(RESTART)[0] == decision


def test_a_deletion_a_secret_and_what_he_has_just_forbidden_are_no_click(session):
    session.he("check why the page is slow")
    assert session.call(REMOVE)[0] == "deny" and session.call("cat .env")[0] == "deny"
    session.claude().he("dont deploy anything yet")
    assert session.call(RESTART)[0] == "deny"


def test_a_click_counts_for_the_running_task_and_for_its_kind(session):
    assert session.he("check why the page is slow").call(RESTART)[0] == "ask"
    session.result()
    assert [session.call(c)[0] for c in (RESTART, "ssh root@web1 'docker compose up -d'", ROWS, REMOVE)] == ["allow", "allow", "ask", "deny"]
    assert session.call(RESTART, agent_id="a1")[0] == "allow"  # like his word
    session.claude("It is up.").he(NEXT, minutes=0)
    assert session.call(RESTART)[0] == "ask"


def test_what_he_adds_while_claude_is_at_it_does_not_end_a_click(session):
    """He sets up a machine and says what else belongs to it in one message after the other. Each of them closed the click before, and he was asked again five times in half an hour."""
    def adds(text):
        session._row(0, type="attachment", attachment={"type": "queued_command", "origin": {"kind": "human"}, "prompt": text})
    live = "ssh root@prod-web1 'docker restart api'"
    session.he("check why the page is slow")
    assert session.call(RESTART)[0] == "ask" and session.result() and session.claude("It is up, I look at the rest.")
    adds("have a careful look at how the second project is set up as well, no package may be missing there and the whole chain has to run from start to finish without an error")
    assert session.call(RESTART)[0] == "allow" and session.call(REMOVE)[0] == "deny"
    assert session.call(live)[0] == "ask"  # not for a call that names production
    session.claude("All there.").he(NEXT, minutes=0)
    assert session.call(RESTART)[0] == "ask"


def test_a_database_that_nobody_can_place_is_asked_about_and_never_refused(session, tmp_path):
    """`psql "$DATABASE_URL"` where no `.env` says where that leads: most often a test database, and an agent has nobody to ask."""
    change = "psql \"$DATABASE_URL\" -c 'delete from carts where id = 3'"
    session.he("check why the page is slow")
    decision, reason = session.call(change, cwd=tmp_path)
    assert decision == "ask" and "nothing here explains" in reason and "$DATABASE_URL" in reason
    assert session.call(change, cwd=tmp_path, agent_id="a1")[0] == "allow"
    assert session.call(change + " && " + RESTART, cwd=tmp_path, agent_id="a1")[0] == "deny"  # what is certain counts first
    session.claude().he("dont change anything in the database", minutes=0)
    assert session.call(change, cwd=tmp_path)[0] == "deny"


def test_a_short_order_of_other_work_ends_a_click(session):
    session.he("check why the page is slow").call(RESTART)
    session.result().claude("It is up.").he("make the header blue", minutes=0)
    assert session.call(RESTART)[0] == "ask"


def test_a_command_that_failed_was_still_a_yes_and_a_no_is_a_no(session):
    session.he("check why the page is slow").call(RESTART)
    session.result("Exit code 1\nError: No such container", error=True)
    assert session.call(RESTART)[0] == "allow"
    session.call(SETTING)
    session.result("The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, the new_string was NOT written to the file).", error=True)
    assert session.call(SETTING)[0] == "ask"
    session.call(STOP)
    assert session.call(STOP)[0] == "ask"  # no answer yet


def test_the_mention_of_a_key_does_not_wait_and_a_long_message_closes_a_deletion(session):
    session.he("once the login works use the new keys from the env, then clean up the old containers on the server", minutes=40).claude()
    assert session.call("cat .env")[0] == session.call(REMOVE)[0] == "allow"
    session.he("tell me what else is open for the release and which of the two pages for the drivers is the slow one now", minutes=5).claude()
    assert session.call("cat .env")[0] == "deny" and session.call(RESTART)[0] == "ask"


def test_a_push_to_main_is_asked_the_same_way(session, tmp_path):
    repo = tmp_path / "shop"
    subprocess.run(["git", "init", "-q", "-b", "dev", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "git@github.com:somebody/shop.git"], check=True)

    def push(**more):
        return session.call("git push origin dev:main", "commit-gate.py", cwd=repo, **more)
    decision, reason = session.he("fix the login page").claude() and push()
    assert decision == "ask" and "`main` of shop" in reason
    session.result("To github.com:somebody/shop.git")
    assert push()[0] == "allow"
    assert session.claude("Pushed.").he("dev only until I say") and push()[0] == "deny"
    session.claude().he("fix the footer as well", minutes=0)
    assert push()[0] == "deny"
