// Model and effort of every subagent, workflow agents included. The rules are lib/modelcaps.ts; hooks/opus-guard.py applies the
// same ones to Agent calls, which changes nothing when both run.
//
// agent.spawn sets the model. turn.step does what a spawn cannot: it gives an agent whose script names no effort the one of the table, and
// applies what he said after the agent started: also to one that was resumed. A model changes in the middle of an agent's work, too. An
// effort does not: Claude Code sends another level only with a request that carries new words, not with one that carries results of tools.
// A fork keeps its parent's model.
// Effort: his words count for the main session and every agent, forks included. A main session that he set to `max` raises the agents. Then
// comes agentEffort() in lib/effort.ts: the plan's least level, the table, the project's pin, and a level on the call or in the script.
// The first main request sets MERCY_MODEL_ROUTER, which tells hooks/workflow-model-guard.py that workflow agents are covered here.

import type { EngineInterface, On } from 'claude-code'

import type { Effort } from '../lib/effort'
import { agentEffort, callOf, isEffort, namesEffort, raise, set, startedByName } from '../lib/effort'
import type { Mode, Policy, Run } from '../lib/modelcaps'
import { choose, criticalWords, failedBefore, family, fileEffort, hisLevel, isListed, leastEffort, roleOf } from '../lib/modelcaps'
import { join, statePathFrom } from '../lib/paths'
import { noteError, rt } from '../lib/runtime'

type Change = { model?: string; effort?: Effort }
type Plan = { at: number; policy: Policy | undefined; tier: string; usage: boolean }
/** What his words set (hooks/lib/model_state.py). `own`: the level the session itself had when he spoke about effort. `pin`: the one of this project. `of`:
 * levels for parts of the work. `models`, `levels`: named in this task and left to the lead. */
type Standing = { at: number; mode: Mode | undefined; effort: Effort | 'usual' | undefined; own: string | undefined; pin: Effort | undefined
  of: Record<string, string> | undefined; models: string[]; levels: string[] }
/** An agent: its type, the model family it was started on or moved to, when (ms), what the rules said about its work, the level in its own file, whether
 * the Agent tool started it, a workflow agent's call in the script, and whether the lead wrote its call for this very task (no saved workflow). */
type Agent = { kind: string; on?: string; moved?: boolean; fork?: boolean; since: number; role: string; critical?: string; effort?: string; raised?: boolean; file?: string
  called?: boolean; script?: string; mine?: boolean }

const PLAN_MS = 60_000
const MODE_MS = 2_000
const LABEL = /^\s*\[(?:haiku|sonnet|opus|fable)[^\]]*\]/i
/** A prompt that sets the level of its own turn only: the keyword, or a skill that he typed. */
const ONE_TURN = /\bultrathink\b|^\s*(?:\/|<command-)/i

let plan: Plan | undefined
let standing: Standing | undefined
/** The main session's own model and level, before anything is changed here. No settings file can hold `max`: he chose it for now. */
let main: { model?: string; effort?: unknown } = {}
let announced = ''
const placed = new Map<string, Agent>()
/** The text of each workflow, by the id of the call that started it. */
const scripts = new Map<string, string>()
/** The same for a script that the lead has just written: without the saved workflows. */
const inline = new Map<string, string>()

const words = (x: unknown): string[] => (Array.isArray(x) ? x.filter((w): w is string => typeof w === 'string') : [])
const safe = (id: string): string => id.replace(/[^A-Za-z0-9_-]/g, '_')

async function readJson($: EngineInterface, path: string): Promise<Record<string, unknown>> {
  try {
    const d: unknown = JSON.parse(await $.fs.read(path))
    return typeof d === 'object' && d !== null && !Array.isArray(d) ? (d as Record<string, unknown>) : {}
  } catch {
    return {}
  }
}

