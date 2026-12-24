"""His own words open the gates in front of production and of what has no undo; nobody else's do, and no word that means something else."""
import itertools
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import gate_state, gate_words, owner_word, turns  # noqa: E402

LEVELS = ("release", "change", "rows", "stop", "delete")
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
_WRITINGS = itertools.count(int(START.timestamp()))
PAGE ="now build a page with a table of all vehicles, filters for the type and the site, an export button, and pagination like on the other pages we have"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))


def transcript(tmp_path, *rows, minutes=1):
    """Rows oldest first: a string is his prompt, ("claude", text) an answer, any dict a raw row."""
    path = tmp_path / "t.jsonl"
    out = []
    for i, row in enumerate(rows):
        if isinstance(row, str):
            row = {"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": row}}
        elif isinstance(row, tuple):
            row = {"type": "assistant", "message": {"content": [{"type": "text", "text": row[1]}]}}
        out.append(json.dumps({"timestamp": (START + timedelta(minutes=i * minutes)).isoformat().replace("+00:00", "Z"), **row}, separators=(",", ":")))
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    # a real transcript only grows. This one is rewritten, at times to the same size within one tick of the kernel clock, so each writing gets a time of its own
    at = next(_WRITINGS) * 1_000_000_000
    os.utime(path, ns=(at, at))
    return path


def asked(path, kind, session="s"):
    return owner_word.asked({"transcript_path": str(path), "session_id": session}, kind)


def opens(tmp_path, *rows):
    return [kind for kind in LEVELS if asked(transcript(tmp_path, *rows), kind)]


@pytest.mark.parametrize("said, kind", [
    ("commit push and deploy to dev", "release"), ("commit push and deploy to dev", "commit"), ("pls make it live", "release"), ("push it to main", "commit"),
    ("restart the backend container on web1", "release"), ("host it on the server", "release"), ("put the new build on the server", "release"), ("deplyo it to prod", "release"),
    ("the site is down fix it fast", "release"), ("install nginx on the vps", "change"), ("set the env variable on production", "change"), ("set up the new server fully", "change"),
    ("add the missing stages in the production db", "rows"), ("take the app down for 5 min", "stop"), ("stop the old container on the server", "stop"),
    ("please delete the old staging database", "delete"), ("can you delete these two rows from the users table?", "delete"), ("clean up the old backups on the server", "delete"),
    ("start the dev server for me", "serve"), ("refund the last payment of that customer", "money"), ("send the invoice to him", "money"),
    ("stop the old worker on the server and delete it", "stop"), ("stop the old worker on the server and delete it", "delete"), ("purge the cloudflare cache", "delete"), ("undo the last deploy", "release"), ("do the deploy now", "release"),
    ("run the backfill for last month", "rows"), ("migrate the old orders to the new format", "rows"), ("correct the total of invoice 12 in the database", "rows"), ("wipe the staging db and seed it again", "rows"),
    ("open port 8443 on the vps", "change"), ("increase the memory limit of mongo on the server", "change")])
def test_a_request_opens_its_kind(tmp_path, said, kind):
    assert asked(transcript(tmp_path, said), kind)


@pytest.mark.parametrize("said, kind", [
    ("fix the login bug", "release"), ("don't deploy yet", "release"), ("until I say so, you wont do anything in prod", "release"), ("why did the deploy fail?", "release"),
    ("is the table deleted?", "delete"), ("the navbar looks bad on mobile", "stop"), ("add a delete button to the invoice page", "money"),
    ("make it look clean", "commit"), ("", "delete")])
def test_other_words_do_not(tmp_path, said, kind):
    assert not asked(transcript(tmp_path, said), kind)


@pytest.mark.parametrize("said", [
    "fix the dropdown on the orders page", "the delete button does nothing", "remove the header from the login page", "hope it is clear to you", "the reset password page is broken",
    "make the cards clean and clear", "stop the animation when the modal closes", "the app removes the filter when I go back", "clear the search box after submit",
    "drop shadow on the cards is too strong", "I deleted the old image myself", "how does the server clean up its logs?", "the deploy button is missing in the settings page", "deployment failed, check the logs",
    "explain how the deploy works", "the restart button should be blue", "change the color of the server card", "stop deploying after every commit", "stop all agents", "update the table layout"])
