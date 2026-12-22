"""The model rules exist three times: Python (lib/model_mode, task_score, spawn_ledger), the mod (modelcaps.ts) and the wrapper
for workflow scripts. This file runs the shared cases through all three, compares Python with the mod on random
input, and checks the promises that hold for every input."""
from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
from lib import model_mode as M  # noqa: E402
from lib import platform as plat  # noqa: E402
from lib import spawn_ledger, task_score, workflow_script  # noqa: E402

CASES = json.loads((HOOKS / "tests" / "fixtures" / "model_cases.json").read_text(encoding="utf-8"))
POLICY = M.load_policy()
CAPS = HOOKS.parent / "mods" / "mercy" / "hooks" / "lib" / "modelcaps.ts"
ROLES = sorted({*POLICY["roles"].values(), "default"})
KNOWN = ("asked", "tier", "mode", "failed", "usage", "words", "listed", "kind", "said")


def py(kind: str, c: dict):
    if kind == "critical":
        return task_score.critical(c.get("role", "impl"), c["title"], c.get("brief", ""), POLICY["critical"], c.get("task"))
    if kind == "failed":
        real, spawn_ledger._load = spawn_ledger._load, lambda sid: {"runs": c["runs"]}
        try:
            return spawn_ledger.failed("s", c["role"], c["title"], c.get("brief", ""))
        finally:
            spawn_ledger._load = real
    if kind == "effort":
        return M.effort(M.least_effort(POLICY, c["tier"]), c.get("table"), call=c.get("call"), pin=c.get("pin"), his=c.get("his"), said=c.get("said") or ())
    if kind == "level":
        return M.his_level(c.get("of"), c.get("level"), c["role"], c.get("kind", ""), c.get("critical", False))
    return M.choose(POLICY, c["role"], **{k: c[k] for k in KNOWN if k in c})


def cell(got: dict) -> str:
    return f"{got['model'] or '-'}/{got['effort'] or '-'}"


_RUNNER = """
import { readFileSync } from 'node:fs'
const { choose, criticalWords, failedBefore, hisLevel, leastEffort } = await import(process.argv[1])
const { agentEffort } = await import(process.argv[1].replace('modelcaps.ts', 'effort.ts'))
const { policy, rows } = JSON.parse(readFileSync(0, 'utf8'))
console.log(JSON.stringify(rows.map(([kind, c]) =>
  kind === 'critical' ? criticalWords(c.role ?? 'impl', c.title, c.brief ?? '', policy.critical, c.task) ?? null
  : kind === 'failed' ? failedBefore(c.runs, c.role, c.title, c.brief ?? '') ?? null
  : kind === 'effort' ? agentEffort(leastEffort(policy, c.tier), c.table, c.call, c.pin, c.his, c.said) ?? null
  : kind === 'level' ? hisLevel(c.of, c.level, c.role, c.kind ?? '', c.critical ?? false) ?? null
  : { model: null, effort: null, ...choose(policy, c.role, c.words ?? undefined, { asked: c.asked ?? undefined, tier: c.tier ?? 'ultra', mode: c.mode ?? undefined,
      failed: c.failed ?? undefined, usage: c.usage ?? false, listed: c.listed, kind: c.kind, said: c.said }) })))
"""


def node(script: str, data: str, *args: str) -> str:
    exe = plat.node_exe()
    if not exe:
        pytest.skip("no node")
    cp = subprocess.run([exe, "--no-warnings", "--input-type=module", "-e", script, *args], input=data, capture_output=True,
                        text=True, encoding="utf-8", timeout=120)
    if "Unknown file extension" in cp.stderr:
        pytest.skip("this node does not read TypeScript")
    assert cp.returncode == 0, cp.stderr[-2000:]
    return cp.stdout


def ts(rows: list) -> list:
    got = json.loads(node(_RUNNER, json.dumps({"policy": POLICY, "rows": rows}), CAPS.as_uri()))
    return [{"effort": None, **g} if isinstance(g, dict) else g for g in got]


# --- the shared cases ----------------------------------------------------------------------------------------------- #
def test_python_gives_the_expected_answers():
    for kind in ("critical", "failed"):
        wrong = [c for c in CASES[kind] if (py(kind, c) is not None) != c["yes"]]
        assert not wrong, kind
    assert [(c, cell(py("choose", c))) for c in CASES["choose"] if cell(py("choose", c)) != c["want"]] == []
    for kind in ("effort", "level"):
        assert [(c, py(kind, c)) for c in CASES[kind] if py(kind, c) != c["want"]] == []


def test_the_mod_gives_the_same_answers():
    rows = [(k, c) for k in ("critical", "failed", "choose", "effort", "level") for c in CASES[k]]
    assert [(r, a, b) for r, a, b in zip(rows, ts(rows), [py(k, c) for k, c in rows]) if a != b] == []