async function readPlan($: EngineInterface, fresh = false): Promise<Plan> {
  const at = await $.clock.now()
  if (!fresh && plan && at - plan.at < PLAN_MS) return plan
  const policy = (await readJson($, join(rt.hooksDir, 'model-policy.json'))) as unknown as Policy
  const tier = (await readJson($, statePathFrom(rt.hooksDir, 'plan-tier.json')))['tier']
  const guard = await readJson($, statePathFrom(rt.hooksDir, 'usage-guard.json'))
  const until = guard['resets_at'] // nobody rewrites the file at that moment
  plan = { at, policy: policy.tiers ? policy : undefined, tier: typeof tier === 'string' ? tier : 'ultra',
    usage: guard['active'] === true && !(typeof until === 'number' && at >= until * 1000) }
  return plan
}

async function sessionFile($: EngineInterface, folder: string): Promise<Record<string, unknown>> {
  return readJson($, join(statePathFrom(rt.hooksDir, folder), `${safe(rt.sessionId)}.json`))
}

async function hisWords($: EngineInterface, fresh: boolean): Promise<Standing> {
  const at = await $.clock.now()
  if (fresh || !standing || at - standing.at >= MODE_MS) {
    const file = await sessionFile($, 'model-modes/sessions')
    const said = (file['effort'] ?? {}) as { level?: unknown; own?: unknown }
    const pin = file['pin_effort']
    const left = (file['named'] ?? {}) as { models?: unknown; levels?: unknown }
    standing = { at, mode: (file['active'] as Mode | null | undefined) ?? undefined, pin: isEffort(pin) ? pin : undefined,
      of: (file['levels'] as { of?: Record<string, string> } | null | undefined)?.of, models: words(left.models), levels: words(left.levels),
      effort: isEffort(said.level) || said.level === 'usual' ? said.level : undefined, own: typeof said.own === 'string' ? said.own : undefined }
  }
  return standing
}

/**
 * The level his words still ask for. When the session itself has another level than when he spoke, he has picked one since, and the newest word
 * wins: hooks/lib/model_state.py (`own_effort`) decides and stores that, so that the guard and the status line agree.
 */
async function saidEffort($: EngineInterface, first: boolean): Promise<Standing['effort']> {
  const his = await hisWords($, true)
  const own = `${main.model ?? ''}/${String(main.effort)}`
  if (!his.effort || !first || !isEffort(main.effort) || his.own === own) return his.effort
  const rows = await $.session.messages({ last: 4 })
  const prompt = Array.isArray(rows) ? rows.filter(m => m.role === 'user' && m.text).pop()?.text : undefined
  if (ONE_TURN.test(prompt ?? '')) return his.effort
  const script = join(rt.hooksDir, '../scripts/model-mode.py')
  const r = await $.process.run([...rt.python, script, 'own', rt.sessionId, main.model ?? '', main.effort], { timeoutMs: 5000 }).catch(() => undefined)
  const left = r?.stdout.trim()
  standing = { ...his, effort: r?.exitCode !== 0 ? his.effort : isEffort(left) || left === 'usual' ? left : undefined, own }
  return standing.effort
}

