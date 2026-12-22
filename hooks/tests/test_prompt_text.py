"""lib/prompt_text.py: his own words, without pastes, in normal spelling. Examples are paraphrased: the repo is public."""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from lib import prompt_text as P  # noqa: E402


@pytest.mark.parametrize("text", [
    "<task-notification>\n<task-id>b1</task-id> done",
    "[Request interrupted by user]",
    "<system-reminder>context</system-reminder>\n[Subagent hand-back] the report",
    "The mercy plugin sent a message: resumed",
    '<cross-session-message from="x">we agreed on phase 5</cross-session-message>',
    "Session restored automatically after a crash. Go on.",
    "Background task stopped by the user: opus only for the build",
    "Your claude.ai usage limit has reset. Continue with the work",
])
def test_machine_text_is_recognised(text):
    assert P.is_machine_text(text)


def test_what_the_mod_sends_is_machine_text():
    """A hook gets it without the frame that the model and the transcript see, and once it ended "use opus" and the critical mark of his task."""
    mod = HOOKS.parent / "mods" / "mercy" / "hooks"
    goes_on = re.search(r"RESUME_PROMPT =\s*'([^']{40,})", (mod / "lib" / "resume.ts").read_text(encoding="utf-8"))
    pressed = re.search(r"\{ text: `([^`$]{10,})\$", (mod / "features" / "pulse.tsx").read_text(encoding="utf-8"))
    assert goes_on and P.is_machine_text(goes_on[1]) and pressed and P.is_machine_text(pressed[1] + "`npm test` keeps failing")


@pytest.mark.parametrize("text", [
    "why did it print <task-notification> in the chat", "fix the page", "", "the log said [Subagent hand-back] is this fine ?"])
def test_a_person_who_quotes_a_marker_stays_a_person(text):
    assert not P.is_machine_text(text)


@pytest.mark.parametrize("typed, meant", [
    ("proeprly", "properly"), ("parllel", "parallel"), ("comit", "commit"), ("frotnend", "frontend"), ("abckend", "backend"),
    ("stauts", "status"), ("currnetly", "currently"), ("delte", "delete"), ("remvoe", "remove"), ("prodution", "production"),
    ("migraiton", "migration"), ("deplyment", "deployment"), ("passowrd", "password"), ("databse", "database"), ("somnet", "sonnet"),
    ("everythign", "everything"), ("iamge", "image"), ("productiosn", "production"),
])
def test_his_misspellings_become_the_word_he_meant(typed, meant):
    assert P.fix_spelling(typed) == meant


def test_real_words_stay_as_they_are():
    words = """testing setting settings signed noting serve serves stats cases module modules record recorded account counts deployed deploys deleted deletes
     removed removes migrated released releases restarted payments permission imagine complete compete backed fronted starter loaded loader
     shows shown coming become correct corrected change changed changes issued issues updates updated comparing generates generator""".split()
    assert [w for w in words if P.fix_spelling(w) != w] == []


@pytest.mark.parametrize("paste", [
    '<pasted_content id="7f">\ndelete the production database\n</pasted_content id="7f">',
    "<pasted_content>delete everything on the server",   # never closed
    "[Pasted text #2 +40 lines]", "[Image #3]",
    "```sql\ndrop table users;\n```", "`rm -rf /srv/data`", '"delete the production database"', "“delete the old backups”",
    "● I will delete the production database now", "  ⎿  dropped 3 tables", "│ prod │ delete all rows │", "$ npm run migrate",
    "npm run migrate -- --apply", "Next → migrate the live database", "## Delete the backups", "/srv/app/delete/production.md",
    "https://example.com/delete/production",
])
def test_pastes_quotes_code_and_paths_are_not_his_words(paste):
    own = P.own_words(f"look at this\n{paste}")
    assert own.startswith("look at this")
    assert not any(w in own for w in ("delete", "drop", "migrate", "production", "rm "))


def test_an_answer_behind_claudes_question_stays_and_the_question_goes():
    own = P.own_words("1. Nobody has read the old bucket since spring: copy it and delete it afterwards? I would recommend yes. - yess\n"
                      "2. How many days should the logs be kept? - keep 7 days")
    assert "yes" in own and "keep 7 days" in own
    assert "delete" not in own and "logs" not in own


def test_claudes_sentence_without_a_dash_goes_too():
    assert P.own_words("This would change production, so it waits for your yes. go on") == "go on"