def test_words_about_a_page_or_a_question_open_nothing(tmp_path, said):
    """In 30 days 163 of his 1,948 messages opened deletion, 59 of them only through "clear" or "clean"."""
    assert opens(tmp_path, said) == []


def test_the_word_has_to_name_the_act(tmp_path):
    assert opens(tmp_path, "deploy it to production") == ["release", "change"]  # its settings come along, rows and removals do not
    assert opens(tmp_path, "take the app down for 5 min") == ["release", "stop"]  # and starts it again; no word for the firewall
    assert opens(tmp_path, "check the server and tell me why the page is slow") == []


def test_a_go_ahead_counts_for_what_claude_had_just_proposed(tmp_path):
    assert asked(transcript(tmp_path, "clean up", ("claude", "Shall I drop the table old_users in the dev database?"), "yes do it"), "delete")
    assert not asked(transcript(tmp_path, "look at the page", ("claude", "Shall I change the colour?"), "yes do it"), "delete")
    assert asked(transcript(tmp_path, "why is it slow", ("claude", "The worker container on the server hangs. Restart it?"), "ok"), "release")
    pasted = "Give the api container 6 cores and the background jobs on the server the rest, so exports never slow a request. Live, without a restart. Do this"
    assert asked(transcript(tmp_path, pasted), "change")


def at(monkeypatch, minutes):
    """The clock while a word is acted on."""
    monkeypatch.setattr(owner_word, "time", SimpleNamespace(time=lambda: (START + timedelta(minutes=minutes)).timestamp()))


def test_a_bare_question_asks_about_the_sentence_before_it(tmp_path):
    assert asked(transcript(tmp_path, ("claude", "I can delete the old images to free 20 GB. Should I?"), "yes do it"), "delete")
    assert not asked(transcript(tmp_path, ("claude", "The old images take 20 GB. I will not delete the volume. Should I go on with the page?"), "yes"), "delete")


def test_short_remarks_belong_to_the_task_before_them_and_a_new_task_ends_what_was_done(tmp_path, monkeypatch):
    talk = ["deploy it to production", ("claude", "Building."), "status?"]
    at(monkeypatch, 2.5)
    assert asked(transcript(tmp_path, *talk), "release")  # it is carried out here
    talk += [("claude", "Live."), PAGE]
    at(monkeypatch, 9)
    assert not asked(transcript(tmp_path, *talk), "release")
    assert asked(transcript(tmp_path, *talk, ("claude", "Done."), "deploy this too"), "release")


@pytest.mark.parametrize("next_word, still_open", [
    ("make the save button blue", False), ("check the login page on mobile", False), ("delete the old image on the server", True),
    ("and the old volume", True), ("do them again", True), ("is it gone?", True), ("start it back pls", True)])
def test_once_a_deletion_is_done_the_next_order_closes_it_a_short_one_too(tmp_path, monkeypatch, next_word, still_open):
    talk = ["delete the old container on the server", ("claude", "On it.")]
    at(monkeypatch, 1.5)
    assert asked(transcript(tmp_path, *talk), "delete")  # it is carried out here
    at(monkeypatch, 9)
    assert asked(transcript(tmp_path, *talk, ("claude", "Gone."), next_word), "delete") is still_open
    while_at_it = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": next_word}}
    assert asked(transcript(tmp_path, *talk, while_at_it), "delete")  # said while Claude is still deleting: the rest of it goes on


@pytest.mark.parametrize("order, kind", [
    ("deploy it to production", "release"), ("restart the api container on the server", "release"), ("set the memory limit to 4 gb in coolify", "change"), ("merge it to main", "push"),
    ("take the app down for 5 min", "stop"), ("refund the last payment of that customer", "money")])
def test_his_word_holds_until_it_is_done(tmp_path, monkeypatch, order, kind):
    """The one sentence he can remember. "Deploy it" stayed open for every small wish that came after the deploy."""
    first, short = [order, ("claude", "The build is red, I look at it.")], "make the save button blue"
    at(monkeypatch, 60)
    assert asked(transcript(tmp_path, *first, short), kind, "not yet done")  # so it still waits
    at(monkeypatch, 1.5)
    assert asked(transcript(tmp_path, *first), kind, "done")  # it is carried out here
    at(monkeypatch, 9)
    aside = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": short}}
    assert asked(transcript(tmp_path, *first, "is it done ?"), kind, "done") and asked(transcript(tmp_path, *first, aside), kind, "done")  # the rest of it goes on
    assert not asked(transcript(tmp_path, *first, short), kind, "done") and not asked(transcript(tmp_path, *first, PAGE), kind, "done")
    assert asked(transcript(tmp_path, *first, short, ("claude", "Ok."), order), kind, "done")


