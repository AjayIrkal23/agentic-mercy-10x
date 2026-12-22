"""The workflow `spec`: who learns what, what counts as an answer, when it ends, and that nothing open is hidden. Runs in the stand-in of
test_workflows.py, where the general cases (lost agents, usage limit) are."""
from __future__ import annotations

import pytest
from test_workflows import GOLDFISH, NODE, call, go, labels

pytestmark = pytest.mark.skipif(NODE is None, reason="node not on PATH")

NEW = {"run": "/r", "root": "/w", "document": "", "file": "/w/plan-2026-12-22-<slug>.md", "stage": "start", "rounds": 0}
QUESTION = {"question": "Who may export?", "default": "the desk", "otherwise": "a role check"}


def state(**more) -> dict:
    return {"label": "^open the run folder", "value": {**NEW, "count": len(more.get("contested", [])) + len(more.get("open", [])), **more}}


CUT = {"label": "^cut the packages", "value": {"packages_file": "/r/PACKAGES.json", "open": [], "slices": 5}}


def wrote(slices: int = 1, **more) -> dict:
    return {"label": "^write the document", "value": {"stage": "document", "document": "/w/plan.md", "open": [], "slices": slices, "summary": "s", **more}}


def finds(label: str, severity: str = "major", problem: str = "no limit is named", **more) -> dict:
    return {"label": label, "value": {"read": True, "findings": [{"severity": severity, "where": "Design", "problem": problem}], **more}}


def answers(label: str, *given: tuple[str, str], open_: list | None = None) -> dict:
    rows = [{"id": i, "answer": a, "why": "src/a.ts limit()", "point": "p"} for i, a in given]
    return {"label": label, "value": {"answers": rows, "open": open_ or [], "slices": 1}}


def spec(tmp_path, *replies: dict, args: dict | None = None, **more) -> dict:
    out = go("spec", tmp_path, args=args or {"task": "Export the guest list", "notes": "SECRET TALK"}, default={"read": True, "findings": []}, replies=list(replies), **more)
    assert out["error"] is None, out["error"]
    return out


def readers(out: dict, n: int) -> list[dict]:
    return [c for c in out["calls"] if c["label"].split(", ")[0].endswith(f" {n}") and c["phase"] == "Read" and not c["label"].startswith("answer")]


# ---------- who learns what ----------
def test_a_clean_document_is_read_twice_by_fresh_readers_who_know_nothing(tmp_path):
    out = spec(tmp_path, state(), wrote())
    assert len(out["calls"]) == 2 + 8 + 8 and out["most"] == 8
    r = out["result"]
    assert (r["clean"], r["rounds"], r["document"], r["incomplete"], r["open_points"]) == (True, 2, "/w/plan.md", False, [])
    for c in readers(out, 1):
        assert "/w/plan.md" in c["prompt"] and "SECRET TALK" not in c["prompt"] and "/r/" not in c["prompt"]  # neither the talk nor the notes of the author
    assert {c["agentType"] for c in readers(out, 1)} == GOLDFISH | {"Explore"}
    assert [c["label"] for c in readers(out, 1) if "Export the guest list" in c["prompt"]] == ["requests 1"]  # one reader compares with his words
    written = call(out, "write the document")
    assert written["agentType"] == "planning-director" and "SECRET TALK" in written["prompt"] and "/r/elephant.md" in written["prompt"]


def test_an_existing_document_is_tested_without_being_written(tmp_path):
    report = {"label": "^cut the packages", "value": {"packages_file": "", "open": [QUESTION], "slices": 2}}
    out = spec(tmp_path, state(document="/w/PLAN.md", stage="document"), report, args={"document": "PLAN.md"})
    assert '--document "PLAN.md"' in call(out, "open the run folder")["prompt"]
    assert "write the document" not in labels(out) and len(readers(out, 1)) == 7 and out["result"]["clean"]  # without his words nobody can compare with them
    assert out["result"]["decisions"] == [QUESTION] and out["result"]["slices"] == 2  # nobody had read out its decisions, so the last step did
    assert "document" in go("spec", tmp_path, args={})["result"]["error"]


