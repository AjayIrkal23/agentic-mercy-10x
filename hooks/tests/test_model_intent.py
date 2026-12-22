"""lib/model_orders: what one prompt of the owner says about models and effort. The sentences are written in his style, none is his. A whole session is in
test_model_session.py, the way to the next agent in test_words_to_agents.py.

The rule in every test here: an order is stored exactly as he meant it or left to the lead, who is told; never something else, and never in silence."""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import model_intent as I  # noqa: E402
from lib import model_mode as M  # noqa: E402
from lib.model_orders import Force  # noqa: E402

OPUS, MAX = Force(frozenset({"opus"})), Force(level="max")

CLEAR = {  # one model for every agent -> how long. These are decided at once
    "opus only": ("opus", "only"), "only opus please": ("opus", "only"), "sonnet onky": ("sonnet", "only"), "ok use opus only now": ("opus", "only"),
    "all opus": ("opus", "only"), "from now on use sonnet for everything": ("sonnet", "only"), "use opus for all agents": ("opus", "only"),
    "everything in opus": ("opus", "only"), "turn on opus only mode": ("opus", "only"), "no sonnet, only opus": ("opus", "only"),
    "use opus for this project": ("opus", "project"), "always use sonnet in this repo": ("sonnet", "project"), "sonnet only for this project": ("sonnet", "project"),
    "use opus": ("opus", "turn"), "use fable bro": ("fable", "turn"), "switch to opus": ("opus", "turn"), "continue with sonnet": ("sonnet", "turn"),
    "can you use opus for this?": ("opus", "turn"), "dont use sonnet, use opus": ("opus", "turn"), "dont use sonnet use opus": ("opus", "turn"), "no use opus": ("opus", "turn"),
    "use opus only for this page": ("opus", "turn"), "sonnet only for today": ("sonnet", "only"), "use sonnet for today my limit is low": ("sonnet", "only"),
    "opus only fix the header properly": ("opus", "only"), "swich to sonnet only bro opus eats my limit": ("sonnet", "only"), "opus onlyyy": ("opus", "only"),
    "why are you using haiku bro use opus": ("opus", "turn"),
}
OTHERS = {  # decided the same way, or left to the lead
    "do it with Opus only, end to end": ("opus", "only"), "run in fable strictly": ("fable", "only"), "make sure they are all fable": ("fable", "only"),
    "nothing but fable for the agents": ("fable", "only"), "change all agents from sonnet to opus": ("opus", "only"), "swap haiku for sonnet everywhere": ("sonnet", "only"),
    "whenever you work in this project take opus": ("opus", "project"), "some fable paralel agents": ("fable", "turn"), "use 10 opus sub agents to check the whole app": ("opus", "turn"),
    "implement the settings page with fable": ("fable", "turn"), "do not run on opus, use sonnet": ("sonnet", "turn"), "not haiku, sonnet": ("sonnet", "turn"),
    "use fable instead of opus": ("fable", "turn"), "replace haiku with sonnet for this one": ("sonnet", "turn"), "i told you to use opus already, why sonnet": ("opus", "turn"),
    "use opus, sonnet is too weak for this": ("opus", "turn"), "keep all workers on opus till i tell you": ("opus", "only"), "from today every agent should be sonnet": ("sonnet", "only"),
    "make the backup first and when you can start that in haiku": ("haiku", "turn"), "for the footer use sonnet only": ("sonnet", "turn"), "fable only for this task": ("fable", "only"),
    "once the backup is done run the import on haiku": ("haiku", "turn"), "until tomorrow only sonnet please, my weekly limit is nearly gone": ("sonnet", "only"),
    "bro why again sonnet, i said opus, change it": ("opus", "turn"), "stop the haiku agents and start them again as sonnet": ("sonnet", "turn"),
    "in this project we always work with opus, remember that": ("opus", "project"), "opus only for the rest of the day and fix the depot page": ("opus", "only"),
    "for the next 3 hours run everything on opus only": ("opus", "only"), "till sunday use fable only": ("fable", "only"), "finish this page today with opus": ("opus", "turn"),
    "i want only opus agents for this whole audit": ("opus", "only"), "no more haiku or sonnet, all opus": ("opus", "only"), "make sure that only opus is used": ("opus", "only"),
    "every agent in this project stays on opus with extra effort": ("opus", "project"), "let opus check the photos page": ("opus", "turn"),
    "use fable for this because the app is big": ("fable", "turn"), "if the tests are done let opus review it": ("opus", "turn"),
}
PARTS = ["use fable for the plan and opus for the rest", "take opus for review and impl, use haiku for all the others", "use sonnet as main implementer and opus as orchestrator",
         "use fable for design rest all opus", "review it on opus and fix with sonnet", "only use opus when it is critical", "use opus only for implementation", "make the plan with fable",
         "tests can be sonnet", "put the file searching agents on haiku", "let the checking agents use sonnet, others stay", "the hard part is the offline sync, give that to fable",
         "when the opus agents are done run the remaining agents in sonnet", "build the reminder flow, use fable to understand and plan the structure",
         "design and planning should go to fable, implementation to sonnet", "use sonnet but for the payment part use opus", "opus for the login page and sonnet for the footer",
         "opus for the backend and sonnet for the frontend", "fable only for the hero section", "use opus only for the readme", "use opus but not for small things",
         "dont run everything on opus, use sonnet for the builders", "let opus do the review and sonnet the rest", "use opus but only for the plan", "haiku is enough for the texts"]
