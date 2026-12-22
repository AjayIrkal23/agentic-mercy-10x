"""`pieces.py packages`: two workers never get the same file, nothing in the file is dropped without a word, and a later run knows what was begun."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_workflow_pieces import git, put, repo, run  # noqa: F401 (repo is a fixture)

import pieces_common as common  # noqa: E402 (test_workflow_pieces puts workflows/ on the path)
import pieces_packages as pp  # noqa: E402


def entry(i: str, *owned: str, deps=(), **more) -> dict:
    return {"id": i, "title": i, "goal": "g", "owned_paths": list(owned), "depends_on": list(deps), "acceptance": ["true"], **more}


def plan(root: Path, *entries: dict, name: str = "P.json") -> None:
    put(root, {name: json.dumps({"packages": list(entries)})})


def packages(root: Path, *argv: str) -> dict:
    return run(root, "packages", "--file", "P.json", "--run", "r", *argv)


def by_id(out: dict) -> dict[str, dict]:
    return {p["id"]: p for p in out["packages"]}


# ---------- who owns what ----------
@pytest.mark.parametrize("a,b,together", [
    (["src/pay/**"], ["src/pay/tax.ts"], False),
    (["src/pay*.ts"], ["src/payments.ts"], False),
    (["src/pay*.ts"], ["src/bill"], True),
    (["src/{pay,bill}/**"], ["src/bill/x.ts"], False),
    (["src/{pay,bill}/**"], ["src/orders"], True),
    (["{root}/src/pay"], ["src/pay"], False),
    (["/src/pay"], ["src/pay/a.ts"], False),
    (["./src/pay/"], ["src/orders/../pay"], False),
    (["app/orders/[id]/page.tsx"], ["app/orders/[id]"], False),
    (["app/orders/[id]"], ["app/orders/i"], True),
    (["src/pay"], ["src/payments"], True),
    (["**/*.sql"], ["docs"], False),
    ([], ["docs"], False),
])
def test_two_owners_of_a_file_are_never_side_by_side(repo, a, b, together):
    plan(repo, entry("a", *[p.replace("{root}", str(repo)) for p in a]), entry("b", *b))
    out = packages(repo)
    rows = by_id(out)
    assert (out["waves"] == [["a", "b"]]) is together or out["at_once"] == 1
    assert (rows["a"]["apart"], rows["b"]["apart"]) == (([], []) if together else (["b"], ["a"]))
    assert any("built one after the other" in n for n in out["notes"]) is (not together)


def test_a_package_without_paths_and_one_with_a_path_outside_are_named(repo):
    plan(repo, entry("a"), entry("b", "../shared/src"), entry("c", "src"))
    out = packages(repo)
    text = "\n".join(out["notes"])
    assert "a names no owned_paths" in text and "b owns ../shared/src, which is outside this repository" in text
    assert by_id(out)["a"]["owns"] == [""] and not any(n.startswith("c ") for n in out["notes"])


def test_his_open_changes_in_files_of_a_package_are_named(repo):
    """The comparison took his uncommitted label for a deviation of the build, and a worker "corrected" it: his work was gone."""
    put(repo, {"web/pag\u00e9.tsx": 101, "src/mine.ts": "new\n", "notes.txt": "x\n", "graphify-out/graph.json": 5})
    plan(repo, entry("a", "src", "web"), entry("b", "graphify-out"))
    assert packages(repo)["open"] == ["src/mine.ts", "web/pag\u00e9.tsx"]
    put(repo, {"src/a.ts": 301})
    assert packages(repo)["open"] == ["src/mine.ts", "web/pag\u00e9.tsx"]  # what the build changes later is not his


def test_a_session_in_a_subfolder_reads_paths_as_they_were_meant(repo):
    """The plan names them as git does; `server/server/orders` owned nothing, and every changed file "belonged to no package"."""
    put(repo, {"server/P.json": json.dumps([entry("a", "server/orders", "pay.go"), entry("b", "web/list.tsx"), entry("c", "new/x.ts")])})
    out = run(repo / "server", "packages", "--file", "P.json", "--run", "r")
    assert [p["owns"] for p in out["packages"]] == [["server/orders", "server/pay.go"], ["web/list.tsx"], ["server/new/x.ts"]]


def test_an_entry_that_would_be_dropped_is_an_error(repo):
    plan(repo, entry("a", "src"), entry("a", "web"))
    assert "two packages are called a" in packages(repo)["error"]
    plan(repo, entry("pay/api", "src"), entry("pay-api", "web"))  # one report file for both: the second would count as done with the first
    assert "pay-api and pay/api" in packages(repo)["error"]
    plan(repo, entry("a", "src"), {"title": "no id"})
    assert "entry 2 of P.json has no id" in packages(repo)["error"]


# ---------- waves ----------
def waves(pkgs: list[dict], at_once: int, *asked: list[str]):
    ids = [p["id"] for p in pkgs]
    here = Path("/w")
    return pp.waves(list(asked) or [ids], {p["id"]: p["depends_on"] for p in pkgs}, {p["id"]: pp.owned(p, here, here) for p in pkgs}, at_once)


def test_waves_follow_dependencies_owners_and_the_limit():
    pkgs = [entry("a", "src/pay/**"), entry("b", "src/pay/tax.ts"), entry("c", "web"), entry("d", "docs", deps=["a", "c"])]
    order, notes = waves(pkgs, 3)
    assert order == [["a", "c"], ["b", "d"]]  # a and b own the same file, d waits for a and c
    assert notes == ["a and b both own src/pay/tax.ts: built one after the other"]
    assert max(map(len, waves([entry(str(i), f"f{i}") for i in range(16)], 4)[0])) == 4


def test_a_circle_of_dependencies_still_ends():
    order, notes = waves([entry("a", "x", deps=["b"]), entry("b", "y", deps=["a"])], 2)
    assert sorted(sum(order, [])) == ["a", "b"] and "wait for each other" in notes[0]


def test_the_callers_waves_are_kept_where_they_break_no_rule():
    pkgs = [entry("a", "src/pay"), entry("b", "src/pay/tax.ts"), entry("c", "web", deps=["d"]), entry("d", "docs"), entry("e", "x")]
    order, notes = waves(pkgs, 2, ["a", "b", "c"], ["d", "e"])
    assert order == [["a"], ["b"], ["d", "e"], ["c"]]  # b apart from a; c waits for d although the caller put it first
    assert any("a and b both own" in n for n in notes)


def test_the_callers_waves_and_limit_are_checked_against_the_file(repo, monkeypatch):
    plan(repo, entry("a", "src"), entry("b", "web"), entry("c", "server"))
    out = packages(repo, "--waves", "a,nobody", "c", "--at-once", "99")
    text = "\n".join(out["notes"])
    assert "unknown package: nobody" in text and "leave out b, so it is not built" in text and "builders at once, not 99" in text
    assert "b" not in sum(out["waves"], []) and out["at_once"] <= 6
    assert packages(repo, "--at-once", "1")["waves"] == [["a"], ["b"], ["c"]]


# ---------- the file and an earlier run ----------
def test_the_packages_file_is_checked_and_finished_work_recognised(repo):
    plan(repo, entry("a", "server/pay.go"), entry("b/x", "web/pagé.tsx", deps=["zz"], acceptance=[]))
    put(repo / "r", {"a.md": "status: done\nrest", "b-x.md": "status: partly\n"})
    out = packages(repo)
    assert [(p["id"], p["done"], p["agent"]) for p in out["packages"]] == [("a", True, "backend-implementor-specialist"), ("b/x", False, "frontend-implementor-specialist")]
    assert out["waves"] == [["b/x"]]
    text = " ".join(out["notes"])
    assert "zz" in text and "no acceptance" in text
    first = out["base"]
    git(repo, "add", "P.json")
    git(repo, "commit", "-qm", "later")
    assert packages(repo)["base"] == first != git(repo, "rev-parse", "HEAD").strip()
    assert "error" in run(repo, "packages", "--file", "missing.json")


def test_a_later_run_knows_which_packages_were_begun(repo):
    put(repo, {"web/pagé.tsx": "his own change\n"})  # before the build
    plan(repo, entry("half", "src"), entry("report", "docs"), entry("fresh", "web"), entry("done", "server"))
    assert [p["begun"] for p in packages(repo)["packages"]] == [False] * 4
    put(repo, {"src/new.ts": "half a feature\n", "r/report.md": "status: blocked\nno key\n", "r/done.md": "status: done\n", "server/pay.go": "changed\n"})
    assert {i: p["begun"] for i, p in by_id(packages(repo)).items()} == {"half": True, "report": True, "fresh": False, "done": False}


BACK, FRONT, REST = "backend-implementor-specialist", "frontend-implementor-specialist", "implementation-engineer"


@pytest.mark.parametrize("paths,agent", [
    (["server/pay.go", "db/x.sql"], BACK), (["src/pages/Pay.tsx"], FRONT), (["Dockerfile", "scripts/x.sh"], REST),
    # an `api` folder is part of his client structure too: in a repository with the client at its top such a package went to the backend agent
    (["src/pages/sms/index.tsx", "src/components/sms", "src/api/sms/list.ts", "src/api/sms/send.ts", "src/api/sms/cancel.ts"], FRONT),
    (["src/api/sms", "src/store/sms", "src/types/sms"], FRONT), (["client/src/api/sms", "client/src/types/sms"], FRONT),
    (["server/src/api/sms", "server/src/store/sms"], BACK), (["internal/store/sms.go", "internal/api/sms.go"], BACK), (["api/src/routes/sms"], BACK),
    (["scripts/report.py", "tools/check.py"], REST), (["contract/src/sms.ts"], REST), (["server/src/services/sms", "client/src/components/sms"], REST)])
def test_the_worker_fits_the_files(paths, agent):
    assert pp.builder_for(entry("a", *paths)) == agent
    assert pp.builder_for(entry("a", *paths, agent="release-engineer")) == "release-engineer"


def test_builders_at_once_follow_free_memory(monkeypatch):
    for free, n in ((0.5, 1), (5, 2), (11, 5), (200, 6)):
        monkeypatch.setattr(common, "free_gib", lambda free=free: free)
        assert common.builders_at_once() == n
