"""lib/effort_words: what a sentence says about how hard to think. The sentences are written in his style, none is his."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import model_intent as I  # noqa: E402
from lib import model_state as S  # noqa: E402

SAYS = {  # in a session where he has set nothing
    "max": ["bro run everything on max efforts", "max effort", "use maximum effort please", "can you do this one with full effort?", "opus only, max effort",
            "the export is wrong again. put full efforts on it", "i want the highest possible effort for this audit", "restart all sub agents on max",
            "run everything on max", "use max for all agents", "set effort to max", "effort max", "effort: max", "effort should be max", "max out the effort",
            "from high effort to max effort", "instead of normal effort use max", "the last fix was too quick, max effort now", "no use max effort",
            "this is a very important release so think with max effort and check everything twice", "sonnet only and max effort for the whole audit",
            "for the entire review use max effort", "max effort for this review"],
    "xhigh": ["use xhigh effort", "start again with xhigh effort", "from now on run the agents on xhigh"],
    "high": ["use high effort now", "run all agents on high effort", "switch to high effort", "use high effort now. then build a page where a customer can change the address, the phone number and the delivery time"],
    "medium": ["use medium effort for this", "set the effort to medium for everything", "make effort medium for all the agents"],
    "usual": ["normal effort", "back to normal", "dont use max effort for this", "no max effort now", "turn off max effort", "remove max effort from the agents"],
    None: ["fix the header", "is max effort on ?", "why is max effort so slow", "it took me a lot of efforts to build", "retry max 3 times", "zoom in to max",
           "the chatbot should use max effort for receipts", "use sonnet max effort batch apis for the bills", "make the ai use high effort",
           "when the last worker leaves the zone the siren must stop after two seconds and the lamp has to go back to normal",
           "my friend said max effort is better", "```\nmax effort\n```", "is this right ? <pasted_content id=\"a\">use max effort</pasted_content id=\"a\">",
           "show the max effort of each ticket in the table", "estimate the max effort in hours", "with minimum effort get maximum result",
           "the agents ran on max effort and burned my limit", "in the settings page show max effort and medium effort",
           "max effort for reviews, normal effort for everything else", "the volume goes to max", "too slow, go to medium", "keep the priority on high",
           "add a slider for the effort, medium by default", "the maximum effort a customer has to make is two clicks",
           "make the effort high for all tickets of the table",
           "set the effort to medium", "turn the efforts to xhigh"],  # in this form he means the models of his products, until he has set an effort here
}
# For one part of the work the lead can put it on that agent; the rest of the session must not cost more.
PARTS = {"max": ["use max effort for the plan", "max effort for the docs", "use max effort for the review of the login page", "use max effort only when needed",
                 "use opus on max effort for the plan", "opus for the design with max effort"],
         "low": ["low effort for the docs please", "use sonnet with low effort for the docs"]}
# A level beside a model that he orders is an order as well, whatever the level.
BESIDE = {"xhigh": ["use opus for this project and xhigh effort", "use opus and xhigh effort for this project", "use opus xhigh for this project", "opus only with extra effort",
                    "opus only at xhigh", "opus only, x-high effort", "every agent should run on opus with extra high effort"],
          "high": ["use sonnet with high effort"], "low": ["use sonnet and low effort"], "max": ["dont use sonnet, use opus with max effort"],
          "usual": ["dont use opus with max effort"],
          None: ["put extra effort in the design of this page", "the summary uses opus with high effort", "make the chatbot use opus with high effort"]}
# People put in an effort, and his own programs have workers. None of these may cost him his weekly limit.
PEOPLE = ["with max effort we can finish the depot page by friday so split it into tasks", "it needs max effort from the drivers so keep the form short",
          "we have to put max effort to win this client", "the guards have to give full effort in the night shift", "i dont want to waste max effort on this",
          "i already gave max effort for this customer, just finish the bill", "with maximum effort the crew can do 40 trips a day",
          "max effort is needed from the vendor side for the gate sensors", "with full effort from both sides we can close the deal, write the offer",
          "guys need to give maximum effort this week, so make a task board for them", "the drivers have to make max effort to be there before 9",
          "the hint should say use max effort for best results", "tooltip text: use max effort", "write in the guide that max effort costs more"]
WORKERS = ["start all the workers on max", "restart all workers on max", "set all the workers to max", "put the workers on high", "set the worker concurrency to max and restart them",
           "make the helpers run on max"]
# He has asked for max effort before. Each of these has to end it, none may keep it.
ENDS = {
    "usual": ["turn off max effort", "switch off max effort", "disable max effort", "remove max effort", "cancel max effort", "no more max effort", "max effort off",
              "max effort is off now", "turn max effort off", "end max effort", "stop using max effort", "dont use max effort", "no max effort", "max effort not needed",
              "max effort is not needed anymore", "no need of max effort", "get rid of max effort", "undo max effort", "instead of max effort use normal effort",
              "lower the effort please", "we dont need max effort for this", "max effort only when i say it", "never run on max effort without asking me",
              "back to normal effort", "put effort back to normal", "default effort again", "back to normal", "the page is fine now, max effort is enough",
              "you dont have to use max effort", "dont run everything on max effort",
              # the level is in force, so a few words are enough, and he leaves the comma out
              "remove max", "ok drop that max thing, it takes hours", "remove that max its taking hours", "turn off max", "no more max", "max off", "max is over now", "max is not needed now",
              "i dont need max anymore", "enough of max", "kill the max mode its too costly", "normal speed now", "dont think so much its slow", "back to default",
              "everything back to default now, model and effort both", "reset the effort", "put the effort back to how it was", "effort as before"],
    "medium": ["instead of max effort use medium", "change max effort to medium", "change from max effort to medium effort", "go back from max effort to medium effort",
               "max effort is too slow, go back to medium", "too slow, go to medium", "back to medium effort", "set the effort back to medium", "effort medium",
               "medium is enough", "use medium now", "swich to mediun effort"],
    "high": ["use high effort now", "from max to high", "all agents on high now", "high is fine now no need of max"],
    "low": ["use low effort for the rest", "go down to low effort"],
}


@pytest.mark.parametrize("text,want", [(t, level) for cases in (SAYS, BESIDE) for level, texts in cases.items() for t in texts])
def test_what_he_says_about_effort(text, want):
    assert I.effort(text) == want


@pytest.mark.parametrize("text,level", [(t, level) for level, texts in PARTS.items() for t in texts])
def test_an_effort_for_a_part_of_the_work_is_left_to_the_lead(say, text, level):
    said = say(text)
    assert "effort" not in said and said["effort_unclear"] == level
    assert I.effort(text, "max") is None  # and it ends nothing


@pytest.mark.parametrize("text", PEOPLE + WORKERS)
def test_the_effort_of_people_and_the_load_of_his_programs_are_no_setting(text):
    assert I.effort(text) is None


@pytest.mark.parametrize("text,want", [(t, level) for level, texts in ENDS.items() for t in texts])
def test_every_way_to_end_max_effort(text, want):
    assert I.effort(text, "max") == want


def test_an_effort_that_was_not_understood_is_told_and_one_of_people_is_not(say):
    """The lead can still set it on a call, so a missed one is not lost."""
    assert say("the money part i would do on high effort, the texts can be quick, and then look at all the reports once more")["effort_unclear"] == "high"
    for text in (*PEOPLE, "is max effort on ?", "show the max effort of each ticket", "fix the header", "max effort"):
        assert "effort_unclear" not in say(text), text


@pytest.mark.parametrize("no", ["dont", "do not", "please dont", "never", "you should not", "i dont want you to", "bro dont ever"])
def test_a_negation_in_front_of_the_verb_turns_it_around(no):
    for keep in ("stop max effort", "turn off max effort", "end the max effort", "lower the max effort", "reduce the effort", "go down to medium effort", "go to medium",
                 "switch to medium effort", "set it to low effort", "go back to normal effort"):
        assert I.effort(f"{no} {keep}", "max") in ("max", None), (no, keep)
    for order in ("use max effort", "run on max effort", "go to max effort", "set it to max effort", "start them on max", "let them run at max effort", "work with max effort"):
        assert I.effort(f"{no} {order}") != "max" and I.effort(f"{no} {order}", "max") == "usual", (no, order)


@pytest.mark.parametrize("text", ["fix the header", "is max effort on ?", "the volume goes to max", "move the button to low in the page and the text in medium size",
                                  "the priority of this ticket goes to high", "change the text from medium to large", *PEOPLE, *WORKERS,
                                  # "max" and "medium" of his pages
                                  "remove the max limit", "remove max from the table", "turn off the max button", "change the max to 10", "medium size is enough",
                                  "use medium size for the photos", "normal price is enough", "the max value is not needed in this chart", "dont remove max", "keep it on max",
                                  "the header is too big now. back to normal please", "make it back to normal", "everything is back to normal now, the upload works again",
                                  "right now the invoice reader in my product answers on high effort and that takes far too long for the people who wait for it"])
def test_talk_ends_nothing(text):
    assert I.effort(text, "max") in (None, "max")


@pytest.mark.parametrize("flood", ["max effort ", "effort max ", "instead of max effort ", "lower the effort ", "go to medium ", "only opus ", "use opus for the readme ", "write that ", "it should say ", "text: "])
def test_a_flood_costs_no_more_than_its_length(flood):
    """Compared with plain words of the same length on the same machine, so a busy runner does not matter."""
    text, plain = (flood * 30_000)[:300_000], ("check the page " * 30_000)[:300_000]
    took = []
    for t in (plain, text):
        t0 = time.perf_counter()
        for held in ("usual", "max"):
            I.effort(t, held)
        I.parse(t), I.unclear(t)
        took.append(time.perf_counter() - t0)
    assert took[1] < 15 * took[0] + 0.5


# --- a session ------------------------------------------------------------------------------------------------------------ #
@pytest.fixture()
def say(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    return lambda text, sid="s1": I.note_prompt(sid, str(tmp_path / "repo"), text) or {}


def test_a_level_lasts_for_the_session_beside_any_model_mode(say):
    assert say("run it with max effort") == {"model": None, "scope": None, "changed": False, "effort": "max"}
    assert say("max effort") == {}  # nothing new
    assert say("use opus for the report page")["model"] == "opus" and S.effort("s1") == "max"
    assert say("now add a filter to the invoice page, a new export button for the managers and a chart above the table")["model"] == "opus" and S.effort("s1") == "max"
    assert say("back to normal but keep max effort")["scope"] == "off" and S.effort("s1") == "max"
    assert S.effort("s2") is None and S.effort("") is None
    assert say("opus only")["scope"] == "only"
    assert say("normal effort")["effort"] == "usual" and S.effort("s1") == "usual"
    assert say("ok")["scope"] == "only"
    say("max effort")
    assert say("back to normal") == {"model": None, "scope": "off", "changed": True, "effort": "usual"}


def test_the_newest_level_counts(say):
    say("max effort")
    assert say("too slow, go to medium")["effort"] == "medium" and S.effort("s1") == "medium"
    assert say("ok max effort again")["effort"] == "max"


def test_a_word_against_a_max_that_he_picked_with_the_command(say, tmp_path):
    """/effort max is no word of his in a prompt; the status line saw it (session-bridge)."""
    assert say("turn off max effort") == {}  # nothing was set
    (tmp_path / "state" / "session-bridge").mkdir(parents=True)
    for sid, text, level in (("s2", "turn off max effort", "usual"), ("s3", "too slow, go to medium", "medium")):
        (tmp_path / "state" / "session-bridge" / f"{sid}.json").write_text('{"effort": "max"}', encoding="utf-8")
        assert say(text, sid)["effort"] == level
