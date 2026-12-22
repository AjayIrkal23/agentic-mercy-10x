// mercy's two tools for the model: what happened this session, and one note for the repo brain.
// Registered in session.start (lifecycle); served here by matched tool.call hooks.

import type { On } from 'claude-code'

import type { RepoFacts } from '../../types'
import { addNote, mergeFacts, storeKey } from '../lib/brain'
import { rt } from '../lib/runtime'
import { holdsSecret } from '../lib/secrets'
import { sessionState } from '../lib/snap'

const BRAIN = { plugin: 'mercy', key: 'brain' } as const

export function registerTools(on: On): void {
  on('tool.call', { tool: 'mcp__mercy__session_state' }, async $ => {
    return { result: JSON.stringify(sessionState(await $.clock.now()), null, 1) }
  })

  on('tool.call', { tool: 'mcp__mercy__remember' }, async ($, e) => {
    const raw = e['fact']
    const fact = typeof raw === 'string' ? raw : ''
    if (!rt.brain || !rt.repoRoot) return { result: 'Not saved: this session has no repo brain (it needs a git repository outside the temporary folders, and the option "brain").' }
    if (holdsSecret(fact)) return { result: 'Not saved: the fact looks like it contains a secret.' }
    if (!addNote(rt.brain, fact, await $.clock.now())) return { result: 'Not saved: empty, or already known.' }
    // merged over other sessions' writes, as lifecycle saves it
    const key = storeKey(rt.repoRoot)
    const merged = mergeFacts((await $.store.get(key)) as RepoFacts | undefined, rt.brainBase, rt.brain)
    await $.store.set(key, merged)
    rt.brain = merged
    rt.brainBase = JSON.parse(JSON.stringify(merged)) as RepoFacts
    await $.state.set(BRAIN, rt.brain)
    return { result: 'Saved for later sessions in this repository.' }
  })
}
