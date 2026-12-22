"""plan_tier.py — which Claude plan this machine runs on, and what that allows (MERGE-PLAN R3.3).

detect() is the ONLY code in the workbench that opens ~/.claude/.credentials.json. It reads two keys
(claudeAiOauth.subscriptionType, claudeAiOauth.rateLimitTier) with .get() and never iterates, copies, hashes or logs the file.
On macOS the login is in the Keychain, so the answer comes from the plan's names in ~/.claude.json (oauthAccount).
read() returns state/plan-tier.json and never detects (missing -> ultra, today's behaviour).
Ceilings and render overrides come from model-policy.json `tiers`, with literal fallbacks.
Tier names: `ultra` = the former Max 20x (login strings still say max / ..._max_20x), `max5` = the plan now
called just Max.
Everything fails soft: no function here raises.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

try:
    from lib import platform as _plat
except Exception:  # noqa: BLE001 - keep importable from installer/render.py
    _plat = None  # type: ignore

TIERS = ("pro", "max5", "ultra", "api")
STATE_NAME = "plan-tier.json"
STALE_S = 24 * 3600
_POLICY_PATH = Path(__file__).resolve().parents[1] / "model-policy.json"
# fail-open literals = the policy's tier essentials (pinned by tests/test_plan_tier.py)
_LIT = {"pro": {"ceiling": "opus", "main": "sonnet", "subagent_env": "sonnet", "fallback": ["haiku"]},
        "max5": {"ceiling": "fable", "main": "opus", "subagent_env": "sonnet", "fallback": ["sonnet", "haiku"]},
        "ultra": {"ceiling": "fable", "main": "opus", "subagent_env": "sonnet", "fallback": ["sonnet", "haiku"]}}
_LIT["api"] = _LIT["max5"]
_STATE_KEYS = ("schema", "tier", "source", "detected_at", "detail", "main")


def normalize(tier: object) -> str | None:
    """The canonical tier for any incoming tier string; None when unknown."""
    if not isinstance(tier, str):
        return None
    t = tier.strip().lower()
    return t if t in TIERS else None


def tier_entry(table: object, tier: object):
    """table[<canonical tier>]; an entry that is a string names another tier (`api` runs like `max5`). None when absent."""
    t = normalize(tier)
    entry = table.get(t) if isinstance(table, dict) else None
    return table.get(entry) if isinstance(entry, str) else entry


def _policy() -> dict:
    """model-policy.json, {} on any error (no cache: callers are short-lived processes)."""
    try:
        with open(_POLICY_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def _tier_block(tier: str) -> dict:
    t = normalize(tier) or "api"
    blk = tier_entry(_policy().get("tiers"), t)
    return blk if isinstance(blk, dict) and "ceiling" in blk else dict(_LIT[t])


def _load_json(path: Path) -> dict | None:
    """A dict from a JSON file, or None. Never raises (tests monkeypatch it)."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, UnicodeError):
        return None


def _paths(home: Path | None) -> tuple[list[Path], list[Path]]:
    """(credential candidates, claude.json candidates). Real machine: exactly the two known files.
    Explicit home (tests, render --home): the same layout under it, plus the dot-free fixture
    spelling, because .gitignore drops dotfile fixtures."""
    if home is None:
        cdir = _plat.claude_dir() if _plat else Path("~/.claude").expanduser()
        return [cdir / ".credentials.json"], [Path.home() / ".claude.json", cdir / ".claude.json"]
    h = Path(home)
    return [h / ".claude" / ".credentials.json", h / "credentials.json"], [h / ".claude.json", h / "claude.json"]


def _is_ultra(rate: str) -> bool:
    """Claude Code 2.1.330 still reports Ultra as max / default_claude_max_20x; a future string may say ultra."""
    return "_20x" in rate or "ultra" in rate


def _map(sub: object, rate: object) -> str | None:
    sub = sub.lower() if isinstance(sub, str) else ""
    rate = rate.lower() if isinstance(rate, str) else ""
    if sub == "pro":
        return "pro"
    if sub in ("max", "ultra"):
        return "ultra" if sub == "ultra" or _is_ultra(rate) else "max5"  # unknown max tier -> max5
    if sub:
        return "api"  # team, enterprise, anything else
    return None


def main_model(tier: str) -> str:
    """The tier's main-session model (`tiers.<tier>.main`): bin/claude passes it as --model."""
    return str(_tier_block(tier).get("main") or _LIT[normalize(tier) or "api"]["main"] or "sonnet")


