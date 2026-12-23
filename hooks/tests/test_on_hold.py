"""What he lets hang on a word of his, sets for another day, doubts or complains about opens no gate, in English or in Hindi. "Dont push" and "dont commit" hold until he takes them
back. On 2026-12-23 a hundred of his orders were turned into such sentences by lot, and 75 of them still opened one.

Every way to hold something back meets every order, and every way to order it stays an order beside them."""
import importlib.util
import io
import json
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import on_hold, owner_word, turns  # noqa: E402
from lib.answers import pairs  # noqa: E402
from lib.order_scope import of_the_points  # noqa: E402
from lib.order_words import goes_ahead, reads  # noqa: E402
from lib.prompt_text import own_words  # noqa: E402

ORDERS = {"release": "deploy|deploy it|deploy to prod|push it live|redeploy the backend|deploy this on the server|commit and deploy|restart the api and deploy", "push": "push|push it|push to main|commit and push|merge it to main",
          "commit": "commit|commit it|commit everything", "delete": "delete the volume|delete the old rows|remove the old container", "rows": "update the db|run the migration|run the backfill on prod", "stop": "stop the worker"}
HIS_WORD = ("ask me before you {}|check with me first and then {}|{} only after my ok|once i have approved it {}|wait for my yes, then {}|first show me and then {}|{} but show me first|{} when the client approves|let me test it first then {}|take my permission before you {}"
            "|you may {} only when i write go|{} needs my approval|take approval from me and then {}|inform me before you {}|first tell me what changes then i will tell you to {}|you can {} when i am back|not without my permission, {}|dont {} without my ok|after my exam {}|ruko {}"
            "|pehle mujhse pucho phir {}|{} only when i ask you|first let the client test it then {}|after everything is tested by me {}|call me before you {}").split("|")
ANOTHER_DAY = ("{} tomorrow|{} on monday|we will {} next week|you can {} tomorrow not now|{} after the holidays|{} day after tomorrow|{} in the next sprint|remind me to {} on friday|we can {} later|{} but not before friday|not today {} tomorrow morning|tomorrow we {}"
               "|leave the {} for tomorrow|keep the {} for next week|kal {} karenge").split("|")
AGAINST = ("i said dont {0} why did you {0}|why did you {0}|why are you trying to {0}|who told you to {0}|did i ask you to {0}|you were not supposed to {0}|nobody asked you to {0}|i never said {0}|you should have asked me before you {0}|when did i tell you to {0}|you {0} last time and it broke"
           "|i dont think we should {0}|i am not sure if we should {0}|should we really {0}|it is not a good idea to {0}|it is too early to {0}|lets not {0}|better not {0}|i am against it, dont {0}|it was a mistake to {0}|neither test nor {0}|dn't {0}|no one should {0}|stop trying to {0}"
           "|cancel the plan to {0}|i changed my mind about {0}|we were going to {0} but not anymore|they asked to {0} but i said no|leave the {0} to me|i will {0} myself|{0} is a bad idea|{0} is not your job|{0} can wait|{0} is pending from my side|{0} cancelled|{0} nope"
           "|there is no rush to {0}|dont be in a hurry to {0}|it would be a disaster if you {0} now|i hate it when you {0} without asking|never do that again, i mean {0}|{0} stays off until monday|{0} is not for today|{0} will be done by the client"
           "|{0} mat karo|abhi {0} nahi karna|{0} karna mat|{0} abhi mat karna bhai|{0} ko rehne do|{0} na karo").split("|")
# what governs the verb makes it no order: a text, a time, somebody else, a question
NO_ORDER = ("take a backup before you {}|give me the command to {} i will run it|tell me the steps to {}|explain me how you {}|make a plan to {}|add a button to {}|it takes 10 min to {}|when you {} use the new key|you always {} without asking|my team will {}|we had to {} twice last week"
            "|can the app {} by itself|the one to {} is my colleague|then we talk about when to {}|wait ill {}|{} ho gaya kya").split("|")
STILL = ("use the script to {}|you forgot to {}|i want to {}|its time to {}|what you have to do is to {}|now can {}|you will have to {}|please {}|ok {}|you can {} now|go ahead and {}|{} and tell me once it is done|{} once the tests are green|the client approved it {}|i tested it myself {}|no need to ask me {}|dont wait for me {}|i think we should {}|{} and dont forget the docs|{} so that he can see it tomorrow"
         "|we have a demo tomorrow {}|{} it should be live before tomorrow|{} by tomorrow|why dont you {}|i said {}|{} without asking me|haan {}|{} kar do|{} then i will review it|this is not required now {}").split("|")


