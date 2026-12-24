"""What version 5 wrote by itself is not the user's choice and does not come to version 6 (`test_settings_files.py` holds the rest)."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CAP, SUB, FLOW = "CLAUDE_CODE_TOOL_MEMORY_LIMIT", "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS", "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS"
SEEDED = {CAP: "27904M", SUB: "6", FLOW: "5"}  # what 5.4.0 computed for the 32,000 MB of `box`


@pytest.fixture
def system(box, monkeypatch):
    def become(name):
        import detect
        monkeypatch.setattr(detect, "os_name", lambda: name)
        return box
    return become


@pytest.mark.parametrize("own", [{}, {SUB: "3"}])  # nothing, or one of the three set by hand since
def test_the_limits_version_5_seeded_make_way_for_those_of_today(system, own):
    box = system("linux")
    import render
    overlay = {"env": {**SEEDED, **own, "MINE": "1"}}
    box.v5(env=overlay["env"])
    box.put("settings.user.json", overlay)
    box.install()
    box.install()
    today = {**render.machine_limits(32000, os.cpu_count() or 0), **own}
    assert box.read("settings.user.json")["env"] == {**own, "MINE": "1"}
    assert {k: box.read()["env"][k] for k in SEEDED} == {k: today[k] for k in SEEDED} and box.read()["env"]["MINE"] == "1"
    assert any(SEEDED[CAP] in f.read_text(encoding="utf-8") for f in box.claude.glob("settings.user.json.bak-*")), "no way back"


def test_where_version_5_seeded_nothing_the_values_are_the_users(system):
    box = system("darwin")
    box.v5(env=SEEDED)
    box.put("settings.user.json", {"env": SEEDED})
    box.install()
    assert box.read("settings.user.json")["env"] == SEEDED and SEEDED.items() <= box.read()["env"].items()


def test_a_machine_that_moved_to_6_before_the_limits_left_loses_them_once(system):
    box = system("linux")
    import receipt
    import render
    box.v5(env=SEEDED)
    box.put("settings.user.json", {"env": SEEDED, "model": "opus"})
    render.write(box.claude / "settings.template.json", box.claude / "settings.user.json", box.claude / "settings.json")  # as 6.0.x left it
    receipt.add("came-from", "v5")  # which 6.0.0 and later noted
    box.install()
    today = render.machine_limits(32000, os.cpu_count() or 0)
    assert box.read("settings.user.json") == {"env": {}, "model": "opus"} and {k: box.read()["env"][k] for k in SEEDED} == {k: today[k] for k in SEEDED}
    assert any(SEEDED[CAP] in f.read_text(encoding="utf-8") for f in box.claude.glob("settings.user.json.bak-*")), "no way back"
    box.put("settings.user.json", {"env": SEEDED})  # set by hand since: the user's from now on
    box.install()
    assert box.read("settings.user.json")["env"] == SEEDED and SEEDED.items() <= box.read()["env"].items()


def test_a_model_set_back_to_default_does_not_come_back(box):
    """`/model` -> Default takes the key out of settings.json, and version 5 left it out although its own overlay still named a model."""
    box.v5()
    box.put("settings.user.json", {"model": "opus"})
    box.install()
    box.install()
    assert "model" not in box.read() and "model" not in box.read("settings.user.json")


def test_a_model_that_version_5_had_in_use_stays(box):
    box.v5(model="opus")
    box.put("settings.user.json", {"model": "opus"})
    box.install()
    assert box.read()["model"] == box.read("settings.user.json")["model"] == "opus"


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="only a checkout has something to commit")
@pytest.mark.parametrize("name", ["settings.json", "settings.user.json", "settings.json.pre-install"])
def test_a_settings_file_with_keys_cannot_be_committed_by_accident(name):
    assert subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "--no-index", name], check=False).returncode == 0
