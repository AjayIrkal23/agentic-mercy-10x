"""model-policy.json is complete, says nothing that nobody reads, and agrees with the agent files and the settings."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1]
ROOT = HOOKS.parent
sys.path.insert(0, str(HOOKS))
from lib import model_mode as M  # noqa: E402

POLICY = json.loads((HOOKS / "model-policy.json").read_text(encoding="utf-8"))
ROLES = {*POLICY["roles"].values(), "default"}
TIERS = ("ultra", "max5", "pro", "api")


def test_every_plan_answers_for_every_role():
    for tier in TIERS:
        block = M.tier_block(POLICY, tier)
        assert set(block["roles"]) == ROLES and set(block["critical"]) <= ROLES and set(block["retry"]) <= {*ROLES, "*"}
        for column in ("roles", "critical", "retry"):
            for role, value in block[column].items():
                model, effort = value.split("/")
                assert model in M.MODES and M._low(model, block["ceiling"]) == model, (tier, role)
                # on the largest plan he wants `xhigh` for every agent; on the others nothing is above high, because it cost double for a point or two
                assert effort == "xhigh" if tier == "ultra" else effort in ("low", "medium", "high"), (tier, role)
                assert model != POLICY["owner_only"], (tier, role)


def test_only_the_largest_plan_has_a_level_that_nothing_but_his_words_goes_below():
    assert {tier: M.least_effort(POLICY, tier) for tier in TIERS} == {"ultra": "xhigh", "max5": None, "pro": None, "api": None}


def test_a_failure_or_critical_work_never_gets_a_weaker_model():
    for tier in TIERS:
        for role in ROLES:
            base = M.cell(POLICY, tier, role)[0]
            for column in ("critical", "retry"):
                raised = M.cell(POLICY, tier, role, column)
                assert raised is None or M._low(base, raised[0]) == base, (tier, role, column)


def test_the_agent_files_repeat_the_ultra_column():
    """Claude Code falls back to them when no hook answers."""
    for path in sorted((ROOT / "agents").glob("*.md")):
        head = path.read_text(encoding="utf-8").split("\n---", 1)[0]
        said = dict(re.findall(r"^(name|model|effort): *(\S+)", head, re.M))
        if "name" in said and "model" in said:
            assert said["name"].lower() in POLICY["roles"], f"{path.name} has no role"
            assert (said["model"], said.get("effort")) == M.cell(POLICY, "ultra", POLICY["roles"][said["name"].lower()]), path.name


def test_the_file_holds_no_key_that_nobody_reads():
    readers = "".join((ROOT / p).read_text(encoding="utf-8") for p in (
        "hooks/lib/model_mode.py", "hooks/lib/task_score.py", "hooks/lib/usage_guard.py", "hooks/lib/plan_tier.py",
        "hooks/lib/workflow_script.py", "hooks/workflow-model-guard.py", "mods/mercy/hooks/lib/modelcaps.ts"))
    keys = {*POLICY, *POLICY["tiers"]["ultra"], *POLICY["critical"], *POLICY["usage_guard"]} - {"version"}
    assert not [k for k in keys if not k.startswith("_") and f'"{k}"' not in readers and f"'{k}'" not in readers and f".{k}" not in readers]


def test_the_expressions_mean_the_same_in_javascript():
    for name, rx in POLICY["critical"].items():
        if isinstance(rx, str):
            assert rx.isascii() and not re.search(r"\(\?(?!:)", rx), name  # no look-around, flags or names
            re.compile(rx, re.I | re.A)
