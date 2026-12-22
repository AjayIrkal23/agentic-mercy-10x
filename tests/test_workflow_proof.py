"""A workflow calls something complete only when it was shown: failed, unread and unchecked work is named in the result.
Runs in the stand-in of test_workflows.py, where the general cases (lost agents, usage limit) are."""
from __future__ import annotations

import pytest
from test_workflows import CLEAN, CUT, DONE, GREEN, NODE, SMALL, TREE, call, go, labels, packages, pkg

pytestmark = pytest.mark.skipif(NODE is None, reason="node not on PATH")

BUG = {"severity": "critical", "file": "src/a/x.ts", "line": 3, "title": "refund is paid twice", "failure": "a retry", "fix": "a key"}
FOUND = {"label": "^review", "value": {"findings": [BUG], "not_read": []}}
HOLDS = {"label": "^check the findings", "value": {"report": "/r/SANTA-REVIEW.md", "verdicts": [{"id": "F1", "holds": "yes", "why": "w"}]}}
BLOCKED = {"status": "blocked", "summary": "the ledger has no idempotency key", "checks": []}


def cut(**more) -> dict:
    return {"label": CUT["label"], "value": {**CUT["value"], **more}}


def build(tmp_path, *replies: dict, rows: list[dict] | None = None, args: dict | None = None, **plan) -> dict:
    out = go("build", tmp_path, args={"packages_file": "P", **(args or {})}, default=DONE, replies=[packages(*(rows or [pkg("a")]), **plan), *replies, CUT, CLEAN, GREEN])
    assert out["error"] is None, out["error"]
    return out


def checks(**more) -> dict:
    return {"label": "^run all checks", "value": {**GREEN["value"], **more}}


# ---------- build ----------
@pytest.mark.parametrize("replies,says", [
    ([cut(files=0, lines=0, count=0, parts=[])], "found no change to read"),
    ([{"label": CUT["label"], "value": {"error": "ValueError: git diff failed: no answer within 180 seconds"}}], "git diff failed"),
    ([cut(not_read=["web/x.ts (changed, but no package owns it)"])], "not reviewed: web/x.ts"),
    ([cut(later=["src/rest"])], "not reviewed: src/rest"),
    ([FOUND, {"label": "^check the findings", "value": {"verdicts": [{"id": "F1", "holds": "unsure", "why": "w"}]}}], "not settled: src/a/x.ts:3 refund is paid twice"),
    ([FOUND, HOLDS, {"label": "^fix a", "value": BLOCKED}], "blocked, the ledger has no idempotency key (to correct: [critical] src/a/x.ts:3 refund is paid twice)"),
    ([FOUND, HOLDS, {"label": "^fix a", "value": None}], "package a: nobody answered (to correct: [critical]"),
    ([FOUND, HOLDS, {"label": "^fix a", "value": {**DONE, "checks": [{"command": "npm test", "passed": False}]}}], "a check still fails"),
    ([checks(not_checked=["the e2e suite: no database here"])], "not checked: the e2e suite"),
    ([checks(**{"pass": False})], "did not pass, and nobody said why"),
    ([checks(ran=[])], "name no command that ran"),
    ([{"label": "^a$", "value": BLOCKED}], "package a: blocked, the ledger has no idempotency key"),
])
def test_what_is_not_shown_to_work_is_named(replies, says, tmp_path):
    r = build(tmp_path, *replies)["result"]
    assert r["incomplete"] is True and any(says in p for p in r["open_points"]), r["open_points"]
    assert r["next"], "an incomplete result says how to go on"


def test_a_complete_build_leaves_nothing_open(tmp_path):
    r = build(tmp_path, FOUND, HOLDS)["result"]
    assert (r["incomplete"], r["open_points"], r["next"], r["lost"]) == (False, [], None, [])


def test_failures_count_although_the_answer_says_pass(tmp_path):
    out = build(tmp_path, checks(failures=[{"package": "a", "command": "npm test", "output": "3 failed"}]))
    assert labels(out)[-2:] == ["fix a", "run the failed checks again"] and out["result"]["incomplete"] is False


def test_what_the_first_check_could_not_check_is_asked_again(tmp_path):
    first = checks(**{"pass": False, "failures": [{"command": "npm test", "output": "1 failed"}], "not_checked": ["e2e: the build is broken"]})
    again = call(build(tmp_path, first), "run the failed checks again")
    assert "e2e: the build is broken" in again["prompt"]
    r = build(tmp_path, first, {"label": "^run the failed", "value": None})["result"]
    assert r["incomplete"] and {"not checked: e2e: the build is broken", "not checked: the fixes: the second run gave no answer"} <= set(r["open_points"])