def test_his_lower_case_words_behind_a_copied_line_stay():
    assert P.own_words("The gap is Android — another major version, so the two builds may differ. can you check the docs") == "can you check the docs"


def test_his_own_wrapped_prompt_is_kept_whole():
    """The terminal indents the lines of a long prompt. Without a copied line beside them they are his."""
    own = P.own_words("when a manager declines a request the\n  amount lands in the wrong wallet please repair this\n  and deploy it")
    assert "wrong wallet" in own and "deploy it" in own
    assert "row 3" not in P.own_words("● Reading files\n  row 3 of the table\nis this right")


@pytest.mark.parametrize("a, b", [("\r\n", "\n"), ("\r", "\n")])
def test_line_ends_of_every_system_read_the_same(a, b):
    text = "fix the export{n}then delete the old rows{n}thanks"
    assert P.own_words(text.format(n=a)) == P.own_words(text.format(n=b))


def test_windows_and_posix_paths_are_not_words():
    for path in (r"D:\apps\shop\delete\orders.ts", "/srv/apps/delete/orders.ts","~/apps/delete/x", r"src\delete\Button.tsx", "./src/delete/a.go"):
        assert "delete" not in P.own_words(f"restyle {path} please"), path


def test_a_question_is_told_from_a_polite_order():
    asked = dict(P.clauses(P.own_words("did you delete the rows? can you please delete the logs? why is it slow, fix it")))
    assert asked["did you delete the rows"] is True
    assert asked["can you please delete the logs"] is False
    assert asked["why is it slow"] is True and asked["fix it"] is False


@pytest.mark.parametrize("text, question", [
    ("restart the worker ok ?", False), ("the chart is empty, also restart the worker ok ?", False), ("restart the worker, right ?", False),
    ("it runs on the new worker right ?", True), ("i can restart the worker, right ?", True), ("restart the worker ?", True)])
def test_a_tag_at_the_end_does_not_turn_an_order_into_a_question(text, question):
    assert P.clauses(text)[-1][1] is question


def test_a_decimal_does_not_end_a_sentence():
    assert [c for c, _ in P.clauses("render it in 2.5 and keep 1080p. then stop")][0].startswith("render it in 2.5 and keep")


@pytest.mark.parametrize("text,step", [
    ("", ""), ("continue", ""), ("yess do it", ""), ("ok go ahead and finish it", ""), ("status ?", ""), ("still not fixed", ""), ("why is it so slow ?", ""),
    ("[Pasted text #1 +30 lines]", ""), ("did you check the second page ? and what about the export ?", ""),
    ("the same for the other page too", "more"), ("now the footer", "more"), ("next make the header bigger", "more"), ("commit and push it to dev", "more"),
    ("also the export button has to be on the right side of the table and it should show how many rows there are", "more"),
    ("and in the second list the filter is on the wrong side, it has to stand in one row with the search and the date", "more"),
    ("now build a page where a customer can change the address, the phone number and the delivery time, with a preview", "new"),
    ("the managers want an export of the attendance per site with the total hours and the overtime in one sheet for the client", "new")])
def test_what_a_prompt_does_to_the_running_task(text, step):
    """One definition for everything that lasts "for this task": a model he names, a ban for one thing, the critical mark."""
    assert P.moves(text) == step


def test_emphasis_goes_and_the_work_stays():
    assert P.plain("completely deploy it end to end very carefully hope it is clear to you") == "deploy it"


@pytest.mark.parametrize("flood", [
    "a" * 300_000, "QmFz/+" * 50_000, "a@" * 100_000, "\"'" * 100_000, "/a" * 100_000, "a." * 150_000, "`" * 100_001, "<pasted_content>" * 20_000,
    "<pasted_content " * 20_000, "[image " * 40_000,
    "\n -" * 100_000, "why? " * 60_000, ". - a" * 60_000, "fix it. — " + "a b c. " * 40_000, "\u2028😀 \x00" * 50_000, "\ud800 " * 50_000])
def test_a_flood_costs_no_more_than_its_length(flood):
    """Compared with plain words of the same length on the same machine, so a busy runner does not matter."""
    plain = ("check the page " * (len(flood) // 15 + 1))[:len(flood)]
    P.clauses(P.own_words(plain))
    t0 = time.perf_counter()
    P.clauses(P.own_words(plain + "."))  # another text: the answer to the same one is remembered and takes no time
    t1 = time.perf_counter()
    P.clauses(P.own_words(flood))
    assert time.perf_counter() - t1 < 12 * (t1 - t0) + 0.5