def test_the_level_of_an_agent_is_the_same_everywhere():
    """Every combination of plan, table, call and pin: Python, the mod and the wrapper of workflow scripts."""
    levels = (None, *M.EFFORTS)
    rows = [("effort", {"tier": tier, "pin": pin, "table": table, "call": call}) for tier in ("ultra", "max5") for pin in levels for table in levels for call in levels]
    want = [py(k, c) for k, c in rows]
    script = "for (const table of LEVELS) for (const effort of LEVELS) out.push((await agent('x', { agentType: `t-${table}`, effort: effort ?? undefined })).effort ?? null)"
    parts = [workflow_script.wrap(script, {
        "roles": {f"t-{x or 'null'}": str(x) for x in levels}, "table": {f"{x}||": f"sonnet/{x or ''}" for x in levels}, "types": [], "his": {}, "said": [], "named": {}, "mine": True, "pin": pin,
        "least": M.least_effort(POLICY, tier), "critical": POLICY["critical"], "task": False}) for tier in ("ultra", "max5") for pin in levels]
    run = (f"const agent = async (p, o) => o, workflow = async () => null, out = [], LEVELS = {json.dumps(levels)};\n"
           + "\n".join(f"await (async () => {{\n{p}\n}})();" for p in parts) + "\nconsole.log(JSON.stringify(out))")
    assert ts(rows) == want == json.loads(node(run, ""))
    for (_, c), got in zip(rows, want):  # on his plan only the pin, which is his word, goes below xhigh
        assert c["tier"] != "ultra" or c["pin"] or got in ("xhigh", "max"), c


