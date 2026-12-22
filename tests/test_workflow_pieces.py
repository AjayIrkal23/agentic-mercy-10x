"""workflows/pieces.py on real little repositories: nothing is lost in cutting, the queue on disk remembers, merging is done by script.
Its commands `packages` and `diff` are in test_workflow_packages.py and test_workflow_diff.py."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "workflows"))
import pieces_common as common  # noqa: E402

LINE = "x" * (common.BYTES_PER_LINE - 1) + "\n"


def run(cwd: Path, *argv: str) -> dict:
    cp = subprocess.run([sys.executable, str(ROOT / "workflows" / "pieces.py"), *argv], cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert cp.stdout.strip(), cp.stderr
    return json.loads(cp.stdout)


def put(root: Path, files: dict[str, int | str]) -> None:
    for name, body in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body if isinstance(body, str) else LINE * body, encoding="utf-8")


def git(root: Path, *argv: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *argv], cwd=root, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "with space" / "repo"
    put(root, {"src/a.ts": 300, "src/b.ts": 300, "web/pagé.tsx": 100, "server/pay.go": 700, "package-lock.json": 9000, "dist/out.js": 50, "logo.png": "x", ".gitignore": "ignored/\ndist/\n",
               "ignored/x.ts": 10})
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "one")
    return root


def part_files(run_dir: Path) -> list[str]:
    return sorted(ln.split("\t")[0] for f in (run_dir / "parts").glob("*.txt") for ln in f.read_text(encoding="utf-8").splitlines())


# ---------- tree ----------
def test_every_source_file_is_in_exactly_one_piece(repo):
    out = run(repo, "tree", "--root", ".", "--lines", "500", "--run", "r")
    assert part_files(repo / "r") == ["server/pay.go", "src/a.ts", "src/b.ts", "web/pagé.tsx"]  # no lock file, build output, picture or ignored file
    assert out["files"] == 4 and out["parts"] == out["count"] == len(out["now"]) and out["later"] == 0
    assert Path(out["run"]) == (repo / "r").resolve() or Path(out["run"]).samefile(repo / "r")


def test_the_queue_remembers_what_is_finished_and_counts_what_is_left(repo):
    first = run(repo, "tree", "--lines", "500", "--run", "r", "--max", "2")
    assert (first["count"], first["later"], len(first["later_names"])) == (2, first["parts"] - 2, first["parts"] - 2)
    done, half = first["now"][0]["id"], first["now"][1]["id"]
    put(repo / "r" / "findings", {f"{done}.jsonl": '{"done": true}\n', f"{half}.jsonl": '{"file": "a", "title": "t"}\n'})
    put(repo, {"src/new.ts": 900})  # the plan stays as it was cut
    second = run(repo, "tree", "--lines", "500", "--run", "r", "--max", "9")
    assert second["parts"] == first["parts"] and second["finished"] == 1
    assert done not in [p["id"] for p in second["now"]] and half in [p["id"] for p in second["now"]]


def test_what_changes_often_is_read_first(repo):
    for i in range(1, 4):
        put(repo, {"web/pagé.tsx": 100 + i})
        git(repo, "commit", "-qam", "again")
    assert run(repo, "tree", "--lines", "500", "--run", "r")["now"][0]["name"].startswith("web")


def test_only_the_named_folders(repo):
    run(repo, "tree", "--only", "src", "./server/", "--run", "r")
    assert part_files(repo / "r") == ["server/pay.go", "src/a.ts", "src/b.ts"]


def test_the_run_folder_is_made_where_the_command_runs(repo, tmp_path):
    here = tmp_path / "target"
    here.mkdir()
    out = run(here, "tree", "--root", str(repo))
    assert Path(out["run"]).resolve().is_relative_to(here.resolve()) and not (repo / ".claude").exists()


def test_run_folders_stay_out_of_his_commits(repo):
    """They hold his words, notes about the talk and patches, and "commit and push" takes everything that git shows."""
    folder = Path(run(repo, "spec")["run"])
    put(folder, {"elephant.md": "what he told us\n"})
    assert git(repo, "status", "--porcelain", "-uall") == ""
    own = repo / ".claude" / "runs" / ".gitignore"
    own.write_text("mine\n", encoding="utf-8")
    run(repo, "spec")
    assert own.read_text(encoding="utf-8") == "mine\n"


def test_a_repository_of_somebody_else_is_refused_and_the_reason_named(repo, monkeypatch):
    """Its config can name a program that git starts, so git asks for the owner's word first. An empty answer would read as "nothing changed"."""
    put(repo, {"P.json": '[{"id": "a", "owned_paths": ["src"]}]'})
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")  # the machines of GitHub trust every repository in the settings of the system
    for command in (["tree"], ["diff"], ["packages", "--file", "P.json"]):
        error = run(repo, *command, "--run", "r")["error"]
        assert "belongs to another user" in error and "git config --global --add safe.directory" in error, error


