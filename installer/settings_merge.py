"""settings_merge.py: a new render meets a settings.json that the user and Claude Code also write.

A three-way merge, as git does it: ``base`` is what we rendered last time, ``new`` what we render now, ``live`` the file.
What the user changed since the last render stays (``/config``, ``/plugin``, permission rules, own hooks, keys we do not
know); what only we changed follows the new render; a key we stopped rendering goes, unless the user changed it. The
private overlay ``settings.user.json`` is part of ``new`` and wins a real conflict. Pure functions.
"""
from __future__ import annotations

import copy
import re

_GONE = object()
DISPATCH = "hooks/dispatch.py"
STATUSLINE = "scripts/statusline.py"
# a server that left the package wrote its own hooks and rules into this file; they are not the user's
_NOT_THE_USERS = "lean-ctx"


def overlay(base: dict, over: dict) -> dict:
    """``base`` with ``over`` on top; ``null`` takes a key away; own hook groups come after ours."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)
        elif k == "hooks" and isinstance(v, dict) and isinstance(out.get(k), dict):
            for event, groups in v.items():
                have = out[k].setdefault(event, [])
                have += [g for g in groups if g not in have]
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = overlay(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def unasked(new: dict) -> dict:
    """The base for a settings.json that is not ours yet: with it, a permission mode or remote control the user never
    set stays unset. We may add tools and hooks to a stranger's setup, not loosen it."""
    base: dict = {k: new[k] for k in ("remoteControlAtStartup",) if k in new}
    if "defaultMode" in (new.get("permissions") or {}):
        base["permissions"] = {"defaultMode": new["permissions"]["defaultMode"]}
    return base


def is_ours(settings: dict) -> bool:
    """This settings.json was rendered by the package: its hooks run our dispatcher."""
    return DISPATCH in str((settings or {}).get("hooks") or "")


def model_id(name: str) -> tuple[str, tuple[int, int]] | None:
    """``claude-opus-5-5``, also with ``[1m]`` or a date behind it, is ``("opus", (5, 5))``."""
    m = re.match(r"claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?(?!\d)", name)
    return (m[1], (int(m[2]), int(m[3] or 0))) if m else None


def efforts(settings: dict) -> dict[str, str]:
    """{model id: the effort level saved for it}"""
    rows = settings.get("modelSettings")
    return {n: r["effortLevel"] for n, r in rows.items() if isinstance(r, dict) and r.get("effortLevel")} if isinstance(rows, dict) else {}


def carry_effort(base: dict, new: dict, live: dict, over: dict) -> dict:
    """``live``, with the effort level the user saved for a model also under the model that follows it.

    Claude Code saves ``/effort`` under the model's id, so with a newer id the saved level stops counting without a word. The
    first render that names a new id gives it the level of the newest older id of its family. A level we rendered is nobody's
    choice and does not move; a level saved for the new id stays, and so does ``/effort auto`` (nothing saved)."""
    was, now, out = efforts(base), efforts(live), copy.deepcopy(live)
    for name in efforts(new):
        who = model_id(name)
        if who is None or name in was or name in now:
            continue
        older = {n: m[1] for n in {**was, **now} if (m := model_id(n)) and m[0] == who[0] and m[1] < who[1]}
        last = max(older, key=lambda n: older[n], default="")
        if last in now and (last in efforts(over) or now[last] != was.get(last)):
            row = out["modelSettings"].get(name)
            out["modelSettings"][name] = {**(row if isinstance(row, dict) else {}), "effortLevel": now[last]}
    return out


def _merge(base, new, live, over):
    if isinstance(new, dict) and isinstance(live, dict):
        base = base if isinstance(base, dict) else {}
        out = {}
        for k in [*new, *(k for k in live if k not in new)]:
            v = _merge(base.get(k, _GONE), new.get(k, _GONE), live.get(k, _GONE),
                       over.get(k, _GONE) if isinstance(over, dict) else _GONE)
            if v is not _GONE:
                out[k] = v
        return out
    if isinstance(new, list) and isinstance(live, list):
        old = base if isinstance(base, list) else []
        return new + [x for x in live if x not in old and x not in new and _NOT_THE_USERS not in str(x)]
    if new is _GONE and isinstance(live, dict) and isinstance(base, dict):  # a block we dropped: the user's part stays
        rest = {k: _merge(base.get(k, _GONE), _GONE, v, _GONE) for k, v in live.items()}
        return {k: v for k, v in rest.items() if v is not _GONE} or _GONE
    if new is _GONE and isinstance(live, list) and isinstance(base, list):
        return [x for x in live if x not in base] or _GONE
    if live == base or (live is _GONE and base is _GONE):
        return new
    if new == base or over is _GONE:
        return live
    return new


def merge(base: dict, new: dict, live: dict, over: dict | None = None) -> dict:
    """The file to write. ``over`` is the user's overlay, to tell its keys from the template's."""
    live = copy.deepcopy(live)
    base = copy.deepcopy(base)
    # hooks and the status line that run our own scripts are ours in every older spelling
    for event, groups in list((live.get("hooks") or {}).items()):
        live["hooks"][event] = [g for g in groups if DISPATCH not in str(g)]
    base.pop("hooks", None)
    if STATUSLINE in str(live.get("statusLine") or ""):
        base["statusLine"] = live["statusLine"]
    out = _merge(base, new, live, over or {})
    out["hooks"] = {e: g for e, g in (out.get("hooks") or {}).items() if g}
    return out


def differences(a, b, path: str = "") -> list[str]:
    """Key paths where two settings differ (never values: they can hold keys)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out: list[str] = []
        for k in sorted(set(a) | set(b)):
            out += differences(a.get(k, _GONE), b.get(k, _GONE), f"{path}.{k}" if path else k)
        return out
    return [] if a == b else [path or "<all>"]