def test_an_open_direction_is_compared_first(tmp_path):
    out = spec(tmp_path, state(), {"label": "^write the document", "value": {"stage": "idea", "document": "", "open": [], "slices": 0, "summary": ""}},
               finds("^design on the idea", problem="the second way loses data"), {"label": "^choose", "value": wrote()["value"]})
    ideas = [c for c in out["calls"] if c["phase"] == "Idea"]
    assert len(ideas) == 6 and all("Mode: BRAINSTORM" in c["prompt"] and "/r/brief.md" in c["prompt"] for c in ideas)
    assert "the second way loses data" in call(out, "choose and write")["prompt"] and out["result"]["clean"]


# ---------- what counts as an answer ----------
def test_a_finding_is_corrected_and_read_again(tmp_path):
    out = spec(tmp_path, state(), wrote(), finds("^design 1$"), answers("^answer round 1", ("r1-design-1", "fixed")))
    r = out["result"]
    assert "no limit is named" in call(out, "answer round 1")["prompt"] and "/r/round-1.json" in call(out, "answer round 1")["prompt"]
    assert r["clean"] and r["rounds"] == 2 and r["answered"]["fixed"] == 1 and r["found"]["major"] == 1
    # corrected in round 2, so round 2 was not clean and a third one has to be
    out = spec(tmp_path, state(), wrote(), finds("^design 2$"), answers("^answer round 2", ("r2-design-1", "fixed")))
    assert out["result"]["clean"] and out["result"]["rounds"] == 3


def test_nits_are_answered_in_the_first_round_and_later_go_to_the_workers(tmp_path):
    """A real run found 42 small points, none of them serious, and nobody ever read them (2026-12-22)."""
    small = finds("^style", "nit", "the text for two people at once has no name")
    out = spec(tmp_path, state(), wrote(), small)
    r = out["result"]
    assert [x for x in labels(out) if x.startswith("answer")] == ["answer round 1"] and r["clean"] and r["rounds"] == 2  # nits alone never make a third round
    assert [p["problem"] for p in r["small_points"]] == ["the text for two people at once has no name"] and "small_points" in r["next"]
    out = spec(tmp_path, state(), wrote(slices=4), small, CUT)
    assert "has no name" in call(out, "cut the packages")["prompt"] and out["result"]["small_points"] == []  # they stand in the briefs now


def test_contested_evidence_that_fails_brings_the_point_back(tmp_path):
    verdict = {"label": "^codebase-details 2$", "value": {"read": True, "findings": [], "contested": [{"id": "r1-design-1", "holds": False, "why": "limit() is never called"}]}}
    out = spec(tmp_path, state(), wrote(), finds("^design 1$"), answers("^answer round 1", ("r1-design-1", "contested")), verdict, answers("^answer round 2", ("r1-design-1", "contested")),
               answers("^answer round 3", ("r1-design-1", "fixed")))
    seen = [c["label"] for c in readers(out, 2) if "src/a.ts limit()" in c["prompt"]]
    assert sorted(seen) == ["codebase-details 2", "design 2", "implementation-readiness 2", "zoom-out 2"]  # those who may look into the code
    assert "limit() is never called" in call(out, "answer round 2")["prompt"]
    assert "r1-design-1" in call(out, "answer round 3")["prompt"]  # contested a second time: that does not count
    assert out["result"]["clean"] and out["result"]["rounds"] == 4


def test_contested_evidence_that_holds_settles_the_point(tmp_path):
    verdict = {"label": "2$", "value": {"read": True, "findings": [], "contested": [{"id": "r1-design-1", "holds": True, "why": "it is there"}]}}
    out = spec(tmp_path, state(), wrote(), finds("^design 1$"), answers("^answer round 1", ("r1-design-1", "contested")), verdict)
    assert out["result"]["clean"] and out["result"]["rounds"] == 2 and out["result"]["answered"]["contested"] == 1