# ---------- merge ----------
def test_merging_keeps_one_row_per_problem_and_the_strongest_severity(repo):
    rows = {"0001.jsonl": [{"file": "a.ts", "line": 5, "severity": "medium", "title": "No limit!"}, {"file": "a.ts", "line": 9, "severity": "low", "title": "no limit"}],
            "0000.jsonl": [{"file": "a.ts", "line": 5, "severity": "critical", "title": "Query without limit"}, {"file": "b.ts", "line": 5, "severity": "high", "title": "No limit"}]}
    put(repo / "r" / "findings", {k: "".join(json.dumps(r) + "\n" for r in v) + ('{"done": true}\n' if k == "0000.jsonl" else "not json\n") for k, v in rows.items()})
    out = run(repo, "merge", "--run", "r")
    merged = [json.loads(ln) for ln in Path(out["path"]).read_text(encoding="utf-8").splitlines()]
    assert out["reported"] == 4 and out["bad_lines"] == 1 and out["unfinished"] == ["0001"]
    assert [(r["file"], r["severity"]) for r in merged][:2] == [("a.ts", "critical"), ("b.ts", "high")]


def test_a_migration_lists_every_file_nobody_decided(repo):
    out = run(repo, "tree", "--lines", "5000", "--run", "r")
    assert out["parts"] == 1
    put(repo / "r" / "findings", {"0001.jsonl": '{"path": "src/", "decision": "keep"}\n{"path": "server/pay.go", "decision": "drop"}\n{"done": true}\n'})
    got = run(repo, "merge", "--decisions", "--run", "r")
    assert got["undecided"] == 1 and got["by_kind"] == {"drop": 1, "keep": 1} and got["unread"] == 0
    assert Path(got["undecided_file"]).read_text(encoding="utf-8").strip() == "web/pagé.tsx"


def rows_of(out: dict) -> list[dict]:
    return [json.loads(ln) for ln in Path(out["path"]).read_text(encoding="utf-8").splitlines()]


def jsonl(*rows: dict) -> str:
    return "".join(json.dumps(r) + "\n" for r in rows)


def test_different_problems_on_one_line_all_survive(repo):
    titles = ["No test covers the login", "JWT secret falls back to 'dev'", "Any role may delete users"]
    put(repo / "r" / "findings", {"0001.jsonl": jsonl(*({"file": "auth.ts", "line": 1, "severity": "high", "title": t} for t in titles), {"file": "auth.ts", "detail": "no title"},
                                                      {"file": "auth.ts", "line": 7, "severity": "low", "title": "no test covers the login!"}, {"done": True})})
    merged = rows_of(run(repo, "merge", "--run", "r"))
    assert [r.get("title") for r in merged] == [*titles, None] and merged[0]["also"] == [7]


def test_a_line_that_is_no_json_is_kept_for_the_last_reader(repo):
    put(repo / "r" / "findings", {"0003.jsonl": '{"file": "a.ts", "title": "SQL built from "user" input"}\n{"done": true}\n'})
    out = run(repo, "merge", "--run", "r")
    assert out["bad_lines"] == 1 and "SQL built from" in Path(out["bad_file"]).read_text(encoding="utf-8")


def test_a_folder_decision_does_not_speak_for_the_files_of_another_reader(repo):
    out = run(repo, "tree", "--lines", "300", "--run", "r")
    owner = {n: p["id"] for p in out["now"] for n in (repo / "r" / "parts" / f"{p['id']}.txt").read_text(encoding="utf-8").replace("\t", "\n").splitlines() if "/" in n}
    assert owner["src/a.ts"] != owner["src/b.ts"]
    others = {f"{i}.jsonl": jsonl({"done": True}) for i in owner.values()}
    put(repo / "r" / "findings", {**others, f"{owner['src/a.ts']}.jsonl": jsonl({"path": "src/", "decision": "keep"}, {"path": "web/pagé.tsx", "decision": "drop"}, {"done": True})})
    got = run(repo, "merge", "--decisions", "--run", "r")
    assert Path(got["undecided_file"]).read_text(encoding="utf-8").split() == ["server/pay.go", "src/b.ts"]  # web/pagé.tsx was named itself
    put(repo / "r" / "findings", {f"{got['rest']}.jsonl": jsonl({"path": "./src/", "decision": "keep"}, {"path": "server/", "decision": "keep"}, {"done": True})})
    again = run(repo, "merge", "--decisions", "--run", "r")
    assert again["undecided"] == 0 and again["rest"] != got["rest"]  # who decides the rest is given every file, and the next one gets a file of its own


