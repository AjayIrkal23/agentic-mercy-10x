"""workflow_script.py: puts the model rules into a workflow script, for hooks/workflow-model-guard.py.

wrap(script, cfg, saved) runs the script's body as a function whose `agent` and `workflow` are ours. `agent` looks the model and
effort up in a table that the guard made with lib/model_mode.choose(). `workflow('name')` runs the text of that saved workflow the
same way, because Claude Code would start it from its file, without these rules. None when nothing can be changed safely.

`cfg`: {"roles": {agent type: role}, "types": [agent types that he named], "table": {"role|asked model|!": "model/effort"} (`!` = critical; a type that he
named stands in the place of its role; the role is empty for an agent type that the policy does not list, and an empty answer leaves its own file alone), "his":
{"role|!": the level he set}, "named": {a model he named in this task and left to the lead: what runs}, "said": the same for levels, "mine": the lead wrote this
script for the task, so `named` and `said` count in it, though not in the saved workflows that it starts, "pin": the level of a project that he pinned with an
effort, "least": the one that only he goes below on this plan (lib/model_mode.effort()), "critical": rules, "task": whether his task is critical}. A script that
already holds these rules, for example one that Claude Code kept from an earlier run, gets the new `cfg` and is otherwise left as it is.
"""
from __future__ import annotations

import json
import re
from typing import Callable

_META = re.compile(r"export\s+const\s+meta\s*=\s*\{")
_CALL = re.compile(r"(?<![\w.])(?:agent\s*[(),]|workflow\s*\()")  # the globals, called or handed on; not `obj.agent(` or `myagent(`
_CHILD = re.compile(r"(?<![\w.])workflow\s*\(\s*(['\"])([\w-]+)\1")
_CFG = re.compile(r"^const __wfCfg = \{.*\};$", re.M)

# The same test as lib/task_score.critical(), in the script's own language.
_RULES = """
/* injected by workflow-model-guard */
const __wfCfg = %s;
const __wfCritical = (role, title, brief) => {
  const c = __wfCfg.critical, hit = (n, t) => new RegExp(c[n], 'i').test(t);
  const ascii = (t) => String(t || '').replace(/[^\\x21-\\x7e\\n]+/g, ' ');
  const head = ascii(title).replace(/^\\s*\\[\\w+\\]\\s*/, ''), body = ascii(brief), reads = c.readers.includes(role);
  if (!reads && hit('no_change', head)) return false;
  if (hit('always', head)) return true;
  if (!reads && hit('surface', head)) return false;
  if (hit('subject', head)) return true;
  const told = body.slice(0, 4000).replace(/```[\\s\\S]*?(?:```|$)/g, ' ').split('\\n')
    .map((l) => l.split(' ').filter((w) => !/[\\\\/]/.test(w)).join(' ')).join('\\n').slice(0, c.opening);
  if (told.split(/[.!?;:\\n]+/).some((l) => (reads || hit('verb', l)) && !hit('skip', l) && hit('always', l))) return true;
  const files = [...new Set(body.slice(0, 60000).split(/[\\s`"'(),;|<>]+/))]
    .filter((w) => w.length < 300 && hit('file', w) && !hit('ignore_file', w));
  const named = files.filter((f) => hit('critical_file', f));
  return named.length >= 2 && named.length * 2 >= files.length;
};
const __wfMake = (mine) => (p, opts, ...rest) => {
  if (opts !== undefined && (opts === null || typeof opts !== 'object' || Array.isArray(opts))) return agent(p, opts, ...rest);
  const o = { ...opts }, type = String(o.agentType || '').toLowerCase(), role = type in __wfCfg.roles ? __wfCfg.roles[type] : type ? '' : 'default';
  const asked = String(o.model || '').toLowerCase().replace('inherit', '');
  const known = ['haiku', 'sonnet', 'opus', 'fable'].find((m) => asked.includes(m)) || '';
  const grave = (__wfCritical(role || 'default', o.label, p) || (__wfCfg.task && __wfCfg.critical.judges_task.includes(role))) ? '!' : '';
  const key = __wfCfg.types.includes(type) ? type : role;
  const [ruled, effort] = ((!asked || known) && __wfCfg.table[[key, known, grave].join('|')] || '/').split('/');
  const model = mine && __wfCfg.named[known] || ruled;
  if (model && known !== model) o.model = model;
  const { pin, least, said } = __wfCfg, rank = (e) => ['low', 'medium', 'high', 'xhigh', 'max'].indexOf(e), higher = (a, b) => (rank(a) < rank(b) ? b : a);
  const level = mine && said.includes(o.effort) ? o.effort : __wfCfg.his[`${key}|${grave}`]
    || (least ? higher(o.effort, pin || higher(effort, least)) : o.effort || higher(effort, pin));
  if (level) o.effort = level;
  return agent(p, o, ...rest);
};
const __wfSaved = { %s };
const __wfWorkflow = (ref, args) => (typeof ref === 'string' && Object.hasOwn(__wfSaved, ref) ? __wfSaved[ref](args, __wfMake(false)) : workflow(ref, args));
return await (async (agent, workflow) => {%s
})(__wfMake(__wfCfg.mine), __wfWorkflow);
"""


def is_mine(script: str) -> bool:
    """A script of the lead that Claude Code kept from an earlier run and now starts by its path."""
    kept = _CFG.search(script)
    return bool(kept) and '"mine": true' in kept[0]


def meta_end_index(script: str) -> int | None:
    """Index just past `export const meta = {...}` (and its `;`), 0 without one, None when its end is unclear."""
    m = _META.search(script)
    if not m:
        return 0
    i, depth, quote = m.end() - 1, 0, ""
    while i < len(script):
        c = script[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "'\"`":
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if not depth:
                rest = re.match(r"[ \t]*;?", script[i + 1:])
                return i + 1 + (rest.end() if rest and rest.group(0).endswith(";") else 0)
        i += 1
    return None


def wrap(script: str, cfg: dict, saved: Callable[[str], str | None] = lambda name: None) -> str | None:
    """`saved` gives the text of a saved workflow by its name, None when there is none."""
    rules = json.dumps(cfg)
    if _CFG.search(script):
        return _CFG.sub(lambda _: f"const __wfCfg = {rules};", script, count=1)
    end = meta_end_index(script)
    if end is None or not _CALL.search(script, end):
        return None
    children = []
    for name in dict.fromkeys(m[2] for m in _CHILD.finditer(script, end)):
        text = saved(name)
        at = meta_end_index(text) if text else None
        if text and at is not None:
            children.append(f"{json.dumps(name)}: async (args, agent) => {{{text[at:]}\n}}")
    return script[:end] + _RULES % (rules, ",\n".join(children), script[end:])


__all__ = ["meta_end_index", "wrap"]
