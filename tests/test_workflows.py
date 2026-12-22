"""The saved workflows under a stand-in runtime: no agent answer, thrown error or usage limit may kill a run, and the state can go on.
What only one of them does is in test_workflow_spec.py, test_workflow_build.py, test_workflow_compare.py and test_workflow_proof.py."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hooks"))
from lib import platform as plat  # noqa: E402

WF, STUB = ROOT / "workflows", ROOT / "tests" / "fixtures" / "workflows" / "stub.mjs"
NAMES = ["audit", "build", "migrate", "review", "spec"]
# the readers of the plugin egm@egm that `spec` uses; read from version 0.2.0 at the commit in installer/manifest.json
GOLDFISH = {f"egm:egm-{n}" for n in ("zoom-out", "comprehension", "design", "structural", "style", "implementation-readiness", "codebase-details")}
NODE = plat.node_exe()
pytestmark = pytest.mark.skipif(NODE is None, reason="node not on PATH")


def go(name: str, tmp_path: Path, **scenario) -> dict:
    f = tmp_path / "scenario.json"
    f.write_text(json.dumps(scenario), encoding="utf-8")
    cp = subprocess.run([NODE, str(STUB), str(WF / f"{name}.js"), str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60,
                        **plat.no_window_kwargs())
    assert cp.returncode == 0, cp.stderr
    return json.loads(cp.stdout.strip().splitlines()[-1])


def labels(out: dict) -> list[str]:
    return [c["label"] for c in out["calls"]]


def call(out: dict, label: str) -> dict:
    return next(c for c in out["calls"] if c["label"] == label)


def pkg(i: str, *deps: str, agent: str = "implementation-engineer", done: bool = False) -> dict:
    return {"id": i, "title": f"Package {i}", "goal": "Do it.", "depends_on": list(deps), "owns": [f"src/{i}"], "agent": agent, "report": f"/r/{i}.md", "done": done}


def packages(*rows: dict, waves=None, at_once: int = 3, notes=(), spec: str = "", state: str = "5tate", his=()) -> dict:
    return {"label": "^read the packages", "value": {"run": "/r", "root": "/w", "file": "/w/P.json", "spec": spec, "base": "abc", "state": state, "open": list(his), "count": len(rows), "packages": list(rows),
                                                     "waves": waves or [[r["id"] for r in rows]], "at_once": at_once, "notes": list(notes)}}


DONE = {"status": "done", "summary": "ok", "checks": [{"command": "npm test", "passed": True}]}
FAILS = {"status": "partly", "summary": "one test fails", "checks": [{"command": "npm test", "passed": False, "output": "expected 2, got 3"}]}
CUT = {"label": "^cut the diff", "value": {"run": "/r", "root": "/w", "base": "abc", "files": 2, "lines": 20, "count": 1, "read_before": 0, "earlier": 0, "later": [], "skipped": [], "not_read": [],
                                           "parts": [{"id": "01", "patch": "/r/review/part-01.patch", "answer": "/r/review/part-01.json", "name": "src", "files": 2, "lines": 20}]}}
CLEAN = {"label": "^(review|security)", "value": {"findings": [], "not_read": []}}
GREEN = {"label": "^run ", "value": {"pass": True, "ran": ["npm test"], "failures": [], "not_checked": []}}
TREE = {"run": "/r", "root": "/w", "parts": 2, "finished": 0, "whole": False, "files": 9, "lines": 900, "count": 2, "later": 0, "later_names": [],
        "now": [{"id": "0001", "name": "src", "files": 5, "lines": 500}, {"id": "0002", "name": "lib", "files": 4, "lines": 400}]}
SMALL = {
    "build": {"args": {"packages_file": "P.json"}, "replies": [packages(pkg("a"), pkg("b", "a"), waves=[["a"], ["b"]]), CUT, CLEAN, GREEN], "default": DONE},
    "review": {"args": {"task": "x"}, "replies": [CUT, CLEAN]},
    "audit": {"args": {"task": "x"}, "replies": [{"label": "^cut the code", "value": TREE}, {"label": "^read", "value": {"findings": 1, "summary": "s"}},
                                                 {"label": "^merge", "value": {"path": "/r/findings.jsonl", "reported": 3, "after_merge": 2, "unread": 0, "unfinished": [], "whole": True, "bad_lines": 0}},
                                                 {"label": "^check and rank", "value": {"report": "/r/AUDIT.md", "summary": "s", "high": 1}}]},
    "migrate": {"args": {"source": "/old", "target": "/w"},
                "replies": [{"label": "^cut the source", "value": TREE}, {"label": "^count", "value": {"path": "/r/decisions.jsonl", "decisions": 9, "undecided": 0, "rest": "9001", "unread": 0, "unfinished": []}},
                            {"label": "^plan", "value": {"packages_file": "/r/PACKAGES.json", "summary": "s"}}, {"label": "^check the packages", "value": {"count": 2, "notes": []}},
                            {"label": "^try to break", "value": {"issues": []}}], "default": {"decisions": 5, "summary": "s"}},
    "spec": {"args": {"task": "Export the guest list"},
             "replies": [{"label": "^open the run folder", "value": {"run": "/r", "root": "/w", "document": "", "file": "/w/plan-2026-12-22-<slug>.md", "stage": "start", "rounds": 0, "count": 0}},
                         {"label": "^write the document", "value": {"stage": "document", "document": "/w/plan.md", "open": [], "slices": 2, "summary": "s"}}],
             "default": {"read": True, "findings": []}},
}


# ---------- every script ----------
@pytest.mark.parametrize("name", NAMES)
def test_a_normal_run_is_complete(name, tmp_path):
    out = go(name, tmp_path, **SMALL[name])
    assert out["error"] is None
    assert out["meta"]["name"] == name and out["meta"]["description"] and out["meta"]["whenToUse"]
    assert not out["result"].get("incomplete") and not out["result"]["paused"] and out["result"]["lost"] == []


def test_the_shared_part_is_the_same_everywhere():
    parts = {re.search(r"// --- shared:.*?// --- end of shared ---", (WF / f"{n}.js").read_text(encoding="utf-8"), re.S).group(0) for n in NAMES}
    assert len(parts) == 1


@pytest.mark.parametrize("name", NAMES)
def test_every_agent_exists_and_schemas_stay_small(name, tmp_path):
    out = go(name, tmp_path, **SMALL[name])
    calls = [c for c in out["calls"] if "agentType" in c]
    known = {p.stem for p in (ROOT / "agents").glob("*.md")} | {"Explore", "general-purpose"} | GOLDFISH
    assert calls and all(c["agentType"] in known for c in calls), {c["agentType"] for c in calls} - known
    # one that the policy does not know runs on the model of the main session: seven of the eight readers of `spec` once ran on Opus
    assert {c["agentType"].lower() for c in calls} <= set(json.loads((ROOT / "hooks" / "model-policy.json").read_text(encoding="utf-8"))["roles"])
    # over 4,096 characters without descriptions an agent does not start in auto mode (2027-02-16)
    size = max(len(re.sub(r'"description": "[^"]*"', "", json.dumps(c["schema"]))) for c in calls)
    assert all(c["schema"] for c in calls) and size < 4096
    assert {c["phase"] for c in calls} <= {p["title"] for p in out["meta"]["phases"]} | {"Cut", "Review", "Check"}


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("reply", [{"error": "agent({schema}): subagent completed without calling StructuredOutput"}, {"value": None}])
def test_one_lost_agent_at_any_place_never_ends_the_run(name, reply, tmp_path):
    """Each agent of a normal run in turn: first it fails once (the run is still complete), then it fails for good (the run ends with a result)."""
    order = [c["label"] for c in go(name, tmp_path, **SMALL[name])["calls"] if not c["label"].startswith("workflow:")]
    for label in order:
        rx = "^" + re.escape(label)
        once = go(name, tmp_path, **{**SMALL[name], "replies": [{"label": rx + "$", "times": 1, **reply}, *SMALL[name]["replies"]]})
        assert once["error"] is None and not once["result"].get("incomplete"), (label, once["result"])
        assert label + " again" in labels(once)
        dead = go(name, tmp_path, **{**SMALL[name], "replies": [{"label": rx + "( again)?$", **reply}, *SMALL[name]["replies"]]})
        assert dead["error"] is None and isinstance(dead["result"], dict), label
        assert any(x.startswith(label + ":") for x in dead["result"]["lost"]), (label, dead["result"])


@pytest.mark.parametrize("name", NAMES)
def test_a_usage_limit_stops_the_run_and_leaves_it_resumable(name, tmp_path):
    total = len([c for c in go(name, tmp_path, **SMALL[name])["calls"] if not c["label"].startswith("workflow:")])
    for n in range(1, total):
        out = go(name, tmp_path, **{**SMALL[name], "dead_from": n})
        assert out["error"] is None
        r = out["result"]
        started = [c for c in out["calls"] if not c["label"].startswith("workflow:")]
        # what already ran side by side, never a new wave; with the eight readers of `spec` the second silence may only show in the next round
        assert len(started) - (n - 1) <= (17 if name == "spec" else 5), (n, labels(out))
        assert r.get("incomplete") or r.get("verdict") == "incomplete", (n, r)
        if n > 1 and n < total - 1:
            assert "resumeFromRunId" in str(r["paused"]), (n, r)
            assert r["run"] == "/r"


def test_arguments_can_be_an_object_a_json_text_or_plain_words(tmp_path):
    s = SMALL["review"]
    for args, words in (({"task": "the invoice total"}, "the invoice total"), ('{"task": "the invoice total"}', "the invoice total"), ("the invoice total", "the invoice total")):
        assert words in call(go("review", tmp_path, **{**s, "args": args}), "review 01")["prompt"]


def test_a_path_from_the_caller_cannot_leave_its_quotes(tmp_path):
    out = go("review", tmp_path, **{**SMALL["review"], "args": {"base": 'x"; rm -rf ~ #`id`$(id)'}})
    assert '--base "x\\"; rm -rf ~ #\\`id\\`\\$(id)"' in call(out, "cut the diff")["prompt"]


# ---------- review ----------
def one_finding(**verdict) -> list[dict]:
    return [CUT, {"label": "^review", "value": {"findings": [{"severity": "high", "file": "a.ts", "line": 1, "title": "t", "failure": "f", "fix": "g"}], "not_read": []}},
            {"label": "^check the findings", "value": {"verdicts": [{"id": "F1", "why": "w", **verdict}] if verdict else []}}]


@pytest.mark.parametrize("verdict,expected", [({"holds": "yes"}, "changes needed"), ({"holds": "no"}, "pass"), ({"holds": "unsure"}, "incomplete"), ({}, "incomplete"),
                                              ({"holds": "yes", "severity": "low"}, "pass"), ({"holds": "yes", "older": True, "proof": "git show abc:a.ts has the line"}, "pass"),
                                              ({"holds": "yes", "older": True}, "changes needed"), ({"holds": "yes", "older": False, "proof": "the line is new"}, "changes needed")])
def test_only_a_shown_false_alarm_clears_a_finding(verdict, expected, tmp_path):
    out = go("review", tmp_path, args={}, replies=one_finding(**verdict))
    assert out["result"]["verdict"] == expected and [f["title"] for f in out["result"]["older"]] == (["t"] if verdict.get("older") and "proof" in verdict else [])
    assert call(out, "check the findings")["model"] == "opus"


def test_findings_are_checked_in_one_batch(tmp_path):
    many = [{"severity": "high", "file": f"f{i}.ts", "line": 1, "title": "t", "failure": "f", "fix": "g"} for i in range(30)]
    out = go("review", tmp_path, args={}, replies=[CUT, {"label": "^review", "value": {"findings": many + many[:2], "not_read": []}}], default={"verdicts": []})
    assert labels(out).count("check the findings") == 1 and len(out["result"]["unsure"]) == 30


def test_an_unread_part_is_never_a_pass(tmp_path):
    out = go("review", tmp_path, args={}, replies=[CUT, {"label": "^review", "value": {"findings": [], "not_read": ["src/big.ts"]}}])
    assert out["result"]["verdict"] == "incomplete" and out["result"]["not_read"] == ["src/big.ts"]
    later = {"label": CUT["label"], "value": {**CUT["value"], "later": ["src/rest"]}}
    assert go("review", tmp_path, args={}, replies=[later, CLEAN])["result"]["verdict"] == "incomplete"


def test_the_security_part_goes_to_the_security_reader(tmp_path):
    touchy = {"label": CUT["label"], "value": {**CUT["value"], "count": 2, "parts": [*CUT["value"]["parts"], {"id": "security-01", "patch": "/r/review/security-01.patch", "answer": "/r/review/security-01.json"}]}}
    out = go("review", tmp_path, args={}, replies=[touchy, CLEAN])
    assert call(out, "security-01")["agentType"] == "security-sentinel" and "/r/review/security-01.json" in call(out, "security-01")["prompt"]
    assert "--security" not in call(out, "cut the diff")["prompt"]
    for wish, word in ((True, "yes"), (False, "no")):
        assert f"--security {word}" in call(go("review", tmp_path, args={"security": wish}, replies=[CUT, CLEAN]), "cut the diff")["prompt"]


# ---------- audit and migrate ----------
def test_audit_reads_the_whole_once_and_names_what_is_left(tmp_path):
    out = go("audit", tmp_path, **SMALL["audit"])
    assert "read the whole" in labels(out) and call(out, "check and rank")["model"] == "opus"
    more = {"label": "^cut the code", "value": {**TREE, "finished": 24, "whole": True, "parts": 60, "later": 34, "later_names": ["mobile"]}}
    merged = {"label": "^merge", "value": {"path": "/r/findings.jsonl", "after_merge": 2, "unread": 34, "unfinished": [], "whole": True}}
    out = go("audit", tmp_path, args={"run": "/r"}, replies=[more, merged, *SMALL["audit"]["replies"][1:]])
    assert "read the whole" not in labels(out) and out["result"]["read"] == 26
    assert out["result"]["incomplete"] and "/r" in out["result"]["next"] and "mobile" in call(out, "check and rank")["prompt"]
    pictures = {"label": "^cut the code", "value": {**TREE, "others": 7, "others_file": "/r/others.txt"}}
    out = go("audit", tmp_path, args={"task": "x"}, replies=[pictures, *SMALL["audit"]["replies"]])
    assert not out["result"]["incomplete"] and "/r/others.txt" in out["result"]["remarks"][0] and "/r/others.txt" in call(out, "check and rank")["prompt"]


def test_migrate_plans_only_when_every_file_is_decided(tmp_path):
    s = SMALL["migrate"]
    more = {"label": "^cut the source", "value": {**TREE, "later": 3}}
    out = go("migrate", tmp_path, **{**s, "replies": [more, *s["replies"][1:]]})
    assert out["result"]["packages_file"] is None and "plan the packages" not in labels(out) and out["result"]["next"]
    gaps = {"label": "^count the decisions", "value": {"path": "/r/decisions.jsonl", "undecided": 2, "undecided_file": "/r/undecided.txt", "rest": "9002", "unread": 0, "unfinished": []}}
    out = go("migrate", tmp_path, **{**s, "replies": [s["replies"][0], gaps, *s["replies"][1:]]})
    rest = call(out, "decide the rest")["prompt"]
    assert "/r/undecided.txt" in rest and "/r/findings/9002.jsonl" in rest and out["result"]["incomplete"] is False
    assert " --all " in call(out, "cut the source")["prompt"] and "docs/img/*.png" in rest  # pictures and lock files need a decision too


def test_migrate_corrects_the_plan_once_and_the_script_looks_again(tmp_path):
    s = SMALL["migrate"]
    overlap = {"label": "^check the packages", "value": {"count": 2, "notes": ["a and b both own src/x"]}}
    fixed = {"label": "^correct", "value": {"packages_file": "/r/PACKAGES.json", "summary": "s"}}
    out = go("migrate", tmp_path, **{**s, "replies": [overlap, fixed, {"label": "^check the corrected", "value": {"notes": []}}, *s["replies"]]})
    assert "a and b both own src/x" in call(out, "correct the plan")["prompt"] and out["result"]["revised"] is True and out["result"]["incomplete"] is False
    out = go("migrate", tmp_path, **{**s, "replies": [overlap, fixed, {"label": "^check the corrected", "value": {"notes": ["a and b both own src/x"]}}, *s["replies"]]})
    assert out["result"]["incomplete"] and out["result"]["open_points"] == ["still there after the correction: a and b both own src/x"]
    assert "source and target" in go("migrate", tmp_path, args={})["result"]["error"]
