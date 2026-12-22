// Which model and effort a subagent gets. Pure: the policy, his mode and the failure ledger come in as data.
// The same rules as hooks/lib/model_mode.py (`choose`), task_score.py (`critical`) and spawn_ledger.py (`failed`); both
// sides read hooks/model-policy.json and pass hooks/tests/fixtures/model_cases.json, so change them together.

type Column = Record<string, string>
export type Tier = { ceiling: string; least_effort?: string; roles: Column; critical: Column; retry: Column }
export type Rules = { readers: string[]; judges_task: string[]; opening: number } & Record<
  'always' | 'subject' | 'no_change' | 'surface' | 'verb' | 'skip' | 'file' | 'ignore_file' | 'critical_file', string>
export type Policy = {
  owner_only: string
  guard_model: string
  roles: Record<string, string>
  tiers: Record<string, Tier | string>
  critical: Rules
}
/** A model he does not want, the roles that this is about (`*`: all) and those he excepted later, since when, and whether it ends with the task. */
export type Ban = { model: string; roles: string[]; but?: string[]; since?: number; task?: boolean }
/**
 * `active` of state/model-modes/sessions/<sid>.json (hooks/lib/model_state.py). Bans alone have the scope `ban` and no model. `since`: in
 * seconds. `parts`: by role, agent type, `critical` or `*` (the rest). `tied`: he named the thing it is for ("for this page"), so it is not about
 * agents that run already.
 */
export type Mode = { model?: string | null; scope: string; since?: number; tied?: boolean; parts?: Record<string, string>; among?: string[]; no?: Ban[] }
export type Run = { role?: string; ok?: boolean | null; why?: string; words?: string[]; files?: string[] }
/** `kind`: the agent type in lower case. `said`: the models his prompts of this task named and no rule decided; the lead may use them. */
export type Known = { asked?: string; tier: string; mode?: Mode; failed?: string; usage: boolean; listed?: boolean; kind?: string; said?: readonly string[] }
/** No model or effort: the agent keeps what its own file says. */
export type Choice = { model?: string; effort?: string; why: string; role: string; raised: boolean }

const ORDER = ['haiku', 'sonnet', 'opus', 'fable']
const rank = (m: string): number => ORDER.indexOf(m)
const low = (a: string, b: string): string => (rank(a) <= rank(b) ? a : b)

/** `opus` for `opus` and `claude-opus-5-6`; undefined for `inherit`, an unknown id or nothing. */
export function family(model: string | undefined): string | undefined {
  const m = (model ?? '').toLowerCase()
  return ORDER.find(f => m.includes(f))
}

export const isListed = (policy: Policy, agentType: string | undefined): boolean => (agentType ?? '').toLowerCase() in policy.roles

export function roleOf(policy: Policy, agentType: string | undefined): string {
  return policy.roles[(agentType ?? '').toLowerCase()] ?? 'default'
}

function tierOf(policy: Policy, tier: string): Tier {
  const t = policy.tiers[tier] ?? policy.tiers['ultra']!
  return typeof t === 'string' ? (policy.tiers[t] as Tier) : t
}

/** The level that only his words go below on this plan. */
export const leastEffort = (policy: Policy, tier: string): string | undefined => tierOf(policy, tier).least_effort

/** The level in the agent's own file: the files of this package repeat the ultra column. Undefined for a type that the policy does not list. */
export const fileEffort = (policy: Policy, agentType: string | undefined): string | undefined =>
  isListed(policy, agentType) ? tierOf(policy, 'ultra').roles[roleOf(policy, agentType)]?.split('/')[1] : undefined

const ascii = (t: string | undefined): string => (t ?? '').replace(/[^\x21-\x7e\n]+/g, ' ')

/** The words that say this brief changes something expensive to get wrong, or undefined. */
export function criticalWords(role: string, title: string | undefined, brief: string | undefined, c: Rules, task?: unknown): string | undefined {
  const words = ownWords(role, title, brief, c)
  return words || !Array.isArray(task) || !task.length || !c.judges_task.includes(role) ? words : `his task: ${task.join(', ')}`
}

