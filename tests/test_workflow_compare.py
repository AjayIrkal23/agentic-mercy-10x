"""`build` compares the finished code with the specification: who looks, who corrects what, and that an open difference is never hidden.
Runs in the stand-in of test_workflows.py."""
from __future__ import annotations

import pytest
from test_workflow_proof import BLOCKED, build, checks
from test_workflows import CLEAN, CUT, DONE, GREEN, NODE, call, go, labels, packages, pkg

pytestmark = pytest.mark.skipif(NODE is None, reason="node not on PATH")

SPEC = "/w/plan.md"
ROWS = [pkg("a"), pkg("b")]


def compares(*gaps: dict, **more) -> dict:
    return {"label": "^compare with", "value": {"gaps": list(gaps), "not_compared": [], **more}}


def gap(file: str, kind: str = "missing", point: str = "GET /report answers 400 for a wrong day; the code has no such route") -> dict:
    return {"kind": kind, "where": "Endpoints", "file": file, "point": point}


def with_spec(tmp_path, *replies: dict, **more) -> dict:
    return build(tmp_path, *replies, rows=ROWS, spec=SPEC, **more)


def test_a_fresh_reader_compares_before_the_review(tmp_path):
    out = with_spec(tmp_path, compares(), args={"notes": "SECRET TALK"})
    assert labels(out)[1:5] == ["a", "b", "compare with the specification", "workflow:review"]
    reader = call(out, "compare with the specification")
    assert SPEC in reader["prompt"] and "SECRET TALK" not in reader["prompt"] and "/r/a.md" not in reader["prompt"] and reader["agentType"] == "audit-specialist"
    assert SPEC in call(out, "a")["prompt"] and SPEC in call(out, "run all checks")["prompt"]  # the workers and the last check know it too
    assert out["result"]["incomplete"] is False and out["result"]["compared"]["found_and_settled"] == []


def test_his_own_open_changes_are_no_deviation(tmp_path):
    """He had renamed a menu entry and not committed it. The comparison called that a difference, and the worker renamed it back."""
    out = go("build", tmp_path, args={"packages_file": "P"}, default=DONE, replies=[packages(*ROWS, spec=SPEC, his=["src/a/menu.tsx"]), compares(gap("src/a/x.ts")), CUT, CLEAN, GREEN])
    for label in ("a", "compare with the specification", "fix a", "review 01", "run all checks"):
        said = call(out, label)["prompt"]
        assert "had uncommitted changes in src/a/menu.tsx" in said and "never undo one" in said and "git show 5tate:<file>" in said and "/r/before.txt" in said, label  # of many files only the first are named
    assert "uncommitted" not in call(with_spec(tmp_path, compares()), "a")["prompt"]


def test_without_a_specification_nothing_is_compared_and_the_result_says_so(tmp_path):
    out = build(tmp_path, rows=ROWS)
    assert "compare with the specification" not in labels(out) and "no specification" in out["result"]["compared"] and out["result"]["incomplete"] is False


def test_what_is_missing_goes_to_the_owner_of_the_file_or_is_built_at_the_joints(tmp_path):
    out = with_spec(tmp_path, compares(gap("src/a/list.ts", "simpler"), gap("src/server.ts")), {"label": "^fix the joints", "value": {**DONE, "files": ["src/server.ts"]}})
    fixes = [c["label"] for c in out["calls"] if c["label"].startswith("fix")]
    assert sorted(fixes) == ["fix a", "fix the joints"] and '--also "src/server.ts"' in call(out, "cut the diff")["prompt"]  # no package owns it, and it is reviewed
    joints = call(out, "fix the joints")["prompt"]
    assert "GET /report" in joints and "owned_paths" not in joints and "never settled in the document" in joints  # it belongs to nobody, so nobody forbids it
    assert "[missing] Endpoints" in call(out, "run all checks")["prompt"]  # somebody else looks whether it is there now
    assert out["result"]["incomplete"] is False and len(out["result"]["compared"]["found_and_settled"]) == 2


