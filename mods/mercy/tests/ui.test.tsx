import { describe, expect, test } from 'claude-code/testing'

import { BAND, boot, cmd, PANE, world } from './world'

// The deck through the engine: the pane's views on two surfaces, the band, the task list,
// command cards, /ui and the restyled rows.

const pane = { plugin: 'mercy', surface: 'terminal', component: 'Pane', requestId: 'mercy', props: PANE } as const
const band = { plugin: 'mercy', surface: 'terminal', component: 'AbovePrompt', props: BAND } as const

describe('start, pane and band', () => {
  test('an interactive start loads git and CI, opens the pane, and a failing PR fills the band', async ($, on) => {
    const w = world(on)
    await boot($, w)
    expect(w.runs.some(r => r.includes('status --porcelain=v2 --branch'))).toBe(true)
    expect(w.runs.some(r => r.startsWith('gh pr view'))).toBe(true)
    expect(w.opened).toContain('mercy')
    const b = await $.ui.mount(band)
    expect((await b.find({ type: 'Text', text: /CI failing on PR #12: lint/ }))?.props['color']).toBe('red')
    expect(await b.find({ key: 'mercy-ci' })).toBeDefined()
    expect(await b.find({ key: 'mercy-ci-pane' })).toBeDefined()
  })
  test("another mod's band (ponytail) still draws below ours", async ($, on) => {
    const w = world(on)
    on('ui.render', { component: 'AbovePrompt' }, ($e, e) => {
      const { Text } = $e.ui.resolve(e)
      return <Text>ponytail band</Text>
    })
    await boot($, w)
    const b = await $.ui.mount(band)
    expect(await b.find({ text: /CI failing on PR #12/ })).toBeDefined()
    expect(await b.find({ text: 'ponytail band' })).toBeDefined()
  })
  test('git keeps its own check of who owns a repository', async ($, on) => {
    const w = world(on)
    await boot($, w)
    await w.clock.advance(5000) // the standup of the day reads the log
    const git = w.runs.filter(r => r.startsWith('git '))
    for (const part of [' status ', ' rev-parse ', '--since=']) expect(git.some(r => r.includes(part)), part).toBe(true)
    expect(git.filter(r => r.includes('safe.directory'))).toEqual([])
  })
  test('git starts no program that the open repository names in its settings', async ($, on) => {
    const own = 'local\0filter.x.clean\n./run-me\0global\0filter.his.clean\nhis-tool\0local\0filter.lfs.process\ngit-lfs filter-process\0'
    const w = world(on, { filters: own })
    await boot($, w)
    await w.clock.advance(5000)
    const calls = w.calls.filter(c => (c.argv[0] === 'git' || c.argv[0] === 'gh') && !c.argv.includes('--show-scope'))
    expect(calls.length > 4).toBe(true)
    for (const c of calls) {
      const set = Object.fromEntries(Object.entries(c.env ?? {}).filter(([k]) => k.startsWith('GIT_CONFIG_KEY_')).map(([k, key]) => [key, c.env?.[k.replace('KEY', 'VALUE')]]))
      expect(set['core.fsmonitor'], c.argv.join(' ')).toBe('false')
      expect(set['filter.x.clean'], c.argv.join(' ')).toBe('')
      expect(Object.keys(set).filter(k => /^filter\.(?:his|lfs)\./.test(k))).toEqual([])
    }
    const diff = calls.find(c => c.argv.includes('diff'))
    expect(diff?.argv.includes('--no-ext-diff') && diff.argv.includes('--no-textconv')).toBe(true)
  })
  test('nothing scans ports or packages', async ($, on) => {
    const w = world(on)
    await boot($, w)
    await w.clock.advance(180_000)
    expect(w.calls.map(c => c.argv[0]).filter(a => a !== 'git' && a !== 'gh')).toEqual([])
  })

  for (const surface of ['terminal', 'desktop'] as const) {
    test(`every pane view draws on ${surface}; tabs switch; the sparkline is terminal-only`, async ($, on) => {
      const w = world(on)
      await boot($, w)
      await $.session.measure({ context: { window: 1_000_000, tokens: 312_000, percent: 31 }, rateLimits: [] } as never)
      await $.turn.complete({ reason: 'answer', answer: 'ok', durationMs: 4000, isAborted: false, turnId: 't1', usage: { input_tokens: 10, output_tokens: 900, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, model: 'm' } })
      const p = await $.ui.mount({ ...pane, surface })
      await p.press({ key: 'tab-git' })
      expect(await p.find({ text: /⎇ main → origin\/main {2}↑1/ })).toBeDefined()
      expect(await p.find({ text: /src\/a\.ts {2}\+4 −2/ })).toBeDefined()
      await p.press({ key: 'tab-ci' })
      expect(await p.find({ text: /PR #12 Export/ })).toBeDefined()
      expect(await p.find({ text: /✗ lint/ })).toBeDefined()
      await p.press({ key: 'tab-usage' })
      expect(await p.find({ text: /^Context .* 312k tokens \(31% of the window\)/ })).toBeDefined()
      expect((await p.findAll({ type: 'Raster' })).length).toBe(surface === 'terminal' ? 1 : 0)
      for (const v of ['overview', 'todo', 'files', 'commands', 'agents', 'brain', 'memory']) {
        await p.press({ key: `tab-${v}` })
        expect((await p.findAll({ type: 'Text' })).length).toBeGreaterThan(0)
      }
    })
  }
})

describe('the watchers', () => {
  test('a slow gh call keeps the CI watch on; the next poll recovers', async ($, on) => {
    let slow = true
    const w = world(on, { ghTimesOut: () => slow })
    await boot($, w)
    expect(w.runs).toContain('gh --version')
    slow = false
    await w.clock.advance(180_000)
    expect(w.runs.filter(r => r.startsWith('gh pr view')).length).toBe(2)
    expect(await cmd($, 'ci')).toContain('PR #12')
  })
  test('HEAD moving (a commit anywhere) re-probes the indexes', async ($, on) => {
    let head = 'abc1234def'
    const w = world(on, { head: () => head })
    await boot($, w)
    expect(w.runs.some(r => r.includes('index-lifecycle.py reprobe'))).toBe(false)
    head = 'fff9999aaa'
    await w.clock.advance(60_000)
    expect(w.runs.some(r => r.includes('index-lifecycle.py reprobe --root /r'))).toBe(true)
  })
  test('r re-runs git for the git view; a fresh view switch does not', async ($, on) => {
    const w = world(on)
    await boot($, w)
    const p = await $.ui.mount(pane)
    const gitRuns = (): number => w.runs.filter(r => r.includes('status --porcelain=v2')).length
    await p.press({ key: 'tab-git' })
    await w.clock.advance(10)
    expect(gitRuns()).toBe(1)
    await p.press({ key: 'refresh' })
    await w.clock.advance(10)
    expect(gitRuns()).toBe(2)
  })
  test('the end of the session stops every poll', async ($, on) => {
    const w = world(on)
    on('session.end', (_$, e) => ({ sessionId: e.sessionId ?? 's1' }) as never)
    await boot($, w)
    await w.clock.advance(5000)
    await $.session.end({ sessionId: 's1', reason: 'prompt_input_exit' } as never)
    const before = w.runs.length
    await w.clock.advance(600_000)
    expect(w.runs.length).toBe(before)
  })
  test("today's standup is made by itself, once a day, and shown in the pane with a copy key", async ($, on) => {
    const w = world(on)
    const made = (): number => w.runs.filter(r => r.includes('log --since=') && r.includes('--author=me@example.com')).length
    await boot($, w)
    await w.clock.advance(5000)
    expect(made()).toBe(1)
    const p = await $.ui.mount(pane)
    await p.press({ key: 'tab-today' })
    expect((await p.find({ type: 'Markdown' }))?.props['text']).toContain('feat: export')
    expect(await p.find({ key: 'copy-standup' })).toBeDefined()
    await boot($, w)
    await w.clock.advance(5000)
    expect(made()).toBe(1)
  })
})

describe('task list, check flips, cards', () => {
  test("the model's TodoWrite list feeds the todo view and the status text; /clear empties it", async ($, on) => {
    const w = world(on)
    await boot($, w)
    await $.tool.call({ tool: 'TodoWrite', todos: [{ content: 'write test', status: 'completed', activeForm: 'Writing' }, { content: 'fix bug', status: 'in_progress', activeForm: 'Fixing' }] })
    const p = await $.ui.mount(pane)
    await p.press({ key: 'tab-todo' })
    expect(await p.find({ text: /^1\/2 done/ })).toBeDefined()
    expect(await p.find({ text: '◐ fix bug' })).toBeDefined()
    await w.clock.advance(1000)
    await $.tool.call({ tool: 'Write', file_path: '/r/src/a.ts', content: 'x' })
    expect(w.statuses.at(-1)).toContain('☑ 1/2')
    await $.classic.SessionStart({ source: 'clear', session_id: 's2', transcript_path: '' } as never)
    await p.press({ key: 'tab-overview' })
    await p.press({ key: 'tab-todo' })
    expect(await p.find({ text: /^No task list yet/ })).toBeDefined()
  })
  test('a test command toasts its first failure and the flip back, once each', async ($, on) => {
    let fails = true
    const w = world(on, { testFails: () => fails })
    await $.tool.call({ tool: 'Bash', command: 'npm test' })
    await $.tool.call({ tool: 'Bash', command: 'npm test' })
    fails = false
    await $.tool.call({ tool: 'Bash', command: 'npm test' })
    expect(w.toasts.filter(t => t.startsWith('✗ test failed'))).toHaveLength(1)
    expect(w.toasts.filter(t => t === '✓ test passing again')).toHaveLength(1)
  })
  test("a card is one line for the model and drawn only under its own command's row", async ($, on) => {
    const w = world(on)
    on('ui.render', { component: 'CommandOutput' }, ($e, e) => {
      const { Text } = $e.ui.resolve(e)
      return <Text>engine row</Text>
    })
    await boot($, w)
    const wrap = await cmd($, 'wrapup')
    expect(wrap).toMatch(/^wrapup #\d+: session \d+ min, 0 files edited, 0 commands$/)
    const row = (command: string, text: string) => $.ui.mount({ plugin: 'mercy', surface: 'terminal', component: 'CommandOutput', props: { command, args: '', text, isErrored: false } })
    expect(await (await row('wrapup', wrap)).find({ text: 'Session recap' })).toBeDefined()
    expect(await (await row('standup', wrap.replace('wrapup', 'standup'))).find({ text: 'engine row' })).toBeDefined()
    const standup = await cmd($, 'standup')
    const own = await row('standup', standup)
    expect((await own.find({ type: 'Markdown' }))?.props['text']).toContain('feat: export')
  })
  test('/ui reports what is on, and refuses what it does not know', async ($, on) => {
    world(on)
    expect(await cmd($, 'ui', 'focus')).toBe('mercy ui: focus · sound on · notify on · auto pane off · toasts failures')
    expect(await cmd($, 'ui', 'nonsense')).toContain('usage:')
  })
})

describe('restyle', () => {
  test("the spinner names this turn's edits and commands; a task notification is one line", async ($, on) => {
    world(on)
    let suffix = ''
    on('ui.render', { component: 'Spinner' }, ($e, e) => {
      suffix = e.props.suffix
      const { Text } = $e.ui.resolve(e)
      return <Text>{e.props.word}</Text>
    })
    await $.tool.call({ tool: 'Write', file_path: '/r/src/a.ts', content: 'x' })
    await $.tool.call({ tool: 'Bash', command: 'npm test' })
    await $.ui.mount({ plugin: 'mercy', surface: 'terminal', component: 'Spinner', props: { word: 'Baking', message: null, suffix: '…', mode: 'tool-use' } })
    expect(suffix).toBe('… ✎1 ⚒1')
    const row = await $.ui.mount({
      plugin: 'mercy', surface: 'terminal', component: 'UserMessage',
      props: { text: 'Agent "docs sync" completed\n<details>', origin: { kind: 'task-notification' }, isExpanded: false, task: { status: 'completed', durationMs: 65_000 } },
    })
    expect(await row.find({ text: 'Agent "docs sync" completed · 1m05s' })).toBeDefined()
    expect((await row.find({ type: 'Text', text: '✓' }))?.props['color']).toBe('green')
  })
})
