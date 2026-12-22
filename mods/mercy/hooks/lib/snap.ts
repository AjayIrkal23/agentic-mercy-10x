// Pure snapshot of the runtime for the view models and the session_state tool.

import type { KnownCommand, Ledger } from '../../types'
import { lastEvidenceAt, loops, runningAgents } from './ledger'
import { clockLabel } from './resume'
import { hostOffsetMinutes, rt } from './runtime'
import type { Snapshot } from './views'

export function snapshot(now: number): Snapshot {
  return {
    now,
    ledger: rt.ledger,
    brain: rt.brain,
    contextTokens: rt.contextTokens,
    contextPct: rt.contextPct,
    costUsd: rt.costUsd,
    resumeLabel: rt.resumeAt && !rt.resumeNative ? clockLabel(rt.resumeAt, now, hostOffsetMinutes()) : undefined,
    deck: rt.deck,
    offset: hostOffsetMinutes(),
    errors: rt.health.errors,
  }
}

/** The check command that last passed here: this session's, else the repo brain's best. */
export function knownCheck(l: Ledger, known: Record<string, KnownCommand> | undefined): string | undefined {
  const here = [...l.commands].reverse().find(c => c.ok && c.verify.some(k => k !== 'lint'))
  if (here) return here.command
  const ranked = Object.values(known ?? {})
    .filter(k => k.kind !== 'lint' && k.passes > 0)
    .sort((a, b) => Number(b.kind === 'test') - Number(a.kind === 'test') || b.passes - a.passes || b.lastAt - a.lastAt)
  return ranked[0]?.command
}

/** The session_state tool's answer: compact, model-facing JSON. */
export function sessionState(now: number): Record<string, unknown> {
  const l = rt.ledger
  const since = lastEvidenceAt(l)
  return {
    turn: l.turn,
    elapsed: `${Math.round((now - l.startedAt) / 60000)} min`,
    contextTokens: rt.contextTokens,
    repo: rt.repoRoot ?? null,
    branch: rt.branch ?? null,
    files: Object.values(l.files)
      .sort((a, b) => b.lastAt - a.lastAt)
      .slice(0, 40)
      .map(f => ({ path: f.path, edits: f.edits, code: f.code, changedAfterLastPassingCheck: f.code && f.lastAt > since, bySubagent: f.agents.some(a => a !== '') })),
    lastPassingCheck: since ? { at: new Date(since).toISOString(), kinds: Object.keys(l.lastPass) } : null,
    knownCheckCommand: knownCheck(l, rt.brain?.commands) ?? null,
    recentCommands: l.commands.slice(-12).map(c => ({ command: c.command, ok: c.ok, kinds: c.kinds, ms: c.ms, error: c.error })),
    repeatedFailures: loops(l).map(f => ({ command: f.command, times: f.n, error: f.sig })),
    agents: { total: l.agents.length, running: runningAgents(l).map(a => ({ type: a.type, description: a.description, model: a.model })) },
    skillsLoaded: l.skills,
    mcpServersUsed: Object.keys(l.mcp),
  }
}