OFF = ["back to normal", "ok everything back to normal please", "ok go normal", "turn off opus only", "no more opus only", "opus only off", "use smart routing again",
       "choose the models yourself", "dont run everything on opus", "forget the opus only rule", "forget what i said about opus only", "opus only is not needed any more, thanks", "opus mode off",
       "return to default model selection", "everything back to default now model and effort both", "you decide opus or sonnet", "let it decide by itself which model",
       "pick the best model for each task", "models as before", "go back to how it was before for the models", "reset model selection", "back to default",
       "my limit is back, go back to the usual way", "back to normal its too costly", "put models and effort back to how they were", "run on the normal models again", "ok go auto now",
       "unpin this project", "remove the pin from this project", "go back to your own choice for the models", "opus off now", "not only opus, use sonnet too", "stop opus, go auto",
       "dont use only opus, sonnet is ok for small things", "opus is allowed again", "you can relax now, normal models and normal effort"]
# He sets something else back to normal, or lets something else be chosen: "opus only" has to survive all of these.
NOT_OFF = ["set the default selection of the dropdown to today", "make the normal selection in the table blue", "the lamp goes back to normal after two seconds",
           "use the default routing of the framework for this page", "add a normal mode and a dark mode to the settings", "show the automatic choice first",
           "smart routing for the delivery trucks is missing", "let the user choose the default option", "delete the opus only flag from the config file",
           "when the timer ends the colours go back to normal and the list reloads", "make it back to normal", "i dont want the shadow. make it back to normal",
           "the header is too big now. back to normal please", "change it back to default", "reset all the filters to default", "everything back to default on the settings page",
           "this layout was better, put it back to how it was before", "make the text normal again, not bold", "normal", "use default", "do it the smart way", "run the agents again",
           "auto mode on please", "use the default model for the chat page",  # the permission mode of Claude Code; a model of his product
           "run the agents like before", "reset the model and run the detection again", "use the previous selection", "use the model from the settings", "is it back to normal ?"]
