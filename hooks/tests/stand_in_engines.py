"""Stand-ins for jcodemunch 1.108.543, jdocmunch 1.153.2 and graphify, and the fixture `world`: a repository in which they are
the only engines on PATH. Each one behaves the way the real one was seen to behave on 2026-12-22; the comments name what matters.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
from lib import coverage as cov  # noqa: E402
from lib import index_run, index_symbols  # noqa: E402

posix = pytest.mark.skipif(cov.plat.IS_WINDOWS, reason="the stand-in engines are scripts with a #! line")

SYMBOLS = r'''#!{python}
import glob, hashlib, json, os, sqlite3, sys
a, store = sys.argv[1:], os.environ["CODE_INDEX_PATH"]
with open(os.environ["ENGINE_LOG"], "a") as log: log.write(" ".join(a) + "\n")
def fail(text): print(json.dumps({"success": False, "error": text})); sys.exit(1)
trust = store + "/trusted.json"
if a[0] == "--version": print("fake " + os.environ.get("ENGINE_VERSION", "1")); sys.exit()
if a[0] == "delete-index": os.remove(store + "/" + a[1].replace("/", "-") + ".db"); sys.exit()
if a[:2] == ["config", "--json"]: print(json.dumps([{"key": "trusted_folders", "value": json.load(open(trust)) if os.path.exists(trust) else []}])); sys.exit()
if a[:2] == ["config", "set"]: open(trust, "w").write(a[3]); sys.exit()
root = os.path.realpath(a[-1])
if os.environ.get("ENGINE_FAILS"): print("no luck token=abcdefghijkl", file=sys.stderr); sys.exit(1)
if os.path.exists(trust) and not any(root.startswith(t) for t in json.load(open(trust))): fail(f"Resolved path '{root}' is not under trusted_folders.")
paths = [p for p in open(a[a.index("--paths-from") + 1]).read().split("\n") if p] if "--paths-from" in a else None
local = "local/" + os.path.basename(root) + "-" + hashlib.sha1(root.encode()).hexdigest()[:6]
origin = os.popen(f"git -C '{root}' config remote.origin.url 2>/dev/null").read().strip()
name = origin or "local/" + os.path.basename(root)
nameless = False
for db in glob.glob(store + "/*.db"):  # an index keeps its name, and only one kind of name fits a folder
    try: meta = dict(sqlite3.connect(db).execute("select key, value from meta"))
    except sqlite3.OperationalError: continue  # an empty file is filled as if it were new
    except sqlite3.DatabaseError:
        if os.path.basename(db) != local.replace("/", "-") + ".db": continue
        print(f"WARNING index_folder unloadable_index \u2014 {local}: sqlite_corrupt; full re-index required", file=sys.stderr); fail("Indexing failed: file is not a database")
    if not meta: nameless = os.path.basename(db) == local.replace("/", "-") + ".db"; continue  # a server had opened the empty file
    if meta["source_root"] == root: name = meta["repo"]; break
    if "local" in a and root.startswith(meta["source_root"] + "/") and not meta["repo"].startswith("local/"): fail(f"Existing index {meta['repo']} uses git identity.")
    if "local" not in a and meta["repo"] == name: fail(f"Index '{name}' already exists at '{meta['source_root']}'.")
else:
    if "local" in a: name = local
dbfile = store + "/" + name.replace("/", "-") + ".db"
full = paths is None
if full: paths = [os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) if ".git" not in d and "fixtures" not in d for f in fs]  # without folders of some names
if any(os.path.basename(p).startswith("poison") for p in paths): print("the parser crashed", file=sys.stderr); sys.exit(1)
takes = [p for p in paths if os.path.exists(os.path.join(root, p)) and os.path.getsize(os.path.join(root, p)) < int(os.environ.get("ENGINE_TAKES", "1000"))]
if not takes and not os.path.exists(dbfile): fail("No source files found")
if full and os.environ.get("ENGINE_DIES_IN_FULL_RUN"): os.kill(os.getpid(), 9)
c = sqlite3.connect(dbfile)
c.execute("create table if not exists files (path text primary key, mtime_ns integer, content text)")
c.execute("create table if not exists meta (key text primary key, value text)")
if not nameless: c.executemany("insert or replace into meta values (?, ?)", [("repo", name), ("source_root", root)])  # it fills the tables and never the name
old = dict(c.execute("select path, content from files"))
new = {p: open(os.path.join(root, p)).read() for p in takes}
gone = [p for p in paths if p in old and not os.path.exists(os.path.join(root, p))]
changed = [p for p in new if old.get(p) != new[p]]
for p in gone: c.execute("delete from files where path = ?", (p,))
if changed or gone:  # with nothing but new time stamps the engine stores nothing
    for p in new: c.execute("insert or replace into files values (?, ?, ?)", (p, os.stat(os.path.join(root, p)).st_mtime_ns, new[p]))
c.commit()
print(json.dumps({"success": True, "repo": name}, indent=2))
'''

DOCUMENTS = r'''#!{python}
import glob, json, os, re, sys
a, store = sys.argv[1:], os.environ["DOC_INDEX_PATH"] + "/local"
os.makedirs(store, exist_ok=True)
with open(os.environ["ENGINE_LOG"], "a") as log: log.write("docs " + " ".join(a) + "\n")
if a[0] == "delete-index":
    if a[1] != "--repo": print("the following arguments are required: --repo", file=sys.stderr); sys.exit(2)
    for f in glob.glob(f"{store}/{a[2].split('/')[1]}.*"): os.remove(f)
    sys.exit()
root, name = os.path.realpath(a[a.index("--path") + 1]), a[a.index("--name") + 1]
def fail(text, **more): print(json.dumps({"success": False, "error": text, **more})); sys.exit(0)  # exit code 0, also for a failure
if re.search(r"[^A-Za-z0-9._-]", name): fail(f"Indexing failed: Invalid name: '{name}'")
for f in glob.glob(store + "/*.summary.json"):
    other = os.path.basename(f)[:-len(".summary.json")]
    try: mine = json.load(open(f))["source_root"] == root
    except ValueError: mine = open(f"{store}/../{other}.claim").read() == root  # it knows the folder from a second place
    if mine and other != name: fail("already indexed under another name", established_handle="local/" + other)
if os.path.exists(f"{store}/{name}.json"):
    try: json.load(open(f"{store}/{name}.json"))
    except ValueError as exc: fail(f"Indexing failed: {exc}")
kinds, later = {}, os.path.exists(f"{store}/{name}.json")
for d, _, fs in os.walk(root):
    for f in fs:
        ext = os.path.splitext(f)[1]
        if ".git" in d or d.endswith("/build") or ext not in (".md", ".txt", ".json") or "*" + ext in a: continue
        if later and "\\ud800" in open(os.path.join(d, f)).read(): fail("Indexing failed: 'utf-8' codec can't encode character '\\ud800' in position 18: surrogates not allowed")  # the first index is no problem
        kinds[ext] = kinds.get(ext, 0) + 1
json.dump({}, open(f"{store}/{name}.json", "w"))
open(f"{store}/../{name}.claim", "w").write(root)
json.dump({"source_root": root, "doc_types": kinds}, open(f"{store}/{name}.summary.json", "w"))
print(json.dumps({"success": True, "repo": "local/" + name, "truncated": False}))
'''

GRAPH = r'''#!{python}
import json, os, sys
with open(os.environ["ENGINE_LOG"], "a") as log: log.write("graph " + " ".join(sys.argv[1:]) + "\n")
os.makedirs(sys.argv[2] + "/graphify-out", exist_ok=True)
file = sys.argv[2] + "/graphify-out/graph.json"
try: json.load(open(file))
except FileNotFoundError: pass
except ValueError as exc: sys.exit(f"error: Cannot read {file} for incremental merge: {exc}. Delete the file and run a full rebuild.")
open(file, "w").write("{}")
'''


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True,
                   capture_output=True)


def install(world: Path, name: str, text: str) -> None:
    exe = world.parent / "bin" / name
    exe.write_text(text.replace("{python}", sys.executable), encoding="utf-8")
    exe.chmod(0o755)


def make(root: Path, files: dict) -> Path:
    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body, encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "one")
    return root


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repository with 25 files, batches of 10, and the symbol engine as the only one on PATH."""
    for d in ("bin", "store", "repo", "home"):
        (tmp_path / d).mkdir()
    root = make(tmp_path / "repo", {f"m{i:02}.py": f"x = {i}\n" for i in range(25)})
    install(root, "jcodemunch-mcp", SYMBOLS)
    (tmp_path / "bin" / "git").symlink_to(index_run.shutil.which("git"))
    for k, v in {"PATH": tmp_path / "bin", "CODE_INDEX_PATH": tmp_path / "store", "DOC_INDEX_PATH": tmp_path / "docs", "ENGINE_LOG": tmp_path / "log",
                 "CLAUDE_HOOK_DOTSTATE_DIR": tmp_path / "state", "XDG_RUNTIME_DIR": tmp_path / "none", "HOME": tmp_path / "home"}.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(index_run, "obstacle", lambda need_mb: "")
    monkeypatch.setattr(index_symbols, "BATCH", 10)
    monkeypatch.setattr(index_symbols, "SMALL", 1)
    return root


def calls(root, start="index") -> list:
    log = root.parent / "log"
    return [ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.startswith(start)] if log.exists() else []


def held(root, engine="jcodemunch") -> dict:
    return cov.coverage(root)[engine]


def lifecycle():
    spec = importlib.util.spec_from_file_location("index_lifecycle_test", HOOKS / "index-lifecycle.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.shipped_scratch, mod.SCRATCH = mod.SCRATCH, set()  # the test folders themselves lie in the temporary folder
    return mod


def later(path: Path, seconds: float) -> None:
    """A new time stamp, the content as it is."""
    at = path.stat().st_mtime + seconds
    os.utime(path, (at, at))
