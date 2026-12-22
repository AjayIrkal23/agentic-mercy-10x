"""lib/oomguard_config.py: what the user may change about the memory guard, and that a broken file changes nothing."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import oomguard_config as ogc  # noqa: E402

READERS = ("restore_enabled", "linger_wanted", "shed_mode", "kill_policy", "protected_extra", "victims_extra", "tiers_override")
DEFAULTS = [True, True, "own-builders", {"enabled": True}, [], [], {}]


def said(tmp_path, data):
    path = tmp_path / "oomguard.local.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return [getattr(ogc, name)(path) for name in READERS]


@pytest.mark.parametrize("data", ["{not json", "[1,2]", "null", "", {}, {
    "restore_enabled": "no", "linger": 0, "shed_mode": "everything", "kill_policy": "off", "protected_extra": "ollama", "victims_extra": {}, "tiers": "off"}])
def test_a_broken_file_or_value_gives_the_default(tmp_path, data):
    assert said(tmp_path, data) == DEFAULTS


def test_no_file_gives_the_default(tmp_path):
    assert [getattr(ogc, name)(tmp_path / "absent.json") for name in READERS] == DEFAULTS


def test_what_he_wrote_counts(tmp_path, monkeypatch):
    data = {"restore_enabled": False, "linger": False, "shed_mode": "known-heavy", "kill_policy": {"enabled": False, "idle_min": 5, "junk": 1},
            "protected_extra": ["ollama", " "], "victims_extra": ["mongod"],
            "tiers": {"warn": {"mem_available_mb": 5000, "psi": "high", "x": True}, "crit": {"mem_available_mb": 2000.0}, "junk": {"a": 1}}}
    assert said(tmp_path, data) == [False, False, "known-heavy", {"enabled": False, "idle_min": 5}, ["ollama"], ["mongod"],
                                    {"warn": {"mem_available_mb": 5000}, "crit": {"mem_available_mb": 2000}}]
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert ogc.shed_mode() == "known-heavy"  # the file beside the settings is the one that is read
