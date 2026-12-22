"""The ordinary way through `build`: who builds, who tries again, who corrects. Runs in the stand-in of test_workflows.py.
What must not be called complete is in test_workflow_proof.py, the comparison with the specification in test_workflow_compare.py."""
from __future__ import annotations

import pytest
from test_workflows import CLEAN, CUT, DONE, FAILS, GREEN, NODE, SMALL, call, go, labels, packages, pkg

pytestmark = pytest.mark.skipif(NODE is None, reason="node not on PATH")


def test_build_uses_one_worker_per_package_and_one_review_and_check(tmp_path):
    out = go("build", tmp_path, **SMALL["build"])
    assert labels(out) == ["read the packages", "a", "b", "workflow:review", "cut the diff", "review 01", "run all checks"]
    assert call(out, "a")["model"] is None  # the hook decides
    assert "/w/P.json" in call(out, "a")["prompt"] and "/r/a.md" in call(out, "a")["prompt"]


def test_the_script_checks_the_callers_waves_and_limit_and_the_answer_is_followed(tmp_path):
    rows = [pkg(f"p{i}") for i in range(5)]
    out = go("build", tmp_path, args={"packages_file": "P", "waves": [["p0", "p1", "p2"], ["p3", "p4"]], "max_parallel": 12}, default=DONE,
             replies=[packages(*rows, waves=[["p0", "p1"], ["p2"], ["p3", "p4"]], at_once=2, notes=["free memory allows 2 builders at once, not 12"]), CUT, CLEAN, GREEN])
    assert '--waves "p0,p1,p2" "p3,p4" --at-once 12' in call(out, "read the packages")["prompt"]
    assert out["most"] == 2 and out["result"]["incomplete"] is False and "free memory allows 2 builders at once, not 12" in out["logs"]


def test_a_failed_package_gets_one_stronger_try_with_the_output(tmp_path):
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a", agent="backend-implementor-specialist")), {"label": "^a$", "value": FAILS}, CUT, CLEAN, GREEN])
    second = call(out, "a second try")
    assert second["model"] == "opus" and second["agentType"] == "backend-implementor-specialist" and "expected 2, got 3" in second["prompt"]
    assert out["result"]["packages"][0]["status"] == "done"
    out = go("build", tmp_path, args={"packages_file": "P"}, default=FAILS, replies=[packages(pkg("a")), CUT, CLEAN, GREEN])
    assert out["result"]["packages"][0]["status"] == "partly" and out["result"]["incomplete"] and labels(out).count("a second try") == 1
    assert out["result"]["summary"].startswith("0 of 1 packages are built, 1 only partly.")


def test_a_blocked_package_is_not_retried_and_holds_back_what_needs_it(tmp_path):
    rows = [pkg("a"), pkg("b", "a"), pkg("c")]
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE,
             replies=[packages(*rows, waves=[["a", "c"], ["b"]]), {"label": "^a$", "value": {"status": "blocked", "summary": "needs a key", "checks": []}}, CUT, CLEAN, GREEN])
    assert {p["id"]: p["status"] for p in out["result"]["packages"]} == {"a": "blocked", "b": "waits for a", "c": "done"}
    assert "a second try" not in labels(out) and "b" not in labels(out) and "/r" in out["result"]["next"]


def test_a_second_run_builds_only_what_is_left(tmp_path):
    out = go("build", tmp_path, args={"packages_file": "P", "run": "/r"}, default=DONE, replies=[packages(pkg("a", done=True), pkg("b", "a"), waves=[["a"], ["b"]]), CUT, CLEAN, GREEN])
    assert "a" not in labels(out) and "b" in labels(out) and out["result"]["incomplete"] is False


