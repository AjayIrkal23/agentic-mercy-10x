// What his words set for this session, read from the file that hooks/lib/model_state.py keeps.

import type { Effort } from './effort'
import { isEffort } from './effort'
import type { Mode } from './modelcaps'

/** What his words set (hooks/lib/model_state.py). `own`: the level the session itself had when he spoke about effort. `pin`: the one of this project. `of`:
 * levels for parts of the work. `models`, `levels`: named in this task and left to the lead. */
export type Standing = { at: number; mode: Mode | undefined; effort: Effort | 'usual' | undefined; own: string | undefined; pin: Effort | undefined
  of: Record<string, string> | undefined; models: string[]; levels: string[] }

const words = (x: unknown): string[] => (Array.isArray(x) ? x.filter((w): w is string => typeof w === 'string') : [])

/** `at`: when the file was read (ms). */
export function standingOf(file: Record<string, unknown>, at: number): Standing {
  const said = (file['effort'] ?? {}) as { level?: unknown; own?: unknown }
  const pin = file['pin_effort']
  const left = (file['named'] ?? {}) as { models?: unknown; levels?: unknown }
  return { at, mode: (file['active'] as Mode | null | undefined) ?? undefined, pin: isEffort(pin) ? pin : undefined,
    of: (file['levels'] as { of?: Record<string, string> } | null | undefined)?.of, models: words(left.models), levels: words(left.levels),
    effort: isEffort(said.level) || said.level === 'usual' ? said.level : undefined, own: typeof said.own === 'string' ? said.own : undefined }
}
