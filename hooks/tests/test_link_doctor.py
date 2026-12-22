"""hooks/tools/link-doctor.py: a dead hook never passes. The dispatcher skips a crashed link, so this is the only place that shows it."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]


@pytest.fixture
def ld():
    spec = importlib.util.spec_from_file_location("ld", HOOKS / "tools" / "link-doctor.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _status(ld, tmp_path, monkeypatch, event: str, bodies: dict) -> dict:
    links = []
    for name, body in bodies.items():
        script = tmp_path / f"{name}.py"
        if body is not None:
            script.write_text(body, encoding="utf-8")
        links.append({"id": name, "cmd": ["{PY}", str(script)]})
    cfg = tmp_path / "dispatch.config.json"
    cfg.write_text(json.dumps({"chains": {event: links}}), encoding="utf-8")
    monkeypatch.setattr(ld, "_CONFIG", cfg)
    passed, failed, rows = ld.run_doctor()
    assert passed + failed == len(rows)
    return {lid: status for _ev, lid, status, _ms in rows}


def test_broken_links_fail_and_noise_on_stderr_does_not(ld, tmp_path, monkeypatch):
    st = _status(ld, tmp_path, monkeypatch, "stop", {
        "ok": "import sys; sys.stderr.write('noise'); print('{}')\n",
        "silent": "",
        "crash": "raise RuntimeError('boom')\n",
        "seven": "import sys; print('{}'); sys.exit(7)\n",
        "half": "print('{\"decision\": ')\n",
        "gone": None,
    })
    assert st == {"ok": "PASS", "silent": "PASS", "crash": "FAIL(rc=1)", "seven": "FAIL(rc=7)", "half": "FAIL(bad-json)",
                  "gone": "FAIL(missing-script)"}


def test_plain_text_passes_only_where_the_dispatcher_hands_it_on(ld, tmp_path, monkeypatch):
    text = {"text": "print('a fact')\n"}
    assert _status(ld, tmp_path, monkeypatch, "session-start", text) == {"text": "PASS"}
    assert _status(ld, tmp_path, monkeypatch, "session-end", text)["text"].startswith("FAIL")


def test_an_empty_list_is_not_healthy(ld, tmp_path, monkeypatch):
    assert _status(ld, tmp_path, monkeypatch, "stop", {}) == {"-": "FAIL(no links)"}


def test_probes_get_the_official_event_name_and_no_live_state(ld, tmp_path, monkeypatch):
    for var in ("CLAUDE_HOOK_STATE_DIR", "CLAUDE_HOOK_TELEMETRY_DIR", "CLAUDE_HOOK_DOTSTATE_DIR"):
        monkeypatch.delenv(var, raising=False)
    env = ld._child_env(str(tmp_path))
    assert env["CLAUDE_HOOK_DOCTOR"] == "1" and env["CLAUDE_HOOK_STATE_DIR"].startswith(str(tmp_path))
    p = ld._payload_for("pre-tool-use", {"tools": "Write|Edit"})
    assert (p["hook_event_name"], p["tool_name"]) == ("PreToolUse", "Write")
    assert ld._payload_for("stop-failure", {})["error"] == "rate_limit"
