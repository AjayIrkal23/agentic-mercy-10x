"""The CI file: what it starts exists, nothing in it can be moved under us, and every supported system is in it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_actions_are_pinned_to_commits_and_the_token_can_only_read():
    uses = re.findall(r"uses: (\S+)", CI)
    assert uses and all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", u) for u in uses)
    assert re.search(r"(?m)^permissions:\n  contents: read$", CI)
    assert CI.count("persist-credentials: false") == CI.count("actions/checkout@")
    assert "secrets." not in CI and "pull_request_target" not in CI


def test_every_script_it_starts_is_there():
    names = set(re.findall(r"(?:python|File|\./|\.\\)\s?\.?\\?((?:scripts/|hooks/)?[\w-]+\.(?:py|sh|ps1|cmd))", CI))
    assert {"scripts/bump_tools.py", "install.sh", "install.ps1"} <= names
    assert not [n for n in names if not (ROOT / n).is_file()]


def test_all_three_systems_run_the_tests_on_named_images():
    images = set(re.findall(r"os: ([\w.-]+)", CI)) - {"["}
    assert {"ubuntu-24.04", "windows-2025", "macos-26", "macos-26-intel"} <= images
    assert "-latest" not in CI  # an image that changes by itself breaks a build nobody touched
