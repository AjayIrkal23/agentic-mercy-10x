"""lib/model_intent: what one sentence of the owner says about models. The sentences are written in his style, none is his. Effort is in
test_effort_words.py, a whole session in test_model_session.py, the way to the next agent in test_words_to_agents.py."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import model_intent as I  # noqa: E402
from lib import model_mode as M  # noqa: E402

ALL = {  # one model for every agent -> how long
    "opus only": ("opus", "only"), "take only opus 5.6 for this one": ("opus", "only"), "only opus please": ("opus", "only"),
    "do it with Opus only, end to end": ("opus", "only"), "sonnet onky": ("sonnet", "only"), "ok use opus only now": ("opus", "only"),
    "run in fable strictly": ("fable", "only"), "make sure they are all fable": ("fable", "only"), "all opus": ("opus", "only"),
    "from now on use sonnet for everything": ("sonnet", "only"), "use opus for all agents": ("opus", "only"),
    "everything in opus": ("opus", "only"), "use somnet only end to end properly": ("sonnet", "only"),
    "turn on opus only mode": ("opus", "only"), "put it in sonnet only mode": ("sonnet", "only"), "nothing but fable for the agents": ("fable", "only"),
    "change all agents from sonnet to opus": ("opus", "only"), "swap haiku for sonnet everywhere": ("sonnet", "only"), "no sonnet, only opus": ("opus", "only"),
    "use opus for this project": ("opus", "project"), "always use sonnet in this repo": ("sonnet", "project"),
    "sonnet only for this project": ("sonnet", "project"), "whenever you work in this project take opus": ("opus", "project"),
    "only haiku for the agents in this project": ("haiku", "project"),
    "use opus": ("opus", "turn"), "on opus": ("opus", "turn"), "with sonnet": ("sonnet", "turn"), "use fable bro": ("fable", "turn"),
    "some fable paralel agents": ("fable", "turn"), "finish it in sonnet parrallel agents": ("sonnet", "turn"),
    "switch to opus": ("opus", "turn"), "go with the opus model": ("opus", "turn"), "continue with sonnet": ("sonnet", "turn"),
    "can you use opus for this?": ("opus", "turn"), "use 10 opus sub agents to check the whole app": ("opus", "turn"),
    "what you have to do is use sonnet and clean the folder": ("sonnet", "turn"), "implement the settings page with fable": ("fable", "turn"),
    "do not run on opus, use sonnet": ("sonnet", "turn"), "dont use sonnet, use opus": ("opus", "turn"), "not haiku, sonnet": ("sonnet", "turn"),
    "use fable instead of opus": ("fable", "turn"), "replace haiku with sonnet for this one": ("sonnet", "turn"),
    "why are you using haiku bro use opus": ("opus", "turn"), "i told you to use opus already, why sonnet": ("opus", "turn"),
    "use opus, sonnet is too weak for this": ("opus", "turn"), "/invoke-design use fable": ("fable", "turn"),
    "keep all workers on opus till i tell you": ("opus", "only"), "from today every agent should be sonnet": ("sonnet", "only"),
    "agents only fable ok? every time": ("fable", "only"), "put fable on this": ("fable", "turn"),
    "make the backup first and when you can start that in haiku": ("haiku", "turn"), "those two checks have to be run once more on fable": ("fable", "turn"),
    "for this page only, opus agents": ("opus", "turn"), "use opus only for this page": ("opus", "turn"), "for the footer use sonnet only": ("sonnet", "turn"),
    "for the time being use sonnet agents only": ("sonnet", "only"), "opus only for the whole app": ("opus", "only"), "fable only for this task": ("fable", "only"), "spin up sonnet helpers and rename the files": ("sonnet", "turn"),
    "give this one to fable": ("fable", "turn"), "the upload crashes, two opus agents can find out why": ("opus", "turn"),
    "once the backup is done run the import on haiku": ("haiku", "turn"),
    "dont turn off opus only": ("opus", "only"), "dont stop using opus": ("opus", "turn"), "dont forget to use opus": ("opus", "turn"),
    "opus only fix the header properly": ("opus", "only"), "until tomorrow only sonnet please, my weekly limit is nearly gone": ("sonnet", "only"),
    "put opus on all of it, sonnet is making too many mistakes": ("opus", "turn"), "make it opus again please": ("opus", "turn"),
    "bro why again sonnet, i said opus, change it": ("opus", "turn"), "stop the haiku agents and start them again as sonnet": ("sonnet", "turn"),
    "in this project we always work with opus, remember that": ("opus", "project"),
    "no use opus": ("opus", "turn"), "dont use sonnet use opus": ("opus", "turn"), "dont ask use opus": ("opus", "turn"),  # he leaves the comma out
    # a stated time says how long the mode stands, it is not "for one thing"; when the work is due says nothing about the mode
    "sonnet only for today": ("sonnet", "only"), "fable only for tonight then we see": ("fable", "only"), "opus only until tonight": ("opus", "only"),
    "opus only for the rest of the day and fix the depot page": ("opus", "only"), "sonnet only for one hour bro": ("sonnet", "only"), "opus only for a while": ("opus", "only"),
    "use sonnet for today my limit is low": ("sonnet", "only"), "today use sonnet, i have to save tokens": ("sonnet", "only"), "for the next 3 hours run everything on opus only": ("opus", "only"),
    "sonnet for all agents today": ("sonnet", "only"), "till sunday use fable only": ("fable", "only"), "finish this page today with opus": ("opus", "turn"),
    "i want only opus agents for this whole audit": ("opus", "only"), "no more haiku or sonnet, all opus": ("opus", "only"),
    "opus only for this phase": ("opus", "only"), "sonnet only for the next milestone and then we see": ("sonnet", "only"),
    "make sure fable is doing all of this": ("fable", "turn"), "make sure that only opus is used": ("opus", "only"), "sonnet should be used for everything": ("sonnet", "only"),
    "every agent in this project stays on opus with extra effort": ("opus", "project"), "pin this project to opus": ("opus", "project"), "this project always sonnet": ("sonnet", "project"),
    "i want opus to check it once": ("opus", "turn"), "let opus check the photos page": ("opus", "turn"), "when i upload the screenshot use opus to fix it": ("opus", "turn"),
    "use opus to check the forms": ("opus", "turn"), "use fable for this because the app is big": ("fable", "turn"), "if the tests are done let opus review it": ("opus", "turn"),
    # slips of the finger
    "swich to sonnet only bro opus eats my limit": ("sonnet", "only"), "swtich to opus only": ("opus", "only"), "chnage to opus only": ("opus", "only"), "opus onlyyy": ("opus", "only"),
}
PARTS = {
    "use fable for the plan and opus for the rest": {"plan": "fable", "*": "opus"},
    "take opus for review and impl, use haiku for all the others": {"impl": "opus", "review": "opus", "*": "haiku"},
    "use sonnet as main implementer and opus as orchestrator": {"impl": "sonnet", "plan": "opus"},
    "use haiku for the small stuff and fable for the tricky parts": {"*": "haiku", "critical": "fable"},
    "use fable for design rest all opus": {"design": "fable", "*": "opus"},
    "review it on opus and fix with sonnet": {"review": "opus", "impl": "sonnet"},
    "only use opus when it is critical": {"critical": "opus"},
    "use opus only for implementation": {"impl": "opus"},
    "when the opus agents are done run the remaining agents in sonnet": {"*": "sonnet"},
    "take opus for the plan and the review, coding you can do with sonnet": {"plan": "opus", "review": "opus", "impl": "sonnet"},
    "build the reminder flow, use fable to understand and plan the structure": {"plan": "fable"},
    "the hard part is the offline sync, give that to fable": {"critical": "fable"},
    "design and planning should go to fable, implementation to sonnet": {"design": "fable", "plan": "fable", "impl": "sonnet"},
    "use fable for the start page and opus for the rest": {"*": "opus"},  # `model` says that he named fable
    "use sonnet but for the payment part use opus": {"*": "sonnet"},
    "opus for the login page and sonnet for the footer": {},  # only the lead can tell which agent builds what
    "opus for the backend and sonnet for the frontend": {}, "for the readme take haiku and for the api take opus": {},
    "fable only for the hero section": {}, "use opus only for the readme": {}, "use opus but not for small things": {},  # here "only" makes it less
    "dont run everything on opus, use sonnet for the builders": {"impl": "sonnet"},
    "let fable do the tricky parts and sonnet the simple ones": {"critical": "fable", "*": "sonnet"}, "let opus do the review and sonnet the rest": {"review": "opus", "*": "sonnet"},
    "use opus but only for the plan": {"plan": "opus"},
}
OFF = ["back to normal", "ok everything back to normal please", "use opus and sonnet wisely", "mix opus and sonnet as you see fit", "turn off opus only", "no more opus only",
       "opus only off", "stop the sonnet only mode", "clear the sonnet only flag and use opus and sonnet", "use smart routing again", "let the hook decide the model",
       "choose the models yourself", "when a sonnet only flag is set anywhere remove it and put everything back to normal",
       "dont run everything on opus", "dont always use opus", "not everything needs opus", "dont use opus for everything", "not only opus, use sonnet too",
       "dont use only opus, sonnet is ok for small things", "you dont have to use opus", "there is no need to run them on opus",  # neither a ban nor "opus only"
       "forget the opus only rule", "opus only is not needed any more, thanks", "the opus only mode is no longer needed", "opus mode off", "stop using only opus",
       "ok now you can go back to the normal way of choosing the models", "from here on let the smart selection decide opus or sonnet by itself", "return to default model selection",
       "everything back to default now model and effort both", "you decide opus or sonnet", "choose between opus and sonnet by yourself", "let it decide by itself which model",
       "pick the best model for each task", "use the models as per my workflow", "models as before", "go back to how it was before for the models", "reset model selection",
       "back to default", "my limit is back, go back to the usual way", "back to normal its too costly", "back to normal, the depot page needs a total row",
       "put models and effort back to how they were", "go with the default models", "run on the normal models again", "ok go auto now", "stop opus, go auto",
       "unpin this project", "remove the pin from this project", "go back to your own choice for the models", "opus off now"]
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
]
# opus is an audio format, and a word of his page can be the name of a model. Not even the lead is told.
OTHER_THINGS = [
    "the intercom audio should be opus only, no mp3", "record the voice notes in opus only", "use opus codec only for the calls", "convert all the recordings to opus",
    "save the audio as opus not mp3", "the player supports only opus", "call audio in opus only, video in h264", "the podcast player only accepts opus and mp3",
    "in the fable section of the kids app show only 5 stories", "on the opus page make the header blue", "add a fable tab beside the poems tab", "the fable card should be on top",
    "in the sonnet category show 10 poems", "the opus plan should cost 999", "make the fable title bigger", "rename the opus tab to pro", "each fable story needs a cover image",
    # what he dictates for a page or his docs
    "write in the guide that the helpers can run on opus or sonnet", "add a line that says use opus only", "the tooltip should say use sonnet for small jobs", "tooltip text: use opus only",
]
BANS = {  # -> (model, for which roles, only for this task)
    "dont use sonnet": ("sonnet", ["*"], False), "no sonnet please": ("sonnet", ["*"], False), "without haiku please": ("haiku", ["*"], False),
    "i dont want sonnet agents": ("sonnet", ["*"], False), "stop using fable": ("fable", ["*"], False), "haiku is banned": ("haiku", ["*"], False),
    "never use opus again": ("opus", ["*"], False), "from now on dont use opus": ("opus", ["*"], False), "dont use sonnet anywhere": ("sonnet", ["*"], False),
    "dont use opus for the readme": ("opus", ["*"], True), "never use opus for the readme": ("opus", ["*"], True), "on this page dont use haiku": ("haiku", ["*"], True),
    "no fable for the reviews": ("fable", ["review"], True), "never use haiku for reviews": ("haiku", ["review"], False),
    # a negation in front of the verb turns an order around
    "dont change it to sonnet": ("sonnet", ["*"], False), "please dont move them to haiku": ("haiku", ["*"], False), "dont go back to sonnet": ("sonnet", ["*"], False),
    "never give this to haiku": ("haiku", ["*"], False), "dont spawn haiku agents": ("haiku", ["*"], False), "i told you not to use opus": ("opus", ["*"], False),
    "opus should not be used here": ("opus", ["*"], False), "dont build the page with sonnet": ("sonnet", ["*"], True),
}


@pytest.mark.parametrize("text", ALL)
def test_one_model_for_every_agent(text):
    got = I.parse(text)
    assert got and (got["model"], got["scope"]) == ALL[text], got


@pytest.mark.parametrize("text", PARTS)
def test_a_model_for_part_of_the_work(text):
    got = I.parse(text)
    assert got and got["scope"] == "part" and got["parts"] == PARTS[text], got


@pytest.mark.parametrize("text", OFF)
def test_back_to_the_automatic_choice(text):
    got = I.parse(text)
    assert got and got["scope"] == "off" and got["model"] is None, got


@pytest.mark.parametrize("text", SILENT + NOT_OFF)
def test_talk_about_models_is_no_instruction(text):
    assert I.parse(text) is None


@pytest.mark.parametrize("text", OTHER_THINGS)
def test_a_sound_format_and_the_words_of_his_pages_are_no_models(text):
    assert I.parse(text) is None and I.unclear(text) is None


@pytest.mark.parametrize("text", [
    "as soon as a driver gives the proof i want haiku to check if it is valid, and if it is then close the trip", "let haiku check whether the photo is blurred",
    "when the form is uploaded sonnet should read the passport and fill the rest", "i want opus to compare the photos of the driver with the licence",
    "fill the rest of the form, if you want use opus or sonnet for this as they wont be doing it that often"])
def test_a_model_that_most_likely_works_inside_his_product_is_left_to_the_lead(text):
    assert I.parse(text) is None and I.unclear(text)


@pytest.mark.parametrize("text", BANS)
def test_a_model_he_does_not_want(text):
    got = I.parse(text)
    assert got and (got["model"], got["scope"]) == (None, "ban"), got
    assert [(b["model"], b["roles"], b["task"]) for b in got["no"]] == [BANS[text]]


@pytest.mark.parametrize("text,no", [
    ("opus only and never use haiku again", [("haiku", False)]),
    ("use sonnet for the docs and dont use haiku", [("haiku", True)]),  # the order leaves other agents open
    ("dont use sonnet, use opus", []), ("use fable for the plan, dont use fable for the rest", [])])
def test_a_ban_beside_an_order(text, no):
    assert [(b["model"], b["task"]) for b in I.parse(text).get("no", [])] == no


def test_several_models_without_a_split_leave_the_choice_between_them():
    assert I.parse("take sonnet or haiku for these files")["among"] == ["haiku", "sonnet"]
    assert I.parse("start 6 haiku and opus agents in parallel")["among"] == ["haiku", "opus"]


def test_the_whole_prompt_counts_also_a_long_dictated_one():
    long = "so basically now what i want is that you check each and every single page of the application and see " * 60
    assert I.parse(long + "and use opus only")["scope"] == "only"
    assert I.parse("use opus only and then " + long)["scope"] == "only"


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
        for verb in VERBS:
            got = I.parse(text := f"{no} {verb.format(m=m)}")
            assert not got or got["scope"] in ("ban", "off"), (text, got)
        for end in ENDINGS:
            got = I.parse(text := f"{no} {end.format(m=m)}")
            assert not got or got["scope"] == "only" and not got.get("ends"), (text, got)



TYPOS = {"opus": ["opus", "Opus", "OPUS", "oppus", "opsu", "opus 5.6", "claude opus"], "sonnet": ["sonnet", "somnet", "sonet", "Sonnet 5.6", "sonnnet"],
         "haiku": ["haiku", "hiaku", "Haiku 5.5"], "fable": ["fable", "fabel", "Fable", "fablee"]}
FRAMES = {"only": ["use only {m}", "{m} only", "only {m} please", "run it in {m} strictly", "from now on use {m} for everything", "use {m} only end to end"],
          "turn": ["use {m}", "use {m} for this", "do it with {m}", "switch to {m}", "use 5 {m} sub agents", "go with {m}"],
          "project": ["use {m} for this project", "always use {m} in this repo"]}
AROUND = ["{}", "ok {}", "fix the table header properly. {}", "{}. dont stop until it is done", "the page looks bad bro\n{}", "{} hope i am clear"]
PASTES = ["<pasted_content id=\"a1\">{}</pasted_content id=\"a1\">", "```\n{}\n```", "> {}", "\"{}\"", "● {}", "  ⎿  {}", "`{}`", "Claude wrote — {}"]


def generated(rnd: random.Random):
    model, scope = rnd.choice(list(TYPOS)), rnd.choice(list(FRAMES))
    return model, scope, rnd.choice(FRAMES[scope]).format(m=rnd.choice(TYPOS[model]))


def check_generated(n: int, seed: int) -> None:
    rnd = random.Random(seed)
    for _ in range(n):
        model, scope, words = generated(rnd)
        text = rnd.choice(AROUND).format(words)
        got = I.parse(text)
        assert got and (got["model"], got["scope"]) == (model, scope), (text, got)
        paste = rnd.choice(PASTES).format(words)
        assert I.parse(f"check this please\n{paste}\nand fix it") is None, paste
        other, _, own = generated(rnd)
        got = I.parse(f"{own}\n{paste}")  # his own words beside a paste count, the paste does not
        assert got and got["model"] == other, (own, paste, got)


def test_generated_wordings_typos_and_pastes():
    check_generated(1500, 7)


def test_no_text_makes_it_fail_and_the_answer_is_stable():
    rnd = random.Random(3)
    bits = ["use", "only", "opus", "sonnet", "fable", "haiku", "for", "the", "plan", "and", "rest", "not", "dont", ",", ".", "?", "\n", "```", "\"", "'", "/", "\\", "from", "to", "never",
            "5.6", "é", "हिंदी", "\u2028", "\x00", "if", "needed", "all", "agents", "[", "<pasted_content", "&", "project", "back to normal", "readme", "instead of", "off", "mode"]
    for _ in range(4000):
        text = " ".join(rnd.choice(bits) for _ in range(rnd.randrange(0, 25)))
        got = I.parse(text)
        assert got == I.parse(text)
        if got:
            assert got["scope"] in ("only", "turn", "project", "part", "off", "ban") and got["model"] in (*M.MODES, None)
            assert (got["model"] is None) == (got["scope"] in ("off", "ban")) and all(b["roles"] for b in got.get("no", []))
    for odd in (None, 5, b"use opus", ["use opus"]):
        assert I.parse(odd) is None  # type: ignore[arg-type]
