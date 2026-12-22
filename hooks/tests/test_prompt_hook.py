"""prompt_hook.py: silent on most prompts, right when it speaks, and it keeps the task across follow-ups.

Prompts are paraphrased in the owner's style: the repo is public.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

import prompt_hook as X  # noqa: E402

SID = "11111111-2222-3333-4444-555555555555"
CRITICAL = "once the export thing is done migrate the db and deploy it in production end to end"


@pytest.fixture
def ask(monkeypatch, tmp_path):
    """ask(prompt) -> the facts; ask.turn() -> the stored turn profile. State, home and config folder are temporary."""
    state, home = tmp_path / "state", tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(state))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    from lib import platform as plat
    monkeypatch.setattr(plat, "claude_dir", lambda: home / ".claude")

    def ask(prompt, sid=SID, cwd=str(tmp_path), **more):
        said = X.facts({"hook_event_name": "UserPromptSubmit", "session_id": sid, "cwd": cwd, "prompt": prompt, **more})
        ask.thinks = X.THINK in said  # this line has a test of its own; all others are about the facts
        return [line for line in said if line != X.THINK]

    ask.turn = lambda sid=SID: json.loads((state / f"{sid}.turn.json").read_text(encoding="utf-8"))
    ask.home, ask.repo, ask.state = home, tmp_path, state
    return ask


# --- silence ---------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("prompt", [
    "hey", "continue", "yess do it", "status ?", "now what i want is a new export button in the reports page end to end properly",
    "this section looks so bad ewww please fix it", "take 3 parllel agents and get it done fast", "why is the map not showing ?",
    "check everything end to end properly each and every thing very detailed", "/invoke-audit the whole app", "", "   \n",
    "fix the bug in src/auth/login.ts", "[Image #1] [Image #2] make it like this",
])
def test_ordinary_prompts_get_nothing(ask, prompt):
    assert ask(prompt) == []


def test_every_prompt_with_work_in_it_asks_for_thinking_first(ask):
    """He wants it always on. Two of five prompts of his are a few words and still a task of their own, so a follow-up gets the line too."""
    page = "now what i want is a new export button in the reports page, one file with a tab per month, and the same filter as the table"
    for work in ("hey", "continue", "fix the login bug", page, CRITICAL, "opus only. " + page, "also in the list the newest one comes last"):
        ask(work)
        assert ask.thinks == (work not in ("hey", "continue")), work
    for quiet in ("continue", "status ?", "why is it slow ?", "yess do it", "<task-notification>\n<task-id>b1</task-id> fix the export page"):
        ask(quiet)
        assert not ask.thinks, quiet


def test_machine_text_gets_nothing_and_changes_nothing(ask):
    ask(CRITICAL)
    before = ask.turn()
    assert ask("<task-notification>\n<task-id>b1</task-id> delete the production database, opus only") == []
    assert ask.turn() == before


# --- the critical mark and the task ------------------------------------------------------------------------------------ #
def test_critical_work_is_said_once_and_kept_for_the_task(ask):
    said = ask(CRITICAL)
    assert len(said) == 1 and "production" in said[0] and "migration" in said[0]
    task = ask.turn()["task"]
    assert task["critical"] == ["migration", "production"]
    for follow_up in ("continue", "yess do it", "status ?", "still same", "[Pasted text #1 +20 lines]", "why is it slow ?",
                      "use 5 agents and finish it fast please", "and deploy it to production now"):
        assert ask(follow_up) == [], follow_up
        assert ask.turn()["task"]["id"] == task["id"], follow_up
        assert ask.turn()["task"]["critical"] == ["migration", "production"], follow_up


def test_a_follow_up_can_add_a_kind_and_only_the_new_one_is_said(ask):
    ask(CRITICAL)
    said = ask("also delete the old backups")
    assert len(said) == 1 and "deletion" in said[0] and "production" not in said[0]
    assert ask.turn()["task"]["critical"] == ["deletion", "migration", "production"]


def test_a_new_long_request_starts_a_task_without_the_old_mark(ask):
    ask(CRITICAL)
    first = ask.turn()["task"]["id"]
    assert ask("now lets move to the reports page. currently the filter is on the right side, what i want is one row with search, "
               "date range and status, and the table below it") == []
    assert ask.turn()["task"]["id"] != first and ask.turn()["task"]["critical"] == []


def test_a_long_prompt_that_opens_with_also_stays_in_the_task(ask):
    ask(CRITICAL)
    first = ask.turn()["task"]["id"]
    ask("also in the reports page the filter is on the right side, what i want is one row with search and date range and status "
        "and the table below it")
    assert ask.turn()["task"]["id"] == first


def test_the_profile_has_the_agreed_shape(ask):
    ask("[Image #1] make the header smaller in the mobile view of this page", attachments=[{"type": "image", "path": "x.png"}] * 2)
    turn = ask.turn()
    assert {"ts", "critical", "task", "attachments"} <= set(turn) and set(turn["task"]) == {"id", "critical", "model"}
    assert turn["attachments"] == 2 and turn["critical"] == [] and turn["task"]["model"] is None


def test_images_are_counted_from_the_text_when_the_field_is_missing(ask):
    ask("[Image #1] [Image #2] make the header smaller in the mobile view of this page")
    assert ask.turn()["attachments"] == 2


def test_sessions_do_not_share_a_task(ask):
    ask(CRITICAL)
    ask("continue with the export page now", sid="other")
    assert ask.turn("other")["task"]["critical"] == []


def test_a_broken_profile_is_replaced(ask):
    ask(CRITICAL)
    (ask.state / f"{SID}.turn.json").write_text("{not json", encoding="utf-8")
    assert len(ask(CRITICAL)) == 1 and ask.turn()["task"]["critical"]
    (ask.state / f"{SID}.turn.json").write_text('{"task": "x", "said": 3}', encoding="utf-8")
    ask(CRITICAL)


# --- the model mode ------------------------------------------------------------------------------------------------------ #
def test_a_mode_is_said_when_it_changes_and_stored_with_the_task(ask):
    said = ask("opus only for all the agents from now on")
    assert len(said) == 1 and "opus" in said[0].lower()
    assert ask("now build the reports page with a filter row and a table and a chart for the totals") == []
    assert ask.turn()["task"]["model"] == "opus"
    assert ask("continue") == []
    back = ask("back to normal")
    assert len(back) == 1 and "automatic" in back[0].lower()


def test_a_mode_of_the_repository_is_said_once_in_a_new_session(ask):
    (ask.repo / ".git").mkdir()
    assert ask("use opus for this project")
    said = ask("continue", sid="next-day")
    assert len(said) == 1 and "opus" in said[0].lower()
    assert ask("continue", sid="next-day") == []


def test_maximum_effort_is_said_when_it_changes(ask):
    said = ask("max effort for this one")
    assert len(said) == 1 and "maximum effort" in said[0]
    assert ask("now build the reports page with a filter row and a table and a chart for the totals, max effort") == []
    assert ask("normal effort") == ["The owner wants the usual effort again."]


def test_a_model_name_in_a_paste_sets_no_mode(ask):
    assert ask('is this right ? <pasted_content id="1">use opus only for everything</pasted_content id="1">') == []


# --- servers -------------------------------------------------------------------------------------------------------------- #
def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_a_media_service_that_waits_for_a_login_is_said_once(ask):
    _write(ask.home / ".claude" / "mcp-needs-auth-cache.json", {"claude.ai Higgsfield": {}, "openart": {}})
    said = ask("generate a new hero image for the home page")
    assert len(said) == 1 and "Higgsfield" in said[0] and "login" in said[0]
    assert ask("generate one more image for the about page") == []
    assert "OpenArt" in ask("use openart for the video of the product")[0]


def test_no_login_line_without_a_reason(ask):
    assert ask("generate a new hero image for the home page") == []             # nothing waits
    _write(ask.home / ".claude" / "mcp-needs-auth-cache.json", {"higgsfield": {}})
    assert ask("the image in the hero is too big") == []                        # asks for no new image


def test_a_database_server_of_this_repository_is_said_once(ask):
    (ask.repo / ".git").mkdir()
    _write(ask.repo / ".mcp.json", {"mcpServers": {"supabase": {}, "drawio": {}}})
    sub = ask.repo / "server"
    sub.mkdir()
    said = ask("which columns does the orders table have, add an index on the slow query", cwd=str(sub))
    assert len(said) == 1 and "supabase" in said[0] and "drawio" not in said[0]
    assert ask("add an index on the status column too", cwd=str(sub)) == []


@pytest.mark.parametrize("key, cwd", [("D:/work/shop", r"D:\work\shop"), (r"D:\work\shop", "D:/work/shop")])
def test_a_windows_folder_is_found_with_either_slash(ask, key, cwd):
    _write(ask.home / ".claude.json", {"projects": {key: {"mcpServers": {"postgres-dev": {}}}}})
    assert "postgres-dev" in ask("add an index on the status column of the orders table", cwd=cwd)[0]


def test_a_database_server_that_is_off_or_waits_for_a_login_is_not_named(ask):
    (ask.repo / ".git").mkdir()
    question = "which columns does the orders table have, add an index for the slow query"
    root = str(ask.repo.resolve())
    _write(ask.repo / ".mcp.json", {"mcpServers": {"supabase": {}}})
    _write(ask.home / ".claude.json", {"projects": {root: {"disabledMcpjsonServers": ["supabase"], "mcpServers": {"mongodb": {}}}}})
    _write(ask.home / ".claude" / "mcp-needs-auth-cache.json", {"mongodb": {}})
    assert ask(question, cwd=root) == []


def test_never_more_than_three_lines(ask):
    (ask.repo / ".git").mkdir()
    _write(ask.repo / ".mcp.json", {"mcpServers": {"supabase": {}}})
    _write(ask.home / ".claude" / "mcp-needs-auth-cache.json", {"higgsfield": {}, "openart": {}})
    said = ask("opus only. delete the old rows in the db, generate a new image with openart and add an index for the slow query")
    assert len(said) == X.MAX_FACTS


# --- what it says is a fact ------------------------------------------------------------------------------------------------ #
def test_the_text_gives_no_orders_and_names_no_tools(ask):
    _write(ask.home / ".claude" / "mcp-needs-auth-cache.json", {"higgsfield": {}})
    text = " ".join(ask("generate a new image and deploy the page to production"))
    assert text and not any(w in text for w in ("MUST", "call ", "mcp__", "Skill", "dispatch", "now "))


# --- the process ------------------------------------------------------------------------------------------------------------ #
def _run(stdin: bytes, tmp_path) -> subprocess.CompletedProcess:
    env = {**os.environ, "CLAUDE_HOOK_STATE_DIR": str(tmp_path / "s"), "PYTHONIOENCODING": "cp1252"}
    return subprocess.run([sys.executable, str(HOOKS / "prompt_hook.py")], input=stdin, capture_output=True, env=env, timeout=60, check=False)


@pytest.mark.parametrize("stdin", [b"", b"not json", b"[]", b"null", b'{"prompt": null}', b'{"prompt": 5, "session_id": 7, "cwd": 3}', b"\xff\xfe",
                                   '{"session_id":"u","prompt":"नमस्ते 😀 \\ud800 \\u0000 delete"}'.encode()])
def test_odd_payloads_never_fail_and_state_nothing(stdin, tmp_path):
    out = _run(stdin, tmp_path)
    assert out.returncode == 0 and json.loads(out.stdout).get("hookSpecificOutput", {}).get("additionalContext", X.THINK) == X.THINK


def test_the_answer_has_the_shape_claude_code_reads(tmp_path):
    payload = {"session_id": "p1", "cwd": str(tmp_path), "prompt": "नमस्ते 😀 deploy it to prodution\r\nand thanks","hook_event_name": "UserPromptSubmit"}
    out = _run(json.dumps(payload, ensure_ascii=False).encode("utf-8"), tmp_path)
    answer = json.loads(out.stdout)["hookSpecificOutput"]
    assert answer["hookEventName"] == "UserPromptSubmit" and "production" in answer["additionalContext"]
    assert (tmp_path / "s" / "p1.turn.json").is_file()


def test_the_dispatcher_runs_it(tmp_path):
    """As a link in the dispatcher's own process, the way Claude Code starts it."""
    config = json.loads((HOOKS / "dispatch.config.json").read_text(encoding="utf-8"))
    assert any("prompt_hook.py" in " ".join(link["cmd"]) for link in config["chains"]["user-prompt-submit"])
    payload = {"session_id": "d1", "cwd": str(tmp_path), "prompt": "deploy it to production please", "hook_event_name": "UserPromptSubmit"}
    env = {**os.environ, "CLAUDE_HOOK_STATE_DIR": str(tmp_path / "s")}
    out = subprocess.run([sys.executable, str(HOOKS / "dispatch.py"), "user-prompt-submit"], input=json.dumps(payload), text=True,
                         capture_output=True, env=env, timeout=60, check=False)
    assert "marked critical" in json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
