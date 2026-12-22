"""What loads in every session stays small. The real total is read from transcripts (scripts/context_cost.py); these limits
stop the package's own share from growing back."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _mod():
    spec = importlib.util.spec_from_file_location("context_cost", ROOT / "scripts" / "context_cost.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _front(path: Path) -> str:
    m = re.match(r"^---\s*\n(.*?)\n---", path.read_text(encoding="utf-8"), re.S)
    return m.group(1) if m else ""


def _field(front: str, name: str) -> str:
    m = re.search(rf"^{name}:\s*(.*(?:\n[ \t]+.*)*)", front, re.M)
    return " ".join(m.group(1).split()).strip("\"'|> ") if m else ""


def test_always_on_text_is_one_short_file():
    assert _mod().always_on(ROOT) <= 7400
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert re.findall(r"^@(\S+)", text, re.M) == ["CLAUDE.machines.local.md"], "no skill bodies are imported"


def test_every_rule_file_loads_by_path():
    for p in (ROOT / "rules").glob("*.md"):
        assert re.search(r"^paths:", _front(p), re.M), p.name


def test_agent_descriptions_are_short():
    sizes = {p.name: len(_field(_front(p), "description")) for p in (ROOT / "agents").glob("*.md") if _front(p)}
    assert sizes and max(sizes.values()) <= 500 and sum(sizes.values()) <= 6000, sizes


def test_skill_listing_stays_within_its_budget():
    """100 entries and 40,000 characters are what Claude Code shows in full by default at a 1M window."""
    names_only = json.loads((ROOT / "settings.template.json").read_text(encoding="utf-8")).get("skillOverrides", {})
    total = 0
    for p in (ROOT / "skills").glob("*/SKILL.md"):
        front = _front(p)
        if re.search(r"^disable-model-invocation:\s*true", front, re.M):
            continue
        name = p.parent.name
        total += len(name) + 4
        if names_only.get(name) != "name-only":
            total += len(_field(front, "description")) + len(_field(front, "when_to_use"))
    assert total <= 30000, total  # leaves 10,000 for plugins and built-in skills


def test_first_request_reader(tmp_path):
    mod = _mod()
    session = tmp_path / "-home-x-shop" / "s1.jsonl"
    agent = tmp_path / "-home-x-shop" / "s1" / "subagents" / "agent-1.jsonl"
    agent.parent.mkdir(parents=True)
    row = {"type": "assistant", "message": {"model": "m", "usage": {"input_tokens": 2, "cache_creation_input_tokens": 90,
                                                                  "cache_read_input_tokens": 8}}}
    for p in (session, agent):
        p.write_text('{"type":"user"}\n' + json.dumps(row) + "\n" + json.dumps(row) + "\n", encoding="utf-8")
    agent.with_name("agent-1.meta.json").write_text('{"agentType": "qa-verifier"}', encoding="utf-8")
    assert dict(mod.collect(tmp_path, 1)) == {"session shop": [100], "agent qa-verifier": [100]}