def test_the_result_says_what_became_of_each_point(tmp_path):
    """A real lead read a bare list of differences as still missing and told the owner so; and a long result reaches it cut off at the end."""
    done = with_spec(tmp_path, compares(gap("src/a/x.ts")))["result"]
    assert list(done)[:4] == ["summary", "incomplete", "open_points", "next"] and "Nothing is open" in done["summary"] and len(done["compared"]["found_and_settled"]) == 1
    stuck = with_spec(tmp_path, compares(gap("src/a/x.ts")), {"label": "^fix a", "value": BLOCKED})["result"]
    assert "found_and_settled" not in stuck["compared"] and "Still open: 1" in stuck["summary"]
    blind = with_spec(tmp_path, compares(gap("src/a/x.ts")), {"label": "^run ", "value": None})["result"]
    assert "found_and_settled" not in blind["compared"] and len(blind["compared"]["given_to_workers_and_never_checked"]) == 1


def test_nothing_is_called_settled_while_the_last_check_still_fails(tmp_path):
    """The final check words a point its own way, so its answer cannot be matched with the point by its text."""
    red = {"pass": False, "ran": ["x"], "not_checked": [], "failures": [{"package": "a", "command": "the report still answers 404", "output": "404"}]}
    r = with_spec(tmp_path, compares(gap("src/a/x.ts")), checks(**red), {"label": "^run the failed", "value": red})["result"]
    assert r["open_points"] == ["fails: the report still answers 404 (package a)"] and "found_and_settled" not in r["compared"]


def test_the_summary_does_not_count_what_nobody_looked_for(tmp_path):
    unread = with_spec(tmp_path, {"label": "^compare with", "value": None})["result"]
    assert "0 differences" not in unread["summary"] and "Nothing is open" not in unread["summary"]
    assert "difference" not in build(tmp_path, rows=ROWS)["result"]["summary"]  # there was no specification


def test_one_author_corrects_the_document_where_the_code_is_right(tmp_path):
    right = [{"label": f"^fix {i}$", "value": {**DONE, "document": f"Endpoints: answer {i} is a list"}} for i in ("a", "b")]
    out = with_spec(tmp_path, compares(gap("src/a/x.ts", "different"), gap("src/b/y.ts", "undescribed")), *right)
    author = call(out, "correct the specification")
    assert "answer a is a list" in author["prompt"] and "answer b is a list" in author["prompt"] and labels(out).count("correct the specification") == 1
    assert len(out["result"]["compared"]["corrected_in_the_document"]) == 2 and out["result"]["incomplete"] is False


@pytest.mark.parametrize("replies,says", [
    ([{"label": "^compare with", "value": None}], "nobody compared the code"),
    ([compares(not_compared=["Release: needs the server"])], "not compared with the specification: Release"),
    ([compares(gap("src/a/x.ts")), {"label": "^fix a", "value": BLOCKED}], "(to correct: [missing] Endpoints"),
    ([compares(gap("src/a/x.ts")), {"label": "^fix a", "value": {**DONE, "document": "d"}}, {"label": "^correct the", "value": BLOCKED}], "the specification is not corrected"),
    ([compares(gap("src/a/x.ts")), checks(**{"pass": False, "failures": [{"package": "a", "command": "[missing] Endpoints", "output": "still no route"}]}),
      {"label": "^run the failed", "value": {"pass": False, "ran": ["x"], "not_checked": [], "failures": [{"package": "a", "command": "[missing] Endpoints", "output": "still no route"}]}}],
     "fails: [missing] Endpoints"),
])
def test_an_open_difference_is_never_complete(replies, says, tmp_path):
    r = with_spec(tmp_path, *replies)["result"]
    assert r["incomplete"] is True and any(says in p for p in r["open_points"]), r["open_points"]
