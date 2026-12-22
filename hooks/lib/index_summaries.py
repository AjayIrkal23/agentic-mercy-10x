"""index_summaries.py: one sentence per function and class of a finished symbol index, written by the owner's ollama. The search
then also finds words that neither the name nor the signature holds.

Optional and last: nothing waits for it. Without an answering ollama, or with `use_ai_summaries` off or another provider in the
tool's own config, nothing happens. It is saved every few minutes, so it can end at any point; a repository of 28,000 files takes
hours. Constants, types and fields are left out: their name and value say it already, and they are three quarters of all symbols.

The file runs twice: imported by index_build.py, and as a script in jcodemunch's own Python, the only one that can import the tool.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from pathlib import Path

SLICE_S = 300  # then it saves; every running server reads its index again after that
CHUNK = 120    # symbols; twelve requests, four at a time. 45 s with a graphics card, some minutes without one
FEW = 20       # so many symbols in a row without an answer mean that the model is gone, not that they are difficult
# What the engine writes when it has no better idea, and what it looks like: `signature_fallback` in its batch_summarize.py.
PENDING = """FROM symbols WHERE kind IN ('function', 'method', 'class') AND COALESCE(docstring, '') = '' AND COALESCE(summary, '') IN
    ('', CASE kind WHEN 'class' THEN 'Class ' || name ELSE substr(signature, 1, 120) END) AND rowid > ?"""


def run(root: Path, folder: str, stop) -> str:
    """Write the missing sentences in the index of `folder` until all are there or `stop()` says that something else is to do."""
    from . import index_symbols as sym
    from . import platform as plat
    from . import tool_env
    from .index_docs import answers
    from .index_run import engine, server_env
    db, python, url = sym.db_of(root / folder), tool_env.python_of("jcodemunch-mcp", "jcodemunch-mcp", "jcodemunch_mcp"), plat.ollama_url()
    if db is None or python is None:
        return ""
    # A small model leaves some out every time; the number is kept, so that they alone start no new run.
    if sym.read(db, f"SELECT count(*) {PENDING}", 0)[0][0] <= sym.notes(root, folder).get("no_sentence", 0) or not answers(url):
        return ""
    env = server_env("jcodemunch", OPENAI_API_BASE=f"{url}/v1", OPENAI_API_KEY="ollama", JCODEMUNCH_ALLOW_REMOTE_SUMMARIZER="1")
    after, written = 0, 0
    while after is not None:
        if stop():
            return f"stopped for other work, {written} written"
        said = json.loads(engine("summaries", [python, "-I", __file__, str(db), str(after)], env, 300, lane="summaries", wait=0))
        if said is None:
            return ""
        after, written = said["last"], written + said["written"]
        if said["silent"]:
            return f"the model did not answer, {written} written"
    sym.note(root, folder, no_sentence=sym.read(db, f"SELECT count(*) {PENDING}", 0)[0][0])
    return f"done, {written} written"


def write_slice(db: str, after: int) -> "dict | None":
    """{"written": new sentences, "last": the row to go on after, None at the end, "silent": the model is gone}, or None when the
    tool's config has no summaries or a provider that costs money. Runs in the engine's Python."""
    from jcodemunch_mcp.parser.symbols import Symbol
    from jcodemunch_mcp.storage import IndexStore
    from jcodemunch_mcp.summarizer import batch_summarize as bs
    conn = sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True)
    rows = conn.execute(f"SELECT rowid, id, file, name, qualified_name, kind, language, signature, content_hash {PENDING} ORDER BY rowid LIMIT 5000",
                        (after,)).fetchall()
    meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('repo', 'source_root')"))
    conn.close()
    if bs._named_provider(repo=meta["source_root"]) != "openai":
        return None
    begin, new, last, silent = time.monotonic(), {}, None, False
    for i in range(0, len(rows), CHUNK):
        part = [Symbol(id=s, file=f, name=n, qualified_name=q or n, kind=k, language=la or "", signature=sig or "", content_hash=h or "")
                for _row, s, f, n, q, k, la, sig, h in rows[i:i + CHUNK]]
        report: dict = {}
        done = bs.summarize_symbols(part, use_ai=True, repo=meta["source_root"], report=report)
        failed = {s.id for s in part} if "provider_unavailable" in report else set(report.get("provider_failed") or ())
        new.update({s.id: (s.summary, s.content_hash) for s in done if s.id not in failed})
        silent = len(failed) == len(part) >= FEW
        last = rows[min(i + CHUNK, len(rows)) - 1][0]
        if silent or time.monotonic() - begin > SLICE_S:
            break
    else:
        last = last if len(rows) == 5000 else None
    written = IndexStore(base_path=os.path.dirname(db)).update_symbol_summaries(*meta["repo"].split("/", 1), new) if new else 0
    return {"written": written, "last": last, "silent": silent}


if __name__ == "__main__":
    print(json.dumps(write_slice(sys.argv[1], int(sys.argv[2]))))
