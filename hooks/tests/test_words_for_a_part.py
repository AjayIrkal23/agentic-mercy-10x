"""Orders that no rule can place: for a part of the work, or an end in words nobody foresaw. Nothing changes by itself, the lead hears of it, and it stores what he
meant with scripts/model-mode.py, which takes only what his own prompts named. Through the real hooks; the sentences are written in his style, none is his."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from test_words_to_agents import AGENTS, HOOKS, LONG, he  # noqa: F401 - `he` is the fixture
from lib import model_state

SCRIPT = HOOKS.parent / "scripts" / "model-mode.py"


def table(he, **call):  # noqa: F811
    return {who: he.agent(who, **call) for who in AGENTS}


def lead(he, *args):  # noqa: F811
    """The lead runs the script in its shell."""
    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": he.sid}
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=he.cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)


@pytest.mark.parametrize("before,says,call,runs", [
    ([], "docs can be on low effort", {"effort": "low"}, "sonnet/low"), ([], "put the file searching agents on haiku", {"model": "haiku"}, "haiku/xhigh"),
    (["opus only"], "tests can be sonnet", {"model": "sonnet"}, "sonnet/xhigh"), ([], "make the plan with fable", {"model": "fable"}, "fable/xhigh"),
    (["max effort"], "medium effort is enough for the translations", {"effort": "medium"}, "sonnet/medium"),
    (["opus only"], "let the checking agents use sonnet, others stay", {"model": "sonnet"}, "sonnet/xhigh")])
def test_an_order_for_a_part_changes_only_the_calls_of_the_lead(he, before, says, call, runs):  # noqa: F811
    he.say("fix the header", *before)
    was, line = table(he), he.statusline("medium")
    told = he.say(says)
    assert table(he) == was and he.statusline("medium") == line
    assert "model-mode.py" in told and next(iter(call.values())) in told
    assert he.agent("docs", **call) == runs
    he.say(90, LONG)  # it was for that task; without his word a call can still take Haiku, but not Fable
    assert he.agent("docs", **call) == {"haiku": "haiku/xhigh", "fable": "opus/xhigh"}.get(call.get("model"), was["docs"])


@pytest.mark.parametrize("before,says", [
    ("opus only", "opus is allowed again"), ("opus only", "ok go normal"), ("opus only", "forget what i said about opus only"), ("max effort", "max can go"),
    ("dont use sonnet", "sonnet is ok again"), ("opus only", "you can relax now, normal models and normal effort")])
def test_an_end_ends_the_thing_it_names_or_the_lead_is_told(he, before, says):  # noqa: F811
    usual = table(he)
    he.say(before)
    held, told = table(he), he.say(says)
    assert held != usual and told
    if table(he) != usual:
        assert table(he) == held and "model-mode.py" in told
        assert lead(he, "end").returncode == 0 and table(he) == usual


def test_an_end_leaves_everything_else(he):  # noqa: F811
    he.say("opus only", "max effort", "dont use haiku", "no more opus only")
    assert he.agent("builder") == "sonnet/max" and he.agent("reader", model="haiku") == "sonnet/max"
    he.say("remove max", "haiku is ok again")
    assert he.agent("builder") == "sonnet/xhigh" and he.agent("reader", model="haiku") == "haiku/xhigh"


def test_what_the_lead_hears_about_effort_on_a_call_is_true(he):  # noqa: F811
    assert he.agent("builder", effort="medium") == "sonnet/xhigh" and "`xhigh`" in he.told and "unless the owner names a lower one" in he.told
    he.say("max effort")
    assert he.agent("builder", effort="medium") == "sonnet/max" and "`max`" in he.told and "owner set it" in he.told
    he.say("the texts can go on medium effort")
    assert he.agent("builder", effort="medium") == "sonnet/medium" and not he.told


# --- what the lead stores ------------------------------------------------------------------------------------------- #
def test_the_lead_stores_what_he_meant_and_nothing_else(he):  # noqa: F811
    he.say("opus only", "tests can be sonnet")
    got = lead(he, "set", "checks,reviews=sonnet", "--until", "session")
    assert got.returncode == 0 and "sonnet for reviews" in got.stdout and "opus for everything else" in got.stdout
    assert he.agent("reviewer") == "sonnet/xhigh" and he.agent("builder") == "opus/xhigh"
    assert "sonnet review" in he.statusline("medium")
    he.say(90, LONG)
    assert he.agent("reviewer") == "sonnet/xhigh"
    he.say("back to normal")
    assert he.agent("builder") == "sonnet/xhigh" and "agents:" not in he.statusline("medium")


@pytest.mark.parametrize("until,says", [("task", "for this task"), ("session", "for this session"), ("today", "until five in the morning")])
def test_the_script_says_for_how_long(he, until, says):  # noqa: F811
    he.say("opus only, but the reviews can be on sonnet with max effort")
    for what in ("reviews=sonnet", "rest=opus reviews=sonnet", "all=opus", "reviews=max", "all=max"):
        got = lead(he, "set", *what.split(), "--until", until).stdout
        assert says in got.replace("Max effort.", "Max effort for this session."), (what, got)


def test_a_level_for_a_part(he):  # noqa: F811
    he.say("max effort for the reviews")
    assert lead(he, "set", "reviews=max").returncode == 0
    assert he.agent("reviewer").endswith("/max") and he.agent("builder") == "sonnet/xhigh" and "max review" in he.statusline("medium")
    he.say(90, LONG)
    assert not he.agent("reviewer").endswith("/max")


@pytest.mark.parametrize("says,args", [
    ("fix the header", ["set", "all=opus"]), ("fix the header", ["set", "all=max"]), ("fix the header", ["ban", "opus"]), ("fix the header", ["end"]),
    ("tests can be sonnet", ["set", "all=opus"]), ("tests can be sonnet", ["set", "checks=sonnet/low"]), ("tests can be sonnet", ["set", "all=opus", "--until", "project"]),
    ("tests can be sonnet", ["set", "the-tests=sonnet"]), ("```\nuse opus for the tests\n```", ["set", "checks=opus"])])
def test_nothing_is_stored_that_his_own_prompt_did_not_name(he, says, args):  # noqa: F811
    he.say(says)
    was, got = table(he), lead(he, *args)
    assert got.returncode == 1 and got.stderr and not got.stdout and table(he) == was


def test_an_agent_stores_nothing(he):  # noqa: F811
    for words in ("set all=opus", "end", "opus xhigh", "clear", "ban sonnet"):
        payload = {"session_id": he.sid, "cwd": str(he.cwd), "agent_id": "a1", "tool_input": {"command": f"cd /x && python3 ~/.claude/scripts/model-mode.py {words}"}}
        assert he.guard.storing(payload)["hookSpecificOutput"]["permissionDecision"] == "deny", words
    assert he.guard.storing({"agent_id": "a1", "tool_input": {"command": "python3 ~/.claude/scripts/model-mode.py status"}}) == {}


# --- what was stored before ------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("text,runs", [("opus xhigh", "opus/xhigh"), ("opus", "opus/xhigh"), ("opus max", "opus/max")])
def test_a_pin_that_an_older_version_wrote_goes_on(he, text, runs):  # noqa: F811
    folder = he.state / "model-modes"
    folder.mkdir()
    (folder / model_state.repo_key(he.cwd)).write_text(text, encoding="utf-8")
    he.say("continue")
    assert set(table(he).values()) == set(table(he, effort="low").values()) == {runs}
    he.say("the start page needs taste, maybe fable", "ok go normal")
    assert set(table(he).values()) == {runs}  # neither of them is a clear word about the project


def test_a_session_file_of_an_older_version_is_read(he):  # noqa: F811
    he.say("opus only", "max effort")
    path = he.state / "model-modes" / "sessions" / "s1.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    old = {k: v for k, v in old.items() if k not in ("named", "levels")} | {"turn": {"model": "fable", "scope": "part", "parts": {}, "since": 1}}
    path.write_text(json.dumps(old), encoding="utf-8")
    he.say("continue")
    assert he.agent("builder") == "opus/max"