def test_an_order_that_went_on_for_dev_is_still_over_for_production(tmp_path):
    """The deploy to dev outlives other work until it is done, and then it was open for production, too."""
    def opened(command):
        path = transcript(tmp_path, "deploy it", ("claude", "Ok."), PAGE, ("claude", "Built."))
        return owner_word.asked({"transcript_path": str(path), "session_id": "both", "tool_name": "Bash", "tool_input": {"command": command}}, "release")
    assert opened("ssh dev-host 'docker compose up -d'") and not opened("ssh prod-host 'docker compose up -d'") and not opened("ssh web1 'docker compose up -d'")


@pytest.mark.parametrize("said, ends_it", [
    ("use 5-8 parallel sub agents in each step", False), ("check", False), ("pls check now", False), ("give me the ip for the wildcard", False), ("show me the status", False), ("done, look again, the box was not ticked", False), ("make a note", False),
    ("done. now fix the login page", True), ("i have a new task: fix the login page", True), ("make a note field on the order form", True), ("remember to fix the header on mobile", True), ("ok done, next make the sidebar collapsible", True), ("ok and add the volume", False),
    ("give me a page with all vehicles", True), ("check the login page on mobile", True), ("use the blue one for the header", True), ("the date in the header is wrong, make it short", True), ("restart it and check the page", False)])
def test_how_to_work_and_a_question_to_claude_are_no_other_work(tmp_path, monkeypatch, said, ends_it):
    """In the middle of a migration that he had ordered such words closed it. For a deletion they still do."""
    first = ["deploy it to production", ("claude", "Live on the first server.")]
    at(monkeypatch, 1.5)
    assert asked(transcript(tmp_path, *first), "release")
    at(monkeypatch, 9)
    assert asked(transcript(tmp_path, *first, said), "release") is not ends_it


def test_a_gate_waits_until_his_newest_word_is_in_the_file(tmp_path, monkeypatch):
    """Claude Code writes the transcript a moment after the hook has started. With the real program and a model that answers at once, "deploy it" was refused and
    "don't deploy it yet" overlooked."""
    path = transcript(tmp_path, "commit and deploy it", ("claude", "Live."))
    payload = {"transcript_path": str(path), "session_id": "late", "tool_name": "Bash", "tool_input": {"command": "x"}, "tool_use_id": "toolu_late"}
    naps: list = []

    def nap(seconds):
        naps.append(seconds)
        if len(naps) == 3:  # what the program had still to write, in its order
            row = {"type": "user", "origin": {"kind": "human"}, "timestamp": "2026-01-01T00:09:00Z", "message": {"content": "dont deploy it yet"}}
            call = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_late", "name": "Bash", "input": {"command": "x"}}]}}
            with path.open("a", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in (row, call)))
    clock = SimpleNamespace(sleep=nap, monotonic=lambda: sum(naps))
    monkeypatch.setattr(turns, "time", clock)
    assert not owner_word.asked(payload, "release") and owner_word.refused(payload, "release") and len(naps) == 3
    # a call that never comes: a limit, and only once for all questions of this process. An agent's call stands in another file
    assert not owner_word.asked({**payload, "tool_use_id": "toolu_never"}, "release") and sum(naps) < turns.LATE_S + 1
    before = len(naps)
    owner_word.asked({**payload, "tool_use_id": "toolu_never"}, "release")
    owner_word.asked({**payload, "tool_use_id": "toolu_of_an_agent", "agent_id": "a1"}, "release")
    owner_word.asked({**payload, "tool_use_id": "toolu_x", "transcript_path": str(tmp_path / "none.jsonl")}, "release")
    assert len(naps) == before


OPERATION = ["release", "change", "rows", "stop"]


@pytest.mark.parametrize("said", [
    "move everything from the old server to the new one", "I have asked the clients for 30 mins of downtime, its to move all the things from the old to the new, make the whole data migration end to end",
    "do the cutover now", "set up the new server fully", "migrate the production to the new vps", "we have a downtime of 20 min, start"])
