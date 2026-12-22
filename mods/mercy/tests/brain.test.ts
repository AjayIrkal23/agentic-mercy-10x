import type { On } from 'claude-code'
import { describe, expect, mock, test } from 'claude-code/testing'

import type { KnownCommand, RepoFacts } from '../types'
import { addNote, applyMarkers, brainSection, emptyFacts, forgotten, learnCommands, learnFixes, mergeFacts, storeKey } from '../hooks/lib/brain'
import { emptyLedger, recordCommand, recordEdit } from '../hooks/lib/ledger'
import { withErrors } from '../hooks/lib/runtime'
import { isScratchRoot, sweepable, sweepStore } from '../hooks/lib/storekeys'

const DAY = 86_400_000
const cmd = (passes: number, lastAt: number): KnownCommand => ({ command: 'npm test', kind: 'test', passes, fails: 0, lastAt, lastOk: true, ms: 100 })
const facts = (patch: Partial<RepoFacts>): RepoFacts => ({ ...emptyFacts('/r', 0), ...patch })

describe('what a repository teaches', () => {
  test('check commands, fixes and notes become one section; other commands do not', () => {
    const f = emptyFacts('/r/app', 0)
    const l = emptyLedger('s', 0)
    recordCommand(l, { key: 'pnpm test', command: 'pnpm test', kinds: ['test'], verify: ['test'], ok: false, at: 10, ms: 900, turn: 1, agent: '', error: 'FAIL src/a.test.ts' })
    recordEdit(l, '/r/app/src/a.ts', 20, '')
    recordCommand(l, { key: 'pnpm test', command: 'pnpm test', kinds: ['test'], verify: ['test'], ok: true, at: 30, ms: 1200, turn: 1, agent: '' })
    recordCommand(l, { key: 'ls', command: 'ls', kinds: ['other'], verify: [], ok: true, at: 31, ms: 5, turn: 1, agent: '' })
    learnCommands(f, l.commands, 0)
    learnFixes(f, l)
    expect(Object.keys(f.commands)).toEqual(['pnpm test'])
    expect(f.commands['pnpm test']?.passes).toBe(1)
    expect(f.fixes[0]?.files).toEqual(['src/a.ts'])
    expect(addNote(f, 'API base URL comes from VITE_API_URL', 40)).toBe(true)
    expect(addNote(f, 'API base URL comes from VITE_API_URL', 41)).toBe(false)
    applyMarkers(f, ['pnpm-lock.yaml', 'vite.config.ts'])
    const s = brainSection(f) ?? ''
    expect(s).toContain('`pnpm test`')
    expect(s).toContain('pnpm, vite')
    expect(s).toContain('VITE_API_URL')
    expect(brainSection(emptyFacts('/r/x', 0))).toBeUndefined()
    expect(storeKey('Z:\\Work\\Proj')).toBe('repo:z:/work/proj')
  })
  test('every note reaches the later sessions, whole, however many long commands and fixes the repository has', () => {
    const f = emptyFacts('/r/app', 0)
    for (let i = 0; i < 14; i++) f.commands[`c${i}`] = { ...cmd(2, i), command: `npm test -- ${'x'.repeat(185)}` }
    f.fixes = Array.from({ length: 8 }, (_, i) => ({ command: 'npm test', error: `e${i} ${'y'.repeat(100)}`, files: ['src/a.ts'], at: i }))
    const notes = Array.from({ length: 24 }, (_, i) => `note ${i} ${'z'.repeat(280)}.`)
    notes.forEach((n, i) => addNote(f, n, i))
    const lines = (brainSection(f) ?? '').split('\n')
    expect(notes.filter(n => !lines.includes(`- Note: ${n}`))).toEqual([])
    expect(lines.filter(l => l.includes('Verified command')).every(l => l.endsWith(')'))).toBe(true) // none cut in the middle
    expect(lines.at(-1)).toContain('mcp__mercy__remember')
  })
  test('two sessions at once: both keep their passes, notes and session counts', () => {
    const base = facts({ commands: { 'npm test': cmd(2, 10) }, sessions: 3, notes: [{ text: 'a', at: 1 }] })
    const stored = facts({ commands: { 'npm test': cmd(4, 30) }, sessions: 4, notes: [{ text: 'a', at: 1 }, { text: 'b', at: 25 }] })
    const mine = facts({
      commands: { 'npm test': cmd(3, 20), 'npm run build': { ...cmd(1, 21), command: 'npm run build', kind: 'build' } },
      sessions: 4, notes: [{ text: 'a', at: 1 }, { text: 'c', at: 22 }],
    })
    const m = mergeFacts(stored, base, mine)
    expect([m.commands['npm test']?.passes, m.commands['npm test']?.lastAt, m.commands['npm run build']?.passes, m.sessions]).toEqual([5, 30, 1, 5])
    expect(m.notes.map(n => n.text)).toEqual(['a', 'c', 'b'])
    expect(mergeFacts(undefined, null, mine)).toEqual(mine)
  })
})

