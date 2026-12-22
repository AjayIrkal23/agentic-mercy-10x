// Levels of effort: comparing them, and which one a workflow script names for an agent.

export type Effort = 'low' | 'medium' | 'high' | 'xhigh' | 'max'

const EFFORTS: readonly unknown[] = ['low', 'medium', 'high', 'xhigh', 'max']

export const isEffort = (e: unknown): e is Effort => EFFORTS.includes(e)

/** `level` where the request has another one; a model without effort levels is left alone. */
export const set = (effort: unknown, level: Effort | undefined): Effort | undefined => (level && isEffort(effort) && effort !== level ? level : undefined)

/** `level` where the request asks for less. */
export const raise = (effort: unknown, level: Effort | undefined): Effort | undefined =>
  level && EFFORTS.indexOf(effort) < EFFORTS.indexOf(level) ? set(effort, level) : undefined

const higher = (a: unknown, b: unknown): Effort | undefined => [a, b].filter(isEffort).sort((x, y) => EFFORTS.indexOf(y) - EFFORTS.indexOf(x))[0]

/**
 * The level of an agent: the same rule as `effort` in hooks/lib/model_mode.py. `least`: what only his words go below on this plan, `table`: from choose(),
 * `call`: on the call or in the script, `pin`: of his project, `his`: from hisLevel(), `said`: the levels his prompts of this task named and no rule decided.
 * Such a one counts on a call, a lower one too. Without `least` the call decides and the pin only raises. With it the call only raises, and the pin, which
 * is his word, stands instead of the table.
 */
export function agentEffort(least: unknown, table: unknown, call: unknown, pin: unknown, his?: unknown, said: readonly unknown[] = []): Effort | undefined {
  if (isEffort(call) && said.includes(call)) return call
  if (isEffort(his)) return his
  return least ? higher(call, pin ?? higher(table, least)) : isEffort(call) ? call : higher(table, pin)
}

/** The saved workflows that a script starts by name. */
export const startedByName = (script: string): string[] => [...new Set([...script.matchAll(/(?<![\w.])workflow\s*\(\s*['"]([\w-]+)['"]/g)].map(m => m[1]!))]

/** The `agent()` call with this label; the whole script when the label is put together while it runs. */
export function callOf(script: string, label: string): string {
  const at = label ? script.search(new RegExp(`['"\`]${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}['"\`]`)) : -1
  if (at < 0) return script
  const next = script.indexOf('agent(', at)
  return script.slice(Math.max(0, script.lastIndexOf('agent(', at)), next < 0 ? undefined : next)
}

/** Whether a workflow script gives an agent this effort, or works one out while it runs (`effort: level`). */
export function namesEffort(script: string, level: string): boolean {
  return [...script.matchAll(/\beffort['"]?\s*[:=](?!=)([^,;}\n]*)/g)].some(m => m[1]!.includes(`'${level}'`) || m[1]!.includes(`"${level}"`) || !/['"`]/.test(m[1]!))
}