SILENT = [
    "", "fix the header", "why would you use fable ?", "who asked you to use opus", "did you use opus for that?", "does the opus only mode still run ?",
    "is opus better than sonnet?", "it began with sonnet again, please check", "again fable, why?", "after my switch to haiku this came up",
    "use sonnet for bill analysis in the app", "the app should use haiku to read invoices", "for scoring take fable or opus",
    "add a dropdown for opus, sonnet and haiku", "our chatbot runs on haiku, is it enough for pdfs?", "opus is too expensive",
    "make the button say \"use opus only\"", "based on the opus docs write a guide", "aim for opus-like quality", "oops only this page",
    "keep a sonnet only and an opus only option around so that i can force it, haiku only too", "edit agents/opus/only.md",
    "how many opus agents did you start", "my friend told me to use fable for such things, what do you think",
    "change the default model of the bot to sonnet and keep haiku as fallback", "do sonnet workers see the same files",
    "for the expense module i want to use sonnet with the batch api, make it robust", "when the free plan is used up move the user from sonnet to haiku",
    "use sonnet very rarely", "the fable story page needs a new image", "sort the opts and plus buttons only", "i dont see opus in the list",
    "why dont you use opus ?", "he said dont use fable", "dont use sonnet in the chatbot, it is too slow", "use the opus api key from the vault",
    "why do you run everything on opus ?", "he said dont run everything on opus", "he told me not to use opus", "if you dont use opus it will fail",
    "the app should not use haiku for the invoices", "the opus agents you started look good", "the fable agent from yesterday never finished, what did it do",
    "i told the team to use opus for their own projects, add that to the wiki page", "opus only was a mistake", "opus only is too slow, what else can we do",
    "let haiku check whether the photo is blurred", "when the form is uploaded sonnet should read the passport and fill the rest",  # inside his product
    # opus is an audio format, and a word of his page can be the name of a model
    "the intercom audio should be opus only, no mp3", "record the voice notes in opus only", "use opus codec only for the calls", "convert all the recordings to opus",
    "the player supports only opus", "in the fable section of the kids app show only 5 stories", "on the opus page make the header blue", "the opus plan should cost 999",
    "rename the opus tab to pro", "write in the guide that the helpers can run on opus or sonnet", "add a line that says use opus only", "tooltip text: use opus only",
]
BANS = ["dont use {}", "no {} please", "never use {} again", "stop using {}", "i dont want {} agents", "without {} please", "{} is banned", "from now on dont use {}",
        "dont use {} anywhere", "dont go back to {}", "please dont move them to {}", "never give this to {}", "i told you not to use {}", "dont use {} for the readme"]
EFFORT = {  # in a session where he has set nothing
    "max": ["max effort", "bro run everything on max efforts", "use maximum effort please", "opus only, max effort", "run everything on max", "effort: max", "use max for all agents"],
    "xhigh": ["use xhigh effort", "start again with xhigh effort", "opus only with extra effort"], "high": ["use high effort now", "run all agents on high effort", "use sonnet with high effort"],
    "medium": ["use medium effort for this", "make effort medium for all the agents"], "low": ["use sonnet and low effort"],
}
EFFORT_LEFT = ["docs can be on low effort", "use max effort for the plan", "max effort for the docs", "use max effort only when needed", "use opus on max effort for the plan",
               "opus for the design with max effort", "give max effort to the login fix, rest normal", "max effort for reviews, normal effort for everything else",
               "the money part i would do on high effort, the texts can be quick, and then look at all the reports once more"]
NO_EFFORT = ["is max effort on ?", "why is max effort so slow", "it took me a lot of efforts to build", "retry max 3 times", "zoom in to max", "the chatbot should use max effort for receipts",
             "my friend said max effort is better", "```\nmax effort\n```", "show the max effort of each ticket in the table", "in the settings page show max effort and medium effort",
             "make the ai use high effort", "keep the priority on high", "add a slider for the effort, medium by default", "set the effort to medium",
             "with max effort we can finish the depot page by friday so split it into tasks", "it needs max effort from the drivers so keep the form short",
             "the guards have to give full effort in the night shift", "tooltip text: use max effort", "start all the workers on max", "set the worker concurrency to max and restart them",
             "remove the max limit", "turn off the max button", "medium size is enough", "the max value is not needed in this chart", "the volume goes to max"]
ENDS = {  # he has asked for max effort before
    "usual": ["turn off max effort", "no more max effort", "max effort off", "stop using max effort", "dont use max effort", "no need of max effort", "back to normal effort", "back to normal",
              "max can go", "remove max", "no more max", "max off", "reset the effort", "effort as before", "max effort is off now", "you dont have to use max effort", "kill the max mode its too costly",
              "ok drop that max thing, it takes hours", "never run on max effort without asking me", "no need of max now"],
    "medium": ["too slow, go to medium", "back to medium effort", "medium is enough", "use medium now", "swich to mediun effort", "change max effort to medium"],
    "high": ["use high effort now", "from max to high", "all agents on high now"], "low": ["go down to low effort"],
}


def said(text, force=Force()):
    got = I.read(text, force)
    return (got.mode or {}).get("model"), (got.mode or {}).get("scope"), got


@pytest.mark.parametrize("text", [*CLEAR, *OTHERS])
def test_one_model_for_every_agent(text):
    want = {**CLEAR, **OTHERS}[text]
    model, scope, got = said(text)
    assert (model, scope) == want or text in OTHERS and not got.mode and want[0] in got.models, got