describe('store housekeeping', () => {
  test('scratch roots are not repos worth a brain', () => {
    for (const r of ['/tmp/scratch/x', '/var/tmp/y', '/private/tmp/z', '/var/folders/ab/T/q', 'D:\\Profiles\\u\\AppData\\Local\\Temp\\w']) expect(isScratchRoot(r), r).toBe(true)
    for (const r of ['/repo/code/app', 'D:\\Projects\\app']) expect(isScratchRoot(r), r).toBe(false)
  })
  test('old, scratch and retired keys go; fresh ones and the saved resume of this session stay', () => {
    const now = 400 * DAY
    const entries: Array<[string, unknown]> = [
      ['repo:/tmp/scratch/x', facts({ root: '/tmp/scratch/x', updatedAt: now })],
      ['repo:/repo/old', facts({ root: '/repo/old', updatedAt: now - 91 * DAY })],
      ['repo:/repo/noted', facts({ root: '/repo/noted', updatedAt: now - 91 * DAY, notes: [{ text: 'a', at: 1 }] })], // what somebody noted stays
      ['repo:/repo/fresh', facts({ root: '/repo/fresh', updatedAt: now - DAY })],
      ['deps:/repo/fresh', { at: now }],
      ['recap:/repo/fresh', { at: now }],
      ['resume:s1', { at: now + 3 * DAY }],
      ['resume:other', { at: now - 7 * 3_600_000 }],
    ]
    expect(entries.every(([k]) => sweepable(k))).toBe(true)
    expect(sweepable('ui:prefs')).toBe(false)
    const sweep = sweepStore(entries, { now, resumeKey: 'resume:s1', rearm: true })
    expect(sweep.drop.sort()).toEqual(['deps:/repo/fresh', 'recap:/repo/fresh', 'repo:/repo/old', 'repo:/tmp/scratch/x', 'resume:other'])
    expect(sweep.rearmAt).toBe(now + 3 * DAY)
  })
  test('a resume that is due waits a minute; one long past is dropped', () => {
    const at = (age: number) => sweepStore([['resume:s1', { at: 10 * DAY - age }]], { now: 10 * DAY, resumeKey: 'resume:s1', rearm: true })
    expect(at(3_600_000).rearmAt).toBe(10 * DAY + 60_000)
    expect(at(7 * 3_600_000)).toEqual({ drop: ['resume:s1'] })
  })
})

test('a feature whose register threw stays marked error after session start', () => {
  expect(withErrors({ pulse: 'error', brain: 'on' }, { pulse: 'on', brain: 'off' })).toEqual({ pulse: 'error', brain: 'off' })
})

