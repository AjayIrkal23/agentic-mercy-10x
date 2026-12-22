// Session lifecycle: one-time init, turn bookkeeping, token usage, the repo brain's
// persistence, and a clean start when the conversation changes inside one process.

import type { EngineInterface, On } from 'claude-code'

import type { Ledger, RepoFacts } from '../../types'
import { applyMarkers, emptyFacts, learnCommands, learnFixes, MARKERS, mergeFacts, storeKey } from '../lib/brain'
import { ASK_FILTERS, gitEnv, ownFilters } from '../lib/gitenv'
import { hooksDirFrom, pythonFrom } from '../lib/hostconfig'
import { addUsage, beginTurn, emptyLedger, recordAgentEnd } from '../lib/ledger'
import { defaultPython, isWindowsEnv } from '../lib/os'
import { join } from '../lib/paths'
import { dropResume, dropTimers, featureHealth, noteError, resumeKey, rt, ui, withErrors } from '../lib/runtime'
import { snapshot } from '../lib/snap'
import { COMMAND_SPECS, TOOL_SPECS } from '../lib/specs'
import { isScratchRoot } from '../lib/storekeys'
import { statusText } from '../lib/views'

const LEDGER = { plugin: 'mercy', key: 'ledger' } as const
const BRAIN = { plugin: 'mercy', key: 'brain' } as const
const HEALTH = { plugin: 'mercy', key: 'health' } as const
const DECK = { plugin: 'mercy', key: 'deck' } as const

function copy(f: RepoFacts): RepoFacts {
  return JSON.parse(JSON.stringify(f)) as RepoFacts
}

/** Writes the brain merged over what other sessions stored since this one read it. */
async function saveBrain($: EngineInterface): Promise<void> {
  if (!rt.brain || !rt.repoRoot) return
  const key = storeKey(rt.repoRoot)
  const merged = mergeFacts((await $.store.get(key)) as RepoFacts | undefined, rt.brainBase, rt.brain)
  await $.store.set(key, merged)
  rt.brain = merged
  rt.brainBase = copy(merged)
  await $.state.set(BRAIN, rt.brain)
}

async function loadBrain($: EngineInterface, now: number, reload: boolean): Promise<void> {
  // temp-dir repos (e2e clones, mktemp) are not worth remembering
  if (rt.options.brain !== 'on' || !rt.repoRoot || isScratchRoot(rt.repoRoot)) {
    rt.brain = null
    return
  }
  const stored = (await $.store.get(storeKey(rt.repoRoot))) as RepoFacts | undefined
  const valid = stored && typeof stored === 'object' && typeof stored.root === 'string'
  rt.brainBase = valid ? copy(stored) : null
  const facts = valid ? copy(stored) : emptyFacts(rt.repoRoot, now)
  const present: string[] = []
  for (const [file] of MARKERS) if (await $.fs.exists(join(rt.repoRoot, file))) present.push(file)
  applyMarkers(facts, present)
  if (!reload) {
    facts.sessions += 1
    facts.updatedAt = now
  }
  rt.brainCursor = facts.updatedAt
  rt.brain = facts
  await saveBrain($)
}