@pytest.mark.parametrize("text", PARTS)
@pytest.mark.parametrize("force", [Force(), OPUS])
def test_an_order_for_a_part_of_the_work_reaches_nobody_else(text, force):
    """No list of words knows every part of his work. The lead does, so it is told, and nothing changes."""
    *_, got = said(text, force)
    assert not got.mode and not got.level and got.models


@pytest.mark.parametrize("text", OFF)
def test_the_usual_way_back_happens_or_the_lead_is_told(text):
    _, scope, got = said(text, OPUS)
    assert scope == "off" or got.open, got


@pytest.mark.parametrize("text", NOT_OFF)
def test_talk_about_something_else_ends_nothing(text):
    for force in (OPUS, MAX):
        *_, got = said(text, force)
        assert not got.mode and got.level in (None, force.level), got


@pytest.mark.parametrize("text", SILENT)
def test_talk_about_models_is_no_instruction(text):
    *_, got = said(text)
    assert not got.mode and not got.level, got


@pytest.mark.parametrize("text", BANS)
def test_a_model_he_does_not_want(text):
    for m in ("sonnet", "haiku"):
        *_, got = said(text.format(m))
        assert got.mode and got.mode["scope"] == "ban" and [b["model"] for b in got.mode["no"]] == [m] or not got.mode and got.models == (m,), got
    assert said("dont use sonnet")[2].mode["no"] == [{"model": "sonnet", "roles": ["*"], "task": False}]


def test_a_ban_ends_with_the_model_that_he_allows_again():
    banned = Force(banned=frozenset({"haiku", "sonnet"}))
    assert said("sonnet is ok again", banned)[2].mode == {"model": None, "scope": "lift", "models": ["sonnet"]}
    assert said("opus is allowed again", banned)[2].mode is None  # he had not ruled it out, and it is no order to run everything on it


def test_several_models_leave_the_choice_between_them():
    assert said("use sonnet or haiku")[2].mode["among"] == ["haiku", "sonnet"]
    assert said("use opus and sonnet smartly", OPUS)[1] == "off"


# --- effort --------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("text,level", [(t, level) for level, texts in EFFORT.items() for t in texts])
def test_what_he_says_about_effort(text, level):
    assert said(text)[2].level == level


@pytest.mark.parametrize("text", EFFORT_LEFT)
def test_an_effort_for_a_part_of_the_work_is_left_to_the_lead(text):
    for force in (Force(), MAX):
        *_, got = said(text, force)
        assert not got.level and not got.mode and got.levels, got


@pytest.mark.parametrize("text", NO_EFFORT)
def test_the_effort_of_people_and_the_load_of_his_programs_are_no_setting(text):
    assert not said(text)[2].level


@pytest.mark.parametrize("text,level", [(t, level) for level, texts in ENDS.items() for t in texts])
def test_every_way_to_end_max_effort(text, level):
    *_, got = said(text, MAX)
    assert got.level == level or not got.level and got.open, got


# --- generated wordings --------------------------------------------------------------------------------------------- #
NOT = ("dont", "do not", "please dont", "never", "you should not", "i dont want you to", "bro dont ever")
VERBS = ("use {m}|use {m} only|use {m} for everything|use 5 {m} agents|run it in {m}|run all agents in {m}|do it with {m}|switch to {m}|switch back to {m}|change them to {m}|go with {m}"
         "|go back to {m}|stick to {m}|stay on {m}|keep them on {m}|put everything on {m}|move all agents to {m}|give it to {m}|leave it to {m}|let {m} do it|start {m} agents|start again with {m}"
         "|launch it in {m}|take {m}|pick {m}|ask {m}|restart it on {m}|build it with {m}|build this page with {m}|write the code with {m}|work with {m}|continue in {m}|turn on {m} only mode"
         "|make it {m} only|make them all {m}|set the agents to {m}|use {m} in this repo").split("|")
ENDINGS = "turn off {m} only|stop the {m} only mode|remove the {m} only flag|leave the {m} only mode|forget the {m} only rule|reset the {m} only mode".split("|")