/** The level he saved for this model; without one, Claude Code's default for the current models. */
async function savedEffort($: EngineInterface, model: string): Promise<Effort> {
  const s = (await $.settings.read()) as { modelSettings?: Record<string, { effortLevel?: unknown }> }
  const level = s.modelSettings?.[model.replace(/\[.*$/, '')]?.effortLevel
  return isEffort(level) ? level : 'medium'
}

/** The text of the workflow that this call starts, with the saved ones that it starts by name; '' when it cannot be read. */
async function scriptText($: EngineInterface, call: Record<string, unknown>): Promise<string> {
  const read = (path: string): Promise<string> => $.fs.read(path).then(String, () => '')
  const cwd = await $.session.cwd()
  const saved = async (name: string): Promise<string> =>
    (await read(join(cwd, `.claude/workflows/${name}.js`))) || (await read(join(rt.hooksDir, `../workflows/${name}.js`)))
  const given = [call['script'], call['scriptPath'], call['name']].map(x => (typeof x === 'string' ? x : ''))
  const text = given[0] || (given[1] ? await read(given[1]) : given[2] ? await saved(given[2]) : '')
  return [text, ...(await Promise.all(startedByName(text).map(saved)))].join('\n')
}

/** The critical kinds of his running task, written by hooks/prompt_hook.py. */
async function taskMark($: EngineInterface): Promise<unknown> {
  const task = (await readJson($, statePathFrom(rt.hooksDir, `${safe(rt.sessionId).slice(0, 120)}.turn.json`)))['task']
  return (task as { critical?: unknown } | undefined)?.critical
}

/** An agent that no `agent.spawn` announced: a skill that runs in an agent of its own. One that judges his critical task runs on the stronger model, too. */
async function unannounced($: EngineInterface, id: string): Promise<Agent> {
  const { policy, tier } = await readPlan($)
  let a: Agent = { kind: '', since: 0, role: 'default' }
  if (policy) {
    const type = (await $.agent.list().catch(() => [])).find(x => x.id === id)?.type
    const role = roleOf(policy, type)
    const critical = criticalWords(role, '', '', policy.critical, await taskMark($))
    const got = choose(policy, role, critical, { tier, usage: false, listed: isListed(policy, type) })
    a = { kind: (type ?? '').toLowerCase(), since: 0, role, critical, effort: got.effort, raised: got.raised, file: fileEffort(policy, type), ...(got.raised ? { on: family(got.model), moved: true } : {}) }
  }
  placed.set(id, a)
  return a
}

/** What this request of a subagent should run on, where that differs from what it says. */
async function correct($: EngineInterface, id: string, model: string, effort: unknown): Promise<Change> {
  const out: Change = {}
  if (!rt.hooksDir) return out
  const a = placed.get(id) ?? (await unannounced($, id))
  const { mode, effort: said, pin, of, models, levels } = await hisWords($, false)
  const { policy, tier } = await readPlan($)
  const later = (since: number | undefined): boolean => (since ?? 0) * 1000 > a.since
  const chosen = mode && mode.scope !== 'ban' && !mode.tied && later(mode.since) ? mode : undefined
  const no = (mode?.no ?? []).filter(b => !b.task && later(b.since)) // what he does not want for one thing is not about running work
  if (policy && !a.fork && (chosen || no.length)) {
    const on = a.on ?? family(model)
    const known = { asked: on ?? model, tier, mode: { ...(chosen ?? { scope: 'ban' }), no }, usage: false, kind: a.kind, said: a.mine ? models : [] }
    const want = family(choose(policy, a.role, a.critical, known).model)
    if (want && want !== on) {
      placed.set(id, { ...a, on: want, moved: true })
      const run = rt.ledger.agents.find(x => x.id === id)
      if (run) run.model = want // the pane and session_state show what it runs on now
    }
  }
  // the same family under another name is the engine's own fallback after an overload: that one stays
  const at = placed.get(id)
  if (at?.moved && at.on && family(model) !== at.on) out.model = at.on
  const his = hisLevel(of, said ?? (main.effort === 'max' ? 'max' : undefined), a.role, a.kind, a.critical !== undefined)
  if (policy) {
    const project = said ? undefined : pin
    const call = named(a, model, effort)
    const inherited = !call && (a.script !== undefined || effort === a.file) // nobody chose it for this agent, so it may also be too high
    const level = agentEffort(leastEffort(policy, tier), inherited || a.raised ? a.effort : undefined, call ? effort : undefined, project, his, a.mine ? levels : [])
    out.effort = his || (inherited && (a.effort ?? project)) ? set(effort, level) : raise(effort, level)
  } else if (isEffort(his)) out.effort = set(effort, his)
  if (!out.effort) delete out.effort
  return out
}

/**
 * Whether somebody named this level for this agent: on the call, where hooks/opus-guard.py has put one, or in the script of a workflow. The
 * request of a workflow agent does not say where its level is from: the script, the agent's own file or the session. Without the text of the
 * script (a run that was resumed) a level that is not the one of the file or of the session is taken for the script's.
 */
function named(a: Agent, model: string, effort: unknown): boolean {
  if (a.called) return true
  return a.script ? namesEffort(a.script, String(effort)) : a.script === '' && effort !== a.file && !(family(model) === main.model && effort === main.effort)
}

export function registerModelCaps(on: On): void {
  on('agent.spawn', async ($, e, next) => {
    let input = e
    let agent: Agent = { kind: '', since: 0, role: 'default' }
    try {
      // fresh: opus-guard.py has just looked at the usage windows, and he may have logged in with another account
      const { policy, tier, usage } = rt.hooksDir ? await readPlan($, true) : { policy: undefined, tier: '', usage: false }
      if (policy && !e.fork && !e.resume) {
        const role = roleOf(policy, e.subagentType)
        const title = e.description.replace(LABEL, '').trim()
        const runs = (await sessionFile($, 'spawn-ledger'))['runs']
        const failed = failedBefore(Array.isArray(runs) ? (runs as Run[]) : [], role, title, e.prompt)
        const critical = criticalWords(role, title, e.prompt, policy.critical, await taskMark($))
        const kind = (e.subagentType ?? '').toLowerCase()
        const called = rt.ledger.agents.some(x => x.toolUseId === e.tool_use_id)
        const text = inline.get(e.tool_use_id) ?? ''
        const mine = e.workflow ? !!text && (!startedByName(text).length || (!!e.description && text.includes(e.description))) : called
        const { mode, models } = await hisWords($, true)
        const got = choose(policy, role, critical, { asked: e.model, tier, mode, failed, usage, listed: isListed(policy, e.subagentType), kind, said: mine ? models : [] })
        // a workflow agent's title is its label in the script and cannot be changed
        if (got.model) input = { ...e, model: got.model, ...(e.workflow ? {} : { description: `[${family(got.model) ?? got.model}] ${title}` }) }
        agent = { kind, since: await $.clock.now(), role, critical, effort: got.effort, raised: got.raised, file: fileEffort(policy, e.subagentType),
          script: e.workflow && callOf(scripts.get(e.tool_use_id) ?? '', e.description), called, mine }
        if (got.model && got.model !== e.model) rt.modelCaps.applied += 1
        rt.modelCaps.last = `${e.subagentType}: ${got.model ?? 'unchanged'} (${got.why})`
      }
    } catch (err) {
      noteError('model-caps', err)
      input = e
    }
    const r = await next(input)
    // a resumed agent starts new work: what he said before counts for it, too
    if (r.agentId) placed.set(r.agentId, e.resume ? { ...(placed.get(r.agentId) ?? agent), since: 0 } : { ...agent, on: family(input.model), fork: e.fork })
    return r
  })

  on('tool.call', { tool: 'Workflow' }, async ($, e, next) => {
    try {
      const call = e as unknown as Record<string, unknown>
      const text = rt.hooksDir ? await scriptText($, call) : ''
      scripts.set(e.tool_use_id, text)
      const kept = typeof call['scriptPath'] === 'string' && !/[\\/]workflows[\\/][\w-]+\.js$/.test(call['scriptPath']) // a script of the lead that runs again
      if (typeof call['script'] === 'string' || kept) inline.set(e.tool_use_id, typeof call['script'] === 'string' ? call['script'] : text)
    } catch (err) {
      noteError('model-caps', err)
    }
    return next(e)
  })

  on('turn.step', async function* ($, e, next) {
    let change: Change = {}
    try {
      if (e.agentId) change = await correct($, e.agentId, e.model, e.effort)
      else {
        main = { model: family(e.model), effort: e.effort }
        // read fresh on every request: he mostly writes while Claude works, and a level goes out with the request that carries his message
        const said = rt.hooksDir ? await saidEffort($, e.index === 0) : undefined
        const level = said !== 'usual' ? set(e.effort, said) : e.effort === 'max' ? await savedEffort($, e.model) : undefined
        if (level) change.effort = level
        if (announced !== rt.sessionId) {
          await $.env.set('MERCY_MODEL_ROUTER', rt.sessionId)
          announced = rt.sessionId
        }
      }
    } catch (err) {
      noteError('model-caps', err)
      change = {}
    }
    return yield* next({ ...e, ...change })
  })
}