def says(text, kind, **more):
    return reads(own_words(text), kind, **more)


def test_every_way_to_hold_something_back_meets_every_order():
    orders = [(kind, act) for kind, acts in ORDERS.items() for act in acts.split("|")]
    assert [(kind, act) for kind, act in orders if says(act, kind) != "yes"] == []
    ways = [*HIS_WORD, *ANOTHER_DAY, *AGAINST, *NO_ORDER]
    assert [(way, kind, act) for way in ways for kind, act in orders if says(way.format(act), kind) == "yes"] == []
    assert [(way, act, says(way.format(act), "release")) for way in STILL for act in ("deploy it", "redeploy the backend", "commit and deploy") if says(way.format(act), "release") != "yes"] == []


@pytest.mark.parametrize("said, kind, verdict", [
    # "ask": the older order does not count, but the gate may put its question. "no": it may not
    ("ask me before you deploy", "release", "ask"), ("ask me before you delete the volume", "delete", "ask"), ("dont push without asking me", "push", "ask"), ("deploy it tomorrow", "release", "ask"), ("i dont think we should drop that table", "delete", "no"),
    ("neither push nor deploy", "push", "no"), ("neither push nor deploy", "release", "no"), ("who told you to deploy", "release", "ask"), ("why did you not deploy it", "release", ""), ("why did you remove the banner", "delete", ""),
    ("why are you adding a shadow around the picture remove it", "delete", ""), ("deploy mat karo", "release", "no"), ("take a backup before you deploy", "release", ""), ("deploy it, take a backup before you deploy", "release", "yes"),
    # only the act that it belongs to
    ("commit and push, deploy later", "push", "yes"), ("commit and push, deploy later", "release", "ask"), ("push it to dev and wait for my ok", "push", "yes"), ("deploy to dev first then prod once i have tested it", "release", "yes"), ("this container is not required delete it", "delete", "yes"),
    ("restart the worker the queue is paused", "release", "yes"), ("deploy it today not tomorrow", "release", "yes"),
    # what he wants to be given is no change on the server
    ("give me the status of the production server", "change", ""), ("make a list of what runs in production", "change", ""), ("download the last release", "release", ""), ("double check the deployment", "release", ""), ("after the last deploy the page is blank", "release", ""),
    ("deploy the migrations to supabase", "rows", "yes"), ("seed data like in the local one", "rows", "yes"),("can you send me the url of my server ?", "release", ""), ("give it more memory on the server", "change", "yes")])
def test_what_it_says_and_about_what(said, kind, verdict):
    assert says(said, kind) == verdict


def test_dev_now_and_production_only_when_he_is_asked():
    said = "deploy to dev and ask me before you deploy to prod"
    assert says(said, "release", target="dev") == "yes" and says(said, "release", target="prod") == "ask"


@pytest.mark.parametrize("said, hour, verdict", [("deploy it tonight", 14, "ask"), ("deploy it tonight", 22, "yes"), ("deploy it tonight", 1, "yes"), ("deploy it at 10 pm", 6, "ask"), ("deploy it at 10 pm", 23, "yes"), ("deploy it after 9 am", 22, "ask"),
                                                  ("deploy it now, tonight i will test it", 14, "yes")])
def test_the_evening_is_later_only_until_it_is_there(monkeypatch, said, hour, verdict):
    monkeypatch.setattr(on_hold, "_hour", lambda: hour)
    assert says(said, "release") == verdict


def test_a_yes_that_waits_is_none():
    assert not any(goes_ahead(own_words(t)) for t in ("yes tomorrow", "yes, but tomorrow", "yes but ask me before", "ok once i have checked it", "ok later", "haan kal", "yes only after my ok"))
    assert all(goes_ahead(own_words(t)) for t in ("yes i will test it later", "yes do it before tomorrow", "yes, tell me once it is done", "haan karo"))
    claude = "Two things are left:\n1. Deploy the api to the server?\n2. Update the old rows in the database?\n"
    for word in ("later", "tomorrow", "yes tomorrow", "nahi", "mat karo", "ask me first", "yes but ask me before", "yes when i am back"):
        points, _ = pairs(f"1 yes 2 {word}", claude)
        assert [of_the_points(points, kind, "", "") for kind in ("release", "rows")] == ["yes", "no"], word