def test_review_findings_go_to_the_owner_of_the_file(tmp_path):
    found = {"label": "^review", "value": {"findings": [
        {"severity": "high", "file": "src/a/x.ts", "line": 3, "title": "t", "failure": "n = 0", "fix": "check"}, {"severity": "medium", "file": "other.ts", "title": "u", "failure": "f", "fix": "g"}], "not_read": []}}
    holds = {"label": "^check the findings", "value": {"report": "/r/SANTA-REVIEW.md", "verdicts": [{"id": "F1", "holds": "yes", "why": "w"}, {"id": "F2", "holds": "yes", "why": "w"}]}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a", agent="frontend-implementor-specialist")), CUT, found, holds, GREEN])
    assert call(out, "fix a")["agentType"] == "frontend-implementor-specialist" and "n = 0" in call(out, "fix a")["prompt"]
    assert call(out, "fix the joints")["agentType"] == "implementation-engineer" and "other.ts" in call(out, "fix the joints")["prompt"]


def test_small_findings_are_not_corrected_and_not_lost(tmp_path):
    found = {"label": "^review", "value": {"findings": [{"severity": "low", "file": "src/a/x.ts", "title": "a name nobody uses", "failure": "f", "fix": "g"}], "not_read": []}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, found, GREEN])
    assert "fix a" not in labels(out) and out["result"]["incomplete"] is False
    assert any("a name nobody uses" in r and "not corrected" in r for r in out["result"]["remarks"])


def test_what_the_review_leaves_out_is_said(tmp_path):
    left_out = {**CUT, "value": {**CUT["value"], "skipped": ["web/logo.png", "notes.md (was changed before the build)", "graphify-out/ (written by a tool)"]}}
    r = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), left_out, CLEAN, GREEN])["result"]
    assert r["incomplete"] is False and [m for m in r["remarks"] if "reviewer" in m] == ["no reviewer read web/logo.png: a picture, data or generated"]


def judged(proof: str) -> list[dict]:
    """The review finds one fault, and its judge calls it older than the build, with this proof."""
    return [{"label": "^review 01", "value": {"findings": [{"severity": "critical", "file": "src/a/x.ts", "line": 3, "title": "open to everybody", "failure": "f", "fix": "x"}], "not_read": []}},
            {"label": "^check the findings", "value": {"report": "/r/S.md", "verdicts": [{"id": "F1", "holds": "yes", "why": "w", "older": True, "proof": proof}]}}]


def test_what_is_older_or_belongs_to_somebody_else_is_told_and_left_alone(tmp_path):
    """A worker once "corrected" a line older than the build, and the app no longer started without a new setting. And he works in the same repository in other sessions."""
    theirs = {**CUT, "value": {**CUT["value"], "others": ["lib/their.ts"]}}
    green = {"label": "^run ", "value": {"pass": True, "ran": ["npm test"], "failures": [], "not_checked": [], "older": ["test/shop.test.ts:9 skips Christmas"]}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), theirs, *judged("git show 5tate:src/a/x.ts has the line"), green])
    r, check = out["result"], call(out, "run all checks")["prompt"]
    assert r["incomplete"] is False and not [n for n in labels(out) if n.startswith("fix")]
    assert r["older_than_this_build_and_left_alone"] == ["[critical] src/a/x.ts:3 open to everybody", "test/shop.test.ts:9 skips Christmas"]
    assert r["changed_by_somebody_else_and_left_alone"] == ["lib/their.ts"]
    assert 'before --root "/w" --run "/r" --command' in check and '--without "lib/their.ts"' in check and "git show 5tate:" in call(out, "check the findings")["prompt"]
    work = call(out, "a")
    assert "Never touch, format, reset or stage their files" in work["prompt"] and "older or of somebody else" in work["schema"]["properties"]["checks"]["description"]
    proven_nothing = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, *judged(""), GREEN])
    assert "fix a" in labels(proven_nothing) and proven_nothing["result"]["older_than_this_build_and_left_alone"] == []


