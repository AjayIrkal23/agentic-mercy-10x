"""lib/model_intent.note_prompt over a whole session, and what the lead is told (lib/model_lines). What one sentence means is in
test_model_intent.py; the sentences are written in his style, none is his."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import model_intent as I  # noqa: E402
from lib import model_mode as M  # noqa: E402
from lib import model_state as S  # noqa: E402
from test_model_intent import NOT_OFF  # noqa: E402

LONG = "now build a page where a customer can change the address, the phone number and the delivery time, with a preview"  # a new task


@pytest.fixture()
def say(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)

    def _say(text, sid="s1"):
        got = I.note_prompt(sid, str(repo), text)
        now = I.active(sid, str(repo))
        assert now == ({k: v for k, v in got.items() if k not in ("changed", "effort", "effort_until", "open", "force")} if got and got["scope"] not in ("off", None) else None)
        stored = tmp_path / "state" / "model-modes" / "sessions" / f"{sid}.json"
        assert now == (json.loads(stored.read_text(encoding="utf-8"))["active"] if stored.exists() else None)  # the mod reads only the file
        return got and (got["model"], got["scope"], got["changed"])

    shift = [0]
    monkeypatch.setattr(S, "time", SimpleNamespace(time=lambda: time.time() + shift[0]))
    _say.later = lambda minutes: shift.append(shift.pop() + 60 * minutes)
    _say.now = lambda sid="s1": I.active(sid, str(repo))
    _say.lead = lambda want, sid="s1": S.said(sid, str(repo), want, by_lead=True)  # what scripts/model-mode.py stores
    _say.named = lambda sid="s1": (S.session(sid).get("named") or {}).get("models", [])
    return _say


# --- how long a mode lasts -------------------------------------------------------------------------------------------- #
def test_only_lasts_until_he_changes_it(say):
    assert say("fix the header") is None
    assert say("use only opus") == ("opus", "only", True)
    assert say(LONG) == ("opus", "only", False)
    assert say("use sonnet for this") == ("sonnet", "turn", True)  # his newest word wins, for its task
    assert say(LONG) == ("opus", "only", True)
    assert say("sonnet only") == ("sonnet", "only", True)
    assert say("back to normal") == (None, "off", True)
    assert say("ok") is None


@pytest.mark.parametrize("text", NOT_OFF)
def test_opus_only_survives_sentences_about_something_else(say, text):
    say("opus only")
    assert say(text)[:2] == ("opus", "only")


@pytest.mark.parametrize("text", [
    "continue", "yes", "ok go ahead", "whats the status ?", "still not fixed bro", "<task-notification>done</task-notification>",
    "the same for the other page too", "now the footer", "next make the header bigger",
    "also the export button has to be on the right side of the table and it should show how many rows there are"])
def test_a_model_for_a_task_holds_until_a_new_task_starts(say, text):
    say("use opus and build the settings page")
    say.later(90)
    assert say(text) == ("opus", "turn", False)
    say.later(90)
    assert say(LONG) == (None, "off", True)


def test_a_project_mode_is_there_in_the_next_session_and_not_in_another_repository(say, tmp_path):
    say("use opus for this project")
    assert say("hello", sid="s2") == ("opus", "project", False)
    assert I.note_prompt("s3", str(tmp_path), "hello") is None
    assert say("back to normal", sid="s2") == (None, "off", True)
    assert say("hello") is None


@pytest.mark.parametrize("text,stays", [
    ("everything back to default", True), ("back to default", True), ("go back to normal and then fix the total row of the depot page, it adds the tax twice", True),  # may be about his page
    ("make it back to normal", True), ("back to normal", False), ("ok back to normal please", False), ("no more sonnet only", True), ("agents back to normal", False),
    ("use default model selection", False), ("back to normal in this project", False), ("everything back to normal for this project please", False), ("unpin this project", False),
    ("the project is back to normal now", True), ("reset the project", True), ("go back to the default project", True), ("make this project normal again", True)])
def test_the_pin_of_a_project_falls_only_with_clear_words(say, text, stays):
    """A pin lasts for months. What only might mean the models ends what he set in this session, not the pin."""
    say("use opus for this project")
    say("sonnet only")
    say(text)
    assert (say.now("s2") or {}).get("scope") == ("project" if stays else None)


def test_a_part_leaves_the_rest_to_the_standing_mode(say):
    say("opus only")
    assert say("use fable for the plan") == ("opus", "only", False)  # the words alone change nothing
    say.lead({"model": "fable", "scope": "part", "parts": {"plan": "fable"}})
    assert say.now()["parts"] == {"*": "opus", "plan": "fable"}
    say.later(90)
    say(LONG)
    assert say.now()["scope"] == "only"


def test_the_words_that_end_the_pin_name_its_model(say):
    say("use opus for this project")
    say("no more opus only")
    assert say.now("s2") is None


def test_a_model_he_names_unclearly_is_left_to_the_lead(say):
    policy, run = M.load_policy(), {"agent_type": "frontend-uiux-designer", "title": "Start page"}
    for text in ("the start page needs taste, maybe fable", "can we do this page on fable ?"):
        assert say(text)[1:] == (None, False) and say.now() is None
        known = {**run, "mode": say.now(), "said": say.named()}
        assert M.decide(policy, asked="fable", usage=True, **known)["model"] == "fable"  # without his mention this would be opus
        assert M.decide(policy, **known)["model"] == "opus"
        say.later(90)
        say(LONG)
        assert say.named() == []  # it was for that task
    say("opus only")
    say("the start page needs taste, maybe fable")
    assert say.now()["scope"] == "only"  # his clear word stays above an unclear one


@pytest.mark.parametrize("text", ["why did fable do this ?", "dont use fable", "fix the footer"])
def test_no_unclear_mention(say, text):
    say(text)
    assert say.named() == []


def test_a_broken_state_file_is_no_mode(say, tmp_path):
    folder = tmp_path / "state" / "model-modes" / "sessions"
    folder.mkdir(parents=True)
    (folder / "s1.json").write_text("{ nope", encoding="utf-8")
    assert I.note_prompt("s1", str(tmp_path / "repo"), "hello") is None and say("opus only") == ("opus", "only", True)


# --- what the lead reads ---------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("text", ["opus only", "use haiku or sonnet", "use opus for this project", "use fable", "dont use haiku", "sonnet only today"])
def test_every_mode_can_be_said_in_one_sentence(say, text):
    say(text)
    line = I.describe(say.now())
    assert line.count(".") == 1 and any(m in line for m in M.MODES)


def test_nothing_to_say_and_the_end_of_a_mode():
    assert I.describe(None) == "" and I.describe({"scope": "off"}) == "" and I.describe({"scope": "off", "changed": True})


def test_the_line_for_a_ban_names_only_the_model_he_named(say):
    say("dont use sonnet")
    line = I.describe(say.now())
    assert "does not want sonnet" in line and not any(m in line for m in ("haiku", "opus", "fable"))


def test_the_line_says_what_runs_when_his_plan_ends_below_the_model(say, tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "plan-tier.json").write_text('{"schema": 1, "tier": "pro"}', encoding="utf-8")
    say("fable only")
    line = I.describe(say.now())
    assert "runs on opus" in line and "fable" in line
