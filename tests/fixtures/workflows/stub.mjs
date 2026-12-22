// stub.mjs: a stand-in for the Workflow runtime (no model calls, no files written), used by tests/test_workflows.py.
// Usage: node stub.mjs <script.js> <scenario.json>   prints one JSON line {meta, calls, logs, result, error, most}
// Scenario: {args, default, replies: [{label: <regex>, value | error, times?}], dead_from?: n, missing?: <regex>, workflow_error?: text}
//   value null = an agent that ended without an answer; error = agent() throws, as it does when the structured output is missing;
//   dead_from = every call from the nth on ends without an answer, which is what a usage limit looks like to a script;
//   missing = agent types this machine does not have, with the message of Claude Code 2.1.354.
// `most` is the largest number of agents that ran at the same time. A nested workflow('review') runs the real sibling script.
import fs from 'node:fs'
import path from 'node:path'
import vm from 'node:vm'

const [, , scriptPath, scenarioPath] = process.argv
const sc = JSON.parse(fs.readFileSync(scenarioPath, 'utf8'))
const calls = []
const logs = []
const used = new Map()
let running = 0
let most = 0
let seq = 0

const tick = (ms) => new Promise(r => setTimeout(r, ms))
async function agent(prompt, opts = {}) {
  const n = ++seq
  calls.push({ n, label: opts.label ?? null, phase: opts.phase ?? null, agentType: opts.agentType ?? null, model: opts.model ?? null, effort: opts.effort ?? null, schema: opts.schema ?? null, prompt: String(prompt) })
  running += 1
  most = Math.max(most, running)
  await tick(1)
  running -= 1
  if (sc.missing && new RegExp(sc.missing).test(opts.agentType ?? '')) throw new Error(`agent({agentType}): agent type '${opts.agentType}' not found. Available agents: audit-specialist, Explore, planning-director`)
  if (sc.dead_from && n >= sc.dead_from) return null
  for (const [i, r] of (sc.replies ?? []).entries()) {
    if (!new RegExp(r.label).test(opts.label ?? '') || (r.times && (used.get(i) ?? 0) >= r.times)) continue
    used.set(i, (used.get(i) ?? 0) + 1)
    if (r.error) throw new Error(r.error)
    return r.value === null ? null : structuredClone(r.value)
  }
  return sc.default === null ? null : structuredClone(sc.default ?? {})
}
const parallel = async (thunks) => Promise.all(thunks.map(t => Promise.resolve().then(t).catch(() => null)))
const pipeline = async (items, ...stages) => Promise.all(items.map(async (item, i) => {
  let prev = item
  for (const s of stages) { try { prev = await s(prev, item, i) } catch { return null } }
  return prev
}))
const gone = (what) => () => { throw new Error(`${what} is unavailable in workflow scripts`) }

async function run(file, args, nested) {
  const src = fs.readFileSync(file, 'utf8')
  if (!/^export const meta = \{/.test(src)) throw new Error('`export const meta` must be the first statement')
  const out = {}
  const workflow = nested ? gone('workflow() inside a workflow') : async (name, a) => {
    calls.push({ n: ++seq, label: `workflow:${name}`, args: a })
    if (sc.workflow_error) throw new Error(sc.workflow_error)
    return (await run(path.join(path.dirname(scriptPath), `${name}.js`), structuredClone(a), true)).result
  }
  const SafeDate = function () { gone('new Date()')() }
  SafeDate.now = gone('Date.now()')
  const SafeMath = Object.create(Math)
  SafeMath.random = gone('Math.random()')
  const ctx = vm.createContext({ agent, parallel, pipeline, workflow, args, out, phase: () => {}, log: (s) => logs.push(String(s)), Date: SafeDate, Math: SafeMath,
    budget: { total: null, spent: () => 0, remaining: () => Infinity } })
  vm.runInContext(`${src.replace(/^export /, '').replace(/^(const meta = \{[\s\S]*?\n\})\n/, '$1\nout.meta = meta;\nout.result = (async () => {\n')}\n})()`, ctx, { filename: file })
  return { meta: out.meta, result: await out.result }
}

let error = null
let done = {}
try { done = await run(scriptPath, sc.args, false) } catch (e) { error = String((e && e.message) || e) }
process.stdout.write(JSON.stringify({ meta: done.meta ?? null, calls, logs, result: done.result ?? null, error, most }) + '\n')