def importlib_guard():
    import importlib.util

    spec = importlib.util.spec_from_file_location("wf_guard", HOOKS / "workflow-model-guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


NO_SONNET = {"model": None, "scope": "ban", "no": [{"model": "sonnet", "roles": ["*"]}]}


@pytest.mark.parametrize("agent,mode,task", [
    ("backend-implementor-specialist", None, None), ("backend-implementor-specialist", {"model": "opus", "scope": "only"}, None),
    ("backend-implementor-specialist", {"model": "sonnet", "scope": "part", "among": ["haiku", "sonnet"]}, ["payment"]),
    ("backend-implementor-specialist", NO_SONNET, None), ("santa-reviewer", None, None), ("santa-reviewer", None, ["payment"]),
    ("workflow-subagent", None, None), ("agent-of-a-project", None, None), ("agent-of-a-project", NO_SONNET, None)])
def test_the_workflow_wrapper_gives_the_same_answers(agent, mode, task):
    """Runs the injected wrapper with a stub `agent()`: every critical case of a role, asked for each model."""
    role = M.role_of(POLICY, agent)
    cases = [c for c in CASES["critical"] if c.get("role", "impl") == ("impl" if role == "default" else role)]
    known = {"tier": "ultra", "mode": mode, "usage": False, "task": task}
    kind = "" if agent == "workflow-subagent" else agent  # a script that names no type
    script = ("const seen = [];\nfor (const c of CASES) for (const m of MODELS) seen.push(await agent(c.brief || '', "
              f"{{ agentType: '{kind}' || undefined, label: c.title, model: m || undefined }}));\nreturn seen;\n")
    body = workflow_script.wrap(script, importlib_guard().config(POLICY, known))
    run = (f"const agent = async (p, o) => o;\nconst workflow = async () => null;\nconst CASES = {json.dumps(cases)}, MODELS = ['', 'haiku', 'sonnet', 'opus', 'fable'];\n"
           f"const main = async () => {{\n{body}\n}};\nconsole.log(JSON.stringify((await main()).map((o) => (o.model || '-') + '/' + (o.effort || '-'))))")
    want = [M.decide(POLICY, agent_type=agent, title=c["title"], brief=c.get("brief", ""), asked=m or None, **known) for c in cases for m in ("", *M.MODES)]
    least = M.least_effort(POLICY, "ultra")
    assert json.loads(node(run, "")) == [cell({**w, "effort": M.effort(least, w["effort"])}) for w in want]


# --- promises for every input --------------------------------------------------------------------------------------- #
def ban(unwanted: str, *roles: str, **mode) -> dict:
    return {"model": None, "scope": "ban", **mode, "no": [{"model": unwanted, "roles": list(roles) or ["*"]}]}


MODES = [None, *({"model": m, "scope": s} for m in M.MODES for s in ("only", "project", "turn")),
         {"model": "fable", "scope": "part", "parts": {"plan": "fable", "*": "opus"}},
         {"model": "opus", "scope": "part", "parts": {"critical": "opus", "impl": "sonnet"}},
         {"model": "fable", "scope": "part", "parts": {}},
         *({"model": pair[1], "scope": "part", "among": pair} for pair in (["haiku", "sonnet"], ["haiku", "opus"], ["opus", "fable"])),
         *(ban(m) for m in M.MODES), ban("sonnet", "review"), ban("opus", "critical"), ban("opus", model="opus", scope="only"), ban("haiku", model="fable", scope="turn"),
         {"model": "sonnet", "scope": "part", "parts": {"impl": "sonnet"}, "no": [{"model": "sonnet", "roles": ["*"], "but": ["impl"]}]}]
ASKED = [None, *M.MODES, "claude-opus-5-6", "inherit", "local-model"]


def every_case():
    for tier in ("pro", "max5", "ultra", "api"):
        for role in ROLES:
            for listed in (True, False) if role == "default" else (True,):
                for mode in MODES:
                    for asked in ASKED:
                        for words in (None, "refund"):
                            for failed in (None, "said FAIL"):
                                for usage in (False, True):
                                    yield {"tier": tier, "role": role, "mode": mode, "asked": asked, "words": words, "failed": failed, "usage": usage, "listed": listed}


def test_the_promises_hold_in_every_combination():
    rank = M.MODES.index
    n = 0
    for c in every_case():
        got, mode = py("choose", c), c["mode"]
        unwanted = M.unwanted(mode, c["role"], bool(c["words"]))
        n += 1
        if got["model"] is None:  # its own file decides, because nobody said anything about it
            assert not c["listed"] and c["asked"] in (None, "inherit") and not got["raised"] and not unwanted, c
            continue
        model, ceiling = M.family(got["model"]), M.tier_block(POLICY, c["tier"])["ceiling"]
        assert got["effort"] in (("xhigh",) if c["tier"] == "ultra" else ("low", "medium", "high")) or got["effort"] is None and not c["listed"], c
        if c["asked"] == "local-model" and model is None:
            continue
        assert rank(model) <= rank(ceiling), ("above the plan", c)
        assert model not in unwanted, ("a model he does not want", c)
        if mode and mode["scope"] not in ("part", "ban") and not unwanted:
            assert model == M._low(mode["model"], ceiling), ("his mode lost", c)
        if mode and "among" in mode:
            assert model in {M._low(m, ceiling) for m in mode["among"]}, ("none of the models he named", c)
        if unwanted and M.family((without := py("choose", {**c, "mode": mode and {k: v for k, v in mode.items() if k != "no"}}))["model"]) not in {*unwanted, None}:
            assert (model, got["effort"]) == (M.family(without["model"]), without["effort"]) or not c["listed"], ("a ban moved other work", c)
        if model == "fable":
            assert "fable" in M.named(mode), ("fable without his word", c)
        if not mode and c["asked"] in (None, "inherit"):
            if c["words"] and c["role"] in ("impl", "default", "review", "security"):
                assert model == "opus", ("critical work below opus", c)
            if c["failed"] and c["role"] != "explore":
                assert model == "opus", ("a retry below opus", c)
        again = py("choose", {**c, "asked": got["model"]})
        assert (again["model"], again["effort"]) == (got["model"], got["effort"]), ("not stable", c)
    assert n == 4 * (len(ROLES) + 1) * len(MODES) * len(ASKED) * 8


def random_text(rnd: random.Random) -> str:
    words = ["fix", "add", "payment", "refund", "auth", "tenant isolation", "do not", "page", "docs", "migration", "delete old rows",
             "server/src/auth/a.ts", "D:\\app\\billing\\b.py", "auth/a.tsx", "```", "\n", ".", "[opus]", "é", "—", "भुगतान", "\u2028", "x" * 40, "review", "/", "İ", "ſ", "\t"]
    return " ".join(rnd.choice(words) for _ in range(rnd.randrange(0, 40)))


def test_python_and_the_mod_agree_on_random_input():
    rnd = random.Random(20261222)
    rows: list = [("choose", c) for c in rnd.sample(list(every_case()), 6000)]
    for _ in range(3000):
        rows.append(("critical", {"role": rnd.choice(ROLES), "title": random_text(rnd), "brief": random_text(rnd)}))
        run = {"role": rnd.choice(ROLES), "ok": rnd.choice([True, False, None]), "why": "x",
               "words": spawn_ledger.words(random_text(rnd)), "files": rnd.choice([[], ["auth/a.ts"], ["billing/b.py", "b.py"]])}
        rows.append(("failed", {"runs": [run], "role": rnd.choice(ROLES), "title": random_text(rnd), "brief": random_text(rnd)}))
    want = [py(k, c) for k, c in rows]
    assert [r for r, a, b in zip(rows, ts(rows), want) if a != b][:3] == []
    assert sum(w is not None for (k, _), w in zip(rows, want) if k == "critical") > 200  # the sample reaches both answers


def test_a_long_brief_costs_little():
    import time

    for flood in ("a" * 60000, "a/a/" * 15000, "-/" * 30000, "`" * 60000, "migrate the " * 5000, "copy " * 12000, "a.b/" * 15000):
        t0 = time.perf_counter()
        task_score.critical("impl", flood[:4000], flood, POLICY["critical"])
        assert time.perf_counter() - t0 < 1.0, flood[:12]
