"""model_mode.py: which model and effort a subagent gets.

decide() is the rule. The mod has the same rule in mods/mercy/hooks/lib/modelcaps.ts; both read hooks/model-policy.json
and pass hooks/tests/fixtures/model_cases.json, so change them together. Order, first match wins:

  1. his words: a model he named in this task and the lead asks for, then "only X" or the project's pin, his words for this task, a model for part of the work
  2. the `model` the lead put on the call (it has read the code)
  3. critical work (lib/task_score)          4. a failed attempt at the same thing (lib/spawn_ledger)
  5. the role table of his plan              then the usage guard, then the plan's ceiling

Last come the models he does not want. Work that would run on one moves up to the next stronger model he may use, and down
only when there is none above; other work stays where it is. The guard leaves his words, critical work and a retry alone.

An agent type that the policy does not list keeps the model and effort of its own file (None here), unless his words,
critical work, a retry or the call itself name a model.

effort() puts the level of the table together with the others, his_level() finds the one he set. What he set is stored in lib/model_state.

Applying decide() to its own answer changes nothing: the Python hook and the mod may both run on one spawn.
"""
from __future__ import annotations

import json
from pathlib import Path

from lib import task_score

MODES = ("haiku", "sonnet", "opus", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
POLICY_PATH = Path(__file__).resolve().parents[1] / "model-policy.json"


def load_policy() -> dict:
    """model-policy.json, {} when it cannot be read."""
    try:
        data = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def family(model: object) -> str | None:
    """opus for "opus" and "claude-opus-5-6"; None for "inherit", an unknown id or nothing."""
    low = model.lower() if isinstance(model, str) else ""
    return next((m for m in MODES if m in low), None)


def role_of(policy: dict, agent_type: object) -> str:
    return (policy.get("roles") or {}).get(str(agent_type or "").lower(), "default")


def tier_block(policy: dict, tier: str) -> dict:
    tiers = policy["tiers"]
    block = tiers.get(tier) or tiers["ultra"]
    return tiers[block] if isinstance(block, str) else block


def cell(policy: dict, tier: str, role: str, column: str = "roles") -> tuple[str, str] | None:
    """(model, effort) of one cell; None when the critical or retry column does not change this role."""
    col = tier_block(policy, tier)[column]
    value = col.get(role) or (col.get("*") if column == "retry" else col.get("default") if column == "roles" else None)
    return tuple(value.split("/")) if value else None  # type: ignore[return-value]


def _low(a: str, b: str) -> str:
    return a if MODES.index(a) <= MODES.index(b) else b


def named(mode: dict | None) -> set[str]:
    """The models a mode of his names. The ones he does not want are not among them."""
    return {m for m in (mode.get("model"), *(mode.get("parts") or {}).values(), *(mode.get("among") or [])) if m} if mode else set()


def unwanted(mode: dict | None, role: str, critical: bool) -> set[str]:
    """The models he does not want for this role. `but`: roles that he excepted later."""
    here = {"*", role, "critical"} if critical else {"*", role}
    return {b["model"] for b in (mode or {}).get("no") or [] if here.intersection(b["roles"]) and not here.intersection(b.get("but") or [])}


def part(of: dict | None, role: str, kind: str, critical: bool) -> str | None:
    """What he said about this part of the work: about this agent type, the hard part, or this kind of work. "The rest" (`*`) is not a part."""
    of = of or {}
    return of.get(kind) or critical and of.get("critical") or of.get(role) or None


def _his_word(mode: dict | None, role: str, kind: str, critical: bool, want: str | None, said: tuple) -> str | None:
    """The model his words give this agent, None when they leave it open. A model that his prompts of this task named without a rule for whom counts when
    the lead asks for it: the lead has read the sentence. "Fable for the start page, the rest on Opus" works the same way."""
    if want and want in said:
        return want
    if not mode or mode["scope"] == "ban":
        return None
    if mode["scope"] != "part":
        return mode["model"]
    parts = mode.get("parts") or {}
    return part(parts, role, kind, critical) or (want if "*" in parts and want in named(mode) else parts.get("*"))


def decide(policy: dict, *, agent_type: object, title: object = "", brief: object = "", task: object = None, **known) -> dict:
    """choose() for one spawn: finds its role and whether its brief is critical."""
    role = role_of(policy, agent_type)
    kind, words = str(agent_type or "").lower(), task_score.critical(role, title, brief, policy["critical"], task)
    return {**choose(policy, role, words=words, listed=kind in policy["roles"], kind=kind, **known), "critical": bool(words)}


def choose(policy: dict, role: str, *, words: str | None = None, asked: object = None, tier: str = "ultra", mode: dict | None = None,
           failed: str | None = None, usage: bool = False, listed: bool = True, kind: str = "", said: tuple = ()) -> dict:
    """{"model", "effort", "why", "role", "raised"}. `words`: why the work is critical; `failed`: why the last attempt
    at it failed; `asked`: the model on the call; `listed`: the policy knows this agent type, `kind`; `said`: the models his prompts of
    this task named and no rule decided; `raised` in the answer: critical work or a retry."""
    ceiling, owner_only = tier_block(policy, tier)["ceiling"], policy["owner_only"]
    grave = cell(policy, tier, role, "critical") if words else None
    again = cell(policy, tier, role, "retry") if failed else None
    if grave and again and _low(grave[0], again[0]) == again[0]:
        again = None  # both: the stronger one, and critical when they are equal
    elif again:
        grave = None
    model, effort = grave or again or cell(policy, tier, role)  # type: ignore[misc]
    why = f"critical: {words}" if grave else f"retry: {failed}" if again else f"role {role}"
    raised = bool(grave or again)
    settled = raised
    want, exact = family(asked), None
    if isinstance(asked, str) and asked and want is None and asked != "inherit":
        exact = asked  # an id this policy does not know: the caller knows better
    his, no, among = _his_word(mode, role, kind, bool(words), want, said), unwanted(mode, role, bool(words)), (mode or {}).get("among")
    if not (listed or raised):
        effort = None
        if not (his or no or among or want or exact):
            return {"model": None, "effort": None, "why": "its own file", "role": role, "raised": False}
    if his:
        model, why, settled, exact = his, f"owner: {'named' if want in said else mode['scope']} {his}", True, None  # type: ignore[index]
        no = no - {his} if his in said else no
    else:
        if want:
            on_the_call = want
            if want == owner_only and owner_only not in named(mode):
                want = MODES[MODES.index(owner_only) - 1]
            model, why = want, ("named on the call" if want == on_the_call else f"{on_the_call} only when the owner names it") + (f" ({why})" if raised else "")
            settled = settled or _low(want, ceiling) in {_low(m, ceiling) for m in named(mode)}
        if among:  # the strongest of them that is not above what the work needs
            model = next((m for m in reversed(among) if _low(m, model) == m), among[0])  # type: ignore[arg-type]
            why, settled = f"owner: {' or '.join(among)}", True
    if exact:
        return {"model": exact, "effort": effort, "why": "unknown model id kept", "role": role, "raised": raised}
    if usage and not settled and _low(model, policy["guard_model"]) != model:
        model, why = policy["guard_model"], f"{why}; usage window nearly full"
    if _low(model, ceiling) != model:
        model, why = ceiling, f"{why}; {tier} plan ends at {ceiling}"
    if model in no:
        may = [m for m in MODES if m not in no and _low(m, ceiling) == m and (m != owner_only or m in named(mode))]
        if may:
            why = f"{why}; the owner does not want {model}"
            model = next((m for m in may if MODES.index(m) > MODES.index(model)), may[-1])
    if family(asked) == model:
        model = asked  # type: ignore[assignment]  # keep a full id as the caller wrote it
    return {"model": model, "effort": effort, "why": why, "role": role, "raised": raised}


def least_effort(policy: dict, tier: str) -> str | None:
    """The level that only his words go below on this plan, or None."""
    return tier_block(policy, tier).get("least_effort")


def his_level(of: dict | None, level: str | None, role: str, kind: str, critical: bool) -> str | None:
    """The level he set for this agent: `of`, for parts of the work, before `level`, the one for everything. None when he set none ("usual" is none)."""
    return part(of, role, kind, critical) or (level if level != "usual" else None) or (of or {}).get("*")


def effort(least: str | None, table: str | None, *, call: object = None, pin: str | None = None, his: str | None = None, said: tuple = ()) -> str | None:
    """The level of an agent; None leaves it to the agent's own file. `table`: the level from choose(), `call`: the one on the call or in the workflow
    script, `pin`: of his project, `his`: from his_level(), `said`: the levels his prompts of this task named and no rule decided. Such a one counts on a call, a
    lower one too. Without `least` the call decides and the pin only raises. With it the call only raises, and the pin, which is his word, stands instead of the table."""
    if call in said:
        return call  # type: ignore[return-value]
    if his:
        return his
    if least:
        return _higher(call, pin or _higher(table, least))
    return call or _higher(table, pin)  # type: ignore[return-value]


def _higher(*levels: object) -> str | None:
    return max((x for x in levels if x in EFFORTS), key=EFFORTS.index, default=None)  # type: ignore[arg-type,return-value]


__all__ = ["EFFORTS", "MODES", "cell", "choose", "decide", "effort", "family", "his_level", "least_effort", "load_policy", "named", "part", "role_of", "tier_block", "unwanted"]