function ownWords(role: string, title: string | undefined, brief: string | undefined, c: Rules): string | undefined {
  const hit = (name: Exclude<keyof Rules, 'readers' | 'judges_task' | 'opening'>, text: string): string | undefined => new RegExp(c[name], 'i').exec(text)?.[0]
  const head = ascii(title).replace(/^\s*\[\w+\]\s*/, '')
  const body = ascii(brief)
  const reads = c.readers.includes(role) // a reviewer of critical work changes nothing itself
  if (!reads && hit('no_change', head) !== undefined) return undefined
  const sure = hit('always', head)
  if (sure !== undefined) return sure.trim()
  if (!reads && hit('surface', head) !== undefined) return undefined
  const subject = hit('subject', head)
  if (subject !== undefined) return subject.trim()
  const told = body.slice(0, 4000).replace(/```[\s\S]*?(?:```|$)/g, ' ').split('\n')
    .map(l => l.split(' ').filter(w => !/[\\/]/.test(w)).join(' ')).join('\n')
  for (const line of told.slice(0, c.opening).split(/[.!?;:\n]+/)) {
    const found = (reads || hit('verb', line) !== undefined) && hit('skip', line) === undefined ? hit('always', line) : undefined
    if (found !== undefined) return found.trim()
  }
  const files = [...new Set(body.slice(0, 60000).split(/[\s`"'(),;|<>]+/))]
    .filter(w => w.length < 300 && hit('file', w) !== undefined && hit('ignore_file', w) === undefined)
  const named = files.filter(f => hit('critical_file', f) !== undefined).sort()
  return named.length >= 2 && named.length * 2 >= files.length ? named[0] : undefined
}

/** Whether the text names this file as a whole: `user.ts` is not in `superuser.ts` or `user.tsx`. */
function mentions(text: string, file: string): boolean {
  return text.includes(file) && new RegExp(`(?<![\\w.-])${file.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w-]|\\.\\w)`).test(text)
}

/** Why the newest run of this kind for the same thing failed, or undefined. */
export function failedBefore(runs: readonly Run[], role: string, title: string | undefined, brief: string | undefined): string | undefined {
  const kind = (r: string | undefined): string => (r === 'default' ? 'impl' : (r ?? ''))
  const text = `${title ?? ''}\n${brief ?? ''}`.replaceAll('\\', '/')
  const tokens = new Set((title ?? '').toLowerCase().match(/[a-z0-9]+/g) ?? [])
  for (const run of [...runs].reverse()) {
    if (kind(run.role) !== kind(role)) continue
    const words = run.words ?? []
    const shared = words.filter(w => tokens.has(w)).length
    if (!(run.files ?? []).some(f => mentions(text, f)) && !(shared >= 2 && shared * 2 > words.length)) continue
    return run.ok === false ? run.why || 'failed' : undefined
  }
  return undefined
}

/** The models a mode of his names. The ones he does not want are not among them. */
const named = (mode: Mode | undefined): string[] =>
  [mode?.model, ...Object.values(mode?.parts ?? {}), ...(mode?.among ?? [])].filter((m): m is string => !!m)

/** What he said about this part of the work: about this agent type, the hard part, or this kind of work. "The rest" (`*`) is not a part. */
const part = (of: Record<string, string>, role: string, kind: string, critical: boolean): string | undefined =>
  of[kind] ?? (critical ? of['critical'] : undefined) ?? of[role]

/** The level he set for this agent: `of`, for parts of the work, before `level`, the one for everything. Undefined when he set none (`usual` is none). */
export const hisLevel = (of: Record<string, string> | undefined, level: string | undefined, role: string, kind: string, critical: boolean): string | undefined =>
  part(of ?? {}, role, kind, critical) ?? (level === 'usual' ? undefined : level) ?? of?.['*']

/** The model his words give this agent. One that his prompts of this task named without a rule for whom counts when the lead asks for it. */
function hisWord(k: Known, role: string, critical: boolean, want: string | undefined): string | undefined {
  if (want !== undefined && k.said?.includes(want)) return want
  const mode = k.mode
  if (!mode || mode.scope === 'ban') return undefined
  if (mode.scope !== 'part') return mode.model ?? undefined
  const parts = mode.parts ?? {}
  return part(parts, role, k.kind ?? '', critical) ?? (parts['*'] !== undefined && want !== undefined && named(mode).includes(want) ? want : parts['*'])
}

/**
 * Order, first match wins: his words, the model on the call, critical work, a failed attempt, the role; then guard and ceiling. Last, work that
 * would run on a model he does not want moves up to the next one he may use, and down when there is none above.
 */
export function choose(policy: Policy, role: string, words: string | undefined, k: Known): Choice {
  const t = tierOf(policy, k.tier)
  let grave = words !== undefined ? t.critical[role] : undefined
  let again = k.failed !== undefined ? (t.retry[role] ?? t.retry['*']) : undefined
  // both: the stronger one, and critical when they are equal
  if (grave !== undefined && again !== undefined && low(grave.split('/')[0]!, again.split('/')[0]!) === again.split('/')[0]) again = undefined
  else if (again !== undefined) grave = undefined
  const [base, level] = (grave ?? again ?? t.roles[role] ?? t.roles['default']!).split('/') as [string, string]
  let model = base
  let why = grave !== undefined ? `critical: ${words}` : again !== undefined ? `retry: ${k.failed}` : `role ${role}`
  const raised = grave !== undefined || again !== undefined
  const effort = k.listed === false && !raised ? undefined : level
  let settled = raised
  let want = family(k.asked)
  const exact = k.asked && want === undefined && k.asked !== 'inherit' ? k.asked : undefined
  const his = hisWord(k, role, words !== undefined, want)
  const open = his !== undefined && his === want && k.said?.includes(his) === true
  const here = (roles: string[] | undefined): boolean => (roles ?? []).some(r => r === '*' || r === role || (r === 'critical' && words !== undefined))
  const no = (k.mode?.no ?? []).filter(b => here(b.roles) && !here(b.but) && !(open && b.model === his)).map(b => b.model)
  const among = k.mode?.among
  if (k.listed === false && !raised && his === undefined && !no.length && !among && want === undefined && exact === undefined)
    return { why: 'its own file', role, raised }
  if (his !== undefined) {
    model = his
    why = `owner: ${open ? 'named' : k.mode!.scope} ${his}`
    settled = true
  } else {
    if (exact !== undefined) return { model: exact, effort, why: 'unknown model id kept', role, raised }
    if (want !== undefined) {
      const onTheCall = want
      if (want === policy.owner_only && !named(k.mode).includes(want)) want = ORDER[rank(want) - 1]!
      model = want
      why = (want === onTheCall ? 'named on the call' : `${onTheCall} only when the owner names it`) + (raised ? ` (${why})` : '')
      settled ||= named(k.mode).some((m) => low(m, t.ceiling) === low(want!, t.ceiling))
    }
    if (among?.length) {
      const need = model // the strongest of them that is not above what the work needs
      model = [...among].reverse().find(m => rank(m) <= rank(need)) ?? among[0]!
      why = `owner: ${among.join(' or ')}`
      settled = true
    }
  }
  if (k.usage && !settled && low(model, policy.guard_model) !== model) {
    model = policy.guard_model
    why += '; usage window nearly full'
  }
  if (low(model, t.ceiling) !== model) {
    model = t.ceiling
    why += `; ${k.tier} plan ends at ${t.ceiling}`
  }
  if (no.includes(model)) {
    const may = ORDER.filter(m => !no.includes(m) && low(m, t.ceiling) === m && (m !== policy.owner_only || named(k.mode).includes(m)))
    if (may.length) {
      why += `; the owner does not want ${model}`
      model = may.find(m => rank(m) > rank(model)) ?? may[may.length - 1]!
    }
  }
  return { model: family(k.asked) === model ? k.asked! : model, effort, why, role, raised }
}