@pytest.mark.parametrize("reader,answer", [("comprehension", "contested"), ("design", "declined"), ("design", "owner"), ("design", None)])
def test_answers_that_do_not_count_are_asked_for_again(reader, answer, tmp_path):
    """Not understood is never contested, a serious point is never declined, a decision without a place on the list is hidden, and silence is no answer."""
    point = f"r1-{reader}-1"
    out = spec(tmp_path, state(), wrote(), finds(f"^{reader} 1$"), answers("^answer round 1", *([(point, answer)] if answer else [])), answers("^answer round 2", (point, "fixed")))
    assert point in call(out, "answer round 2")["prompt"] and "does not settle" in call(out, "answer round 2")["prompt"]
    assert out["result"]["clean"] and out["result"]["rounds"] == 3


def test_a_decision_for_the_owner_ends_up_in_the_result(tmp_path):
    out = spec(tmp_path, state(), wrote(), finds("^requests 1$", "blocker"), answers("^answer round 1", ("r1-requests-1", "owner"), open_=[QUESTION]))
    assert out["result"]["decisions"] == [QUESTION] and out["result"]["clean"] and "answers" in out["result"]["next"]
    out = spec(tmp_path, state(document="/w/plan.md", stage="document", rounds=2, open=[QUESTION]), {"label": "^work in", "value": {"answers": [], "open": [], "slices": 1}},
               args={"task": "t", "run": "/r", "answers": {"Who may export?": "only the manager"}})
    assert "only the manager" in call(out, "work in the decisions")["prompt"] and "only the manager" in call(out, "requests 3")["prompt"]
    assert out["result"]["decisions"] == [] and out["result"]["rounds"] == 3 and len(readers(out, 3)) == 8  # changed, so it is read once more


# ---------- when it ends ----------
def test_a_silent_reader_keeps_the_round_open_and_only_that_one_is_asked_again(tmp_path):
    out = spec(tmp_path, state(), wrote(), {"label": "^style", "error": "agent({schema}): subagent completed without calling StructuredOutput"})
    r = out["result"]
    assert not r["clean"] and r["incomplete"] and r["silent_readers"] == ["style"] and r["rounds"] == 4 and not r["paused"]
    assert [len(readers(out, n)) for n in (1, 2, 3, 4)] == [8, 8, 1, 1]
    blind = {"label": "^design 2$", "value": {"read": False, "findings": []}}  # could not open the standard: that is no review either
    out = spec(tmp_path, state(), wrote(), blind)
    assert out["result"]["clean"] and out["result"]["rounds"] == 3 and [c["label"] for c in readers(out, 3)] == ["design 3"]
    assert "design 2" in out["result"]["lost"][0]
    out = spec(tmp_path, state(), wrote(), {**blind, "label": " 1$"})  # nobody could open the document
    assert out["result"]["incomplete"] and out["result"]["rounds"] == 1 and len(out["result"]["silent_readers"]) == 8


def test_a_state_that_arrives_incomplete_starts_nothing(tmp_path):
    """The agent that hands the state on can lose a row: then a contested point would count as settled."""
    held = [{"id": "r1-design-1", "point": "p", "evidence": "e", "settled": False}]
    out = spec(tmp_path, state(document="/w/plan.md", stage="document", rounds=1, contested=held, count=2))
    assert "completely" in out["result"]["error"] and out["result"]["incomplete"] and out["result"]["run"] == "/r" and len(out["calls"]) == 1


@pytest.mark.parametrize("given,rounds", [(None, 4), (2, 2), (1, 2), (99, 5)])
def test_it_stops_at_the_limit_and_names_what_is_open(given, rounds, tmp_path):
    out = spec(tmp_path, state(), wrote(), finds("^design"), *[answers(f"^answer round {n}", (f"r{n}-design-1", "fixed")) for n in range(1, 6)],
               args={"task": "t", **({"rounds": given} if given else {})})
    r = out["result"]
    assert (r["rounds"], r["clean"], r["incomplete"]) == (rounds, False, True)
    assert [(p["reader"], p["problem"]) for p in r["open_points"]] == [("design", "no limit is named")] and "no reader has seen" in r["open_points"][0]["state"]
    out = spec(tmp_path, state(), wrote(), finds("^design"), *[answers(f"^answer round {n}", (f"r{n}-design-1", "contested")) for n in range(1, 6)], args={"task": "t", "rounds": 2})
    assert len(out["result"]["open_points"]) == 2 and all("checked the evidence" in p["state"] for p in out["result"]["open_points"])


