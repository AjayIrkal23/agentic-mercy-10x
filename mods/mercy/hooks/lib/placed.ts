// What is known of an agent that was started, and whether somebody named the level of its request.

import { namesEffort } from './effort'
import { family } from './modelcaps'

/** An agent: its type, the model family it was started on or moved to, when (ms), what the rules said about its work, the level in its own file, whether
 * the Agent tool started it, a workflow agent's call in the script, and whether the lead wrote its call for this very task (no saved workflow). */
export type Agent = { kind: string; on?: string; moved?: boolean; fork?: boolean; since: number; role: string; critical?: string; effort?: string; raised?: boolean; file?: string
  called?: boolean; script?: string; mine?: boolean }

/**
 * Whether somebody named this level for this agent: on the call, where hooks/opus-guard.py has put one, or in the script of a workflow. The
 * request of a workflow agent does not say where its level is from: the script, the agent's own file or the session. Without the text of the
 * script (a run that was resumed) a level that is not the one of the file or of the session is taken for the script's.
 */
export function named(a: Agent, model: string, effort: unknown, main: { model?: string; effort?: unknown }): boolean {
  if (a.called) return true
  return a.script ? namesEffort(a.script, String(effort)) : a.script === '' && effort !== a.file && !(family(model) === main.model && effort === main.effort)
}
