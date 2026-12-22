"""lib/plan_tier.py + hooks/plan-tier-detect.py: plan-tier detection from fixture credentials (never
the machine's), the state file, the notice line, render overrides, ceilings, and the guarantee that no
token fragment reaches the state file, stdout, stderr or telemetry (MERGE-PLAN R3.3)."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "plan-tier"
HOOK = str(ROOT / "hooks" / "plan-tier-detect.py")
sys.path.insert(0, str(ROOT / "hooks"))
from lib import plan_tier as PT  # noqa: E402

FRAGMENTS = ("FAKE-ACCESS", "FAKE-REFRESH", "NOT-A-TOKEN", "accessToken", "refreshToken", "oken")


@pytest.mark.parametrize("case,tier,source", [
    ("pro", "pro", "credentials"), ("max5", "max5", "credentials"), ("max20", "ultra", "credentials"),
    ("max-unknown", "max5", "credentials"), ("team", "api", "credentials"),
    ("fallback", "max5", "claude.json"), ("missing", "api", "none"), ("malformed", "api", "none")])
def test_detect_maps_fixtures(case, tier, source):
    d = PT.detect(FIX / case)
    assert (d["tier"], d["source"], d["schema"]) == (tier, source, 1) and d["detected_at"] > 0


@pytest.mark.parametrize("sub,rate,tier", [
    ("max", "default_claude_max_20x", "ultra"),   # Ultra (former Max 20x): Claude Code 2.1.330 still says max/_20x
    ("max", "default_claude_ultra", "ultra"),     # a future rate tier naming ultra
    ("ultra", None, "ultra"), ("max", "default_claude_max_5x", "max5"), ("Max", "DEFAULT_CLAUDE_MAX_20X", "ultra"),
    ("pro", "default_claude_ultra", "pro"), ("team", "default_claude_max_20x", "api"), (None, None, None)])
def test_map_names_the_ultra_tier(sub, rate, tier):
    assert PT._map(sub, rate) == tier


@pytest.mark.parametrize("account,tier", [
    ({"organizationType": "claude_pro", "planDisplayName": "Pro", "organizationRateLimitTier": "default_claude_ai"}, "pro"),
    ({"organizationType": "claude_max", "planDisplayName": "Max", "organizationRateLimitTier": "default_claude_max_5x"}, "max5"),
    ({"organizationType": "claude_max", "planDisplayName": "Ultra", "organizationRateLimitTier": "default_claude_max_20x"}, "ultra"),
    ({"organizationType": "claude_team", "planDisplayName": "Team", "organizationRateLimitTier": "default_claude_max_5x"}, "api"),
    ({"organizationType": "claude_enterprise"}, "api"), ({"organizationRateLimitTier": "default_claude_ai"}, "api"),
    ({"organizationRateLimitTier": "default_claude_max_20x"}, "ultra"), ({"organizationRateLimitTier": "default_claude_ultra"}, "ultra"),
    ({"organizationType": None, "planDisplayName": 5}, "api"), ({}, "api")])
def test_on_a_mac_the_plan_comes_from_the_names_in_claude_json(tmp_path, account, tier):
    """There the login is in the Keychain, so there is no credentials file."""
    (tmp_path / ".claude.json").write_text(json.dumps({"oauthAccount": account}), encoding="utf-8")
    assert PT.detect(tmp_path)["tier"] == tier


def test_normalize_and_tier_entry():
    assert [PT.normalize(t) for t in ("ultra", " ULTRA ", "max5", "pro", "api", "max", "", None, 20)] == \
        ["ultra", "ultra", "max5", "pro", "api", None, None, None, None]
    assert PT.TIERS == ("pro", "max5", "ultra", "api")
    table = {"max5": {"ceiling": "x"}, "api": "max5"}
    assert PT.tier_entry(table, "api") is table["max5"]  # a plan that runs like another one names it
    assert PT.tier_entry({"pro": 1}, "ultra") is None and PT.tier_entry(None, "pro") is None


def test_detect_prefers_credentials_over_claude_json():
    assert PT.detect(FIX / "max20")["source"] == "credentials"


def test_no_fixture_token_fragment_anywhere(tmp_path):
    d = PT.detect(FIX / "max20")
    PT.write_state(d, tmp_path / "s.json")
    blob = (tmp_path / "s.json").read_text(encoding="utf-8") + json.dumps(d) + repr(d)
    for frag in FRAGMENTS:
        assert frag not in blob
    env = {**os.environ, "CLAUDE_HOOK_TELEMETRY_DIR": str(tmp_path / "tele")}
    cp = subprocess.run([sys.executable, HOOK, "--home", str(FIX / "max20"), "--state", str(tmp_path / "s2.json")],
                        input="{}", capture_output=True, text=True, env=env)
    assert cp.returncode == 0
    everything = cp.stdout + cp.stderr + "".join(
        p.read_text(encoding="utf-8") for p in (tmp_path / "tele").rglob("*") if p.is_file())
    assert "NOT-A-TOKEN" not in everything and "oken" not in everything


def test_detect_never_walks_other_keys(monkeypatch):
    seen = []

    class Spy(dict):
        def items(self):
            seen.append("items")
            return super().items()

        def keys(self):
            seen.append("keys")
            return super().keys()

        def __iter__(self):
            seen.append("iter")
            return super().__iter__()

    monkeypatch.setattr(PT, "_load_json",
                        lambda p: Spy({"claudeAiOauth": Spy({"subscriptionType": "pro", "accessToken": "X"})}))
    assert PT.detect(Path("/nonexistent"))["tier"] == "pro" and seen == []


def test_read_trusts_state_regardless_of_age(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    (tmp_path / "plan-tier.json").write_text(
        json.dumps({"schema": 1, "tier": "pro", "source": "credentials", "detected_at": 0}), encoding="utf-8")
    d = PT.read()
    assert d["tier"] == "pro" and d["stale"] is True and "missing" not in d


def test_read_missing_or_invalid_falls_back_to_ultra(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    assert PT.read() == {"schema": 1, "tier": "ultra", "source": "none", "detected_at": 0,
                         "missing": True, "stale": False}
    (tmp_path / "plan-tier.json").write_text("{ nope", encoding="utf-8")
    assert PT.read()["tier"] == "ultra"
    (tmp_path / "plan-tier.json").write_text(json.dumps({"schema": 1, "tier": "platinum"}), encoding="utf-8")
    assert PT.read()["tier"] == "ultra"


def test_render_overrides_per_tier():
    assert PT.render_overrides("pro") == {"model": "sonnet", "env": {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"},
                                          "fallbackModel": ["haiku"]}
    assert PT.render_overrides("max5")["model"] == "opus" and PT.render_overrides("api") == PT.render_overrides("max5")
    assert PT.render_overrides("ultra") == {"model": "opus", "env": {"CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"},
                                            "fallbackModel": ["sonnet", "haiku"]}
    assert PT.render_overrides("nonsense") == PT.render_overrides("api")


def test_the_owners_settings_win_over_the_plan(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "installer"))
    import render
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    PT.write_state({"schema": 1, "tier": "pro"})
    template, user = ROOT / "settings.template.json", tmp_path / "settings.user.json"
    user.write_text('{"model": "opus"}', encoding="utf-8")
    out = render.build(template, user, render.tokens(ROOT))[0]
    assert out["model"] == "opus" and out["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == "sonnet"


def test_ceilings():
    """On Pro, Fable is billed as credits, so not even his word reaches it there."""
    assert [PT.ceiling(t) for t in PT.TIERS] == ["opus", "fable", "fable", "fable"]


def test_the_literals_for_a_missing_policy_repeat_the_policy():
    tiers = json.loads((ROOT / "hooks" / "model-policy.json").read_text(encoding="utf-8"))["tiers"]
    for tier in PT.TIERS:
        block = PT.tier_entry(tiers, tier)
        assert PT._LIT[tier] == {k: block[k] for k in PT._LIT[tier]}, tier


@pytest.mark.parametrize("case,main", [("pro", "sonnet"), ("max5", "opus"), ("max20", "opus"),
                                       ("team", "opus"), ("missing", "opus")])
def test_detect_and_state_carry_the_tier_main_model(tmp_path, monkeypatch, case, main):
    """Final-fix 4: bin/claude reads `main` from plan-tier.json and passes --model when nothing else chose one."""
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    d = PT.detect(FIX / case)
    assert d["main"] == main
    PT.update_state(d)
    assert json.loads((tmp_path / "plan-tier.json").read_text(encoding="utf-8"))["main"] == main
    assert PT.read()["main"] == main


def test_read_of_a_state_file_without_main_still_works(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    (tmp_path / "plan-tier.json").write_text(
        json.dumps({"schema": 1, "tier": "ultra", "source": "credentials", "detected_at": 0}), encoding="utf-8")
    d = PT.read()
    assert d["tier"] == "ultra" and "main" not in d


def test_a_changed_plan_is_noticed_once(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_HOOK_STATE_DIR", str(tmp_path))
    assert PT.update_state(PT.detect(FIX / "max20"))["changed"] is False  # the first write is no change
    r = PT.update_state(PT.detect(FIX / "pro"))
    assert (r["changed"], r["previous"], PT.read()["tier"]) == (True, "ultra", "pro")
    assert PT.update_state(PT.detect(FIX / "pro"))["changed"] is False


def test_fail_open_on_policy_missing(monkeypatch):
    monkeypatch.setattr(PT, "_policy", lambda: {})
    assert PT.render_overrides("pro")["model"] == "sonnet" and PT.ceiling("pro") == "opus"
    assert PT.render_overrides("ultra")["fallbackModel"] == ["sonnet", "haiku"]


def test_windows_stub_is_harmless(monkeypatch):
    from lib import platform as plat
    monkeypatch.setattr(plat, "IS_WINDOWS", True)
    assert PT.detect(FIX / "missing")["tier"] == "api"


# --- hooks/plan-tier-detect.py ------------------------------------------------------------

def test_acceptance_smoke_under_a_fake_home(tmp_path):
    st = tmp_path / "pt2.json"
    cp = subprocess.run([sys.executable, HOOK, "--home", str(FIX / "max20"), "--state", str(st)],
                        input="", capture_output=True, text=True,
                        env={**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)})
    assert cp.returncode == 0
    d = json.loads(st.read_text(encoding="utf-8"))
    assert d["tier"] == "ultra" and "oken" not in json.dumps(d)


def test_cli_writes_state_and_prints_summary(tmp_path):
    st = tmp_path / "pt.json"
    cp = subprocess.run([sys.executable, HOOK, "--home", str(FIX / "pro"), "--state", str(st)], input="{}",
                        capture_output=True, text=True,
                        env={**os.environ, "HOME": str(tmp_path), "CLAUDE_HOOK_TELEMETRY_DIR": str(tmp_path / "t")})
    assert cp.returncode == 0 and json.loads(st.read_text(encoding="utf-8"))["tier"] == "pro"
    assert json.loads(cp.stdout.strip()) == {"tier": "pro", "source": "credentials", "changed": False}


def test_cli_tolerates_empty_stdin_and_garbage(tmp_path):
    for stdin in ("", "not json", json.dumps({"hook_event_name": "SessionStart", "source": "startup"})):
        cp = subprocess.run([sys.executable, HOOK, "--home", str(FIX / "missing"), "--state", str(tmp_path / "x.json")],
                            input=stdin, capture_output=True, text=True)
        assert cp.returncode == 0
        assert json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))["tier"] == "api"


def test_cli_reports_a_change_and_logs_it_without_a_token(tmp_path):
    st, tele = tmp_path / "pt.json", tmp_path / "tele"
    env = {**os.environ, "CLAUDE_HOOK_TELEMETRY_DIR": str(tele)}
    subprocess.run([sys.executable, HOOK, "--home", str(FIX / "max20"), "--state", str(st)], input="{}",
                   env=env, check=True, capture_output=True, text=True)
    cp = subprocess.run([sys.executable, HOOK, "--home", str(FIX / "pro"), "--state", str(st)], input="{}",
                        env=env, capture_output=True, text=True)
    d = json.loads(st.read_text(encoding="utf-8"))
    assert d["tier"] == "pro" and json.loads(cp.stdout)["changed"] is True
    rows = "".join(p.read_text(encoding="utf-8") for p in tele.rglob("*.jsonl"))
    assert '"plan-tier-detect"' in rows and "pro" in rows and "NOT-A-TOKEN" not in rows and "oken" not in rows


def _hook_module():
    spec = importlib.util.spec_from_file_location("plan_tier_detect_under_test", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cli_rerenders_settings_on_a_tier_change_only(tmp_path, monkeypatch, capsys):
    mod = _hook_module()
    calls = []
    monkeypatch.setattr(mod, "_spawn", lambda cmd: calls.append(cmd))
    root, st = tmp_path / "root", tmp_path / "pt.json"
    argv = ["--root", str(root), "--state", str(st), "--quiet"]
    assert mod.main(argv + ["--home", str(FIX / "max20")]) == 0
    assert mod.main(argv + ["--home", str(FIX / "pro")]) == 0  # changed, but this folder has no renderer
    assert calls == []
    render = root / "installer" / "render.py"
    render.parent.mkdir(parents=True)
    render.write_text("# fake\n", encoding="utf-8")
    for _ in range(2):  # the second time nothing changed
        assert mod.main(argv + ["--home", str(FIX / "max5")]) == 0
    assert [c[-1] for c in calls] == [str(render)]
    assert capsys.readouterr().out == ""  # --quiet


def test_cli_windows_stub_exits_zero(monkeypatch, tmp_path, capsys):
    mod = _hook_module()
    from lib import platform as plat
    monkeypatch.setattr(plat, "IS_WINDOWS", True)
    assert mod.main(["--home", str(FIX / "missing"), "--state", str(tmp_path / "w.json")]) == 0
    assert json.loads(capsys.readouterr().out)["tier"] == "api"
