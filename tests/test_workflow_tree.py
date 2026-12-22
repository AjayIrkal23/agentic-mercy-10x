"""`pieces.py tree`: what belongs to a repository. Git decides, not the name of a folder, and whatever no reader gets has its line."""
from __future__ import annotations

from pathlib import Path

from test_workflow_pieces import jsonl, part_files, put, repo, run  # noqa: F401 (repo is a fixture)


def others(run_dir: Path) -> dict[str, int]:
    return {n: int(k) for n, k in (ln.split("\t") for ln in (run_dir / "others.txt").read_text(encoding="utf-8").splitlines())}


def test_what_git_tracks_is_source_whatever_its_folder_is_called(repo):
    """An export builder in `services/export/build/` was never audited, and the report said that everything was read."""
    put(repo, {"server/src/export/build/zip.ts": 40, "src/vendor/list.ts": 30, "server/vendor/modules.txt": "# a\n", "server/vendor/a.org/x/x.go": 500, "graphify-out/graph.json": 900,
               ".claude/runs/old/AUDIT.md": 40})
    out = run(repo, "tree", "--run", "r")
    assert part_files(repo / "r") == ["server/pay.go", "server/src/export/build/zip.ts", "src/a.ts", "src/b.ts", "src/vendor/list.ts", "web/pagé.tsx"]
    assert others(repo / "r") == {".claude/runs/": 1, ".gitignore": 1, "graphify-out/": 1, "logo.png": 1, "package-lock.json": 1, "server/vendor/": 2} and out["others"] == 7


def test_a_folder_without_git(tmp_path):
    put(tmp_path / "x", {"a/b.py": 10, "a/build/c.py": 10, "node_modules/c.js": 10, ".hidden/d.py": 10, "dist/e.js": 10, "web/package.json": "{}", "web/build/f.js": 10})
    run(tmp_path, "tree", "--root", "x", "--run", "r")
    assert part_files(tmp_path / "r") == ["a/b.py", "a/build/c.py", "web/package.json"]
    assert others(tmp_path / "r") == {f"{d}/": 1 for d in (".hidden", "dist", "node_modules", "web/build")}  # nobody looks into them, and that is said
    assert "error" in run(tmp_path, "tree", "--root", "nowhere", "--run", "r2")


def test_a_migration_asks_about_every_kind_of_file(repo):
    """It promised that nothing is forgotten, and never listed a Dockerfile's neighbours: pictures, fonts, lock files, empty files."""
    put(repo, {"Dockerfile": "FROM node\n", "public/icons/a.svg": "x", "public/icons/b.SVG": "x", "public/a.svg": "x", "fonts/x.woff2": "x", "src/__init__.py": "", ".nvmrc": "24\n"})
    run(repo, "tree", "--all", "--run", "m")
    lines = part_files(repo / "m")
    assert set(lines) == {"Dockerfile", "server/pay.go", "src/a.ts", "src/b.ts", "web/pagé.tsx", "public/icons/*.svg", "public/a.svg", "fonts/x.woff2", "src/__init__.py", ".nvmrc",
                          ".gitignore", "logo.png", "package-lock.json"}
    parts = [p.stem for p in (repo / "m" / "parts").glob("*.txt")]
    decided = [{"path": n, "decision": "keep"} for n in lines if n != "public/icons/*.svg"]
    put(repo / "m" / "findings", {f"{i}.jsonl": jsonl(*decided, {"done": True}) for i in parts})
    got = run(repo, "merge", "--decisions", "--run", "m")
    assert Path(got["undecided_file"]).read_text(encoding="utf-8").split() == ["public/icons/*.svg"]
    put(repo / "m" / "findings", {f"{got['rest']}.jsonl": jsonl({"path": "public/icons/*.svg", "decision": "drop"}, {"done": True})})
    assert run(repo, "merge", "--decisions", "--run", "m")["undecided"] == 0
    assert run(repo, "tree", "--all")["run"].endswith("-migrate")  # it was called "-audit", and who goes on after a crash looks for the folder by its name