def test_the_final_check_looks_at_every_corrected_point(tmp_path):
    out = build(tmp_path, FOUND, HOLDS)
    assert "[critical] src/a/x.ts:3 refund is paid twice" in call(out, "run all checks")["prompt"]
    # what a worker left open goes to the next worker of the package, and is settled only when that one is done
    red = checks(**{"pass": False, "failures": [{"package": "a", "command": "npm test", "output": "1 failed"}]})
    out = build(tmp_path, FOUND, HOLDS, {"label": "^fix a", "times": 1, "value": BLOCKED}, red)
    fixes = [c for c in out["calls"] if c["label"] == "fix a"]
    assert "idempotency key" in fixes[1]["prompt"] and out["result"]["incomplete"] is False


def test_owners_of_the_same_files_are_never_corrected_at_the_same_time(tmp_path):
    rows = [{**pkg("a"), "apart": ["b"]}, {**pkg("b"), "apart": ["a"]}, {**pkg("c"), "apart": []}]
    red = checks(**{"pass": False, "failures": [{"package": p, "command": f"test {p}", "output": "1 failed"} for p in ("a", "b", "c", "")]})
    out = build(tmp_path, red, rows=rows, waves=[["a"], ["b"], ["c"]], at_once=3)
    fixes = [c["label"] for c in out["calls"] if c["label"].startswith("fix")]
    assert sorted(fixes) == ["fix a", "fix b", "fix c", "fix the joints"] and out["most"] == 2  # a with c, then b, then what belongs to nobody


def test_a_finding_goes_to_the_owner_of_a_pattern_or_an_absolute_path(tmp_path):
    rows = [{**pkg("a"), "owns": ["src/pay*"]}, {**pkg("b"), "owns": ["src"]}]
    found = {"label": "^review", "value": {"findings": [{**BUG, "file": "/w/src/payments.ts"}], "not_read": []}}
    assert "fix a" in labels(build(tmp_path, found, HOLDS, rows=rows, waves=[["a"], ["b"]]))


def test_a_package_that_was_begun_is_gone_on_with(tmp_path):
    fresh = call(build(tmp_path, args={"run": "/r"}), "a")["prompt"]
    begun = call(build(tmp_path, rows=[{**pkg("a"), "begun": True}], args={"run": "/r"}), "a")["prompt"]
    assert "An earlier run began it" in begun and "since commit abc" in begun and "earlier run" not in fresh


def test_next_does_not_send_a_built_plan_through_everything_again(tmp_path):
    assert 'run "/r"' in build(tmp_path, {"label": "^a$", "value": BLOCKED})["result"]["next"]
    assert 'run "/r"' in build(tmp_path, cut(later=["src/rest"]))["result"]["next"]
    assert "Settle the open_points" in build(tmp_path, checks(not_checked=["e2e"]))["result"]["next"]


# ---------- review ----------
def review(tmp_path, *replies: dict, **args) -> dict:
    out = go("review", tmp_path, args=args, replies=[*replies, CUT, CLEAN])
    assert out["error"] is None, out["error"]
    return out


def test_two_bugs_on_one_line_are_two_findings(tmp_path):
    two = [{**BUG, "title": "tenant filter is missing"}, {**BUG, "severity": "high", "title": "division by zero"}, {**BUG, "severity": "high", "title": "Tenant filter is missing!"}]
    out = review(tmp_path, {"label": "^review", "value": {"findings": two, "not_read": []}}, {"label": "^check the findings", "value": {"verdicts": []}})
    assert [f["title"] for f in out["result"]["unsure"]] == ["tenant filter is missing", "division by zero"]


def test_a_part_that_was_not_handed_on_is_never_a_pass(tmp_path):
    r = review(tmp_path, cut(count=2))["result"]
    assert r["verdict"] == "incomplete" and "1 of 2 parts" in r["lost"][0] and "/r" in r["next"]


def test_confirmed_findings_do_not_hide_what_was_not_read(tmp_path):
    r = review(tmp_path, FOUND, HOLDS, cut(later=["src/rest"]))["result"]
    assert r["verdict"] == "changes needed" and r["incomplete"] is True and r["not_read"] == ["src/rest (did not fit this run)"] and "/r" in r["next"]


def test_each_reader_leaves_its_answer_for_a_later_run(tmp_path):
    assert "/r/review/part-01.json" in call(review(tmp_path), "review 01")["prompt"]


