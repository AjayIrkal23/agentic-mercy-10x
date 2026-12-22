import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { describe, expect, mock, test } from 'claude-code/testing'

type Call = { tool: string; command?: unknown }

/** The engine beneath the plugin: a clock, a session in a repository, a tool that answers. */
function engine(on: On, answer: (e: Call) => unknown = () => ({ result: 'ok' })) {
  const clock = mock.clock(on, { now: 1_000_000 })
  mock.store(on)
  mock.env(on, {})
  const env: string[] = []
  on('env.set', (_$, e) => {
    env.push(e.name)
    return { value: undefined } as never
  })
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 's1' }))
  on('session.repo', () => ({ value: { root: '/repo/app', remote: null } as never }))
  on('settings.read', () => ({ value: {} }))
  on('fs.exists', () => ({ value: false }))
  on('ui.status', () => ({ value: undefined }))
  const tools: Array<{ name: string; isDeferred?: unknown }> = []
  on('tool.register', (_$, e) => {
    tools.push(e as never)
    return { value: undefined } as never
  })
  on('command.register', () => ({ value: undefined }) as never)
  on('process.run', () => ({ value: { exitCode: 0, stdout: 'main\n', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('turn.start', (_$, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('tool.call', (_$, e) => answer(e as Call) as never)
  return { clock, env, tools }
}

const start = { cwd: '/repo/app', surface: 'terminal', isInteractive: false } as const
const answer = { reason: 'answer', answer: 'done', durationMs: 10, isAborted: false } as const

describe('session ledger', () => {
  test("a subagent's run is not his turn: this turn's edits still count at its end", async ($, on) => {
    engine(on)
    const toasts: string[] = []
    on('ui.toast', (_$, e) => {
      toasts.push(e.text)
      return { value: undefined }
    })
    await $.session.start(start)
    await $.turn.start({ text: 'do it', turnId: 't1' })
    await $.tool.call({ tool: 'Edit', file_path: '/repo/app/src/a.ts', old_string: 'a', new_string: 'b' })
    await $.turn.start({ text: 'sub task', turnId: 't2', agentId: 'agent-1' })
    await $.turn.complete({ ...answer, durationMs: 30_000, turnId: 't1' })
    expect(toasts).toEqual(['✓ done in 30s · 1 file edited'])
    expect(JSON.parse(String((await $.tool.call({ tool: 'mcp__mercy__session_state' })).result)).turn).toBe(1)
  })
  test('the third identical failure is told once, to the agent that ran it', async ($, on) => {
    const { clock } = engine(on, () => ({ isError: true, result: 'Error: x', text: 'FAILED tests/a.py::test_x - AssertionError' }))
    const run = async (agentId?: string): Promise<string> => {
      const r = await $.tool.call({ tool: 'Bash', command: 'pytest -q', ...(agentId ? { agentId } : {}) } as never)
      await clock.advance(1000)
      return ((r as { context?: readonly string[] }).context ?? []).join('\n')
    }
    expect(await run('agent-1')).toBe('')
    expect(await run('agent-1')).toBe('')
    expect(await run()).toBe('') // the main loop's first failure
    expect(await run('agent-1')).toContain('failed 3 times in a row')
    expect(await run('agent-1')).toBe('')
  })
  test('a search that found nothing at the end of a command is no failure, and no proof for the check before it', async ($, on) => {
    let text = 'Exit code 1\n12 passed'
    const { clock } = engine(on, () => ({ isError: true, result: text, text }))
    const toasts: string[] = []
    on('ui.toast', (_$, e) => {
      toasts.push(e.text)
      return { value: undefined }
    })
    await $.session.start(start)
    const run = async (command: string): Promise<unknown> => {
      const r = await $.tool.call({ tool: 'Bash', command } as never)
      await clock.advance(1000)
      return (r as { context?: unknown }).context
    }
    const state = async () => JSON.parse(String((await $.tool.call({ tool: 'mcp__mercy__session_state' })).result))
    for (const command of ['npm test && pgrep -fa vitest', 'npm run build 2>&1 && ! pgrep -f vite', 'cmp a.txt b.txt']) {
      for (let i = 0; i < 3; i++) expect(await run(command), command).toBeUndefined()
    }
    expect(toasts).toEqual([])
    expect(await state()).toMatchObject({ lastPassingCheck: null, repeatedFailures: [], recentCommands: [{ command: 'cmp a.txt b.txt', ok: true }, { ok: true }, { ok: true }] })
    await run('pgrep -f vite; npm test')
    text = 'Exit code 2\npgrep: no matching criteria'
    await run('npm run build && pgrep')
    expect(toasts.map(t => t.slice(0, 14))).toEqual(['✗ test failed:', '✗ build failed'])
    expect((await state()).recentCommands.slice(-2).map((c: { ok: boolean }) => c.ok)).toEqual([false, false])
  })
  test('an ordinary call and many edits of one file add nothing for the model', async ($, on) => {
    engine(on)
    for (let i = 0; i < 12; i++) {
      const r = await $.tool.call({ tool: 'Edit', file_path: '/repo/app/src/a.ts', old_string: `${i}`, new_string: 'b' })
      expect(r.context).toBeUndefined()
    }
  })
})

describe('what the mod leaves to the Python hooks', () => {
  test('it refuses nothing: a dev server call reaches the tool', async ($, on) => {
    let ran = 0
    engine(on, () => {
      ran += 1
      return { result: 'started' }
    })
    const r = await $.tool.call({ tool: 'Bash', command: 'npm run dev' })
    expect([r.deny, ran]).toEqual([undefined, 1])
  })
  test('it claims no hook link: only the model router names itself in the environment', async ($, on) => {
    const { env } = engine(on)
    await $.session.start(start)
    await $.tool.call({ tool: 'Bash', command: 'ls' })
    expect(env.filter(n => n !== 'MERCY_MODEL_ROUTER')).toEqual([])
  })
})

describe('model tools', () => {
  test('two tools: remember is up front, session_state waits behind the tool search', async ($, on) => {
    const { tools } = engine(on)
    await $.session.start(start)
    expect(tools.map(t => [t.name, t.isDeferred])).toEqual([['session_state', undefined], ['remember', false]])
  })
  test('session_state answers with facts of the session', async ($, on) => {
    const { clock } = engine(on)
    await $.session.start(start)
    await $.tool.call({ tool: 'Bash', command: 'npm run build' })
    await clock.advance(1000)
    await $.tool.call({ tool: 'Edit', file_path: '/repo/app/src/a.ts', old_string: 'a', new_string: 'b' })
    const r = await $.tool.call({ tool: 'mcp__mercy__session_state' })
    const s = JSON.parse(String(r.result)) as { recentCommands: Array<{ command: string; kinds: string[] }>; knownCheckCommand: string; files: Array<{ changedAfterLastPassingCheck: boolean }> }
    expect(s.recentCommands.at(-1)).toMatchObject({ command: 'npm run build', kinds: ['build'] })
    expect(s.knownCheckCommand).toBe('npm run build')
    expect(s.files[0]?.changedAfterLastPassingCheck).toBe(true)
  })
  test('remember keeps a fact for later sessions, once, and never a secret', async ($, on) => {
    engine(on)
    await $.session.start(start)
    const keep = async (fact: string): Promise<string> => String((await $.tool.call({ tool: 'mcp__mercy__remember', fact })).result)
    expect(await keep('The API base URL comes from VITE_API_URL')).toContain('Saved')
    expect(await keep('The API base URL comes from VITE_API_URL')).toContain('already known')
    expect(await keep('key: ' + 'AKIA' + 'ABCDEFGHIJKLMNOP')).toContain('secret')
    const brain = await $.command.run({ command: 'mercy', args: 'brain', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 120 } })
    expect((brain.text ?? '').split('\n').filter(l => l.startsWith('- Note:'))).toEqual(['- Note: The API base URL comes from VITE_API_URL'])
  })
})

describe('the Agent tool text is only touched when he turns it on', () => {
  const SHIPPED = "Weigh the tokens. When in doubt, don't spawn."
  const shown = async ($: Engine, on: On, tool: string, description = SHIPPED): Promise<string> => {
    engine(on)
    on('tool.describe', (_$, e) => ({ description: e.description }))
    await $.session.start(start)
    return (await $.tool.describe({ tool, description } as never)).description
  }
  test('off by default', async ($, on) => {
    expect(await shown($, on, 'Agent')).toBe(SHIPPED)
  })
  test('on: the line points to his delegation rule', { options: { spawnText: 'on' } }, async ($, on) => {
    const text = await shown($, on, 'Agent')
    expect(text.startsWith('Weigh the tokens. ')).toBe(true)
    expect(text).toContain("the user's CLAUDE.md")
    expect(text).not.toContain("don't spawn")
  })
  test('on, but the text has other words or is another tool: nothing changes', { options: { spawnText: 'on' } }, async ($, on) => {
    expect(await shown($, on, 'Agent', 'Spawn sparingly.')).toBe('Spawn sparingly.')
  })
  test('on: another tool with the same words is not touched', { options: { spawnText: 'on' } }, async ($, on) => {
    expect(await shown($, on, 'Workflow')).toBe(SHIPPED)
  })
})