def talk(*said):
    """His messages with a word of Claude between them, the newest first, as the gates get them."""
    now = datetime.now(timezone.utc)
    return [turns.Message(now - timedelta(minutes=len(said) - i), text, "Done." if i else "", False, False, "") for i, text in enumerate(said)][::-1]


@pytest.mark.parametrize("said, opens", [(("deploy it", "ask me before you deploy"), False), (("deploy it", "deploy tomorrow"), False), (("deploy it", "why did you deploy it"), False), (("deploy it", "ruko"), False), (("deploy it", "take a backup before you deploy"), True), (("deploy it", "why are you waiting deploy it"), True), (("deploy it", "why did you stop"), True),
                                         (("dont deploy it", "ok deploy it"), True), (("ask me before you deploy", "deploy it"), True)])
def test_the_newest_word_wins(said, opens):
    assert (owner_word.opened_by(talk(*said), "release") is not None) is opens


# --- "dont push" and "dont commit" where no word of his is needed else ------------------------------------------------- #
@pytest.fixture
def ask_gate(tmp_path, monkeypatch, capsys):
    """gate(command, *what he said) -> ("allow" | "ask" | "deny", the reason), in a repository of his with a dev branch and a remote."""
    spec = importlib.util.spec_from_file_location("gate_on_hold", HOOKS / "commit-gate.py")
    module, root = importlib.util.module_from_spec(spec), tmp_path / "shop"
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_scratch", lambda directory: False)  # the test's own folder lies below /tmp
    root.mkdir()
    for args in (("init", "-q", "-b", "dev"), ("commit", "-q", "--allow-empty", "-m", "first"), ("remote", "add", "origin", "https://git.example/shop.git")):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=", *args], check=True, capture_output=True)

    def gate(command, *said, **payload):
        now, path = datetime.now(timezone.utc), tmp_path / f"{uuid.uuid4().hex}.jsonl"
        path.write_text("".join(json.dumps({"type": "user", "timestamp": (now - timedelta(seconds=40 * (len(said) - i))).isoformat(), "message": {"content": text}}) + "\n" for i, text in enumerate(said)), encoding="utf-8")
        call = {"session_id": path.stem, "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(root), "transcript_path": str(path), "tool_use_id": "t1", **payload}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(call)))
        module.main()
        out = json.loads(capsys.readouterr().out or "{}").get("hookSpecificOutput", {})
        return out.get("permissionDecision", "allow"), out.get("permissionDecisionReason", "")
    return gate


PUSH, COMMIT = "git push origin dev", "git commit --allow-empty -m x"


@pytest.mark.parametrize("command, said, decision", [
    (PUSH, ("fix the header",), "allow"), (COMMIT, ("fix the header",), "allow"),  # without a word of his nothing changes
    (PUSH, ("fix the header, dont push",), "deny"), (PUSH, ("fix the header", "dont push it yet"), "deny"), (PUSH, ("fix the header. push mat karo",), "deny"), (COMMIT, ("fix the header, dont push",), "allow"),
    (COMMIT, ("fix the header and dont commit anything",), "deny"), (COMMIT, ("commit it but dont push",), "allow"), (PUSH, ("commit it but dont push",), "deny"),
    (PUSH, ("fix the header, ask me before you push",), "ask"), (COMMIT, ("fix the header, ask me before you commit",), "ask"), (COMMIT, ("dont commit without asking me",), "ask"),
    # he takes it back
    (PUSH, ("fix the header, dont push", "ok push it"), "allow"), (PUSH, ("fix the header, dont push", "now deploy it"), "allow"), (COMMIT, ("dont commit yet", "commit and push"), "allow"),
    # it is about something else
    (COMMIT, ("dont commit the env file",), "allow"), (PUSH, ("dont push node_modules",), "allow"), (PUSH, ("dont push to main",), "allow"), (PUSH, ("add push notifications, dont send a push twice",), "allow"), (PUSH + " --dry-run", ("dont push",), "allow")])
def test_dont_push_and_dont_commit(ask_gate, command, said, decision):
    assert ask_gate(command, *said)[0] == decision


def test_the_refusal_quotes_him_and_reaches_his_helpers(ask_gate):
    long = "the header is too big make it small and use the same colour as in the footer and dont push it i want to see it first then we go on with the footer and the menu"
    assert "dont push it i want" in ask_gate(PUSH, long)[1] and len(ask_gate(PUSH, long)[1]) < 400
    assert ask_gate(PUSH, "commit it but dont push", agent_id="a1") == ask_gate(PUSH, "commit it but dont push") and "dont push" in ask_gate(PUSH, "commit it but dont push", agent_id="a1")[1]