def detect(home: Path | None = None) -> dict:
    """Live detection. {"schema","tier","source","detected_at","detail","main"}; detail holds only the
    plan strings, main = main_model(tier)."""
    d = _detect(home)
    d["main"] = main_model(d["tier"])
    return d


def _detect(home: Path | None) -> dict:
    now = time.time()
    creds, cjs = _paths(home)
    for p in creds:
        d = _load_json(p)
        if d is None:
            continue
        oauth = d.get("claudeAiOauth")
        oauth = oauth if isinstance(oauth, dict) else {}
        sub, rate = oauth.get("subscriptionType"), oauth.get("rateLimitTier")
        tier = _map(sub, rate)
        if tier:
            return {"schema": 1, "tier": tier, "source": "credentials", "detected_at": now,
                    "detail": f"{sub}/{rate if isinstance(rate, str) and rate else '-'}"[:60]}
    for p in cjs:
        d = _load_json(p)
        if d is None:
            continue
        acct = d.get("oauthAccount")
        acct = acct if isinstance(acct, dict) else {}
        # the rate tier alone does not name every plan: Pro has the general `default_claude_ai`
        names = [n for k in ("organizationType", "planDisplayName", "organizationRateLimitTier") if isinstance(n := acct.get(k), str) and n]
        if names:
            plan = " ".join(names).lower()
            tier = ("api" if "team" in plan or "enterprise" in plan else "ultra" if _is_ultra(plan)
                    else "max5" if "max" in plan else "pro" if "pro" in plan else "api")
            return {"schema": 1, "tier": tier, "source": "claude.json", "detected_at": now, "detail": "/".join(names)[:60]}
    return {"schema": 1, "tier": "api", "source": "none", "detected_at": now, "detail": "no subscription file"}


def state_dir_ro() -> Path:
    """plat.state_dir() without its mkdir side effect: a read must not create the dir
    (scripts/model-mode.py show; atomic_write creates the parent when writing)."""
    env = os.environ.get("CLAUDE_HOOK_STATE_DIR")
    if env:
        return Path(env).expanduser()
    return (_plat.claude_dir() if _plat else Path("~/.claude").expanduser()) / "state"


def state_path() -> Path:
    return state_dir_ro() / STATE_NAME


def read() -> dict:
    """The state file as written; never detects.
    Missing/invalid -> ultra (same fallback as scripts/build_workflows.py). Adds `stale` (> 24 h)
    and, when fallen back, `missing`."""
    d = _load_json(state_path())
    if not d or normalize(d.get("tier")) is None:
        return {"schema": 1, "tier": "ultra", "source": "none", "detected_at": 0, "missing": True, "stale": False}
    out = {k: d.get(k) for k in _STATE_KEYS if k in d}
    out["tier"] = normalize(d.get("tier"))
    ts = out.get("detected_at")
    out["stale"] = not isinstance(ts, (int, float)) or (time.time() - float(ts)) > STALE_S
    return out


def _fallback_write(path: Path, body: str) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(body)
        return True
    except OSError:
        return False


def write_state(d: dict, path: Path | None = None) -> bool:
    body = json.dumps({k: d[k] for k in _STATE_KEYS if k in d}, sort_keys=True) + "\n"
    target = path or state_path()
    return bool(_plat.atomic_write(target, body)) if _plat else _fallback_write(target, body)


def update_state(new: dict, path: Path | None = None) -> dict:
    """Write a fresh detect() result. -> {"changed": bool, "previous": tier|None, "ok": bool}; a first write is no change."""
    old = normalize((_load_json(path or state_path()) or {}).get("tier"))
    return {"changed": old is not None and old != new.get("tier"), "previous": old, "ok": write_state(new, path)}


def ceiling(tier: str) -> str:
    c = _tier_block(tier).get("ceiling")
    return str(c) if isinstance(c, str) and c else _LIT[normalize(tier) or "api"]["ceiling"]


def render_overrides(tier: str) -> dict:
    """Tier-derived settings keys for installer/render.py; settings.user.json still wins."""
    blk = _tier_block(tier)
    lit = _LIT[normalize(tier) or "api"]
    fb = blk.get("fallback") if isinstance(blk.get("fallback"), list) else lit["fallback"]
    return {"model": str(blk.get("main") or lit["main"]),
            "env": {"CLAUDE_CODE_SUBAGENT_MODEL": str(blk.get("subagent_env") or lit["subagent_env"])},
            "fallbackModel": [str(m) for m in fb]}


__all__ = ["TIERS", "normalize", "tier_entry", "detect", "read", "write_state", "update_state", "state_path", "ceiling",
           "render_overrides"]
