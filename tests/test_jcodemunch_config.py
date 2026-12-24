"""test_jcodemunch_config.py — the installer keeps ~/.code-index/config.jsonc on the
workflow's jcodemunch keys (tool_surface "full", AI summaries, trusted home) and only
ever writes through `jcodemunch-mcp config set`."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "installer"), str(_ROOT / "hooks")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load():
    spec = importlib.util.spec_from_file_location("jcodemunch_config", _ROOT / "installer" / "jcodemunch_config.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


STOCK = """// jcodemunch-mcp configuration
{
  // "trusted_folders": [],
  "version": "1.108.319",
  "tool_surface": "counter",   // a trailing comment
  "url": "http://localhost:11434/v1",
  "extra_ignore_patterns": ["keep/**"],
  /* block
     comment */
  "max_index_files": 10000,
}
"""


@pytest.fixture
def jc(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("CODE_INDEX_PATH", str(tmp_path / "idx"))
    return _load()


def test_load_jsonc_strips_comments_and_trailing_commas_not_urls(jc):
    data = jc.load_jsonc(STOCK)
    assert data["tool_surface"] == "counter"
    assert data["url"] == "http://localhost:11434/v1"
    assert "trusted_folders" not in data


def test_required_expands_home_and_pins_full_surface(jc):
    req = jc.required()
    assert req["tool_surface"] == "full"
    assert str(Path.home()) in req["trusted_folders"]
    assert req["use_ai_summaries"] is True


def test_changes_set_scalars_and_union_lists_keeping_extras(jc):
    req = {"tool_surface": "full", "extra_ignore_patterns": ["a/**"], "max_index_files": 10000}
    todo = jc.changes(jc.load_jsonc(STOCK), req)
    assert todo == {"tool_surface": "full", "extra_ignore_patterns": ["keep/**", "a/**"]}
    assert jc.changes({"tool_surface": "full", "extra_ignore_patterns": ["a/**", "x"],
                       "max_index_files": 10000}, req) == {}


def test_a_map_keeps_the_users_entries_and_the_tool_list_is_exactly_ours(jc):
    """A shorter list has to reach machines that got the longer one, or its cost never goes down."""
    req = {"extra_extensions": {".pyi": "python", ".zsh": "bash"}, "tool_tier_bundles": {"core": ["a", "b"]}}
    have = {"extra_extensions": {".zsh": "text", ".mine": "go"}, "tool_tier_bundles": {"core": ["a", "b", "c"]}}
    todo = jc.changes(have, req)
    assert todo == {"extra_extensions": {".zsh": "text", ".mine": "go", ".pyi": "python"}, "tool_tier_bundles": {"core": ["a", "b"]}}
    assert jc.changes({**have, **todo}, req) == {}


def test_search_by_meaning_is_told_where_agents_read_it_beside_the_users_own_texts(jc):
    """The short tool list leaves out `semantic`, `semantic_only` and `semantic_weight`, so no agent used them."""
    want = {"descriptions": jc.required()["descriptions"]}
    assert all(word in want["descriptions"]["search_symbols"]["query"] for word in ("semantic=true", "semantic_only", "semantic_weight"))
    theirs = {"descriptions": {"search_symbols": {"debug": ""}, "find_importers": "mine", "_shared": {"repo": ""}}}
    todo = jc.changes(theirs, want)["descriptions"]
    assert todo["search_symbols"] == {"debug": "", **want["descriptions"]["search_symbols"]} and todo["find_importers"] == "mine" and todo["_shared"] == {"repo": ""}
    assert jc.changes({"descriptions": todo}, want) == {}
    assert jc.changes({"descriptions": {"search_symbols": {"query": "their words"}}}, want) == {}
    assert jc.changes({"descriptions": {"search_symbols": "their whole text"}}, want) == {}


REAL = shutil.which("jcodemunch-mcp")


@pytest.mark.skipif(not REAL, reason="jcodemunch is not installed")
def test_the_real_server_publishes_the_sentence_and_keeps_its_short_list(jc, tmp_path):
    assert jc.configure()[1].startswith("OK")
    assert jc.gaps() == []
    server = subprocess.Popen([REAL], cwd=tmp_path, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8")
    try:
        for row in ({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
                    {"method": "notifications/initialized", "params": {}}, {"id": 2, "method": "tools/list", "params": {}}):
            server.stdin.write(json.dumps({"jsonrpc": "2.0", **row}) + "\n")
            server.stdin.flush()
        while (row := json.loads(server.stdout.readline())).get("id") != 2:
            pass
    finally:
        server.kill()
        server.communicate()
    listed = next(t for t in row["result"]["tools"] if t["name"] == "search_symbols")["inputSchema"]["properties"]
    assert "semantic_only=true" in listed["query"]["description"] and "semantic" not in listed


def test_gaps_none_when_absent_and_lists_keys_off(jc):
    assert jc.gaps() is None
    p = jc.config_path()
    p.parent.mkdir(parents=True)
    p.write_text(STOCK, encoding="utf-8")
    assert "tool_surface" in jc.gaps() and "trusted_folders" in jc.gaps()


def test_configure_sets_only_off_keys_via_cli_with_backup(jc, monkeypatch):
    p = jc.config_path()
    p.parent.mkdir(parents=True)
    p.write_text(STOCK, encoding="utf-8")
    calls = []
    monkeypatch.setattr(jc.shutil, "which", lambda name: "/fake/jcodemunch-mcp")
    monkeypatch.setattr(jc.plat, "run", lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    name, status = jc.configure()
    assert name == "jcodemunch-config" and status.startswith("OK")
    keys = {c[3]: json.loads(c[4]) for c in calls if c[1:3] == ["config", "set"]}
    assert keys["tool_surface"] == "full"
    assert keys["trusted_folders"] == [str(Path.home())]
    assert "max_index_files" in keys and "version" not in keys
    assert p.with_name(p.name + ".bak-installer").read_text(encoding="utf-8") == STOCK


def test_configure_dry_run_and_missing_binary_never_write(jc, monkeypatch):
    monkeypatch.setattr(jc.plat, "run", lambda *a, **k: pytest.fail("must not run"))
    monkeypatch.setattr(jc.shutil, "which", lambda name: None)
    assert jc.configure()[1].startswith("SKIP")
    monkeypatch.setattr(jc.shutil, "which", lambda name: "/fake/jcodemunch-mcp")
    p = jc.config_path()
    p.parent.mkdir(parents=True)
    p.write_text(STOCK, encoding="utf-8")
    assert jc.configure(dry_run=True)[1].startswith("WOULD-SET")


def _fake_index(jc, name: str, source_root: str) -> None:
    import sqlite3
    idx = jc.config_path().parent
    idx.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(idx / f"local-{name}.db"))
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.executemany("INSERT INTO meta VALUES (?, ?)",
                     [("repo", f"local/{name}"), ("source_root", source_root)])
    conn.commit()
    conn.close()


def test_home_rooted_index_is_a_gap_and_gets_deleted(jc, monkeypatch):
    """An index rooted at $HOME swallows every repo below it without its own index
    (identity 'respects existing index'), so the probe never finds a per-repo db."""
    _fake_index(jc, "someone", str(Path.home()))
    _fake_index(jc, "proj", str(Path.home() / "code" / "proj"))
    assert jc.home_indexes() == ["local/someone"]
    p = jc.config_path()
    p.write_text(STOCK, encoding="utf-8")
    assert "home-index:local/someone" in jc.gaps()
    calls = []
    monkeypatch.setattr(jc.shutil, "which", lambda name: "/fake/jcodemunch-mcp")
    monkeypatch.setattr(jc.plat, "run", lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    jc.configure()
    assert [c for c in calls if c[1] == "delete-index"] == [["/fake/jcodemunch-mcp", "delete-index", "local/someone"]]


def test_graphify_output_is_never_indexed(jc):
    assert "**/graphify-out/**" in jc.required()["extra_ignore_patterns"]
