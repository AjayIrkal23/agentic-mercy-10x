// A small engine beneath the plugin for the UI and alert tests: one GitHub repository with
// a failing pull request, processes that answer, a store, and a record of what came out.

import type { On } from 'claude-code'
import { mock } from 'claude-code/testing'

const STATUS = '# branch.oid abc1234def\n# branch.head main\n# branch.upstream origin/main\n# branch.ab +1 -0\n1 .M N... 100644 100644 100644 a b src/a.ts\n? notes.md\n'
const PR = JSON.stringify({
  number: 12, title: 'Export', state: 'OPEN', url: 'https://github.com/o/r/pull/12', isDraft: false, reviewDecision: '',
  statusCheckRollup: [{ name: 'lint', status: 'COMPLETED', conclusion: 'FAILURE' }, { name: 'test', status: 'COMPLETED', conclusion: 'SUCCESS' }],
})
export const presentation = { isFullscreen: true, columns: 160 }
export const PANE = { title: 'mercy pulse', isFocused: true, bodyColumns: 90, placement: 'dock' as const, scroll: { offset: 0, bodyRows: 40 }, view: {} }
export const BAND = { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 12, bodyColumns: 100, scroll: { offset: 0, bodyRows: 12 }, view: {} }

type WorldOpts = {
  testFails?: () => boolean; ghTimesOut?: () => boolean; head?: () => string
  windows?: boolean // mock.env OS=Windows_NT: the plugin picks its Windows branch
  systemRoot?: string // mock.env SystemRoot (with `windows`): system tools are spawned by absolute path
  exit?: Record<string, number> // argv[0] → exit code (stderr "boom") for the processes the world does not answer itself
  spawn?: (argv: readonly string[], env?: Record<string, string>) => number | undefined // an exit code forced for one spawn
  filters?: string // what git answers about the filters in its settings: `<scope>\0<key>\n<value>\0`...
}

export function world(on: On, opts: WorldOpts = {}) {
  const clock = mock.clock(on, { now: 1_000_000 })
  mock.store(on)
  mock.env(on, opts.windows ? { OS: 'Windows_NT', ...(opts.systemRoot ? { SystemRoot: opts.systemRoot } : {}) } : {})
  const runs: string[] = []
  const calls: Array<{ argv: readonly string[]; env?: Record<string, string>; timeoutMs?: number }> = []
  const toasts: string[] = []
  const statuses: string[] = []
  const opened: string[] = []
  const out = (stdout: string, exitCode = 0, stderr = '') => ({ value: { exitCode, stdout, stderr, isStdoutTruncated: false, isStderrTruncated: false } })
  on('session.repo', () => ({ value: { root: '/r', remote: 'git@github.com:o/r.git', internal: false, name: null } }))
  on('session.id', () => ({ value: 's1' }))
  on('session.usage', () => ({ value: { startedAt: 0, context: { window: 200_000, percent: 20 }, rateLimits: [], cost: { usd: 1 } } }) as never)
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('session.measure', () => ({ changed: [] }) as never)
  on('settings.read', () => ({ value: {} }))
  on('tool.register', () => ({ value: undefined }) as never)
  on('command.register', () => ({ value: undefined }) as never)
  on('fs.read', () => ({ value: '{}' }))
  on('fs.exists', () => ({ value: false }))
  on('ui.status', (_$, e) => {
    if (e.text) statuses.push(e.text)
    return { value: undefined }
  })
  on('ui.toast', (_$, e) => {
    toasts.push(e.text)
    return { value: undefined }
  })
  on('ui.open', (_$, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } } as never
  })
  on('turn.complete', (_$, e) => ({ text: e.answer, reason: 'answer', usage: e.usage }) as never)
  on('turn.start', (_$, e) => ({ turnId: e.turnId }))
  on('classic.SessionStart', () => ({}))
  on('classic.Notification', () => ({}))
  on('process.run', (_$, e) => {
    const a = e.argv
    runs.push(a.join(' '))
    calls.push({ argv: a, env: e.init?.env, timeoutMs: e.init?.timeoutMs })
    const forced = opts.spawn?.(a, e.init?.env)
    if (forced) return out('', forced, 'boom')
    if (a[0] === 'git') {
      if (a.includes('--show-scope')) return out(opts.filters ?? '')
      if (a.includes('status')) return out(opts.head ? STATUS.replace('abc1234def', opts.head()) : STATUS)
      if (a.includes('diff')) return out('4\t2\tsrc/a.ts\n')
      if (a.includes('log')) return out('abc1234\x1ffeat: export\x1f1000\n')
      return out(a.includes('config') ? 'me@example.com\n' : 'main\n')
    }
    if (a[0] === 'gh') {
      if (a[1] === 'pr' && opts.ghTimesOut?.()) throw new Error('gh pr view: still running after 20000 ms')
      return out(a[1] === '--version' ? 'gh version 2.80.0' : PR)
    }
    const code = opts.exit?.[a[0] ?? '']
    return out('', code ?? 0, code ? 'boom' : '')
  })
  on('tool.call', (_$, e) => {
    if (e.tool === 'Bash') return (opts.testFails?.() ? { isError: true, result: 'x', text: 'FAILED test_a' } : { result: 'ok', text: '3 passed' }) as never
    return { result: e.tool === 'Write' ? { filePath: '/r/src/a.ts' } : {} } as never
  })
  return { clock, runs, calls, toasts, statuses, opened }
}

export type World = ReturnType<typeof world>
type Starter = { session: { start(input: { cwd: string; surface: 'terminal'; isInteractive: boolean }): Promise<unknown> } }

export async function boot($: Starter, w: World): Promise<void> {
  await $.session.start({ cwd: '/r', surface: 'terminal', isInteractive: true })
  await w.clock.advance(1500)
}

export type Runner = { command: { run(input: { command: string; args: string; origin: { kind: 'composer' }; presentation: typeof presentation }): Promise<{ text?: string }> } }

/** Runs a slash command and gives its one line back. */
export async function cmd($: Runner, command: string, args = ''): Promise<string> {
  return (await $.command.run({ command, args, origin: { kind: 'composer' }, presentation })).text ?? ''
}
