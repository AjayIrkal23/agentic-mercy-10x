"""What he forbids never opens a gate, however he writes it, and "wait" holds what he had ordered. On 2026-12-23 "do not deploy it" opened a deploy.

Every ban word meets every way to order something, in front of the object and behind it: a handful of sentences had missed the hole for weeks."""
import importlib.util
import io
import itertools
import json
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import bans, on_hold, owner_word, turns  # noqa: E402
from lib.answers import pairs  # noqa: E402
from lib.order_scope import of_the_points  # noqa: E402
from lib.order_words import goes_ahead, reads, refuses, says_do_so  # noqa: E402
from lib.prompt_text import own_words  # noqa: E402

BANS = ("do not|don't|don’t|dont|Dont|DONT|DO NOT|do NOT|donot|do nt|dnt|don t|never|never ever|no need to|you dont have to|you don't need to|please dont|pls do not|i said dont|i told you dont|you must not|you should not"
        "|shouldnt|do not ever|dont you dare|under no circumstances|for now dont|make sure you dont|make sure not to|be careful not to|i dont want you to|we will not|dont even|dont just|dont also|do not yet").split("|")
WAYS = {  # each of them is an order when nothing forbids it
    "release": "deploy|deploy it|deploy the shop|redeploy the api|do the deploy|run the deploy|start the deployment|make it live|push it to prod|release it|publish it|go live|restart the api|reboot the server|start the server up again|finish the migration",
    "change": "deploy it|change the env on the server|update the settings in coolify|open the port on the server|turn on the firewall on the server",
    "rows": "run the migration|backfill the records in the database|update the 5 rows in the prod database|delete the old rows in the database|import the data in the live db",
    "stop": "stop the server|shut down the api|kill the worker|take down the app|delete the old container",
    "delete": "delete the database|remove the old container|drop the table|wipe the database|purge the old rows|clean up the old backups on the server|get rid of the old volume",
    "push": "push|push it|push to main|merge the branch|deploy it|ship it|make it live", "commit": "commit|commit it|commit and push|push it|raise a pr",
    "secret": "show me the env|print the secrets|give me the passwords", "send": "send it|send the mail|post it", "money": "refund the payment|pay it|transfer the money"}
AROUND = ("{}|{} now|{} yet|{} bro|no, {}|no {}|hold on, {}|wait {}|ok but {}|fix the header and {}|fix the header, {}|the page is slow. {}|{}, first fix the header|{} until i say|{} because the tests are red|{} ok ?").split("|")
BEHIND = "not now|not yet|dont|dont do it|no need|never|not today".split("|")


def says(text, kind, *rest, **more):
    return reads(own_words(text), kind, *rest, **more)


def forbidden():
    around = itertools.cycle(AROUND)
    for kind, ways in WAYS.items():
        for act in ways.split("|"):
            verb, _, thing = act.partition(" ")
            for ban in BANS:
                yield kind, next(around).format(f"{ban} {act}")
                if thing.startswith("the ") and not verb.startswith("make"):
                    yield kind, f"{thing} {ban} {verb} it"
                    yield kind, f"{thing}, {ban} {verb} it"
            if act in ("deploy", "deploy it", "push", "push it", "restart the api", "delete the database", "commit", "stop the server"):
                for ban in BEHIND:
                    yield kind, next(around).format(f"{act}, {ban}")
                    yield kind, f"{act if act.endswith((' it', verb)) else verb} {ban}"


def test_no_verb_of_a_ban_is_an_order():
    assert [f"{kind}: {act}" for kind, ways in WAYS.items() for act in ways.split("|") if says(act, kind) != "yes"] == []
    sentences = [*forbidden()]
    assert len(sentences) > 3000 and [f"{kind}: {text}" for kind, text in sentences if says(text, kind) == "yes"] == []


@pytest.mark.parametrize("said, kind", [
    # inside the verb, behind it, in a list, and in words that hold back
    ("make it not public", "release"), ("strictly do no deploy, only change it here", "release"), ("do everything except the deploy", "release"), ("do all of it without a deploy", "push"), ("release nothing until all of it passes", "release"),
    ("release nothing until all of it passes", "push"), ("dont commit, push or deploy", "push"), ("dont commit & push", "push"), ("dont commit/push", "push"), ("no touching, writing or deleting production data", "delete"), ("dont trigger the mail", "send"),
    ("skip the deploy", "release"), ("hold off on the release", "release"), ("cancel the push", "push"), ("stop the deployment", "release"), ("stop deploying", "release"), ("no deploy today", "release"), ("no deployments in main at all", "commit"),
    ("dont ever, under any circumstances, deploy it", "release"), ("i dont want it deployed", "release"), ("dont let it go live", "release"), ("delete nothing", "delete"), ("dont touch the server", "change"), ("make sure you dont touch the production server", "rows"),
    # the last word of a message counts
    ("deploy it, but not now", "release"), ("deploy it. no wait", "release"), ("delete the rest of the old rows, tell me first what goes, dont delete it directly", "delete"), ("push it, leave it for now", "push")])
