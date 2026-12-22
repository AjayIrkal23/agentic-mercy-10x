"""lib/spawn_ledger: a failure moves the next agent for the same thing up, a pass or a new run moves it down again, and unclear
facts change nothing."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import model_intent, spawn_ledger as L  # noqa: E402

WORKER, VERIFIER, REVIEWER = "implementation-engineer", "qa-verifier", "santa-reviewer"


@pytest.fixture()
def finish(tmp_path, monkeypatch):
    """One agent ends: its title, brief, the files it wrote, and its last message or, in a workflow, the object it answers with."""
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path / "state"))
    count = iter(range(99))

    def _finish(agent, title, *files, brief="Do it", says="done", answers=None, agent_id=None):
        path = tmp_path / f"agent-{next(count)}.jsonl"
        lines = [{"type": "user", "message": {"content": brief}}]
        lines += [{"message": {"model": "claude-sonnet-5-6", "content": [{"type": "tool_use", "name": "Write", "input": {"file_path": f}}]}, "type": "assistant"} for f in files]
        answers = answers if isinstance(answers, list) else [answers] if answers else []
        lines += [{"type": "assistant", "message": {"content": [{"type": "text", "text": a} if isinstance(a, str) else {"type": "tool_use", "name": "StructuredOutput", "input": a}]}} for a in answers]
        path.write_text("".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines), encoding="utf-8")
        path.with_suffix(".meta.json").write_text(json.dumps({"description": title}), encoding="utf-8")
        return L.stopped({"session_id": "s", "agent_id": agent_id or path.stem, "agent_type": agent, "agent_transcript_path": str(path),
                          **({"last_assistant_message": answers[-1]} if answers and isinstance(answers[-1], str) else {} if answers else {"last_assistant_message": says})})

    return _finish


def failed(title="Next step", brief="", role="impl"):
    return L.failed("s", role, title, brief)


def test_a_verdict_about_the_same_file_counts(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    finish(WORKER, "Footer", "/r/src/ui/footer.tsx")
    finish(VERIFIER, "Check it", brief="Run the cart/total.ts tests", says="Ran 4 tests.\n**Verdict: FAIL**, rounding is off")
    assert failed(brief="repair src/cart/total.ts") and not failed(brief="polish src/ui/footer.tsx")
    assert not failed(brief="repair src/cart/total.ts", role="design")  # another kind of work
    finish(VERIFIER, "Check again", brief="Run the cart/total.ts tests", says="Verdict: PASS")
    assert not failed(brief="repair src/cart/total.ts")


def test_the_run_after_the_failure_is_the_one_that_counts(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    finish(REVIEWER, "Review", brief="cart/total.ts", says='{"verdict": "BLOCK", "findings": []}')
    assert failed(brief="src/cart/total.ts")
    finish(WORKER, "Totals again", "/r/src/cart/total.ts")
    assert not failed(brief="src/cart/total.ts")


def test_without_a_named_file_the_words_of_the_title_decide(finish):
    finish(WORKER, "Round basket totals in the checkout")
    L.prompt("s", "still same", False)
    assert failed(title="Fix basket totals rounding") and not failed(title="Fix basket icon")


def test_the_verdict_of_a_workflow_is_an_object_that_the_event_does_not_carry(finish):
    """The last check of `build` said what fails, nobody noted it, and the next agent for that file ran on the weaker model."""
    finish(WORKER, "cart", "/r/src/cart/total.ts", answers={"status": "done"})
    finish(WORKER, "ui", "/r/src/ui/footer.tsx", answers={"status": "done"})
    red = {"pass": False, "failures": [{"package": "cart", "command": "npm test", "output": "FAIL src/cart/total.ts: expected 2, got 3"}]}
    finish(VERIFIER, "run all checks", brief="Packages: cart/total.ts, ui/footer.tsx", answers=red)
    assert failed(brief="repair src/cart/total.ts") and not failed(brief="polish src/ui/footer.tsx")  # only what the failure names
    finish(VERIFIER, "look again", brief="Is cart/total.ts right?", answers={"verdict": "pass"})
    assert not failed(brief="repair src/cart/total.ts")
    finish(REVIEWER, "review 01", brief="ui/footer.tsx", answers={"findings": [{"file": "ui/footer.tsx", "title": "Verdict: fail"}]})  # not checked yet, so no verdict
    assert not failed(brief="polish src/ui/footer.tsx")


@pytest.mark.parametrize("answers,bad", [
    ({"pass": True, "failures": []}, False), ({"pass": True, "failures": [{"output": "cart/total.ts: a doubt"}]}, False), ({"pass": False, "failures": [{"output": "cart/total.ts"}]}, True),
    ([{"pass": False, "failures": [{"output": "cart/total.ts"}]}, {"pass": True, "failures": []}], False), ([{"pass": True}, {"pass": False, "failures": [{"output": "cart/total.ts"}]}], True),
    ([{"pass": False, "failures": [{"output": "cart/total.ts"}]}, "Verdict: PASS, it was the clock"], False), (["Verdict: FAIL?", {"pass": True}], False)])
def test_only_the_last_answer_of_a_judge_counts(finish, answers, bad):
    """An agent that somebody goes on with answers twice, and the second time perhaps in words."""
    finish(WORKER, "cart", "/r/src/cart/total.ts", answers={"status": "done"})
    finish(VERIFIER, "run all checks", brief="cart/total.ts", answers=answers)
    assert bool(failed(brief="repair src/cart/total.ts")) is bad


def test_a_very_large_transcript_is_read_from_its_end(finish, monkeypatch):
    """It starts in the middle of a line, and that line must not cost the rest."""
    monkeypatch.setattr(L, "READ_MAX", 700)
    finish(WORKER, "cart", *(f"/r/src/old/{i:03d}.ts" for i in range(200)), "/r/src/cart/total.ts")
    finish(VERIFIER, "Check it", brief="cart/total.ts", says="Verdict: FAIL")
    assert failed(brief="repair src/cart/total.ts") and not failed(brief="repair src/old/001.ts")


def test_a_verdict_that_fits_nothing_marks_nothing(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    finish(WORKER, "Footer", "/r/src/ui/footer.tsx")
    finish(VERIFIER, "Check the release", says="Verdict: FAIL")
    assert not failed(brief="src/cart/total.ts") and not failed(brief="src/ui/footer.tsx")


def test_one_open_piece_of_work_is_clear_enough(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    finish(VERIFIER, "Check the result", says="Verdict: FAIL")
    assert failed(brief="src/cart/total.ts")


@pytest.mark.parametrize("text,want", [
    ("Verdict: FAIL", False), ("**VERDICT: BLOCK**, one confirmed HIGH", False), ("Overall verdict: FAIL, on one item", False), ('{"verdict":"fail"}', False),
    ("Status: PASS", True), ("VERDICT: CLEAR", True), ("Overall: green", True), ("Verdict: CHANGES REQUESTED, two low findings", None),
    ("Changes needed: the total is rounded twice", False), ("Verdict: changes required", False), ("Fail on 2 of 7 requests", False), ("## Pass", True),
    ("I fixed the failing test and the build passes", None), ("git status shows no stray files", None), ("Failing tests were there before, I left them", None),
    ("Passing the file to the parser works", None), ("", None), (None, None)])
def test_verdicts(text, want):
    assert L.verdict(text) is want


# What each judge is told to answer with, in agents/<name>.md. The words there and the ones that the ledger knows belong together.
@pytest.mark.parametrize("judge,words", [
    ("qa-verifier", {"pass": True, "fail": False, "partly proven": None}), ("santa-reviewer", {"pass": True, "changes needed": False, "incomplete": None}),
    ("security-sentinel", {"pass": True, "block": False})])
def test_the_ledger_knows_the_words_of_every_judge(judge, words):
    told = (Path(L.__file__).resolve().parents[2] / "agents" / f"{judge}.md").read_text(encoding="utf-8").lower()
    for word, want in words.items():
        assert word in told
        for report in (f"{word.capitalize()}. Five requests checked.", f"**{word.capitalize()}**\n\n1. Totals", f"Verdict: {word}", f"The diff is read.\n\n**Verdict:** {word}, see below"):
            assert L.verdict(report) is want, report


@pytest.mark.parametrize("text", [
    "still same", "still not fixed bro", "same issue again", "it is not working", "still the same error", "it didnt work", "still showing the old one",
    "the sum is still wrong when i change the date", "same problem as before on the phone", "that did not fix the scroll", "you didnt add the filter to the second table",
    "3rd time i am saying this, the label is cut off", "the menu broke again", "bro not working"])
def test_he_says_it_did_not_work(finish, text):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    model_intent.note_prompt("s", "/r", text)
    assert failed(brief="src/cart/total.ts")


@pytest.mark.parametrize("text", [
    "now add the footer", "looks good, next page", "is it done ?", "keep the same colour as before", "the button is still blue, nice", "is it still running ?",
    "are you still working on it", "i still need the export for the managers", "the search in the user list is not working, fix it with the new index and add a test for it",
    "use the same thing for the second table"])
def test_other_messages_are_no_complaint(finish, text):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    model_intent.note_prompt("s", "/r", text)
    assert not failed(brief="src/cart/total.ts")


def test_a_complaint_means_the_work_since_the_last_task(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    model_intent.note_prompt("s", "/r", "now build the footer with links to all the legal pages")
    finish(WORKER, "Footer", "/r/src/ui/footer.tsx")
    model_intent.note_prompt("s", "/r", "whats the status ?")
    model_intent.note_prompt("s", "/r", "still not fixed")
    assert failed(brief="src/ui/footer.tsx") and not failed(brief="src/cart/total.ts")


def test_the_repositorys_own_check(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    L.check("s", False, "src/ui/other.ts(3,1): error TS2322")
    assert not failed(brief="src/cart/total.ts")
    L.check("s", False, "src\\cart\\total.ts(3,1): error TS2322")
    assert failed(brief="src/cart/total.ts")
    L.check("s", True)
    assert not failed(brief="src/cart/total.ts")


def test_green_tests_do_not_overrule_him(finish):
    finish(WORKER, "Totals", "/r/src/cart/total.ts")
    L.prompt("s", "still same", False)
    L.check("s", True)
    finish(VERIFIER, "Check", brief="cart/total.ts", says="Verdict: PASS")
    assert failed(brief="src/cart/total.ts")


def test_a_common_file_name_alone_is_not_the_same_thing(finish):
    finish(WORKER, "Orders", "/r/src/orders/index.ts")
    L.prompt("s", "still same", False)
    assert failed(brief="src/orders/index.ts") and not failed(brief="src/users/index.ts")


def test_a_file_is_named_as_a_whole_or_not_at_all(finish):
    finish(WORKER, "Profile", "/r/src/user.ts")
    L.check("s", False, "src/superuser.ts(3,1): error TS2322\nsrc/user.tsx(1,1): error TS1005")
    assert not failed(brief="src/user.ts")
    L.prompt("s", "still same", False)
    assert failed(brief="repair src/user.ts") and not failed(brief="src/superuser.ts") and not failed(brief="src/user.tsx")


def test_an_agent_that_continues_is_one_run(finish, tmp_path):
    finish(WORKER, "Totals", "/r/a/b.ts", agent_id="x")
    finish(WORKER, "Totals", "/r/a/b.ts", agent_id="x")
    assert len(json.loads((tmp_path / "state" / "spawn-ledger" / "s.json").read_text(encoding="utf-8"))["runs"]) == 1


def test_readers_and_missing_files_leave_no_trace(finish, tmp_path):
    finish("Explore", "Look around")
    L.prompt("s", "still same", False)
    L.check("s", False, "x")
    assert not (tmp_path / "state" / "spawn-ledger").exists()
    assert L.stopped({})["ok"] is None and failed() is None