@pytest.mark.parametrize("no", NOT)
def test_a_negation_never_does_what_it_refuses(no):
    for m in ("sonnet", "opus"):
        for force in (Force(), OPUS):
            for verb in VERBS:
                model, scope, got = said(text := f"{no} {verb.format(m=m)}", force)
                assert not model and scope in (None, "ban", "off"), (text, got)
            for end in ENDINGS:
                assert not said(text := f"{no} {end.format(m=m)}", force)[2].mode, text
    for order in ("use max effort", "run on max effort", "go to max effort", "set it to max effort", "start them on max", "work with max effort"):
        assert said(f"{no} {order}")[2].level != "max", order
    for keep in ("stop max effort", "turn off max effort", "end the max effort", "go back to normal effort"):
        assert said(f"{no} {keep}", MAX)[2].level in (None, "max"), (no, keep)


TYPOS = {"opus": ["opus", "Opus", "OPUS", "oppus", "opsu", "opus 5.6", "claude opus"], "sonnet": ["sonnet", "somnet", "sonet", "Sonnet 5.6", "sonnnet"],
         "haiku": ["haiku", "hiaku", "Haiku 5.5"], "fable": ["fable", "fabel", "Fable", "fablee"]}
FRAMES = {"only": ["use only {m}", "{m} only", "only {m} please", "from now on use {m} for everything"], "turn": ["use {m}", "use {m} for this", "switch to {m}", "go with {m}"],
          "project": ["use {m} for this project", "always use {m} in this repo"]}
AROUND = ["{}", "ok {}", "fix the table header properly. {}", "{}. dont stop until it is done", "the page looks bad bro\n{}"]
PASTES = ["<pasted_content id=\"a1\">{}</pasted_content id=\"a1\">", "```\n{}\n```", "> {}", "\"{}\"", "● {}", "  ⎿  {}", "`{}`", "Claude wrote — {}"]


def check_generated(n: int, seed: int) -> None:
    rnd = random.Random(seed)
    for _ in range(n):
        name, scope = rnd.choice(list(TYPOS)), rnd.choice(list(FRAMES))
        words = rnd.choice(FRAMES[scope]).format(m=rnd.choice(TYPOS[name]))
        text = rnd.choice(AROUND).format(words)
        assert said(text)[:2] == (name, scope), (text, said(text))
        paste = rnd.choice(PASTES).format(words)
        *_, got = said(f"check this please\n{paste}\nand fix it")
        assert not got.mode and not got.open, paste
        assert said(f"use sonnet\n{paste}")[0] == "sonnet", paste  # his own words beside a paste count, the paste does not


def test_generated_wordings_typos_and_pastes():
    check_generated(1500, 7)


def test_no_text_makes_it_fail_and_the_answer_is_stable():
    rnd = random.Random(3)
    bits = ["use", "only", "opus", "sonnet", "fable", "haiku", "for", "the", "plan", "and", "rest", "not", "dont", ",", ".", "?", "\n", "```", "\"", "'", "/", "\\", "from", "to", "never",
            "5.6", "é", "हिंदी", "\u2028", "\x00", "if", "needed", "all", "agents", "[", "<pasted_content", "&", "project", "back to normal", "readme", "instead of", "off", "mode", "max", "effort"]
    for _ in range(4000):
        text = " ".join(rnd.choice(bits) for _ in range(rnd.randrange(0, 25)))
        for force in (Force(), OPUS, MAX):
            model, scope, got = said(text, force)
            assert got == I.read(text, force) and scope in ("only", "turn", "project", "part", "off", "ban", "lift", None) and model in (*M.MODES, None)
            assert (model is None) == (scope in ("off", "ban", "lift", None)) and got.level in (*M.EFFORTS, "usual", None)


@pytest.mark.parametrize("flood", ["max effort ", "instead of max effort ", "go to medium ", "only opus ", "use opus for the readme ", "write that ", "text: ", "use ", "opus, "])
def test_a_flood_costs_no_more_than_its_length(flood):
    """Compared with plain words of the same length on the same machine, so a busy runner does not matter."""
    took = []
    for text in (("check the page " * 30_000)[:300_000], (flood * 150_000)[:300_000]):
        t0 = time.perf_counter()
        I.read(text), I.read(text, MAX)
        took.append(time.perf_counter() - t0)
    assert took[1] < 15 * took[0] + 0.5
