"""lib/index_summaries.py: sentences for functions and classes, saved in slices, and only when nothing else is to do.

The engine's Python is a stand-in: a script that puts a small `jcodemunch_mcp` in front and then runs the real child code.
"""
from __future__ import annotations

import sqlite3
import sys

import pytest
from stand_in_engines import posix, world  # noqa: F401  world is a fixture

from lib import index_build as ib
from lib import index_docs, index_run, index_summaries, tool_env
from lib import index_symbols as sym

pytestmark = posix

PACKAGE = {
    "__init__.py": "",
    "parser/__init__.py": "",
    "parser/symbols.py": """
from dataclasses import dataclass
@dataclass
class Symbol:
    id: str; file: str; name: str; qualified_name: str; kind: str; language: str; signature: str; content_hash: str = ""; summary: str = ""
""",
    "storage.py": """
import sqlite3
class IndexStore:
    def __init__(self, base_path): self.base = base_path
    def update_symbol_summaries(self, owner, name, new):
        with sqlite3.connect(f"{self.base}/{owner}-{name}.db") as c:
            return sum(c.execute("update symbols set summary = ? where id = ? and content_hash = ?", (s, i, h)).rowcount for i, (s, h) in new.items())
""",
    "summarizer/__init__.py": "",
    "summarizer/batch_summarize.py": """
import os
def _named_provider(repo=None): return os.environ.get("PROVIDER", "openai") or None
def summarize_symbols(symbols, use_ai=True, repo=None, report=None):
    open(os.environ["ENGINE_LOG"], "a").write(f"sentences {len(symbols)} {os.environ['OPENAI_API_BASE']}\\n")
    for s in symbols: s.summary = s.signature[:120] if "hard" in s.name or os.environ.get("MODEL_IS_GONE") else f"About {s.name}."
    report["provider_failed"] = {s.id for s in symbols if not s.summary.startswith("About")}
    return symbols
""",
}


@pytest.fixture
def indexed(world, tmp_path, monkeypatch):
    for rel, text in PACKAGE.items():
        (tmp_path / "site" / "jcodemunch_mcp" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "site" / "jcodemunch_mcp" / rel).write_text(text, encoding="utf-8")
    python = tmp_path / "bin" / "engine-python"
    python.write_text(f"#!{sys.executable}\nimport runpy, sys\nassert sys.argv[1] == '-I'\nsys.path.insert(0, {str(tmp_path / 'site')!r})\n"
                      "sys.argv = sys.argv[2:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n", encoding="utf-8")
    python.chmod(0o755)
    monkeypatch.setattr(tool_env, "python_of", lambda *a: str(python))
    monkeypatch.setattr(index_docs, "answers", lambda url: True)
    monkeypatch.setenv("OLLAMA_HOST", "http://10.0.0.9:11434")
    ib.update(world)
    with sqlite3.connect(sym.db_of(world)) as c:
        c.execute("create table symbols (id text primary key, file, name, qualified_name, kind, language, signature, docstring, summary, content_hash)")
        rows = [("function", "one", "def one()", "", "def one()"), ("function", "hard", "def hard()", "", "def hard()"),
                ("class", "Two", "class Two", "", "Class Two"), ("method", "three", "def three()", "It is told.", "It is told."),
                ("function", "four", "def four()", "", "Written before."), ("constant", "FIVE", "FIVE = 5", "", "Constant FIVE")]
        c.executemany("insert into symbols values (?, 'a.py', ?, '', ?, 'python', ?, ?, ?, 'h')",
                      [(n, n, k, s, d, was) for k, n, s, d, was in rows])
    return world


def add(root, count: int) -> None:
    with sqlite3.connect(sym.db_of(root)) as c:
        c.executemany("insert into symbols values (?, 'b.py', ?, '', 'function', 'python', 'def f()', '', 'def f()', 'h')", [(f"f{i}", f"f{i}") for i in range(count)])


def sentences(root) -> dict:
    return dict(sym.read(sym.db_of(root), "SELECT name, summary FROM symbols"))


def asked(root) -> list:
    return [ln for ln in (root.parent / "log").read_text(encoding="utf-8").splitlines() if ln.startswith("sentences")]


def test_functions_and_classes_without_a_sentence_get_one_and_nothing_else_changes(indexed):
    assert index_summaries.run(indexed, "", lambda: False) == "done, 2 written"
    assert sentences(indexed) == {"one": "About one.", "hard": "def hard()", "Two": "About Two.", "three": "It is told.", "four": "Written before.",
                                  "FIVE": "Constant FIVE"}
    assert asked(indexed) == ["sentences 3 http://10.0.0.9:11434/v1"]


def test_what_the_model_cannot_answer_starts_no_new_run(indexed):
    index_summaries.run(indexed, "", lambda: False)
    assert index_summaries.run(indexed, "", lambda: False) == "" and len(asked(indexed)) == 1
    with sqlite3.connect(sym.db_of(indexed)) as c:
        c.execute("update symbols set summary = signature, content_hash = 'new' where name = 'one'")  # an edit
    assert index_summaries.run(indexed, "", lambda: False) == "done, 1 written"


def test_it_gives_way_to_other_work_and_is_done_at_the_end_of_a_run_that_has_none(indexed):
    assert index_summaries.run(indexed, "", lambda: True).startswith("stopped") and asked(indexed) == []
    ib.work(indexed)
    assert len(asked(indexed)) == 1 and sentences(indexed)["one"] == "About one."


def test_a_long_run_is_saved_in_between_and_goes_on_from_there(indexed, monkeypatch, tmp_path):
    add(indexed, 300)
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    monkeypatch.setenv("OPENAI_API_BASE", "x")
    monkeypatch.setattr(index_summaries, "SLICE_S", -1)  # time is up after every chunk
    db, after, written = str(sym.db_of(indexed)), 0, []
    while after is not None:
        said = index_summaries.write_slice(db, after)
        after, written = said["last"], [*written, said["written"]]
    assert written == [119, 120, 63, 0]  # one of the first 120 has no answer; the last call finds nothing left
    assert index_summaries.run(indexed, "", lambda: False) == "done, 0 written"


@pytest.mark.parametrize("why", ["no ollama", "switched off", "model gone", "no memory"])
def test_without_a_model_nothing_is_written_and_nothing_fails(indexed, monkeypatch, why):
    add(indexed, 300)
    before = sentences(indexed)
    if why == "no ollama":
        monkeypatch.setattr(index_docs, "answers", lambda url: False)
    elif why == "switched off":
        monkeypatch.setenv("PROVIDER", "")
    elif why == "model gone":
        monkeypatch.setenv("MODEL_IS_GONE", "1")
    else:
        monkeypatch.setattr(index_run, "obstacle", lambda need_mb: "memory")
    ib.work(indexed)
    assert sentences(indexed) == before and len(asked(indexed)) == (1 if why == "model gone" else 0)
    assert ib.cov.coverage(indexed)["jcodemunch"]["complete"]
    assert sym.notes(indexed, "") and "no_sentence" not in sym.notes(indexed, "")  # it is tried again when the model is back