def test_an_ordered_operation_opens_all_that_belongs_to_it_but_no_deletion(tmp_path, said):
    """13 of 20 stops in five real days came in the middle of work that he had ordered minutes before."""
    assert opens(tmp_path, said) == OPERATION


@pytest.mark.parametrize("said", [
    "move the save button to the new header", "write the data migration script", "deploy without downtime", "will there be a downtime?", "I will move the server myself", "move the server card to the left, the colors are wrong",
    "explain how to move to the new server", "dont move the server yet", "migrate the page to the new design", "the client asked to move the server"])
def test_words_that_only_sound_like_one(tmp_path, said):
    assert "stop" not in opens(tmp_path, said) and "rows" not in opens(tmp_path, said)


@pytest.mark.parametrize("said", [
    "from now use that server as well to speed things up", "use that server for the tests too", "start the build on the server", "run the tests on the server also", "put the server name in the header",
    "add a page where i can restart the server", "show the container status on the dashboard", "make a card for the backups"])
def test_a_server_that_only_helps_or_that_a_page_shows_opens_nothing(tmp_path, said):
    assert opens(tmp_path, said) == []


@pytest.mark.parametrize("said", [
    "finish the code cleanup branch and look at it", "pause the repo cleanup for now", "it will delete the old rows after a day", "make sure that it can remove old backups by itself", "from my website remove the old banner"])
def test_a_statement_the_name_of_a_task_and_a_text_on_a_page_delete_nothing(tmp_path, said):
    assert "delete" not in opens(tmp_path, said)


