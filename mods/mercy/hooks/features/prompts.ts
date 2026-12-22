// What the model reads because of this mod, beside its two tools: the repo brain as one
// stable system section, the shell tool's text and the mode notice without the advice to edit
// files in the shell, and (only with `spawnText: on`) one line of the Agent tool's text.

import type { On } from 'claude-code'

import { brainSection } from '../lib/brain'
import { withFileTools, withoutShellAdvice } from '../lib/filetools'
import { noteError, rt } from '../lib/runtime'
import { pointToHisRule } from '../lib/specs'

let brain: { sessionId: string; text: string } | undefined

export function registerPrompts(on: On): void {
  on('prompt.compose', async (_$, e, next) => {
    const r = await next(e)
    try {
      if (rt.options.brain !== 'on' || e.traits.includes('bare')) return r
      // the same text all session, so that the prompt cache stays warm; after /clear it is another session, which reads what this one noted
      if (brain?.sessionId !== rt.sessionId) brain = { sessionId: rt.sessionId, text: brainSection(rt.brain) ?? '' }
      if (!brain.text) return r
      return { sections: [...r.sections, { id: 'mercy:brain', text: brain.text, scope: 'session' as const }] }
    } catch (err) {
      noteError('prompt.compose', err)
      return r
    }
  })

  on('tool.describe', { tool: 'Agent' }, async (_$, e, next) => {
    const r = await next(e)
    return rt.options.spawnText === 'on' ? { ...r, description: pointToHisRule(r.description) } : r
  })

  on('tool.describe', { tool: ['Bash', 'PowerShell'] }, async (_$, e, next) => {
    const r = await next(e)
    return { ...r, description: withFileTools(r.description) }
  })

  on('prompt.attachment', { type: 'auto_mode' }, async (_$, e, next) => {
    const r = await next(e)
    return { ...r, text: withoutShellAdvice(r.text) }
  })
}