# ---------- a reader who did not open everything ----------
def test_files_a_reader_did_not_open_come_back_once(repo):
    first = run(repo, "tree", "--lines", "5000", "--run", "r")
    assert first["parts"] == 1 and first["whole"] is False
    put(repo / "r" / "findings", {"0001.jsonl": jsonl({"done": True, "not_read": ["src/b.ts (too long)", "server/pay.go"]}), "0000.jsonl": jsonl({"done": True})})
    second = run(repo, "tree", "--lines", "5000", "--run", "r")
    assert (second["parts"], second["finished"], [p["id"] for p in second["now"]], second["whole"]) == (2, 1, ["0002"], True)
    assert (repo / "r" / "parts" / "0002.txt").read_text(encoding="utf-8").splitlines() == ["server/pay.go\t700", "src/b.ts\t300"]
    assert run(repo, "tree", "--lines", "5000", "--run", "r")["parts"] == 2  # not a third time
    put(repo / "r" / "findings", {"0002.jsonl": jsonl({"done": True})})
    assert run(repo, "tree", "--lines", "5000", "--run", "r")["count"] == 0


# ---------- spec ----------
def test_a_new_specification_gets_its_folder_and_its_usual_place(repo):
    out = run(repo, "spec")
    assert Path(out["run"]).is_dir() and Path(out["run"]).parent.name == "runs" and out["stage"] == "start" and out["document"] == ""
    assert Path(out["file"]).parent.samefile(repo) and Path(out["file"]).name.startswith("plan-20")
    assert run(repo, "spec", "--file", "docs/pay.md")["file"].endswith("repo/docs/pay.md")
    assert "nope.md does not exist" in run(repo, "spec", "--document", "nope.md")["error"]


def test_a_run_folder_remembers_its_document(repo):
    """The way on names only the folder, and `build` finds the specification beside its packages file, also the plan of `migrate`."""
    put(repo, {"docs/pay.md": "# Pay\n", "r/PACKAGES.json": '[{"id": "a", "owned_paths": ["src"]}]'})
    ask = ("packages", "--file", "r/PACKAGES.json", "--run", "b")
    assert run(repo, *ask)["spec"] == "" and "does not exist" in run(repo, *ask, "--spec", "no.md")["error"]
    put(repo, {"r/PLAN.md": "# Move\n"})
    assert run(repo, *ask)["spec"].endswith("repo/r/PLAN.md")
    run(repo, "spec", "--run", "r", "--document", "docs/pay.md")
    again = run(repo, "spec", "--run", "r")
    assert again["stage"] == "document" and again["document"].endswith("repo/docs/pay.md") and again["packages"].endswith("repo/r/PACKAGES.json")
    assert run(repo, *ask)["spec"].endswith("repo/docs/pay.md")


def test_a_specification_goes_on_where_it_stopped(repo):
    step = {"answers": [{"id": "r1-design-1", "answer": "contested", "why": "src/a.ts limit()", "point": "no limit"},
                        {"id": "r1-comprehension-1", "answer": "contested", "why": "it is obvious"}], "open": [{"question": "q", "default": "d"}], "slices": 5}
    put(repo, {"plan.md": "# Plan\n", "r/brief.md": "two ways\n", "r/brief.json": '{"stage": "idea"}', "r/elephant.md": "facts\n"})
    assert run(repo, "spec", "--run", "r")["stage"] == "idea"
    put(repo / "r", {"draft.json": json.dumps({"stage": "document", "document": "plan.md", "open": [], "slices": 3}), "round-1.json": "```json\n" + json.dumps(step) + "\n```\n"})
    out = run(repo, "spec", "--run", "r")
    assert (out["stage"], out["rounds"], out["slices"], out["begun"]) == ("document", 1, 5, True) and Path(out["document"]).samefile(repo / "plan.md")
    assert out["open"] == step["open"] and out["contested"] == [{"id": "r1-design-1", "point": "no limit", "evidence": "src/a.ts limit()", "settled": False}]
    assert out["count"] == 2 and out["packages"] == "" and out["behind"] is False
    put(repo / "r", {"round-2.json": '{"answers": [{"id": "r2-design-1", "answer": "fixed", "why": "w"}]}', "PACKAGES.json": "[]"})
    out = run(repo, "spec", "--run", "r")
    assert out["contested"][0]["settled"] is True and out["slices"] == 5 and out["packages"].endswith("/r/PACKAGES.json")  # a later round let the evidence stand
    os.utime(repo / "r/PACKAGES.json", (1, 1))
    put(repo / "r", {"round-3.json": "{half"})
    out = run(repo, "spec", "--run", "r")
    assert out["behind"] is True and out["rounds"] == 3 and out["slices"] == 0  # the plan is newer than its packages; one answer is lost, so nothing is known for sure
    (repo / "plan.md").unlink()
    assert run(repo, "spec", "--run", "r")["document"] == ""