@pytest.mark.parametrize("word", ["cleanup ", "remove x ", "update it ", "move all ", "filter the server "])
def test_a_log_without_marks_does_not_stop_the_gate(word):
    import time

    from lib.order_words import reads
    began = time.perf_counter()
    for kind in ("delete", "rows", "release"):
        reads(word * (60_000 // len(word)), kind)
    assert time.perf_counter() - began < 5  # it was minutes, now 0.5 s


@pytest.mark.parametrize("said", ["cleanup the old containers", "do the cleanup of the old backups", "delete the demo users from the app", "remove the old rows in the db", "delete the old app on the server", "you can remove the old containers"])
def test_the_same_words_as_an_order(tmp_path, said):
    assert "delete" in opens(tmp_path, said)


@pytest.mark.parametrize("said", [
    "move the filter logic from the client to the server", "move the pagination to the server side", "shift this calculation to the backend server", "set up an express server with the routes",
    "add the mcp server to the config", "restart the mcp server", "create a websocket server in the backend", "make the list a server component", "add a server action for the form",
    "move all functions from the old file to the new one", "switch the tabs to the new design"])
def test_a_server_that_is_a_part_of_the_code_opens_nothing(tmp_path, said):
    assert opens(tmp_path, said) == []


@pytest.mark.parametrize("said", ["change the env on the server", "in the coolify dashboard set the memory limit to 4 gb", "and on the server as well", "copy the test data to the server"])
def test_work_on_the_server_itself_still_opens(tmp_path, said):
    assert {"release", "change"} <= set(opens(tmp_path, said))
    assert "release" in opens(tmp_path, "fix the export", ("claude", "Deployed to dev, it works there."), "in prod also")


def test_he_leaves_and_the_task_goes_on(tmp_path):
    talk = ["restart the worker container on the server", ("claude", "Restarted.")]
    left = "I am not in front of the pc now, whatever has to be done should be done by you, dont wait for me"
    assert "release" in opens(tmp_path, *talk, left, ("claude", "Ok.")) and opens(tmp_path, left) == []
    assert opens(tmp_path, *talk, "I am out now. " + PAGE, ("claude", "Ok.")) == []  # that is another task


def test_a_question_or_a_report_in_between_does_not_end_the_operation(tmp_path, monkeypatch):
    talk = ["move everything from the old server to the new one", ("claude", "I start with the volumes.")]
    at(monkeypatch, 1.5)
    assert opens(tmp_path, *talk) == OPERATION  # it is carried out here
    at(monkeypatch, 30)
    for between in ("What is left for me ? And which ports must be open on the router and in which menu, pls tell me", "here done", "clients are waiting", "I opened the ports"):
        assert opens(tmp_path, *talk, between, ("claude", "Ok.")) == OPERATION, between
    assert opens(tmp_path, *talk, PAGE) == []


def test_what_he_sends_back_and_what_he_answers_opens_what_it_names(tmp_path):
    offer = ("claude", "Two ways. A: Split the cores, the api and the user path get 6 vCPUs on their own, the background jobs keep the other 2. B: More memory for the worker. Which one?")
    picked = "Split the cores, the api and the user path get 6 vCPUs on their own, the background jobs keep the other 2."
    assert {"release", "change"} <= set(opens(tmp_path, offer, f"{picked} Do thus")) and {"release", "change"} <= set(opens(tmp_path, offer, f"{picked} wouldnt the exports get slow, pls do it like that"))
    assert "delete" not in opens(tmp_path, offer, f"{picked} Do thus") and "change" not in opens(tmp_path, offer, picked + " what does that mean ?")
    stops = "Stop the old worker on the server for five minutes and restart it with more memory."
    assert "stop" in opens(tmp_path, ("claude", f"Two ways. A: {stops} B: Keep it. Which one?"), f"{stops} Do thus")
    assert "rows" in opens(tmp_path, "check the records", form(**{"Release the held-back records in the database now?": "Release the 18 now"}))
    assert "delete" in opens(tmp_path, "check the repo", form(**{"What should happen with the two old branches?": "Retire them (Recommended)"}))
    assert "delete" not in opens(tmp_path, "check the repo", form(**{"What should happen with the two old branches?": "Keep them"}))


@pytest.mark.parametrize("said, kind", [
    ("and once done along with the video push it to github", "push"), ("i want one more thing in coolify, if someone opens the old address it should forward them to the new site", "change"),
    ("limit the memory of the mongo container", "change"), ("pin the api to 4 cores", "change")])
def test_his_everyday_words_for_work_on_a_server(tmp_path, said, kind):
    assert asked(transcript(tmp_path, said), kind)


def test_an_order_that_waits_outlives_the_work_he_adds_but_not_a_day(tmp_path, monkeypatch):
    talk = ["build the export, and once everything is done deploy it", ("claude", "Working on the export."), PAGE, ("claude", "Added to the list."), "status?"]
    at(monkeypatch, 200)
    assert asked(transcript(tmp_path, *talk), "release", "night")
    at(monkeypatch, 400)
    assert asked(transcript(tmp_path, *talk), "release", "night")  # and it does not stop halfway
    assert not asked(transcript(tmp_path, *talk, minutes=60 * 13), "release", "late")
    assert not asked(transcript(tmp_path, "delete the old container on the server", ("claude", "Which one?"), PAGE), "delete", "del")  # a removal does not wait
    assert asked(transcript(tmp_path, "delete the old container on the server when the new one runs", ("claude", "Yes."), PAGE), "delete", "later")


def test_a_remark_that_reads_like_an_order_does_not_hide_the_order_that_still_waits(tmp_path, monkeypatch):
    talk = ["once the export is done commit deploy and push to dev and prod", ("claude", "Working on the export."), "the setting on the server has to change those values directly", ("claude", "Noted."), PAGE]
    assert asked(transcript(tmp_path, *talk), "release", "one") and not asked(transcript(tmp_path, *talk[2:]), "release", "two")
    assert not asked(transcript(tmp_path, *talk[:2], "dont deploy yet", ("claude", "Ok."), *talk[2:]), "release", "three")  # a "no" in between ends it
    both = [talk[0], ("claude", "The export is done."), "deploy it", ("claude", "Live.")]
    at(monkeypatch, 3.5)
    assert asked(transcript(tmp_path, *both), "release", "four")  # carried out: the older order is done with it
    at(monkeypatch, 30)
    assert not asked(transcript(tmp_path, *both, PAGE), "release", "four")


def test_deploy_it_from_the_morning_is_no_word_for_the_afternoon(tmp_path):
    """His order: nothing in production until he says so. It was never carried out here, and the next task still needs a word of its own."""
    def aside(text):
        return {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": text}}

    def opened(*rows, command="ssh web1 'docker compose up -d' 2>/dev/null"):
        payload = {"transcript_path": str(transcript(tmp_path, *rows)), "session_id": str(len(rows)) + command, "tool_name": "Bash", "tool_input": {"command": command}}
        return owner_word.asked(payload, "release")
    morning = ["fix the login and deploy it", ("claude", "The login is fixed. The build is red, I stopped there.")]
    assert opened(*morning) and not opened(*morning, PAGE) and not opened(*morning, PAGE, command="ssh prod1 'docker compose up -d'")
    assert opened(*morning, PAGE, command="ssh dev1 'docker compose up -d'")  # dev is his daily routine
    assert opened("fix the login and deploy it", ("claude", "Reading the login."), aside(PAGE))  # he added work while the first was still under way
    stop = {"type": "user", "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}}
    assert opened("fix the login and deploy it", ("claude", "Reading the login."), stop, PAGE)
    assert not asked(transcript(tmp_path, "delete the old container on the server", ("claude", "Looking."), aside(PAGE)), "delete")  # a removal waits for nothing


@pytest.mark.parametrize("command, target", [
    ("ssh prod-host 'docker restart api' 2>/dev/null", "prod"), ("ssh web1 'docker restart api' >/dev/null 2>&1", ""), ("ssh dev-host 'docker restart api' 2>/dev/null", "dev"), ("ssh web1 'dd if=/dev/sda of=/dev/sdb'", ""),
    ("ssh web1 'cd /srv/app && npm install --save-dev x && npm run dev'", ""), ("ssh web1 'npm ci --omit=dev && pm2 restart api'", ""), ("ssh web1 'cat /dev/shm/x | psql'", ""), ("ssh web1 'cd /srv/dev/app && pm2 restart api'", "dev"),
    ("ssh h 'docker exec app-dev-db psql'", "dev"), ("ssh web1 'docker compose -f docker-compose.prod.yml up -d'", "prod"), ("git push origin dev && ssh h 'cd /srv/production && docker compose up -d'", "")])
def test_which_system_a_call_names(command, target):
    """`2>/dev/null` counted as "dev", so "deploy it to dev" opened production."""
    assert owner_word.target_of({"tool_name": "Bash", "tool_input": {"command": command}}) == target


def test_the_words_that_a_refusal_promises_do_open(tmp_path):
    for kind, words in gate_words.OPENS.items():
        assert asked(transcript(tmp_path, "check the page", ("claude", "Done."), words), "release" if kind == "upload" else kind), kind
    assert asked(transcript(tmp_path, "delete the old database on the server"), "delete")  # dangerous-bash-gate.py


@pytest.mark.parametrize("kind", ["release", "change", "rows", "stop", "delete", "money", "send"])
def test_his_yes_in_the_morning_opens_the_question_that_a_refusal_recommends(tmp_path, kind):
    """Claude finishes the rest and puts one question into its last line. During the night an agent reports, and Claude writes one more text behind it."""
    def final(text):
        return {"type": "assistant", "message": {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}
    report = {"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": "<task-notification>agent done</task-notification>"}}
    evening = ["fix the export", final(f"The export works, 12 tests pass.\n\n{gate_words.QUESTIONS[kind]}")]
    assert asked(transcript(tmp_path, *evening, "yes"), kind) and asked(transcript(tmp_path, *evening, "yes do it"), kind)
    assert asked(transcript(tmp_path, *evening, report, final("The agent for the docs is done, nothing new."), "yes"), kind)
    assert not asked(transcript(tmp_path, *evening, report, final("The agent found two colours for the header. Take the blue one?"), "yes"), kind)  # the newest question
    assert not asked(transcript(tmp_path, *evening), kind) and not asked(transcript(tmp_path, *evening, "no"), kind)


def test_the_last_word_wins(tmp_path):
    assert not asked(transcript(tmp_path, "deploy it", ("claude", "ok"), "wait don't deploy it"), "release")
    assert opens(tmp_path, "deploy it to production", ("claude", "ok"), "from now on only dev, no production") == []


@pytest.mark.parametrize("row", [
    {"type": "user", "origin": {"kind": "human"}, "message": {"content": "<task-notification>deploy to production</task-notification>"}},
    {"type": "user", "origin": {"kind": "peer"}, "message": {"content": "deploy to production"}},
    {"type": "user", "isMeta": True, "message": {"content": "deploy to production"}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u", "content": "deploy to production"}]}},
    {"type": "user", "origin": {"kind": "human"}, "message": {"content": "read this:\n```\ndeploy to production\n```"}}])
def test_text_that_is_not_his_never_opens(tmp_path, row):
    assert not asked(transcript(tmp_path, "look at the page", row), "release")


def test_the_order_that_claude_gives_to_a_second_claude_is_not_his(tmp_path, monkeypatch):
    """`claude -p 'delete ..'` from a shell of Claude: the only prompt of that session is Claude's. From his own terminal the same text is his."""
    order = {"type": "user", "promptSource": "sdk", "message": {"content": "delete the old container on the server"}}
    from_his_phone = {**order, "origin": {"kind": "human"}}
    typed = {**from_his_phone, "promptSource": "typed"}
    assert "delete" in opens(tmp_path, order)
    monkeypatch.setenv("AGENTIC_MERCY_STARTED_BY_CLAUDE", "1")
    assert opens(tmp_path, order) == [] and "delete" in opens(tmp_path, order, typed) and "delete" in opens(tmp_path, from_his_phone)
    assert turns.current_turn(transcript(tmp_path, order))[1] == ["delete the old container on the server"]  # the finish check of that session goes on


def form(**answers):
    """The row of a question form: {question of Claude: what he chose or typed}."""
    return {"type": "user", "toolUseResult": {"answers": {k.replace("_", " "): v for k, v in answers.items()}},
            "message": {"content": [{"type": "tool_result", "tool_use_id": "u", "content": "x"}]}}


def test_a_message_sent_while_claude_works_and_a_form_answer_are_his(tmp_path):
    aside = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": "and deploy it to dev"}}
    path = transcript(tmp_path, "fix the badge", aside)
    assert asked(path, "release") and turns.messages(path, 1)[0].text == "and deploy it to dev"
    assert turns.current_turn(path) == ("2026-01-01T00:00:00Z", ["fix the badge", "and deploy it to dev"])
    newest, older = turns.messages(transcript(tmp_path, "fix it", form(**{"Deploy to production now?": "Yes"})))
    assert (newest.text, newest.said_before, newest.answer, older.answer) == ("Yes", "Deploy to production now?", True, False)


@pytest.mark.parametrize("question, answer, wanted", [
    ("Deploy to production now?", "Yes", ["release", "change"]), ("Delete the three old containers on the server?", "Yes, all three", ["stop", "delete"]),
    ("What should happen with the old containers on the server?", "Delete all three", ["stop", "delete"]), ("Delete the 12 test records in the database?", "Yes", ["rows", "stop", "delete"]),
    # Claude wrote the question: what stands in it is no order of his
    ("Next I drop the users table on the production database. Which log level?", "warn", []), ("Next I drop the users table on the production database. Shall I set the level to warn?", "yes", []),
    ("I will delete the old backups on the server afterwards. Blue or green for the button?", "green", []), ("Deploy to production now?", "No, not yet", [])])
def test_the_order_has_to_stand_in_his_answer(tmp_path, question, answer, wanted):
    assert opens(tmp_path, "fix the badge", form(**{question: answer})) == wanted


def test_each_question_of_a_form_stands_alone_and_a_no_closes_what_was_open(tmp_path):
    two = form(**{"Delete the old staging database?": "No", "Is the new logo right?": "Yes"})
    assert opens(tmp_path, "fix the badge", two) == []
    assert not asked(transcript(tmp_path, "deploy it once it works", ("claude", "It works."), form(**{"Deploy to production now?": "Not yet"})), "release")


def test_an_order_for_dev_opens_no_production(tmp_path):
    def call(command, *rows):
        payload = {"transcript_path": str(transcript(tmp_path, *rows)), "session_id": command, "tool_name": "Bash", "tool_input": {"command": command}}
        return owner_word.asked(payload, "release")
    to_dev, to_prod, nowhere = "ssh h 'cd /srv/dev && docker compose up -d'", "ssh h 'cd /srv/prod && docker compose up -d'", "ssh h 'docker compose up -d'"
    assert [call(c, "push it and deploy to dev") for c in (to_dev, to_prod, nowhere)] == [True, False, True]
    assert [call(c, "deploy it to dev and prod") for c in (to_dev, to_prod, nowhere)] == [True, True, True]
    assert [call(c, "push and deploy", ("claude", "ok"), "wait, dev only until I say") for c in (to_dev, to_prod, nowhere)] == [True, False, False]


def test_a_missing_transcript_is_no_permission(tmp_path):
    assert not asked(tmp_path / "none.jsonl", "release") and not owner_word.asked({}, "release")
    gate_state.save("broken", "words", {"release": ["not", "a", "dict"]})
    assert asked(transcript(tmp_path, "deploy it"), "release", "broken")
