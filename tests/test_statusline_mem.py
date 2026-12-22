"""test_statusline_mem.py — scripts/statusline.py OOM-guard parts: seg_mem, plan tier, usage guard,
the session bridge and the ledger heartbeat."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from test_statusline import EPOCH, SCRIPT, cache, full_payload, repo, run  # noqa: F401 (fixtures)

ESC = "\x1b"


@pytest.fixture
def state(tmp_path):
    d = tmp_path / "state"
    d.mkdir()
    return d


def _mem(state, level="warn", age=0, **kv):
    (state / "mem-pressure.json").write_text(json.dumps({"schema": 1, "ts": time.time() - age, "level": level,
                                                         "mem_available_mb": 11210, "swap_free_pct": 1.2, **kv}),
                                             encoding="utf-8")


def _out(run, state, payload=None, **env):
    p = run(payload or {"model": {"display_name": "Opus 4.7"}, "effort": {"level": "xhigh"}},
            env={"CLAUDE_HOOK_STATE_DIR": str(state), **env})
    assert p.returncode == 0
    return p.stdout.decode()


def test_mem_segment(run, state):
    _mem(state)
    assert "mem 11G sw99%" in _out(run, state)


@pytest.mark.parametrize("level,code", [("crit", 203), ("warn", 220), ("ok", 78)])
def test_mem_colour(run, state, level, code):
    _mem(state, level)
    assert f"{ESC}[38;5;{code}mmem 11G" in _out(run, state, NO_COLOR=None)


def test_stale_unsupported_or_missing_hides(run, state):
    assert "mem " not in _out(run, state)
    _mem(state, age=40)
    assert "mem " not in _out(run, state)
    _mem(state, unsupported=True)
    assert "mem " not in _out(run, state)


def test_launch_caps_add_workflow_cap(run, state):
    _mem(state)
    (state / "launch-caps").mkdir()
    (state / "launch-caps" / f"{os.getpid()}.json").write_text(json.dumps({"workflow_agents": 4, "subagents": 5}),
                                                               encoding="utf-8")
    assert "mem 11G sw99% wf4" in _out(run, state)


@pytest.mark.parametrize("tier,suffix", [("ultra", " ultra"), ("pro", " pro"), ("max5", " max"),
                                         ("api", " api")])  # Anthropic's names since 2026-10-30
def test_plan_tier_suffix(run, state, tier, suffix):
    (state / "plan-tier.json").write_text(json.dumps({"schema": 1, "tier": tier}), encoding="utf-8")
    assert f"◆ Opus 4.7 (xhigh){suffix}" in _out(run, state)


def test_usage_guard_arrow(run, state):
    (state / "usage-guard.json").write_text(json.dumps({"schema": 1, "active": True}), encoding="utf-8")
    assert "◆ Opus 4.7 (xhigh) ↓" in _out(run, state)


def test_usage_guard_arrow_follows_the_same_reading(run, state):
    def pl(sid, pct, reset="2099-01-01T00:00:00Z"):
        return {"session_id": sid, "model": {"display_name": "Opus"},
                "rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": reset}}}
    assert "↓" in _out(run, state, pl("ug-1", 85))
    assert "↓" in _out(run, state, pl("ug-2", 65))  # an idle session of the same window knows less, not better
    assert "↓" not in _out(run, state, pl("ug-3", 5, "2099-01-01T05:00:00Z"))  # the next window


def test_bridge_written_and_throttled(run, state, repo):
    pl = {**full_payload(repo), "session_id": "sess-1"}
    _out(run, state, pl)
    path = state / "session-bridge" / "sess-1.json"
    b = json.loads(path.read_text(encoding="utf-8"))
    assert (b["context_pct"], b["cost_usd"], b["five_hour_pct"], b["five_hour_resets_at"]) == (42, 1.3649, 31, EPOCH)
    assert abs(b["ts"] - time.time()) < 30
    first = path.stat().st_mtime_ns
    _out(run, state, pl)
    assert path.stat().st_mtime_ns == first
    old = time.time() - 11
    os.utime(path, (old, old))
    _out(run, state, pl)
    assert path.stat().st_mtime_ns != int(old * 1e9)


def test_an_account_switch_drops_the_old_accounts_limit(run, state, tmp_path):
    # 2026-12-22: 97 % on the old account kept every agent on Sonnet after the owner logged in to a new one
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home), "USERPROFILE": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude")}

    def log_in(who):
        (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": who}}), encoding="utf-8")

    def show(pct, reset):
        path = state / "session-bridge" / "open.json"
        if path.exists():  # past the write throttle
            old = time.time() - 11
            os.utime(path, (old, old))
        return _out(run, state, {"session_id": "open", "model": {"display_name": "Opus"}, "rate_limits":
                                 {"seven_day": {"used_percentage": pct, "resets_at": reset}}}, **env)
    log_in("old")
    assert "↓" in show(97, "2099-01-01T00:00:00Z")
    log_in("new")
    assert "↓" not in show(97, "2099-01-01T00:00:00Z")  # still the old account's numbers on screen
    assert "↓" not in show(3, "2099-01-05T00:00:00Z")
    assert "↓" in show(95, "2099-01-05T00:00:00Z")  # the new account's own limit still counts


def test_heartbeat_refreshes_only_seen(run, state):
    (state / "live-sessions").mkdir()
    led = state / "live-sessions" / "sess-2.json"
    led.write_text(json.dumps({"sid": "sess-2", "pid": 1, "seen": 0, "started": 0, "cwd": "/x"}), encoding="utf-8")
    _out(run, state, {"session_id": "sess-2"})
    got = json.loads(led.read_text(encoding="utf-8"))
    assert got["seen"] > time.time() - 30 and {k: v for k, v in got.items() if k != "seen"} == \
        {"sid": "sess-2", "pid": 1, "started": 0, "cwd": "/x"}


def test_no_ledger_no_session_id_no_writes(run, state):
    _out(run, state, {"session_id": "sess-3"})
    assert not (state / "live-sessions").exists()
    _out(run, state, {"model": {"display_name": "x"}})
    assert [p.name for p in (state / "session-bridge").iterdir()] == ["sess-3.json"]


def test_warm_path_with_state_imports_nothing_heavy(run, state, repo, cache):
    _mem(state)
    pl = {**full_payload(repo), "session_id": "sess-4"}
    run(pl, env={"CLAUDE_HOOK_STATE_DIR": str(state)})
    base = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "COLUMNS")}
    base.update(CLAUDE_STATUSLINE_CACHE_DIR=str(cache), NO_COLOR="1", CLAUDE_HOOK_STATE_DIR=str(state))
    p = subprocess.run([sys.executable, "-X", "importtime", str(SCRIPT)], input=json.dumps(pl).encode(),
                       capture_output=True, env=base, cwd=str(repo), timeout=10)
    mods = {ln.rsplit("|", 1)[1].strip() for ln in p.stderr.decode("utf-8", "replace").splitlines()
            if ln.startswith("import time:") and "|" in ln}
    assert p.returncode == 0 and "mem 11G" in p.stdout.decode()
    assert not mods & {"hashlib", "tempfile", "subprocess"}


def test_columns_70_drops_mem_first(run, state, repo):
    _mem(state)
    out = _out(run, state, full_payload(repo), COLUMNS="70").strip()
    assert len(out) <= 70 and "mem " not in out and "⎇ main" in out and "$1.36" in out


@pytest.mark.parametrize("mode,shown", [
    ({"model": "opus", "scope": "only"}, "agents: opus only"),
    ({"model": "sonnet", "scope": "turn"}, "agents: sonnet"),
    ({"model": "opus", "scope": "project"}, "agents: opus (project)"),
    ({"model": "fable", "scope": "part", "parts": {"plan": "fable", "*": "opus"}}, "agents: fable plan, opus rest"),
    ({"model": "opus", "scope": "part", "among": ["sonnet", "opus"]}, "agents: sonnet or opus"),
    ({"model": None, "scope": "ban", "no": [{"model": "sonnet", "roles": ["*"], "task": False}]}, "agents: no sonnet"),
    ({"model": "opus", "scope": "only", "no": [{"model": "haiku", "roles": ["review"], "task": True}]}, "agents: opus only, no haiku (review)")])
def test_the_model_mode_in_force_is_shown(run, state, mode, shown):
    path = state / "model-modes" / "sessions" / "m-1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"active": mode}), encoding="utf-8")
    assert shown in _out(run, state, {"session_id": "m-1"})
    assert "agents:" not in _out(run, state, {"session_id": "m-2"})
    path.write_text(json.dumps({"active": None}), encoding="utf-8")
    assert "agents:" not in _out(run, state, {"session_id": "m-1"})
    path.write_text(json.dumps({"active": mode, "effort": {"level": "max", "own": None}}), encoding="utf-8")
    assert f"{shown}, max effort" in _out(run, state, {"session_id": "m-1"})
    assert "agents: max effort" in _out(run, state, {"session_id": "m-2", "effort": {"level": "max"}})


def test_a_model_above_his_plan_shows_what_really_runs(run, state):
    path = state / "model-modes" / "sessions" / "m-1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"active": {"model": "fable", "scope": "only"}}), encoding="utf-8")
    assert "agents: fable only" in _out(run, state, {"session_id": "m-1"}) and "→" not in _out(run, state, {"session_id": "m-1"})
    (state / "plan-tier.json").write_text(json.dumps({"schema": 1, "tier": "pro"}), encoding="utf-8")
    assert "agents: fable only → opus" in _out(run, state, {"session_id": "m-1"})


def test_context_shows_what_is_held_and_a_fresh_cache_miss_says_why(run, state):
    held = {"context_window": {"used_percentage": 42, "total_input_tokens": 168_400}}
    miss = {"last_miss_at": time.time() - 60, "last_miss_cause": {"causes": ["tools_changed"]}}
    assert "42% 168k" in _out(run, state, held)
    assert "cache miss tools changed" in _out(run, state, {**held, "prompt_cache": miss})
    assert "cache miss" not in _out(run, state, {**held, "prompt_cache": {**miss, "last_miss_at": time.time() - 7200}})