def test_files_of_the_change_that_no_package_owns_are_handed_on(tmp_path):
    asked = call(review(tmp_path, packages="P.json", also=["src/server.js", "docs/api.md"]), "cut the diff")["prompt"]
    assert '--packages "P.json" --also "src/server.js" "docs/api.md"' in asked
    assert "--also" not in call(review(tmp_path, packages="P.json", also=[]), "cut the diff")["prompt"]


def test_what_an_earlier_run_found_is_judged_again(tmp_path):
    before = cut(parts=[], count=0, read_before=2, earlier=2, earlier_file="/r/review/earlier.json")
    judged = {"label": "^check the findings", "value": {"verdicts": [{"id": "E1", "holds": "yes", "why": "w", "severity": "high", **{k: BUG[k] for k in ("file", "line", "title", "failure", "fix")}}]}}
    r = review(tmp_path, before, judged)["result"]
    assert [f["title"] for f in r["confirmed"]] == ["refund is paid twice"] and r["verdict"] == "changes needed"
    assert [f["id"] for f in r["unsure"]] == ["E2"] and r["incomplete"] is True  # no verdict is no clearance
    done = review(tmp_path, cut(parts=[], count=0, read_before=2))
    assert done["result"]["verdict"] == "pass" and labels(done) == ["cut the diff"]
    assert review(tmp_path, cut(parts=[], count=0, files=0))["result"]["verdict"] == "nothing to review"


# ---------- audit ----------
MERGED = {"path": "/r/findings.jsonl", "reported": 3, "after_merge": 2, "unread": 0, "unfinished": [], "whole": True, "bad_lines": 0}


def audit(tmp_path, tree: dict | None = None, merged: dict | None = None, read: dict | None = None) -> dict:
    replies = [{"label": "^cut the code", "value": {**TREE, **(tree or {})}}, {"label": "^read 0", "value": {"findings": 1, "summary": "s", **(read or {})}},
               {"label": "^merge", "value": {**MERGED, **(merged or {})}}, *SMALL["audit"]["replies"]]
    out = go("audit", tmp_path, args={"run": "/r"}, replies=replies)
    assert out["error"] is None, out["error"]
    return out


@pytest.mark.parametrize("given,says", [
    ({"merged": {"unread": 1}}, "1 pieces whose reader left no file"),
    ({"merged": {"unfinished": ["0002"]}}, "piece 0002, whose reader did not finish"),
    ({"merged": {"whole": False}}, "the repository as a whole"),
    ({"read": {"not_read": 3}}, "6 files that a reader did not open"),
    ({"merged": {"error": "ValueError: x"}}, "the findings are not merged: ValueError: x"),
])
def test_what_an_audit_did_not_read_is_named(given, says, tmp_path):
    out = audit(tmp_path, **given)
    r = out["result"]
    assert r["incomplete"] is True and any(says in p for p in r["open_points"]), r["open_points"]
    assert '"/r"' in r["next"] and ("error" in given.get("merged", {}) or says in call(out, "check and rank")["prompt"])


def test_a_piece_that_was_not_handed_on_leaves_the_audit_incomplete(tmp_path):
    r = audit(tmp_path, tree={"now": TREE["now"][:1]}, merged={"unread": 1})["result"]
    assert r["incomplete"] and "1 of 2 pieces" in r["lost"][0] and (r["read"], r["pieces"]) == (1, 2)


def test_the_whole_is_read_until_a_reader_finished_it(tmp_path):
    assert "read the whole" in labels(audit(tmp_path, tree={"finished": 2, "now": [], "count": 0, "whole": False}))
    assert "read the whole" not in labels(audit(tmp_path, tree={"finished": 2, "now": [], "count": 0, "whole": True}))


def test_lines_that_are_no_json_reach_the_last_reader(tmp_path):
    out = audit(tmp_path, merged={"bad_lines": 2, "bad_file": "/r/unreadable.txt"})
    assert "/r/unreadable.txt" in call(out, "check and rank")["prompt"] and out["result"]["incomplete"] is False


# ---------- migrate ----------
def test_a_plan_that_no_script_has_checked_is_not_complete(tmp_path):
    s = SMALL["migrate"]
    for reply, says in ((None, "no script has checked"), ({"error": "ValueError: two packages are called a"}, "two packages are called a")):
        lost = {"label": "^check the (packages|corrected)", "value": reply}
        r = go("migrate", tmp_path, **{**s, "replies": [lost, {"label": "^correct", "value": {"packages_file": "/r/PACKAGES.json", "summary": "s"}}, *s["replies"]]})["result"]
        assert r["incomplete"] is True and any(says in p for p in r["open_points"]), r["open_points"]