/** A session in `root` over a store the test can read and write (values copied, as the engine does). */
function world(on: On, root: string, entries: Record<string, unknown>) {
  const clock = mock.clock(on, { now: 400 * DAY })
  const store = new Map<string, string>(Object.entries(entries).map(([k, v]) => [k, JSON.stringify(v)]))
  on('store.get', (_$, e) => ({ value: store.has(e.key) ? JSON.parse(store.get(e.key) as string) : undefined }))
  on('store.set', (_$, e) => {
    store.set(e.key, JSON.stringify(e.value))
    return { value: undefined }
  })
  on('store.delete', (_$, e) => {
    store.delete(e.key)
    return { value: undefined }
  })
  on('store.keys', () => ({ value: [...store.keys()] }))
  mock.env(on, {})
  on('session.start', (_$, e) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 's1' }))
  on('session.repo', () => ({ value: { root, remote: null } as never }))
  on('settings.read', () => ({ value: {} }))
  on('fs.read', () => ({ value: '{}' }))
  on('fs.exists', () => ({ value: false }))
  on('ui.status', () => ({ value: undefined }))
  on('ui.toast', () => ({ value: undefined }))
  on('ui.open', () => ({ value: { isPlaced: true } }) as never)
  on('tool.register', () => ({ value: undefined }) as never)
  on('command.register', () => ({ value: undefined }) as never)
  on('process.run', () => ({ value: { exitCode: 0, stdout: 'main\n', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  on('turn.complete', () => ({ text: '' }))
  on('tool.call', () => ({ result: 'ok' }) as never)
  return Object.assign(store, { clock })
}

const read = (store: Map<string, string>, key: string): RepoFacts => JSON.parse(store.get(key) ?? 'null') as RepoFacts

describe('brain persistence through the engine', () => {
  test('session start prunes stale and scratch repo keys', async ($, on) => {
    const store = world(on, '/repo/app', {
      'repo:/tmp/scratch/x': facts({ root: '/tmp/scratch/x', updatedAt: 400 * DAY }),
      'repo:/repo/old': facts({ root: '/repo/old', updatedAt: 300 * DAY }),
    })
    await $.session.start({ cwd: '/repo/app', surface: 'terminal', isInteractive: true })
    expect([...store.keys()]).toEqual(['repo:/repo/app'])
  })
  test('a session in a scratch repo writes no brain', async ($, on) => {
    const store = world(on, '/tmp/scratch/e2e', {})
    await $.session.start({ cwd: '/tmp/scratch/e2e', surface: 'terminal', isInteractive: false })
    expect([...store.keys()]).toEqual([])
  })
  test("another session's write between turns is merged, not overwritten", async ($, on) => {
    const store = world(on, '/repo/app', { 'repo:/repo/app': facts({ root: '/repo/app', commands: { 'npm test': cmd(2, 10) }, updatedAt: 399 * DAY }) })
    await $.session.start({ cwd: '/repo/app', surface: 'terminal', isInteractive: false })
    const other = read(store, 'repo:/repo/app')
    store.set('repo:/repo/app', JSON.stringify({ ...other, commands: { 'npm test': cmd(3, 400 * DAY) }, notes: [{ text: 'from s2', at: 1 }] }))
    await store.clock.advance(1000)
    await $.tool.call({ tool: 'Bash', command: 'npm test' })
    await $.turn.complete({ reason: 'answer', answer: 'done', durationMs: 10, isAborted: false, turnId: 't1' })
    const after = read(store, 'repo:/repo/app')
    expect(after.commands['npm test']?.passes).toBe(4)
    expect(after.notes.map(n => n.text)).toEqual(['from s2'])
  })
  const turn = { reason: 'answer', answer: 'done', durationMs: 10, isAborted: false } as const
  test('a check command with a password in it is not kept, and one from before goes', async ($, on) => {
    const command = `DB_PASS=${'hunter2' + 'x9Kq'} npm test`
    const store = world(on, '/repo/app', { 'repo:/repo/app': facts({
      root: '/repo/app', commands: { [command]: { ...cmd(2, 10), command }, 'npm test': cmd(1, 5) }, fixes: [{ command, error: 'x', files: ['a.ts'], at: 3 }], updatedAt: 399 * DAY,
    }) })
    await $.session.start({ cwd: '/repo/app', surface: 'terminal', isInteractive: false })
    await store.clock.advance(1000)
    await $.tool.call({ tool: 'Bash', command })
    await $.turn.complete({ ...turn, turnId: 't1' })
    expect(Object.keys(read(store, 'repo:/repo/app').commands)).toEqual(['npm test'])
    expect(store.get('repo:/repo/app')).not.toContain('hunter2')
  })
  test('what one session is told to forget does not come back from another that is open', async ($, on) => {
    const store = world(on, '/repo/app', { 'repo:/repo/app': facts({ root: '/repo/app', commands: { 'npm test': cmd(2, 10) }, notes: [{ text: 'old', at: 1 }], updatedAt: 399 * DAY }) })
    await $.session.start({ cwd: '/repo/app', surface: 'terminal', isInteractive: false })
    store.set('repo:/repo/app', JSON.stringify(forgotten('/repo/app', 400 * DAY))) // `/mercy forget` in the other session
    await store.clock.advance(1000)
    await $.tool.call({ tool: 'Bash', command: 'npm run build' })
    await $.turn.complete({ ...turn, turnId: 't1' })
    const after = read(store, 'repo:/repo/app')
    expect([Object.keys(after.commands), after.commands['npm run build']?.passes, after.notes]).toEqual([['npm run build'], 1, []])
  })
  test('/mercy forget: nothing from before returns, and what is learned after it stays', async ($, on) => {
    const store = world(on, '/repo/app', { 'repo:/repo/app': facts({ root: '/repo/app', commands: { 'npm test': cmd(2, 10) }, notes: [{ text: 'old', at: 1 }], updatedAt: 399 * DAY }) })
    await $.session.start({ cwd: '/repo/app', surface: 'terminal', isInteractive: false })
    await store.clock.advance(1000)
    await $.tool.call({ tool: 'Bash', command: 'npm test' })
    await store.clock.advance(1000)
    await $.command.run({ command: 'mercy', args: 'forget', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 160 } })
    expect(read(store, 'repo:/repo/app').commands).toEqual({})
    await store.clock.advance(1000)
    await $.tool.call({ tool: 'Bash', command: 'npm run build' })
    await $.turn.complete({ ...turn, turnId: 't1' })
    expect(Object.keys(read(store, 'repo:/repo/app').commands)).toEqual(['npm run build'])
    expect(read(store, 'repo:/repo/app').notes).toEqual([])
  })
  test('the section is in the system prompt from the first request, and not for a bare one', async ($, on) => {
    world(on, '/repo/app', { 'repo:/repo/app': facts({ root: '/repo/app', commands: { 'npm test': cmd(2, 10) }, updatedAt: 399 * DAY }) })
    on('prompt.compose', () => ({ sections: [] }))
    await $.session.start({ cwd: '/repo/app', surface: 'terminal', isInteractive: false })
    const compose = (traits: string[]) => $.prompt.compose({ model: 'm', promptModel: 'm', surfaces: ['terminal'], tools: [], outputStyle: null, traits } as never)
    expect((await compose(['bare'])).sections).toEqual([])
    const r = await compose([])
    expect(r.sections.map(s => s.id)).toEqual(['mercy:brain'])
    expect(r.sections[0]?.text).toContain('`npm test`')
  })
})