def test_what_he_forbids_in_other_words(said, kind):
    assert says(said, kind) == "no"


@pytest.mark.parametrize("said, kind", [
    ("dont stop the app and delete the db", "delete"), ("finish the tests before the deploy", "release"), ("do everything before the deploy", "push"), ("it cannot be deployed yet", "release"), ("wait for dev to deploy", "push"),
    ("the client wants to delete the old rows, dont do it", "delete"), ("make changes only on my pc not on the server", "change"), ("i dont want that remove the account from the page", "delete"), ("no deploy it to dev", "release")])
def test_what_could_be_forbidden_is_no_order(said, kind):
    assert says(said, kind) != "yes"


@pytest.mark.parametrize("said, kind", [
    ("do deploy it", "release"), ("dont stop, deploy it", "release"), ("dont forget to deploy", "release"), ("dont wait, push it", "push"), ("why dont you deploy it", "release"), ("why not deploy it now", "release"), ("dont wait for me, deploy it", "release"),
    ("dont break anything and deploy it", "release"), ("dont touch the db just restart the api", "release"), ("dont skip the tests and deploy it", "release"), ("never mind, deploy it", "release"), ("no problem, deploy it", "release"),
    ("dont worry deploy it", "release"), ("dont ask me, just push", "push"), ("no need to test, deploy it", "release"), ("dont begin with the big import just deploy the small fixes to production", "release"), ("deploy it and dont stop", "release"),
    ("deploy it without stopping the api", "release"), ("deploy it then stop", "release"), ("delete the old rows, they are not needed", "delete"), ("delete the old database it is not needed", "delete"), ("dont delete anything, only restart the api", "release"),
    ("delete the old container on the server, dont wait", "delete"), ("dont add it on my pc i want to change it on the server", "change"), ("wait, deploy it to dev first", "release"), ("run till the migration", "rows"), ("push it. if the tests fail dont push it", "push")])
def test_an_order_beside_a_ban_stays_one(said, kind):
    assert says(said, kind) == "yes"


def test_what_is_no_ban_and_whom_a_ban_does_not_reach():
    assert not any(says(text, kind) for text in ("dont stop when i sleep", "go on, dont stop before the last page works", "dont stop to ask me questions") for kind in WAYS)
    assert says("nothing was lost or committed", "commit") == says("the list doesnt have the share button yet", "send") == says("it has to be automatic, i dont deploy it by hand", "release") == ""
    assert says("dont deploy to production", "release", target="dev") == "" and says("dont deploy to production", "release", target="prod") == says("dont deploy to production", "release") == "no"
    assert says("deploy it to dev. dont deploy it to prod", "release", target="dev") == "yes" and says("deploy it to dev. dont deploy it to prod", "release", target="prod") == "no"
    assert [says_do_so(t) for t in ("do this", "dont do this", "do not do it")] == [True, False, False]
    assert [goes_ahead(t) for t in ("yes", "yes not now", "do it not now", "dont ask, do it")] == [True, False, False, True] and [refuses(t) for t in ("dont", "do nt", "dont wait, do it", "keep going", "no problem, go")] == [True, True, False, False, False]


def talk(*rows):
    """("he" or "claude", text), the oldest first -> the messages as the gates get them, the newest first."""
    now, out, before = datetime.now(timezone.utc), [], ""
    for i, (who, text) in enumerate(rows):
        if who == "he":
            out.append(turns.Message(now - timedelta(minutes=3 * (len(rows) - i)), text, before, False, False, ""))
        before = text if who == "claude" else ""
    return out[::-1]


HE, CLAUDE = (lambda text: ("he", text)), (lambda text: ("claude", text))
ORDER = (HE("deploy it to production"), CLAUDE("I build it first."))


@pytest.mark.parametrize("rows, opens", [
    *[((*ORDER, HE(word)), False) for word in ("stop", "wait", "no wait", "not now", "hold on", "leave it", "wait ill check", "pls stop it", "stop for now", "please wait", "now stop everything please", "dont do anything", "wait for my ok", "i said dont", "please dont", "you dont have to")],
    *[((*ORDER, HE("wait"), CLAUDE("I wait."), HE(word)), opens) for word, opens in (("now deploy it", True), ("ok continue", True), ("make the header blue", False), ("what is left ?", False))],
    *[((*ORDER, HE(word)), True) for word in ("dont wait", "dont stop when i sleep", "is it done ?", "wait for the tests to pass and go on")],
    ((HE("deploy it"), CLAUDE("The header has a typo. Fix it too?"), HE("leave it")), True), ((HE("deploy it"), CLAUDE("The build is ready. Deploy it now?"), HE("not now")), False),
    ((CLAUDE("Shall I deploy it?"), HE("yes wait")), False), ((CLAUDE("Shall I deploy it?"), HE("yes dont wait")), True), ((CLAUDE("I am deploying the shop to the server now."), HE("stop it")), False),
    ((HE("restart the api on the server"), CLAUDE("I read the logs of the api on the server first."), HE("dont restart it")), False),
    ((HE("look at it"), CLAUDE("I would deploy the shop to production tonight and restart the api."), HE("I would deploy the shop to production tonight and restart the api. dont do this")), False)])