def test_without_the_state_before_nothing_counts_as_older(tmp_path):
    """Also when an agent calls something older all the same."""
    claims = {"label": "^run ", "value": {"pass": True, "ran": ["npm test"], "failures": [], "not_checked": [], "older": ["test/shop.test.ts:9 skips Christmas"]}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a"), state=""), CUT, *judged("the line looks old"), claims])
    assert "nothing counts as older" in call(out, "run all checks")["prompt"] and "call nothing older" in call(out, "check the findings")["prompt"]
    assert out["result"]["older_than_this_build_and_left_alone"] == [] and "fix a" in labels(out) and any("skips Christmas" in p for p in out["result"]["open_points"])


def test_a_last_check_that_says_no_is_never_complete(tmp_path):
    """It named only something older. The result then read as complete, although the one who looked had said that it does not pass."""
    no = {"label": "^run ", "value": {"pass": False, "ran": ["npm test"], "failures": [], "not_checked": [], "older": ["test/shop.test.ts:9 skips Christmas"]}}
    r = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, CLEAN, no])["result"]
    assert r["incomplete"] and ["did not pass" in p for p in r["open_points"]] == [True]


def test_an_older_fault_that_the_build_needs_repaired_is_named(tmp_path):
    red = {"label": "^run all checks", "value": {"pass": False, "failures": [{"package": "a", "command": "npm run build", "output": "red import", "needed": True}], "older": ["b.ts:1 old"]}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, CLEAN, red, GREEN])
    assert "fix a" in labels(out) and any("could not work without: npm run build" in m for m in out["result"]["remarks"])
    assert "- b.ts:1 old" in call(out, "run the failed checks again")["prompt"] and out["result"]["older_than_this_build_and_left_alone"] == ["b.ts:1 old"]


def test_a_file_that_a_worker_changed_outside_its_package_is_reviewed(tmp_path):
    out = go("build", tmp_path, args={"packages_file": "P"}, default={**DONE, "files": ["src/a/x.ts", "/w/web/index.ts (one more export)", ".claude/runs/b/a.md"]},
             replies=[packages(pkg("a")), CUT, CLEAN, GREEN])
    assert '--also "web/index.ts"\n' in call(out, "cut the diff")["prompt"]  # not the files of its own package, nor its report


def test_a_change_outside_the_packages_after_the_review_is_said(tmp_path):
    """A worker settled a finding by a setting for every endpoint, in a file of no package. It said so, and the result did not."""
    outside = {"label": "^fix a", "value": {**DONE, "files": ["server/src/app.ts"]}}
    r = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, *judged(""), outside, GREEN])["result"]
    assert [m for m in r["remarks"] if "after the review" in m] == ["changed after the review and in no package, so only the last check has seen it: server/src/app.ts"]


def test_failed_final_checks_are_fixed_once_and_run_again(tmp_path):
    red = {"label": "^run all checks", "value": {"pass": False, "failures": [{"package": "a", "command": "npm test", "output": "1 failed"}]}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, CLEAN, red, GREEN])
    assert labels(out)[-2:] == ["fix a", "run the failed checks again"] and call(out, "fix a")["model"] == "opus"
    assert 'pieces.py" screens --root "/w" --run "/r"' in call(out, "run all checks")["prompt"]  # no hook can do it here
    assert out["result"]["checks"]["pass"] is True
    still = {"label": "^run", "value": {"pass": False, "failures": [{"package": "a", "command": "npm test", "output": "1 failed"}]}}
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, CLEAN, still])
    assert out["result"]["incomplete"] and labels(out).count("run the failed checks again") == 1


def test_a_lost_last_check_says_one_thing_and_not_two(tmp_path):
    """`paused` said "start this workflow again" and `next` said that a new run would bring nothing."""
    dead = {"label": "^run all checks", "value": None}
    r = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(pkg("a")), CUT, CLEAN, dead])["result"]
    assert r["incomplete"] and "start this workflow again" in r["paused"] and r["next"] is None


def test_build_without_a_working_review_is_not_complete(tmp_path):
    out = go("build", tmp_path, **{**SMALL["build"], "workflow_error": "unknown workflow review"})
    assert out["error"] is None and out["result"]["incomplete"] and "review:" in out["result"]["lost"][0] and out["result"]["checks"]["pass"]
