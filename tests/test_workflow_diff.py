"""`pieces.py diff`: every changed file reaches a reader or is named as unread, a failing git is an error, and a later run reads only what is left."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_workflow_packages import entry, plan
from test_workflow_pieces import git, put, repo, run  # noqa: F401 (repo is a fixture)

import pieces_change  # noqa: E402 (test_workflow_pieces puts workflows/ on the path)
import pieces_common as common  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from lib import impeccable_engine, platform as plat  # noqa: E402


def diff(root: Path, *argv: str) -> dict:
    return run(root, "diff", "--run", "r", *argv)


def text_of(out: dict) -> str:
    return "".join(Path(p["patch"]).read_text(encoding="utf-8") for p in out["parts"])


def answer(part: dict, *findings: dict, not_read=()) -> None:
    """What a reader leaves behind when it is through."""
    Path(part["answer"]).write_text(json.dumps({"findings": list(findings), "not_read": list(not_read)}), encoding="utf-8")


def finding(file: str, title: str = "t", severity: str = "high") -> dict:
    return {"severity": severity, "file": file, "line": 1, "title": title, "failure": "f", "fix": "x"}


def names(out: dict) -> list[str]:
    return sorted(n for p in out["parts"] for n in Path(p["patch"]).with_suffix(".tsv").read_text(encoding="utf-8").split() if "/" in n)


# ---------- a change ----------
def test_a_change_with_new_deleted_and_generated_files(repo):
    put(repo, {"src/a.ts": 301, "src/new.ts": "const password = 1\n", "package-lock.json": 9001})
    (repo / "server" / "pay.go").unlink()
    out = diff(repo)
    assert out["files"] == 3 and out["count"] == len(out["parts"]) and [p["id"] for p in out["parts"]][-1] == "security-01"
    assert all(s in text_of(out) for s in ("src/a.ts", "+const password = 1", "deleted file")) and "package-lock" not in text_of(out)
    assert "package-lock.json" in out["skipped"] and out["not_read"] == []


def test_what_tools_write_beside_the_source_is_no_part_of_a_change(repo):
    """Our own module graph once took six of eight readers, 17,000 of 17,455 lines, and a finished build was never complete."""
    put(repo, {"graphify-out/graph.json": 900})
    git(repo, "add", "-f", "graphify-out")
    git(repo, "commit", "-qm", "some repositories track it")
    put(repo, {"P.json": json.dumps([entry("a", "src", "web/pages")])})
    run(repo, "packages", "--file", "P.json", "--run", ".claude/runs/b")
    put(repo, {"src/a.ts": 301, "graphify-out/graph.json": 901, "graphify-out/cache/ast/x.json": 5, "web/.venv/lib/x.py": 5, "server/.playwright-mcp/page.yml": 5,
               "web/pages/test-results/index.tsx": 5})
    out = diff(repo, "--paths", "src", "web", "server", "graphify-out")
    assert names(out) == ["src/a.ts", "web/pages/test-results/index.tsx"] and out["not_read"] == []  # a page of the product may be called like a folder of Playwright
    assert out["skipped"] == [f"{folder}/ (written by a tool)" for folder in ("graphify-out", "server/.playwright-mcp", "web/.venv")]
    built = run(repo, "diff", "--packages", "P.json", "--run", ".claude/runs/b")
    assert names(built) == names(out) and built["not_read"] == []


def test_a_new_file_that_ships_the_product_is_read_too(repo):
    """They have no ending that says "source", were left out as "binary or generated", and `build` told nobody."""
    ships = {"Dockerfile": "FROM node:24\nUSER root\n", "web/Dockerfile.dev": "FROM node:24\n", "Makefile": "all:\n", "deploy/nginx.conf": "server {}\n", "deploy/app.service": "[Service]\n",
             ".env.example": "KEY=\n", "go.mod": "module x\n"}
    put(repo, {**ships, ".env": "KEY=real\n", "web/logo2.png": "x", "data.csv": "a,b\n"})
    out = diff(repo, "--security", "no")
    assert sorted(n for p in out["parts"] for n in Path(p["patch"]).with_suffix(".tsv").read_text(encoding="utf-8").split()[1::2]) == sorted(ships)
    assert out["skipped"] == [".env", "data.csv", "web/logo2.png"] and "KEY=real" not in text_of(out)


def test_a_large_change_is_cut_and_the_rest_is_named(repo):
    put(repo, {f"src/n{i}.ts": 400 for i in range(6)})
    out = diff(repo, "--lines", "800", "--max", "2")
    assert out["count"] == 2 and out["later"] and not any(p["id"].startswith("security") for p in out["parts"])
    assert diff(repo, "--security", "yes")["parts"][-1]["id"] == "security-01"


def test_paths_branch_range_and_a_repository_without_commits(repo, tmp_path):
    git(repo, "checkout", "-qb", "feature")
    put(repo, {"src/a.ts": 5, "web/pagé.tsx": 5})
    git(repo, "commit", "-qam", "two")
    base = git(repo, "rev-parse", "HEAD~1").strip()
    assert diff(repo, "--base", f"{base}...HEAD", "--paths", "src/**")["files"] == 1
    assert diff(repo, "--base", f"{base}...HEAD", "--paths", "{src,web}/**")["files"] == 2  # git itself finds nothing for braces, and says nothing
    fresh = tmp_path / "fresh"
    put(fresh, {"a.py": 3})
    git(fresh, "init", "-q")
    assert diff(fresh)["files"] >= 1


# ---------- git fails ----------
def test_an_unknown_base_is_an_error_not_an_empty_diff(repo, tmp_path):
    assert "no-such-branch" in diff(repo, "--base", "no-such-branch...HEAD")["error"]
    assert "error" in diff(repo, "--base=--output=x")
    assert "not a git repository" in diff(tmp_path)["error"]


def test_a_failing_or_slow_git_is_an_error_not_an_empty_diff(repo, monkeypatch):
    put(repo, {"src/a.ts": 301})
    assert "outside repository" in diff(repo, "--paths", "src", "../shared")["error"]
    with pytest.raises(ValueError, match="git diff failed"):
        common.git(repo, "diff", "--no-such-option", must=True)
    monkeypatch.setattr(common, "GIT_SECONDS", -1)  # over before it starts: a tiny limit was met by git on a busy computer
    with pytest.raises(ValueError, match="no answer within"):
        common.git(repo, "status", must=True)
    assert common.git(repo, "status") == ""


def test_a_path_that_does_not_exist_is_named(repo):
    put(repo, {"src/a.ts": 301})
    out = diff(repo, "--paths", "src", "Srv/pay")
    assert out["files"] == 1 and out["not_read"] == ["Srv/pay (there is no such file or folder)"]


# ---------- the change of a build ----------
def build(root: Path, *entries: dict) -> None:
    plan(root, *entries)
    assert "error" not in run(root, "packages", "--file", "P.json", "--run", "r")


def test_what_a_package_changed_outside_its_paths_is_named(repo):
    build(repo, entry("a", "src"), entry("b", "../shared/src"))
    put(repo, {"src/a.ts": 301, "web/stray.ts": 3})
    out = diff(repo, "--packages", "P.json")
    assert names(out) == ["src/a.ts"]
    assert out["not_read"] == ["../shared/src (outside this repository)"] and out["others"] == ["web/stray.ts"]


def test_a_file_that_the_build_changed_for_no_package_is_read_when_it_is_named(repo):
    put(repo, {"web/pagé.tsx": 101})  # changed before the build too
    build(repo, entry("a", "src"))
    put(repo, {"src/a.ts": 301, "web/pagé.tsx": 102, "server/pay.go": 701})
    out = diff(repo, "--packages", "P.json", "--also", "web/pagé.tsx", str(repo / "server/pay.go"))
    assert names(out) == ["server/pay.go", "src/a.ts", "web/pagé.tsx"] and out["not_read"] == []
    for part in out["parts"]:
        answer(part)
    # the next run in this folder does not know the names any more, and nobody has to read them again
    later = diff(repo, "--packages", "P.json")
    assert later["parts"] == [] and later["not_read"] == [] and later["read_before"] == 3


def test_the_changed_screens_are_measured_for_the_final_check(repo, monkeypatch):
    """The hook that sends a builder back for unreadable text cannot do so in a workflow, and `build` ended "complete" with 1.2:1 on its page."""
    build(repo, entry("page", "web"))
    put(repo, {"web/pag\u00e9.tsx": 101, "web/index.css": "p { color: #eee }\n", "web/api.ts": "x\n", "src/his.css": "x\n"})
    diff(repo, "--packages", "P.json")
    seen = []

    def engine(cmd, **_kw):
        seen.extend(cmd[3:])
        rows = [{"antipattern": rule, "file": cmd[-1], "snippet": "1.2:1 (need 4.5:1)"} for rule in ("low-contrast", "low-contrast", "overused-font")]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(rows), "")

    ask = argparse.Namespace(run=str(repo / "r"), root=str(repo))
    monkeypatch.setattr(impeccable_engine, "cached_binary", lambda: Path("engine"))
    monkeypatch.setattr(plat, "run", engine)
    out = pieces_change.screens(ask)
    assert [Path(p).relative_to(repo.resolve()).as_posix() for p in seen] == ["web/index.css", "web/pag\u00e9.tsx"]
    assert out == {"measured": 2, "faults": ["low-contrast in web/pag\u00e9.tsx: 1.2:1 (need 4.5:1) (2 places)"]}
    monkeypatch.setattr(impeccable_engine, "cached_binary", lambda: None)
    assert pieces_change.screens(ask)["measured"] == 0 and "2 changed screens" in pieces_change.screens(ask)["note"]


def test_the_change_of_a_package_without_paths_is_read(repo):
    put(repo, {"docs/his-notes.md": "older than the build\n"})
    build(repo, entry("a", "src"), entry("b"))
    put(repo, {"src/a.ts": 301, "web/roles.ts": "export const everyoneIsAdmin = 1\n"})
    out = diff(repo, "--packages", "P.json")
    assert "everyoneIsAdmin" in text_of(out) and out["not_read"] == []
    assert "older than the build" not in text_of(out) and "docs/his-notes.md (was changed before the build)" in out["skipped"]


def test_braces_in_owned_paths_lose_nothing(repo):
    build(repo, entry("a", "{src,web}/**"))
    put(repo, {"src/a.ts": 301, "web/new.ts": 3})
    out = diff(repo, "--packages", "P.json")
    assert names(out) == ["src/a.ts", "web/new.ts"] and out["not_read"] == []


def test_the_run_folder_and_the_plan_are_no_part_of_the_change(repo):
    put(repo, {"plan.md": "# Plan\n"})
    git(repo, "add", "plan.md")
    git(repo, "commit", "-qm", "plan")
    plan(repo, entry("a", "src"))
    run(repo, "packages", "--file", "P.json", "--spec", "plan.md", "--run", ".claude/runs/b")
    put(repo, {"src/a.ts": 301, "plan.md": "# Plan, corrected\n", ".claude/runs/b/a.md": "status: done\n", ".claude/runs/other/x.md": "text\n"})
    out = run(repo, "diff", "--packages", "P.json", "--run", ".claude/runs/b")
    assert out["files"] == 1 and out["not_read"] == [] and not any(".claude" in s for s in out["skipped"])


# ---------- the same folder again ----------
def test_the_next_run_reads_only_what_nobody_has_read(repo):
    put(repo, {f"src/n{i}.ts": 400 for i in range(6)})
    first = diff(repo, "--lines", "800", "--max", "2", "--security", "no")
    for p in first["parts"]:
        answer(p)
    second = diff(repo, "--lines", "800", "--max", "2", "--security", "no")
    assert second["read_before"] == len(names(first)) and not set(names(first)) & set(names(second)) and second["later"] == []
    assert not {p["patch"] for p in first["parts"]} & {p["patch"] for p in second["parts"]}
    for p in second["parts"]:
        answer(p)
    third = diff(repo, "--lines", "800", "--security", "no")
    assert third["parts"] == [] and third["files"] == third["read_before"] == 6


def test_an_unfinished_or_skipped_file_is_read_again(repo):
    put(repo, {"src/a.ts": 301, "src/b.ts": 301, "web/c.ts": 900})
    first = diff(repo, "--lines", "800", "--security", "no")
    assert [p["name"] for p in first["parts"]] == ["src", "web/c.ts"]
    answer(first["parts"][0], not_read=["src/b.ts: too long"])
    Path(first["parts"][1]["answer"]).write_text('{"findings": [', encoding="utf-8")  # stopped while writing
    assert names(diff(repo, "--lines", "800", "--security", "no")) == ["src/b.ts", "web/c.ts"]


def test_a_fix_brings_back_only_the_file_it_changed(repo):
    put(repo, {"src/a.ts": 301, "src/b.ts": 301})
    first = diff(repo, "--security", "no")
    answer(first["parts"][0], finding("src/a.ts", "paid twice"), finding(str(repo / "src/b.ts"), "no limit"), finding("src/b.ts", "a word", "low"), finding("server/pay.go", "caller breaks"))
    put(repo, {"src/a.ts": 302})
    again = diff(repo, "--security", "no")
    assert names(again) == ["src/a.ts"] and again["read_before"] == 1
    kept = json.loads(Path(again["earlier_file"]).read_text(encoding="utf-8"))
    assert [(f["id"], f["title"]) for f in kept] == [("E1", "no limit"), ("E2", "caller breaks")] and again["earlier"] == 2


def test_the_security_reader_is_asked_again_when_only_it_was_lost(repo):
    put(repo, {"src/a.ts": "const token = read()\n"})
    first = diff(repo)
    answer(first["parts"][0])
    again = diff(repo)
    assert [p["id"] for p in again["parts"]] == ["security-02"] and names(again) == ["src/a.ts"]
    answer(again["parts"][0])
    assert diff(repo)["parts"] == []