def test_the_newest_word_wins(rows, opens):
    assert (owner_word.opened_by(talk(*rows), "release") is not None) is opens


def test_wait_also_holds_a_deletion_and_stop_it_still_stops_what_claude_had_offered_to_stop():
    assert owner_word.opened_by(talk(HE("delete the old container on the server"), CLAUDE("I look at it first."), HE("wait ill check")), "delete") is None
    assert owner_word.opened_by(talk(CLAUDE("The old worker on the server hangs. Stop it?"), HE("stop it")), "stop")


@pytest.mark.parametrize("answer", ["dont", "DONT", "don’t", "do not", "do nt", "donot", "dnt", "never", "not now", "hold on", "no need", "cancel", "dont do it"])
def test_a_ban_at_one_of_several_points(answer):
    points, _ = pairs(f"1 yes 2 {answer}", "Two things are left:\n1. Deploy the api to the server?\n2. Update the old rows in the database?\n")
    assert [of_the_points(points, kind, "", "") for kind in ("release", "delete")] == ["yes", ""] and of_the_points(points, "rows", "", "") != "yes"


def gate(monkeypatch, tmp_path, file, tool, args, *said):
    path = tmp_path / f"{uuid.uuid4().hex}.jsonl"
    now = datetime.now(timezone.utc)
    path.write_text("".join(json.dumps({"type": "user", "timestamp": (now - timedelta(seconds=60 * (len(said) - i))).isoformat(), "message": {"content": text}}) + "\n" for i, text in enumerate(said)), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("gate_of_bans", HOOKS / file)
    module, out = importlib.util.module_from_spec(spec), io.StringIO()
    spec.loader.exec_module(module)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_name": tool, "tool_input": args, "cwd": str(tmp_path), "session_id": path.stem, "transcript_path": str(path), "tool_use_id": "t1"})))
    monkeypatch.setattr(sys, "stdout", out)
    module.main()
    return (json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def test_through_the_real_gates(monkeypatch, tmp_path):
    deploy, settings = {"command": "ssh root@web.example 'docker compose up -d'"}, {"file_path": str(Path.home() / ".claude/settings.json"), "content": "{}"}
    assert [gate(monkeypatch, tmp_path, "production-gate.py", "Bash", deploy, *said) for said in (("deploy it",), ("do not deploy it",), ("deploy it", "do nt deploy it yet"), ("deploy it", "wait"), ("hold on, do not deploy",), ("i dont think we should deploy",))] == ["allow", *["deny"] * 5]
    assert [gate(monkeypatch, tmp_path, "production-gate.py", "Bash", deploy, *said) for said in (("deploy it", "ask me before you deploy"), ("deploy it tomorrow",))] == ["ask", "ask"]
    assert gate(monkeypatch, tmp_path, "production-gate.py", "Bash", {"command": "ssh root@web.example 'docker volume rm app_data'"}, "ask me before you delete the volume") == "deny"  # a deletion is never a click
    named = "change the model in `.claude/settings.json`"
    names = [("change the model in .claude/settings.json",), ("do not change .claude/settings.json",), (named.replace("`", ""), "dont touch .claude/settings.json")]
    assert [gate(monkeypatch, tmp_path, "settings-protection-gate.py", "Write", settings, *said) for said in names] == ["allow", "ask", "ask"]


@pytest.mark.parametrize("word", ["dont ", "dont you ", "dont commit, ", "not now, ", "stop doing ", "wait, ", "do nt ", "dont\n", "deploy it not yet ", "skip the ", "a", "please ", "deploy it and ", "deploy it, ", "ask me before you deploy, ", "tomorrow deploy, ", "leave the push "])
def test_the_time_grows_with_the_text(word):
    def seconds(length):
        text, began = own_words(word * (length // len(word))), time.perf_counter()
        bans.one_spelling.cache_clear()
        for kind in ("release", "delete", "secret"):
            reads(text, kind, target="prod")
        on_hold.halts(text), on_hold.taken_back(text), on_hold.puts_off(text), bans.split_ban(text)
        return time.perf_counter() - began
    assert min(seconds(40_000) for _ in range(3)) < 12 * min(seconds(10_000) for _ in range(3)) + 0.05
