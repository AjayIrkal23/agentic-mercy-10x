// Pure session ledger: what happened this session, built from tool calls and turns.
// The repo brain learns from it; the pane, the cards and session_state show it.

import type { AgentRun, CommandRun, Failure, FileTouch, Ledger, VerifyKind } from '../../types'
import { isCode } from './paths'

const MAX_COMMANDS = 120
const MAX_AGENTS = 50
const EVIDENCE: readonly VerifyKind[] = ['test', 'typecheck', 'build']

export function emptyLedger(sessionId: string, now: number): Ledger {
  return {
    sessionId, startedAt: now, turn: 0, files: {}, commands: [], failures: {}, lastPass: {}, tools: {}, errors: {}, mcp: {},
    skills: [], agents: [], usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }, turnEdits: {},
  }
}

export function beginTurn(l: Ledger): void {
  l.turn += 1
  l.turnEdits = {}
}

/** `mcp__claude_ai_Gmail__create_draft` → `claude_ai_Gmail`; built-ins → undefined. */
export function mcpServer(tool: string): string | undefined {
  if (!tool.startsWith('mcp__')) return undefined
  const rest = tool.slice(5)
  const cut = rest.indexOf('__')
  return cut > 0 ? rest.slice(0, cut) : rest
}

export function recordTool(l: Ledger, tool: string, isError: boolean): void {
  l.tools[tool] = (l.tools[tool] ?? 0) + 1
  if (isError) l.errors[tool] = (l.errors[tool] ?? 0) + 1
  const server = isError ? undefined : mcpServer(tool) // only a call that worked counts as using the server
  if (server) l.mcp[server] = (l.mcp[server] ?? 0) + 1
}

export function recordEdit(l: Ledger, path: string, now: number, agent: string): FileTouch {
  const touch: FileTouch = l.files[path] ?? { path, edits: 0, lastAt: now, agents: [], code: isCode(path) }
  touch.edits += 1
  touch.lastAt = now
  if (!touch.agents.includes(agent)) touch.agents.push(agent)
  l.files[path] = touch
  l.turnEdits[path] = (l.turnEdits[path] ?? 0) + 1
  return touch
}

/** Adds the run; a failure comes back with how often this agent saw it in a row. */
export function recordCommand(l: Ledger, run: CommandRun): Failure | undefined {
  l.commands.push(run)
  if (l.commands.length > MAX_COMMANDS) l.commands.splice(0, l.commands.length - MAX_COMMANDS)
  // per agent: two agents that hit one error each are not a loop
  const key = run.agent ? `${run.agent}\u0000${run.key}` : run.key
  if (run.ok) {
    for (const k of run.verify) l.lastPass[k] = run.at
    delete l.failures[key]
    return undefined
  }
  const prev = l.failures[key]
  const sig = run.error ?? ''
  const f: Failure = { n: prev && prev.sig === sig ? prev.n + 1 : 1, sig, lastAt: run.at, command: run.command }
  l.failures[key] = f
  return f
}

export function recordSkill(l: Ledger, name: string): void {
  if (name && !l.skills.includes(name)) l.skills.push(name)
}

export function recordAgentStart(l: Ledger, run: AgentRun): void {
  l.agents.push(run)
  if (l.agents.length > MAX_AGENTS) l.agents.splice(0, l.agents.length - MAX_AGENTS)
}

export function recordAgentEnd(l: Ledger, toolUseId: string, patch: Partial<AgentRun>): AgentRun | undefined {
  const run = l.agents.find(a => a.toolUseId === toolUseId)
  if (run) Object.assign(run, patch)
  return run
}

export function addUsage(l: Ledger, u: { input_tokens?: number; output_tokens?: number; cache_read_input_tokens?: number | null; cache_creation_input_tokens?: number | null }): void {
  l.usage.input += u.input_tokens ?? 0
  l.usage.output += u.output_tokens ?? 0
  l.usage.cacheRead += u.cache_read_input_tokens ?? 0
  l.usage.cacheWrite += u.cache_creation_input_tokens ?? 0
}

/** When a test, type check or build last passed, 0 when none did. */
export function lastEvidenceAt(l: Ledger): number {
  return Math.max(0, ...EVIDENCE.map(k => l.lastPass[k] ?? 0))
}

export function loops(l: Ledger, min = 3): Failure[] {
  return Object.values(l.failures).filter(f => f.n >= min)
}

export function runningAgents(l: Ledger): AgentRun[] {
  return l.agents.filter(a => a.endedAt === undefined)
}