async function init($: EngineInterface, interactive: boolean): Promise<void> {
  const now = await $.clock.now()
  rt.interactive = interactive
  rt.stays = interactive || (await $.env.get('CLAUDE_CODE_ENVIRONMENT_KIND')) === 'bridge'
  rt.sessionId = await $.session.id()
  rt.repoRoot = (await $.session.repo())?.root
  rt.hooksDir = hooksDirFrom($.plugin.root)
  rt.windows = isWindowsEnv(await $.env.get('OS'))
  rt.systemRoot = rt.windows ? (await $.env.get('SystemRoot')) || undefined : undefined // system tools by absolute path
  rt.python = pythonFrom(await $.settings.read()) ?? defaultPython(rt.windows)
  const held = (await $.state.get(LEDGER)).value
  const reload = held !== undefined && held.sessionId === rt.sessionId
  rt.ledger = reload ? (held as Ledger) : emptyLedger(rt.sessionId, now)
  await loadBrain($, now, reload)
  for (const spec of TOOL_SPECS) await $.tool.register({ ...spec, inputSchema: JSON.parse(JSON.stringify(spec.inputSchema)) })
  for (const spec of COMMAND_SPECS) await $.command.register({ ...spec }).catch(err => noteError(`/${spec.name}`, err))
  if (rt.repoRoot) {
    const filters = await $.process.run(ASK_FILTERS, { cwd: rt.repoRoot, timeoutMs: 3000 }).then(r => ownFilters(r.stdout), () => [])
    rt.gitEnv = gitEnv(filters, await $.env.get('GIT_CONFIG_COUNT'))
    const head = await $.process.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], { cwd: rt.repoRoot, timeoutMs: 3000, env: rt.gitEnv })
    rt.branch = head.exitCode === 0 ? head.stdout.trim() : undefined
  }
  rt.health.features = withErrors(rt.health.features, featureHealth(rt.options))
  await $.state.set(HEALTH, rt.health)
  if (ui().status) $.ui.status(statusText(snapshot(now)))
}

export function registerLifecycle(on: On): void {
  on('session.start', async ($, e, next) => {
    try {
      await init($, e.isInteractive)
    } catch (err) {
      noteError('session.start', err)
    }
    return next(e)
  })

  on('classic.SessionStart', async ($, e, next) => {
    const r = await next(e)
    try {
      if (e.source !== 'clear' && e.session_id === rt.sessionId) return r
      // /clear or an in-process /resume: another conversation in this process
      if (dropResume()) await $.store.delete(resumeKey(rt.sessionId))
      rt.sessionId = e.session_id || (await $.session.id())
      rt.ledger = emptyLedger(rt.sessionId, await $.clock.now())
      rt.deck = { ...rt.deck, sessionId: rt.sessionId, todos: [], turns: [] }
      await $.state.set(LEDGER, rt.ledger)
      await $.state.set(DECK, rt.deck)
    } catch (err) {
      noteError('classic.SessionStart', err)
    }
    return r
  })

  on('turn.start', async ($, e, next) => {
    try {
      // a subagent's run is a turn as well: it neither counts as his turn nor ends the wait for a reset
      if (e.agentId === undefined) {
        beginTurn(rt.ledger)
        if (dropResume()) await $.store.delete(resumeKey(rt.sessionId))
      }
    } catch (err) {
      noteError('turn.start', err)
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const r = await next(e)
    try {
      const now = await $.clock.now()
      if (e.agentId !== undefined) {
        const run = rt.ledger.agents.find(a => a.id === e.agentId)
        if (run) recordAgentEnd(rt.ledger, run.toolUseId, { endedAt: now, ok: e.reason === 'answer', tokens: (run.tokens ?? 0) + (e.usage?.output_tokens ?? 0) })
      } else {
        if (e.reason === 'answer') rt.resumeAttempts = 0
        if (e.usage) addUsage(rt.ledger, e.usage)
        if (rt.brain && rt.repoRoot) {
          learnCommands(rt.brain, rt.ledger.commands, rt.brainCursor)
          learnFixes(rt.brain, rt.ledger)
          rt.brain.updatedAt = now
          rt.brainCursor = now
          await saveBrain($)
        }
      }
      await $.state.set(LEDGER, rt.ledger)
      rt.lastFlush = now
      if (ui().status) $.ui.status(statusText(snapshot(now)))
    } catch (err) {
      noteError('turn.complete', err)
    }
    return r
  })

  on('session.end', async ($, e, next) => {
    try {
      await saveBrain($)
      // /clear and an in-process resume end the conversation, not the process: no session.start
      // follows them, so the pollers stay
      if (e.reason !== 'clear' && e.reason !== 'resume') dropTimers()
    } catch (err) {
      noteError('session.end', err)
    }
    return next(e)
  })
}
