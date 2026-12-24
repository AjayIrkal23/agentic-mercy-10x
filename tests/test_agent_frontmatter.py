"""The agent files: what Claude Code reads from them is valid, small and points only at things that exist."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hooks"))
from lib import model_mode  # noqa: E402

AGENTS = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "agents").glob("*.md"))
          if p.name not in ("CLAUDE.md", "AGENTS.md")}
POLICY = json.loads((ROOT / "hooks/model-policy.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((ROOT / "installer/manifest.json").read_text(encoding="utf-8"))
NAMES = {"backend-implementor-specialist", "frontend-implementor-specialist", "implementation-engineer",
         "frontend-uiux-designer", "debug-detective", "planning-director", "researcher", "audit-specialist",
         "santa-reviewer", "security-sentinel", "qa-verifier", "release-engineer", "media-producer"}
# they judge and never repair; planning-director is not among them, because it corrects its own document round after round
REPORTERS = {"researcher", "audit-specialist", "santa-reviewer", "security-sentinel", "qa-verifier"}
# Claude Code 2.1.354 ignores an unknown field without a word
FIELDS = {"name", "description", "tools", "disallowedTools", "model", "permissionMode", "autoCompactWindow", "skills",
          "mcpServers", "hooks", "memory", "background", "omitClaudeMd", "effort", "isolation", "color", "initialPrompt"}
NATIVE = {"Bash", "Read", "Edit", "Write", "Skill", "ToolSearch", "SendMessage", "Monitor", "TaskStop", "LSP", "WebFetch",
          "WebSearch"}
# tool names are case sensitive and the connector is seen under both spellings, so a list or a denial names both
SPELLINGS = ("claude_ai_Higgsfield", "claude_ai_higgsfield")
# servers that are no part of the package: claude.ai connectors and per-project database servers
OUTSIDE = {*SPELLINGS, "supabase", "mongodb"}
MAX_PRELOAD_BYTES = 20_000


def fields(name: str) -> dict[str, str]:
    head = AGENTS[name].split("\n---\n", 1)[0].removeprefix("---\n")
    return dict(re.findall(r"^(\w+): (.+)$", head, re.M))


def body(name: str) -> str:
    return AGENTS[name].split("\n---\n", 1)[1]


def items(value: str) -> list[str]:
    return [x.strip() for x in value.strip("[]").split(",") if x.strip()]


def description(name: str) -> str:
    raw = fields(name)["description"]
    assert raw[0] == raw[-1] == "'" and "'" not in raw[1:-1].replace("''", ""), f"{name}: one single-quoted YAML line"
    return raw[1:-1].replace("''", "'")


def skill_file(skill: str) -> Path | None:
    if ":" not in skill:
        return ROOT / "skills" / skill / "SKILL.md"
    shipped = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("installer/manifest.json", "settings.template.json"))
    assert f'"{skill.split(":")[0]}@' in shipped, f"{skill}: the package does not install this plugin"
    return None


def test_the_thirteen_agents():
    assert set(AGENTS) == NAMES
    assert all(fields(n)["name"] == n for n in NAMES)


@pytest.mark.parametrize("name", sorted(NAMES))
def test_every_field_is_one_that_claude_code_reads(name):
    head = AGENTS[name].split("\n---\n", 1)[0].removeprefix("---\n")
    assert len(fields(name)) == len(head.splitlines())  # one line per field, nothing left over
    assert set(fields(name)) <= FIELDS  # and no maxTurns: a cap ended one run in seven and looked like success
    assert "mcpServers" not in fields(name) and "memory" not in fields(name)


@pytest.mark.parametrize("name", sorted(NAMES))
def test_model_and_effort_are_the_ones_of_the_policy(name):
    role = POLICY["roles"][name]
    assert (fields(name)["model"], fields(name)["effort"]) == tuple(model_mode.cell(POLICY, "ultra", role))


@pytest.mark.parametrize("name", sorted(NAMES))
def test_the_description_says_when_to_use_it(name):
    text = description(name)
    assert len(text) <= 350 and "se proactively" in text
    assert "<example>" not in text and "/invoke" not in text


@pytest.mark.parametrize("name", sorted(NAMES))
def test_tools_are_named_in_a_form_that_resolves(name):
    tools = items(fields(name).get("tools") or fields(name)["disallowedTools"])
    servers = {s["name"] for s in MANIFEST["mcp_servers"]} | OUTSIDE
    for tool in tools:
        if tool in NATIVE | {"Agent", "Workflow", "NotebookEdit"}:
            continue
        # `mcp__server`, `mcp__server__*` or a full name; `mcp__serv*` and `mcp__server__get_*` match nothing (tried)
        m = re.fullmatch(r"mcp__([\w-]+?)(?:__([\w-]+|\*))?", tool)
        assert m and m.group(1) in servers, tool
    assert len(tools) == len(set(tools))


@pytest.mark.parametrize("name", sorted(NAMES))
def test_a_connector_is_named_in_both_spellings(name):
    """With one spelling a maker gets no tools under the other, and the deploy agent keeps the paid ones."""
    for field in ("tools", "disallowedTools"):
        named = items(fields(name).get(field, ""))
        one, other = ({t.replace(s, "") for t in named if s in t} for s in SPELLINGS)
        assert one == other, field


def test_only_the_main_session_starts_agents():
    for name in NAMES:
        f = fields(name)
        assert "Agent" not in items(f.get("tools", "")) and ("tools" in f or "Agent" in items(f["disallowedTools"])), name


def test_agents_that_report_cannot_edit():
    for name in REPORTERS:
        assert "Edit" not in items(fields(name)["tools"]), name
    assert {n for n in NAMES if fields(n).get("omitClaudeMd") == "true"} == REPORTERS  # what they need stands in the brief


@pytest.mark.parametrize("name", sorted(NAMES))
def test_preloaded_skills_exist_and_really_load(name):
    for skill in items(fields(name).get("skills", "")):
        path = skill_file(skill)
        if path is None:
            continue
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^paths:", text.split("\n---", 1)[0], re.M), f"{skill}: a skill with `paths:` is not preloaded"
        assert len(text.encode("utf-8")) <= MAX_PRELOAD_BYTES, skill


def test_the_structure_rules_reach_the_implementors():
    backend, frontend = (set(items(fields(n)["skills"])) for n in
                         ("backend-implementor-specialist", "frontend-implementor-specialist"))
    assert {"backend-standards-always-follow", "service-layer-standards", "backend-api-standards", "backend-error-handling",
            "api-contract-standards", "project-reference-linkage"} <= backend
    assert {"frontend-standards-always-follow", "frontend-structure-standards", "frontend-response-handling",
            "frontend-server-data-patterns", "project-reference-linkage"} <= frontend


@pytest.mark.parametrize("name", sorted(NAMES))
def test_the_body_is_short_and_names_nothing_that_is_gone(name):
    text = body(name)
    assert 1000 <= len(text) <= 3700
    gone = {p.stem for p in (ROOT / "docs/archive").glob("*/agents/*.md")} - NAMES
    gone |= {p.name for p in (ROOT / "docs/archive").glob("*/skills/*") if not (ROOT / "skills" / p.name).is_dir()}
    assert not gone & set(re.findall(r"`([\w-]+)`", text + description(name)))
    for script in re.findall(r"~/\.claude/([\w./-]+\.py)", text):
        assert (ROOT / script).is_file(), script


def test_every_act_leads_to_an_agent_that_exists():
    table = re.findall(r"^\| (`.+?) \| (.+) \|$", (ROOT / "skills/invoke/SKILL.md").read_text(encoding="utf-8"), re.M)
    acts = {act for names, _ in table for act in re.findall(r"`(\w+)`", names)}
    typed = {p.parent.name.removeprefix("invoke-"): p.read_text(encoding="utf-8") for p in ROOT.glob("skills/invoke-*/SKILL.md")}
    assert set(typed) - {"session"} <= acts
    # visible to the model they would cost a listing line each; `invoke` stands for all of them
    assert all("disable-model-invocation: true" in text for text in typed.values())
    exists = NAMES | {p.name for p in (ROOT / "skills").iterdir()} | {p.stem for p in (ROOT / "workflows").glob("*.js")}
    for text in [who for _, who in table] + list(typed.values()):
        assert set(re.findall(r"`([\w-]+)`", text)) <= exists