def test_the_same_folder_goes_on_after_a_limit(tmp_path):
    first = spec(tmp_path, state(), wrote(), finds("^design 1$"), answers("^answer round 1", ("r1-design-1", "contested")), dead_from=12)
    assert first["result"]["paused"] and first["result"]["incomplete"] and first["result"]["next"] is None and first["result"]["run"] == "/r"
    left = state(document="/w/plan.md", stage="document", rounds=1, contested=[{"id": "r1-design-1", "point": "p", "evidence": "src/a.ts limit()", "settled": False}])
    holds = {"label": "^design 2$", "value": {"read": True, "findings": [], "contested": [{"id": "r1-design-1", "holds": True, "why": "yes"}]}}
    out = spec(tmp_path, left, holds, args={"task": "Export the guest list", "run": "/r"})
    assert labels(out)[0] == "open the run folder" and "write the document" not in labels(out) and not readers(out, 1)
    assert "src/a.ts limit()" in call(out, "design 2")["prompt"] and out["result"]["clean"] and out["result"]["rounds"] == 2
    begun = spec(tmp_path, state(begun=True), wrote())
    assert "interrupted" in call(begun, "write the document")["prompt"]


def test_without_the_plugin_the_same_readers_run_with_our_words(tmp_path):
    out = spec(tmp_path, state(), wrote(), missing="^egm:")
    r = out["result"]
    assert r["clean"] and r["lost"] == [] and not r["paused"] and "missing" in r["readers"]
    ours = [c for c in readers(out, 2)]
    assert len(ours) == 8 and {c["agentType"] for c in ours} == {"Explore"}  # known after round 1, so nobody asks for the plugin again
    assert len({c["prompt"] for c in ours}) == 8 and "egm" not in " ".join(c["prompt"] for c in ours)
    one = spec(tmp_path, state(), wrote(), missing="^egm:egm-style$")
    assert [c["agentType"] for c in readers(one, 2) if c["label"].startswith("style")] == ["Explore"] and "1 readers" in one["result"]["readers"]


# ---------- packages for `build` ----------
def test_two_slices_already_become_packages_for_build(tmp_path):
    """Otherwise the comparison at the end would hang on the memory of the main session: both real runs had fewer than four independent slices."""
    out = spec(tmp_path, state(), wrote(slices=2), CUT)
    assert labels(out)[-1] == "cut the packages" and out["result"]["packages_file"] == "/r/PACKAGES.json"
    assert "/r/PACKAGES.json" in out["result"]["next"] and "/w/plan.md" in out["result"]["next"]
    out = spec(tmp_path, state(), wrote(slices=1), CUT)
    assert "cut the packages" not in labels(out) and out["result"]["packages_file"] is None and not out["result"]["incomplete"]
    lost = spec(tmp_path, state(), wrote(slices=4), {**CUT, "value": None})["result"]
    assert lost["incomplete"] and lost["packages_file"] is None and "again" in lost["next"]


@pytest.mark.parametrize("behind,changed", [(False, False), (True, False), (False, True)])
def test_packages_that_exist_stay_in_line_with_the_plan(behind, changed, tmp_path):
    """What `migrate` or an earlier run left. Interrupted between plan and packages, the next run has to notice."""
    fix = [finds("^design 3$"), answers("^answer round 3", ("r3-design-1", "fixed"))] if changed else []
    out = spec(tmp_path, state(document="/m/PLAN.md", stage="document", rounds=2, slices=5, packages="/m/PACKAGES.json", behind=behind), *fix, CUT)
    assert ("cut the packages" in labels(out)) is (behind or changed)
    assert out["result"]["packages_file"] == ("/r/PACKAGES.json" if behind or changed else "/m/PACKAGES.json")
